from unittest.mock import AsyncMock

import pytest
from backend.api.dependencies.auth import get_current_user_claims
from backend.api.dependencies.services import get_user_service
from backend.api.main import app
from backend.app.exceptions import (
    BusinessRuleViolationException,
    EntityNotFoundException,
)
from backend.app.users.models import User, UserRole
from backend.app.users.services import UserService
from fastapi import status
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clean_dependency_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def mock_user_service():
    return AsyncMock(spec=UserService)


@pytest.fixture
def client():
    return TestClient(app)


def test_users_unauthenticated(client):
    response = client.get("/api/v1/users")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_users_forbidden_for_supervisor(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "supervisor@tenant.com",
        "role": "supervisor",
        "tenant_id": 1,
        "id_usuario": 2,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    response = client.get("/api/v1/users")
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "not permitted" in response.json()["detail"].lower()


def test_users_forbidden_for_auditor(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "auditor@tenant.com",
        "role": "auditor",
        "tenant_id": 1,
        "id_usuario": 3,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    response = client.get("/api/v1/users")
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_list_users_as_admin(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    dummy_users = [
        User(
            user_id=1,
            tenant_id=1,
            first_name="Admin",
            last_name="Master",
            email="admin@tenant.com",
            roles=[UserRole.ADMINISTRADOR],
            branch_id=1,
            is_active=True,
        ),
        User(
            user_id=2,
            tenant_id=1,
            first_name="Operator",
            last_name="Worker",
            email="worker@tenant.com",
            roles=[UserRole.AUDITOR],
            branch_id=2,
            is_active=False,
        ),
    ]
    mock_user_service.list_users.return_value = dummy_users

    response = client.get("/api/v1/users?include_inactive=true")
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert len(data) == 2
    assert data[0]["user_id"] == 1
    assert data[0]["roles"] == ["administrador"]
    assert data[1]["user_id"] == 2
    assert data[1]["is_active"] is False
    assert "password_hash" not in data[0]

    mock_user_service.list_users.assert_called_once_with(
        tenant_id=1, include_inactive=True
    )


def test_update_user_status_success(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    updated_user = User(
        user_id=2,
        tenant_id=1,
        first_name="Operator",
        last_name="Worker",
        email="worker@tenant.com",
        roles=[UserRole.AUDITOR],
        branch_id=2,
        is_active=False,
    )
    mock_user_service.update_status.return_value = updated_user

    response = client.patch("/api/v1/users/2/status", json={"is_active": False})
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["user_id"] == 2
    assert data["is_active"] is False

    mock_user_service.update_status.assert_called_once_with(
        tenant_id=1, target_user_id=2, is_active=False, actor_user_id=1
    )


def test_update_user_status_self_deactivation_forbidden(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.update_status.side_effect = BusinessRuleViolationException(
        "Administrators cannot deactivate their own account"
    )

    response = client.patch("/api/v1/users/1/status", json={"is_active": False})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "cannot deactivate their own account" in response.json()["detail"]


def test_update_user_status_not_found(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.update_status.side_effect = EntityNotFoundException(
        "User 999 not found"
    )

    response = client.patch("/api/v1/users/999/status", json={"is_active": True})
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_assign_user_roles_success(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    updated_user = User(
        user_id=2,
        tenant_id=1,
        first_name="Operator",
        last_name="Worker",
        email="worker@tenant.com",
        roles=[UserRole.SUPERVISOR],
        branch_id=2,
        is_active=True,
    )
    mock_user_service.assign_roles.return_value = updated_user

    response = client.put("/api/v1/users/2/roles", json={"roles": ["supervisor"]})
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["roles"] == ["supervisor"]
    mock_user_service.assign_roles.assert_called_once_with(
        tenant_id=1, target_user_id=2, roles=[UserRole.SUPERVISOR], actor_user_id=1
    )


def test_assign_user_roles_empty_roles(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.assign_roles.side_effect = BusinessRuleViolationException(
        "A user must have at least one role assigned"
    )

    response = client.put("/api/v1/users/2/roles", json={"roles": []})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "at least one role" in response.json()["detail"]


def test_assign_user_roles_multiple_roles_forbidden(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.assign_roles.side_effect = BusinessRuleViolationException(
        "A user can only have one role at a time"
    )

    response = client.put(
        "/api/v1/users/2/roles", json={"roles": ["supervisor", "auditor"]}
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "one role at a time" in response.json()["detail"]


def test_assign_user_roles_self_demotion_forbidden(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.assign_roles.side_effect = BusinessRuleViolationException(
        "Administrators cannot remove the administrator role from themselves"
    )

    response = client.put("/api/v1/users/1/roles", json={"roles": ["supervisor"]})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert (
        "cannot remove the administrator role from themselves"
        in response.json()["detail"]
    )


def test_assign_user_roles_invalid_role_enum(client):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "id_usuario": 1,
    }

    response = client.put(
        "/api/v1/users/2/roles", json={"roles": ["super_admin_invalid"]}
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_create_user_success_returns_201_and_hides_password(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.create_user.return_value = User(
        user_id=9,
        tenant_id=1,
        first_name="Lucia",
        last_name="Gomez",
        email="lucia@tenant.com",
        roles=[UserRole.AUDITOR],
        branch_id=1,
        is_active=True,
    )

    resp = client.post(
        "/api/v1/users",
        json={
            "username": "lucia",
            "first_name": "Lucia",
            "last_name": "Gomez",
            "email": "Lucia@Tenant.com",
            "password": "Password123!",
            "role": "auditor",
        },
    )
    assert resp.status_code == status.HTTP_201_CREATED
    body = resp.json()
    assert body["user_id"] == 9
    assert body["email"] == "lucia@tenant.com"
    assert body["roles"] == ["auditor"]
    assert "password" not in body
    assert "password_hash" not in body


def test_create_user_non_admin_returns_403(client, mock_user_service):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sup@tenant.com",
        "role": "supervisor",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 2,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    resp = client.post(
        "/api/v1/users",
        json={
            "first_name": "Lucia",
            "last_name": "Gomez",
            "email": "lucia@tenant.com",
            "password": "Password123!",
            "role": "auditor",
        },
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


def test_create_user_duplicate_email_returns_409(client, mock_user_service):
    from backend.app.exceptions import ConflictException

    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": 1,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service
    mock_user_service.create_user.side_effect = ConflictException(
        "A user with email 'dup@tenant.com' already exists"
    )

    resp = client.post(
        "/api/v1/users",
        json={
            "username": "dup_user",
            "first_name": "Dup",
            "last_name": "User",
            "email": "dup@tenant.com",
            "password": "Password123!",
            "role": "supervisor",
        },
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


def test_create_user_missing_branch_when_admin_has_no_branch_returns_400(
    client, mock_user_service
):
    app.dependency_overrides[get_current_user_claims] = lambda: {
        "sub": "sysadmin",
        "role": "administrador_sistema",
        "tenant_id": 1,
        "branch_id": None,
        "id_usuario": 1,
    }
    app.dependency_overrides[get_user_service] = lambda: mock_user_service

    resp = client.post(
        "/api/v1/users",
        json={
            "username": "nobranch",
            "first_name": "No",
            "last_name": "Branch",
            "email": "nobranch@tenant.com",
            "password": "Password123!",
            "role": "auditor",
        },
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.asyncio
async def test_create_user_real_db_roundtrip_login_and_global_409():
    from backend.adapters.repositories.branch_repository import (
        SQLAlchemyBranchRepository,
    )
    from backend.adapters.repositories.models.users import (
        BaseUsers,
        Branch,
        Enterprise,
        Role,
    )
    from backend.adapters.repositories.user_repository import SQLAlchemyUserRepository
    from backend.adapters.security.jwt_provider import PyJWTTokenProvider
    from backend.adapters.security.password_hasher import BcryptPasswordHasher
    from backend.app.exceptions import ConflictException
    from backend.app.users.services import AuthService
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(BaseUsers.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)

    async with sf() as session:
        session.add_all(
            [
                Enterprise(tenant_id=1, description="T1"),
                Enterprise(tenant_id=2, description="T2"),
                Branch(id_branch=1, tenant_id=1, description="S1"),
                Branch(id_branch=2, tenant_id=2, description="S2"),
                Role(name="administrador", description="Admin"),
                Role(name="supervisor", description="Sup"),
                Role(name="auditor", description="Aud"),
            ]
        )
        await session.commit()

    user_repo = SQLAlchemyUserRepository(session_factory=sf)
    branch_repo = SQLAlchemyBranchRepository(session_factory=sf)
    hasher = BcryptPasswordHasher()
    user_svc = UserService(
        user_repository=user_repo,
        password_hasher=hasher,
        branch_repository=branch_repo,
    )

    created = await user_svc.create_user(
        tenant_id=1,
        username="maria",
        first_name="Maria",
        last_name="Perez",
        email="Maria@Farmacia.com",
        password="StrongPassword99",
        role=UserRole.SUPERVISOR,
        branch_id=1,
    )
    assert created.username == "maria"
    assert created.email == "maria@farmacia.com"
    assert created.roles == [UserRole.SUPERVISOR]

    # Immediately authenticate the created user by username
    auth_svc = AuthService(
        user_repository=user_repo,
        password_hasher=hasher,
        token_provider=PyJWTTokenProvider(secret_key="a" * 32),
    )
    token = await auth_svc.authenticate("maria", "StrongPassword99")
    assert token.access_token

    # Global username uniqueness: creating same username in tenant 2 MUST raise Conflict
    with pytest.raises(ConflictException):
        await user_svc.create_user(
            tenant_id=2,
            username="MARIA",
            first_name="Other",
            last_name="Tenant",
            email="other@farmacia.com",
            password="StrongPassword99",
            role=UserRole.AUDITOR,
            branch_id=2,
        )

    # Cross-tenant branch MUST raise EntityNotFoundException
    with pytest.raises(EntityNotFoundException):
        await user_svc.create_user(
            tenant_id=1,
            username="cross_user",
            first_name="Cross",
            last_name="Branch",
            email="cross@farmacia.com",
            password="StrongPassword99",
            role=UserRole.AUDITOR,
            branch_id=2,
        )

    await engine.dispose()
