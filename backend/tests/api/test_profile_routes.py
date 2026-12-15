from unittest.mock import AsyncMock, MagicMock

import pytest
from backend.adapters.security.jwt_provider import PyJWTTokenProvider
from backend.api.dependencies import get_token_provider
from backend.api.dependencies.services import get_auth_service
from backend.api.main import app
from backend.app.users.models import User, UserRole
from backend.app.users.services import AuthService
from fastapi.testclient import TestClient

client = TestClient(app)


@pytest.fixture
def token_provider():
    return PyJWTTokenProvider(
        secret_key="test-secret-key-that-is-long-enough-for-hs256"
    )


def _make_auth_header(
    token_provider: PyJWTTokenProvider,
    *,
    role: str = "auditor",
    user_id: int = 10,
    tenant_id: int = 1,
    username: str = "jdoe",
    branch_id: int | None = 1,
) -> dict[str, str]:
    token = token_provider.create_token(
        data={
            "sub": username,
            "username": username,
            "role": role,
            "tenant_id": tenant_id,
            "branch_id": branch_id,
            "user_id": user_id,
            "id_usuario": user_id,
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(
    "role",
    [
        UserRole.ADMINISTRADOR_SISTEMA,
        UserRole.ADMINISTRADOR,
        UserRole.SUPERVISOR,
        UserRole.AUDITOR,
    ],
)
def test_get_profile_succeeds_for_every_active_role(token_provider, role):
    mock_repo = AsyncMock()
    mock_repo.get_by_id.return_value = User(
        user_id=10,
        tenant_id=1,
        username="user10",
        roles=[role],
        branch_id=1,
        is_active=True,
    )
    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=MagicMock(),
        token_provider=token_provider,
    )
    app.dependency_overrides[get_token_provider] = lambda: token_provider
    app.dependency_overrides[get_auth_service] = lambda: auth_service
    try:
        headers = _make_auth_header(token_provider, role=role.value, username="user10")
        resp = client.get("/api/v1/profile", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["username"] == "user10"
        assert body["roles"] == [role.value]
        assert body["is_active"] is True
    finally:
        app.dependency_overrides.clear()


def test_get_profile_rejects_inactive_user_with_403(token_provider):
    mock_repo = AsyncMock()
    mock_repo.get_by_id.return_value = User(
        user_id=10,
        tenant_id=1,
        username="deactivated",
        roles=[UserRole.AUDITOR],
        branch_id=1,
        is_active=False,
    )
    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=MagicMock(),
        token_provider=token_provider,
    )
    app.dependency_overrides[get_token_provider] = lambda: token_provider
    app.dependency_overrides[get_auth_service] = lambda: auth_service
    try:
        headers = _make_auth_header(token_provider, username="deactivated")
        resp = client.get("/api/v1/profile", headers=headers)
        assert resp.status_code == 403
        assert resp.json()["detail"] == "User account is inactive"
    finally:
        app.dependency_overrides.clear()


def test_update_profile_credentials_happy_path_and_token_refresh(token_provider):
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    current_user = User(
        user_id=10,
        tenant_id=1,
        username="jdoe",
        roles=[UserRole.AUDITOR],
        branch_id=2,
        is_active=True,
    )
    updated_user = current_user.model_copy(update={"username": "jdoe_new"})
    mock_repo.get_by_id.return_value = current_user
    mock_repo.get_password_hash_by_id.return_value = "old_hash"
    mock_repo.exists_by_username_globally.return_value = False
    mock_repo.update_credentials.return_value = updated_user
    mock_hasher.verify.return_value = True
    mock_hasher.hash.return_value = "new_hash"

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=token_provider,
    )
    app.dependency_overrides[get_token_provider] = lambda: token_provider
    app.dependency_overrides[get_auth_service] = lambda: auth_service
    try:
        headers = _make_auth_header(token_provider, username="jdoe", branch_id=1)
        resp = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={
                "current_password": "OldPassword1",
                "username": "JDoe_New",
                "new_password": "NewPassword1",
                "confirm_new_password": "NewPassword1",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["profile"]["username"] == "jdoe_new"
        claims = token_provider.decode_token(body["access_token"])
        assert claims["sub"] == "jdoe_new"
        assert claims["username"] == "jdoe_new"
        # Built from fresh DB branch_id=2, not stale JWT branch_id=1
        assert claims["branch_id"] == 2
    finally:
        app.dependency_overrides.clear()


def test_update_profile_credentials_error_paths_and_noop(token_provider):
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    active_user = User(
        user_id=10,
        tenant_id=1,
        username="jdoe",
        roles=[UserRole.AUDITOR],
        branch_id=1,
        is_active=True,
    )
    mock_repo.get_by_id.return_value = active_user
    mock_repo.get_password_hash_by_id.return_value = "old_hash"

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=token_provider,
    )
    app.dependency_overrides[get_token_provider] = lambda: token_provider
    app.dependency_overrides[get_auth_service] = lambda: auth_service
    try:
        headers = _make_auth_header(token_provider, username="jdoe")

        # Wrong current_password -> 400 (NEVER 401!)
        mock_hasher.verify.return_value = False
        r_wrong = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={"current_password": "WrongPassword", "username": "other_name"},
        )
        assert r_wrong.status_code == 400
        assert r_wrong.json()["detail"] == "Invalid current password"

        # Duplicate username -> 409
        mock_hasher.verify.return_value = True
        mock_repo.exists_by_username_globally.return_value = True
        r_dup = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={"current_password": "OldPassword1", "username": "taken_name"},
        )
        assert r_dup.status_code == 409

        # Unchanged username without new_password -> 200 no-op
        mock_repo.update_credentials.reset_mock()
        r_noop = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={"current_password": "OldPassword1", "username": "jdoe"},
        )
        assert r_noop.status_code == 200
        mock_repo.update_credentials.assert_not_awaited()

        # Empty update -> 422
        r_empty = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={"current_password": "OldPassword1"},
        )
        assert r_empty.status_code == 422

        # new_password without confirm_new_password -> 422
        r_noconfirm = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={"current_password": "OldPassword1", "new_password": "NewPassword1"},
        )
        assert r_noconfirm.status_code == 422

        # Extra forbidden field (mass-assignment attempt) -> 422
        r_extra = client.patch(
            "/api/v1/profile/credentials",
            headers=headers,
            json={
                "current_password": "OldPassword1",
                "username": "jdoe2",
                "roles": ["administrador_sistema"],
            },
        )
        assert r_extra.status_code == 422
    finally:
        app.dependency_overrides.clear()
