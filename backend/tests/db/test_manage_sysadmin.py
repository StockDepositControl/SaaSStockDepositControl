import pytest
import pytest_asyncio
from backend.adapters.repositories.models.users import (
    BaseUsers,
    Branch,
    Enterprise,
    Role,
    User,
)
from backend.adapters.security.password_hasher import BcryptPasswordHasher
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload


@pytest_asyncio.fixture
async def upgraded_users_db():
    """Simulates an upgraded DB with only an existing administrador user."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(BaseUsers.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)

    async with sf() as session:
        session.add(Enterprise(tenant_id=1, description="Farmacia Central"))
        session.add(Branch(id_branch=1, tenant_id=1, description="Sucursal 1"))
        r_sys = Role(name="administrador_sistema", description="SysAdmin")
        r_adm = Role(name="administrador", description="Admin")
        r_sup = Role(name="supervisor", description="Supervisor")
        r_aud = Role(name="auditor", description="Auditor")
        session.add_all([r_sys, r_adm, r_sup, r_aud])
        await session.flush()

        existing_admin = User(
            tenant_id=1,
            username="admin",
            first_name="Admin",
            last_name="Legacy",
            email="admin@farmacia.com",
            password_hash=BcryptPasswordHasher().hash("LegacyPass123"),
            branch_id=1,
            is_active=True,
            roles=[r_adm],
        )
        session.add(existing_admin)
        await session.commit()

    yield sf
    await engine.dispose()


@pytest.mark.asyncio
async def test_manage_sysadmin_create_idempotent_and_transfer(upgraded_users_db):
    from backend.scripts.manage_sysadmin import SysAdminConfig, run_manage_sysadmin

    # 1. Provision initial sysadmin on upgraded DB with only an administrador
    create_cfg = SysAdminConfig(
        tenant_id=1,
        create_username="sysadmin",
        password="SuperSecurePassword1",
        branch_id=1,
    )
    assert await run_manage_sysadmin(create_cfg, session_factory=upgraded_users_db) == 0
    # Idempotent rerun changes nothing and returns 0
    assert await run_manage_sysadmin(create_cfg, session_factory=upgraded_users_db) == 0

    async with upgraded_users_db() as session:
        users = (
            (await session.execute(select(User).options(selectinload(User.roles))))
            .scalars()
            .all()
        )
        sysadmins = [
            u for u in users if any(r.name == "administrador_sistema" for r in u.roles)
        ]
        assert len(sysadmins) == 1
        assert sysadmins[0].username == "sysadmin"
        assert sysadmins[0].is_active is True

    # 2. Promoting another user without --transfer-demote-to MUST fail with exit 2
    promote_no_transfer = SysAdminConfig(tenant_id=1, promote_username="admin")
    assert (
        await run_manage_sysadmin(
            promote_no_transfer, session_factory=upgraded_users_db
        )
        == 2
    )

    # 3. Promoting with --transfer-demote-to administrador atomically transfers role
    transfer_cfg = SysAdminConfig(
        tenant_id=1,
        promote_username="admin",
        transfer_demote_to="administrador",
    )
    assert (
        await run_manage_sysadmin(transfer_cfg, session_factory=upgraded_users_db) == 0
    )

    async with upgraded_users_db() as session:
        users = (
            (await session.execute(select(User).options(selectinload(User.roles))))
            .scalars()
            .all()
        )
        by_name = {u.username: [r.name for r in u.roles] for u in users}
        assert by_name["admin"] == ["administrador_sistema"]
        assert by_name["sysadmin"] == ["administrador"]


def test_manage_sysadmin_cli_validation_errors(monkeypatch):
    from backend.scripts.manage_sysadmin import main

    # Missing env var -> exit 2
    monkeypatch.delenv("SYSADMIN_PW", raising=False)
    assert (
        main(
            [
                "--tenant-id",
                "1",
                "--create-username",
                "sysadmin",
                "--password-env",
                "SYSADMIN_PW",
            ]
        )
        == 2
    )

    # Password > 72 UTF-8 bytes -> exit 2
    monkeypatch.setenv("SYSADMIN_PW", "中" * 25)
    assert (
        main(
            [
                "--tenant-id",
                "1",
                "--create-username",
                "sysadmin",
                "--password-env",
                "SYSADMIN_PW",
            ]
        )
        == 2
    )


@pytest.mark.asyncio
async def test_create_username_rejects_squatted_existing_non_sysadmin(
    upgraded_users_db,
):
    """Regression B1: --create-username must NEVER promote a pre-registered squatter."""
    from backend.scripts.manage_sysadmin import SysAdminConfig, run_manage_sysadmin

    async with upgraded_users_db() as session:
        aud_role = (
            await session.execute(select(Role).where(Role.name == "auditor"))
        ).scalar_one()
        session.add(
            User(
                tenant_id=1,
                username="sysadmin",
                password_hash=BcryptPasswordHasher().hash("AttackerPass123"),
                branch_id=None,
                is_active=False,
                roles=[aud_role],
            )
        )
        await session.commit()

    cfg = SysAdminConfig(
        tenant_id=1,
        create_username="sysadmin",
        password="OperatorPass123",
        branch_id=1,
    )
    assert await run_manage_sysadmin(cfg, session_factory=upgraded_users_db) == 4

    async with upgraded_users_db() as session:
        squatter = (
            await session.execute(
                select(User)
                .options(selectinload(User.roles))
                .where(User.username == "sysadmin")
            )
        ).scalar_one()
        assert squatter.is_active is False
        assert [r.name for r in squatter.roles] == ["auditor"]

    # Nonexistent tenant / nonexistent promote target -> exit 4
    assert (
        await run_manage_sysadmin(
            SysAdminConfig(
                tenant_id=999, create_username="fresh_sys", password="OperatorPass123"
            ),
            session_factory=upgraded_users_db,
        )
        == 4
    )
    assert (
        await run_manage_sysadmin(
            SysAdminConfig(tenant_id=1, promote_username="ghost_user"),
            session_factory=upgraded_users_db,
        )
        == 4
    )
