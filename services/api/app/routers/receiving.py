import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import (
    Claim,
    Document,
    EvidencePhoto,
    InvoiceLine,
    PendingAction,
    PurchaseOrder,
    ReceivedItem,
    ReceivingSession,
    Supplier,
    get_db,
)
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.core.ids import new_id
from app.services.reconciliation import reconcile

router = APIRouter(prefix="/receiving-sessions", tags=["receiving"])

ACTION_TTL_SECONDS = 60


class CreateReceivingSessionRequest(BaseModel):
    supplier_id: str
    po_id: str | None = None
    document_id: str | None = None
    mode: str = Field(default="three_way", pattern="^(three_way|invoice_vs_received)$")
    source: str = Field(default="tap", pattern="^(voice|tap|import|extraction|system)$")
    notes: str | None = None


class InvoiceLinePatchRequest(BaseModel):
    product_id: str | None = None
    qty: int | None = Field(default=None, ge=0)
    rate_paise: int | None = Field(default=None, ge=0)


class ReceivedItemInput(BaseModel):
    product_id: str
    accepted_qty: int = Field(..., ge=0)
    damaged_qty: int = Field(..., ge=0)


class ReceivedItemsRequest(BaseModel):
    items: list[ReceivedItemInput]
    source: str = Field(..., pattern="^(voice|tap)$")
    utterance_id: str | None = None
    transcript: str | None = None


@router.post("", status_code=201)
async def create_session(
    body: CreateReceivingSessionRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/receiving-sessions", digest)
    if cached is not None:
        return cached

    supplier = db.scalar(
        select(Supplier).where(Supplier.id == body.supplier_id, Supplier.shop_id == x_shop_id)
    )
    if not supplier:
        raise RetaivoError(404, "NOT_FOUND", f"Supplier '{body.supplier_id}' not found.")

    if body.po_id:
        po = db.scalar(
            select(PurchaseOrder).where(PurchaseOrder.id == body.po_id, PurchaseOrder.shop_id == x_shop_id)
        )
        if not po:
            raise RetaivoError(404, "NOT_FOUND", f"PO '{body.po_id}' not found.")

    session_mode = body.mode if body.po_id else "invoice_vs_received"
    session_id = new_id("rcv")
    session = ReceivingSession(
        id=session_id,
        shop_id=x_shop_id,
        supplier_id=body.supplier_id,
        po_id=body.po_id,
        document_id=body.document_id,
        mode=session_mode,
        status="open",
        source=body.source,
        notes=body.notes,
    )
    db.add(session)

    if body.document_id:
        lines = db.scalars(
            select(InvoiceLine).where(
                InvoiceLine.document_id == body.document_id,
                InvoiceLine.shop_id == x_shop_id,
            )
        ).all()
        for ln in lines:
            ln.receiving_session_id = session_id

    write_audit(
        db,
        x_shop_id,
        "owner",
        "receiving_session_opened",
        "receiving_session",
        session_id,
        via=body.source if body.source in ("voice", "tap") else "system",
        after={"supplier_id": body.supplier_id, "po_id": body.po_id, "mode": session_mode},
    )
    response = _session_response(db, x_shop_id, session)
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/receiving-sessions", digest, 201, response)
    db.commit()
    return response


@router.get("/{session_id}")
async def get_session(
    session_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if not session:
        raise RetaivoError(404, "NOT_FOUND", f"Session '{session_id}' not found.")
    return _session_response(db, x_shop_id, session)


@router.patch("/{session_id}/invoice-lines/{line_id}")
async def patch_invoice_line(
    session_id: str,
    line_id: str,
    body: InvoiceLinePatchRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/receiving-sessions/{session_id}/invoice-lines/{line_id}"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "PATCH", path, digest)
    if cached is not None:
        return cached

    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if not session:
        raise RetaivoError(404, "NOT_FOUND", f"Session '{session_id}' not found.")
    if session.status != "open":
        raise RetaivoError(409, "INVALID_STATE", f"Session '{session_id}' is not open.")

    line = db.scalar(
        select(InvoiceLine).where(
            InvoiceLine.id == line_id,
            InvoiceLine.shop_id == x_shop_id,
        )
    )
    if not line:
        raise RetaivoError(404, "NOT_FOUND", f"Invoice line '{line_id}' not found.")

    before = {"product_id": line.product_id, "qty": line.qty, "rate_paise": line.rate_paise}
    if body.product_id is not None:
        line.product_id = body.product_id
    if body.qty is not None:
        line.qty = body.qty
    if body.rate_paise is not None:
        line.rate_paise = body.rate_paise
    line.amount_paise = line.qty * line.rate_paise
    line.corrected = True
    line.corrected_at = datetime.now(UTC)
    if line.receiving_session_id is None:
        line.receiving_session_id = session_id

    response = {
        "id": line.id,
        "line_no": line.line_no,
        "product_id": line.product_id,
        "qty": line.qty,
        "rate_paise": line.rate_paise,
        "amount_paise": line.amount_paise,
        "corrected": line.corrected,
        "original": {
            "product_id": line.original_product_id,
            "qty": line.original_qty,
            "rate_paise": line.original_rate_paise,
        },
    }
    write_audit(
        db,
        x_shop_id,
        "owner",
        "invoice_line_corrected",
        "invoice_line",
        line.id,
        via="tap",
        before=before,
        after={"product_id": line.product_id, "qty": line.qty, "rate_paise": line.rate_paise},
    )
    save_idempotency(db, x_shop_id, x_idempotency_key, "PATCH", path, digest, 200, response)
    db.commit()
    return response


@router.post("/{session_id}/received")
async def record_received(
    session_id: str,
    body: ReceivedItemsRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/receiving-sessions/{session_id}/received"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if not session:
        raise RetaivoError(404, "NOT_FOUND", f"Session '{session_id}' not found.")
    if session.status != "open":
        raise RetaivoError(409, "INVALID_STATE", f"Session '{session_id}' is not open.")

    recorded = 0
    readback = []
    for item in body.items:
        existing = db.scalar(
            select(ReceivedItem).where(
                ReceivedItem.session_id == session_id,
                ReceivedItem.product_id == item.product_id,
                ReceivedItem.shop_id == x_shop_id,
            )
        )
        if existing:
            existing.accepted_qty = item.accepted_qty
            existing.damaged_qty = item.damaged_qty
            existing.source = body.source
            existing.utterance_id = body.utterance_id
            existing.transcript = body.transcript
            existing.recorded_at = datetime.now(UTC)
        else:
            db.add(
                ReceivedItem(
                    id=new_id("ri"),
                    shop_id=x_shop_id,
                    session_id=session_id,
                    product_id=item.product_id,
                    accepted_qty=item.accepted_qty,
                    damaged_qty=item.damaged_qty,
                    source=body.source,
                    utterance_id=body.utterance_id,
                    transcript=body.transcript,
                )
            )
        recorded += 1
        readback.append({
            "product_id": item.product_id,
            "accepted_qty": item.accepted_qty,
            "damaged_qty": item.damaged_qty,
        })

    write_audit(
        db,
        x_shop_id,
        "owner",
        "received_items_recorded",
        "receiving_session",
        session_id,
        via=body.source,
        after={"items": readback, "utterance_id": body.utterance_id},
    )
    response = {
        "session_id": session_id,
        "recorded": recorded,
        "status": "awaiting_confirmation",
        "readback": readback,
    }
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 200, response)
    db.commit()
    return response


@router.get("/{session_id}/reconciliation")
async def get_reconciliation(
    session_id: str,
    mode: str | None = Query(default=None, pattern="^(three_way|invoice_vs_received)$"),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if not session:
        raise RetaivoError(404, "NOT_FOUND", f"Session '{session_id}' not found.")
    return reconcile(db, x_shop_id, session, mode or session.mode)


@router.post("/{session_id}/photos", status_code=201)
async def attach_photo(
    session_id: str,
    file: UploadFile = File(...),
    line_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if not session:
        raise RetaivoError(404, "NOT_FOUND", f"Session '{session_id}' not found.")

    content = await file.read()
    if not content:
        raise RetaivoError(422, "FILE_INVALID", "Photo file is empty.")

    file_hash = hashlib.sha256(content).hexdigest()
    path = f"/api/v1/receiving-sessions/{session_id}/photos"
    digest = request_digest({"session_id": session_id, "line_id": line_id, "file_hash": file_hash})
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    filename = file.filename or "evidence.jpg"
    uploads_dir = get_settings().data_dir / "evidence"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    photo_id = new_id("pht")
    doc_id = new_id("doc")
    ext = Path(filename).suffix or ".jpg"
    dest = uploads_dir / f"{photo_id}{ext}"
    dest.write_bytes(content)

    db.add(
        Document(
            id=doc_id,
            shop_id=x_shop_id,
            receiving_session_id=session_id,
            kind="evidence",
            original_filename=filename,
            file_path=str(dest),
            file_hash=file_hash,
            provider="fixture",
            status="done",
            arithmetic_ok=True,
        )
    )
    db.add(
        EvidencePhoto(
            id=photo_id,
            shop_id=x_shop_id,
            session_id=session_id,
            line_id=line_id,
            document_id=doc_id,
            file_path=str(dest),
            file_hash=file_hash,
        )
    )
    response = {
        "photo_id": photo_id,
        "document_id": doc_id,
        "session_id": session_id,
        "line_id": line_id,
        "sha256": file_hash,
    }
    write_audit(
        db,
        x_shop_id,
        "owner",
        "evidence_attached",
        "receiving_session",
        session_id,
        via="tap",
        after=response,
    )
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 201, response)
    db.commit()
    return response


@router.post("/{session_id}/propose-claim", status_code=201)
async def propose_claim(
    session_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/receiving-sessions/{session_id}/propose-claim"
    digest = request_digest({"session_id": session_id})
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if not session:
        raise RetaivoError(404, "NOT_FOUND", f"Session '{session_id}' not found.")
    if session.status not in ("open", "proposed"):
        raise RetaivoError(409, "INVALID_STATE", f"Session '{session_id}' is '{session.status}'.")

    recon = reconcile(db, x_shop_id, session, session.mode)
    totals = recon["totals"]
    total_paise = (
        totals["potential_shortage_paise"]
        + totals["potential_damage_paise"]
        + totals["potential_rate_variance_paise"]
    )

    sources = _collect_sources(recon, session)
    claim_id = new_id("clm")
    claim = Claim(
        id=claim_id,
        shop_id=x_shop_id,
        session_id=session_id,
        supplier_id=session.supplier_id,
        status="draft",
        total_potential_paise=total_paise,
        reconciliation_json=json.dumps(recon, ensure_ascii=False),
        sources_json=json.dumps(sources),
    )
    db.add(claim)

    supplier = db.scalar(select(Supplier).where(Supplier.id == session.supplier_id))
    sup_name = supplier.name if supplier else session.supplier_id
    readback = (
        f"Report for {sup_name}: potential shortage ₹{totals['potential_shortage_paise'] // 100}, "
        f"potential damage ₹{totals['potential_damage_paise'] // 100}, "
        f"potential rate variance ₹{totals['potential_rate_variance_paise'] // 100}. "
        f"Total potential claim ₹{total_paise // 100}. Approve claim draft?"
    )

    action_id = new_id("act")
    action = PendingAction(
        id=action_id,
        shop_id=x_shop_id,
        kind="approve_claim",
        status="pending",
        readback=readback,
        entity_kind="claim",
        entity_id=claim_id,
        expires_at=datetime.now(UTC) + timedelta(seconds=ACTION_TTL_SECONDS),
    )
    db.add(action)
    session.status = "proposed"

    write_audit(
        db,
        x_shop_id,
        "owner",
        "claim_proposed",
        "claim",
        claim_id,
        via="tap",
        after={"total_potential_paise": total_paise, "pending_action_id": action_id},
    )
    response = {
        "claim": {
            "id": claim.id,
            "status": claim.status,
            "total_potential_paise": claim.total_potential_paise,
        },
        "pending_action": {
            "id": action.id,
            "kind": action.kind,
            "status": action.status,
            "readback": action.readback,
        },
    }
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 201, response)
    db.commit()
    return response


def _collect_sources(recon: dict, session: ReceivingSession) -> list[str]:
    sources: list[str] = []
    for row in recon.get("rows", []):
        for val in row.get("sources", {}).values():
            if val and val not in sources:
                sources.append(str(val))
    if not sources:
        if session.po_id:
            sources.append(session.po_id)
        if session.document_id:
            sources.append(session.document_id)
        sources.append(session.id)
    return sources


def _session_response(db: Session, shop_id: str, session: ReceivingSession) -> dict:
    supplier = db.scalar(select(Supplier).where(Supplier.id == session.supplier_id))
    items = db.scalars(
        select(ReceivedItem).where(
            ReceivedItem.session_id == session.id, ReceivedItem.shop_id == shop_id
        )
    ).all()
    inv_lines = db.scalars(
        select(InvoiceLine)
        .where(
            InvoiceLine.receiving_session_id == session.id,
            InvoiceLine.shop_id == shop_id,
        )
        .order_by(InvoiceLine.line_no)
    ).all()
    photos = db.scalars(
        select(EvidencePhoto).where(
            EvidencePhoto.session_id == session.id,
            EvidencePhoto.shop_id == shop_id,
        )
    ).all()
    return {
        "id": session.id,
        "shop_id": session.shop_id,
        "supplier": {
            "id": session.supplier_id,
            "name": supplier.name if supplier else session.supplier_id,
        },
        "po_id": session.po_id,
        "document_id": session.document_id,
        "mode": session.mode,
        "status": session.status,
        "source": session.source,
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "closed_at": session.closed_at.isoformat() if session.closed_at else None,
        "invoice_lines": [
            {
                "id": ln.id,
                "line_no": ln.line_no,
                "raw_description": ln.raw_description,
                "product_id": ln.product_id,
                "qty": ln.qty,
                "unit": ln.unit,
                "rate_paise": ln.rate_paise,
                "amount_paise": ln.amount_paise,
                "corrected": ln.corrected,
                "original": {
                    "product_id": ln.original_product_id,
                    "qty": ln.original_qty,
                    "rate_paise": ln.original_rate_paise,
                },
            }
            for ln in inv_lines
        ],
        "received_items": [
            {
                "id": it.id,
                "product_id": it.product_id,
                "accepted_qty": it.accepted_qty,
                "damaged_qty": it.damaged_qty,
                "source": it.source,
                "utterance_id": it.utterance_id,
                "transcript": it.transcript,
            }
            for it in items
        ],
        "photos": [
            {
                "id": p.id,
                "document_id": p.document_id,
                "line_id": p.line_id,
                "sha256": p.file_hash,
            }
            for p in photos
        ],
    }
