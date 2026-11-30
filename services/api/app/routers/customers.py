import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.db import Customer, CustomerLedger, get_db
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.core.ids import new_id
from app.seed.loader import normalize_text

try:
    from rapidfuzz import fuzz as _rf
except ImportError:
    _rf = None

router = APIRouter(prefix="/customers", tags=["customers"])


class LedgerEntryCreate(BaseModel):
    kind: str = Field(..., pattern="^(opening|credit_sale|payment)$")
    amount_paise: int = Field(..., ge=0)
    ref: str = Field(default="")
    source: str = Field(default="tap", pattern="^(voice|tap|import|extraction|system|seed)$")
    utterance_id: str | None = Field(default=None)


def _compute_balance(db: Session, shop_id: str, customer: Customer) -> dict:
    agg = db.execute(
        select(
            func.coalesce(
                func.sum(case((CustomerLedger.kind == "opening", CustomerLedger.amount_paise), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((CustomerLedger.kind == "credit_sale", CustomerLedger.amount_paise), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((CustomerLedger.kind == "payment", CustomerLedger.amount_paise), else_=0)), 0
            ),
        ).where(CustomerLedger.shop_id == shop_id, CustomerLedger.customer_id == customer.id)
    ).one()
    opening, credit, payments = int(agg[0]), int(agg[1]), int(agg[2])
    balance = opening + credit - payments

    rows = db.scalars(
        select(CustomerLedger)
        .where(CustomerLedger.shop_id == shop_id, CustomerLedger.customer_id == customer.id)
        .order_by(CustomerLedger.ts.desc(), CustomerLedger.id.desc())
        .limit(10)
    ).all()

    return {
        "customer": {"id": customer.id, "name": customer.name, "locality": customer.locality},
        "balance_paise": balance,
        "as_of": datetime.now(UTC).isoformat(timespec="seconds"),
        "breakdown": {
            "opening_paise": opening,
            "credit_sales_paise": credit,
            "payments_paise": payments,
        },
        "entries": [
            {
                "id": r.id,
                "kind": r.kind,
                "amount_paise": r.amount_paise,
                "ts": r.ts,
                "ref": r.ref,
                "source": r.source,
                **({"utterance_id": r.utterance_id} if r.utterance_id else {}),
            }
            for r in rows
        ],
        "speak": {"amount_rupees": balance // 100},
    }


def _fuzzy_score(a: str, b: str) -> int:
    if a == b:
        return 100
    if _rf is not None:
        return int(_rf.token_set_ratio(a, b))
    from difflib import SequenceMatcher
    return int(SequenceMatcher(None, a, b).ratio() * 100)


def _resolve_customers(db: Session, shop_id: str, name: str) -> list[Customer]:
    target = normalize_text(name)
    all_customers = db.scalars(select(Customer).where(Customer.shop_id == shop_id)).all()
    exact: list[Customer] = []
    partial: list[Customer] = []
    fuzzy: list[tuple[int, Customer]] = []
    for c in all_customers:
        name_norm = normalize_text(c.name)
        aliases = [normalize_text(a) for a in json.loads(c.aliases_json or "[]")]
        if target == name_norm:
            exact.append(c)
        elif target in aliases or target in name_norm or any(target in a for a in aliases):
            partial.append(c)
        else:
            best = max([_fuzzy_score(target, name_norm), *[_fuzzy_score(target, a) for a in aliases]])
            if best >= 75:
                fuzzy.append((best, c))

    if len(exact) == 1:
        return exact
    if exact:
        return exact
    if partial:
        return partial
    fuzzy.sort(key=lambda item: item[0], reverse=True)
    return [c for _s, c in fuzzy]


@router.get("/balance")
async def customer_balance_by_name(
    name: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    matches = _resolve_customers(db, x_shop_id, name)
    if not matches:
        raise RetaivoError(404, "NOT_FOUND", f"No customer matched '{name}'.")
    if len(matches) > 1:
        raise RetaivoError(
            409,
            "AMBIGUOUS_CUSTOMER",
            f"Multiple customers match '{name}'.",
            details={"candidates": [{"id": c.id, "name": c.name, "locality": c.locality} for c in matches]},
        )
    return _compute_balance(db, x_shop_id, matches[0])


@router.get("/{customer_id}/balance")
async def customer_balance_by_id(
    customer_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    customer = db.scalar(
        select(Customer).where(Customer.shop_id == x_shop_id, Customer.id == customer_id)
    )
    if not customer:
        raise RetaivoError(404, "NOT_FOUND", f"Customer '{customer_id}' not found.")
    return _compute_balance(db, x_shop_id, customer)


@router.post("/{customer_id}/ledger", status_code=201)
async def append_ledger_entry(
    customer_id: str,
    body: LedgerEntryCreate,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/customers/{customer_id}/ledger"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    customer = db.scalar(
        select(Customer).where(Customer.shop_id == x_shop_id, Customer.id == customer_id)
    )
    if not customer:
        raise RetaivoError(404, "NOT_FOUND", f"Customer '{customer_id}' not found.")

    entry_id = new_id("led")
    ts = datetime.now(UTC).isoformat(timespec="seconds")
    entry = CustomerLedger(
        id=entry_id,
        shop_id=x_shop_id,
        customer_id=customer_id,
        kind=body.kind,
        amount_paise=body.amount_paise,
        ts=ts,
        ref=body.ref,
        source=body.source,
        utterance_id=body.utterance_id,
        idempotency_key=x_idempotency_key,
    )
    db.add(entry)
    db.flush()
    balance_payload = _compute_balance(db, x_shop_id, customer)
    write_audit(
        db,
        x_shop_id,
        "owner",
        "ledger_entry_added",
        "customer_ledger",
        entry_id,
        via=body.source if body.source in ("voice", "tap") else "system",
        after={"customer_id": customer_id, "kind": body.kind, "amount_paise": body.amount_paise},
    )
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 201, balance_payload)
    db.commit()
    return balance_payload
