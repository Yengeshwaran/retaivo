import json
import re
import unicodedata
from pathlib import Path

import openpyxl
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import (
    AuditLog,
    Claim,
    Customer,
    CustomerLedger,
    Document,
    EvidencePhoto,
    IdempotencyRecord,
    ImportRecord,
    InvoiceLine,
    POItem,
    PendingAction,
    Product,
    ProductAlias,
    PurchaseOrder,
    ReceivingSession,
    ReceivedItem,
    Shop,
    Supplier,
    SupplierPriceHistory,
)

DEFAULT_PRODUCTS = [
    ("prd_01", "Aavin Blue Milk 500 ml", "Aavin", "500 ml", "pouch", 2400),
    ("prd_02", "Amul Taaza Milk 1 L", "Amul", "1 L", "carton", 7200),
    ("prd_03", "Amul Butter 100 g", "Amul", "100 g", "pack", 6000),
    ("prd_04", "Idhayam Gingelly Oil 1 L", "Idhayam", "1 L", "bottle", 36500),
    ("prd_05", "Gold Winner Sunflower Oil 1 L", "Gold Winner", "1 L", "pouch", 14500),
    ("prd_06", "Gold Winner Sunflower Oil 5 L", "Gold Winner", "5 L", "can", 71000),
    ("prd_07", "Fortune Sunlite Refined Oil 1 L", "Fortune", "1 L", "bottle", 11000),
    ("prd_08", "Fortune Sunlite Refined Oil 5 L", "Fortune", "5 L", "can", 54000),
    ("prd_09", "Saffola Gold Oil 1 L", "Saffola", "1 L", "pouch", 19500),
    ("prd_10", "Tata Salt 1 kg", "Tata", "1 kg", "pack", 2800),
    ("prd_11", "Tide Plus Detergent 1 kg", "Tide", "1 kg", "pack", 13500),
    ("prd_12", "Surf Excel 1 kg", "Surf Excel", "1 kg", "pack", 12000),
    ("prd_13", "Aashirvaad Atta 5 kg", "Aashirvaad", "5 kg", "bag", 31000),
    ("prd_14", "Aashirvaad Atta 1 kg", "Aashirvaad", "1 kg", "pack", 6800),
    ("prd_15", "Pillsbury Chakki Atta 5 kg", "Pillsbury", "5 kg", "bag", 29500),
    ("prd_16", "India Gate Basmati Rice 1 kg", "India Gate", "1 kg", "pack", 14000),
    ("prd_17", "Ponni Boiled Rice 5 kg", "Ponni", "5 kg", "bag", 34000),
    ("prd_18", "Udhayam Toor Dal 1 kg", "Udhayam", "1 kg", "pack", 18500),
    ("prd_19", "Tata Sampann Moong Dal 1 kg", "Tata Sampann", "1 kg", "pack", 17000),
    ("prd_20", "MTR Sambar Powder 200 g", "MTR", "200 g", "pack", 9500),
    ("prd_21", "Aachi Turmeric Powder 100 g", "Aachi", "100 g", "pack", 4200),
    ("prd_22", "Sakthi Chilli Powder 200 g", "Sakthi", "200 g", "pack", 8800),
    ("prd_23", "Bru Instant Coffee 100 g", "Bru", "100 g", "jar", 22000),
    ("prd_24", "3 Roses Tea Dust 250 g", "3 Roses", "250 g", "pack", 18000),
    ("prd_25", "Taj Mahal Tea 250 g", "Taj Mahal", "250 g", "box", 19500),
    ("prd_26", "Parle-G Gold Biscuits 100 g", "Parle", "100 g", "pack", 1000),
    ("prd_27", "Britannia Good Day Butter 100 g", "Britannia", "100 g", "pack", 2500),
    ("prd_28", "Maggi 2-Minute Noodles 280 g", "Maggi", "280 g", "pack", 5600),
    ("prd_29", "Kissan Mixed Fruit Jam 500 g", "Kissan", "500 g", "jar", 17500),
    ("prd_30", "Horlicks Classic Malt 500 g", "Horlicks", "500 g", "jar", 27500),
    ("prd_31", "Colgate Strong Teeth 200 g", "Colgate", "200 g", "tube", 11500),
    ("prd_32", "Lifebuoy Total Soap 125 g", "Lifebuoy", "125 g", "bar", 3600),
    ("prd_33", "Hamam Neem Soap 150 g", "Hamam", "150 g", "bar", 4800),
    ("prd_34", "Vim Dishwash Bar 300 g", "Vim", "300 g", "bar", 3500),
    ("prd_35", "Clinic Plus Shampoo 175 ml", "Clinic Plus", "175 ml", "bottle", 11000),
]

DEFAULT_ALIASES = [
    ("als_01", "prd_07", "fortune oil", "en-IN"),
    ("als_02", "prd_07", "fortune tel", "hi-IN"),
    ("als_03", "prd_07", "ஃபார்ச்சூன் ஆயில்", "ta-IN"),
    ("als_04", "prd_07", "फॉर्च्यून तेल", "hi-IN"),
    ("als_05", "prd_07", "fortune sunlite 1 litre", "en-IN"),
    ("als_06", "prd_08", "fortune oil big", "en-IN"),
    ("als_07", "prd_08", "fortune 5 litre", "en-IN"),
    ("als_08", "prd_08", "ஃபார்ச்சூன் 5 லிட்டர்", "ta-IN"),
    ("als_09", "prd_12", "surf detergent", "en-IN"),
    ("als_10", "prd_12", "सर्फ डिटर्जेंट", "hi-IN"),
    ("als_11", "prd_12", "surf excel 1 kilo", "en-IN"),
    ("als_12", "prd_12", "சர்ஃப் எக்செல்", "ta-IN"),
    ("als_13", "prd_13", "atta", "en-IN"),
    ("als_14", "prd_13", "आशीर्वाद आटा", "hi-IN"),
    ("als_15", "prd_13", "ஆசீர்வாத் கோதுமை மாவு", "ta-IN"),
    ("als_16", "prd_10", "tata namak", "hi-IN"),
    ("als_17", "prd_10", "டாட்டா உப்பு", "ta-IN"),
    ("als_18", "prd_04", "idhayam nallennai", "ta-IN"),
    ("als_19", "prd_04", "இதயம் நல்லெண்ணெய்", "ta-IN"),
    ("als_20", "prd_24", "3 roses tea", "en-IN"),
    ("als_21", "prd_24", "த்ரீ ரோசஸ் டீ", "ta-IN"),
    ("als_22", "prd_28", "maggi noodles", "en-IN"),
    ("als_23", "prd_28", "मैगी", "hi-IN"),
    ("als_24", "prd_34", "vim bar", "en-IN"),
    ("als_25", "prd_01", "aavin milk", "en-IN"),
    ("als_26", "prd_01", "ஆவின் பால்", "ta-IN"),
    ("als_27", "prd_01", "आविन दूध", "hi-IN"),
    ("als_28", "prd_17", "ponni rice", "en-IN"),
    ("als_29", "prd_17", "பொன்னி அரிசி", "ta-IN"),
    ("als_30", "prd_17", "पोन्नी चावल", "hi-IN"),
    ("als_31", "prd_18", "toor dal", "en-IN"),
    ("als_32", "prd_18", "துவரம் பருப்பு", "ta-IN"),
    ("als_33", "prd_18", "अरहर दाल", "hi-IN"),
]


def normalize_text(text: str) -> str:
    nfc = unicodedata.normalize("NFC", text.lower().strip())
    cleaned = re.sub(r"[^\w\s\u0B80-\u0BFF\u0900-\u097F]", " ", nfc)
    return " ".join(cleaned.split())


def _sheet_rows(wb: openpyxl.Workbook, sheet_name: str) -> list[dict]:
    if sheet_name not in wb.sheetnames:
        return []
    ws = wb[sheet_name]
    rows = list(ws.values)
    if not rows:
        return []
    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    result = []
    for row in rows[1:]:
        if all(cell is None for cell in row):
            continue
        result.append({headers[i]: row[i] for i in range(len(headers))})
    return result


def _reset_tables(db: Session) -> None:
    for model in (
        IdempotencyRecord,
        AuditLog,
        PendingAction,
        Claim,
        EvidencePhoto,
        ReceivedItem,
        ReceivingSession,
        InvoiceLine,
        Document,
        ImportRecord,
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


def seed_from_workbook(db: Session, workbook_path: Path, reset: bool = False) -> dict:
    existing = db.scalar(select(Shop.id).limit(1))
    if existing and not reset:
        return {
            "seeded_products": db.query(Product).count(),
            "seeded_customers": db.query(Customer).count(),
        }
    if reset:
        _reset_tables(db)

    shop_id = "shop_demo"
    if workbook_path.exists():
        wb = openpyxl.load_workbook(workbook_path, data_only=True)
        shop_rows = _sheet_rows(wb, "Shop")
        if shop_rows:
            shop_id = str(shop_rows[0]["shop_id"])
            for row in shop_rows:
                db.merge(
                    Shop(
                        id=str(row["shop_id"]),
                        name=str(row["name"]),
                        language=str(row.get("language") or "ta-IN"),
                        timezone=str(row.get("timezone") or "Asia/Kolkata"),
                        address="12 West Masi Street, Chennai 600001",
                    )
                )

        for row in _sheet_rows(wb, "Products"):
            db.merge(
                Product(
                    id=str(row["product_id"]),
                    shop_id=shop_id,
                    canonical_name=str(row["canonical_name"]),
                    brand=str(row.get("brand") or ""),
                    pack_size=str(row.get("pack_size") or ""),
                    unit=str(row.get("unit") or ""),
                    mrp_paise=int(row.get("mrp_paise") or 0),
                    active=True,
                )
            )

        for row in _sheet_rows(wb, "Aliases"):
            alias_text = str(row["alias"])
            db.merge(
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

        for row in _sheet_rows(wb, "Customers"):
            aliases_raw = str(row.get("aliases") or "")
            aliases = [p.strip() for p in aliases_raw.split(";") if p.strip()]
            db.merge(
                Customer(
                    id=str(row["customer_id"]),
                    shop_id=str(row.get("shop_id") or shop_id),
                    name=str(row["name"]),
                    locality=str(row.get("locality") or ""),
                    phone=str(row.get("phone") or "") or None,
                    aliases_json=json.dumps(aliases, ensure_ascii=False),
                )
            )

        for row in _sheet_rows(wb, "CustomerLedger"):
            db.merge(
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
            aliases = [p.strip() for p in aliases_raw.split(";") if p.strip()]
            db.merge(
                Supplier(
                    id=str(row["supplier_id"]),
                    shop_id=str(row.get("shop_id") or shop_id),
                    name=str(row["name"]),
                    aliases_json=json.dumps(aliases, ensure_ascii=False),
                    contact=str(row.get("contact") or "") or None,
                    address=str(row.get("address") or "") or None,
                )
            )

        for row in _sheet_rows(wb, "SupplierPriceHistory"):
            db.merge(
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
            db.merge(
                PurchaseOrder(
                    id=str(row["po_id"]),
                    shop_id=shop_id,
                    supplier_id=str(row["supplier_id"]),
                    date=str(row["date"]),
                    status=str(row.get("status") or "confirmed"),
                )
            )

        for row in _sheet_rows(wb, "POItems"):
            db.merge(
                POItem(
                    id=str(row["po_item_id"]),
                    shop_id=shop_id,
                    po_id=str(row["po_id"]),
                    product_id=str(row["product_id"]),
                    qty=int(row["qty"]),
                    unit=str(row["unit"]),
                    rate_paise=int(row["rate_paise"]),
                    source=str(row.get("source") or "po"),
                )
            )

    db.flush()
    _ensure_full_demo_seed(db, shop_id)
    db.commit()
    return {
        "shop_id": shop_id,
        "seeded_products": db.query(Product).filter(Product.shop_id == shop_id).count(),
        "seeded_customers": db.query(Customer).filter(Customer.shop_id == shop_id).count(),
    }


def _ensure_full_demo_seed(db: Session, shop_id: str) -> None:
    if not db.scalar(select(Shop).where(Shop.id == shop_id)):
        db.add(
            Shop(
                id=shop_id,
                name="Sri Murugan Stores",
                language="ta-IN",
                timezone="Asia/Kolkata",
                address="12 West Masi Street, Chennai 600001",
            )
        )

    existing_pids = {p.id for p in db.scalars(select(Product).where(Product.shop_id == shop_id)).all()}
    for pid, name, brand, pack_size, unit, mrp in DEFAULT_PRODUCTS:
        if pid not in existing_pids:
            db.add(
                Product(
                    id=pid,
                    shop_id=shop_id,
                    canonical_name=name,
                    brand=brand,
                    pack_size=pack_size,
                    unit=unit,
                    mrp_paise=mrp,
                    active=True,
                )
            )

    existing_aids = {a.id for a in db.scalars(select(ProductAlias).where(ProductAlias.shop_id == shop_id)).all()}
    for aid, pid, alias, lang in DEFAULT_ALIASES:
        if aid not in existing_aids:
            db.add(
                ProductAlias(
                    id=aid,
                    shop_id=shop_id,
                    product_id=pid,
                    alias=alias,
                    alias_norm=normalize_text(alias),
                    language=lang,
                    source="seed",
                    hits=0,
                )
            )

    existing_cids = {c.id for c in db.scalars(select(Customer).where(Customer.shop_id == shop_id)).all()}
    for cid, name, locality, phone, aliases in (
        ("cus_61", "Ramesh Kumar", "Anna Nagar", "+91-9876500001", ["Ramesh", "Ramesh Kumar"]),
        ("cus_62", "Ramesh Babu", "T Nagar", "+91-9876500002", ["Ramesh", "Ramesh Babu"]),
        ("cus_63", "Lakshmi Narayanan", "Adyar", "+91-9876500003", ["Lakshmi", "Lakshmi Narayanan"]),
        ("cus_64", "Suresh G", "Velachery", "+91-9876500004", ["Suresh"]),
    ):
        if cid not in existing_cids:
            db.add(
                Customer(
                    id=cid,
                    shop_id=shop_id,
                    name=name,
                    locality=locality,
                    phone=phone,
                    aliases_json=json.dumps(aliases, ensure_ascii=False),
                )
            )

    existing_lids = {l.id for l in db.scalars(select(CustomerLedger).where(CustomerLedger.shop_id == shop_id)).all()}
    for lid, cid, kind, amt, ts, ref, src in (
        ("led_01", "cus_61", "opening", 50000, "2026-11-01", "Opening balance", "seed"),
        ("led_02", "cus_61", "credit_sale", 30000, "2026-11-22", "Invoice C-102", "seed"),
        ("led_03", "cus_61", "payment", 40000, "2026-11-25", "UPI", "seed"),
        ("led_04", "cus_62", "opening", 12500, "2026-11-01", "Opening balance", "seed"),
        ("led_05", "cus_63", "opening", 25000, "2026-11-05", "Opening balance", "seed"),
    ):
        if lid not in existing_lids:
            db.add(
                CustomerLedger(
                    id=lid,
                    shop_id=shop_id,
                    customer_id=cid,
                    kind=kind,
                    amount_paise=amt,
                    ts=ts,
                    ref=ref,
                    source=src,
                )
            )

    existing_sids = {s.id for s in db.scalars(select(Supplier).where(Supplier.shop_id == shop_id)).all()}
    for sid, name, aliases, contact, addr in (
        (
            "sup_01",
            "Saravana Traders",
            ["Saravana", "Saravana delivery", "சரவணா டிரேடர்ஸ்"],
            "+91-9876543210",
            "45 Market Street, Chennai 600001",
        ),
        (
            "sup_02",
            "Kaveri Agencies",
            ["Kaveri", "Kaveri wholesale"],
            "+91-9876543220",
            "18 Anna Salai, Chennai 600002",
        ),
    ):
        if sid not in existing_sids:
            db.add(
                Supplier(
                    id=sid,
                    shop_id=shop_id,
                    name=name,
                    aliases_json=json.dumps(aliases, ensure_ascii=False),
                    contact=contact,
                    address=addr,
                )
            )

    existing_hids = {h.id for h in db.scalars(select(SupplierPriceHistory).where(SupplierPriceHistory.shop_id == shop_id)).all()}
    for hid, sid, pid, rate, date, src in (
        ("sph_01", "sup_01", "prd_07", 9600, "2026-11-15", "owner_approved"),
        ("sph_02", "sup_01", "prd_12", 10000, "2026-11-15", "owner_approved"),
        ("sph_03", "sup_01", "prd_13", 28000, "2026-11-15", "po"),
    ):
        if hid not in existing_hids:
            db.add(
                SupplierPriceHistory(
                    id=hid,
                    shop_id=shop_id,
                    supplier_id=sid,
                    product_id=pid,
                    rate_paise=rate,
                    date=date,
                    source=src,
                )
            )

    if not db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == "po_01", PurchaseOrder.shop_id == shop_id)):
        db.add(
            PurchaseOrder(
                id="po_01",
                shop_id=shop_id,
                supplier_id="sup_01",
                date="2026-11-28",
                status="confirmed",
            )
        )

    existing_poi = {p.id for p in db.scalars(select(POItem).where(POItem.shop_id == shop_id, POItem.po_id == "po_01")).all()}
    for poi_id, pid, qty, unit, rate, src in (
        ("poi_01", "prd_07", 12, "bottle", 9600, "owner_approved"),
        ("poi_02", "prd_12", 10, "pack", 10000, "owner_approved"),
    ):
        if poi_id not in existing_poi:
            db.add(
                POItem(
                    id=poi_id,
                    shop_id=shop_id,
                    po_id="po_01",
                    product_id=pid,
                    qty=qty,
                    unit=unit,
                    rate_paise=rate,
                    source=src,
                )
            )
