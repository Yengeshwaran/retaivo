import json

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import Supplier, SupplierPriceHistory, get_db
from app.routers.products import _score
from app.seed.loader import normalize_text

router = APIRouter(tags=["suppliers"])


@router.get("/suppliers/resolve")
async def resolve_suppliers(
    q: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    query_norm = normalize_text(q)
    suppliers = db.scalars(select(Supplier).where(Supplier.shop_id == x_shop_id)).all()
    candidates = []
    for s in suppliers:
        names = [s.name, *json.loads(s.aliases_json or "[]")]
        score = max(_score(query_norm, normalize_text(n)) for n in names)
        if score >= 60:
            candidates.append({"supplier_id": s.id, "name": s.name, "score": score})
    candidates.sort(key=lambda x: int(x["score"]), reverse=True)
    return {"query": q, "candidates": candidates[:3]}


@router.get("/price-history")
async def price_history(
    supplier_id: str = Query(...),
    product_id: str = Query(...),
    limit: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    rows = db.scalars(
        select(SupplierPriceHistory)
        .where(
            SupplierPriceHistory.shop_id == x_shop_id,
            SupplierPriceHistory.supplier_id == supplier_id,
            SupplierPriceHistory.product_id == product_id,
        )
        .order_by(SupplierPriceHistory.date.desc())
        .limit(limit)
    ).all()
    return {
        "supplier_id": supplier_id,
        "product_id": product_id,
        "entries": [
            {
                "rate_paise": r.rate_paise,
                "date": r.date,
                "source": r.source,
            }
            for r in rows
        ],
    }
