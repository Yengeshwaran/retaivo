import json
from pathlib import Path

from fastapi import APIRouter, Depends, Header
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import Claim, get_db
from app.core.errors import RetaivoError
from app.services.reconciliation import DISCLAIMER

router = APIRouter(prefix="/claims", tags=["claims"])


@router.get("/{claim_id}")
async def get_claim(
    claim_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    claim = db.scalar(
        select(Claim).where(Claim.id == claim_id, Claim.shop_id == x_shop_id)
    )
    if not claim:
        raise RetaivoError(404, "NOT_FOUND", f"Claim '{claim_id}' not found.")
    sources = json.loads(claim.sources_json) if claim.sources_json else []
    return {
        "claim_id": claim.id,
        "status": claim.status,
        "pdf_url": f"/api/v1/claims/{claim.id}/pdf",
        "title": "Potential Supplier Discrepancy Report - Draft for Supplier Review",
        "disclaimer": DISCLAIMER,
        "sources": sources,
        "total_potential_paise": claim.total_potential_paise,
    }


@router.get("/{claim_id}/pdf")
async def get_claim_pdf(
    claim_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> FileResponse:
    claim = db.scalar(
        select(Claim).where(Claim.id == claim_id, Claim.shop_id == x_shop_id)
    )
    if not claim:
        raise RetaivoError(404, "NOT_FOUND", f"Claim '{claim_id}' not found.")
    if claim.status != "approved" or not claim.pdf_path:
        raise RetaivoError(409, "INVALID_STATE", "Claim PDF is only available after owner approval.")
    path = Path(claim.pdf_path)
    if not path.exists():
        raise RetaivoError(404, "NOT_FOUND", "Generated PDF file not found.")
    return FileResponse(
        path=path,
        media_type="application/pdf",
        filename=f"{claim.id}.pdf",
    )
