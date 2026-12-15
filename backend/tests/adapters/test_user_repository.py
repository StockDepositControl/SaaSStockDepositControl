from unittest.mock import AsyncMock, MagicMock

import pytest
from backend.adapters.repositories.user_repository import SQLAlchemyUserRepository
from backend.app.users.models import UserRole


@pytest.mark.asyncio
async def test_get_by_email_found():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_role = MagicMock()
    mock_role.name = "administrador"

    mock_usuario = MagicMock()
    mock_usuario.user_id = 1
    mock_usuario.tenant_id = 1
    mock_usuario.username = "test"
    mock_usuario.first_name = "Test"
    mock_usuario.last_name = "User"
    mock_usuario.email = "test@globalmedica.com"
    mock_usuario.roles = [mock_role]
    mock_usuario.branch_id = 1
    mock_usuario.is_active = True

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_usuario
    mock_session.execute.return_value = mock_result

    repo = SQLAlchemyUserRepository(mock_session_factory)
    user = await repo.get_by_email(email="test@globalmedica.com")

    assert user is not None
    assert user.user_id == 1
    assert user.email == "test@globalmedica.com"
    assert user.roles == [UserRole.ADMINISTRADOR]
    assert user.tenant_id == 1


@pytest.mark.asyncio
async def test_get_by_email_not_found():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = mock_result

    repo = SQLAlchemyUserRepository(mock_session_factory)
    user = await repo.get_by_email(email="nonexistent@globalmedica.com")

    assert user is None


@pytest.mark.asyncio
async def test_get_password_hash():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = "$2b$12$hashedpasswordstring"
    mock_session.execute.return_value = mock_result

    repo = SQLAlchemyUserRepository(mock_session_factory)
    hash_val = await repo.get_password_hash(email="test@globalmedica.com")

    assert hash_val == "$2b$12$hashedpasswordstring"


@pytest.mark.asyncio
async def test_get_by_id():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_role = MagicMock()
    mock_role.name = "auditor"

    mock_usuario = MagicMock()
    mock_usuario.user_id = 5
    mock_usuario.tenant_id = 1
    mock_usuario.username = "auditor"
    mock_usuario.first_name = "Auditor"
    mock_usuario.last_name = "User"
    mock_usuario.email = "auditor@globalmedica.com"
    mock_usuario.roles = [mock_role]
    mock_usuario.branch_id = 2
    mock_usuario.is_active = True

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_usuario
    mock_session.execute.return_value = mock_result

    repo = SQLAlchemyUserRepository(mock_session_factory)
    user = await repo.get_by_id(tenant_id=1, user_id=5)

    assert user is not None
    assert user.user_id == 5
    assert user.roles == [UserRole.AUDITOR]


@pytest.mark.asyncio
async def test_list_by_tenant():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_role = MagicMock()
    mock_role.name = "administrador"

    mock_user_1 = MagicMock(
        user_id=1,
        tenant_id=1,
        username="user1",
        first_name="A",
        last_name="B",
        email="a@b.com",
        roles=[mock_role],
        branch_id=1,
        is_active=True,
    )
    mock_user_2 = MagicMock(
        user_id=2,
        tenant_id=1,
        username="user2",
        first_name="C",
        last_name="D",
        email="c@d.com",
        roles=[],
        branch_id=1,
        is_active=False,
    )

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_user_1, mock_user_2]
    mock_session.execute.return_value = mock_result

    repo = SQLAlchemyUserRepository(mock_session_factory)
    users = await repo.list_by_tenant(tenant_id=1, include_inactive=True)

    assert len(users) == 2
    assert users[0].user_id == 1
    assert users[1].user_id == 2


@pytest.mark.asyncio
async def test_update_status():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_usuario = MagicMock(
        user_id=1,
        tenant_id=1,
        username="user1",
        first_name="A",
        last_name="B",
        email="a@b.com",
        roles=[],
        branch_id=1,
        is_active=True,
    )
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_usuario
    mock_session.execute.return_value = mock_result

    repo = SQLAlchemyUserRepository(mock_session_factory)
    updated = await repo.update_status(tenant_id=1, user_id=1, is_active=False)

    assert updated.is_active is False
    mock_session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_roles():
    mock_session = AsyncMock()
    mock_session_factory = MagicMock(return_value=mock_session)
    mock_session.__aenter__.return_value = mock_session

    mock_usuario = MagicMock(
        user_id=1,
        tenant_id=1,
        username="user1",
        first_name="A",
        last_name="B",
        email="a@b.com",
        roles=[],
        branch_id=1,
        is_active=True,
    )
    mock_new_role = MagicMock()
    mock_new_role.name = "supervisor"

    user_result = MagicMock()
    user_result.scalar_one_or_none.return_value = mock_usuario

    roles_result = MagicMock()
    roles_result.scalars.return_value.all.return_value = [mock_new_role]

    mock_session.execute.side_effect = [user_result, roles_result]

    repo = SQLAlchemyUserRepository(mock_session_factory)
    updated = await repo.update_roles(
        tenant_id=1, user_id=1, roles=[UserRole.SUPERVISOR]
    )

    assert updated.roles == [UserRole.SUPERVISOR]
    mock_session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_repository_username_queries_singleton_lock_branch_and_credentials():
    from backend.adapters.repositories.models.users import (
        BaseUsers,
        Branch,
        Enterprise,
        Role,
    )
    from backend.app.exceptions import ConflictException
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(BaseUsers.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)

    async with sf() as session:
        session.add(Enterprise(tenant_id=1, description="T1"))
        session.add(Branch(id_branch=1, tenant_id=1, description="Suc 1"))
        session.add(Branch(id_branch=2, tenant_id=1, description="Suc 2"))
        session.add_all(
            [
                Role(name="administrador_sistema", description="SysAdmin"),
                Role(name="administrador", description="Admin"),
                Role(name="supervisor", description="Supervisor"),
                Role(name="auditor", description="Auditor"),
            ]
        )
        await session.commit()

    repo = SQLAlchemyUserRepository(sf)
    assert await repo.get_default_tenant_id() == 1
    assert await repo.enterprise_exists(1) is True
    assert await repo.enterprise_exists(999) is False

    # Create sole sysadmin
    sysadmin = await repo.create_user(
        tenant_id=1,
        username="sysadmin",
        password_hash="hash_sys",
        role=UserRole.ADMINISTRADOR_SISTEMA,
        branch_id=1,
        is_active=True,
    )
    assert sysadmin.username == "sysadmin"
    assert sysadmin.roles == [UserRole.ADMINISTRADOR_SISTEMA]
    assert sysadmin.email is None

    # Creating a second sysadmin in the same tenant must raise ConflictException
    with pytest.raises(ConflictException):
        await repo.create_user(
            tenant_id=1,
            username="sysadmin2",
            password_hash="hash_sys2",
            role=UserRole.ADMINISTRADOR_SISTEMA,
            branch_id=1,
            is_active=True,
        )

    # Create inactive self-registered auditor without branch
    auditor = await repo.create_user(
        tenant_id=1,
        username="jdoe",
        password_hash="hash_aud",
        role=UserRole.AUDITOR,
        branch_id=None,
        is_active=False,
    )
    assert auditor.is_active is False
    assert auditor.branch_id is None
    assert await repo.count_pending_auditors(1) == 1
    assert await repo.get_by_username("jdoe", include_inactive=False) is None
    found_inactive = await repo.get_by_username("jdoe", include_inactive=True)
    assert found_inactive is not None and found_inactive.user_id == auditor.user_id
    assert await repo.get_password_hash_by_username("jdoe") == "hash_aud"
    assert await repo.exists_by_username_globally("JDOE") is True
    assert (
        await repo.exists_by_username_globally("jdoe", exclude_user_id=auditor.user_id)
        is False
    )

    # Promoting auditor to sysadmin must fail with ConflictException
    with pytest.raises(ConflictException):
        await repo.update_roles(
            tenant_id=1,
            user_id=auditor.user_id,
            roles=[UserRole.ADMINISTRADOR_SISTEMA],
        )

    # Reassigning sysadmin to self is a no-op
    same = await repo.update_roles(
        tenant_id=1,
        user_id=sysadmin.user_id,
        roles=[UserRole.ADMINISTRADOR_SISTEMA],
    )
    assert same.roles == [UserRole.ADMINISTRADOR_SISTEMA]

    # Assign branch and activate auditor, verify active operator count
    with_branch = await repo.update_branch(
        tenant_id=1, user_id=auditor.user_id, branch_id=2
    )
    assert with_branch.branch_id == 2
    await repo.update_status(tenant_id=1, user_id=auditor.user_id, is_active=True)
    assert await repo.count_active_branch_operators(1, 2) == 1
    assert await repo.count_active_branch_operators(1, 1) == 0

    # Update credentials
    updated_creds = await repo.update_credentials(
        tenant_id=1,
        user_id=auditor.user_id,
        username="jdoe_new",
        password_hash="hash_new",
    )
    assert updated_creds.username == "jdoe_new"
    assert await repo.get_password_hash_by_id(1, auditor.user_id) == "hash_new"

    await engine.dispose()
