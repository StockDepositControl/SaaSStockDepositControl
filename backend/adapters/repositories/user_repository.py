from typing import List, Optional

from backend.adapters.database.connection import get_users_session_factory
from backend.adapters.database.multi_tenant import get_tenant_id
from backend.adapters.repositories.models import Enterprise as EnterpriseORM
from backend.adapters.repositories.models import Role as RoleORM
from backend.adapters.repositories.models import User as UserORM
from backend.adapters.repositories.models import UserRoleAssociation
from backend.app.exceptions import ConflictException, EntityNotFoundException
from backend.app.users.models import User, UserRole
from backend.app.users.ports import UserRepositoryPort
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload


class SQLAlchemyUserRepository(UserRepositoryPort):
    """
    SQLAlchemy 2.0 implementation of UserRepositoryPort.
    Queries the users database table (`users`) in db_users with tenant isolation.
    """

    def __init__(self, session_factory: Optional[async_sessionmaker] = None):
        self.session_factory = session_factory or get_users_session_factory()

    def _to_domain(self, user_orm: UserORM) -> User:
        roles: list[UserRole] = []
        if user_orm.roles:
            for r in user_orm.roles:
                r_name = r.name.lower()
                if r_name in [ur.value for ur in UserRole]:
                    roles.append(UserRole(r_name))

        return User(
            user_id=user_orm.user_id,
            tenant_id=user_orm.tenant_id,
            username=user_orm.username,
            first_name=user_orm.first_name,
            last_name=user_orm.last_name,
            email=user_orm.email,
            roles=roles,
            branch_id=user_orm.branch_id,
            is_active=user_orm.is_active,
        )

    async def _assert_sysadmin_singleton_locked(
        self,
        session: AsyncSession,
        tenant_id: int,
        exclude_user_id: Optional[int] = None,
    ) -> None:
        """Lock tenant's enterprise row FOR UPDATE and enforce singleton sysadmin."""
        await session.execute(
            select(EnterpriseORM)
            .where(EnterpriseORM.tenant_id == tenant_id)
            .with_for_update()
        )
        stmt = (
            select(func.count(UserORM.user_id))
            .join(UserRoleAssociation, UserRoleAssociation.user_id == UserORM.user_id)
            .join(RoleORM, RoleORM.role_id == UserRoleAssociation.role_id)
            .where(
                UserORM.tenant_id == tenant_id,
                func.lower(RoleORM.name) == UserRole.ADMINISTRADOR_SISTEMA.value,
            )
        )
        if exclude_user_id is not None:
            stmt = stmt.where(UserORM.user_id != exclude_user_id)
        count = (await session.execute(stmt)).scalar() or 0
        if count >= 1:
            raise ConflictException("Tenant already has a system administrator")

    async def get_by_email(
        self, email: str, tenant_id: Optional[int] = None
    ) -> Optional[User]:
        active_tenant = (
            tenant_id
            if tenant_id is not None
            else (int(get_tenant_id()) if get_tenant_id() else None)
        )
        async with self.session_factory() as session:
            conditions = [UserORM.email == email, UserORM.is_active.is_(True)]
            if active_tenant is not None:
                conditions.append(UserORM.tenant_id == active_tenant)

            stmt = (
                select(UserORM).options(selectinload(UserORM.roles)).where(*conditions)
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                return None
            return self._to_domain(user_orm)

    async def get_by_username(
        self, username: str, include_inactive: bool = False
    ) -> Optional[User]:
        normalized = username.strip().lower()
        async with self.session_factory() as session:
            conditions = [func.lower(UserORM.username) == normalized]
            if not include_inactive:
                conditions.append(UserORM.is_active.is_(True))

            stmt = (
                select(UserORM).options(selectinload(UserORM.roles)).where(*conditions)
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                return None
            return self._to_domain(user_orm)

    async def get_by_id(
        self, tenant_id: int, user_id: int, include_inactive: bool = True
    ) -> Optional[User]:
        async with self.session_factory() as session:
            conditions = [
                UserORM.user_id == user_id,
                UserORM.tenant_id == tenant_id,
            ]
            if not include_inactive:
                conditions.append(UserORM.is_active.is_(True))

            stmt = (
                select(UserORM).options(selectinload(UserORM.roles)).where(*conditions)
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                return None
            return self._to_domain(user_orm)

    async def get_password_hash(
        self, email: str, tenant_id: Optional[int] = None
    ) -> Optional[str]:
        active_tenant = (
            tenant_id
            if tenant_id is not None
            else (int(get_tenant_id()) if get_tenant_id() else None)
        )
        async with self.session_factory() as session:
            conditions = [UserORM.email == email, UserORM.is_active.is_(True)]
            if active_tenant is not None:
                conditions.append(UserORM.tenant_id == active_tenant)

            stmt = select(UserORM.password_hash).where(*conditions)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def get_password_hash_by_username(
        self, username: str, include_inactive: bool = True
    ) -> Optional[str]:
        normalized = username.strip().lower()
        async with self.session_factory() as session:
            conditions = [func.lower(UserORM.username) == normalized]
            if not include_inactive:
                conditions.append(UserORM.is_active.is_(True))
            stmt = select(UserORM.password_hash).where(*conditions)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def get_password_hash_by_id(
        self, tenant_id: int, user_id: int
    ) -> Optional[str]:
        async with self.session_factory() as session:
            stmt = select(UserORM.password_hash).where(
                UserORM.tenant_id == tenant_id,
                UserORM.user_id == user_id,
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def list_by_tenant(
        self, tenant_id: int, include_inactive: bool = True
    ) -> List[User]:
        async with self.session_factory() as session:
            conditions = [UserORM.tenant_id == tenant_id]
            if not include_inactive:
                conditions.append(UserORM.is_active.is_(True))

            stmt = (
                select(UserORM)
                .options(selectinload(UserORM.roles))
                .where(*conditions)
                .order_by(UserORM.user_id)
            )
            result = await session.execute(stmt)
            users_orm = result.scalars().all()
            return [self._to_domain(u) for u in users_orm]

    async def update_status(
        self, tenant_id: int, user_id: int, is_active: bool
    ) -> User:
        async with self.session_factory() as session:
            stmt = (
                select(UserORM)
                .options(selectinload(UserORM.roles))
                .where(
                    UserORM.user_id == user_id,
                    UserORM.tenant_id == tenant_id,
                )
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                raise EntityNotFoundException(
                    f"User {user_id} not found in this tenant"
                )

            user_orm.is_active = is_active
            await session.commit()
            await session.refresh(user_orm)
            return self._to_domain(user_orm)

    async def update_branch(
        self, tenant_id: int, user_id: int, branch_id: Optional[int]
    ) -> User:
        async with self.session_factory() as session:
            stmt = (
                select(UserORM)
                .options(selectinload(UserORM.roles))
                .where(
                    UserORM.user_id == user_id,
                    UserORM.tenant_id == tenant_id,
                )
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                raise EntityNotFoundException(
                    f"User {user_id} not found in this tenant"
                )

            user_orm.branch_id = branch_id
            await session.commit()
            await session.refresh(user_orm)
            return self._to_domain(user_orm)

    async def update_roles(
        self, tenant_id: int, user_id: int, roles: List[UserRole]
    ) -> User:
        async with self.session_factory() as session:
            role_names = [
                r.value.lower() if hasattr(r, "value") else str(r).lower()
                for r in roles
            ]
            if UserRole.ADMINISTRADOR_SISTEMA.value in role_names:
                await self._assert_sysadmin_singleton_locked(
                    session, tenant_id, exclude_user_id=user_id
                )

            stmt = (
                select(UserORM)
                .options(selectinload(UserORM.roles))
                .where(
                    UserORM.user_id == user_id,
                    UserORM.tenant_id == tenant_id,
                )
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                raise EntityNotFoundException(
                    f"User {user_id} not found in this tenant"
                )

            role_stmt = select(RoleORM).where(RoleORM.name.in_(role_names))
            role_result = await session.execute(role_stmt)
            matched_roles = role_result.scalars().all()

            user_orm.roles = list(matched_roles)
            await session.commit()
            await session.refresh(user_orm)
            return self._to_domain(user_orm)

    async def update_credentials(
        self,
        tenant_id: int,
        user_id: int,
        username: Optional[str] = None,
        password_hash: Optional[str] = None,
    ) -> User:
        async with self.session_factory() as session:
            stmt = (
                select(UserORM)
                .options(selectinload(UserORM.roles))
                .where(
                    UserORM.user_id == user_id,
                    UserORM.tenant_id == tenant_id,
                )
            )
            result = await session.execute(stmt)
            user_orm = result.scalar_one_or_none()
            if not user_orm:
                raise EntityNotFoundException(
                    f"User {user_id} not found in this tenant"
                )

            if username is not None:
                user_orm.username = username.strip().lower()
            if password_hash is not None:
                user_orm.password_hash = password_hash

            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise ConflictException("Username already exists") from exc

            await session.refresh(user_orm, attribute_names=["roles"])
            return self._to_domain(user_orm)

    async def exists_by_email_globally(self, email: str) -> bool:
        normalized = email.strip().lower()
        async with self.session_factory() as session:
            stmt = select(UserORM.user_id).where(
                func.lower(UserORM.email) == normalized
            )
            result = await session.execute(stmt)
            return result.scalars().first() is not None

    async def exists_by_username_globally(
        self, username: str, exclude_user_id: Optional[int] = None
    ) -> bool:
        normalized = username.strip().lower()
        async with self.session_factory() as session:
            stmt = select(UserORM.user_id).where(
                func.lower(UserORM.username) == normalized
            )
            if exclude_user_id is not None:
                stmt = stmt.where(UserORM.user_id != exclude_user_id)
            result = await session.execute(stmt)
            return result.scalars().first() is not None

    async def count_users_with_role(self, tenant_id: int, role: UserRole) -> int:
        async with self.session_factory() as session:
            stmt = (
                select(func.count(UserORM.user_id))
                .join(
                    UserRoleAssociation, UserRoleAssociation.user_id == UserORM.user_id
                )
                .join(RoleORM, RoleORM.role_id == UserRoleAssociation.role_id)
                .where(
                    UserORM.tenant_id == tenant_id,
                    func.lower(RoleORM.name) == role.value.lower(),
                )
            )
            return int((await session.execute(stmt)).scalar() or 0)

    async def count_pending_auditors(self, tenant_id: int) -> int:
        async with self.session_factory() as session:
            stmt = (
                select(func.count(UserORM.user_id))
                .join(
                    UserRoleAssociation, UserRoleAssociation.user_id == UserORM.user_id
                )
                .join(RoleORM, RoleORM.role_id == UserRoleAssociation.role_id)
                .where(
                    UserORM.tenant_id == tenant_id,
                    UserORM.is_active.is_(False),
                    UserORM.branch_id.is_(None),
                    func.lower(RoleORM.name) == UserRole.AUDITOR.value,
                )
            )
            return int((await session.execute(stmt)).scalar() or 0)

    async def count_active_branch_operators(
        self, tenant_id: int, branch_id: int
    ) -> int:
        async with self.session_factory() as session:
            stmt = (
                select(func.count(UserORM.user_id))
                .join(
                    UserRoleAssociation, UserRoleAssociation.user_id == UserORM.user_id
                )
                .join(RoleORM, RoleORM.role_id == UserRoleAssociation.role_id)
                .where(
                    UserORM.tenant_id == tenant_id,
                    UserORM.branch_id == branch_id,
                    UserORM.is_active.is_(True),
                    func.lower(RoleORM.name).in_(
                        [UserRole.SUPERVISOR.value, UserRole.AUDITOR.value]
                    ),
                )
            )
            return int((await session.execute(stmt)).scalar() or 0)

    async def get_default_tenant_id(self) -> Optional[int]:
        async with self.session_factory() as session:
            rows = (
                (await session.execute(select(EnterpriseORM.tenant_id).limit(2)))
                .scalars()
                .all()
            )
            if len(rows) == 1:
                return int(rows[0])
            return None

    async def enterprise_exists(self, tenant_id: int) -> bool:
        async with self.session_factory() as session:
            stmt = select(EnterpriseORM.tenant_id).where(
                EnterpriseORM.tenant_id == tenant_id
            )
            return (await session.execute(stmt)).scalar_one_or_none() is not None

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
        async with self.session_factory() as session:
            if role == UserRole.ADMINISTRADOR_SISTEMA:
                await self._assert_sysadmin_singleton_locked(session, tenant_id)

            role_stmt = select(RoleORM).where(
                func.lower(RoleORM.name) == role.value.lower()
            )
            role_orm = (await session.execute(role_stmt)).scalar_one_or_none()
            if not role_orm:
                raise EntityNotFoundException(f"Role '{role.value}' not found")

            normalized_email = email.strip().lower() if email else None
            resolved_username = (
                username.strip().lower()
                if username
                else (normalized_email.split("@", 1)[0] if normalized_email else "")
            )

            user_orm = UserORM(
                tenant_id=tenant_id,
                username=resolved_username,
                first_name=first_name.strip() if first_name else None,
                last_name=last_name.strip() if last_name else None,
                email=normalized_email,
                password_hash=password_hash,
                branch_id=branch_id,
                is_active=is_active,
                roles=[role_orm],
            )
            session.add(user_orm)
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise ConflictException("Username already exists") from exc

            await session.refresh(user_orm, attribute_names=["roles"])
            return self._to_domain(user_orm)
