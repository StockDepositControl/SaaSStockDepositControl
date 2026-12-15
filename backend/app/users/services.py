import os
from typing import List, Optional

from backend.app.branches.ports import BranchRepositoryPort
from backend.app.exceptions import (
    AuthorizationException,
    BusinessRuleViolationException,
    ConflictException,
    EntityNotFoundException,
    ServiceUnavailableException,
    TooManyRequestsException,
)
from backend.app.ports.security import PasswordHasher, TokenProvider
from backend.app.users.models import (
    AuthToken,
    User,
    UserRole,
    normalize_username,
)
from backend.app.users.ports import UserRepositoryPort

# Precomputed valid bcrypt hash used to equalize timing when a username is not found.
_DUMMY_BCRYPT_HASH = "$2b$12$C6UzMDM.H6dfI/f/IKxGhu6S3sT1pY9o9M6xY/s3H4kG7c5e5m2a."


class AuthService:
    def __init__(
        self,
        user_repository: UserRepositoryPort,
        password_hasher: PasswordHasher,
        token_provider: TokenProvider,
        access_token_expire_minutes: int = 480,
    ):
        self.user_repository = user_repository
        self.password_hasher = password_hasher
        self.token_provider = token_provider
        self.access_token_expire_minutes = access_token_expire_minutes

    def _issue_token(self, user: User) -> AuthToken:
        if not user.roles:
            raise AuthorizationException("User account has no assigned roles")

        first_role = user.roles[0]
        role_str = first_role.value if hasattr(first_role, "value") else str(first_role)

        token_data = {
            "sub": user.username,
            "username": user.username,
            "role": role_str,
            "tenant_id": user.tenant_id,
            "branch_id": user.branch_id,
            "user_id": user.user_id,
            "id_usuario": user.user_id,
        }

        access_token = self.token_provider.create_token(
            data=token_data, expires_delta=self.access_token_expire_minutes
        )

        return AuthToken(access_token=access_token, token_type="bearer")

    async def authenticate(self, username: str, password: str) -> AuthToken:
        """
        Authenticates a user by normalized username and password.
        Runs dummy bcrypt verification on unknown usernames to prevent enumeration,
        and returns 403 (AuthorizationException) only after valid password check
        when the account is inactive.
        """
        normalized = username.strip().lower()
        user = await self.user_repository.get_by_username(
            username=normalized, include_inactive=True
        )
        if not user:
            self.password_hasher.verify(password, _DUMMY_BCRYPT_HASH)
            raise BusinessRuleViolationException("Invalid credentials")

        stored_hash = await self.user_repository.get_password_hash_by_username(
            username=normalized, include_inactive=True
        )
        if not stored_hash or not self.password_hasher.verify(password, stored_hash):
            raise BusinessRuleViolationException("Invalid credentials")

        if not user.is_active:
            raise AuthorizationException("User account is inactive")

        return self._issue_token(user)

    async def _resolve_registration_tenant_id(self) -> int:
        raw_default = os.getenv("DEFAULT_TENANT_ID", "").strip()
        if raw_default:
            try:
                tenant_id = int(raw_default)
            except ValueError as exc:
                raise ServiceUnavailableException(
                    "Invalid DEFAULT_TENANT_ID configuration"
                ) from exc
            if tenant_id < 1 or not await self.user_repository.enterprise_exists(
                tenant_id
            ):
                raise ServiceUnavailableException(
                    "Configured DEFAULT_TENANT_ID does not exist"
                )
            return tenant_id

        sole_tenant = await self.user_repository.get_default_tenant_id()
        if sole_tenant is None:
            raise ServiceUnavailableException("Default tenant cannot be resolved")
        return sole_tenant

    async def register(self, username: str, password: str) -> User:
        """
        Public self-registration creating an inactive auditor without a branch.
        Enforces PUBLIC_REGISTRATION_ENABLED and MAX_PENDING_USERS_PER_TENANT.
        """
        enabled_raw = os.getenv("PUBLIC_REGISTRATION_ENABLED", "true").strip().lower()
        if enabled_raw in {"false", "0", "no", "off"}:
            raise AuthorizationException("Public registration is currently disabled")

        normalized = normalize_username(username)
        tenant_id = await self._resolve_registration_tenant_id()

        max_pending_raw = os.getenv("MAX_PENDING_USERS_PER_TENANT", "50").strip()
        try:
            max_pending = max(1, int(max_pending_raw))
        except ValueError:
            max_pending = 50

        pending_count = await self.user_repository.count_pending_auditors(tenant_id)
        if pending_count >= max_pending:
            raise TooManyRequestsException(
                "Registration limit reached; contact the System Administrator"
            )

        if await self.user_repository.exists_by_username_globally(normalized):
            raise ConflictException("Username already exists")

        password_hash = self.password_hasher.hash(password)
        return await self.user_repository.create_user(
            tenant_id=tenant_id,
            username=normalized,
            password_hash=password_hash,
            role=UserRole.AUDITOR,
            branch_id=None,
            is_active=False,
        )

    async def get_current_user(self, user_id: int, tenant_id: int) -> User:
        """
        Retrieves user domain model by user_id and tenant_id.
        """
        user = await self.user_repository.get_by_id(
            tenant_id=tenant_id, user_id=user_id
        )
        if not user:
            raise EntityNotFoundException("User not found")
        return user

    async def get_profile(self, tenant_id: int, user_id: int) -> User:
        """Reloads active user profile from db_users; rejects inactive accounts."""
        user = await self.user_repository.get_by_id(
            tenant_id=tenant_id, user_id=user_id, include_inactive=True
        )
        if not user:
            raise EntityNotFoundException("User not found")
        if not user.is_active:
            raise AuthorizationException("User account is inactive")
        return user

    async def update_profile_credentials(
        self,
        tenant_id: int,
        user_id: int,
        current_password: str,
        new_username: Optional[str] = None,
        new_password: Optional[str] = None,
    ) -> tuple[User, AuthToken]:
        """Verifies current_password, updates username/password, and mints fresh JWT."""
        user = await self.get_profile(tenant_id=tenant_id, user_id=user_id)

        stored_hash = await self.user_repository.get_password_hash_by_id(
            tenant_id=tenant_id, user_id=user_id
        )
        if not stored_hash or not self.password_hasher.verify(
            current_password, stored_hash
        ):
            raise BusinessRuleViolationException("Invalid current password")

        target_username: Optional[str] = None
        if new_username is not None:
            normalized = normalize_username(new_username)
            if normalized != user.username:
                if await self.user_repository.exists_by_username_globally(
                    normalized, exclude_user_id=user.user_id
                ):
                    raise ConflictException("Username already exists")
                target_username = normalized

        target_hash: Optional[str] = (
            self.password_hasher.hash(new_password)
            if new_password is not None
            else None
        )

        if target_username is not None or target_hash is not None:
            updated = await self.user_repository.update_credentials(
                tenant_id=tenant_id,
                user_id=user_id,
                username=target_username,
                password_hash=target_hash,
            )
        else:
            updated = user

        token = self._issue_token(updated)
        return updated, token


class UserService:
    """
    Domain service orchestrating tenant user administration operations:
    listing, activation status toggling, and role assignment.
    """

    def __init__(
        self,
        user_repository: UserRepositoryPort,
        password_hasher: Optional[PasswordHasher] = None,
        branch_repository: Optional[BranchRepositoryPort] = None,
    ):
        self.user_repository = user_repository
        self.password_hasher = password_hasher
        self.branch_repository = branch_repository

    async def create_user(
        self,
        tenant_id: int,
        password: str,
        role: UserRole,
        branch_id: Optional[int],
        username: str = "",
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
    ) -> User:
        normalized_email = email.strip().lower() if email else None
        raw_username = (
            username
            if username
            else (normalized_email.split("@", 1)[0] if normalized_email else "")
        )
        normalized_username = normalize_username(raw_username)

        if role == UserRole.ADMINISTRADOR_SISTEMA:
            existing_sysadmins = await self.user_repository.count_users_with_role(
                tenant_id=tenant_id, role=UserRole.ADMINISTRADOR_SISTEMA
            )
            if existing_sysadmins >= 1:
                raise ConflictException("Tenant already has a system administrator")

        if await self.user_repository.exists_by_username_globally(normalized_username):
            raise ConflictException("Username already exists")

        if normalized_email and await self.user_repository.exists_by_email_globally(
            normalized_email
        ):
            raise ConflictException(
                f"A user with email '{normalized_email}' already exists"
            )

        if role in {UserRole.SUPERVISOR, UserRole.AUDITOR} and branch_id is None:
            raise BusinessRuleViolationException(
                "Branch assignment is required for active supervisor or auditor"
            )

        if branch_id is not None and self.branch_repository is not None:
            branch = await self.branch_repository.get_by_id(branch_id)
            if branch is None or branch.tenant_id != tenant_id:
                raise EntityNotFoundException(
                    f"Branch {branch_id} not found in this tenant"
                )

        if self.password_hasher is None:
            raise BusinessRuleViolationException("Password hasher is not configured")

        password_hash = self.password_hasher.hash(password)
        return await self.user_repository.create_user(
            tenant_id=tenant_id,
            username=normalized_username,
            first_name=first_name.strip() if first_name else None,
            last_name=last_name.strip() if last_name else None,
            email=normalized_email,
            password_hash=password_hash,
            role=role,
            branch_id=branch_id,
            is_active=True,
        )

    async def list_users(
        self, tenant_id: int, include_inactive: bool = True
    ) -> List[User]:
        return await self.user_repository.list_by_tenant(
            tenant_id=tenant_id, include_inactive=include_inactive
        )

    async def update_status(
        self, tenant_id: int, target_user_id: int, is_active: bool, actor_user_id: int
    ) -> User:
        if target_user_id == actor_user_id and not is_active:
            raise BusinessRuleViolationException(
                "Administrators cannot deactivate their own account"
            )

        user = await self.user_repository.get_by_id(
            tenant_id=tenant_id, user_id=target_user_id, include_inactive=True
        )
        if not user:
            raise EntityNotFoundException(
                f"User {target_user_id} not found in this tenant"
            )

        if not is_active and UserRole.ADMINISTRADOR_SISTEMA in user.roles:
            raise BusinessRuleViolationException(
                "System administrator accounts can only be modified via the "
                "manage_sysadmin CLI"
            )

        if (
            is_active
            and any(r in {UserRole.SUPERVISOR, UserRole.AUDITOR} for r in user.roles)
            and user.branch_id is None
        ):
            raise BusinessRuleViolationException(
                "Branch assignment is required before activating a supervisor "
                "or auditor"
            )

        return await self.user_repository.update_status(
            tenant_id=tenant_id, user_id=target_user_id, is_active=is_active
        )

    async def update_branch(
        self, tenant_id: int, target_user_id: int, branch_id: Optional[int]
    ) -> User:
        user = await self.user_repository.get_by_id(
            tenant_id=tenant_id, user_id=target_user_id, include_inactive=True
        )
        if not user:
            raise EntityNotFoundException(
                f"User {target_user_id} not found in this tenant"
            )

        if branch_id is None:
            if user.is_active and any(
                r in {UserRole.SUPERVISOR, UserRole.AUDITOR} for r in user.roles
            ):
                raise BusinessRuleViolationException(
                    "Cannot clear branch of an active supervisor or auditor"
                )
        elif self.branch_repository is not None:
            branch = await self.branch_repository.get_by_id(branch_id)
            if branch is None or branch.tenant_id != tenant_id:
                raise EntityNotFoundException(
                    f"Branch {branch_id} not found in this tenant"
                )

        return await self.user_repository.update_branch(
            tenant_id=tenant_id, user_id=target_user_id, branch_id=branch_id
        )

    async def count_active_branch_operators(
        self, tenant_id: int, branch_id: int
    ) -> int:
        return await self.user_repository.count_active_branch_operators(
            tenant_id=tenant_id, branch_id=branch_id
        )

    async def assign_roles(
        self,
        tenant_id: int,
        target_user_id: int,
        roles: List[UserRole],
        actor_user_id: int,
    ) -> User:
        if not roles:
            raise BusinessRuleViolationException(
                "A user must have at least one role assigned"
            )
        if len(roles) != 1:
            raise BusinessRuleViolationException(
                "A user can only have one role at a time"
            )

        user = await self.user_repository.get_by_id(
            tenant_id=tenant_id, user_id=target_user_id, include_inactive=True
        )
        if not user:
            raise EntityNotFoundException(
                f"User {target_user_id} not found in this tenant"
            )

        target_role = roles[0]

        if (
            UserRole.ADMINISTRADOR_SISTEMA in user.roles
            and target_role != UserRole.ADMINISTRADOR_SISTEMA
        ):
            raise BusinessRuleViolationException(
                "System administrator role can only be transferred via the "
                "manage_sysadmin CLI"
            )

        if target_user_id == actor_user_id:
            if (
                UserRole.ADMINISTRADOR in user.roles
                and target_role != UserRole.ADMINISTRADOR
            ):
                raise BusinessRuleViolationException(
                    "Administrators cannot remove the administrator role from "
                    "themselves"
                )

        if target_role == UserRole.ADMINISTRADOR_SISTEMA:
            if UserRole.ADMINISTRADOR_SISTEMA in user.roles:
                return user
            existing = await self.user_repository.count_users_with_role(
                tenant_id=tenant_id, role=UserRole.ADMINISTRADOR_SISTEMA
            )
            if existing >= 1:
                raise ConflictException("Tenant already has a system administrator")

        if (
            user.is_active
            and target_role in {UserRole.SUPERVISOR, UserRole.AUDITOR}
            and user.branch_id is None
        ):
            raise BusinessRuleViolationException(
                "Branch assignment is required for active supervisor or auditor"
            )

        return await self.user_repository.update_roles(
            tenant_id=tenant_id, user_id=target_user_id, roles=roles
        )
