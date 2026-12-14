"""Tenant API-key authentication."""

from __future__ import annotations

import json
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Header, Path as PathParameter, Request

from app.core.exceptions import ApplicationError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TENANTS_FILE = PROJECT_ROOT / "seed" / "tenants.json"


@lru_cache(maxsize=1)
def load_tenants() -> dict[str, str]:
    """Load the assignment's API-key-to-tenant mapping once."""
    try:
        data = json.loads(TENANTS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Tenant configuration could not be loaded") from exc
    if not isinstance(data, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in data.items()
    ):
        raise RuntimeError("Tenant configuration is invalid")
    return data


def authenticate_tenant(tenant_id: str, api_key: str | None) -> str:
    """Validate a key and requested tenant without revealing tenant membership."""
    key_found = False
    authenticated_tenant: str | None = None
    supplied = api_key or ""
    for configured_key, configured_tenant in load_tenants().items():
        key_matches = secrets.compare_digest(supplied, configured_key)
        if key_matches:
            key_found = True
            authenticated_tenant = configured_tenant
    if not api_key or not key_found:
        raise ApplicationError(
            status_code=401,
            title="Unauthorized",
            detail="A valid X-Api-Key header is required.",
            type_uri="urn:schoolsync:problem:unauthorized",
        )
    if authenticated_tenant is None or not secrets.compare_digest(tenant_id, authenticated_tenant):
        raise ApplicationError(
            status_code=404,
            title="Tenant not found",
            detail="The requested tenant was not found.",
            type_uri="urn:schoolsync:problem:tenant_not_found",
        )
    return authenticated_tenant


async def get_current_tenant(
    request: Request,
    tenant: Annotated[str, PathParameter()],
    api_key: Annotated[str | None, Header(alias="X-Api-Key")] = None,
) -> str:
    """FastAPI dependency that sets authenticated tenant context centrally."""
    authenticated_tenant = authenticate_tenant(tenant, api_key)
    request.state.tenant_id = authenticated_tenant
    return authenticated_tenant
