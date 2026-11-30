"""System health, config, and demo reset endpoints."""

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import SUPPORTED_LANGUAGES, get_settings
from app.core.db import get_db
from app.core.errors import RetaivoError
from app.seed.loader import seed_from_workbook

router = APIRouter(tags=["system"])


@router.get("/health")
async def health() -> dict[str, object]:
    """Liveness check for Docker Compose and UI."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "demo_mode": settings.is_demo_mode,
        "version": settings.version,
    }


@router.get("/config")
async def config() -> dict[str, object]:
    """Return demo status, provider key booleans (never keys), and languages."""
    settings = get_settings()
    return {
        "demo_mode": settings.is_demo_mode,
        "providers": settings.provider_status(),
        "languages": SUPPORTED_LANGUAGES,
        "default_language": settings.default_language,
        "version": settings.version,
    }


@router.post("/demo/reset")
async def demo_reset(
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """Reload seed data when DEMO_MODE is active."""
    settings = get_settings()
    if not settings.is_demo_mode:
        raise RetaivoError(403, "INVALID_STATE", "Demo reset is only allowed when DEMO_MODE is active.")
    counts = seed_from_workbook(db, settings.samples_dir / "shop_seed.xlsx", reset=True)
    return {"status": "ok", "shop_id": x_shop_id, **counts}

