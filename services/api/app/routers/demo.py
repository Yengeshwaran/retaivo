from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.seed.loader import seed_from_workbook

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post("/reset")
async def demo_reset(
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    settings = get_settings()
    if not settings.is_demo_mode:
        raise RetaivoError(403, "INVALID_STATE", "Demo reset is only available in demo mode.")

    digest = request_digest({"shop_id": x_shop_id})
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/demo/reset", digest)
    if cached is not None:
        return cached

    result = seed_from_workbook(db, settings.samples_dir / "shop_seed.xlsx", reset=True)
    response = {
        "status": "ok",
        "shop_id": result.get("shop_id", x_shop_id),
        "seeded_products": result.get("seeded_products", 0),
        "seeded_customers": result.get("seeded_customers", 0),
    }
    write_audit(db, x_shop_id, "system", "demo_reset", "shop", x_shop_id, via="system", after=response)
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/demo/reset", digest, 200, response)
    db.commit()
    return response
