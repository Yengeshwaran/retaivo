import hashlib
import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import Document, EvidencePhoto, InvoiceLine, ReceivingSession, get_db
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.core.ids import new_id
from app.providers.extraction import extract_document
from app.routers.products import resolve_product_candidates

router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_KINDS = {"invoice", "photo", "evidence"}


@router.post("", status_code=202)
async def upload_document(
    file: UploadFile = File(...),
    kind: str = Form(default="invoice"),
    receiving_session_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if kind not in ALLOWED_KINDS:
        raise RetaivoError(422, "VALIDATION_ERROR", f"kind must be one of {sorted(ALLOWED_KINDS)}")

    content = await file.read()
    if not content:
        raise RetaivoError(422, "FILE_INVALID", "Uploaded file is empty.")

    file_hash = hashlib.sha256(content).hexdigest()
    filename = file.filename or "upload.bin"
    digest = request_digest({"kind": kind, "file_hash": file_hash, "receiving_session_id": receiving_session_id})
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/documents", digest)
    if cached is not None:
        return cached

    if receiving_session_id:
        rcv = db.scalar(
            select(ReceivingSession).where(
                ReceivingSession.id == receiving_session_id,
                ReceivingSession.shop_id == x_shop_id,
            )
        )
        if not rcv:
            raise RetaivoError(404, "NOT_FOUND", f"Receiving session '{receiving_session_id}' not found.")

    settings = get_settings()
    uploads_dir = settings.data_dir / "documents"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    doc_id = new_id("doc")
    ext = Path(filename).suffix or ".bin"
    dest = uploads_dir / f"{doc_id}{ext}"
    dest.write_bytes(content)

    provider = "fixture" if settings.is_demo_mode else "sarvam_document_ai"

    if kind == "invoice":
        extraction = await extract_document(content, filename, provider, settings)
        doc = Document(
            id=doc_id,
            shop_id=x_shop_id,
            receiving_session_id=receiving_session_id,
            kind=kind,
            original_filename=filename,
            file_path=str(dest),
            file_hash=file_hash,
            provider=provider,
            status="done",
            extraction_json=json.dumps(extraction, ensure_ascii=False),
            arithmetic_ok=extraction.get("arithmetic_ok", True),
        )
        db.add(doc)
        if receiving_session_id:
            session = db.scalar(select(ReceivingSession).where(ReceivingSession.id == receiving_session_id))
            if session:
                session.document_id = doc_id

        for line in extraction.get("lines", []):
            raw_desc = str(line.get("raw_description") or line.get("description") or "")
            pid = line.get("product_id")
            decision = line.get("match_decision", "NO_MATCH")
            if not pid and raw_desc:
                resolved = resolve_product_candidates(db, x_shop_id, raw_desc)
                decision = resolved["decision"]
                if resolved["candidates"]:
                    pid = resolved["candidates"][0]["product_id"]

            qty_obj = line.get("qty", {})
            rate_obj = line.get("rate_paise", {})
            amt_obj = line.get("amount_paise", {})
            qty_val = int(qty_obj.get("value", 0)) if isinstance(qty_obj, dict) else int(qty_obj or 0)
            rate_val = int(rate_obj.get("value", 0)) if isinstance(rate_obj, dict) else int(rate_obj or 0)
            amt_val = int(amt_obj.get("value", 0)) if isinstance(amt_obj, dict) else int(amt_obj or 0)
            qty_conf = float(qty_obj.get("confidence", 1.0)) if isinstance(qty_obj, dict) else 1.0
            rate_conf = float(rate_obj.get("confidence", 1.0)) if isinstance(rate_obj, dict) else 1.0

            db.add(
                InvoiceLine(
                    id=new_id("inl"),
                    shop_id=x_shop_id,
                    document_id=doc_id,
                    receiving_session_id=receiving_session_id,
                    line_no=int(line.get("line_no", 0)),
                    raw_description=raw_desc,
                    product_id=pid,
                    match_decision=decision,
                    qty=qty_val,
                    unit=str(line.get("unit") or ""),
                    rate_paise=rate_val,
                    amount_paise=amt_val or (qty_val * rate_val),
                    qty_confidence=qty_conf,
                    rate_confidence=rate_conf,
                    source_json=json.dumps(line.get("source", {}), ensure_ascii=False),
                    original_product_id=pid,
                    original_qty=qty_val,
                    original_rate_paise=rate_val,
                )
            )
    else:
        doc = Document(
            id=doc_id,
            shop_id=x_shop_id,
            receiving_session_id=receiving_session_id,
            kind=kind,
            original_filename=filename,
            file_path=str(dest),
            file_hash=file_hash,
            provider="fixture" if settings.is_demo_mode else "sarvam_document_ai",
            status="done",
            extraction_json=json.dumps({"header": {}, "lines": [], "review_required": []}),
            arithmetic_ok=True,
        )
        db.add(doc)
        if receiving_session_id:
            db.add(
                EvidencePhoto(
                    id=new_id("pht"),
                    shop_id=x_shop_id,
                    session_id=receiving_session_id,
                    document_id=doc_id,
                    file_path=str(dest),
                    file_hash=file_hash,
                )
            )

    write_audit(
        db,
        x_shop_id,
        "owner",
        "document_uploaded",
        "document",
        doc_id,
        via="tap",
        after={"kind": kind, "sha256": file_hash},
    )
    db.flush()
    response = _doc_response(db, doc)
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/documents", digest, 202, response)
    db.commit()
    return response


@router.get("/{document_id}")
async def get_document(
    document_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.shop_id == x_shop_id)
    )
    if not doc:
        raise RetaivoError(404, "NOT_FOUND", f"Document '{document_id}' not found.")
    return _doc_response(db, doc)


def _doc_response(db: Session, doc: Document) -> dict:
    extraction = json.loads(doc.extraction_json) if doc.extraction_json else {}
    db_lines = db.scalars(
        select(InvoiceLine).where(InvoiceLine.document_id == doc.id).order_by(InvoiceLine.line_no)
    ).all()
    if db_lines:
        lines = [
            {
                "id": ln.id,
                "line_no": ln.line_no,
                "raw_description": ln.raw_description,
                "product_id": ln.product_id,
                "match_decision": ln.match_decision,
                "qty": {"value": ln.qty, "confidence": ln.qty_confidence},
                "unit": ln.unit,
                "rate_paise": {"value": ln.rate_paise, "confidence": ln.rate_confidence},
                "amount_paise": {"value": ln.amount_paise, "confidence": 1.0},
                "source": json.loads(ln.source_json),
                "corrected": ln.corrected,
                "original": {
                    "product_id": ln.original_product_id,
                    "qty": ln.original_qty,
                    "rate_paise": ln.original_rate_paise,
                },
            }
            for ln in db_lines
        ]
    else:
        lines = extraction.get("lines", [])

    return {
        "id": doc.id,
        "kind": doc.kind,
        "sha256": doc.file_hash,
        "extraction_status": doc.status,
        "provider": doc.provider,
        "header": extraction.get("header", {}),
        "lines": lines,
        "arithmetic_ok": doc.arithmetic_ok,
        "review_required": extraction.get("review_required", []),
    }
