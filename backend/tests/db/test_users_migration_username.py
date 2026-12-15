import importlib

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from backend.adapters.repositories.models.users import (
    BaseUsers,
    Enterprise,
    User,
)
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def _build_pre_migration_schema(conn: sa.Connection) -> None:
    """Create db_users tables matching revision c3d4e5f6a7b8."""
    conn.execute(
        sa.text(
            """
            CREATE TABLE enterprises (
                tenant_id INTEGER NOT NULL PRIMARY KEY,
                description VARCHAR(255) NOT NULL
            )
            """
        )
    )
    conn.execute(
        sa.text(
            """
            CREATE TABLE branches (
                id_branch INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                tenant_id INTEGER NOT NULL
                    REFERENCES enterprises(tenant_id) ON DELETE CASCADE,
                description VARCHAR(255) NOT NULL
            )
            """
        )
    )
    conn.execute(
        sa.text(
            """
            CREATE TABLE roles (
                role_id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                name VARCHAR(50) NOT NULL UNIQUE,
                description VARCHAR(500)
            )
            """
        )
    )
    conn.execute(
        sa.text(
            """
            CREATE TABLE users (
                user_id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                tenant_id INTEGER NOT NULL
                    REFERENCES enterprises(tenant_id) ON DELETE CASCADE,
                first_name VARCHAR(100) NOT NULL,
                last_name VARCHAR(100) NOT NULL,
                email VARCHAR(255) NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                branch_id INTEGER REFERENCES branches(id_branch) ON DELETE SET NULL,
                is_active BOOLEAN NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    conn.execute(
        sa.text(
            "CREATE UNIQUE INDEX idx_users_tenant_email ON users (tenant_id, email)"
        )
    )
    conn.execute(
        sa.text(
            """
            CREATE TABLE user_roles (
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                role_id INTEGER NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
                PRIMARY KEY (user_id, role_id)
            )
            """
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO enterprises (tenant_id, description) "
            "VALUES (1, 'T1'), (2, 'T2')"
        )
    )
    conn.execute(
        sa.text(
            """
            INSERT INTO roles (name, description) VALUES
                ('administrador', 'Admin'),
                ('supervisor', 'Supervisor'),
                ('auditor', 'Auditor')
            """
        )
    )


def test_migration_upgrade_backfill_determinism_and_stdout_report(capsys):
    mod = importlib.import_module(
        "backend.migrations.versions_users.d4e5f6a7b8c9_add_username_and_sysadmin_role"
    )
    assert mod.down_revision == "c3d4e5f6a7b8"

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        _build_pre_migration_schema(conn)
        long_local = "a" * 70
        conn.execute(
            sa.text(
                """
                INSERT INTO users (
                    user_id, tenant_id, first_name, last_name, email,
                    password_hash, is_active
                )
                VALUES
                    (1, 1, 'Admin', 'A', 'Admin@a.com', 'h1', 1),
                    (2, 2, 'Admin', 'B', 'admin@b.com', 'h2', 1),
                    (3, 1, 'John', 'Plus', 'j++1@x.com', 'h3', 1),
                    (4, 1, 'Short', 'Name', 'a@x.com', 'h4', 1),
                    (5, 1, 'Long', 'Local', :long_email, 'h5', 1),
                    (6, 2, 'Long', 'Local2', :long_email2, 'h6', 1)
                """
            ),
            {
                "long_email": f"{long_local}@one.com",
                "long_email2": f"{long_local}@two.com",
            },
        )

        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mod.upgrade()

        out = capsys.readouterr().out
        assert "user_id" in out and "username" in out

        roles = {
            r[0] for r in conn.execute(sa.text("SELECT name FROM roles")).fetchall()
        }
        assert "administrador_sistema" in roles

        rows = conn.execute(
            sa.text("SELECT user_id, username FROM users ORDER BY user_id ASC")
        ).fetchall()
        mapping = dict(rows)
        assert mapping[1] == "admin"
        assert mapping[2] == "admin_2"
        assert mapping[3] == "j__1"
        assert len(mapping[4]) >= 3 and mapping[4].startswith("a_")
        assert len(mapping[5]) == 64
        assert len(mapping[6]) <= 64 and mapping[6] != mapping[5]
        assert len(set(mapping.values())) == len(mapping)

        # Idempotent re-run must not fail
        with Operations.context(ctx):
            mod.upgrade()

        # Verify nullable email/first_name/last_name work post-upgrade
        conn.execute(
            sa.text(
                """
                INSERT INTO users (
                    tenant_id, username, first_name, last_name, email,
                    password_hash, is_active
                )
                VALUES (1, 'selfreg_user', NULL, NULL, NULL, 'h7', 0)
                """
            )
        )

        # Downgrade must refuse when NULL email/first_name/last_name exists
        with pytest.raises(RuntimeError, match="NULL"):
            with Operations.context(ctx):
                mod.downgrade()

    engine.dispose()


def test_migration_downgrade_succeeds_without_nulls_and_preserves_roles():
    mod = importlib.import_module(
        "backend.migrations.versions_users.d4e5f6a7b8c9_add_username_and_sysadmin_role"
    )
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        _build_pre_migration_schema(conn)
        conn.execute(
            sa.text(
                """
                INSERT INTO users (
                    user_id, tenant_id, first_name, last_name, email,
                    password_hash, is_active
                )
                VALUES (1, 1, 'Admin', 'A', 'admin@a.com', 'h1', 1)
                """
            )
        )
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mod.upgrade()
        with Operations.context(ctx):
            mod.downgrade()

        cols = {c["name"] for c in inspect(conn).get_columns("users")}
        assert "username" not in cols
        roles = {
            r[0] for r in conn.execute(sa.text("SELECT name FROM roles")).fetchall()
        }
        assert "administrador_sistema" in roles

    engine.dispose()


def test_user_orm_username_unique_and_optional_profile_fields():
    engine = create_engine("sqlite:///:memory:")
    BaseUsers.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Enterprise(tenant_id=1, description="T1"))
        session.commit()

        u1 = User(
            tenant_id=1,
            username="jdoe",
            password_hash="hashed",
            is_active=False,
        )
        session.add(u1)
        session.commit()
        assert u1.email is None
        assert u1.first_name is None
        assert u1.last_name is None

        u2 = User(
            tenant_id=1,
            username="jdoe",
            password_hash="hashed2",
            is_active=False,
        )
        session.add(u2)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    engine.dispose()
