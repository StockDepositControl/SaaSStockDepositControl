from collections.abc import Mapping
from typing import Optional

from backend.adapters.database.multi_tenant import (
    bind_request_context,
    reset_request_context,
)
from backend.api.dependencies import get_token_provider
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

RequestClaims = tuple[Optional[int], Optional[int], Optional[int]]

NO_CLAIMS: RequestClaims = (None, None, None)


def _parse_optional_int(raw: object) -> Optional[int]:
    """Parses an optional integer claim, rejecting booleans and non-integers."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("Boolean claims are not valid integers")
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Claim is not a valid integer") from exc


def _resolve_user_id(payload: Mapping) -> Optional[int]:
    user_id = _parse_optional_int(payload.get("user_id"))
    id_usuario = _parse_optional_int(payload.get("id_usuario"))
    if user_id is not None and id_usuario is not None and user_id != id_usuario:
        raise ValueError("Conflicting user_id and id_usuario claims")
    return user_id if user_id is not None else id_usuario


def _parse_claims(payload: object) -> RequestClaims:
    """Parses every identity claim before any context mutation (all or nothing)."""
    if not isinstance(payload, Mapping):
        raise ValueError("Token payload must be a mapping")
    tenant_id = _parse_optional_int(payload.get("tenant_id"))
    branch_id = _parse_optional_int(payload.get("branch_id"))
    user_id = _resolve_user_id(payload)
    return tenant_id, branch_id, user_id


def _extract_bearer_token(header: Optional[str]) -> Optional[str]:
    if not header:
        return None
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


def _claims_from_header(header: Optional[str]) -> RequestClaims:
    token = _extract_bearer_token(header)
    if token is None:
        return NO_CLAIMS
    try:
        payload = get_token_provider().decode_token(token)
        return _parse_claims(payload)
    except ValueError:
        # Invalid/expired token or malformed claims: downstream authentication
        # dependencies reject the request; no partial context is ever bound.
        return NO_CLAIMS


class TenantAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        tenant_id, branch_id, user_id = _claims_from_header(
            request.headers.get("Authorization")
        )
        request.state.tenant_id = tenant_id
        request.state.branch_id = branch_id
        tokens = bind_request_context(
            tenant_id=tenant_id, sucursal_id=branch_id, user_id=user_id
        )
        try:
            return await call_next(request)
        finally:
            reset_request_context(tokens)
