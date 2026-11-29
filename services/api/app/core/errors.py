"""Standard error envelope and stable error codes."""

from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse


ERROR_CODES = {
    "VALIDATION_ERROR",
    "NOT_FOUND",
    "AMBIGUOUS_CUSTOMER",
    "AMBIGUOUS_PRODUCT",
    "LOW_CONFIDENCE",
    "PROVIDER_UNAVAILABLE",
    "IDEMPOTENCY_MISMATCH",
    "INVALID_STATE",
    "CONFIRMATION_REQUIRED",
    "FILE_INVALID",
}


class RetaivoError(HTTPException):
    """Domain error serialized with the shared RETAIVO error envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details = details
        super().__init__(status_code=status_code, detail=message)


async def retaivo_error_handler(_request: Request, exc: RetaivoError) -> JSONResponse:
    """Format RetaivoError into {error: {code, message, details?}}."""
    error_body: dict[str, Any] = {"code": exc.code, "message": exc.message}
    if exc.details is not None:
        error_body["details"] = exc.details
    return JSONResponse(status_code=exc.status_code, content={"error": error_body})

