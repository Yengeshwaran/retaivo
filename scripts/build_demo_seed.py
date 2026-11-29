"""Generate the deterministic, fictional RETAIVO Round 2 seed workbook."""

from pathlib import Path

import xlsxwriter


OUTPUT = Path(__file__).resolve().parents[1] / "samples" / "shop_seed.xlsx"

PRODUCTS = [
    ["prd_01", "Aavin Blue Milk 500 ml", "Aavin", "500 ml", "pouch", 2400],
    ["prd_02", "Amul Taaza Milk 1 L", "Amul", "1 L", "carton", 7200],
    ["prd_03", "Amul Butter 100 g", "Amul", "100 g", "pack", 6000],
    ["prd_04", "Idhayam Gingelly Oil 1 L", "Idhayam", "1 L", "bottle", 36500],
    ["prd_05", "Gold Winner Sunflower Oil 1 L", "Gold Winner", "1 L", "pouch", 14500],
    ["prd_06", "Gold Winner Sunflower Oil 5 L", "Gold Winner", "5 L", "can", 71000],
    ["prd_07", "Fortune Sunlite Refined Oil 1 L", "Fortune", "1 L", "bottle", 11000],
    ["prd_08", "Fortune Sunlite Refined Oil 5 L", "Fortune", "5 L", "can", 54000],
    ["prd_09", "Saffola Gold Oil 1 L", "Saffola", "1 L", "pouch", 19500],
    ["prd_10", "Tata Salt 1 kg", "Tata", "1 kg", "pack", 2800],
    ["prd_11", "Tide Plus Detergent 1 kg", "Tide", "1 kg", "pack", 13500],
    ["prd_12", "Surf Excel 1 kg", "Surf Excel", "1 kg", "pack", 12000],
    ["prd_13", "Aashirvaad Atta 5 kg", "Aashirvaad", "5 kg", "bag", 31000],
    ["prd_14", "Aashirvaad Atta 1 kg", "Aashirvaad", "1 kg", "pack", 6800],
    ["prd_15", "Pillsbury Chakki Atta 5 kg", "Pillsbury", "5 kg", "bag", 29500],
    ["prd_16", "India Gate Basmati Rice 1 kg", "India Gate", "1 kg", "pack", 14000],
    ["prd_17", "Ponni Boiled Rice 5 kg", "Ponni", "5 kg", "bag", 34000],
    ["prd_18", "Udhayam Toor Dal 1 kg", "Udhayam", "1 kg", "pack", 18500],
    ["prd_19", "Tata Sampann Moong Dal 1 kg", "Tata Sampann", "1 kg", "pack", 17000],
    ["prd_20", "MTR Sambar Powder 200 g", "MTR", "200 g", "pack", 9500],
    ["prd_21", "Aachi Turmeric Powder 100 g", "Aachi", "100 g", "pack", 4200],
    ["prd_22", "Sakthi Chilli Powder 200 g", "Sakthi", "200 g", "pack", 8800],
    ["prd_23", "Bru Instant Coffee 100 g", "Bru", "100 g", "jar", 22000],
    ["prd_24", "3 Roses Tea Dust 250 g", "3 Roses", "250 g", "pack", 18000],
    ["prd_25", "Taj Mahal Tea 250 g", "Taj Mahal", "250 g", "box", 19500],
    ["prd_26", "Parle-G Gold Biscuits 100 g", "Parle", "100 g", "pack", 1000],
    ["prd_27", "Britannia Good Day Butter 100 g", "Britannia", "100 g", "pack", 2500],
    ["prd_28", "Maggi 2-Minute Noodles 280 g", "Maggi", "280 g", "pack", 5600],
    ["prd_29", "Kissan Mixed Fruit Jam 500 g", "Kissan", "500 g", "jar", 17500],
    ["prd_30", "Horlicks Classic Malt 500 g", "Horlicks", "500 g", "jar", 27500],
    ["prd_31", "Colgate Strong Teeth 200 g", "Colgate", "200 g", "tube", 11500],
    ["prd_32", "Lifebuoy Total Soap 125 g", "Lifebuoy", "125 g", "bar", 3600],
    ["prd_33", "Hamam Neem Soap 150 g", "Hamam", "150 g", "bar", 4800],
    ["prd_34", "Vim Dishwash Bar 300 g", "Vim", "300 g", "bar", 3500],
    ["prd_35", "Clinic Plus Shampoo 175 ml", "Clinic Plus", "175 ml", "bottle", 11000],
]

ALIASES = [
    ["als_01", "prd_07", "fortune oil", "en-IN", "seed"],
    ["als_02", "prd_07", "fortune tel", "hi-IN", "seed"],
    ["als_03", "prd_07", "ஃபார்ச்சூன் ஆயில்", "ta-IN", "seed"],
    ["als_04", "prd_07", "फॉर्च्यून तेल", "hi-IN", "seed"],
    ["als_05", "prd_07", "fortune sunlite 1 litre", "en-IN", "seed"],
    ["als_06", "prd_08", "fortune oil big", "en-IN", "seed"],
    ["als_07", "prd_08", "fortune 5 litre", "en-IN", "seed"],
    ["als_08", "prd_08", "ஃபார்ச்சூன் 5 லிட்டர்", "ta-IN", "seed"],
    ["als_09", "prd_12", "surf detergent", "en-IN", "seed"],
    ["als_10", "prd_12", "सर्फ डिटर्जेंट", "hi-IN", "seed"],
    ["als_11", "prd_12", "surf excel 1 kilo", "en-IN", "seed"],
    ["als_12", "prd_12", "சர்ஃப் எக்செல்", "ta-IN", "seed"],
    ["als_13", "prd_13", "atta", "en-IN", "seed"],
    ["als_14", "prd_13", "आशीर्वाद आटा", "hi-IN", "seed"],
    ["als_15", "prd_13", "ஆசீர்வாத் கோதுமை மாவு", "ta-IN", "seed"],
    ["als_16", "prd_10", "tata namak", "hi-IN", "seed"],
    ["als_17", "prd_10", "டாட்டா உப்பு", "ta-IN", "seed"],
    ["als_18", "prd_04", "idhayam nallennai", "ta-IN", "seed"],
    ["als_19", "prd_04", "இதயம் நல்லெண்ணெய்", "ta-IN", "seed"],
    ["als_20", "prd_24", "3 roses tea", "en-IN", "seed"],
    ["als_21", "prd_24", "த்ரீ ரோசஸ் டீ", "ta-IN", "seed"],
    ["als_22", "prd_28", "maggi noodles", "en-IN", "seed"],
    ["als_23", "prd_28", "मैगी", "hi-IN", "seed"],
    ["als_24", "prd_34", "vim bar", "en-IN", "seed"],
]

SHEETS = {
    "Shop": (
        ["shop_id", "name", "language", "timezone", "fixture_note"],
        [["shop_demo", "Sri Murugan Stores, Chennai", "ta-IN", "Asia/Kolkata", "Synthetic Round 2 demo shop"]],
    ),
    "Products": (
        ["product_id", "canonical_name", "brand", "pack_size", "unit", "mrp_paise"],
        PRODUCTS,
    ),
    "Aliases": (
        ["alias_id", "product_id", "alias", "language", "source"],
        ALIASES,
    ),
    "Customers": (
        ["customer_id", "shop_id", "name", "locality", "aliases"],
        [
            ["cus_61", "shop_demo", "Ramesh Kumar", "Anna Nagar", "Ramesh; Ramesh Kumar; Ramesh Anna Nagar"],
            ["cus_62", "shop_demo", "Ramesh Babu", "T Nagar", "Ramesh; Ramesh Babu; Ramesh T Nagar"],
            ["cus_63", "shop_demo", "Lakshmi Narayanan", "Adyar", "Lakshmi; Lakshmi Narayanan"],
            ["cus_64", "shop_demo", "Suresh G", "Velachery", "Suresh"],
        ],
    ),
    "CustomerLedger": (
        ["ledger_id", "customer_id", "kind", "amount_paise", "ts", "ref", "source"],
        [
            ["led_01", "cus_61", "opening", 50000, "2026-11-01", "Opening balance", "seed"],
            ["led_02", "cus_61", "credit_sale", 30000, "2026-11-22", "Invoice C-102", "seed"],
            ["led_03", "cus_61", "payment", 40000, "2026-11-25", "UPI", "seed"],
            ["led_04", "cus_62", "opening", 12500, "2026-11-01", "Opening balance", "seed"],
            ["led_05", "cus_63", "opening", 25000, "2026-11-05", "Opening balance", "seed"],
        ],
    ),
    "Suppliers": (
        ["supplier_id", "shop_id", "name", "aliases"],
        [
            ["sup_01", "shop_demo", "Saravana Traders", "Saravana; Saravana delivery; சரவணா டிரேடர்ஸ்"],
            ["sup_02", "shop_demo", "Kaveri Agencies", "Kaveri; Kaveri wholesale"],
        ],
    ),
    "SupplierPriceHistory": (
        ["history_id", "supplier_id", "product_id", "rate_paise", "date", "source"],
        [
            ["sph_01", "sup_01", "prd_07", 9600, "2026-11-15", "owner_approved"],
            ["sph_02", "sup_01", "prd_12", 10000, "2026-11-15", "owner_approved"],
            ["sph_03", "sup_01", "prd_13", 28000, "2026-11-15", "po"],
        ],
    ),
    "PurchaseOrders": (
        ["po_id", "supplier_id", "date", "status"],
        [["po_01", "sup_01", "2026-11-28", "confirmed"]],
    ),
    "POItems": (
        ["po_item_id", "po_id", "product_id", "qty", "unit", "rate_paise", "source"],
        [
            ["poi_01", "po_01", "prd_07", 12, "bottle", 10000, "po"],
            ["poi_02", "po_01", "prd_12", 10, "pack", 10000, "po"],
            ["poi_03", "po_01", "prd_13", 5, "bag", 28000, "po"],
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
