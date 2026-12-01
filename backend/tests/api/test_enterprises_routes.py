from unittest.mock import AsyncMock

import pytest
from backend.api.dependencies.auth import get_current_user_claims
from backend.api.dependencies.services import get_enterprise_service
from backend.api.main import app
from backend.app.enterprises.models import Enterprise
from backend.app.enterprises.services import EnterpriseService
from fastapi import status
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clean_dependency_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def mock_enterprise_service():
    return AsyncMock(spec=EnterpriseService)


@pytest.fixture
def client():
    return TestClient(app)


def test_enterprises_unauthenticated_returns_401(client):
    assert client.get("/api/v1/enterprises").status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        client.get("/api/v1/enterprises/1").status_code == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.post(
            "/api/v1/enterprises", json={"tenant_id": 1, "description": "Test"}
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.put("/api/v1/enterprises/1", json={"description": "New"}).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.delete("/api/v1/enterprises/1").status_code
        == status.HTTP_401_UNAUTHORIZED
    )


@pytest.mark.parametrize("role", ["auditor", "supervisor"])
def test_enterprises_non_admin_returns_403(client, mock_enterprise_service, role):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": f"{role}@tenant.com",
        "role": role,
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 2,
    }
    app.dependency_overrides[get_enterprise_service] = lambda: mock_enterprise_service

    assert client.get("/api/v1/enterprises").status_code == status.HTTP_403_FORBIDDEN
    assert client.get("/api/v1/enterprises/1").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.put("/api/v1/enterprises/1", json={"description": "New"}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.delete("/api/v1/enterprises/1").status_code == status.HTTP_403_FORBIDDEN
    )


def test_list_enterprises_returns_only_caller_tenant(client, mock_enterprise_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin@tenant.com",
        "role": "administrador",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_enterprise_service] = lambda: mock_enterprise_service
    mock_enterprise_service.get_enterprise.return_value = Enterprise(
        tenant_id=1, description="Farmacia Central"
    )

    resp = client.get("/api/v1/enterprises")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json() == [{"tenant_id": 1, "description": "Farmacia Central"}]
    mock_enterprise_service.get_enterprise.assert_called_once_with(1)
    mock_enterprise_service.list_enterprises.assert_not_called()


def test_enterprise_cross_tenant_access_returns_403(client, mock_enterprise_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin@tenant1.com",
        "role": "administrador",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_enterprise_service] = lambda: mock_enterprise_service

    assert client.get("/api/v1/enterprises/2").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.put("/api/v1/enterprises/2", json={"description": "Hack"}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.delete("/api/v1/enterprises/2").status_code == status.HTTP_403_FORBIDDEN
    )


def test_create_enterprise_forbidden_for_tenant_admin(client, mock_enterprise_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin@tenant1.com",
        "role": "administrador",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_enterprise_service] = lambda: mock_enterprise_service

    resp = client.post(
        "/api/v1/enterprises", json={"tenant_id": 99, "description": "Rogue"}
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    mock_enterprise_service.create_enterprise.assert_not_called()


def test_enterprise_own_tenant_get_and_update_succeed(client, mock_enterprise_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin@tenant1.com",
        "role": "administrador",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_enterprise_service] = lambda: mock_enterprise_service
    mock_enterprise_service.get_enterprise.return_value = Enterprise(
        tenant_id=1, description="Farmacia Central"
    )
    mock_enterprise_service.update_enterprise.return_value = Enterprise(
        tenant_id=1, description="Farmacia Renovada"
    )

    assert client.get("/api/v1/enterprises/1").status_code == status.HTTP_200_OK
    resp = client.put(
        "/api/v1/enterprises/1", json={"description": "Farmacia Renovada"}
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["description"] == "Farmacia Renovada"
