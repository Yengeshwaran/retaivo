import hashlib
import json
from typing import Any

from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import AuditLog, IdempotencyRecord
from app.core.errors import RetaivoError
from app.core.ids import new_id


def request_digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def check_idempotency(
    db: Session,
    shop_id: str,
    key: str | None,
    method: str,
    path: str,
    digest: str,
) -> JSONResponse | None:
    if not key:
        return None
    record = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.shop_id == shop_id,
            IdempotencyRecord.key == key,
        )
    )
    if not record:
        return None
    if record.method != method or record.path != path or record.request_hash != digest:
        raise RetaivoError(
            409,
            "IDEMPOTENCY_MISMATCH",
            "Idempotency-Key reused with different request parameters.",
        )
    return JSONResponse(status_code=record.status_code, content=json.loads(record.response_json))


def save_idempotency(
    db: Session,
    shop_id: str,
    key: str | None,
    method: str,
    path: str,
    digest: str,
    status_code: int,
    payload: Any,
) -> None:
    if not key:
        return
    existing = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.shop_id == shop_id,
            IdempotencyRecord.key == key,
        )
    )
    if existing:
        return
    db.add(
        IdempotencyRecord(
            id=new_id("idm"),
            shop_id=shop_id,
            key=key,
            method=method,
            path=path,
            request_hash=digest,
            status_code=status_code,
            response_json=json.dumps(payload, default=str),
        )
    )


def write_audit(
    db: Session,
    shop_id: str,
    actor: str,
    action: str,
    entity: str,
    entity_id: str,
    via: str = "system",
    before: Any = None,
    after: Any = None,
) -> str:
    audit_id = new_id("aud")
    db.add(
        AuditLog(
            id=audit_id,
            shop_id=shop_id,
            actor=actor,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before_json=json.dumps(before, default=str) if before is not None else None,
            after_json=json.dumps(after, default=str) if after is not None else None,
            via=via,
        )
    )
    return audit_id
