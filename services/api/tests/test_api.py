import io
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import POItem, PendingAction, Product, _engine_cache, get_session_factory
from app.main import create_app


def _make_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()
    _engine_cache.clear()
    app = create_app()
    return TestClient(app)


def test_health_config_and_demo_reset(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert r.json()["demo_mode"] is True

        r2 = client.get("/api/v1/health")
        assert r2.status_code == 200
        assert r2.json()["service"] == "retaivo-api"

        r3 = client.get("/api/v1/config")
        assert r3.status_code == 200
        body = r3.json()
        assert body["demo_mode"] is True
        assert body["providers"]["sarvam_doc_ai"] is False
        assert "ta-IN" in body["languages"]

        idem = str(uuid.uuid4())
        r4 = client.post(
            "/api/v1/demo/reset",
            headers={"X-Shop-Id": "shop_demo", "Idempotency-Key": idem},
        )
        assert r4.status_code == 200
        reset_data = r4.json()
        assert reset_data["seeded_products"] == 35
        assert reset_data["seeded_customers"] >= 4

        r4_replay = client.post(
            "/api/v1/demo/reset",
            headers={"X-Shop-Id": "shop_demo", "Idempotency-Key": idem},
        )
        assert r4_replay.status_code == 200
        assert r4_replay.json() == reset_data


def test_customer_ledger_ambiguity_and_isolation(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        r = client.get("/api/v1/customers/balance?name=ramesh", headers={"X-Shop-Id": "shop_demo"})
        assert r.status_code == 409
        err = r.json()["error"]
        assert err["code"] == "AMBIGUOUS_CUSTOMER"
        assert len(err["details"]["candidates"]) == 2

        r2 = client.get("/api/v1/customers/balance?name=Ramesh%20Kumar", headers={"X-Shop-Id": "shop_demo"})
        assert r2.status_code == 200
        data = r2.json()
        assert data["balance_paise"] == 40000
        assert isinstance(data["balance_paise"], int)
        assert data["speak"]["amount_rupees"] == 400

        r3 = client.get("/api/v1/customers/cus_61/balance", headers={"X-Shop-Id": "shop_other"})
        assert r3.status_code == 404
        assert r3.json()["error"]["code"] == "NOT_FOUND"

        idem = str(uuid.uuid4())
        r4 = client.post(
            "/api/v1/customers/cus_61/ledger",
            json={"kind": "payment", "amount_paise": 10000, "ref": "CASH", "source": "tap"},
            headers={"X-Shop-Id": "shop_demo", "Idempotency-Key": idem},
        )
        assert r4.status_code == 201
        assert r4.json()["balance_paise"] == 30000

        r5 = client.post(
            "/api/v1/customers/cus_61/ledger",
            json={"kind": "payment", "amount_paise": 5000, "ref": "CASH", "source": "tap"},
            headers={"X-Shop-Id": "shop_demo", "Idempotency-Key": idem},
        )
        assert r5.status_code == 409
        assert r5.json()["error"]["code"] == "IDEMPOTENCY_MISMATCH"


def test_product_supplier_resolver_and_keyterms(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        headers = {"X-Shop-Id": "shop_demo"}

        r_ambig = client.get("/api/v1/products/resolve?q=fortune%20oil", headers=headers)
        assert r_ambig.status_code == 200
        assert r_ambig.json()["decision"] in ("AUTO", "ASK")
        assert len(r_ambig.json()["candidates"]) >= 2

        r_pack = client.get("/api/v1/products/resolve?q=fortune%20oil%201%20L", headers=headers)
        assert r_pack.status_code == 200
        assert r_pack.json()["candidates"][0]["product_id"] == "prd_07"
        assert r_pack.json()["decision"] == "AUTO"

        r_tamil = client.get("/api/v1/products/resolve?q=ஃபார்ச்சூன்%20ஆயில்", headers=headers)
        assert r_tamil.status_code == 200
        assert r_tamil.json()["candidates"][0]["product_id"] == "prd_07"

        r_hindi = client.get("/api/v1/products/resolve?q=सर्फ%20डिटर्जेंट", headers=headers)
        assert r_hindi.status_code == 200
        assert r_hindi.json()["candidates"][0]["product_id"] == "prd_12"

        r_add = client.post(
            "/api/v1/products/prd_07/aliases",
            json={"alias": "sunlite oil", "language": "en-IN", "source": "owner_correction"},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_add.status_code == 201

        r_sup = client.get("/api/v1/suppliers/resolve?q=saravana", headers=headers)
        assert r_sup.status_code == 200
        assert r_sup.json()["candidates"][0]["supplier_id"] == "sup_01"

        r_ph = client.get("/api/v1/price-history?supplier_id=sup_01&product_id=prd_07", headers=headers)
        assert r_ph.status_code == 200
        assert r_ph.json()["entries"][0]["rate_paise"] == 9600

        r_kt = client.get("/api/v1/voice/keyterms?supplier_id=sup_01", headers=headers)
        assert r_kt.status_code == 200
        kt = r_kt.json()
        assert len(kt["keyterms"]) <= 50
        assert all(len(t) <= 64 for t in kt["keyterms"])


def test_imports_workflow(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        headers = {"X-Shop-Id": "shop_demo"}

        r_tpl = client.get("/api/v1/imports/template?kind=customers&format=csv", headers=headers)
        assert r_tpl.status_code == 200
        assert "opening_balance_paise" in r_tpl.content.decode()

        csv_body = "Name,Area,Mobile,Pending\nKarthik,Adyar,9999900001,15000\nKarthik,Velachery,9999900002,-50\n"
        r_up = client.post(
            "/api/v1/imports",
            files={"file": ("customers.csv", io.BytesIO(csv_body.encode()), "text/csv")},
            data={"kind": "customers"},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_up.status_code == 201
        imp = r_up.json()
        imp_id = imp["import_id"]
        assert imp_id.startswith("imp_")
        assert imp["row_count"] == 2
        assert any(iss["code"] == "DUPLICATE_NAME" for iss in imp["issues"])
        assert any(iss["code"] == "INCONSISTENT_BALANCE" for iss in imp["issues"])

        r_map = client.put(
            f"/api/v1/imports/{imp_id}/mapping",
            json={
                "mapping": {
                    "Name": "customer.name",
                    "Area": "customer.locality",
                    "Mobile": "customer.phone",
                    "Pending": "ledger.opening_balance_paise",
                }
            },
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_map.status_code == 200

        r_prev = client.get(f"/api/v1/imports/{imp_id}/preview", headers=headers)
        assert r_prev.status_code == 200

        r_conf = client.post(
            f"/api/v1/imports/{imp_id}/confirm",
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_conf.status_code == 200
        conf = r_conf.json()
        assert conf["status"] == "confirmed"
        assert conf["committed_rows"] == 2
        assert conf["audit_id"].startswith("aud_")


def test_full_receiving_reconciliation_claim_and_pdf(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        headers = {"X-Shop-Id": "shop_demo"}

        r_rcv = client.post(
            "/api/v1/receiving-sessions",
            json={"supplier_id": "sup_01", "po_id": "po_01", "source": "voice"},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_rcv.status_code == 201
        session_id = r_rcv.json()["id"]
        assert session_id.startswith("rcv_")

        r_doc = client.post(
            "/api/v1/documents",
            files={"file": ("invoice.svg", b"<svg></svg>", "image/svg+xml")},
            data={"kind": "invoice", "receiving_session_id": session_id},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_doc.status_code == 202
        doc = r_doc.json()
        assert doc["id"].startswith("doc_")
        assert len(doc["lines"]) == 2
        assert len(doc["review_required"]) >= 1

        line_to_patch = doc["lines"][1]["id"]
        r_patch = client.patch(
            f"/api/v1/receiving-sessions/{session_id}/invoice-lines/{line_to_patch}",
            json={"qty": 10},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["corrected"] is True
        assert r_patch.json()["original"]["qty"] == 10

        r_rec = client.post(
            f"/api/v1/receiving-sessions/{session_id}/received",
            json={
                "items": [
                    {"product_id": "prd_07", "accepted_qty": 10, "damaged_qty": 0},
                    {"product_id": "prd_12", "accepted_qty": 8, "damaged_qty": 2},
                ],
                "source": "voice",
                "utterance_id": "utt_0031",
                "transcript": "fortune oil 10 received, detergent 8 good 2 damaged",
            },
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_rec.status_code == 200
        assert r_rec.json()["status"] == "awaiting_confirmation"

        from PIL import Image as PILImage
        img_buf = io.BytesIO()
        PILImage.new("RGB", (20, 20), color=(200, 50, 50)).save(img_buf, format="PNG")
        r_photo = client.post(
            f"/api/v1/receiving-sessions/{session_id}/photos",
            files={"file": ("damaged.png", io.BytesIO(img_buf.getvalue()), "image/png")},
            data={"line_id": line_to_patch},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_photo.status_code == 201

        r_recon = client.get(
            f"/api/v1/receiving-sessions/{session_id}/reconciliation?mode=three_way",
            headers=headers,
        )
        assert r_recon.status_code == 200
        recon = r_recon.json()
        assert recon["totals"]["potential_shortage_paise"] == 20000
        assert recon["totals"]["potential_damage_paise"] == 20000
        assert recon["totals"]["potential_rate_variance_paise"] == 4800
        assert recon["totals"]["total_potential_paise"] == 44800
        assert recon["disclaimer"] == "Potential discrepancies for owner review. Not proof of supplier liability."

        r_inv_mode = client.get(
            f"/api/v1/receiving-sessions/{session_id}/reconciliation?mode=invoice_vs_received",
            headers=headers,
        )
        assert r_inv_mode.status_code == 200
        assert r_inv_mode.json()["mode"] == "invoice_vs_received"

        r_prop = client.post(
            f"/api/v1/receiving-sessions/{session_id}/propose-claim",
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_prop.status_code == 201
        prop = r_prop.json()
        claim_id = prop["claim"]["id"]
        action_id = prop["pending_action"]["id"]
        assert prop["claim"]["total_potential_paise"] == 44800

        r_pdf_early = client.get(f"/api/v1/claims/{claim_id}/pdf", headers=headers)
        assert r_pdf_early.status_code == 409

        r_conf = client.post(
            f"/api/v1/pending-actions/{action_id}/confirm",
            json={"via": "voice", "utterance_id": "utt_0036", "transcript": "haan approve"},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_conf.status_code == 200
        conf = r_conf.json()
        assert conf["action"]["status"] == "confirmed"
        assert conf["claim"]["status"] == "approved"
        assert conf["session"]["status"] == "closed"
        assert conf["audit_id"].startswith("aud_")

        r_claim = client.get(f"/api/v1/claims/{claim_id}", headers=headers)
        assert r_claim.status_code == 200
        assert r_claim.json()["status"] == "approved"

        r_pdf = client.get(f"/api/v1/claims/{claim_id}/pdf", headers=headers)
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"] == "application/pdf"
        assert r_pdf.content.startswith(b"%PDF")

        r_aud = client.get(f"/api/v1/audit?entity_id={claim_id}", headers=headers)
        assert r_aud.status_code == 200
        assert any(e["action"] == "claim_approved" for e in r_aud.json()["entries"])


def test_pending_action_reject_and_expiry(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        headers = {"X-Shop-Id": "shop_demo"}
        r_rcv = client.post(
            "/api/v1/receiving-sessions",
            json={"supplier_id": "sup_01", "po_id": "po_01"},
            headers=headers,
        )
        session_id = r_rcv.json()["id"]

        prop1 = client.post(f"/api/v1/receiving-sessions/{session_id}/propose-claim", headers=headers).json()
        act1 = prop1["pending_action"]["id"]
        r_rej = client.post(
            f"/api/v1/pending-actions/{act1}/reject",
            json={"via": "tap"},
            headers=headers,
        )
        assert r_rej.status_code == 200
        assert r_rej.json()["action"]["status"] == "rejected"
        assert r_rej.json()["claim"]["status"] == "draft"

        prop2 = client.post(f"/api/v1/receiving-sessions/{session_id}/propose-claim", headers=headers).json()
        act2 = prop2["pending_action"]["id"]

        factory = get_session_factory()
        with factory() as db:
            row = db.get(PendingAction, act2)
            row.expires_at = datetime.now(UTC) - timedelta(seconds=5)
            db.commit()

        r_exp = client.post(
            f"/api/v1/pending-actions/{act2}/confirm",
            json={"via": "tap"},
            headers=headers,
        )
        assert r_exp.status_code == 422
        assert r_exp.json()["error"]["code"] == "INVALID_STATE"


def test_po_only_product_does_not_inflate_shortage_total(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        factory = get_session_factory()
        with factory() as db:
            if not db.get(POItem, "poi_03"):
                db.add(
                    POItem(
                        id="poi_03",
                        shop_id="shop_demo",
                        po_id="po_01",
                        product_id="prd_13",
                        qty=5,
                        unit="bag",
                        rate_paise=28000,
                        source="po",
                    )
                )
                db.commit()

        headers = {"X-Shop-Id": "shop_demo"}
        r_rcv = client.post(
            "/api/v1/receiving-sessions",
            json={"supplier_id": "sup_01", "po_id": "po_01", "source": "voice"},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_rcv.status_code == 201
        session_id = r_rcv.json()["id"]

        r_doc = client.post(
            "/api/v1/documents",
            files={"file": ("invoice.svg", b"<svg></svg>", "image/svg+xml")},
            data={"kind": "invoice", "receiving_session_id": session_id},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_doc.status_code == 202

        r_rec = client.post(
            f"/api/v1/receiving-sessions/{session_id}/received",
            json={
                "items": [
                    {"product_id": "prd_07", "accepted_qty": 10, "damaged_qty": 0},
                    {"product_id": "prd_12", "accepted_qty": 8, "damaged_qty": 2},
                ],
                "source": "voice",
                "utterance_id": "utt_0031",
            },
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r_rec.status_code == 200

        r_recon = client.get(
            f"/api/v1/receiving-sessions/{session_id}/reconciliation?mode=three_way",
            headers=headers,
        )
        assert r_recon.status_code == 200
        recon = r_recon.json()
        assert recon["totals"]["potential_shortage_paise"] == 20000
        assert recon["totals"]["potential_damage_paise"] == 20000
        assert recon["totals"]["potential_rate_variance_paise"] == 4800
        assert recon["totals"]["total_potential_paise"] == 44800

        po_only_rows = [row for row in recon["rows"] if row["product_id"] == "prd_13"]
        assert len(po_only_rows) == 1
        assert po_only_rows[0]["po_qty"] == 5
        assert po_only_rows[0]["invoice_qty"] is None
        assert po_only_rows[0]["shortage_qty"] == 0
        assert po_only_rows[0]["potential_value_paise"] == 0
        assert "PO_ONLY_REVIEW" in po_only_rows[0]["flags"]
        assert "POTENTIAL_SHORTAGE" not in po_only_rows[0]["flags"]
