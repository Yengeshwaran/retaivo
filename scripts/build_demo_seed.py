"""Generate the deterministic, fictional RETAIVO Round 2 seed workbook."""

from pathlib import Path

import xlsxwriter


OUTPUT = Path(__file__).resolve().parents[1] / "samples" / "shop_seed.xlsx"

SHEETS = {
    "Shop": (
        ["shop_id", "name", "language", "timezone", "fixture_note"],
        [["shop_demo", "Sri Murugan Stores", "ta-IN", "Asia/Kolkata", "Synthetic Round 2 demo shop"]],
    ),
    "Products": (
        ["product_id", "canonical_name", "brand", "pack_size", "unit", "mrp_paise"],
        [
            ["prd_07", "Fortune Sunlite Refined Oil 1 L", "Fortune", "1 L", "bottle", 11000],
            ["prd_08", "Fortune Sunlite Refined Oil 5 L", "Fortune", "5 L", "can", 54000],
            ["prd_12", "Surf Excel 1 kg", "Surf Excel", "1 kg", "pack", 12000],
            ["prd_13", "Aashirvaad Atta 5 kg", "Aashirvaad", "5 kg", "bag", 31000],
        ],
    ),
    "Aliases": (
        ["alias_id", "product_id", "alias", "language", "source"],
        [
            ["als_01", "prd_07", "fortune oil", "en-IN", "seed"],
            ["als_02", "prd_07", "fortune tel", "hi-IN", "seed"],
            ["als_03", "prd_07", "ஃபார்ச்சூன் ஆயில்", "ta-IN", "seed"],
            ["als_04", "prd_08", "fortune oil big", "en-IN", "seed"],
            ["als_05", "prd_12", "surf detergent", "en-IN", "seed"],
            ["als_06", "prd_12", "सर्फ डिटर्जेंट", "hi-IN", "seed"],
            ["als_07", "prd_13", "atta", "en-IN", "seed"],
        ],
    ),
    "Customers": (
        ["customer_id", "shop_id", "name", "locality", "aliases"],
        [
            ["cus_61", "shop_demo", "Ramesh Kumar", "Anna Nagar", "Ramesh; Ramesh Kumar"],
            ["cus_62", "shop_demo", "Ramesh Babu", "T Nagar", "Ramesh; Ramesh Babu"],
        ],
    ),
    "CustomerLedger": (
        ["ledger_id", "customer_id", "kind", "amount_paise", "ts", "ref", "source"],
        [
            ["led_01", "cus_61", "opening", 50000, "2026-11-01", "Opening balance", "seed"],
            ["led_02", "cus_61", "credit_sale", 30000, "2026-11-22", "Invoice C-102", "seed"],
            ["led_03", "cus_61", "payment", 40000, "2026-11-25", "UPI", "seed"],
            ["led_04", "cus_62", "opening", 12500, "2026-11-01", "Opening balance", "seed"],
        ],
    ),
    "Suppliers": (
        ["supplier_id", "shop_id", "name", "aliases"],
        [["sup_01", "shop_demo", "Saravana Traders", "Saravana; Saravana delivery"]],
    ),
    "PurchaseOrders": (
        ["po_id", "supplier_id", "date", "status"],
        [["po_01", "sup_01", "2026-11-28", "confirmed"]],
    ),
    "POItems": (
        ["po_item_id", "po_id", "product_id", "qty", "unit", "rate_paise", "source"],
        [
            ["poi_01", "po_01", "prd_07", 12, "bottle", 9600, "owner_approved"],
            ["poi_02", "po_01", "prd_12", 10, "pack", 10000, "owner_approved"],
        ],
    ),
    "ReceiptScenario": (
        ["session_id", "product_id", "invoice_qty", "accepted_qty", "damaged_qty", "unit", "expected_flag", "source_reference"],
        [
            ["rcv_01", "prd_07", 12, 10, 0, "bottle", "POTENTIAL_SHORTAGE", "po_01#poi_01; doc_01#line4; utt_0031"],
            ["rcv_01", "prd_12", 10, 8, 2, "pack", "POTENTIAL_DAMAGE", "po_01#poi_02; doc_01#line6; utt_0031"],
        ],
    ),
}


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    workbook = xlsxwriter.Workbook(OUTPUT)
    header = workbook.add_format(
        {"bold": True, "font_color": "#FFFFFF", "bg_color": "#17324D", "align": "center", "valign": "vcenter"}
    )
    text = workbook.add_format({"font_name": "Arial", "font_size": 10})
    integer = workbook.add_format({"font_name": "Arial", "font_size": 10, "num_format": "0"})

    for name, (headers, rows) in SHEETS.items():
        sheet = workbook.add_worksheet(name)
        sheet.hide_gridlines(2)
        sheet.freeze_panes(1, 0)
        sheet.set_row(0, 24)
        sheet.set_column(0, len(headers) - 1, 18)
        for column, value in enumerate(headers):
            sheet.write(0, column, value, header)
        for row_index, row in enumerate(rows, start=1):
            for column, value in enumerate(row):
                cell_format = integer if isinstance(value, int) else text
                sheet.write(row_index, column, value, cell_format)
        sheet.autofilter(0, 0, len(rows), len(headers) - 1)

    workbook.close()


if __name__ == "__main__":
    main()
