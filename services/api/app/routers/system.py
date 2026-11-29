from datetime import UTC, datetime

from fastapi import APIRouter

from app.core.config import SUPPORTED_LANGUAGES, get_settings

router = APIRouter(tags=["system"])


@router.get("/health")
async def health_v1() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "retaivo-api",
        "version": settings.version,
        "demo_mode": settings.is_demo_mode,
        "ts": datetime.now(UTC).isoformat(),
    }


@router.get("/config")
async def config() -> dict:
    settings = get_settings()
    return {
        "demo_mode": settings.is_demo_mode,
        "providers": settings.provider_status(),
        "languages": SUPPORTED_LANGUAGES,
        "default_language": settings.default_language,
        "version": settings.version,
    }


def health_root() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "retaivo-api",
        "demo_mode": settings.is_demo_mode,
        "ts": datetime.now(UTC).isoformat(),
    }
