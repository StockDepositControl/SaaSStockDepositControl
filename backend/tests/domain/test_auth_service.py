from unittest.mock import AsyncMock, MagicMock

import pytest
from backend.app.exceptions import (
    AuthorizationException,
    BusinessRuleViolationException,
    ConflictException,
    ServiceUnavailableException,
    TooManyRequestsException,
)
from backend.app.users.models import AuthToken, User, UserRole
from backend.app.users.services import AuthService


@pytest.mark.asyncio
async def test_authenticate_success_by_username():
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    mock_token_provider = MagicMock()

    dummy_user = User(
        user_id=10,
        tenant_id=1,
        username="juan",
        first_name="Juan",
        last_name="Perez",
        email="juan@tenant1.com",
        roles=[UserRole.SUPERVISOR],
        branch_id=2,
        is_active=True,
    )

    mock_repo.get_by_username.return_value = dummy_user
    mock_repo.get_password_hash_by_username.return_value = "$2b$12$hashed"
    mock_hasher.verify.return_value = True
    mock_token_provider.create_token.return_value = "mocked.jwt.token"

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token_provider,
        access_token_expire_minutes=60,
    )

    result = await auth_service.authenticate(username="Juan", password="secret123")

    assert isinstance(result, AuthToken)
    assert result.access_token == "mocked.jwt.token"
    assert result.token_type == "bearer"

    mock_repo.get_by_username.assert_awaited_once_with(
        username="juan", include_inactive=True
    )
    mock_hasher.verify.assert_called_once_with("secret123", "$2b$12$hashed")

    token_payload = mock_token_provider.create_token.call_args[1]["data"]
    assert token_payload["sub"] == "juan"
    assert token_payload["username"] == "juan"
    assert token_payload["role"] == "supervisor"
    assert token_payload["tenant_id"] == 1
    assert token_payload["branch_id"] == 2
    assert token_payload["user_id"] == 10


@pytest.mark.asyncio
async def test_authenticate_unknown_user_runs_dummy_verify():
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    mock_token_provider = MagicMock()

    mock_repo.get_by_username.return_value = None
    mock_hasher.verify.return_value = False

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token_provider,
    )

    with pytest.raises(BusinessRuleViolationException) as exc_info:
        await auth_service.authenticate(username="unknown", password="secret")

    assert str(exc_info.value) == "Invalid credentials"
    mock_hasher.verify.assert_called_once()


@pytest.mark.asyncio
async def test_authenticate_invalid_password_returns_same_error_even_if_inactive():
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    mock_token_provider = MagicMock()

    inactive_user = User(
        user_id=2,
        tenant_id=1,
        username="inactive_aud",
        roles=[UserRole.AUDITOR],
        branch_id=None,
        is_active=False,
    )

    mock_repo.get_by_username.return_value = inactive_user
    mock_repo.get_password_hash_by_username.return_value = "$2b$12$hashed"
    mock_hasher.verify.return_value = False

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token_provider,
    )

    with pytest.raises(BusinessRuleViolationException) as exc_info:
        await auth_service.authenticate(
            username="inactive_aud", password="wrong_password"
        )

    assert str(exc_info.value) == "Invalid credentials"


@pytest.mark.asyncio
async def test_authenticate_inactive_user_with_valid_password_raises_authorization():
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    mock_token_provider = MagicMock()

    inactive_user = User(
        user_id=2,
        tenant_id=1,
        username="inactive_aud",
        roles=[UserRole.AUDITOR],
        branch_id=None,
        is_active=False,
    )

    mock_repo.get_by_username.return_value = inactive_user
    mock_repo.get_password_hash_by_username.return_value = "$2b$12$hashed"
    mock_hasher.verify.return_value = True

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token_provider,
    )

    with pytest.raises(AuthorizationException) as exc_info:
        await auth_service.authenticate(username="inactive_aud", password="password")

    assert str(exc_info.value) == "User account is inactive"


@pytest.mark.asyncio
async def test_register_creates_inactive_auditor_without_branch(monkeypatch):
    monkeypatch.delenv("DEFAULT_TENANT_ID", raising=False)
    monkeypatch.setenv("PUBLIC_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("MAX_PENDING_USERS_PER_TENANT", "50")

    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    mock_token_provider = MagicMock()

    mock_repo.get_default_tenant_id.return_value = 1
    mock_repo.count_pending_auditors.return_value = 0
    mock_repo.exists_by_username_globally.return_value = False
    mock_hasher.hash.return_value = "$2b$12$hashed_pw"
    mock_repo.create_user.return_value = User(
        user_id=99,
        tenant_id=1,
        username="jdoe",
        roles=[UserRole.AUDITOR],
        branch_id=None,
        is_active=False,
    )

    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token_provider,
    )

    created = await auth_service.register(username="JDoe", password="Password123")
    assert created.username == "jdoe"
    assert created.roles == [UserRole.AUDITOR]
    assert created.is_active is False
    assert created.branch_id is None
    mock_repo.create_user.assert_awaited_once_with(
        tenant_id=1,
        username="jdoe",
        password_hash="$2b$12$hashed_pw",
        role=UserRole.AUDITOR,
        branch_id=None,
        is_active=False,
    )


@pytest.mark.asyncio
async def test_register_abuse_controls_and_errors(monkeypatch):
    mock_repo = AsyncMock()
    mock_hasher = MagicMock()
    mock_token_provider = MagicMock()
    auth_service = AuthService(
        user_repository=mock_repo,
        password_hasher=mock_hasher,
        token_provider=mock_token_provider,
    )

    # Disabled registration -> 403
    monkeypatch.setenv("PUBLIC_REGISTRATION_ENABLED", "false")
    with pytest.raises(AuthorizationException):
        await auth_service.register(username="jdoe", password="Password123")

    # Invalid DEFAULT_TENANT_ID -> 503
    monkeypatch.setenv("PUBLIC_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("DEFAULT_TENANT_ID", "not-a-number")
    with pytest.raises(ServiceUnavailableException):
        await auth_service.register(username="jdoe", password="Password123")

    # Pending cap reached -> 429
    monkeypatch.setenv("DEFAULT_TENANT_ID", "1")
    monkeypatch.setenv("MAX_PENDING_USERS_PER_TENANT", "2")
    mock_repo.enterprise_exists.return_value = True
    mock_repo.count_pending_auditors.return_value = 2
    with pytest.raises(TooManyRequestsException):
        await auth_service.register(username="jdoe", password="Password123")

    # Duplicate username -> 409
    mock_repo.count_pending_auditors.return_value = 0
    mock_repo.exists_by_username_globally.return_value = True
    with pytest.raises(ConflictException):
        await auth_service.register(username="jdoe", password="Password123")
