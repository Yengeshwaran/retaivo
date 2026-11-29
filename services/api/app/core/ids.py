"""Prefixed string IDs matching contracts/openapi.yaml."""

import uuid


def new_id(prefix: str) -> str:
    """Generate a short deterministic-prefix identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}"

