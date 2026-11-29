from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.core.config import Settings

DEFAULT_FIXTURE = {
    "provider": "fixture",
    "header": {
        "supplier_name": {"value": "Saravana Traders", "confidence": 1.0, "source": {"page": 1, "bbox": [0.07, 0.10, 0.80, 0.18]}},
        "invoice_no": {"value": "ST-4471", "confidence": 1.0, "source": {"page": 1, "bbox": [0.07, 0.19, 0.45, 0.24]}},
        "date": {"value": "2026-11-28", "confidence": 1.0, "source": {"page": 1, "bbox": [0.46, 0.19, 0.75, 0.24]}},
    },
    "lines": [
        {
            "line_no": 4,
            "raw_description": "Fortune Sunlite Oil 1 L",
            "product_id": "prd_07",
            "match_decision": "AUTO",
            "qty": {"value": 12, "confidence": 0.96},
            "unit": "bottle",
            "rate_paise": {"value": 10000, "confidence": 0.91},
            "amount_paise": {"value": 120000, "confidence": 0.93},
            "source": {"page": 1, "bbox": [0.08, 0.39, 0.92, 0.47]},
        },
        {
            "line_no": 6,
            "raw_description": "Surf Excel 1 kg",
            "product_id": "prd_12",
            "match_decision": "AUTO",
            "qty": {"value": 10, "confidence": 0.62},
            "unit": "pack",
            "rate_paise": {"value": 10000, "confidence": 0.91},
            "amount_paise": {"value": 100000, "confidence": 0.93},
            "source": {"page": 1, "bbox": [0.08, 0.48, 0.92, 0.56]},
        },
    ],
    "arithmetic_ok": True,
    "review_required": [
        {"line_no": 6, "field": "qty", "reason": "fixture demonstrates low-confidence clarification"}
    ],
}


def _load_fixture_from_samples(samples_dir: Path) -> dict[str, Any]:
    candidate = samples_dir / "invoice_sample" / "invoice-saravana-001.extraction.json"
    if candidate.exists():
        data = json.loads(candidate.read_text(encoding="utf-8"))
        data["provider"] = "fixture"
        return data
    return dict(DEFAULT_FIXTURE)


def _validate_and_flag(extraction: dict[str, Any]) -> dict[str, Any]:
    lines = extraction.get("lines", [])
    review_required = list(extraction.get("review_required", []))
    existing_keys = {(r.get("line_no"), r.get("field")) for r in review_required}
    arithmetic_ok = True

    for line in lines:
        line_no = line.get("line_no", 0)
        qty_obj = line.get("qty", {})
        rate_obj = line.get("rate_paise", {})
        amt_obj = line.get("amount_paise", {})

        qty_val = int(qty_obj.get("value", 0)) if isinstance(qty_obj, dict) else int(qty_obj or 0)
        rate_val = int(rate_obj.get("value", 0)) if isinstance(rate_obj, dict) else int(rate_obj or 0)
        amt_val = int(amt_obj.get("value", 0)) if isinstance(amt_obj, dict) else int(amt_obj or 0)

        qty_conf = float(qty_obj.get("confidence", 1.0)) if isinstance(qty_obj, dict) else 1.0
        rate_conf = float(rate_obj.get("confidence", 1.0)) if isinstance(rate_obj, dict) else 1.0

        if qty_conf < 0.70 and (line_no, "qty") not in existing_keys:
            review_required.append({
                "line_no": line_no,
                "field": "qty",
                "reason": f"confidence {qty_conf:.2f} < 0.70",
            })
        if rate_conf < 0.70 and (line_no, "rate_paise") not in existing_keys:
            review_required.append({
                "line_no": line_no,
                "field": "rate_paise",
                "reason": f"confidence {rate_conf:.2f} < 0.70",
            })
        if amt_val and qty_val * rate_val != amt_val:
            arithmetic_ok = False
            if (line_no, "amount_paise") not in existing_keys:
                review_required.append({
                    "line_no": line_no,
                    "field": "amount_paise",
                    "reason": f"{qty_val} x {rate_val} != {amt_val}",
                })

    extraction["arithmetic_ok"] = arithmetic_ok
    extraction["review_required"] = review_required
    return extraction


async def extract_document(content: bytes, filename: str, provider: str, settings: "Settings") -> dict[str, Any]:
    if provider == "fixture" or settings.is_demo_mode:
        return _validate_and_flag(_load_fixture_from_samples(settings.samples_dir))
    return await _extract_sarvam(content, filename, settings)


async def _extract_sarvam(content: bytes, filename: str, settings: "Settings") -> dict[str, Any]:
    import httpx
    api_key = settings.sarvam_api_key.get_secret_value() if settings.sarvam_api_key else ""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://api.sarvam.ai/document-ai/extract",
                headers={"api-subscription-key": api_key},
                files={"file": (filename, content, "application/octet-stream")},
            )
            if response.status_code == 200:
                raw = response.json()
                normalized = {
                    "provider": "sarvam_document_ai",
                    "header": raw.get("header", {}),
                    "lines": raw.get("line_items", raw.get("lines", [])),
                    "arithmetic_ok": raw.get("arithmetic_ok", True),
                    "review_required": raw.get("low_confidence_fields", raw.get("review_required", [])),
                }
                return _validate_and_flag(normalized)
    except Exception:
        pass
    return _validate_and_flag(_load_fixture_from_samples(settings.samples_dir))
