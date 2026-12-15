from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from backend.adapters.database.multi_tenant import (
    get_sucursal_id,
    get_tenant_id,
    set_sucursal_id,
    set_tenant_id,
)
from backend.api.dependencies.auth import get_current_user_claims
from backend.api.dependencies.services import (
    get_article_search_service,
    get_audit_service,
    get_auth_service,
    get_shrinkage_report_service,
    get_stock_kpi_service,
    get_user_service,
    get_work_session_service,
)
from backend.api.main import app
from backend.api.middlewares.tenant_auth import TenantAuthMiddleware
from backend.app.movements.services import AuditService, StockKPIService
from backend.app.users.models import User
from backend.app.users.services import AuthService
from fastapi import FastAPI, status
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clean_dependency_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.mark.parametrize("role", ["auditor", "supervisor"])
def test_single_audit_cross_branch_returns_403(client, role):
    mock_audit = AsyncMock(spec=AuditService)
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": f"{role}@tenant.com",
        "role": role,
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 5,
    }
    app.dependency_overrides[get_audit_service] = lambda: mock_audit

    resp = client.post(
        "/api/v1/stock/audit",
        json={
            "id_articulo": "ART-001",
            "id_sucursal": 2,
            "id_deposito": 1,
            "stock_fisico_contado": 10,
        },
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    mock_audit.register_single_audit.assert_not_called()


@pytest.mark.parametrize("role", ["auditor", "supervisor"])
def test_stock_position_cross_branch_returns_403(client, role):
    mock_search = AsyncMock()
    mock_audit = AsyncMock()
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": f"{role}@tenant.com",
        "role": role,
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 5,
    }
    app.dependency_overrides[get_article_search_service] = lambda: mock_search
    app.dependency_overrides[get_audit_service] = lambda: mock_audit

    resp = client.get("/api/v1/stock/position?id_articulo=ART-001&id_sucursal=2")
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    mock_search.get_article_by_id.assert_not_called()


def test_batch_audit_mixed_branch_rejected_atomically_with_403(client):
    mock_audit = AsyncMock(spec=AuditService)
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "auditor@tenant.com",
        "role": "auditor",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 5,
    }
    app.dependency_overrides[get_audit_service] = lambda: mock_audit

    resp = client.post(
        "/api/v1/stock/audit/batch",
        json={
            "items": [
                {
                    "id_articulo": "ART-001",
                    "id_sucursal": 1,
                    "id_deposito": 1,
                    "stock_fisico_contado": 5,
                },
                {
                    "id_articulo": "ART-002",
                    "id_sucursal": 2,
                    "id_deposito": 1,
                    "stock_fisico_contado": 8,
                },
            ]
        },
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    mock_audit.register_batch_audit.assert_not_called()


def test_missing_tenant_claim_returns_401_across_routes(client):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin@tenant.com",
        "role": "administrador",
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_stock_kpi_service] = lambda: AsyncMock(
        spec=StockKPIService
    )
    app.dependency_overrides[get_work_session_service] = lambda: AsyncMock()
    app.dependency_overrides[get_shrinkage_report_service] = lambda: AsyncMock()
    app.dependency_overrides[get_user_service] = lambda: AsyncMock()

    assert client.get("/api/v1/stock/kpis").status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        client.get(
            f"/api/v1/reports/shrinkage?start_date={date.today()}&end_date={date.today()}"
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "branch_id": 1,
        "id_usuario": 1,
    }
    assert client.get("/api/v1/users").status_code == status.HTTP_401_UNAUTHORIZED


def test_login_with_empty_roles_returns_403(client):
    mock_repo = AsyncMock()
    mock_repo.get_by_username.return_value = User(
        user_id=10,
        tenant_id=1,
        username="norole",
        first_name="No",
        last_name="Role",
        email="norole@tenant.com",
        roles=[],
        branch_id=1,
        is_active=True,
    )
    mock_repo.get_password_hash_by_username.return_value = "hashed"
    mock_hasher = MagicMock()
    mock_hasher.verify.return_value = True
    mock_token = MagicMock()

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token,
    )
    app.dependency_overrides[get_auth_service] = lambda: auth_service

    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "norole", "password": "secret-password"},
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    mock_token.create_token.assert_not_called()


def test_tenant_auth_middleware_does_not_copy_tenant_to_sucursal_when_branch_none(
    monkeypatch,
):
    mini_app = FastAPI()
    mini_app.add_middleware(TenantAuthMiddleware)

    @mini_app.get("/inspect")
    async def inspect_ctx():
        return {"tenant_id": get_tenant_id(), "sucursal_id": get_sucursal_id()}

    fake_provider = MagicMock()
    fake_provider.decode_token.return_value = {
        "tenant_id": 7,
        "branch_id": None,
        "user_id": 1,
    }
    monkeypatch.setattr(
        "backend.api.middlewares.tenant_auth.get_token_provider",
        lambda: fake_provider,
    )

    set_tenant_id(None)
    set_sucursal_id(None)
    c = TestClient(mini_app)
    resp = c.get("/inspect", headers={"Authorization": "Bearer dummy"})
    assert resp.status_code == 200
    assert resp.json() == {"tenant_id": 7, "sucursal_id": None}


@pytest.mark.parametrize("role", ["auditor", "supervisor"])
def test_single_audit_without_jwt_branch_rejects_explicit_branch(client, role):
    mock_audit = AsyncMock(spec=AuditService)
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": f"{role}@tenant.com",
        "role": role,
        "tenant_id": 1,
        "branch_id": None,
        "id_usuario": 5,
    }
    app.dependency_overrides[get_audit_service] = lambda: mock_audit

    resp = client.post(
        "/api/v1/stock/audit",
        json={
            "id_articulo": "ART-001",
            "id_sucursal": 2,
            "id_deposito": 1,
            "stock_fisico_contado": 10,
        },
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    mock_audit.register_single_audit.assert_not_called()


def test_get_article_with_null_branch_claim_uses_default_branch(client):
    from backend.api.dependencies.services import get_article_catalog_orchestrator
    from backend.app.articles.models import Articulo

    ws_service = AsyncMock()
    ws_service.get_or_create_active_session.return_value = MagicMock(session_id=7)
    orchestrator = AsyncMock()
    orchestrator.get_enriched_article.return_value = Articulo(
        id_articulo="ART-001", des_articulo="Ibuprofeno", pcio_com_siva=Decimal("1")
    )
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "auditor@tenant.com",
        "role": "auditor",
        "tenant_id": 1,
        "branch_id": None,
    }
    app.dependency_overrides[get_work_session_service] = lambda: ws_service
    app.dependency_overrides[get_article_catalog_orchestrator] = lambda: orchestrator

    resp = client.get("/api/v1/articles/ART-001")

    assert resp.status_code == status.HTTP_200_OK
    ws_service.get_or_create_active_session.assert_awaited_once_with(
        tenant_id=1, branch_id=1
    )
