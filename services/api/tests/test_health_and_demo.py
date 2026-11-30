"""Tests for services/api health, demo readiness, seed, ledger math, and tenant isolation."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import _engine_cache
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


def test_health_and_config_keyless_demo_mode(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        r_root = client.get("/health")
        assert r_root.status_code == 200
        assert r_root.json()["status"] == "ok"
        assert r_root.json()["demo_mode"] is True

        r_api = client.get("/api/v1/health")
        assert r_api.status_code == 200
        assert r_api.json()["service"] == "retaivo-api"

        r_cfg = client.get("/api/v1/config")
        assert r_cfg.status_code == 200
        body = r_cfg.json()
        assert body["demo_mode"] is True
        assert body["providers"]["sarvam_doc_ai"] is False
        assert "ta-IN" in body["languages"]


def test_seeded_ledger_and_ambiguity_and_tenant_isolation(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        # 1. Ambiguous customer returns 409 AMBIGUOUS_CUSTOMER
        ambig = client.get("/api/v1/customers/balance?name=ramesh", headers={"X-Shop-Id": "shop_demo"})
        assert ambig.status_code == 409
        err = ambig.json()["error"]
        assert err["code"] == "AMBIGUOUS_CUSTOMER"
        assert len(err["details"]["candidates"]) == 2

        # 2. Exact match returns integer paise 40000 (50000 + 30000 - 40000)
        bal = client.get("/api/v1/customers/balance?name=Ramesh%20Kumar", headers={"X-Shop-Id": "shop_demo"})
        assert bal.status_code == 200
        data = bal.json()
        assert data["balance_paise"] == 40000
        assert isinstance(data["balance_paise"], int)
        assert data["speak"]["amount_rupees"] == 400

        # 3. Tenant isolation: another shop cannot read shop_demo records
        other_shop = client.get("/api/v1/customers/cus_61/balance", headers={"X-Shop-Id": "shop_other"})
        assert other_shop.status_code == 404
        assert other_shop.json()["error"]["code"] == "NOT_FOUND"

        # 4. Keyterms obey <= 50 and <= 64 chars contract
        kt = client.get("/api/v1/voice/keyterms?supplier_id=sup_01", headers={"X-Shop-Id": "shop_demo"})
        assert kt.status_code == 200
        kt_data = kt.json()
        assert len(kt_data["keyterms"]) <= 50
        assert all(len(term) <= 64 for term in kt_data["keyterms"])


def test_customer_balance_matching_normalization_ambiguity_and_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify safe customer matching against actual seeded workbook records and strict shop isolation."""
    from app.core.db import Customer, CustomerLedger, Shop, get_session_factory

    with _make_client(tmp_path, monkeypatch) as client:
        # Exact, case-insensitive, whitespace, and punctuation variants for seeded cus_61 (Ramesh Kumar)
        for query in (
            "Ramesh Kumar",
            "rAmEsH kUmAr",
            "   Ramesh Kumar   ",
            "Ramesh    Kumar",
            "Ramesh, Kumar.",
            "Ramesh-Kumar",
            "Ramesh Kumar's",
            "Ramesh Kumar, Anna Nagar",
            "Ramesh Anna Nagar",
        ):
            res = client.get(
                "/api/v1/customers/balance",
                params={"name": query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200, f"Expected 200 for {query!r}, got {res.status_code}: {res.text}"
            payload = res.json()
            assert payload["customer"]["id"] == "cus_61"
            assert payload["customer"]["name"] == "Ramesh Kumar"  # Original display name preserved
            assert payload["balance_paise"] == 40000

        # Partial name & punctuation variants for seeded cus_63 (Lakshmi Narayanan) and cus_64 (Suresh G)
        lakshmi = client.get(
            "/api/v1/customers/balance",
            params={"name": "Lakshmi"},
            headers={"X-Shop-Id": "shop_demo"},
        )
        assert lakshmi.status_code == 200
        assert lakshmi.json()["customer"]["id"] == "cus_63"
        assert lakshmi.json()["customer"]["name"] == "Lakshmi Narayanan"
        assert lakshmi.json()["balance_paise"] == 25000

        for suresh_query in ("Suresh", "Suresh G.", "suresh   g"):
            suresh = client.get(
                "/api/v1/customers/balance",
                params={"name": suresh_query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert suresh.status_code == 200
            assert suresh.json()["customer"]["id"] == "cus_64"
            assert suresh.json()["customer"]["name"] == "Suresh G"
            assert suresh.json()["balance_paise"] == 0

        # Ambiguous customer name ("Ramesh" matches both cus_61 and cus_62) never silently chooses one
        for ambiguous_query in ("Ramesh", "Ramesh's", "  ramesh  ", "Ramesh?"):
            ambig = client.get(
                "/api/v1/customers/balance",
                params={"name": ambiguous_query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert ambig.status_code == 409
            err = ambig.json()["error"]
            assert err["code"] == "AMBIGUOUS_CUSTOMER"
            candidate_ids = {c["id"] for c in err["details"]["candidates"]}
            assert candidate_ids == {"cus_61", "cus_62"}

        # Customer not found (including whitespace-only and punctuation-only queries)
        for missing_query in ("Unknown Customer", "   ", "..."):
            missing = client.get(
                "/api/v1/customers/balance",
                params={"name": missing_query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "NOT_FOUND"

        # Same customer name in a second shop must remain strictly tenant-isolated
        factory = get_session_factory()
        with factory() as db:
            db.add(Shop(id="shop_other", name="Other Kirana", language="en-IN", timezone="Asia/Kolkata"))
            db.add(
                Customer(
                    id="cus_other_1",
                    shop_id="shop_other",
                    name="Ramesh Kumar",
                    locality="Indiranagar",
                    aliases_json='["Ramesh", "Ramesh Kumar"]',
                )
            )
            db.add(
                CustomerLedger(
                    id="led_other_1",
                    shop_id="shop_other",
                    customer_id="cus_other_1",
                    kind="opening",
                    amount_paise=77500,
                    ts="2026-11-01",
                    ref="Opening",
                    source="test",
                )
            )
            db.commit()

        # shop_other sees only its own Ramesh Kumar (unique in shop_other, no leakage from shop_demo)
        other_res = client.get(
            "/api/v1/customers/balance",
            params={"name": "Ramesh"},
            headers={"X-Shop-Id": "shop_other"},
        )
        assert other_res.status_code == 200
        assert other_res.json()["customer"]["id"] == "cus_other_1"
        assert other_res.json()["balance_paise"] == 77500

        # shop_demo still sees only its own two Ramesh records (cus_61, cus_62), never cus_other_1
        demo_ambig = client.get(
            "/api/v1/customers/balance",
            params={"name": "Ramesh"},
            headers={"X-Shop-Id": "shop_demo"},
        )
        assert demo_ambig.status_code == 409
        assert {c["id"] for c in demo_ambig.json()["error"]["details"]["candidates"]} == {"cus_61", "cus_62"}

        # Cross-shop ID access remains blocked
        assert (
            client.get("/api/v1/customers/cus_other_1/balance", headers={"X-Shop-Id": "shop_demo"}).status_code
            == 404
        )
        assert (
            client.get("/api/v1/customers/cus_61/balance", headers={"X-Shop-Id": "shop_other"}).status_code
            == 404
        )


def test_multilingual_indic_customer_lookup_preserves_ambiguity_and_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify Tamil, Hindi, Telugu, and Kannada script names resolve against seeded shop_demo customers."""
    with _make_client(tmp_path, monkeypatch) as client:
        # Ambiguous "Ramesh" in all 4 Indic scripts -> 409 AMBIGUOUS_CUSTOMER (cus_61 + cus_62)
        for indic_ramesh in ("ரமேஷ்", "रमेश", "రమేష్", "ರಮೇಶ್"):
            res = client.get(
                "/api/v1/customers/balance",
                params={"name": indic_ramesh},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 409, f"Expected 409 for {indic_ramesh!r}, got {res.status_code}"
            ids = {c["id"] for c in res.json()["error"]["details"]["candidates"]}
            assert ids == {"cus_61", "cus_62"}

        # Exact "Ramesh Kumar" in Tamil, Hindi, Telugu, Kannada -> cus_61 (40000 paise)
        for indic_kumar in ("ரமேஷ் குமார்", "रमेश कुमार", "రమేష్ కుమార్", "ರಮೇಶ್ ಕುಮಾರ್"):
            res = client.get(
                "/api/v1/customers/balance",
                params={"name": indic_kumar},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200, f"Expected 200 for {indic_kumar!r}, got {res.status_code}: {res.text}"
            body = res.json()
            assert body["customer"]["id"] == "cus_61"
            assert body["customer"]["name"] == "Ramesh Kumar"
            assert body["balance_paise"] == 40000

        # Ramesh Babu in Tamil/Hindi -> cus_62 (12500 paise)
        for indic_babu in ("ரமேஷ் பாபு", "रमेश बाबू"):
            res = client.get(
                "/api/v1/customers/balance",
                params={"name": indic_babu},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200, f"Expected 200 for {indic_babu!r}, got {res.status_code}: {res.text}"
            assert res.json()["customer"]["id"] == "cus_62"
            assert res.json()["balance_paise"] == 12500

        # Lakshmi in Hindi, Tamil (both spellings), Telugu, Kannada -> cus_63 (25000 paise)
        for indic_lakshmi in ("लक्ष्मी", "லக்ஷ்மி", "லட்சுமி", "లక్ష్మి", "ಲಕ್ಷ್ಮಿ"):
            res = client.get(
                "/api/v1/customers/balance",
                params={"name": indic_lakshmi},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200, f"Expected 200 for {indic_lakshmi!r}, got {res.status_code}: {res.text}"
            assert res.json()["customer"]["id"] == "cus_63"
            assert res.json()["balance_paise"] == 25000

        # Non-existent Indic names must return 404 (never fabricate)
        for unknown in ("விக்ரம்", "विक्रम"):
            res = client.get(
                "/api/v1/customers/balance",
                params={"name": unknown},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 404

        # Tenant isolation holds for Indic queries too
        other = client.get(
            "/api/v1/customers/balance",
            params={"name": "ரமேஷ் குமார்"},
            headers={"X-Shop-Id": "shop_other"},
        )
        assert other.status_code == 404


def test_seeded_suppliers_and_products_list_endpoints_and_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify read-only /suppliers and /products list endpoints return only real DB fields and isolate tenants."""
    with _make_client(tmp_path, monkeypatch) as client:
        sup_res = client.get("/api/v1/suppliers", headers={"X-Shop-Id": "shop_demo"})
        assert sup_res.status_code == 200
        suppliers = sup_res.json()["suppliers"]
        assert [s["name"] for s in suppliers] == ["Saravana Traders", "Kaveri Agencies"]
        assert set(suppliers[0].keys()) == {"id", "name", "aliases"}
        assert "சரவணா டிரேடர்ஸ்" in suppliers[0]["aliases"]

        sup_search = client.get("/api/v1/suppliers", params={"q": "kaveri"}, headers={"X-Shop-Id": "shop_demo"})
        assert sup_search.status_code == 200
        assert [s["name"] for s in sup_search.json()["suppliers"]] == ["Kaveri Agencies"]

        sup_other = client.get("/api/v1/suppliers", headers={"X-Shop-Id": "shop_other"})
        assert sup_other.status_code == 200
        assert sup_other.json()["suppliers"] == []

        prod_res = client.get("/api/v1/products", headers={"X-Shop-Id": "shop_demo"})
        assert prod_res.status_code == 200
        products = prod_res.json()["products"]
        assert len(products) == 35
        assert set(products[0].keys()) == {"id", "canonical_name", "brand", "pack_size", "unit", "mrp_paise", "aliases"}
        assert "stock_qty" not in products[0]

        prod_tamil = client.get(
            "/api/v1/products",
            params={"q": "ஃபார்ச்சூன் ஆயில்"},
            headers={"X-Shop-Id": "shop_demo"},
        )
        assert prod_tamil.status_code == 200
        assert any(p["id"] == "prd_07" for p in prod_tamil.json()["products"])

        prod_other = client.get("/api/v1/products", headers={"X-Shop-Id": "shop_other"})
        assert prod_other.status_code == 200
        assert prod_other.json()["products"] == []


def test_product_resolver_stt_variations_mrp_ambiguity_and_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify exact, STT-typo, partial, ambiguous, unknown, and multilingual product resolution with real MRP."""
    with _make_client(tmp_path, monkeypatch) as client:
        # 1-3. Exact + STT variations for Aavin Blue Milk 500 ml (prd_01, MRP 2400 paise = ₹24)
        for query in (
            "Aavin Blue Milk 500 ml",
            "Avin Blue Milk 500 ml",
            "aavin blue milk 500ml",
            "Aavin milk",
            "Blue milk 500 ml",
        ):
            res = client.get(
                "/api/v1/products/resolve",
                params={"q": query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["decision"] == "AUTO", f"Expected AUTO for {query!r}, got {body}"
            top = body["candidates"][0]
            assert top["product_id"] == "prd_01"
            assert top["name"] == "Aavin Blue Milk 500 ml"
            assert top["brand"] == "Aavin"
            assert top["pack_size"] == "500 ml"
            assert top["unit"] == "pouch"
            assert top["mrp_paise"] == 2400

        # 4. Amul Taaza Milk 1 L lookup and ₹72 (7200 paise) MRP
        for query in ("Amul Taaza Milk 1 L", "Amul milk", "amul taaza milk 1 litre"):
            res = client.get(
                "/api/v1/products/resolve",
                params={"q": query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["decision"] == "AUTO", f"Expected AUTO for {query!r}, got {body}"
            top = body["candidates"][0]
            assert top["product_id"] == "prd_02"
            assert top["name"] == "Amul Taaza Milk 1 L"
            assert top["brand"] == "Amul"
            assert top["mrp_paise"] == 7200

        # 5. Ambiguous product queries return ASK instead of selecting arbitrarily
        for ambig_query, expected_ids in (
            ("Amul", {"prd_02", "prd_03"}),
            ("Fortune oil", {"prd_07", "prd_08"}),
        ):
            res = client.get(
                "/api/v1/products/resolve",
                params={"q": ambig_query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["decision"] == "ASK", f"Expected ASK for {ambig_query!r}, got {body}"
            found_ids = {c["product_id"] for c in body["candidates"]}
            assert expected_ids.issubset(found_ids)

        # 6. Unknown product returns NO_MATCH (never invents a price)
        unknown = client.get(
            "/api/v1/products/resolve",
            params={"q": "Quantum Unobtainium Bar"},
            headers={"X-Shop-Id": "shop_demo"},
        )
        assert unknown.status_code == 200
        assert unknown.json()["decision"] == "NO_MATCH"
        assert unknown.json()["candidates"] == []

        # Tamil & Hindi multilingual aliases still resolve with real MRP
        for alias_query, expected_pid, expected_mrp in (
            ("ஃபார்ச்சூன் ஆயில்", "prd_07", 11000),
            ("आशीर्वाद आटा", "prd_13", 31000),
        ):
            res = client.get(
                "/api/v1/products/resolve",
                params={"q": alias_query},
                headers={"X-Shop-Id": "shop_demo"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["decision"] == "AUTO"
            assert body["candidates"][0]["product_id"] == expected_pid
            assert body["candidates"][0]["mrp_paise"] == expected_mrp

        # Tenant isolation on product resolver
        other_shop = client.get(
            "/api/v1/products/resolve",
            params={"q": "Aavin Blue Milk 500 ml"},
            headers={"X-Shop-Id": "shop_other"},
        )
        assert other_shop.status_code == 200
        assert other_shop.json()["decision"] == "NO_MATCH"
        assert other_shop.json()["candidates"] == []

