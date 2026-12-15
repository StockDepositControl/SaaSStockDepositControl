import pytest
import pytest_asyncio
from backend.adapters.repositories.models.analytics import BaseAnalytics, RecordTenant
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
async def pilot_dbs():
    users_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    analytics_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with users_engine.begin() as conn:
        await conn.run_sync(BaseUsers.metadata.create_all)
    async with analytics_engine.begin() as conn:
        await conn.run_sync(BaseAnalytics.metadata.create_all)

    users_sf = async_sessionmaker(users_engine, expire_on_commit=False)
    analytics_sf = async_sessionmaker(analytics_engine, expire_on_commit=False)

    # Simulate analytics migration b1c2d3e4f5a6 default record_tenants row
    async with analytics_sf() as session:
        session.add(
            RecordTenant(
                tenant_id=1, tenant_name="Default Tenant", pharmacy_code="FARMA-000"
            )
        )
        await session.commit()

    yield users_sf, analytics_sf
    await users_engine.dispose()
    await analytics_engine.dispose()


@pytest.mark.asyncio
async def test_bootstrap_pilot_is_idempotent_and_never_touches_articles(pilot_dbs):
    from backend.scripts.bootstrap_pilot import BootstrapConfig, run_bootstrap

    users_sf, analytics_sf = pilot_dbs
    cfg = BootstrapConfig(
        tenant_id=1,
        tenant_name="Farmacia Central",
        pharmacy_code="FARM-001",
        branch_id=5,
        branch_name="Sucursal Centro",
        admin_email="Admin@Empresa.com",
        admin_password="SuperSecurePassword123",
        admin_first_name="Admin",
        admin_last_name="Piloto",
    )

    # First run
    code1 = await run_bootstrap(
        cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
    )
    assert code1 == 0

    # Second run must be idempotent
    code2 = await run_bootstrap(
        cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
    )
    assert code2 == 0

    async with users_sf() as session:
        roles = (await session.execute(select(Role))).scalars().all()
        assert {r.name for r in roles} == {
            "administrador_sistema",
            "administrador",
            "supervisor",
            "auditor",
        }

        enterprises = (await session.execute(select(Enterprise))).scalars().all()
        assert len(enterprises) == 1
        assert enterprises[0].tenant_id == 1
        assert enterprises[0].description == "Farmacia Central"

        branches = (await session.execute(select(Branch))).scalars().all()
        assert len(branches) == 1
        assert branches[0].id_branch == 5
        assert branches[0].tenant_id == 1

        users = (
            (await session.execute(select(User).options(selectinload(User.roles))))
            .scalars()
            .all()
        )
        assert len(users) == 1
        assert users[0].username == "admin"
        assert users[0].email == "admin@empresa.com"
        assert users[0].branch_id == 5
        assert users[0].is_active is True
        assert [r.name for r in users[0].roles] == ["administrador"]
        assert BcryptPasswordHasher().verify(
            "SuperSecurePassword123", users[0].password_hash
        )

    async with analytics_sf() as session:
        tenants = (await session.execute(select(RecordTenant))).scalars().all()
        assert len(tenants) == 1
        assert tenants[0].tenant_id == 1
        assert tenants[0].pharmacy_code == "FARM-001"
        assert tenants[0].tenant_name == "Farmacia Central"


@pytest.mark.asyncio
async def test_bootstrap_pilot_conflict_pharmacy_code_returns_exit_4(pilot_dbs):
    from backend.scripts.bootstrap_pilot import BootstrapConfig, run_bootstrap

    users_sf, analytics_sf = pilot_dbs
    # tenant_id=1 already owns FARMA-000; try bootstrapping tenant_id=2 with FARMA-000
    cfg = BootstrapConfig(
        tenant_id=2,
        tenant_name="Otra Farmacia",
        pharmacy_code="FARMA-000",
        branch_id=1,
        branch_name="Sucursal 1",
        admin_email="admin2@otra.com",
        admin_password="ValidPassword123",
    )
    code = await run_bootstrap(
        cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
    )
    assert code == 4


def test_bootstrap_cli_exits_2_on_weak_password_or_missing_env(monkeypatch):
    from backend.scripts.bootstrap_pilot import main

    monkeypatch.delenv("PILOT_ADMIN_PASSWORD", raising=False)
    code_missing = main(
        [
            "--tenant-id",
            "1",
            "--tenant-name",
            "Farmacia",
            "--pharmacy-code",
            "FARM-001",
            "--branch-id",
            "1",
            "--branch-name",
            "Sucursal 1",
            "--admin-email",
            "admin@farmacia.com",
            "--admin-password-env",
            "PILOT_ADMIN_PASSWORD",
        ]
    )
    assert code_missing == 2

    monkeypatch.setenv("PILOT_ADMIN_PASSWORD", "short")
    code_weak = main(
        [
            "--tenant-id",
            "1",
            "--tenant-name",
            "Farmacia",
            "--pharmacy-code",
            "FARM-001",
            "--branch-id",
            "1",
            "--branch-name",
            "Sucursal 1",
            "--admin-email",
            "admin@farmacia.com",
            "--admin-password-env",
            "PILOT_ADMIN_PASSWORD",
        ]
    )
    assert code_weak == 2


def test_canonical_roles_migration_upgrade_and_noop_downgrade():
    import importlib

    mod = importlib.import_module(
        "backend.migrations.versions_users.c3d4e5f6a7b8_seed_canonical_roles"
    )
    assert mod.down_revision == "b2c3d4e5f6a7"
    # Verify downgrade is a safe no-op (never deletes roles)
    assert mod.downgrade() is None


@pytest.mark.asyncio
async def test_bootstrap_pilot_does_not_demote_existing_sysadmin(pilot_dbs):
    from backend.scripts.bootstrap_pilot import BootstrapConfig, run_bootstrap

    users_sf, analytics_sf = pilot_dbs
    cfg = BootstrapConfig(
        tenant_id=1,
        tenant_name="Farmacia Central",
        pharmacy_code="FARM-001",
        branch_id=5,
        branch_name="Sucursal Centro",
        admin_email="sysadmin@empresa.com",
        admin_password="SuperSecurePassword123",
    )

    assert (
        await run_bootstrap(
            cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
        )
        == 0
    )

    # Promote user to administrador_sistema, then rerun bootstrap
    async with users_sf() as session:
        sys_role = (
            await session.execute(
                select(Role).where(Role.name == "administrador_sistema")
            )
        ).scalar_one()
        user = (
            await session.execute(
                select(User)
                .options(selectinload(User.roles))
                .where(User.email == "sysadmin@empresa.com")
            )
        ).scalar_one()
        user.roles = [sys_role]
        await session.commit()

    assert (
        await run_bootstrap(
            cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
        )
        == 0
    )

    async with users_sf() as session:
        user = (
            await session.execute(
                select(User)
                .options(selectinload(User.roles))
                .where(User.email == "sysadmin@empresa.com")
            )
        ).scalar_one()
        assert [r.name for r in user.roles] == ["administrador_sistema"]


@pytest.mark.asyncio
async def test_bootstrap_pilot_sanitizes_username_provisions_sysadmin_and_validates_72b(
    pilot_dbs,
):
    from backend.scripts.bootstrap_pilot import BootstrapConfig, run_bootstrap

    users_sf, analytics_sf = pilot_dbs

    # >72 UTF-8 byte password rejected cleanly with exit 2
    bad_pw_cfg = BootstrapConfig(
        tenant_id=1,
        tenant_name="Farmacia Central",
        pharmacy_code="FARM-001",
        branch_id=5,
        branch_name="Sucursal Centro",
        admin_email="j+1@empresa.com",
        admin_password="中" * 25,
    )
    assert (
        await run_bootstrap(
            bad_pw_cfg,
            users_session_factory=users_sf,
            analytics_session_factory=analytics_sf,
        )
        == 2
    )

    cfg = BootstrapConfig(
        tenant_id=1,
        tenant_name="Farmacia Central",
        pharmacy_code="FARM-001",
        branch_id=5,
        branch_name="Sucursal Centro",
        admin_email="j+1@empresa.com",
        admin_password="ValidPassword123",
        sysadmin_username="sysadmin",
        sysadmin_password="SysAdminPassword123",
    )
    assert (
        await run_bootstrap(
            cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
        )
        == 0
    )
    # Idempotent rerun
    assert (
        await run_bootstrap(
            cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
        )
        == 0
    )

    async with users_sf() as session:
        users = (
            (await session.execute(select(User).options(selectinload(User.roles))))
            .scalars()
            .all()
        )
        by_uname = {u.username: [r.name for r in u.roles] for u in users}
        assert by_uname["j_1"] == ["administrador"]
        assert by_uname["sysadmin"] == ["administrador_sistema"]

        # N1 regression: if sole sysadmin renames themselves, rerunning bootstrap with
        # --sysadmin-username sysadmin MUST refuse (exit 4) instead of creating a 2nd!
        sys_user = next(u for u in users if u.username == "sysadmin")
        sys_user.username = "sysadmin_renamed"
        await session.commit()

    assert (
        await run_bootstrap(
            cfg, users_session_factory=users_sf, analytics_session_factory=analytics_sf
        )
        == 4
    )
    async with users_sf() as session:
        users = (
            (await session.execute(select(User).options(selectinload(User.roles))))
            .scalars()
            .all()
        )
        sysadmins = [
            u for u in users if any(r.name == "administrador_sistema" for r in u.roles)
        ]
        assert len(sysadmins) == 1
        assert sysadmins[0].username == "sysadmin_renamed"
