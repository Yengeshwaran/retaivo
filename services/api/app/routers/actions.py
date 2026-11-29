import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import AuditLog, Claim, PendingAction, ReceivingSession, get_db
from app.core.errors import RetaivoError
from app.core.ids import new_id
from app.services.pdf import generate_claim_pdf
from app.core.config import get_settings

router = APIRouter(prefix="/actions", tags=["actions"])


def _expire_stale(db: Session, action: PendingAction) -> bool:
    if action.status == "pending" and datetime.now(UTC) > action.expires_at.replace(tzinfo=UTC):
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
        raise RetaivoError(404, "NOT_FOUND", f"Action '{action_id}' not found.")
    _expire_stale(db, action)
    return _action_response(action)


@router.post("/{action_id}/confirm")
async def confirm_action(
    action_id: str,
    body: dict,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    action = db.scalar(
        select(PendingAction).where(
            PendingAction.id == action_id, PendingAction.shop_id == x_shop_id
        )
    )
    if not action:
        raise RetaivoError(404, "NOT_FOUND", f"Action '{action_id}' not found.")

    if _expire_stale(db, action):
        raise RetaivoError(409, "INVALID_STATE", "Action has expired.")
    if action.status != "pending":
        raise RetaivoError(409, "INVALID_STATE", f"Action is in state '{action.status}'.")

    via = body.get("via", "tap")
    action.via = via
    action.utterance_id = body.get("utterance_id")
    action.transcript = body.get("transcript")
    action.status = "confirmed"
    action.resolved_at = datetime.now(UTC)

    if action.kind == "approve_claim":
        result = _approve_claim(db, x_shop_id, action)
        db.commit()
        return result

    db.commit()
    return _action_response(action)


@router.post("/{action_id}/reject")
async def reject_action(
    action_id: str,
    body: dict,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    action = db.scalar(
        select(PendingAction).where(
            PendingAction.id == action_id, PendingAction.shop_id == x_shop_id
        )
    )
    if not action:
        raise RetaivoError(404, "NOT_FOUND", f"Action '{action_id}' not found.")
    if _expire_stale(db, action):
        raise RetaivoError(409, "INVALID_STATE", "Action has expired.")
    if action.status != "pending":
        raise RetaivoError(409, "INVALID_STATE", f"Action is in state '{action.status}'.")

    action.status = "rejected"
    action.resolved_at = datetime.now(UTC)
    action.via = body.get("via", "tap")
    db.commit()
    return _action_response(action)


def _approve_claim(db: Session, shop_id: str, action: PendingAction) -> dict:
    claim = db.scalar(select(Claim).where(Claim.id == action.entity_id, Claim.shop_id == shop_id))
    if not claim:
        raise RetaivoError(404, "NOT_FOUND", f"Claim '{action.entity_id}' not found.")

    settings = get_settings()
    recon = json.loads(claim.reconciliation_json) if claim.reconciliation_json else {}
    pdf_path = generate_claim_pdf(claim, recon, settings)

    claim.status = "approved"
    claim.pdf_path = str(pdf_path)
    claim.approved_at = datetime.now(UTC)

    session = db.scalar(
        select(ReceivingSession).where(ReceivingSession.id == claim.session_id, ReceivingSession.shop_id == shop_id)
    )
    if session:
        session.status = "closed"
        session.closed_at = datetime.now(UTC)

    audit_id = new_id("aud")
    db.add(
        AuditLog(
            id=audit_id,
            shop_id=shop_id,
            actor="owner",
            action="claim_approved",
            entity="claim",
            entity_id=claim.id,
            after_json=json.dumps({"status": "approved", "pdf_path": str(pdf_path)}),
            via=action.via or "tap",
        )
    )

    return {
        "action": {"id": action.id, "status": "confirmed"},
        "claim": {
            "id": claim.id,
            "status": "approved",
            "pdf_url": f"/api/v1/claims/{claim.id}/pdf/download",
        },
        "session": {"id": claim.session_id, "status": "closed"},
        "audit_id": audit_id,
    }


def _action_response(action: PendingAction) -> dict:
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
