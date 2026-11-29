from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.errors import RetaivoError, retaivo_error_handler
from app.routers import (
    audit,
    claims,
    customers,
    demo,
    documents,
    imports,
    pending_actions,
    products,
    receiving,
    suppliers,
    system,
)
from app.seed.loader import seed_from_workbook


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    factory = get_session_factory()
    with factory() as db:
        seed_from_workbook(db, settings.samples_dir / "shop_seed.xlsx", reset=False)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="RETAIVO Business API",
        version=settings.version,
        description="Deterministic SQLite business engine for RETAIVO Round 2.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_exception_handler(RetaivoError, retaivo_error_handler)

    app.add_api_route("/health", system.health_root, methods=["GET"], tags=["system"])
    app.include_router(system.router, prefix="/api/v1")
    app.include_router(demo.router, prefix="/api/v1")
    app.include_router(customers.router, prefix="/api/v1")
    app.include_router(products.router, prefix="/api/v1")
    app.include_router(suppliers.router, prefix="/api/v1")
    app.include_router(imports.router, prefix="/api/v1")
    app.include_router(documents.router, prefix="/api/v1")
    app.include_router(receiving.router, prefix="/api/v1")
    app.include_router(claims.router, prefix="/api/v1")
    app.include_router(pending_actions.router, prefix="/api/v1")
    app.include_router(audit.router, prefix="/api/v1")

    return app


app = create_app()
