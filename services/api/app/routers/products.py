import json
import re

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import POItem, Product, ProductAlias, PurchaseOrder, Supplier, get_db
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.core.ids import new_id
from app.seed.loader import normalize_text

try:
    from rapidfuzz import fuzz as _rf
except ImportError:
    _rf = None

router = APIRouter(tags=["products"])

PACK_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gm|gram|l|ltr|litre|liter|ml|pc|pcs|pack|bar)\b", re.IGNORECASE)

UNIT_CANONICAL = {
    "kg": "kg",
    "kilo": "kg",
    "g": "g",
    "gm": "g",
    "gram": "g",
    "l": "l",
    "ltr": "l",
    "litre": "l",
    "liter": "l",
    "ml": "ml",
    "pc": "pc",
    "pcs": "pc",
    "pack": "pack",
    "bar": "bar",
}


class AliasCreateRequest(BaseModel):
    alias: str = Field(..., min_length=1)
    language: str = Field(default="en-IN")
    source: str = Field(default="owner_correction")


def _extract_pack_size(text: str) -> tuple[str, str] | None:
    m = PACK_PATTERN.search(text)
    if not m:
        return None
    val = m.group(1)
    unit = UNIT_CANONICAL.get(m.group(2).lower(), m.group(2).lower())
    return val, unit


def _score(a: str, b: str) -> int:
    if a == b:
        return 100
    if _rf is not None:
        return int(_rf.token_set_ratio(a, b))
    if a in b or b in a:
        return 85
    from difflib import SequenceMatcher
    return int(SequenceMatcher(None, a, b).ratio() * 100)


def resolve_product_candidates(
    db: Session,
    shop_id: str,
    q: str,
    supplier_id: str | None = None,
    limit: int = 3,
) -> dict:
    query_norm = normalize_text(q)
    query_pack = _extract_pack_size(q)

    products = {
        p.id: p
        for p in db.scalars(
            select(Product).where(Product.shop_id == shop_id, Product.active.is_(True))
        ).all()
    }
    aliases = db.scalars(select(ProductAlias).where(ProductAlias.shop_id == shop_id)).all()

    supplier_product_ids: set[str] = set()
    if supplier_id:
        supplier_product_ids = set(
            db.scalars(
                select(POItem.product_id)
                .join(PurchaseOrder, POItem.po_id == PurchaseOrder.id)
                .where(PurchaseOrder.supplier_id == supplier_id, POItem.shop_id == shop_id)
            ).all()
        )

    best: dict[str, tuple[int, str]] = {}
    for alias in aliases:
        if alias.product_id not in products:
            continue
        s = _score(query_norm, alias.alias_norm)
        if best.get(alias.product_id, (0,))[0] < s:
            best[alias.product_id] = (s, alias.alias)

    for pid, p in products.items():
        s = _score(query_norm, normalize_text(p.canonical_name))
        if best.get(pid, (0,))[0] < s:
            best[pid] = (s, p.canonical_name)

    adjusted: list[tuple[str, int, str]] = []
    for pid, (base_score, matched) in best.items():
        score = base_score
        p = products[pid]
        prod_pack = _extract_pack_size(p.pack_size)
        if query_pack and prod_pack:
            if query_pack == prod_pack:
                score = min(100, score + 8)
            else:
                score = max(0, score - 22)
        if supplier_product_ids and pid in supplier_product_ids and score >= 60:
            score = min(100, score + 3)
        adjusted.append((pid, score, matched))

    adjusted.sort(key=lambda x: x[1], reverse=True)
    ranked = adjusted[:limit]
    candidates = [
        {
            "product_id": pid,
            "name": products[pid].canonical_name,
            "score": score,
            "matched_alias": matched,
            "unit": products[pid].unit,
            "pack_size": products[pid].pack_size,
        }
        for pid, score, matched in ranked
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


@router.get("/products/resolve")
async def resolve_products(
    q: str = Query(..., min_length=1),
    supplier_id: str | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=5),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    return resolve_product_candidates(db, x_shop_id, q, supplier_id, limit)


@router.post("/products/{product_id}/aliases", status_code=201)
async def add_product_alias(
    product_id: str,
    body: AliasCreateRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/products/{product_id}/aliases"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    product = db.scalar(
        select(Product).where(Product.shop_id == x_shop_id, Product.id == product_id)
    )
    if not product:
        raise RetaivoError(404, "NOT_FOUND", f"Product '{product_id}' not found.")

    alias_text = body.alias.strip()
    alias_norm = normalize_text(alias_text)
    if not alias_norm:
        raise RetaivoError(422, "VALIDATION_ERROR", "alias is required.")

    duplicate = db.scalar(
        select(ProductAlias).where(
            ProductAlias.shop_id == x_shop_id,
            ProductAlias.product_id == product_id,
            ProductAlias.alias_norm == alias_norm,
        )
    )
    if duplicate:
        raise RetaivoError(409, "INVALID_STATE", f"Alias '{alias_text}' already exists for product.")

    alias_id = new_id("als")
    alias = ProductAlias(
        id=alias_id,
        shop_id=x_shop_id,
        product_id=product_id,
        alias=alias_text,
        alias_norm=alias_norm,
        language=body.language,
        source=body.source,
        hits=0,
    )
    db.add(alias)
    response = {
        "alias_id": alias_id,
        "product_id": product_id,
        "alias": alias_text,
        "alias_norm": alias_norm,
        "language": body.language,
        "source": body.source,
    }
    write_audit(db, x_shop_id, "owner", "alias_added", "product_alias", alias_id, via="tap", after=response)
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 201, response)
    db.commit()
    return response


@router.get("/voice/keyterms")
async def voice_keyterms(
    supplier_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        t = term.strip()[:64]
        k = t.lower()
        if t and k not in seen and len(ordered) < 50:
            seen.add(k)
            ordered.append(t)

    if supplier_id:
        sup = db.scalar(select(Supplier).where(Supplier.shop_id == x_shop_id, Supplier.id == supplier_id))
        if sup:
            _add(sup.name)
            for a in json.loads(sup.aliases_json or "[]"):
                _add(a)

        po_product_ids = db.scalars(
            select(POItem.product_id)
            .join(PurchaseOrder, POItem.po_id == PurchaseOrder.id)
            .where(PurchaseOrder.supplier_id == supplier_id, POItem.shop_id == x_shop_id)
        ).all()
        for pid in po_product_ids:
            p = db.scalar(select(Product).where(Product.id == pid))
            if p:
                _add(p.canonical_name)
            aliases = db.scalars(
                select(ProductAlias).where(
                    ProductAlias.shop_id == x_shop_id, ProductAlias.product_id == pid
                )
            ).all()
            for a in sorted(aliases, key=lambda x: x.hits, reverse=True):
                _add(a.alias)

    aliases_all = db.scalars(
        select(ProductAlias)
        .where(ProductAlias.shop_id == x_shop_id)
        .order_by(ProductAlias.hits.desc())
    ).all()
    for a in aliases_all:
        _add(a.alias)

    products_all = db.scalars(
        select(Product).where(Product.shop_id == x_shop_id, Product.active.is_(True))
    ).all()
    for p in products_all:
        _add(p.canonical_name)

    return {
        "keyterms": ordered,
        "total_aliases": len(aliases_all),
        "limit": 50,
        "max_term_chars": 64,
        "ranking": "supplier_po_then_hits",
    }
