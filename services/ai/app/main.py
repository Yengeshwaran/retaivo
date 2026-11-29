"""FastAPI application entry point for the RETAIVO AI service."""

from fastapi import FastAPI
from pydantic import BaseModel

from app.config import get_settings


class HealthResponse(BaseModel):
    """Public, non-sensitive service health payload."""

    status: str
    service: str
    environment: str


settings = get_settings()

app = FastAPI(
    title="RETAIVO AI Service",
    version="0.1.0",
    description="AI and voice integration boundary for RETAIVO.",
)


@app.get("/health", response_model=HealthResponse, tags=["health"])
async def health() -> HealthResponse:
    """Report that the service process is running."""

    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
    )
