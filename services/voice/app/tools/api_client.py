"""Typed HTTP client calling services/api (voice service never writes SQL or computes money)."""

from typing import Any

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

    async def resolve_products(self, query: str) -> tuple[int, dict[str, Any]]:
        resp = await self._get("/api/v1/products/resolve", params={"q": query})
        return resp.status_code, resp.json()

    async def resolve_supplier(self, query: str) -> dict[str, Any]:
        resp = await self._get("/api/v1/suppliers/resolve", params={"q": query})
        return resp.json()

