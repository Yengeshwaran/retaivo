"""Typed HTTP client calling services/api (voice service never writes SQL or computes money)."""

from typing import Any
import uuid

import httpx

from app.config import Settings


class BusinessApiClient:
    """Async client for services/api with 3s timeout and safe GET-only retry."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._base_url = settings.api_base_url.rstrip("/")
        self._shop_id = settings.shop_id
        self._client = client

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers = {"X-Shop-Id": self._shop_id}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        async def _do(client: httpx.AsyncClient) -> httpx.Response:
            for attempt in range(2):
                try:
                    return await client.get(
                        f"{self._base_url}{path}",
                        params=params,
                        headers=self._headers(),
                        timeout=3.0,
                    )
                except httpx.RequestError:
                    if attempt == 1:
                        raise
            raise RuntimeError("Unreachable")

        if self._client is not None:
            return await _do(self._client)
        async with httpx.AsyncClient() as client:
            return await _do(client)

    async def _post(
        self,
        path: str,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> httpx.Response:
        key = idempotency_key or str(uuid.uuid4())

        async def _do(client: httpx.AsyncClient) -> httpx.Response:
            return await client.post(
                f"{self._base_url}{path}",
                json=json_body,
                headers=self._headers(idempotency_key=key),
                timeout=3.0,
            )

        if self._client is not None:
            return await _do(self._client)
        async with httpx.AsyncClient() as client:
            return await _do(client)

    async def get_customer_balance(self, name: str) -> tuple[int, dict[str, Any]]:
        resp = await self._get("/api/v1/customers/balance", params={"name": name})
        return resp.status_code, resp.json()

    async def get_customer_balance_by_id(self, customer_id: str) -> tuple[int, dict[str, Any]]:
        resp = await self._get(f"/api/v1/customers/{customer_id}/balance")
        return resp.status_code, resp.json()

    async def get_keyterms(self, supplier_id: str | None = None) -> list[str]:
        params = {"supplier_id": supplier_id} if supplier_id else None
        resp = await self._get("/api/v1/voice/keyterms", params=params)
        if resp.status_code != 200:
            return []
        return list(resp.json().get("keyterms", []))[:50]

    async def resolve_supplier(self, query: str) -> dict[str, Any]:
        resp = await self._get("/api/v1/suppliers/resolve", params={"q": query})
        return resp.json()

    async def resolve_product(
        self,
        query: str,
        supplier_id: str | None = None,
        limit: int = 3,
    ) -> tuple[int, dict[str, Any]]:
        params: dict[str, Any] = {"q": query, "limit": limit}
        if supplier_id:
            params["supplier_id"] = supplier_id
        resp = await self._get("/api/v1/products/resolve", params=params)
        return resp.status_code, resp.json()

    async def get_price_history(
        self,
        supplier_id: str,
        product_id: str,
        limit: int = 5,
    ) -> tuple[int, dict[str, Any]]:
        resp = await self._get(
            "/api/v1/price-history",
            params={"supplier_id": supplier_id, "product_id": product_id, "limit": limit},
        )
        return resp.status_code, resp.json()

    async def create_receiving_session(
        self,
        supplier_id: str,
        po_id: str | None = None,
        source: str = "voice",
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        resp = await self._post(
            "/api/v1/receiving-sessions",
            json_body={"supplier_id": supplier_id, "po_id": po_id, "source": source},
            idempotency_key=idempotency_key,
        )
        return resp.status_code, resp.json()

    async def record_received(
        self,
        session_id: str,
        items: list[dict[str, Any]],
        source: str = "voice",
        utterance_id: str | None = None,
        transcript: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        body: dict[str, Any] = {"items": items, "source": source}
        if utterance_id:
            body["utterance_id"] = utterance_id
        if transcript:
            body["transcript"] = transcript
        resp = await self._post(
            f"/api/v1/receiving-sessions/{session_id}/received",
            json_body=body,
            idempotency_key=idempotency_key,
        )
        return resp.status_code, resp.json()

    async def get_reconciliation(
        self,
        session_id: str,
        mode: str = "three_way",
    ) -> tuple[int, dict[str, Any]]:
        resp = await self._get(
            f"/api/v1/receiving-sessions/{session_id}/reconciliation",
            params={"mode": mode},
        )
        return resp.status_code, resp.json()

    async def propose_claim(
        self,
        session_id: str,
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        resp = await self._post(
            f"/api/v1/receiving-sessions/{session_id}/propose-claim",
            json_body={},
            idempotency_key=idempotency_key,
        )
        return resp.status_code, resp.json()

    async def confirm_pending_action(
        self,
        action_id: str,
        via: str = "voice",
        utterance_id: str | None = None,
        transcript: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        body: dict[str, Any] = {"via": via}
        if utterance_id:
            body["utterance_id"] = utterance_id
        if transcript:
            body["transcript"] = transcript
        resp = await self._post(
            f"/api/v1/pending-actions/{action_id}/confirm",
            json_body=body,
            idempotency_key=idempotency_key,
        )
        return resp.status_code, resp.json()

    async def reject_pending_action(
        self,
        action_id: str,
        via: str = "voice",
        utterance_id: str | None = None,
        transcript: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        body: dict[str, Any] = {"via": via}
        if utterance_id:
            body["utterance_id"] = utterance_id
        if transcript:
            body["transcript"] = transcript
        resp = await self._post(
            f"/api/v1/pending-actions/{action_id}/reject",
            json_body=body,
            idempotency_key=idempotency_key,
        )
        return resp.status_code, resp.json()
