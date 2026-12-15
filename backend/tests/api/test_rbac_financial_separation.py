from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from backend.api.dependencies.auth import get_current_user_claims
from backend.api.dependencies.services import (
    get_article_catalog_orchestrator,
    get_article_search_service,
    get_audit_service,
    get_branch_service,
    get_enterprise_service,
    get_shrinkage_report_service,
    get_stock_kpi_service,
    get_user_service,
    get_work_session_service,
)
from backend.api.main import app
from backend.app.articles.models import Articulo
from backend.app.branches.models import Branch
from backend.app.branches.services import BranchService
from backend.app.enterprises.models import Enterprise
from backend.app.enterprises.services import EnterpriseService
from backend.app.movements.schemas import DashboardKPIsPublicOut
from backend.app.users.models import User, UserRole
from backend.app.users.services import UserService
from fastapi import status
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.mark.parametrize("role", ["administrador", "supervisor", "auditor"])
def test_users_endpoints_forbid_non_sysadmin_roles(client, role):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": f"{role}_user",
        "role": role,
        "tenant_id": 1,
        "branch_id": 1,
        "user_id": 2,
    }
    app.dependency_overrides[get_user_service] = lambda: AsyncMock(spec=UserService)

    assert client.get("/api/v1/users").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.patch("/api/v1/users/5/status", json={"is_active": True}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.put("/api/v1/users/5/roles", json={"roles": ["auditor"]}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.patch("/api/v1/users/5/branch", json={"branch_id": 1}).status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_sysadmin_blocked_from_reports_and_masked_on_articles_and_kpis(client):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": 1,
        "user_id": 1,
    }
    app.dependency_overrides[get_shrinkage_report_service] = lambda: AsyncMock()

    # Reports strictly restricted to administrador
    r_report = client.get(
        f"/api/v1/reports/shrinkage?start_date={date.today()}&end_date={date.today()}"
    )
    assert r_report.status_code == status.HTTP_403_FORBIDDEN

    # Audit write strictly restricted to supervisor/auditor
    app.dependency_overrides[get_audit_service] = lambda: AsyncMock()
    r_audit = client.post(
        "/api/v1/stock/audit",
        json={"id_articulo": "ART-1", "stock_fisico_contado": 5},
    )
    assert r_audit.status_code == status.HTTP_403_FORBIDDEN

    # Articles catalog masks pcio_com_siva for administrador_sistema
    mock_orch = AsyncMock()
    mock_orch.get_enriched_catalog.return_value = (
        [
            Articulo(
                id_articulo="ART-1",
                presentacion="Caja",
                des_articulo="Ibuprofeno",
                id_marca=1,
                des_marca="Bayer",
                id_familia="01",
                des_familia="Medicamentos",
                id_grupo="01",
                des_grupo="Analgesicos",
                pcio_com_siva=Decimal("123.45"),
                fue_auditado=False,
            )
        ],
        1,
    )
    mock_ws = AsyncMock()
    mock_ws.get_or_create_active_session.return_value = AsyncMock(session_id=1)
    app.dependency_overrides[get_article_catalog_orchestrator] = lambda: mock_orch
    app.dependency_overrides[get_work_session_service] = lambda: mock_ws

    r_articles = client.get("/api/v1/articles")
    assert r_articles.status_code == status.HTTP_200_OK
    assert "pcio_com_siva" not in r_articles.json()["items"][0]

    # Stock KPIs accessible to administrador_sistema with is_admin=False
    mock_kpi = AsyncMock()
    mock_kpi.get_dashboard_kpis.return_value = DashboardKPIsPublicOut(
        total_articulos=10,
        auditados=2,
        pendientes=8,
        porcentaje_avance=20.0,
        discrepancias_alta=1,
        discrepancias_baja=1,
        sin_accion=0,
        out_of_stock_count=0,
    )
    app.dependency_overrides[get_stock_kpi_service] = lambda: mock_kpi
    r_kpis = client.get("/api/v1/stock/kpis")
    assert r_kpis.status_code == status.HTTP_200_OK
    assert mock_kpi.get_dashboard_kpis.call_args.kwargs["is_admin"] is False
    assert "monto_valorizado_total" not in r_kpis.json()

    # Branchless sysadmin reading /stock/position?id_sucursal=2 gets 200 masked (I1)
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": None,
        "user_id": 1,
    }
    mock_search = AsyncMock()
    mock_search.get_article_by_id.return_value = Articulo(
        id_articulo="ART-1",
        presentacion="Caja",
        des_articulo="Ibuprofeno",
        id_marca=1,
        des_marca="Bayer",
        id_familia="01",
        des_familia="Medicamentos",
        id_grupo="01",
        des_grupo="Analgesicos",
        pcio_com_siva=Decimal("123.45"),
        fue_auditado=False,
    )
    mock_audit = AsyncMock()
    mock_audit.work_session_service = None
    mock_audit.stock_lookup_service = AsyncMock()
    mock_audit.stock_lookup_service.get_effective_stock.return_value = AsyncMock(
        stock_real=12
    )
    app.dependency_overrides[get_article_search_service] = lambda: mock_search
    app.dependency_overrides[get_audit_service] = lambda: mock_audit
    r_pos = client.get("/api/v1/stock/position?id_articulo=ART-1&id_sucursal=2")
    assert r_pos.status_code == status.HTTP_200_OK
    assert r_pos.json()["id_sucursal"] == 2
    assert "pcio_com_siva" not in r_pos.json()


def test_audit_write_fails_closed_when_branch_claim_missing_or_malformed(client):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "unassigned_aud",
        "role": "auditor",
        "tenant_id": 1,
        "branch_id": None,
        "user_id": 22,
    }
    mock_audit = AsyncMock()
    app.dependency_overrides[get_audit_service] = lambda: mock_audit

    r = client.post(
        "/api/v1/stock/audit",
        json={"id_articulo": "ART-1", "stock_fisico_contado": 5},
    )
    assert r.status_code == status.HTTP_403_FORBIDDEN

    r_batch = client.post(
        "/api/v1/stock/audit/batch",
        json={"items": [{"id_articulo": "ART-1", "stock_fisico_contado": 5}]},
    )
    assert r_batch.status_code == status.HTTP_403_FORBIDDEN

    # Malformed non-numeric branch claim returns 403, never 500 (I2)
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "bad_claim_aud",
        "role": "auditor",
        "tenant_id": 1,
        "branch_id": "not-an-int",
        "user_id": 23,
    }
    r_bad = client.post(
        "/api/v1/stock/audit",
        json={"id_articulo": "ART-1", "stock_fisico_contado": 5},
    )
    assert r_bad.status_code == status.HTTP_403_FORBIDDEN
    mock_audit.register_single_audit.assert_not_awaited()
    mock_audit.register_batch_audit.assert_not_awaited()


def test_branches_and_enterprises_per_method_rbac(client):
    mock_branch_svc = AsyncMock(spec=BranchService)
    mock_branch_svc.get_branch.return_value = Branch(
        id_branch=1, tenant_id=1, description="Suc 1"
    )
    mock_branch_svc.list_branches_by_tenant.return_value = [
        Branch(id_branch=1, tenant_id=1, description="Suc 1")
    ]
    mock_ent_svc = AsyncMock(spec=EnterpriseService)
    mock_ent_svc.get_enterprise.return_value = Enterprise(
        tenant_id=1, description="Ent 1"
    )
    mock_user_svc = AsyncMock(spec=UserService)
    mock_user_svc.count_active_branch_operators.return_value = 1

    app.dependency_overrides[get_branch_service] = lambda: mock_branch_svc
    app.dependency_overrides[get_enterprise_service] = lambda: mock_ent_svc
    app.dependency_overrides[get_user_service] = lambda: mock_user_svc

    # administrador can GET branches & enterprises, not mutate them
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "admin",
        "role": "administrador",
        "tenant_id": 1,
        "branch_id": 1,
        "user_id": 2,
    }
    assert client.get("/api/v1/branches/tenant/1").status_code == 200
    assert (
        client.post(
            "/api/v1/branches", json={"tenant_id": 1, "description": "New"}
        ).status_code
        == 403
    )
    assert client.delete("/api/v1/branches/1").status_code == 403
    assert client.get("/api/v1/enterprises").status_code == 200
    assert (
        client.put("/api/v1/enterprises/1", json={"description": "X"}).status_code
        == 403
    )
    assert client.delete("/api/v1/enterprises/1").status_code == 403

    # administrador_sistema cannot DELETE branch with active operators (409)
    # and cannot mutate enterprises (403)
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": 1,
        "user_id": 1,
    }
    assert client.delete("/api/v1/branches/1").status_code == 409
    assert client.delete("/api/v1/enterprises/1").status_code == 403
    mock_user_svc.update_branch.return_value = User(
        user_id=5,
        tenant_id=1,
        username="jdoe",
        roles=[UserRole.AUDITOR],
        branch_id=1,
        is_active=False,
    )
    r_branch = client.patch("/api/v1/users/5/branch", json={"branch_id": 1})
    assert r_branch.status_code == 200
    assert r_branch.json()["branch_id"] == 1
