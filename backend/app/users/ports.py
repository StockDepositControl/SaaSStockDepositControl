from abc import ABC, abstractmethod
from typing import List, Optional

from backend.app.users.models import User, UserRole


class UserRepositoryPort(ABC):
    @abstractmethod
    async def get_by_email(
        self, email: str, tenant_id: Optional[int] = None
    ) -> Optional[User]:
        """
        Retrieve a domain User by email, optionally filtered by tenant_id.
        """
        pass

    @abstractmethod
    async def get_by_id(
        self, tenant_id: int, user_id: int, include_inactive: bool = True
    ) -> Optional[User]:
        """
        Retrieve a domain User by tenant_id and user_id, optionally including inactive
        users.
        """
        pass

    @abstractmethod
    async def get_password_hash(
        self, email: str, tenant_id: Optional[int] = None
    ) -> Optional[str]:
        """
        Retrieve the stored password hash for a given email.
        """
        pass

    @abstractmethod
    async def list_by_tenant(
        self, tenant_id: int, include_inactive: bool = True
    ) -> List[User]:
        """
        Retrieve all domain Users belonging to a tenant.
        """
        pass

    @abstractmethod
    async def update_status(
        self, tenant_id: int, user_id: int, is_active: bool
    ) -> User:
        """
        Update the is_active status of a user within a tenant.
        """
        pass

    @abstractmethod
    async def update_roles(
        self, tenant_id: int, user_id: int, roles: List[UserRole]
    ) -> User:
        """
        Update the assigned roles of a user within a tenant.
        """
        pass

    async def exists_by_email_globally(self, email: str) -> bool:
        """Check whether an email already exists across any tenant."""
        raise NotImplementedError

    async def get_by_username(
        self, username: str, include_inactive: bool = False
    ) -> Optional[User]:
        """Retrieve a domain User by normalized username."""
        raise NotImplementedError

    async def get_password_hash_by_username(
        self, username: str, include_inactive: bool = True
    ) -> Optional[str]:
        """Retrieve the stored password hash for a given username."""
        raise NotImplementedError

    async def get_password_hash_by_id(
        self, tenant_id: int, user_id: int
    ) -> Optional[str]:
        """Retrieve the stored password hash for a user within a tenant."""
        raise NotImplementedError

    async def exists_by_username_globally(
        self, username: str, exclude_user_id: Optional[int] = None
    ) -> bool:
        """Check whether a username already exists across any tenant."""
        raise NotImplementedError

    async def count_users_with_role(self, tenant_id: int, role: UserRole) -> int:
        """Count users (active or inactive) in a tenant holding the given role."""
        raise NotImplementedError

    async def count_pending_auditors(self, tenant_id: int) -> int:
        """Count inactive auditor accounts without a branch in a tenant."""
        raise NotImplementedError

    async def count_active_branch_operators(
        self, tenant_id: int, branch_id: int
    ) -> int:
        """Count active supervisors or auditors assigned to a branch."""
        raise NotImplementedError

    async def get_default_tenant_id(self) -> Optional[int]:
        """Return the sole tenant_id in enterprises, or None if 0 or >1 exist."""
        raise NotImplementedError

    async def enterprise_exists(self, tenant_id: int) -> bool:
        """Check whether an enterprise with tenant_id exists."""
        raise NotImplementedError

    async def update_branch(
        self, tenant_id: int, user_id: int, branch_id: Optional[int]
    ) -> User:
        """Update the assigned branch of a user within a tenant."""
        raise NotImplementedError

    async def update_credentials(
        self,
        tenant_id: int,
        user_id: int,
        username: Optional[str] = None,
        password_hash: Optional[str] = None,
    ) -> User:
        """Update username and/or password_hash of a user within a tenant."""
        raise NotImplementedError

    async def create_user(
        self,
        tenant_id: int,
        password_hash: str,
        role: UserRole,
        branch_id: Optional[int],
        username: str = "",
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
        is_active: bool = True,
    ) -> User:
        """Persist a new user with a single assigned role."""
        raise NotImplementedError
