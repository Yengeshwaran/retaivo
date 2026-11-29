# API contract guide

contracts/openapi.yaml is the shared HTTP contract; contracts/examples/ are the
mock and test fixtures. API paths are rooted at /api/v1; voice paths are rooted
at /voice and marked x-service: voice.

Send X-Shop-Id: shop_demo on every tenant-scoped request and Idempotency-Key:
UUID on every mutation. Errors use { error: { code, message, details } }.
Consumers handle AMBIGUOUS_CUSTOMER, AMBIGUOUS_PRODUCT, LOW_CONFIDENCE,
CONFIRMATION_REQUIRED, INVALID_STATE, IDEMPOTENCY_MISMATCH,
PROVIDER_UNAVAILABLE, and FILE_INVALID.

Money uses integer paise. The API returns provenance on imported, extracted,
voice, and tap-sourced values. A 409 customer ambiguity response must render
candidate choice rather than silently choosing a customer.
