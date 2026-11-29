import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import openpyxl
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import (
    Customer,
    CustomerLedger,
    Document,
    ImportRecord,
    POItem,
    Product,
    PurchaseOrder,
    Supplier,
    get_db,
)
from app.core.errors import RetaivoError
from app.core.idempotency import check_idempotency, request_digest, save_idempotency, write_audit
from app.core.ids import new_id
from app.seed.loader import normalize_text

router = APIRouter(prefix="/imports", tags=["imports"])

IMPORT_KINDS = ["customers", "products", "ledger", "po"]

COLUMN_ALIASES: dict[str, list[str]] = {
    "customer.name": ["name", "customer", "customer name", "பெயர்", "नाम", "ग्राहक"],
    "customer.locality": ["locality", "area", "place", "இடம்", "क्षेत्र"],
    "customer.phone": ["phone", "mobile", "contact", "தொலைபேசி", "फ़ोन", "मोबाइल"],
    "ledger.opening_balance_paise": ["opening balance", "opening", "balance", "pending", "தொடக்க இருப்பு", "बाकी", "बकाया"],
    "ledger.customer_name": ["customer name", "customer", "name", "பெயர்", "ग्राहक"],
    "ledger.kind": ["type", "kind", "entry type", "வகை", "प्रकार"],
    "ledger.amount_paise": ["amount", "amount paise", "credit", "debit", "தொகை", "राशि"],
    "ledger.date": ["date", "ts", "தேதி", "दिनांक"],
    "ledger.ref": ["ref", "reference", "bill no", "குறிப்பு", "संदर्भ"],
    "product.canonical_name": ["product", "item", "product name", "canonical name", "பொருள்", "सामान"],
    "product.brand": ["brand", "company", "பிராண்ட்", "ब्रांड"],
    "product.pack_size": ["pack size", "size", "pack", "அளவு", "पैक"],
    "product.unit": ["unit", "uom", "அலகு", "इकाई"],
    "product.mrp_paise": ["mrp", "mrp paise", "price", "விலை", "मूल्य"],
    "po.supplier": ["supplier", "vendor", "சப்ளையர்", "आपूर्तिकर्ता"],
    "po.product_name": ["product", "product name", "item", "பொருள்"],
    "po.qty": ["qty", "quantity", "அளவு", "मात्रा"],
    "po.unit": ["unit", "அலகு", "इकाई"],
    "po.rate_paise": ["rate", "rate paise", "unit rate", "விலை", "दर"],
}

TEMPLATE_COLUMNS = {
    "customers": ["name", "locality", "phone", "opening_balance_paise"],
    "products": ["canonical_name", "brand", "pack_size", "unit", "mrp_paise"],
    "ledger": ["customer_name", "kind", "amount_paise", "date", "ref"],
    "po": ["supplier", "product_name", "qty", "unit", "rate_paise"],
}


class MappingUpdateRequest(BaseModel):
    mapping: dict[str, str]


def _suggest_mapping(headers: list[str]) -> tuple[dict[str, str], list[str]]:
    mapping: dict[str, str] = {}
    unmapped: list[str] = []
    for h in headers:
        h_norm = h.strip().lower()
        matched = None
        for canonical, aliases in COLUMN_ALIASES.items():
            short = canonical.split(".", 1)[-1]
            if h_norm == canonical or h_norm == short or h_norm in aliases:
                matched = canonical
                break
        if matched:
            mapping[h] = matched
        else:
            unmapped.append(h)
    return mapping, unmapped


def _parse_spreadsheet(content: bytes, filename: str) -> tuple[str, list[str], list[dict]]:
    if filename.lower().endswith(".csv"):
        df = pd.read_csv(io.BytesIO(content), dtype=object)
        sheet_name = "CSV"
    else:
        xl = pd.ExcelFile(io.BytesIO(content), engine="openpyxl")
        sheet_name = str(xl.sheet_names[0]) if xl.sheet_names else "Sheet1"
        df = xl.parse(sheet_name, dtype=object)
    df = df.dropna(how="all")
    headers = [str(c).strip() for c in df.columns]
    rows: list[dict] = []
    for _, series in df.iterrows():
        row_dict = {}
        for h, val in zip(headers, series.tolist()):
            row_dict[h] = None if pd.isna(val) else val
        rows.append(row_dict)
    return sheet_name, headers, rows


def _to_paise(val: object) -> int | None:
    if val is None or str(val).strip() == "":
        return 0
    s = str(val).strip().replace(",", "")
    if "." in s:
        try:
            num = float(s)
            return int(round(num * 100)) if abs(num) < 100000 and not s.endswith(".0") else int(round(num))
        except ValueError:
            return None
    try:
        return int(s)
    except ValueError:
        return None


def _detect_issues(headers: list[str], rows: list[dict], mapping: dict[str, str], kind: str) -> list[dict]:
    issues: list[dict] = []
    seen_names: dict[str, int] = {}
    inv_map = {v: k for k, v in mapping.items()}

    for idx, row in enumerate(rows, start=2):
        name_col = (
            inv_map.get("customer.name")
            or inv_map.get("product.canonical_name")
            or inv_map.get("ledger.customer_name")
        )
        if name_col and row.get(name_col) is not None:
            name_val = str(row[name_col]).strip().lower()
            if name_val in seen_names and kind in ("customers", "products"):
                issues.append({
                    "row": idx,
                    "code": "DUPLICATE_NAME",
                    "message": f"'{row[name_col]}' appears multiple times; confirmation preserves records.",
                })
            seen_names[name_val] = idx

        unit_col = inv_map.get("product.unit") or inv_map.get("po.unit")
        if unit_col and (row.get(unit_col) is None or str(row.get(unit_col)).strip() == ""):
            issues.append({
                "row": idx,
                "code": "MISSING_UNIT",
                "message": f"Missing unit in column '{unit_col}'.",
            })

        for amt_field in ("ledger.opening_balance_paise", "ledger.amount_paise", "product.mrp_paise", "po.rate_paise"):
            amt_col = inv_map.get(amt_field)
            if amt_col and row.get(amt_col) is not None and str(row.get(amt_col)).strip() != "":
                parsed = _to_paise(row.get(amt_col))
                if parsed is None or parsed < 0:
                    issues.append({
                        "row": idx,
                        "code": "INCONSISTENT_BALANCE",
                        "message": f"Invalid or negative monetary value '{row.get(amt_col)}' in '{amt_col}'.",
                    })
    return issues


@router.get("/template")
async def download_template(
    kind: str = Query(...),
    format: str = Query(default="xlsx"),
) -> StreamingResponse:
    if kind not in IMPORT_KINDS:
        raise RetaivoError(422, "VALIDATION_ERROR", f"kind must be one of {IMPORT_KINDS}")
    cols = TEMPLATE_COLUMNS[kind]
    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(cols)
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=retaivo_{kind}_template.csv"},
        )
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = kind
    ws.append(cols)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=retaivo_{kind}_template.xlsx"},
    )


@router.post("", status_code=201)
async def upload_import(
    file: UploadFile = File(...),
    kind: str | None = Form(default=None),
    kind_query: str | None = Query(default=None, alias="kind"),
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    resolved_kind = kind or kind_query or ""
    if resolved_kind not in IMPORT_KINDS:
        raise RetaivoError(422, "VALIDATION_ERROR", f"kind must be one of {IMPORT_KINDS}")

    content = await file.read()
    file_hash = hashlib.sha256(content).hexdigest()
    filename = file.filename or "upload.xlsx"
    digest = request_digest({"kind": resolved_kind, "file_hash": file_hash, "filename": filename})
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/imports", digest)
    if cached is not None:
        return cached

    try:
        sheet_name, headers, rows = _parse_spreadsheet(content, filename)
    except Exception as exc:
        raise RetaivoError(422, "FILE_INVALID", f"Unable to parse spreadsheet: {exc}") from exc

    if not headers:
        raise RetaivoError(422, "FILE_INVALID", "File has no columns.")

    uploads_dir = get_settings().data_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    import_id = new_id("imp")
    ext = Path(filename).suffix or ".bin"
    dest_path = uploads_dir / f"{import_id}{ext}"
    dest_path.write_bytes(content)

    mapping, unmapped = _suggest_mapping(headers)
    issues = _detect_issues(headers, rows, mapping, resolved_kind)
    preview_rows = [
        {"row": i, "values": row, "issues": [iss for iss in issues if iss["row"] == i]}
        for i, row in enumerate(rows[:5], start=2)
    ]

    dup_count = sum(1 for iss in issues if iss["code"] == "DUPLICATE_NAME")

    record = ImportRecord(
        id=import_id,
        shop_id=x_shop_id,
        kind=resolved_kind,
        original_filename=filename,
        sheet_name=sheet_name,
        file_hash=file_hash,
        file_path=str(dest_path),
        status="pending",
        detected_columns_json=json.dumps(headers),
        mapping_json=json.dumps(mapping),
        issues_json=json.dumps(issues),
        preview_json=json.dumps(preview_rows, default=str),
        rows_json=json.dumps(rows, default=str),
        row_count=len(rows),
        duplicate_count=dup_count,
    )
    db.add(record)
    response = _import_preview_response(record, unmapped)
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", "/api/v1/imports", digest, 201, response)
    db.commit()
    return response


@router.put("/{import_id}/mapping")
async def update_mapping(
    import_id: str,
    body: MappingUpdateRequest,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/imports/{import_id}/mapping"
    digest = request_digest(body.model_dump())
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "PUT", path, digest)
    if cached is not None:
        return cached

    record = db.scalar(
        select(ImportRecord).where(ImportRecord.id == import_id, ImportRecord.shop_id == x_shop_id)
    )
    if not record:
        raise RetaivoError(404, "NOT_FOUND", f"Import '{import_id}' not found.")

    headers = json.loads(record.detected_columns_json)
    rows = json.loads(record.rows_json)
    issues = _detect_issues(headers, rows, body.mapping, record.kind)
    preview_rows = [
        {"row": i, "values": row, "issues": [iss for iss in issues if iss["row"] == i]}
        for i, row in enumerate(rows[:5], start=2)
    ]

    record.mapping_json = json.dumps(body.mapping)
    record.issues_json = json.dumps(issues)
    record.preview_json = json.dumps(preview_rows, default=str)
    record.duplicate_count = sum(1 for iss in issues if iss["code"] == "DUPLICATE_NAME")

    unmapped = [h for h in headers if h not in body.mapping]
    response = _import_preview_response(record, unmapped)
    save_idempotency(db, x_shop_id, x_idempotency_key, "PUT", path, digest, 200, response)
    db.commit()
    return response


@router.get("/{import_id}/preview")
async def get_preview(
    import_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
) -> dict:
    record = db.scalar(
        select(ImportRecord).where(ImportRecord.id == import_id, ImportRecord.shop_id == x_shop_id)
    )
    if not record:
        raise RetaivoError(404, "NOT_FOUND", f"Import '{import_id}' not found.")
    headers = json.loads(record.detected_columns_json)
    mapping = json.loads(record.mapping_json)
    unmapped = [h for h in headers if h not in mapping]
    return _import_preview_response(record, unmapped)


@router.post("/{import_id}/confirm")
async def confirm_import(
    import_id: str,
    db: Session = Depends(get_db),
    x_shop_id: str = Header(default="shop_demo", alias="X-Shop-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    path = f"/api/v1/imports/{import_id}/confirm"
    digest = request_digest({"import_id": import_id})
    cached = check_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest)
    if cached is not None:
        return cached

    record = db.scalar(
        select(ImportRecord).where(ImportRecord.id == import_id, ImportRecord.shop_id == x_shop_id)
    )
    if not record:
        raise RetaivoError(404, "NOT_FOUND", f"Import '{import_id}' not found.")

    if record.status == "confirmed":
        return {
            "import_id": record.id,
            "status": "confirmed",
            "committed_rows": record.row_count,
            "source_document_id": record.source_document_id,
            "idempotency_key": x_idempotency_key or "",
            "audit_id": new_id("aud"),
        }

    doc_id = new_id("doc_import")
    db.add(
        Document(
            id=doc_id,
            shop_id=x_shop_id,
            kind="import",
            original_filename=record.original_filename,
            file_path=record.file_path,
            file_hash=record.file_hash,
            provider="import",
            status="done",
        )
    )

    mapping = json.loads(record.mapping_json)
    inv_map = {v: k for k, v in mapping.items()}
    rows = json.loads(record.rows_json)
    committed = _commit_rows(db, x_shop_id, record.kind, rows, inv_map, doc_id)

    record.status = "confirmed"
    record.source_document_id = doc_id

    audit_id = write_audit(
        db,
        x_shop_id,
        "owner",
        "import_confirmed",
        "import",
        record.id,
        via="tap",
        after={"committed_rows": committed, "source_document_id": doc_id},
    )
    response = {
        "import_id": record.id,
        "status": "confirmed",
        "committed_rows": committed,
        "source_document_id": doc_id,
        "idempotency_key": x_idempotency_key or "",
        "audit_id": audit_id,
    }
    save_idempotency(db, x_shop_id, x_idempotency_key, "POST", path, digest, 200, response)
    db.commit()
    return response


def _commit_rows(
    db: Session,
    shop_id: str,
    kind: str,
    rows: list[dict],
    inv_map: dict[str, str],
    doc_id: str,
) -> int:
    committed = 0
    ts = datetime.now(UTC).isoformat(timespec="seconds")

    if kind == "customers":
        name_col = inv_map.get("customer.name")
        loc_col = inv_map.get("customer.locality")
        phone_col = inv_map.get("customer.phone")
        bal_col = inv_map.get("ledger.opening_balance_paise")
        for row in rows:
            name = str(row.get(name_col) or "").strip() if name_col else ""
            if not name:
                continue
            cid = new_id("cus")
            db.add(
                Customer(
                    id=cid,
                    shop_id=shop_id,
                    name=name,
                    locality=str(row.get(loc_col) or "").strip() if loc_col else "",
                    phone=str(row.get(phone_col) or "").strip() or None if phone_col else None,
                    aliases_json=json.dumps([name], ensure_ascii=False),
                )
            )
            if bal_col and row.get(bal_col) is not None:
                paise = _to_paise(row.get(bal_col)) or 0
                if paise > 0:
                    db.add(
                        CustomerLedger(
                            id=new_id("led"),
                            shop_id=shop_id,
                            customer_id=cid,
                            kind="opening",
                            amount_paise=paise,
                            ts=ts,
                            ref=doc_id,
                            source="import",
                        )
                    )
            committed += 1

    elif kind == "products":
        name_col = inv_map.get("product.canonical_name")
        brand_col = inv_map.get("product.brand")
        pack_col = inv_map.get("product.pack_size")
        unit_col = inv_map.get("product.unit")
        mrp_col = inv_map.get("product.mrp_paise")
        for row in rows:
            name = str(row.get(name_col) or "").strip() if name_col else ""
            if not name:
                continue
            db.add(
                Product(
                    id=new_id("prd"),
                    shop_id=shop_id,
                    canonical_name=name,
                    brand=str(row.get(brand_col) or "").strip() if brand_col else "",
                    pack_size=str(row.get(pack_col) or "").strip() if pack_col else "",
                    unit=str(row.get(unit_col) or "").strip() if unit_col else "pc",
                    mrp_paise=(_to_paise(row.get(mrp_col)) or 0) if mrp_col else 0,
                    active=True,
                )
            )
            committed += 1

    elif kind == "ledger":
        cname_col = inv_map.get("ledger.customer_name") or inv_map.get("customer.name")
        kind_col = inv_map.get("ledger.kind")
        amt_col = inv_map.get("ledger.amount_paise")
        date_col = inv_map.get("ledger.date")
        ref_col = inv_map.get("ledger.ref")
        customers = {
            normalize_text(c.name): c.id
            for c in db.scalars(select(Customer).where(Customer.shop_id == shop_id)).all()
        }
        for row in rows:
            cname = str(row.get(cname_col) or "").strip() if cname_col else ""
            cid = customers.get(normalize_text(cname))
            if not cid:
                continue
            entry_kind = str(row.get(kind_col) or "credit_sale").strip() if kind_col else "credit_sale"
            if entry_kind not in ("opening", "credit_sale", "payment"):
                entry_kind = "credit_sale"
            amt = (_to_paise(row.get(amt_col)) or 0) if amt_col else 0
            db.add(
                CustomerLedger(
                    id=new_id("led"),
                    shop_id=shop_id,
                    customer_id=cid,
                    kind=entry_kind,
                    amount_paise=amt,
                    ts=str(row.get(date_col) or ts) if date_col else ts,
                    ref=str(row.get(ref_col) or doc_id) if ref_col else doc_id,
                    source="import",
                )
            )
            committed += 1

    elif kind == "po":
        sup_col = inv_map.get("po.supplier")
        prod_col = inv_map.get("po.product_name") or inv_map.get("product.canonical_name")
        qty_col = inv_map.get("po.qty")
        unit_col = inv_map.get("po.unit")
        rate_col = inv_map.get("po.rate_paise")
        suppliers = {
            normalize_text(s.name): s.id
            for s in db.scalars(select(Supplier).where(Supplier.shop_id == shop_id)).all()
        }
        products = {
            normalize_text(p.canonical_name): p.id
            for p in db.scalars(select(Product).where(Product.shop_id == shop_id)).all()
        }
        po_by_sup: dict[str, str] = {}
        for row in rows:
            sname = str(row.get(sup_col) or "").strip() if sup_col else ""
            pname = str(row.get(prod_col) or "").strip() if prod_col else ""
            sid = suppliers.get(normalize_text(sname)) or "sup_01"
            pid = products.get(normalize_text(pname))
            if not pid:
                continue
            if sid not in po_by_sup:
                po_id = new_id("po")
                po_by_sup[sid] = po_id
                db.add(
                    PurchaseOrder(
                        id=po_id,
                        shop_id=shop_id,
                        supplier_id=sid,
                        date=ts[:10],
                        status="confirmed",
                    )
                )
            db.add(
                POItem(
                    id=new_id("poi"),
                    shop_id=shop_id,
                    po_id=po_by_sup[sid],
                    product_id=pid,
                    qty=int(float(str(row.get(qty_col) or 0))) if qty_col else 0,
                    unit=str(row.get(unit_col) or "pc") if unit_col else "pc",
                    rate_paise=(_to_paise(row.get(rate_col)) or 0) if rate_col else 0,
                    source="import",
                )
            )
            committed += 1

    return committed


def _import_preview_response(record: ImportRecord, unmapped: list[str]) -> dict:
    return {
        "import_id": record.id,
        "kind": record.kind,
        "status": record.status,
        "filename": record.original_filename,
        "sheet": record.sheet_name,
        "file_hash": record.file_hash,
        "row_count": record.row_count,
        "duplicate_count": record.duplicate_count,
        "detected_columns": json.loads(record.detected_columns_json),
        "suggested_mapping": json.loads(record.mapping_json),
        "unmapped": unmapped,
        "preview_rows": json.loads(record.preview_json),
        "issues": json.loads(record.issues_json),
    }
