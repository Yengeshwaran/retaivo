"""Customer balance lookup with SQL ledger math and ambiguity detection."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.db import Customer, CustomerLedger, get_db
from app.core.errors import RetaivoError
from app.seed.loader import normalize_text

router = APIRouter(prefix="/customers", tags=["customers"])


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
    target = normalize_text(name)
    customers = db.scalars(select(Customer).where(Customer.shop_id == x_shop_id)).all()

    exact_matches: list[Customer] = []
    partial_matches: list[Customer] = []
    for customer in customers:
        name_norm = normalize_text(customer.name)
        aliases = [normalize_text(a) for a in json.loads(customer.aliases_json or "[]")]
        if target == name_norm:
            exact_matches.append(customer)
        elif target in name_norm or any(target == alias or target in alias for alias in aliases):
            partial_matches.append(customer)

    matches = exact_matches if len(exact_matches) == 1 else (exact_matches or partial_matches)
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

