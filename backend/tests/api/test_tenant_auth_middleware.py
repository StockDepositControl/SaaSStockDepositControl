from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from backend.adapters.database.multi_tenant import (
    bind_request_context,
    get_sucursal_id,
    get_tenant_id,
    get_user_id,
    reset_request_context,
    set_sucursal_id,
    set_tenant_id,
    set_user_id,
)
from backend.api.middlewares.tenant_auth import TenantAuthMiddleware
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse, Response

NO_CONTEXT = (None, None, None)


def _request(authorization: Optional[str] = None) -> Request:
    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode("latin-1")))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/inspect",
            "headers": headers,
            "query_string": b"",
        }
    )


def _install_provider(monkeypatch, payload: Any = None, error: Exception = None):
    provider = MagicMock()
    if error is not None:
        provider.decode_token.side_effect = error
    else:
        provider.decode_token.return_value = payload
    monkeypatch.setattr(
        "backend.api.middlewares.tenant_auth.get_token_provider", lambda: provider
    )
    return provider


def _current_context() -> tuple:
    return (get_tenant_id(), get_sucursal_id(), get_user_id())


async def _dispatch(authorization: Optional[str]) -> dict:
    """Runs dispatch directly and captures what the downstream handler observed."""
    observed: dict = {}

    async def call_next(request: Request) -> Response:
        observed["context"] = _current_context()
        observed["state"] = (request.state.tenant_id, request.state.branch_id)
        return Response(status_code=204)

    middleware = TenantAuthMiddleware(app=MagicMock())
    response = await middleware.dispatch(_request(authorization), call_next)
    observed["status_code"] = response.status_code
    return observed


@pytest.fixture(autouse=True)
def clean_context():
    set_tenant_id(None)
    set_sucursal_id(None)
    set_user_id(None)
    yield


def test_bind_and_reset_request_context_restores_prior_values():
    set_tenant_id(11)
    set_sucursal_id(12)
    set_user_id(13)

    tokens = bind_request_context(tenant_id=1, sucursal_id=2, user_id=3)
    assert _current_context() == (1, 2, 3)

    reset_request_context(tokens)
    assert _current_context() == (11, 12, 13)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"tenant_id": 5, "branch_id": 2, "user_id": 9}, (5, 2, 9)),
        ({"tenant_id": "5", "branch_id": "2", "user_id": "9"}, (5, 2, 9)),
        ({"tenant_id": 5, "branch_id": 2, "id_usuario": 4}, (5, 2, 4)),
        ({"tenant_id": 5, "branch_id": 2, "user_id": 4, "id_usuario": "4"}, (5, 2, 4)),
        ({"tenant_id": 7, "branch_id": None, "user_id": 1}, (7, None, 1)),
    ],
)
async def test_valid_claims_bind_context_and_request_state(
    monkeypatch, payload, expected
):
    _install_provider(monkeypatch, payload)

    observed = await _dispatch("Bearer token")

    assert observed["context"] == expected
    assert observed["state"] == expected[:2]
    assert observed["status_code"] == 204


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        # Conflicting user identity claims
        {"tenant_id": 5, "branch_id": 2, "user_id": 4, "id_usuario": 8},
        # Booleans are rejected even though bool is an int subclass
        {"tenant_id": True, "branch_id": 2, "user_id": 9},
        {"tenant_id": 5, "branch_id": False, "user_id": 9},
        {"tenant_id": 5, "branch_id": 2, "user_id": True},
        {"tenant_id": 5, "branch_id": 2, "id_usuario": True},
        # Non-integer claims
        {"tenant_id": 5, "branch_id": "abc", "user_id": 9},
        {"tenant_id": 5, "branch_id": 2, "user_id": "nine"},
        {"tenant_id": [5], "branch_id": 2, "user_id": 9},
        {"tenant_id": 5, "branch_id": {"id": 2}, "user_id": 9},
        # Non-mapping payload
        ["tenant_id", 5],
    ],
)
async def test_invalid_claims_bind_zero_partial_context(monkeypatch, payload):
    _install_provider(monkeypatch, payload)

    observed = await _dispatch("Bearer token")

    assert observed["context"] == NO_CONTEXT
    assert observed["state"] == (None, None)


@pytest.mark.asyncio
async def test_invalid_token_binds_no_context(monkeypatch):
    _install_provider(monkeypatch, error=ValueError("Invalid token"))

    observed = await _dispatch("Bearer token")

    assert observed["context"] == NO_CONTEXT
    assert observed["state"] == (None, None)


@pytest.mark.asyncio
async def test_missing_authorization_overrides_stale_context_with_none():
    set_tenant_id(99)
    set_sucursal_id(98)
    set_user_id(97)

    observed = await _dispatch(None)

    assert observed["context"] == NO_CONTEXT
    assert observed["state"] == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "header",
    ["bearer token", "BEARER token", "  Bearer   token  ", "Bearer\ttoken"],
)
async def test_bearer_scheme_is_case_insensitive_and_whitespace_tolerant(
    monkeypatch, header
):
    provider = _install_provider(
        monkeypatch, {"tenant_id": 5, "branch_id": 2, "user_id": 9}
    )

    observed = await _dispatch(header)

    assert observed["context"] == (5, 2, 9)
    provider.decode_token.assert_called_once_with("token")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "header", ["Bearer", "Bearer a b", "Basic token", "Token token", ""]
)
async def test_malformed_authorization_header_binds_no_context(monkeypatch, header):
    provider = _install_provider(
        monkeypatch, {"tenant_id": 5, "branch_id": 2, "user_id": 9}
    )

    observed = await _dispatch(header)

    assert observed["context"] == NO_CONTEXT
    provider.decode_token.assert_not_called()


@pytest.mark.asyncio
async def test_context_is_reset_after_dispatch_returns(monkeypatch):
    _install_provider(monkeypatch, {"tenant_id": 5, "branch_id": 2, "user_id": 9})
    set_tenant_id(41)
    set_sucursal_id(42)
    set_user_id(43)

    await _dispatch("Bearer token")

    assert _current_context() == (41, 42, 43)


@pytest.mark.asyncio
async def test_context_is_reset_when_call_next_raises(monkeypatch):
    _install_provider(monkeypatch, {"tenant_id": 5, "branch_id": 2, "user_id": 9})

    async def failing_call_next(request: Request) -> Response:
        assert _current_context() == (5, 2, 9)
        raise RuntimeError("boom")

    middleware = TenantAuthMiddleware(app=MagicMock())
    with pytest.raises(RuntimeError, match="boom"):
        await middleware.dispatch(_request("Bearer token"), failing_call_next)

    assert _current_context() == NO_CONTEXT


@pytest.mark.asyncio
async def test_sequential_requests_are_isolated(monkeypatch):
    _install_provider(monkeypatch, {"tenant_id": 5, "branch_id": 2, "user_id": 9})
    first = await _dispatch("Bearer token")

    second = await _dispatch(None)

    assert first["context"] == (5, 2, 9)
    assert second["context"] == NO_CONTEXT
    assert second["state"] == (None, None)
    assert _current_context() == NO_CONTEXT


def test_end_to_end_unauthenticated_request_after_authenticated_one(monkeypatch):
    _install_provider(monkeypatch, {"tenant_id": 5, "branch_id": 2, "user_id": 9})
    mini_app = FastAPI()
    mini_app.add_middleware(TenantAuthMiddleware)

    @mini_app.get("/inspect")
    async def inspect(request: Request):
        return JSONResponse(
            {
                "context": list(_current_context()),
                "state": [request.state.tenant_id, request.state.branch_id],
            }
        )

    client = TestClient(mini_app)
    authed = client.get("/inspect", headers={"Authorization": "Bearer token"})
    anonymous = client.get("/inspect")

    assert authed.json() == {"context": [5, 2, 9], "state": [5, 2]}
    assert anonymous.json() == {"context": [None, None, None], "state": [None, None]}
