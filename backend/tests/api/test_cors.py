import re
from contextlib import asynccontextmanager

import pytest
from backend.api.dependencies import get_connection_provider
from backend.api.main import build_cors_config, create_app
from backend.app.ports.database import ConnectionProvider
from fastapi import FastAPI
from fastapi.testclient import TestClient

FARMACIA_ORIGIN = "https://farmacia.example.com"
ADMIN_ORIGIN = "https://admin.example.com"
LAN_ORIGIN = "http://192.168.1.5:8080"
LOCALHOST_ORIGIN = "http://localhost:3000"


class HealthyMockConnectionProvider(ConnectionProvider):
    @asynccontextmanager
    async def session(self):
        yield

    async def check_connectivity(self) -> bool:
        return True


def _client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_connection_provider] = lambda: (
        HealthyMockConnectionProvider()
    )
    return TestClient(app)


@pytest.fixture
def client():
    # Explicit environment isolates this suite from any host .env file.
    return _client(create_app(environment="development", cors_origins=""))


def _preflight(client: TestClient, origin: str):
    return client.options(
        "/api/v1/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )


# --- build_cors_config (pure helper) ---------------------------------------


@pytest.mark.parametrize("environment", ["production", " Production ", "PRODUCTION"])
@pytest.mark.parametrize("cors_origins", ["", "*", " * , "])
def test_production_config_without_origins_disables_regex(environment, cors_origins):
    config = build_cors_config(environment, cors_origins)

    assert config["allow_origin_regex"] is None
    assert config["allow_origins"] == []
    assert config["allow_credentials"] is True


def test_production_config_strips_wildcard_from_explicit_origins():
    config = build_cors_config("production", f"{FARMACIA_ORIGIN}, *, {ADMIN_ORIGIN}")

    assert config["allow_origin_regex"] is None
    assert config["allow_origins"] == [FARMACIA_ORIGIN, ADMIN_ORIGIN]


@pytest.mark.parametrize("environment", ["development", "", "test", "staging"])
def test_non_production_config_keeps_private_lan_regex(environment):
    config = build_cors_config(environment, f"{FARMACIA_ORIGIN},")

    assert config["allow_origins"] == [FARMACIA_ORIGIN]
    regex = config["allow_origin_regex"]
    for origin in (LOCALHOST_ORIGIN, "http://127.0.0.1:8080", LAN_ORIGIN):
        assert re.fullmatch(regex, origin)
    assert not re.fullmatch(regex, "http://8.8.8.8:8000")


# --- create_app(environment="production") integration ----------------------


@pytest.mark.parametrize("cors_origins", ["", "*"])
@pytest.mark.parametrize("origin", [LAN_ORIGIN, LOCALHOST_ORIGIN])
def test_production_app_rejects_lan_and_localhost_origins(cors_origins, origin):
    client = _client(create_app(environment="production", cors_origins=cors_origins))

    preflight = _preflight(client, origin)
    simple = client.get("/api/v1/health", headers={"Origin": origin})

    assert "access-control-allow-origin" not in preflight.headers
    assert simple.status_code == 200
    assert "access-control-allow-origin" not in simple.headers


def test_production_app_allows_only_explicit_origins():
    client = _client(
        create_app(
            environment="production",
            cors_origins=f"{FARMACIA_ORIGIN}, *, {ADMIN_ORIGIN}",
        )
    )

    allowed = client.get("/api/v1/health", headers={"Origin": FARMACIA_ORIGIN})
    allowed_preflight = _preflight(client, ADMIN_ORIGIN)
    lan = client.get("/api/v1/health", headers={"Origin": LAN_ORIGIN})

    assert allowed.headers.get("access-control-allow-origin") == FARMACIA_ORIGIN
    assert allowed.headers.get("access-control-allow-credentials") == "true"
    assert allowed_preflight.headers.get("access-control-allow-origin") == ADMIN_ORIGIN
    assert "access-control-allow-origin" not in lan.headers


# --- create_app(environment="development") integration ----------------------


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://127.0.0.1:3000",
        "http://192.168.1.5:8080",
        "http://192.168.1.5:3000",
        "http://192.168.0.100:8000",
        "http://10.0.0.15:3000",
        "http://10.254.254.1:8080",
        "http://172.16.0.1:8080",
        "http://172.24.10.5:3000",
        "http://172.31.255.254:8080",
        "https://192.168.1.50:8443",
    ],
)
def test_cors_preflight_allowed_origins(client: TestClient, origin: str):
    response = _preflight(client, origin)
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == origin
    assert "GET" in response.headers.get("access-control-allow-methods", "")


@pytest.mark.parametrize(
    "disallowed_origin",
    [
        "http://malicious.example.com",
        "https://evil-site.org",
        "http://8.8.8.8:8000",
        "http://1.1.1.1:8080",
        "http://172.15.0.1:8000",  # Below RFC-1918 172.16.0.0/12
        "http://172.32.0.1:8000",  # Above RFC-1918 172.31.255.255
    ],
)
def test_cors_preflight_disallowed_origins(client: TestClient, disallowed_origin: str):
    response = _preflight(client, disallowed_origin)
    # CORSMiddleware does not attach CORS headers for disallowed origins
    assert "access-control-allow-origin" not in response.headers


def test_cors_simple_request_allowed_origin(client: TestClient):
    response = client.get("/api/v1/health", headers={"Origin": LAN_ORIGIN})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == LAN_ORIGIN
    assert response.headers.get("access-control-allow-credentials") == "true"


def test_create_app_defaults_read_environment(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ORIGINS", FARMACIA_ORIGIN)
    client = _client(create_app())

    lan = client.get("/api/v1/health", headers={"Origin": LAN_ORIGIN})
    allowed = client.get("/api/v1/health", headers={"Origin": FARMACIA_ORIGIN})

    assert "access-control-allow-origin" not in lan.headers
    assert allowed.headers.get("access-control-allow-origin") == FARMACIA_ORIGIN
