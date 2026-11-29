import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import Claim, EvidencePhoto, PendingAction, ReceivingSession, Shop, Supplier, get_db
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.services.pdf import generate_claim_pdf

router = APIRouter(prefix="/pending-actions", tags=["pending-actions"])


class ActionDecisionRequest(BaseModel):
    via: str = Field(..., pattern="^(voice|tap)$")
    utterance_id: str | None = None
    transcript: str | None = None


def _expire_if_needed(db: Session, action: PendingAction) -> bool:
    expires = action.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if action.status == "pending" and datetime.now(UTC) > expires:
        action.status = "expired"
        action.resolved_at = datetime.now(UTC)
        db.commit()
        return True
    return False


@router.get("/{action_id}")
async def get_action(
    action_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    action = db.scalar(
        select(PendingAction).where(
            PendingAction.id == action_id, PendingAction.shop_id == x_shop_id
        )
    )
    if not action:
        raise RetaivoError(404, "NOT_FOUND", f"Pending action '{action_id}' not found.")
    _expire_if_needed(db, action)
    return {
        "id": action.id,
        "kind": action.kind,
        "status": action.status,
        "readback": action.readback,
        "entity_kind": action.entity_kind,
        "entity_id": action.entity_id,
        "expires_at": action.expires_at.isoformat() if action.expires_at else None,
        "resolved_at": action.resolved_at.isoformat() if action.resolved_at else None,
        "via": action.via,
    }


@router.post("/{action_id}/confirm")
async def confirm_action(
    action_id: str,
    body: ActionDecisionRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/pending-actions/{action_id}/confirm"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    action = db.scalar(
        select(PendingAction).where(
            PendingAction.id == action_id, PendingAction.shop_id == x_shop_id
        )
    )
    if not action:
        raise RetaivoError(404, "NOT_FOUND", f"Pending action '{action_id}' not found.")

    if _expire_if_needed(db, action):
        raise RetaivoError(422, "INVALID_STATE", "Pending action has expired.")
    if action.status != "pending":
        raise RetaivoError(422, "INVALID_STATE", f"Pending action is in state '{action.status}'.")

    action.via = body.via
    action.utterance_id = body.utterance_id
    action.transcript = body.transcript
    action.status = "confirmed"
    action.resolved_at = datetime.now(UTC)

    claim = db.scalar(select(Claim).where(Claim.id == action.entity_id, Claim.shop_id == x_shop_id))
    if not claim:
        raise RetaivoError(404, "NOT_FOUND", f"Claim '{action.entity_id}' not found.")

    shop = db.scalar(select(Shop).where(Shop.id == x_shop_id))
    supplier = db.scalar(select(Supplier).where(Supplier.id == claim.supplier_id))
    photos = db.scalars(
        select(EvidencePhoto).where(EvidencePhoto.session_id == claim.session_id, EvidencePhoto.shop_id == x_shop_id)
    ).all()

    settings = get_settings()
    recon = json.loads(claim.reconciliation_json) if claim.reconciliation_json else {}
    claim.status = "approved"
    claim.approved_at = datetime.now(UTC)

    pdf_path = generate_claim_pdf(
        claim=claim,
        recon=recon,
        settings=settings,
        shop_name=shop.name if shop else x_shop_id,
        shop_address=shop.address if shop else "",
        supplier_name=supplier.name if supplier else claim.supplier_id,
        supplier_address=supplier.address if supplier else "",
        evidence_paths=[p.file_path for p in photos],
    )
    claim.pdf_path = str(pdf_path)

    session = db.scalar(
        select(ReceivingSession).where(
            ReceivingSession.id == claim.session_id, ReceivingSession.shop_id == x_shop_id
        )
    )
    if session:
        session.status = "closed"
        session.closed_at = datetime.now(UTC)

    audit_id = write_audit(
        db,
        x_shop_id,
        "owner",
        "claim_approved",
        "claim",
        claim.id,
        via=body.via,
        before={"status": "draft"},
        after={"status": "approved", "pdf_path": str(pdf_path), "utterance_id": body.utterance_id},
    )

    response = {
        "action": {"id": action.id, "status": "confirmed"},
        "claim": {
            "id": claim.id,
            "status": "approved",
            "pdf_url": f"/api/v1/claims/{claim.id}/pdf",
        },
        "session": {"id": claim.session_id, "status": "closed"},
        "audit_id": audit_id,
    }
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 200, response)
    db.commit()
    return response


@router.post("/{action_id}/reject")
async def reject_action(
    action_id: str,
    body: ActionDecisionRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/pending-actions/{action_id}/reject"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    action = db.scalar(
        select(PendingAction).where(
            PendingAction.id == action_id, PendingAction.shop_id == x_shop_id
        )
    )
    if not action:
        raise RetaivoError(404, "NOT_FOUND", f"Pending action '{action_id}' not found.")
    if _expire_if_needed(db, action):
        raise RetaivoError(422, "INVALID_STATE", "Pending action has expired.")
    if action.status != "pending":
        raise RetaivoError(422, "INVALID_STATE", f"Pending action is in state '{action.status}'.")

    action.status = "rejected"
    action.resolved_at = datetime.now(UTC)
    action.via = body.via
    action.utterance_id = body.utterance_id
    action.transcript = body.transcript

    audit_id = write_audit(
        db,
        x_shop_id,
        "owner",
        "claim_rejected",
        "claim",
        action.entity_id,
        via=body.via,
        after={"status": "draft", "action_status": "rejected"},
    )
    response = {
        "action": {"id": action.id, "status": "rejected"},
        "claim": {"id": action.entity_id, "status": "draft"},
        "audit_id": audit_id,
    }
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 200, response)
    db.commit()
    return response
