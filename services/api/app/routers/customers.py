"""Customer balance lookup with SQL ledger math and ambiguity detection."""

import json
import re
import unicodedata
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.db import Customer, CustomerLedger, get_db
from app.core.errors import RetaivoError
from app.core.translit import has_indic_script, phonetic_fold, transliterate_indic_to_latin

try:
    from rapidfuzz import fuzz as _rf_fuzz
except ImportError:  # pragma: no cover
    _rf_fuzz = None

router = APIRouter(prefix="/customers", tags=["customers"])

_POSSESSIVE_RE = re.compile(r"(?:'|’)s\b", flags=re.IGNORECASE)
_HARMLESS_PUNCT_RE = re.compile(r"[^\w\s]+", flags=re.UNICODE)


def normalize_customer_query(value: str) -> str:
    """Normalize case, Unicode NFC, possessive suffix, harmless punctuation, and whitespace."""
    normalized = unicodedata.normalize("NFC", value).strip().lower()
    normalized = _POSSESSIVE_RE.sub("", normalized)
    normalized = _HARMLESS_PUNCT_RE.sub(" ", normalized)
    return " ".join(normalized.split())


def _compute_balance_payload(db: Session, shop_id: str, customer: Customer) -> dict[str, object]:
    agg = db.execute(
        select(
            func.coalesce(
                func.sum(case((CustomerLedger.kind == "opening", CustomerLedger.amount_paise), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((CustomerLedger.kind == "credit_sale", CustomerLedger.amount_paise), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((CustomerLedger.kind == "payment", CustomerLedger.amount_paise), else_=0)),
                0,
            ),
        ).where(CustomerLedger.shop_id == shop_id, CustomerLedger.customer_id == customer.id)
    ).one()
    opening_paise, credit_sales_paise, payments_paise = int(agg[0]), int(agg[1]), int(agg[2])
    balance_paise = opening_paise + credit_sales_paise - payments_paise

    rows = db.scalars(
        select(CustomerLedger)
        .where(CustomerLedger.shop_id == shop_id, CustomerLedger.customer_id == customer.id)
        .order_by(CustomerLedger.ts.desc(), CustomerLedger.id.desc())
        .limit(5)
    ).all()

    return {
        "customer": {"id": customer.id, "name": customer.name, "locality": customer.locality},
        "balance_paise": balance_paise,
        "as_of": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "breakdown": {
            "opening_paise": opening_paise,
            "credit_sales_paise": credit_sales_paise,
            "payments_paise": payments_paise,
        },
        "entries": [
            {
                "id": row.id,
                "kind": row.kind,
                "amount_paise": row.amount_paise,
                "ts": row.ts,
                "ref": row.ref,
                "source": row.source,
            }
            for row in rows
        ],
        "speak": {"amount_rupees": balance_paise // 100},
    }


@router.get("/balance")
async def customer_balance_by_name(
    name: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """Resolve customer name scoped by X-Shop-Id; return 409 when ambiguous."""
    target = normalize_customer_query(name)
    if not target:
        raise RetaivoError(404, "NOT_FOUND", f"No customer matched '{name}'.")

    indic_query = has_indic_script(name)
    target_latin = normalize_customer_query(transliterate_indic_to_latin(name)) if indic_query else target
    target_folded = phonetic_fold(target_latin)

    customers = db.scalars(select(Customer).where(Customer.shop_id == x_shop_id)).all()

    exact_matches: list[Customer] = []
    partial_matches: list[Customer] = []
    phonetic_matches: list[Customer] = []
    for customer in customers:
        name_norm = normalize_customer_query(customer.name)
        locality_norm = normalize_customer_query(customer.locality or "")
        aliases = [
            alias_norm
            for raw_alias in json.loads(customer.aliases_json or "[]")
            if (alias_norm := normalize_customer_query(str(raw_alias)))
        ]
        if locality_norm:
            aliases.append(f"{name_norm} {locality_norm}".strip())

        candidates_norm = [name_norm, *aliases]
        if target == name_norm or (indic_query and target_latin == name_norm):
            exact_matches.append(customer)
        elif (
            any(target == c or target in c for c in candidates_norm)
            or (indic_query and target_latin and any(target_latin == c or target_latin in c for c in candidates_norm))
        ):
            partial_matches.append(customer)
        elif indic_query and target_folded:
            folded_candidates = [phonetic_fold(c) for c in candidates_norm if c]
            if any(target_folded == fc or target_folded in fc for fc in folded_candidates):
                phonetic_matches.append(customer)
            elif _rf_fuzz is not None and folded_candidates:
                best_ratio = max(
                    int(_rf_fuzz.ratio(target_folded, fc))
                    for fc in folded_candidates
                )
                # Also compare token-level similarity for single-word Indic queries (e.g. லட்சுமி -> lakshmi)
                target_tokens = target_folded.split()
                if len(target_tokens) == 1:
                    name_tokens = phonetic_fold(name_norm).split()
                    if name_tokens:
                        best_ratio = max(
                            best_ratio,
                            max(int(_rf_fuzz.ratio(target_tokens[0], nt)) for nt in name_tokens),
                        )
                if best_ratio >= 80:
                    phonetic_matches.append(customer)

    matches = (
        exact_matches
        if len(exact_matches) == 1
        else (exact_matches or partial_matches or phonetic_matches)
    )
    if not matches:
        raise RetaivoError(404, "NOT_FOUND", f"No customer matched '{name}'.")
    if len(matches) > 1:
        raise RetaivoError(
            409,
            "AMBIGUOUS_CUSTOMER",
            f"Multiple customers match '{name}'.",
            details={
                "candidates": [
                    {"id": c.id, "name": c.name, "locality": c.locality}
                    for c in matches
                ]
            },
        )
    return _compute_balance_payload(db, x_shop_id, matches[0])


@router.get("/{customer_id}/balance")
async def customer_balance_by_id(
    customer_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict[str, object]:
    """Fetch customer balance by exact ID scoped by X-Shop-Id."""
    customer = db.scalar(
        select(Customer).where(Customer.shop_id == x_shop_id, Customer.id == customer_id)
    )
    if not customer:
        raise RetaivoError(404, "NOT_FOUND", f"Customer '{customer_id}' not found.")
    return _compute_balance_payload(db, x_shop_id, customer)

