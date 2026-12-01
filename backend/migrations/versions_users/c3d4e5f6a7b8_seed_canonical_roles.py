"""seed canonical roles

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-01 10:25:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CANONICAL_ROLES = [
    ("administrador", "Organization administrator with full management and reports"),
    ("supervisor", "Branch supervisor managing field audits and discrepancies"),
    ("auditor", "Warehouse floor auditor performing physical stock counts"),
]


def upgrade() -> None:
    """Idempotently seed the 3 canonical RBAC roles in db_users.roles."""
    conn = op.get_bind()
    for name, description in CANONICAL_ROLES:
        exists = conn.execute(
            sa.text("SELECT 1 FROM roles WHERE name = :name"), {"name": name}
        ).fetchone()
        if not exists:
            conn.execute(
                sa.text(
                    "INSERT INTO roles (name, description) VALUES (:name, :description)"
                ),
                {"name": name, "description": description},
            )


def downgrade() -> None:
    """Safe no-op downgrade.

    Deleting canonical roles would cascade-delete user_roles assignments in
    production (ON DELETE CASCADE), violating non-destructive rollback rules.
    """
    return None
