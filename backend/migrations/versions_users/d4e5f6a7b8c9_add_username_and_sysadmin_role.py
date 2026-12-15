"""add username, nullable profile fields, and administrador_sistema role

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-15 12:30:00.000000

"""

import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SYSADMIN_ROLE = (
    "administrador_sistema",
    "System administrator managing users, roles, and branch assignments",
)
_SANITIZE_RE = re.compile(r"[^a-z0-9._-]+")
MAX_USERNAME_LEN = 64


def derive_username(email: Union[str, None], user_id: int, taken: set[str]) -> str:
    """Deterministically derive a unique lowercase username from email local-part."""
    raw = (email or "").strip()
    local_part = raw.split("@", 1)[0] if "@" in raw else raw
    sanitized = _SANITIZE_RE.sub("_", local_part.lower()).strip()

    if not sanitized:
        base = f"user_{user_id}"
    elif len(sanitized) < 3:
        base = f"{sanitized}_{user_id}"
        while len(base) < 3:
            base += "0"
    else:
        base = sanitized[:MAX_USERNAME_LEN]

    candidate = base
    if candidate in taken:
        suffix = f"_{user_id}"
        candidate = f"{base[: MAX_USERNAME_LEN - len(suffix)]}{suffix}"

    counter = 1
    while candidate in taken:
        suffix = f"_{user_id}_{counter}"
        candidate = f"{base[: MAX_USERNAME_LEN - len(suffix)]}{suffix}"
        counter += 1

    taken.add(candidate)
    return candidate


def upgrade() -> None:
    """Seed administrador_sistema role, backfill unique usernames, and relax profile fields."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # 1. Idempotently seed the 4th canonical role
    role_exists = conn.execute(
        sa.text("SELECT 1 FROM roles WHERE name = :name"),
        {"name": SYSADMIN_ROLE[0]},
    ).fetchone()
    if not role_exists:
        conn.execute(
            sa.text(
                "INSERT INTO roles (name, description) VALUES (:name, :description)"
            ),
            {"name": SYSADMIN_ROLE[0], "description": SYSADMIN_ROLE[1]},
        )

    # 2. Add nullable username column if not already present (re-runnable)
    existing_cols = {c["name"]: c for c in inspector.get_columns("users")}
    if "username" not in existing_cols:
        op.add_column(
            "users",
            sa.Column("username", sa.String(length=64), nullable=True),
        )

    # 3. Backfill any missing usernames deterministically ordered by user_id ASC
    rows = conn.execute(
        sa.text("SELECT user_id, email, username FROM users ORDER BY user_id ASC")
    ).fetchall()
    taken: set[str] = {
        str(row[2]).lower() for row in rows if row[2] is not None and str(row[2]).strip()
    }
    migrated: list[tuple[int, Union[str, None], str]] = []
    for user_id, email, current_username in rows:
        if current_username is not None and str(current_username).strip():
            continue
        new_username = derive_username(email, int(user_id), taken)
        conn.execute(
            sa.text("UPDATE users SET username = :username WHERE user_id = :uid"),
            {"username": new_username, "uid": user_id},
        )
        migrated.append((int(user_id), email, new_username))

    if migrated:
        print("Migrated user_id | email | username:")
        for uid, email, uname in migrated:
            print(f"  {uid} | {email or ''} | {uname}")

    # 4. Enforce NOT NULL on username and make first_name/last_name/email nullable
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "username",
            existing_type=sa.String(length=64),
            nullable=False,
        )
        batch_op.alter_column(
            "first_name",
            existing_type=sa.String(length=100),
            nullable=True,
        )
        batch_op.alter_column(
            "last_name",
            existing_type=sa.String(length=100),
            nullable=True,
        )
        batch_op.alter_column(
            "email",
            existing_type=sa.String(length=255),
            nullable=True,
        )

    # 5. Create unique index on username if not already present
    existing_indexes = {idx["name"] for idx in sa.inspect(conn).get_indexes("users")}
    if "idx_users_username" not in existing_indexes:
        op.create_index("idx_users_username", "users", ["username"], unique=True)


def downgrade() -> None:
    """Safely revert username column only when no NULL profile fields exist.

    Preserves seeded roles to avoid cascading deletes on user_roles.
    """
    conn = op.get_bind()
    null_count = conn.execute(
        sa.text(
            """
            SELECT COUNT(*) FROM users
            WHERE email IS NULL OR first_name IS NULL OR last_name IS NULL
            """
        )
    ).scalar()
    if null_count and int(null_count) > 0:
        raise RuntimeError(
            "Cannot downgrade: users exist with NULL email, first_name, or last_name. "
            "Backfill those columns or restore from pre-upgrade backup first."
        )

    existing_indexes = {idx["name"] for idx in sa.inspect(conn).get_indexes("users")}
    if "idx_users_username" in existing_indexes:
        op.drop_index("idx_users_username", table_name="users")

    existing_cols = {c["name"] for c in sa.inspect(conn).get_columns("users")}
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "email",
            existing_type=sa.String(length=255),
            nullable=False,
        )
        batch_op.alter_column(
            "last_name",
            existing_type=sa.String(length=100),
            nullable=False,
        )
        batch_op.alter_column(
            "first_name",
            existing_type=sa.String(length=100),
            nullable=False,
        )
        if "username" in existing_cols:
            batch_op.drop_column("username")
