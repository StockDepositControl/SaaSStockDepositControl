from unittest.mock import AsyncMock

import pytest
from backend.api.dependencies.auth import get_current_user_claims
from backend.api.dependencies.services import get_branch_service, get_user_service
from backend.api.main import app
from backend.app.branches.models import Branch
from backend.app.branches.services import BranchService
from backend.app.users.services import UserService
from fastapi import status
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clean_dependency_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def mock_branch_service():
    return AsyncMock(spec=BranchService)


@pytest.fixture
def client():
    return TestClient(app)


def test_branches_unauthenticated_returns_401(client):
    assert client.get("/api/v1/branches/1").status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        client.get("/api/v1/branches/tenant/1").status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.post(
            "/api/v1/branches", json={"tenant_id": 1, "description": "Suc 1"}
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.put("/api/v1/branches/1", json={"description": "New"}).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.delete("/api/v1/branches/1").status_code == status.HTTP_401_UNAUTHORIZED
    )


@pytest.mark.parametrize("role", ["auditor", "supervisor"])
def test_branches_non_admin_returns_403(client, mock_branch_service, role):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": f"{role}@tenant.com",
        "role": role,
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 2,
    }
    app.dependency_overrides[get_branch_service] = lambda: mock_branch_service

    assert client.get("/api/v1/branches/1").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.get("/api/v1/branches/tenant/1").status_code == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.post(
            "/api/v1/branches", json={"tenant_id": 1, "description": "Suc 1"}
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.put("/api/v1/branches/1", json={"description": "New"}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert client.delete("/api/v1/branches/1").status_code == status.HTTP_403_FORBIDDEN


def test_branches_cross_tenant_returns_403(client, mock_branch_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin@tenant1.com",
        "role": "administrador",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_branch_service] = lambda: mock_branch_service
    mock_branch_service.get_branch.return_value = Branch(
        id_branch=5, tenant_id=2, description="Other Tenant Branch"
    )

    assert (
        client.get("/api/v1/branches/tenant/2").status_code == status.HTTP_403_FORBIDDEN
    )
    assert client.get("/api/v1/branches/5").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.put("/api/v1/branches/5", json={"description": "Hack"}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert client.delete("/api/v1/branches/5").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post(
            "/api/v1/branches", json={"tenant_id": 2, "description": "Rogue"}
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    mock_branch_service.update_branch.assert_not_called()
    mock_branch_service.delete_branch.assert_not_called()
    mock_branch_service.create_branch.assert_not_called()


def test_branches_own_tenant_crud_succeeds(client, mock_branch_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    mock_user_svc = AsyncMock(spec=UserService)
    mock_user_svc.count_active_branch_operators.return_value = 0
    app.dependency_overrides[get_branch_service] = lambda: mock_branch_service
    app.dependency_overrides[get_user_service] = lambda: mock_user_svc
    branch = Branch(id_branch=1, tenant_id=1, description="Sucursal Centro")
    mock_branch_service.get_branch.return_value = branch
    mock_branch_service.list_branches_by_tenant.return_value = [branch]
    mock_branch_service.create_branch.return_value = branch
    mock_branch_service.update_branch.return_value = Branch(
        id_branch=1, tenant_id=1, description="Sucursal Norte"
    )

    assert client.get("/api/v1/branches/1").status_code == status.HTTP_200_OK
    assert client.get("/api/v1/branches/tenant/1").status_code == status.HTTP_200_OK
    assert (
        client.post(
            "/api/v1/branches", json={"tenant_id": 1, "description": "Sucursal Centro"}
        ).status_code
        == status.HTTP_201_CREATED
    )
    assert (
        client.put(
            "/api/v1/branches/1", json={"description": "Sucursal Norte"}
        ).status_code
        == status.HTTP_200_OK
    )
    assert client.delete("/api/v1/branches/1").status_code == status.HTTP_204_NO_CONTENT
