"""Product alias resolution, supplier resolution, and keyterm selection."""

from difflib import SequenceMatcher
import json

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import POItem, Product, ProductAlias, PurchaseOrder, Supplier, get_db
from app.seed.loader import normalize_text

try:
    from rapidfuzz import fuzz as _rf_fuzz
except ImportError:  # pragma: no cover - fallback when rapidfuzz is not installed locally
    _rf_fuzz = None

router = APIRouter(tags=["products"])


def _similarity(query_norm: str, alias_norm: str) -> int:
    if query_norm == alias_norm:
        return 100
    if _rf_fuzz is not None:
        return int(_rf_fuzz.token_set_ratio(query_norm, alias_norm))
    if query_norm in alias_norm or alias_norm in query_norm:
        return 88
    return int(round(SequenceMatcher(None, query_norm, alias_norm).ratio() * 100))


@router.get("/products/resolve")
async def resolve_products(
    q: str = Query(..., min_length=1),
    supplier_id: str | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=5),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """Resolve spoken/typed product text against shop aliases with AUTO/ASK/NO_MATCH."""
    _ = supplier_id
    query_norm = normalize_text(q)
    products = {
        p.id: p for p in db.scalars(select(Product).where(Product.shop_id == x_shop_id, Product.active.is_(True))).all()
    }
    aliases = db.scalars(select(ProductAlias).where(ProductAlias.shop_id == x_shop_id)).all()

    best_by_product: dict[str, tuple[int, str]] = {}
    for alias in aliases:
        if alias.product_id not in products:
            continue
        score = _similarity(query_norm, alias.alias_norm)
        prev = best_by_product.get(alias.product_id)
        if prev is None or score > prev[0]:
            best_by_product[alias.product_id] = (score, alias.alias)

    for product_id, product in products.items():
        score = _similarity(query_norm, normalize_text(product.canonical_name))
        prev = best_by_product.get(product_id)
        if prev is None or score > prev[0]:
            best_by_product[product_id] = (score, product.canonical_name)

    ranked = sorted(best_by_product.items(), key=lambda item: item[1][0], reverse=True)[:limit]
    candidates = [
        {
            "product_id": pid,
            "name": products[pid].canonical_name,
            "score": score,
            "matched_alias": matched,
        }
        for pid, (score, matched) in ranked
        if score >= 50
    ]

    decision = "NO_MATCH"
    reason = "top score < 70"
    if candidates:
        top = candidates[0]["score"]
        second = candidates[1]["score"] if len(candidates) > 1 else 0
        gap = top - second
        if top >= 90 and (len(candidates) == 1 or gap >= 10):
            decision = "AUTO"
            reason = f"score {top} >= 90 with gap {gap}"
        elif top >= 70:
            decision = "ASK"
            reason = f"top-2 gap {gap} < 10" if top >= 90 else f"score {top} in 70-89"

    return {
        "query": q,
        "normalized": query_norm,
        "candidates": candidates,
        "decision": decision,
        "reason": reason,
        "thresholds": {"auto_min": 90, "min_gap": 10, "ask_min": 70},
    }


@router.get("/suppliers/resolve")
async def resolve_suppliers(
    q: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """Resolve supplier by spoken/typed name."""
    query_norm = normalize_text(q)
    suppliers = db.scalars(select(Supplier).where(Supplier.shop_id == x_shop_id)).all()
    candidates = []
    for supplier in suppliers:
        names = [supplier.name, *json.loads(supplier.aliases_json or "[]")]
        score = max(_similarity(query_norm, normalize_text(n)) for n in names)
        if score >= 60:
            candidates.append({"supplier_id": supplier.id, "name": supplier.name, "score": score})
    candidates.sort(key=lambda item: int(item["score"]), reverse=True)
    return {"query": q, "candidates": candidates[:3]}


@router.get("/voice/keyterms")
async def voice_keyterms(
    supplier_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """Return up to 50 recognition keyterms (<= 64 chars each) for STT session creation."""
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        cleaned = term.strip()[:64]
        key = cleaned.lower()
        if cleaned and key not in seen and len(ordered) < 50:
            seen.add(key)
            ordered.append(cleaned)

    if supplier_id:
        po_product_ids = db.scalars(
            select(POItem.product_id)
            .join(PurchaseOrder, PurchaseOrder.id == POItem.po_id)
            .where(PurchaseOrder.shop_id == x_shop_id, PurchaseOrder.supplier_id == supplier_id)
        ).all()
        for pid in po_product_ids:
            prod = db.get(Product, pid)
            if prod and prod.shop_id == x_shop_id:
                _add(prod.canonical_name)

    for supplier in db.scalars(select(Supplier).where(Supplier.shop_id == x_shop_id)).all():
        _add(supplier.name)

    for product in db.scalars(select(Product).where(Product.shop_id == x_shop_id, Product.active.is_(True))).all():
        _add(product.canonical_name)

    aliases = db.scalars(select(ProductAlias).where(ProductAlias.shop_id == x_shop_id)).all()
    for alias in aliases:
        _add(alias.alias)

    return {
        "keyterms": ordered,
        "total_aliases": len(aliases),
        "limit": 50,
        "max_term_chars": 64,
        "ranking": "current_invoice_or_po > supplier_products > best_sellers > recent_corrections",
    }

