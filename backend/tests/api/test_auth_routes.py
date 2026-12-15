from unittest.mock import AsyncMock

import pytest
from backend.adapters.security.jwt_provider import PyJWTTokenProvider
from backend.api.dependencies import get_token_provider
from backend.api.dependencies.auth import RoleChecker, get_current_user_claims
from backend.api.dependencies.services import get_auth_service
from backend.api.main import app
from backend.app.exceptions import (
    AuthorizationException,
    BusinessRuleViolationException,
    ConflictException,
    ServiceUnavailableException,
    TooManyRequestsException,
)
from backend.app.users.models import AuthToken, User, UserRole
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

test_router = APIRouter(prefix="/api/v1/test")


@test_router.get("/protected")
def protected_route(claims: dict = Depends(get_current_user_claims)):
    return {"status": "authenticated", "claims": claims}


@test_router.get("/admin-only")
def admin_only_route(claims: dict = Depends(RoleChecker(["administrador"]))):
    return {"status": "admin_access"}


app.include_router(test_router)
client = TestClient(app)


@pytest.fixture
def test_token_provider():
    return PyJWTTokenProvider(
        secret_key="test-secret-key-that-is-long-enough-for-hs256"
    )


def test_login_success_and_token_emission(test_token_provider):
    mock_auth_service = AsyncMock()
    signed_token = test_token_provider.create_token(
        data={
            "sub": "admin",
            "username": "admin",
            "role": "administrador",
            "tenant_id": 1,
            "branch_id": 1,
            "user_id": 1,
            "id_usuario": 1,
        }
    )
    mock_auth_service.authenticate.return_value = AuthToken(
        access_token=signed_token, token_type="bearer"
    )

    app.dependency_overrides[get_auth_service] = lambda: mock_auth_service
    app.dependency_overrides[get_token_provider] = lambda: test_token_provider
    try:
        response = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "Password123"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["token_type"] == "bearer"
        claims = test_token_provider.decode_token(data["access_token"])
        assert claims["sub"] == "admin"
        assert claims["role"] == "administrador"
        assert claims["tenant_id"] == 1
        assert claims["branch_id"] == 1
    finally:
        app.dependency_overrides.clear()


def test_login_rejects_email_only_payload():
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@globalmedica.com", "password": "Password123"},
    )
    assert response.status_code == 422


def test_login_invalid_credentials_and_inactive_user_status_codes():
    mock_auth_service = AsyncMock()
    app.dependency_overrides[get_auth_service] = lambda: mock_auth_service
    try:
        mock_auth_service.authenticate.side_effect = BusinessRuleViolationException(
            "Invalid credentials"
        )
        r_invalid = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong_password"},
        )
        assert r_invalid.status_code == 400
        assert r_invalid.json()["detail"] == "Invalid credentials"

        mock_auth_service.authenticate.side_effect = AuthorizationException(
            "User account is inactive"
        )
        r_inactive = client.post(
            "/api/v1/auth/login",
            json={"username": "pending_user", "password": "Password123"},
        )
        assert r_inactive.status_code == 403
        assert r_inactive.json()["detail"] == "User account is inactive"
    finally:
        app.dependency_overrides.clear()


def test_register_success_and_validation_errors():
    mock_auth_service = AsyncMock()
    mock_auth_service.register.return_value = User(
        user_id=50,
        tenant_id=1,
        username="jdoe",
        roles=[UserRole.AUDITOR],
        branch_id=None,
        is_active=False,
    )
    app.dependency_overrides[get_auth_service] = lambda: mock_auth_service
    try:
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "username": "jdoe",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["username"] == "jdoe"
        assert body["roles"] == ["auditor"]
        assert body["is_active"] is False
        assert body["branch_id"] is None
        assert "access_token" not in body

        # Password mismatch -> 422
        r_mismatch = client.post(
            "/api/v1/auth/register",
            json={
                "username": "jdoe",
                "password": "Password123",
                "confirm_password": "Password456",
            },
        )
        assert r_mismatch.status_code == 422

        # Multibyte password > 72 UTF-8 bytes -> 422
        long_mb = "中" * 25  # 75 UTF-8 bytes
        r_long = client.post(
            "/api/v1/auth/register",
            json={
                "username": "jdoe",
                "password": long_mb,
                "confirm_password": long_mb,
            },
        )
        assert r_long.status_code == 422

        # Duplicate username -> 409
        mock_auth_service.register.side_effect = ConflictException(
            "Username already exists"
        )
        r_dup = client.post(
            "/api/v1/auth/register",
            json={
                "username": "jdoe",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        assert r_dup.status_code == 409

        # Pending cap -> 429
        mock_auth_service.register.side_effect = TooManyRequestsException(
            "Registration limit reached; contact the System Administrator"
        )
        r_cap = client.post(
            "/api/v1/auth/register",
            json={
                "username": "jdoe2",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        assert r_cap.status_code == 429

        # Unresolvable tenant -> 503
        mock_auth_service.register.side_effect = ServiceUnavailableException(
            "Default tenant cannot be resolved"
        )
        r_503 = client.post(
            "/api/v1/auth/register",
            json={
                "username": "jdoe3",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        assert r_503.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_request_with_valid_token(test_token_provider):
    app.dependency_overrides[get_token_provider] = lambda: test_token_provider
    try:
        token = test_token_provider.create_token(
            data={"sub": "user1", "role": "supervisor", "branch_id": 1}
        )
        response = client.get(
            "/api/v1/test/protected", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        assert response.json()["status"] == "authenticated"
    finally:
        app.dependency_overrides.clear()


def test_request_with_invalid_or_expired_token(test_token_provider):
    app.dependency_overrides[get_token_provider] = lambda: test_token_provider
    try:
        response = client.get(
            "/api/v1/test/protected",
            headers={"Authorization": "Bearer invalid.token.payload"},
        )
        assert response.status_code == 401
        assert "Invalid token" in response.json()["detail"]

        expired_token = test_token_provider.create_token(
            data={"sub": "user1"}, expires_delta=-1
        )
        response = client.get(
            "/api/v1/test/protected",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert response.status_code == 401
        assert "Token has expired" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_request_with_insufficient_privileges(test_token_provider):
    app.dependency_overrides[get_token_provider] = lambda: test_token_provider
    try:
        token = test_token_provider.create_token(
            data={"sub": "user1", "role": "supervisor", "branch_id": 1}
        )
        response = client.get(
            "/api/v1/test/admin-only", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 403
        assert response.json()["detail"] == "Operation not permitted for this role"

        admin_token = test_token_provider.create_token(
            data={"sub": "admin", "role": "administrador", "branch_id": 1}
        )
        response = client.get(
            "/api/v1/test/admin-only",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "admin_access"
    finally:
        app.dependency_overrides.clear()
