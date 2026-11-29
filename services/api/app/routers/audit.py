from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import AuditLog, get_db

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def get_audit(
    entity_id: str | None = Query(default=None),
    entity: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    q = select(AuditLog).where(AuditLog.shop_id == x_shop_id)
    if entity_id:
        q = q.where(AuditLog.entity_id == entity_id)
    if entity:
        q = q.where(AuditLog.entity == entity)
    rows = db.scalars(q.order_by(AuditLog.ts.desc()).limit(limit)).all()
    return {
        "entity_id": entity_id or "",
        "entries": [
            {
                "id": r.id,
                "ts": r.ts.isoformat() if r.ts else None,
                "actor": r.actor,
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "via": r.via if r.via in ("voice", "tap", "system") else "system",
            }
            for r in rows
        ],
    }
