"""Seed loader reading samples/shop_seed.xlsx into SQLite."""

import json
import unicodedata
from pathlib import Path

import openpyxl
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import (
    Customer,
    CustomerLedger,
    POItem,
    Product,
    ProductAlias,
    PurchaseOrder,
    Shop,
    Supplier,
    SupplierPriceHistory,
)


def normalize_text(value: str) -> str:
    """Lowercase, Unicode-NFC normalize, and collapse whitespace."""
    return " ".join(unicodedata.normalize("NFC", value).strip().lower().split())


def _sheet_rows(wb: openpyxl.Workbook, name: str) -> list[dict[str, object]]:
    if name not in wb.sheetnames:
        return []
    ws = wb[name]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(col) for col in rows[0]]
    return [dict(zip(headers, row, strict=False)) for row in rows[1:] if any(cell is not None for cell in row)]


def seed_from_workbook(db: Session, workbook_path: Path, reset: bool = False) -> dict[str, int]:
    """Load shop seed data if shops table is empty, or reload when reset=True."""
    existing = db.scalar(select(Shop.id).limit(1))
    if existing and not reset:
        product_count = len(db.scalars(select(Product.id)).all())
        customer_count = len(db.scalars(select(Customer.id)).all())
        return {"seeded_products": product_count, "seeded_customers": customer_count}

    if reset:
        for model in (
            POItem,
            PurchaseOrder,
            SupplierPriceHistory,
            Supplier,
            CustomerLedger,
            Customer,
            ProductAlias,
            Product,
            Shop,
        ):
            db.execute(delete(model))
        db.commit()

    if not workbook_path.exists():
        return {"seeded_products": 0, "seeded_customers": 0}

    wb = openpyxl.load_workbook(workbook_path, data_only=True)
    shop_rows = _sheet_rows(wb, "Shop")
    shop_id = str(shop_rows[0]["shop_id"]) if shop_rows else "shop_demo"
    for row in shop_rows:
        db.add(
            Shop(
                id=str(row["shop_id"]),
                name=str(row["name"]),
                language=str(row.get("language") or "ta-IN"),
                timezone=str(row.get("timezone") or "Asia/Kolkata"),
            )
        )

    products = _sheet_rows(wb, "Products")
    for row in products:
        db.add(
            Product(
                id=str(row["product_id"]),
                shop_id=shop_id,
                canonical_name=str(row["canonical_name"]),
                brand=str(row["brand"]),
                pack_size=str(row["pack_size"]),
                unit=str(row["unit"]),
                mrp_paise=int(row["mrp_paise"]),
                active=True,
            )
        )

    for row in _sheet_rows(wb, "Aliases"):
        alias_text = str(row["alias"])
        db.add(
            ProductAlias(
                id=str(row["alias_id"]),
                shop_id=shop_id,
                product_id=str(row["product_id"]),
                alias=alias_text,
                alias_norm=normalize_text(alias_text),
                language=str(row.get("language") or "en-IN"),
                source=str(row.get("source") or "seed"),
                hits=0,
            )
        )

    customers = _sheet_rows(wb, "Customers")
    for row in customers:
        aliases_raw = str(row.get("aliases") or "")
        aliases = [part.strip() for part in aliases_raw.split(";") if part.strip()]
        db.add(
            Customer(
                id=str(row["customer_id"]),
                shop_id=str(row.get("shop_id") or shop_id),
                name=str(row["name"]),
                locality=str(row.get("locality") or ""),
                aliases_json=json.dumps(aliases, ensure_ascii=False),
            )
        )

    for row in _sheet_rows(wb, "CustomerLedger"):
        db.add(
            CustomerLedger(
                id=str(row["ledger_id"]),
                shop_id=shop_id,
                customer_id=str(row["customer_id"]),
                kind=str(row["kind"]),
                amount_paise=int(row["amount_paise"]),
                ts=str(row["ts"]),
                ref=str(row.get("ref") or ""),
                source=str(row.get("source") or "seed"),
            )
        )

    for row in _sheet_rows(wb, "Suppliers"):
        aliases_raw = str(row.get("aliases") or "")
        aliases = [part.strip() for part in aliases_raw.split(";") if part.strip()]
        db.add(
            Supplier(
                id=str(row["supplier_id"]),
                shop_id=str(row.get("shop_id") or shop_id),
                name=str(row["name"]),
                aliases_json=json.dumps(aliases, ensure_ascii=False),
            )
        )

    for row in _sheet_rows(wb, "SupplierPriceHistory"):
        db.add(
            SupplierPriceHistory(
                id=str(row["history_id"]),
                shop_id=shop_id,
                supplier_id=str(row["supplier_id"]),
                product_id=str(row["product_id"]),
                rate_paise=int(row["rate_paise"]),
                date=str(row["date"]),
                source=str(row["source"]),
            )
        )

    for row in _sheet_rows(wb, "PurchaseOrders"):
        db.add(
            PurchaseOrder(
                id=str(row["po_id"]),
                shop_id=shop_id,
                supplier_id=str(row["supplier_id"]),
                date=str(row["date"]),
                status=str(row.get("status") or "confirmed"),
            )
        )

    for row in _sheet_rows(wb, "POItems"):
        db.add(
            POItem(
                id=str(row["po_item_id"]),
                shop_id=shop_id,
                po_id=str(row["po_id"]),
                product_id=str(row["product_id"]),
                qty=int(row["qty"]),
                unit=str(row["unit"]),
                rate_paise=int(row["rate_paise"]),
            )
        )

    db.commit()
    return {"seeded_products": len(products), "seeded_customers": len(customers)}

