"""Product alias resolution, supplier resolution, and keyterm selection."""

from difflib import SequenceMatcher
import json
import re
import unicodedata

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import POItem, Product, ProductAlias, PurchaseOrder, Supplier, get_db
from app.core.translit import has_indic_script, phonetic_fold, transliterate_indic_to_latin
from app.seed.loader import normalize_text

try:
    from rapidfuzz import fuzz as _rf_fuzz
except ImportError:  # pragma: no cover - fallback when rapidfuzz is not installed locally
    _rf_fuzz = None

_POSSESSIVE_RE = re.compile(r"(?:'|’)s\b", flags=re.IGNORECASE)
_PUNCT_RE = re.compile(r"[^\w\s]+", flags=re.UNICODE)
_UNIT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(\d+)\s*(?:ml|millilitres?|milliliters?)\b", flags=re.IGNORECASE), r"\1 ml"),
    (re.compile(r"\b(\d+)\s*(?:l|ltrs?|litres?|liters?|lt)\b", flags=re.IGNORECASE), r"\1 l"),
    (re.compile(r"\b(\d+)\s*(?:kg|kgs?|kilos?|kilograms?)\b", flags=re.IGNORECASE), r"\1 kg"),
    (re.compile(r"\b(\d+)\s*(?:g|gm|gms|grams?)\b", flags=re.IGNORECASE), r"\1 g"),
)
_UNIT_STOP_TOKENS = frozenset({"ml", "l", "kg", "g", "pouch", "pack", "bottle", "can", "bag", "jar", "box", "bar", "tube", "carton", "the", "one", "of"})


def normalize_product_text(value: str) -> str:
    """Normalize case, Unicode NFC, possessives, punctuation, and pack-size units."""
    text = unicodedata.normalize("NFC", value).strip().lower()
    text = _POSSESSIVE_RE.sub("", text)
    text = _PUNCT_RE.sub(" ", text)
    for pattern, repl in _UNIT_PATTERNS:
        text = pattern.sub(repl, text)
    return " ".join(text.split())

router = APIRouter(tags=["products"])


@router.get("/products")
async def list_products(
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """List active shop products and their stored aliases scoped by X-Shop-Id."""
    products = db.scalars(
        select(Product)
        .where(Product.shop_id == x_shop_id, Product.active.is_(True))
        .order_by(Product.id.asc())
    ).all()
    alias_rows = db.scalars(
        select(ProductAlias)
        .where(ProductAlias.shop_id == x_shop_id)
        .order_by(ProductAlias.id.asc())
    ).all()
    aliases_by_product: dict[str, list[str]] = {}
    for row in alias_rows:
        aliases_by_product.setdefault(row.product_id, []).append(row.alias)

    query_norm = normalize_text(q) if q else ""
    items: list[dict[str, object]] = []
    for product in products:
        aliases = aliases_by_product.get(product.id, [])
        if query_norm:
            haystack = " ".join(
                [
                    normalize_text(product.canonical_name),
                    normalize_text(product.brand),
                    normalize_text(product.pack_size),
                    *(normalize_text(alias) for alias in aliases),
                ]
            )
            if query_norm not in haystack:
                continue
        items.append(
            {
                "id": product.id,
                "canonical_name": product.canonical_name,
                "brand": product.brand,
                "pack_size": product.pack_size,
                "unit": product.unit,
                "mrp_paise": product.mrp_paise,
                "aliases": aliases,
            }
        )

    return {"shop_id": x_shop_id, "products": items}


@router.get("/suppliers")
async def list_suppliers(
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """List shop suppliers and their stored aliases scoped by X-Shop-Id."""
    suppliers = db.scalars(
        select(Supplier).where(Supplier.shop_id == x_shop_id).order_by(Supplier.id.asc())
    ).all()
    query_norm = normalize_text(q) if q else ""
    items: list[dict[str, object]] = []
    for supplier in suppliers:
        aliases = [str(alias) for alias in json.loads(supplier.aliases_json or "[]")]
        if query_norm:
            haystack = " ".join([normalize_text(supplier.name), *(normalize_text(a) for a in aliases)])
            if query_norm not in haystack:
                continue
        items.append(
            {
                "id": supplier.id,
                "name": supplier.name,
                "aliases": aliases,
            }
        )

    return {"shop_id": x_shop_id, "suppliers": items}


def _similarity(query_norm: str, alias_norm: str) -> int:
    if not query_norm or not alias_norm:
        return 0
    if query_norm == alias_norm:
        return 100
    if _rf_fuzz is not None:
        base = int(_rf_fuzz.token_set_ratio(query_norm, alias_norm))
        # Guard against unit-only false positives (e.g. "1 l milk" matching "fortune oil 1 l"):
        # require non-numeric, non-unit query words to have phonetic/fuzzy presence in target.
        q_words = [
            tok for tok in query_norm.split()
            if not tok.isdigit() and tok not in _UNIT_STOP_TOKENS
        ]
        t_words = alias_norm.split()
        if q_words and t_words:
            q_folded = [phonetic_fold(w) for w in q_words]
            t_folded = [phonetic_fold(w) for w in t_words]
            matched_words = sum(
                1
                for qw in q_folded
                if any(
                    qw == tw or (len(qw) >= 3 and (qw in tw or int(_rf_fuzz.ratio(qw, tw)) >= 78))
                    for tw in t_folded
                )
            )
            if matched_words == 0:
                return min(base, 45)
            coverage = matched_words / len(q_words)
            if coverage < 1.0:
                base = int(round(base * (0.55 + 0.45 * coverage)))
            elif base < 92:
                # Boost minor phonetic transcription variants (e.g. "Avin milk" -> "Aavin Blue Milk")
                base = max(base, 94)
        return base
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
    """Resolve spoken/typed product text against shop catalogue and aliases with AUTO/ASK/NO_MATCH."""
    _ = supplier_id
    query_norm = normalize_product_text(q)
    indic_query = has_indic_script(q)
    query_latin = normalize_product_text(transliterate_indic_to_latin(q)) if indic_query else query_norm

    products = {
        p.id: p for p in db.scalars(select(Product).where(Product.shop_id == x_shop_id, Product.active.is_(True))).all()
    }
    aliases = db.scalars(select(ProductAlias).where(ProductAlias.shop_id == x_shop_id)).all()

    exact_match_pids: set[str] = set()
    best_by_product: dict[str, tuple[int, str]] = {}
    for alias in aliases:
        if alias.product_id not in products:
            continue
        alias_norm = normalize_product_text(alias.alias)
        if query_norm == alias_norm:
            exact_match_pids.add(alias.product_id)
        score = _similarity(query_norm, alias_norm)
        if indic_query and not has_indic_script(alias.alias):
            score = max(score, _similarity(query_latin, alias_norm))
        prev = best_by_product.get(alias.product_id)
        if prev is None or score > prev[0]:
            best_by_product[alias.product_id] = (score, alias.alias)

    for product_id, product in products.items():
        canonical_norm = normalize_product_text(product.canonical_name)
        if query_norm == canonical_norm:
            exact_match_pids.add(product_id)
        brand_pack_norm = normalize_product_text(f"{product.brand} {product.pack_size} {product.unit}")
        score = max(
            _similarity(query_norm, canonical_norm),
            _similarity(query_norm, brand_pack_norm),
        )
        if indic_query:
            score = max(
                score,
                _similarity(query_latin, canonical_norm),
                _similarity(query_latin, brand_pack_norm),
            )
        prev = best_by_product.get(product_id)
        if prev is None or score > prev[0]:
            best_by_product[product_id] = (score, product.canonical_name)

    ranked = sorted(best_by_product.items(), key=lambda item: (item[1][0], products[item[0]].id), reverse=True)[:limit]
    candidates = [
        {
            "product_id": pid,
            "name": products[pid].canonical_name,
            "brand": products[pid].brand,
            "pack_size": products[pid].pack_size,
            "unit": products[pid].unit,
            "mrp_paise": products[pid].mrp_paise,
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
        if len(exact_match_pids) == 1 and candidates[0]["product_id"] in exact_match_pids:
            decision = "AUTO"
            reason = "exact unique canonical or alias match"
        elif top >= 90 and (len(candidates) == 1 or gap >= 10):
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

