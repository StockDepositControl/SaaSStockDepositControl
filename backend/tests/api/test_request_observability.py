import json
import logging
import sys
import uuid
from contextlib import asynccontextmanager
from unittest.mock import MagicMock

import pytest
from backend.adapters.database.multi_tenant import get_request_id, set_request_id
from backend.api.dependencies import get_connection_provider, get_token_provider
from backend.api.main import create_app
from backend.api.middlewares.observability import (
    ACCESS_LOGGER_NAME,
    RequestObservabilityMiddleware,
    configure_access_logger,
    parse_slow_request_threshold_ms,
    select_log_level,
)
from backend.app.exceptions import EntityNotFoundException
from backend.app.ports.database import ConnectionProvider
from fastapi import Request
from fastapi.testclient import TestClient
from starlette.responses import Response

LOG_KEYS = set(
    "event request_id method path status_code duration_ms tenant_id branch_id".split()
)


class HealthyMockConnectionProvider(ConnectionProvider):
    @asynccontextmanager
    async def session(self):
        yield

    async def check_connectivity(self) -> bool:
        return True


def _create_app():
    application = create_app(environment="development", cors_origins="")
    application.dependency_overrides[get_connection_provider] = (
        HealthyMockConnectionProvider
    )
    return application


@pytest.fixture
def app():
    application = _create_app()

    async def missing():
        raise EntityNotFoundException("Article not found")

    async def boom():
        raise RuntimeError("unhandled failure")

    application.add_api_route("/api/v1/missing", missing)
    application.add_api_route("/api/v1/boom", boom)
    return application


@pytest.fixture
def client(app):
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def access_records(caplog):
    caplog.set_level(logging.DEBUG, logger=ACCESS_LOGGER_NAME)

    def records() -> list[tuple[int, dict]]:
        return [
            (record.levelno, json.loads(record.getMessage()))
            for record in caplog.records
            if record.name == ACCESS_LOGGER_NAME
        ]

    return records


def _single(access_records) -> tuple[int, dict]:
    records = access_records()
    assert len(records) == 1
    return records[0]


def test_valid_incoming_request_id_is_propagated(client, access_records):
    response = client.get("/api/v1/health", headers={"X-Request-ID": "req-abc-123"})

    assert response.headers["X-Request-ID"] == "req-abc-123"
    level, payload = _single(access_records)
    assert set(payload) == LOG_KEYS
    assert payload["event"] == "http_request"
    assert payload["request_id"] == "req-abc-123"
    assert payload["method"] == "GET"
    assert payload["path"] == "/api/v1/health"
    assert payload["status_code"] == 200
    assert isinstance(payload["duration_ms"], float)
    assert payload["duration_ms"] >= 0
    assert payload["tenant_id"] is None and payload["branch_id"] is None


@pytest.mark.parametrize(
    "incoming",
    [None, "has space", "evil\r\nSet-Cookie: x", "a" * 65, "", "semi;colon"],
)
def test_missing_or_invalid_request_id_is_replaced_with_uuid4(
    client, access_records, incoming
):
    headers = {} if incoming is None else {"X-Request-ID": incoming}

    response = client.get("/api/v1/health", headers=headers)

    generated = response.headers["X-Request-ID"]
    assert generated != incoming
    assert uuid.UUID(generated).version == 4
    assert _single(access_records)[1]["request_id"] == generated


def test_handled_error_responses_carry_request_id(client, access_records):
    unauthorized = client.get("/api/v1/users", headers={"X-Request-ID": "r-401"})
    not_found = client.get("/api/v1/missing", headers={"X-Request-ID": "r-404"})

    assert unauthorized.status_code == 401
    assert unauthorized.headers["X-Request-ID"] == "r-401"
    assert not_found.status_code == 404
    assert not_found.headers["X-Request-ID"] == "r-404"
    statuses = [(lvl, p["status_code"]) for lvl, p in access_records()]
    assert statuses == [(logging.INFO, 401), (logging.INFO, 404)]


def test_unhandled_exception_is_logged_as_500_warning(client, access_records):
    response = client.get("/api/v1/boom", headers={"X-Request-ID": "r-500"})

    assert response.status_code == 500
    level, payload = _single(access_records)
    assert level == logging.WARNING
    assert payload["status_code"] == 500
    assert payload["request_id"] == "r-500"


def test_authenticated_request_logs_tenant_and_branch(client, access_records):
    token = get_token_provider().create_token(
        {"sub": "a@b.com", "tenant_id": 5, "branch_id": 2, "user_id": 9}
    )

    client.get("/api/v1/health", headers={"Authorization": f"Bearer {token}"})

    payload = _single(access_records)[1]
    assert (payload["tenant_id"], payload["branch_id"]) == (5, 2)


def test_sensitive_values_never_reach_the_log(client, caplog, access_records):
    token = get_token_provider().create_token({"tenant_id": 5})

    client.get(
        "/api/v1/health?token=secret123&search=foo",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert _single(access_records)[1]["path"] == "/api/v1/health"
    message = next(r.message for r in caplog.records if r.name == ACCESS_LOGGER_NAME)
    for secret in (token, "Bearer", "secret123", "search=foo", "Authorization"):
        assert secret not in message


def test_health_probe_logs_at_debug(client, access_records):
    client.get("/health")
    client.get("/api/v1/health")

    assert [level for level, _ in access_records()] == [logging.DEBUG] * 2


def test_slow_threshold_env_escalates_health_to_warning(monkeypatch, access_records):
    monkeypatch.setenv("SLOW_REQUEST_THRESHOLD_MS", "0")

    TestClient(_create_app()).get("/health")

    assert _single(access_records)[0] == logging.WARNING


@pytest.mark.parametrize(
    ("path", "status_code", "duration_ms", "expected"),
    [
        ("/api/v1/health", 503, 1.0, logging.WARNING),
        ("/health", 200, 1000.0, logging.WARNING),
        ("/api/v1/articles", 200, 2500.0, logging.WARNING),
        ("/api/v1/articles", 500, 1.0, logging.WARNING),
        ("/health", 200, 999.9, logging.DEBUG),
        ("/api/v1/health", 204, 1.0, logging.DEBUG),
        ("/api/v1/health", 404, 1.0, logging.INFO),
        ("/api/v1/articles", 200, 1.0, logging.INFO),
        ("/api/v1/articles", 403, 1.0, logging.INFO),
    ],
)
def test_log_level_precedence(path, status_code, duration_ms, expected):
    assert select_log_level(path, status_code, duration_ms, 1000.0) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, 1000.0), ("", 1000.0), ("abc", 1000.0), ("-5", 1000.0)]
    + [("nan", 1000.0), ("inf", 1000.0), ("0", 0.0), ("250.5", 250.5)],
)
def test_slow_request_threshold_parsing(raw, expected):
    assert parse_slow_request_threshold_ms(raw) == expected


def test_access_logger_gets_single_stdout_handler(monkeypatch):
    logger = logging.getLogger(ACCESS_LOGGER_NAME)
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "level", logging.NOTSET)

    configure_access_logger()
    configure_access_logger()

    assert logger.level == logging.INFO
    (handler,) = logger.handlers
    assert isinstance(handler, logging.StreamHandler)
    assert handler.stream is sys.stdout


@pytest.mark.asyncio
@pytest.mark.parametrize("raises", [False, True])
async def test_request_id_context_is_reset_after_dispatch(raises):
    observed = {}

    async def call_next(request: Request) -> Response:
        observed["request_id"] = get_request_id()
        if raises:
            raise RuntimeError("boom")
        return Response(status_code=204)

    headers = [(b"x-request-id", b"inner-id")]
    request = Request(
        {"type": "http", "method": "GET", "path": "/", "headers": headers}
    )
    set_request_id("outer-id")
    middleware = RequestObservabilityMiddleware(app=MagicMock())

    if raises:
        with pytest.raises(RuntimeError):
            await middleware.dispatch(request, call_next)
    else:
        response = await middleware.dispatch(request, call_next)
        assert response.headers["X-Request-ID"] == "inner-id"

    assert observed["request_id"] == "inner-id"
    assert get_request_id() == "outer-id"
