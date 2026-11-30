from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import (
    Document,
    InvoiceLine,
    POItem,
    Product,
    PurchaseOrder,
    ReceivedItem,
    ReceivingSession,
    Supplier,
    SupplierPriceHistory,
)

DISCLAIMER = "Potential discrepancies for owner review. Not proof of supplier liability."


def reconcile(db: Session, shop_id: str, session: ReceivingSession, mode: str = "three_way") -> dict:
    received_items = db.scalars(
        select(ReceivedItem).where(
            ReceivedItem.session_id == session.id, ReceivedItem.shop_id == shop_id
        )
    ).all()

    inv_lines = db.scalars(
        select(InvoiceLine)
        .where(
            InvoiceLine.shop_id == shop_id,
            (InvoiceLine.receiving_session_id == session.id)
            | (InvoiceLine.document_id == session.document_id if session.document_id else False),
        )
        .order_by(InvoiceLine.line_no)
    ).all()

    po_items: dict[str, POItem] = {}
    if session.po_id and mode == "three_way":
        for item in db.scalars(
            select(POItem).where(POItem.po_id == session.po_id, POItem.shop_id == shop_id)
        ).all():
            po_items[item.product_id] = item

    inv_by_product: dict[str, InvoiceLine] = {}
    unmatched_lines: list[InvoiceLine] = []
    for ln in inv_lines:
        if ln.product_id:
            inv_by_product[ln.product_id] = ln
        else:
            unmatched_lines.append(ln)

    received_by_product: dict[str, ReceivedItem] = {ri.product_id: ri for ri in received_items}

    all_product_ids = list(
        dict.fromkeys([*po_items.keys(), *inv_by_product.keys(), *received_by_product.keys()])
    )
    products = (
        {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(all_product_ids))).all()}
        if all_product_ids
        else {}
    )

    supplier = db.scalar(select(Supplier).where(Supplier.id == session.supplier_id))
    supplier_name = supplier.name if supplier else session.supplier_id
    doc = db.scalar(select(Document).where(Document.id == session.document_id)) if session.document_id else None
    doc_header = json.loads(doc.extraction_json).get("header", {}) if doc and doc.extraction_json else {}

    rows: list[dict] = []
    total_shortage_paise = 0
    total_damage_paise = 0
    total_rate_variance_paise = 0

    for pid in all_product_ids:
        product = products.get(pid)
        product_name = product.canonical_name if product else pid

        po = po_items.get(pid)
        inv = inv_by_product.get(pid)
        ri = received_by_product.get(pid)

        po_qty = po.qty if po else None
        po_rate = po.rate_paise if po else None
        invoice_qty = inv.qty if inv else None
        invoice_rate = inv.rate_paise if inv else None
        accepted_qty = ri.accepted_qty if ri else 0
        damaged_qty = ri.damaged_qty if ri else 0

        hist_rate = _latest_approved_rate(db, shop_id, session.supplier_id, pid)
        reference_rate = hist_rate if hist_rate is not None else po_rate
        effective_rate = invoice_rate if invoice_rate is not None else (reference_rate or 0)

        flags: list[str] = []
        formulas: list[str] = []
        potential_value_paise = 0
        shortage_qty = 0
        rate_variance_paise = 0

        if mode == "three_way" and po is None and (inv is not None or ri is not None):
            flags.append("EXTRA_ITEM")

        total_phys = accepted_qty + damaged_qty
        if invoice_qty is not None:
            shortage_qty = max(invoice_qty - accepted_qty - damaged_qty, 0)
            if shortage_qty > 0:
                shortage_paise = shortage_qty * effective_rate
                total_shortage_paise += shortage_paise
                potential_value_paise += shortage_paise
                flags.append("POTENTIAL_SHORTAGE")
                formulas.append(f"({invoice_qty}-{total_phys}) x {effective_rate}")
            elif total_phys > invoice_qty:
                flags.append("EXTRA_ITEM")
        elif po_qty is not None:
            flags.append("PO_ONLY_REVIEW")
            if total_phys > po_qty:
                flags.append("EXTRA_ITEM")

        if mode == "three_way" and po_qty is not None and invoice_qty is not None and invoice_qty > po_qty:
            if "EXTRA_ITEM" not in flags:
                flags.append("EXTRA_ITEM")

        if damaged_qty > 0:
            damage_paise = damaged_qty * effective_rate
            total_damage_paise += damage_paise
            potential_value_paise += damage_paise
            flags.append("POTENTIAL_DAMAGE")
            formulas.append(f"{damaged_qty} x {effective_rate}")

        if invoice_rate is not None and reference_rate is not None and invoice_rate != reference_rate:
            rate_variance_paise = invoice_rate - reference_rate
            qty_for_rate = invoice_qty if invoice_qty is not None else accepted_qty
            rate_diff_total = rate_variance_paise * qty_for_rate
            total_rate_variance_paise += rate_diff_total
            potential_value_paise += rate_diff_total
            flags.append("POTENTIAL_RATE_VARIANCE")
            formulas.append(f"({invoice_rate}-{reference_rate}) x {qty_for_rate}")

        sources: dict[str, str] = {}
        if po:
            sources["po"] = f"{po.po_id}#{po.id}"
        if inv:
            sources["invoice"] = f"{inv.document_id}#line{inv.line_no}"
        if ri:
            sources["received"] = ri.utterance_id or ri.id

        rows.append({
            "product_id": pid,
            "name": product_name,
            "po_qty": po_qty,
            "invoice_qty": invoice_qty,
            "accepted_qty": accepted_qty,
            "damaged_qty": damaged_qty,
            "flags": flags,
            "shortage_qty": shortage_qty,
            "invoice_rate_paise": invoice_rate,
            "reference_rate_paise": reference_rate,
            "rate_variance_paise": rate_variance_paise,
            "potential_value_paise": potential_value_paise,
            "formula": "; ".join(formulas),
            "sources": sources,
        })

    for ln in unmatched_lines:
        rows.append({
            "product_id": None,
            "name": ln.raw_description,
            "po_qty": None,
            "invoice_qty": ln.qty,
            "accepted_qty": 0,
            "damaged_qty": 0,
            "flags": ["UNMATCHED_PRODUCT"],
            "shortage_qty": 0,
            "invoice_rate_paise": ln.rate_paise,
            "reference_rate_paise": None,
            "rate_variance_paise": 0,
            "potential_value_paise": 0,
            "formula": "",
            "sources": {"invoice": f"{ln.document_id}#line{ln.line_no}"},
        })

    po_obj = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == session.po_id)) if session.po_id else None
    inv_no_val = doc_header.get("invoice_no", {})
    inv_date_val = doc_header.get("date", {})
    invoice_no = inv_no_val.get("value") if isinstance(inv_no_val, dict) else inv_no_val
    invoice_date = inv_date_val.get("value") if isinstance(inv_date_val, dict) else inv_date_val

    reference = {
        "session_id": session.id,
        "supplier_id": session.supplier_id,
        "supplier_name": supplier_name,
        "po_id": session.po_id,
        "po_date": po_obj.date if po_obj else None,
        "document_id": session.document_id,
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "history": "owner_approved",
    }

    return {
        "session_id": session.id,
        "mode": mode,
        "reference": reference,
        "rows": rows,
        "totals": {
            "potential_shortage_paise": total_shortage_paise,
            "potential_damage_paise": total_damage_paise,
            "potential_rate_variance_paise": total_rate_variance_paise,
            "total_potential_paise": total_shortage_paise + total_damage_paise + total_rate_variance_paise,
        },
        "disclaimer": DISCLAIMER,
    }


def _latest_approved_rate(db: Session, shop_id: str, supplier_id: str, product_id: str) -> int | None:
    row = db.scalar(
        select(SupplierPriceHistory)
        .where(
            SupplierPriceHistory.shop_id == shop_id,
            SupplierPriceHistory.supplier_id == supplier_id,
            SupplierPriceHistory.product_id == product_id,
            SupplierPriceHistory.source == "owner_approved",
        )
        .order_by(SupplierPriceHistory.date.desc())
        .limit(1)
    )
    if row:
        return row.rate_paise
    fallback = db.scalar(
        select(SupplierPriceHistory)
        .where(
            SupplierPriceHistory.shop_id == shop_id,
            SupplierPriceHistory.supplier_id == supplier_id,
            SupplierPriceHistory.product_id == product_id,
        )
        .order_by(SupplierPriceHistory.date.desc())
        .limit(1)
    )
    return fallback.rate_paise if fallback else None
