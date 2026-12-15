"""Idempotent operator CLI to provision or transfer the sole administrador_sistema.

Exit codes:
  0 - Success (including idempotent no-op)
  2 - Invalid CLI arguments, weak/>72-byte password, or missing --transfer-demote-to
  3 - Database operational error
  4 - Tenant, branch, or user not found / cross-tenant ownership conflict
"""

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from typing import Optional, Sequence

from backend.adapters.database.connection import get_users_session_factory
from backend.adapters.repositories.models.users import (
    Branch,
    Enterprise,
    Role,
    User,
)
from backend.adapters.security.password_hasher import BcryptPasswordHasher
from backend.app.users.models import (
    UserRole,
    normalize_username,
    validate_bcrypt_password,
)
from dotenv import load_dotenv
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

ALLOWED_DEMOTE_ROLES = {
    UserRole.ADMINISTRADOR.value,
    UserRole.SUPERVISOR.value,
    UserRole.AUDITOR.value,
}


@dataclass(frozen=True)
class SysAdminConfig:
    tenant_id: int
    create_username: Optional[str] = None
    promote_username: Optional[str] = None
    password: Optional[str] = None
    branch_id: Optional[int] = None
    transfer_demote_to: Optional[str] = None


async def run_manage_sysadmin(
    cfg: SysAdminConfig,
    *,
    session_factory: Optional[async_sessionmaker] = None,
) -> int:
    if bool(cfg.create_username) == bool(cfg.promote_username):
        print(
            "ERROR: Specify exactly one of --create-username or --promote-username.",
            file=sys.stderr,
        )
        return 2

    if cfg.transfer_demote_to and cfg.transfer_demote_to not in ALLOWED_DEMOTE_ROLES:
        print(
            f"ERROR: --transfer-demote-to must be one of "
            f"{sorted(ALLOWED_DEMOTE_ROLES)}.",
            file=sys.stderr,
        )
        return 2

    try:
        target_username = normalize_username(
            cfg.create_username or cfg.promote_username or ""
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if cfg.create_username:
        try:
            validate_bcrypt_password(cfg.password or "")
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    users_sf = session_factory or get_users_session_factory()

    try:
        async with users_sf() as session:
            # Lock tenant enterprise row FOR UPDATE for atomic singleton transfer
            ent = (
                await session.execute(
                    select(Enterprise)
                    .where(Enterprise.tenant_id == cfg.tenant_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if ent is None:
                print(
                    f"ERROR: tenant_id={cfg.tenant_id} not found.",
                    file=sys.stderr,
                )
                return 4

            if cfg.branch_id is not None:
                branch = (
                    await session.execute(
                        select(Branch).where(
                            Branch.id_branch == cfg.branch_id,
                            Branch.tenant_id == cfg.tenant_id,
                        )
                    )
                ).scalar_one_or_none()
                if branch is None:
                    print(
                        f"ERROR: branch_id={cfg.branch_id} not found in "
                        f"tenant_id={cfg.tenant_id}.",
                        file=sys.stderr,
                    )
                    return 4

            # Ensure administrador_sistema role exists
            sys_role = (
                await session.execute(
                    select(Role).where(
                        func.lower(Role.name) == UserRole.ADMINISTRADOR_SISTEMA.value
                    )
                )
            ).scalar_one_or_none()
            if sys_role is None:
                sys_role = Role(
                    name=UserRole.ADMINISTRADOR_SISTEMA.value,
                    description=(
                        "System administrator managing users, roles, and branches"
                    ),
                )
                session.add(sys_role)
                await session.flush()

            tenant_users = (
                (
                    await session.execute(
                        select(User)
                        .options(selectinload(User.roles))
                        .where(User.tenant_id == cfg.tenant_id)
                    )
                )
                .scalars()
                .all()
            )
            current_sysadmins = [
                u
                for u in tenant_users
                if any(
                    r.name.lower() == UserRole.ADMINISTRADOR_SISTEMA.value
                    for r in u.roles
                )
            ]

            existing_global = (
                await session.execute(
                    select(User)
                    .options(selectinload(User.roles))
                    .where(func.lower(User.username) == target_username)
                )
            ).scalar_one_or_none()

            if existing_global and existing_global.tenant_id != cfg.tenant_id:
                print(
                    f"ERROR: username '{target_username}' belongs to another tenant.",
                    file=sys.stderr,
                )
                return 4

            # Idempotent check: target is already the sole active sysadmin
            if (
                existing_global is not None
                and len(current_sysadmins) == 1
                and current_sysadmins[0].user_id == existing_global.user_id
            ):
                if not existing_global.is_active:
                    existing_global.is_active = True
                    await session.commit()
                print(
                    f"SysAdmin OK (unchanged): tenant_id={cfg.tenant_id}, "
                    f"username={target_username}"
                )
                return 0

            other_sysadmins = [
                u
                for u in current_sysadmins
                if existing_global is None or u.user_id != existing_global.user_id
            ]
            if other_sysadmins:
                if not cfg.transfer_demote_to:
                    holders = ", ".join(u.username for u in other_sysadmins)
                    print(
                        f"ERROR: tenant_id={cfg.tenant_id} already has "
                        f"administrador_sistema ({holders}). Pass "
                        f"--transfer-demote-to to transfer.",
                        file=sys.stderr,
                    )
                    return 2

                demote_role = (
                    await session.execute(
                        select(Role).where(
                            func.lower(Role.name) == cfg.transfer_demote_to
                        )
                    )
                ).scalar_one_or_none()
                if demote_role is None:
                    print(
                        f"ERROR: Role '{cfg.transfer_demote_to}' not found.",
                        file=sys.stderr,
                    )
                    return 4

                for holder in other_sysadmins:
                    if (
                        cfg.transfer_demote_to
                        in {UserRole.SUPERVISOR.value, UserRole.AUDITOR.value}
                        and holder.branch_id is None
                    ):
                        print(
                            f"ERROR: Cannot demote '{holder.username}' to "
                            f"'{cfg.transfer_demote_to}' without a branch_id.",
                            file=sys.stderr,
                        )
                        return 2
                    holder.roles = [demote_role]

            if cfg.promote_username:
                if existing_global is None:
                    print(
                        f"ERROR: username '{target_username}' not found in "
                        f"tenant_id={cfg.tenant_id}.",
                        file=sys.stderr,
                    )
                    return 4
                existing_global.roles = [sys_role]
                existing_global.is_active = True
                action = "promoted"
            else:
                if existing_global is not None:
                    print(
                        f"ERROR: username '{target_username}' already exists and is "
                        "not the tenant's administrador_sistema. Refusing to "
                        "promote via --create-username; use --promote-username "
                        "explicitly.",
                        file=sys.stderr,
                    )
                    return 4
                hashed = BcryptPasswordHasher().hash(cfg.password or "")
                new_user = User(
                    tenant_id=cfg.tenant_id,
                    username=target_username,
                    password_hash=hashed,
                    branch_id=cfg.branch_id,
                    is_active=True,
                    roles=[sys_role],
                )
                session.add(new_user)
                action = "created"

            await session.commit()
    except (OperationalError, SQLAlchemyError) as exc:
        print(f"ERROR: Database operation failed: {exc}", file=sys.stderr)
        return 3

    print(
        f"SysAdmin OK ({action}): tenant_id={cfg.tenant_id}, username={target_username}"
    )
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Provision or transfer the sole administrador_sistema for a tenant"
    )
    parser.add_argument("--tenant-id", type=int, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--create-username", type=str)
    group.add_argument("--promote-username", type=str)
    parser.add_argument(
        "--password-env",
        type=str,
        default="SYSADMIN_PASSWORD",
        help="Env var holding password when using --create-username",
    )
    parser.add_argument("--branch-id", type=int, default=None)
    parser.add_argument(
        "--transfer-demote-to",
        type=str,
        choices=sorted(ALLOWED_DEMOTE_ROLES),
        default=None,
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    load_dotenv()
    try:
        args = parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.tenant_id < 1:
        print("ERROR: --tenant-id must be >= 1.", file=sys.stderr)
        return 2

    password: Optional[str] = None
    if args.create_username:
        password = os.getenv(args.password_env, "")
        try:
            validate_bcrypt_password(password)
        except ValueError as exc:
            print(f"ERROR: {args.password_env}: {exc}", file=sys.stderr)
            return 2

    cfg = SysAdminConfig(
        tenant_id=args.tenant_id,
        create_username=args.create_username,
        promote_username=args.promote_username,
        password=password,
        branch_id=args.branch_id,
        transfer_demote_to=args.transfer_demote_to,
    )
    return asyncio.run(run_manage_sysadmin(cfg))


if __name__ == "__main__":
    raise SystemExit(main())
