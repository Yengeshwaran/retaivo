from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.core.db import Claim

FONT_CANDIDATES = [
    ("RetaivoUnicode", "C:/Windows/Fonts/Nirmala.ttf"),
    ("RetaivoUnicode", "C:/Windows/Fonts/Nirmala.ttc"),
    ("RetaivoUnicode", "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf"),
    ("RetaivoUnicode", "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"),
    ("RetaivoUnicode", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]


def _register_unicode_font() -> str:
    for font_name, font_path in FONT_CANDIDATES:
        if Path(font_path).exists() and font_path.lower().endswith(".ttf"):
            try:
                if font_name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(font_name, font_path))
                return font_name
            except Exception:
                continue
    return "Helvetica"


def generate_claim_pdf(
    claim: "Claim",
    recon: dict,
    settings: "Settings",
    shop_name: str = "Sri Murugan Stores",
    shop_address: str = "Chennai",
    supplier_name: str = "",
    supplier_address: str = "",
    evidence_paths: list[str] | None = None,
) -> Path:
    pdf_dir = settings.data_dir / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = pdf_dir / f"{claim.id}.pdf"

    base_font = _register_unicode_font()
    bold_font = "Helvetica-Bold" if base_font == "Helvetica" else base_font

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        rightMargin=1.8 * cm,
        leftMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitleU", parent=styles["Heading1"], fontName=bold_font, fontSize=15, spaceAfter=4)
    heading_style = ParagraphStyle("HeadingU", parent=styles["Heading2"], fontName=bold_font, fontSize=11, spaceAfter=4)
    normal_style = ParagraphStyle("NormalU", parent=styles["Normal"], fontName=base_font, fontSize=9)
    small_style = ParagraphStyle("SmallU", parent=styles["Normal"], fontName=base_font, fontSize=8)

    elements = []
    elements.append(Paragraph("POTENTIAL SUPPLIER DISCREPANCY REPORT — CLAIM DRAFT", title_style))
    elements.append(
        Paragraph(
            "Status: APPROVED DRAFT FOR SUPPLIER REVIEW — Not Proof of Supplier Liability",
            small_style,
        )
    )
    elements.append(Spacer(1, 0.3 * cm))

    reference = recon.get("reference", {})
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    sup_display = supplier_name or reference.get("supplier_name", claim.supplier_id)

    info_data = [
        ["Shop", f"{shop_name} ({shop_address or 'Chennai'})"],
        ["Supplier", f"{sup_display} ({supplier_address or '—'})"],
        ["Claim ID / Status", f"{claim.id} / {claim.status.upper()}"],
        ["Session ID / Mode", f"{claim.session_id} / {recon.get('mode', 'three_way')}"],
        ["PO Reference", f"{reference.get('po_id') or '—'} ({reference.get('po_date') or '—'})"],
        ["Invoice No / Date", f"{reference.get('invoice_no') or '—'} / {reference.get('invoice_date') or '—'}"],
        ["Document ID", str(reference.get("document_id") or "—")],
        ["Generated At", generated_at],
    ]
    info_table = Table(info_data, colWidths=[4.5 * cm, 12.5 * cm])
    info_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2f6")),
            ("FONTNAME", (0, 0), (-1, -1), base_font),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ])
    )
    elements.append(info_table)
    elements.append(Spacer(1, 0.4 * cm))

    elements.append(Paragraph("Potential Discrepancy Summary (Integer Paise Math)", heading_style))
    totals = recon.get("totals", {})
    summary_data = [
        ["Category", "Potential Amount (INR)", "Paise"],
        ["Potential Shortage", f"Rs. {totals.get('potential_shortage_paise', 0) / 100:,.2f}", str(totals.get("potential_shortage_paise", 0))],
        ["Potential Damage", f"Rs. {totals.get('potential_damage_paise', 0) / 100:,.2f}", str(totals.get("potential_damage_paise", 0))],
        ["Potential Rate Variance", f"Rs. {totals.get('potential_rate_variance_paise', 0) / 100:,.2f}", str(totals.get("potential_rate_variance_paise", 0))],
        ["Total Potential Claim", f"Rs. {totals.get('total_potential_paise', 0) / 100:,.2f}", str(totals.get("total_potential_paise", 0))],
    ]
    summary_table = Table(summary_data, colWidths=[7 * cm, 5 * cm, 5 * cm])
    summary_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), bold_font),
            ("FONTNAME", (0, 1), (-1, -1), base_font),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#fff3cd")),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    elements.append(summary_table)
    elements.append(Spacer(1, 0.4 * cm))

    elements.append(Paragraph("Line-Item Breakdown & Formulas", heading_style))
    line_rows = [[
        "Product",
        "PO",
        "Inv",
        "Acc",
        "Dmg",
        "Inv Rate",
        "Ref Rate",
        "Formula",
        "Potential",
    ]]
    for row in recon.get("rows", []):
        pot = row.get("potential_value_paise", 0)
        line_rows.append([
            str(row.get("name", ""))[:26],
            str(row.get("po_qty") if row.get("po_qty") is not None else "—"),
            str(row.get("invoice_qty") if row.get("invoice_qty") is not None else "—"),
            str(row.get("accepted_qty", 0)),
            str(row.get("damaged_qty", 0)),
            f"{(row.get('invoice_rate_paise') or 0) / 100:.2f}",
            f"{(row.get('reference_rate_paise') or 0) / 100:.2f}",
            str(row.get("formula") or "—")[:24],
            f"{pot / 100:.2f}" if pot else "0.00",
        ])

    line_table = Table(
        line_rows,
        colWidths=[4.0 * cm, 1.0 * cm, 1.0 * cm, 1.0 * cm, 1.0 * cm, 1.8 * cm, 1.8 * cm, 3.4 * cm, 2.0 * cm],
    )
    line_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), bold_font),
            ("FONTNAME", (0, 1), (-1, -1), base_font),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("ALIGN", (1, 0), (-1, -1), "CENTER"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ])
    )
    elements.append(line_table)
    elements.append(Spacer(1, 0.3 * cm))

    elements.append(Paragraph("Source Provenance", heading_style))
    for row in recon.get("rows", []):
        flags = ", ".join(row.get("flags", []))
        sources = ", ".join(f"{k}:{v}" for k, v in row.get("sources", {}).items())
        if flags or sources:
            elements.append(
                Paragraph(f"• {row.get('name')}: [{flags or 'OK'}] Sources: {sources}", normal_style)
            )

    if evidence_paths:
        valid_imgs = [
            p for p in evidence_paths
            if Path(p).exists() and Path(p).suffix.lower() in {".png", ".jpg", ".jpeg"}
        ]
        if valid_imgs:
            elements.append(Spacer(1, 0.3 * cm))
            elements.append(Paragraph("Attached Evidence Images", heading_style))
            for img_path in valid_imgs[:4]:
                try:
                    from PIL import Image as PILImage
                    with PILImage.open(img_path) as pil_img:
                        pil_img.load()
                    elements.append(Image(img_path, width=6 * cm, height=4.5 * cm))
                    elements.append(Spacer(1, 0.2 * cm))
                except Exception:
                    elements.append(Paragraph(f"Evidence file: {Path(img_path).name}", small_style))

    elements.append(Spacer(1, 0.4 * cm))
    disclaimer = recon.get("disclaimer", "Potential discrepancies for owner review. Not proof of supplier liability.")
    elements.append(Paragraph(f"<b>Disclaimer:</b> {disclaimer}", small_style))

    doc.build(elements)
    return pdf_path
