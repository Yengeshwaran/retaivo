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

