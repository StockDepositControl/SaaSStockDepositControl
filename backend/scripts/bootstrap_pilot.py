"""Idempotent production bootstrap CLI for a single-branch pilot.

Provisions db_users (canonical roles, Enterprise, Branch aligned with ERP
id_sucursal, initial active administrador user) and db_analytics (record_tenants).
Strictly NEVER connects to or mutates db_articles.

Exit codes:
  0 - Success (idempotent)
  2 - Invalid CLI arguments, missing password env var, or weak password (< 8 chars)
  3 - Database connection / operational failure
  4 - Conflicting tenant or pharmacy_code ownership
"""

import argparse
import asyncio
import os
import re
import sys
from dataclasses import dataclass
from typing import Optional, Sequence

from backend.adapters.database.connection import (
    get_analytics_session_factory,
    get_users_session_factory,
)
from backend.adapters.repositories.models.analytics import RecordTenant
from backend.adapters.repositories.models.users import (
    Branch,
    Enterprise,
    Role,
    User,
)
from backend.adapters.security.password_hasher import BcryptPasswordHasher
from backend.app.users.models import normalize_username, validate_bcrypt_password
from dotenv import load_dotenv
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

CANONICAL_ROLES = (
    ("administrador_sistema", "System administrator"),
    ("administrador", "Organization administrator"),
    ("supervisor", "Branch supervisor"),
    ("auditor", "Warehouse floor auditor"),
)
MIN_PASSWORD_LENGTH = 8
_USERNAME_SANITIZE_RE = re.compile(r"[^a-z0-9._-]")


def _derive_safe_username(email: str) -> str:
    local = email.strip().lower().split("@", 1)[0]
    cleaned = _USERNAME_SANITIZE_RE.sub("_", local)
    if not cleaned:
        cleaned = "admin"
    while len(cleaned) < 3:
        cleaned += "0"
    return cleaned[:64]


@dataclass(frozen=True)
class BootstrapConfig:
    tenant_id: int
    tenant_name: str
    pharmacy_code: str
    branch_id: int
    branch_name: str
    admin_email: str
    admin_password: str
    admin_first_name: str = "Administrador"
    admin_last_name: str = "Piloto"
    admin_username: Optional[str] = None
    sysadmin_username: Optional[str] = None
    sysadmin_password: Optional[str] = None


async def run_bootstrap(
    cfg: BootstrapConfig,
    users_session_factory: Optional[async_sessionmaker] = None,
    analytics_session_factory: Optional[async_sessionmaker] = None,
) -> int:
    normalized_email = cfg.admin_email.strip().lower()
    if "@" not in normalized_email:
        print("ERROR: Invalid admin email.", file=sys.stderr)
        return 2
    try:
        validate_bcrypt_password(cfg.admin_password)
        if cfg.admin_username is not None:
            normalize_username(cfg.admin_username)
        if cfg.sysadmin_username is not None:
            normalize_username(cfg.sysadmin_username)
            validate_bcrypt_password(cfg.sysadmin_password or "")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    users_sf = users_session_factory or get_users_session_factory()
    analytics_sf = analytics_session_factory or get_analytics_session_factory()

    try:
        # 1. Pre-check conflicts in BOTH DBs before committing any write
        async with analytics_sf() as a_check:
            existing_code = (
                await a_check.execute(
                    select(RecordTenant).where(
                        RecordTenant.pharmacy_code == cfg.pharmacy_code
                    )
                )
            ).scalar_one_or_none()
            if existing_code and existing_code.tenant_id != cfg.tenant_id:
                print(
                    f"ERROR: pharmacy_code '{cfg.pharmacy_code}' is already owned by "
                    f"tenant_id={existing_code.tenant_id}.",
                    file=sys.stderr,
                )
                return 4

        async with users_sf() as u_check:
            existing_branch = (
                await u_check.execute(
                    select(Branch).where(Branch.id_branch == cfg.branch_id)
                )
            ).scalar_one_or_none()
            if existing_branch and existing_branch.tenant_id != cfg.tenant_id:
                print(
                    f"ERROR: branch_id={cfg.branch_id} belongs to "
                    f"tenant_id={existing_branch.tenant_id}.",
                    file=sys.stderr,
                )
                return 4

            existing_email = (
                await u_check.execute(
                    select(User).where(User.email == normalized_email)
                )
            ).scalar_one_or_none()
            if existing_email and existing_email.tenant_id != cfg.tenant_id:
                print(
                    f"ERROR: email '{normalized_email}' belongs to "
                    f"tenant_id={existing_email.tenant_id}.",
                    file=sys.stderr,
                )
                return 4

            if cfg.sysadmin_username is not None:
                norm_sys_check = normalize_username(cfg.sysadmin_username)
                existing_sys_check = (
                    await u_check.execute(
                        select(User)
                        .options(selectinload(User.roles))
                        .where(func.lower(User.username) == norm_sys_check)
                    )
                ).scalar_one_or_none()
                if existing_sys_check is not None:
                    if existing_sys_check.tenant_id != cfg.tenant_id:
                        print(
                            f"ERROR: sysadmin username '{norm_sys_check}' belongs to "
                            f"tenant_id={existing_sys_check.tenant_id}.",
                            file=sys.stderr,
                        )
                        return 4
                    if not any(
                        r.name == "administrador_sistema"
                        for r in existing_sys_check.roles
                    ):
                        print(
                            f"ERROR: username '{norm_sys_check}' already exists "
                            "without administrador_sistema role.",
                            file=sys.stderr,
                        )
                        return 4
                tenant_users_check = (
                    (
                        await u_check.execute(
                            select(User)
                            .options(selectinload(User.roles))
                            .where(User.tenant_id == cfg.tenant_id)
                        )
                    )
                    .scalars()
                    .all()
                )
                other_sysadmins = [
                    u
                    for u in tenant_users_check
                    if any(r.name == "administrador_sistema" for r in u.roles)
                    and u.username.lower() != norm_sys_check
                ]
                if other_sysadmins:
                    holders = ", ".join(u.username for u in other_sysadmins)
                    print(
                        f"ERROR: tenant_id={cfg.tenant_id} already has "
                        f"administrador_sistema ({holders}). Use manage_sysadmin.py "
                        "with --transfer-demote-to to transfer.",
                        file=sys.stderr,
                    )
                    return 4

        # 2. Upsert db_analytics.record_tenants
        async with analytics_sf() as a_session:
            record_tenant = (
                await a_session.execute(
                    select(RecordTenant).where(RecordTenant.tenant_id == cfg.tenant_id)
                )
            ).scalar_one_or_none()
            if record_tenant:
                record_tenant.tenant_name = cfg.tenant_name
                record_tenant.pharmacy_code = cfg.pharmacy_code
            else:
                a_session.add(
                    RecordTenant(
                        tenant_id=cfg.tenant_id,
                        tenant_name=cfg.tenant_name,
                        pharmacy_code=cfg.pharmacy_code,
                    )
                )
            await a_session.commit()

        # 2. Upsert db_users: lock enterprise first (REPEATABLE READ), then upsert rows
        async with users_sf() as u_session:
            enterprise = (
                await u_session.execute(
                    select(Enterprise)
                    .where(Enterprise.tenant_id == cfg.tenant_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if enterprise:
                enterprise.description = cfg.tenant_name
            else:
                u_session.add(
                    Enterprise(tenant_id=cfg.tenant_id, description=cfg.tenant_name)
                )
            await u_session.flush()

            role_map: dict[str, Role] = {}
            for role_name, role_desc in CANONICAL_ROLES:
                role = (
                    await u_session.execute(select(Role).where(Role.name == role_name))
                ).scalar_one_or_none()
                if not role:
                    role = Role(name=role_name, description=role_desc)
                    u_session.add(role)
                    await u_session.flush()
                role_map[role_name] = role

            branch = (
                await u_session.execute(
                    select(Branch).where(Branch.id_branch == cfg.branch_id)
                )
            ).scalar_one_or_none()
            if branch:
                if branch.tenant_id != cfg.tenant_id:
                    print(
                        f"ERROR: branch_id={cfg.branch_id} belongs to "
                        f"tenant_id={branch.tenant_id}.",
                        file=sys.stderr,
                    )
                    return 4
                branch.description = cfg.branch_name
            else:
                u_session.add(
                    Branch(
                        id_branch=cfg.branch_id,
                        tenant_id=cfg.tenant_id,
                        description=cfg.branch_name,
                    )
                )
            await u_session.flush()

            existing_user = (
                await u_session.execute(
                    select(User)
                    .options(selectinload(User.roles))
                    .where(User.email == normalized_email)
                )
            ).scalar_one_or_none()
            if existing_user:
                if existing_user.tenant_id != cfg.tenant_id:
                    print(
                        f"ERROR: email '{normalized_email}' belongs to "
                        f"tenant_id={existing_user.tenant_id}.",
                        file=sys.stderr,
                    )
                    return 4
                existing_user.branch_id = cfg.branch_id
                existing_user.is_active = True
                existing_role_names = {r.name for r in existing_user.roles}
                if (
                    "administrador_sistema" not in existing_role_names
                    and "administrador" not in existing_role_names
                ):
                    existing_user.roles = [role_map["administrador"]]
            else:
                hashed = BcryptPasswordHasher().hash(cfg.admin_password)
                derived_username = (
                    normalize_username(cfg.admin_username)
                    if cfg.admin_username
                    else _derive_safe_username(normalized_email)
                )
                admin_user = User(
                    tenant_id=cfg.tenant_id,
                    username=derived_username,
                    first_name=cfg.admin_first_name,
                    last_name=cfg.admin_last_name,
                    email=normalized_email,
                    password_hash=hashed,
                    branch_id=cfg.branch_id,
                    is_active=True,
                    roles=[role_map["administrador"]],
                )
                u_session.add(admin_user)
                await u_session.flush()

            if cfg.sysadmin_username is not None:
                norm_sys = normalize_username(cfg.sysadmin_username)
                existing_sys = (
                    await u_session.execute(
                        select(User)
                        .options(selectinload(User.roles))
                        .where(func.lower(User.username) == norm_sys)
                    )
                ).scalar_one_or_none()
                if existing_sys is not None:
                    if existing_sys.tenant_id != cfg.tenant_id:
                        print(
                            f"ERROR: sysadmin username '{norm_sys}' belongs to "
                            f"tenant_id={existing_sys.tenant_id}.",
                            file=sys.stderr,
                        )
                        return 4
                    if not any(
                        r.name == "administrador_sistema" for r in existing_sys.roles
                    ):
                        print(
                            f"ERROR: username '{norm_sys}' already exists without "
                            "administrador_sistema role.",
                            file=sys.stderr,
                        )
                        return 4
                    existing_sys.is_active = True
                else:
                    tenant_users_locked = (
                        (
                            await u_session.execute(
                                select(User)
                                .options(selectinload(User.roles))
                                .where(User.tenant_id == cfg.tenant_id)
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if any(
                        any(r.name == "administrador_sistema" for r in u.roles)
                        for u in tenant_users_locked
                    ):
                        print(
                            f"ERROR: tenant_id={cfg.tenant_id} already has an "
                            "administrador_sistema.",
                            file=sys.stderr,
                        )
                        return 4
                    sys_hash = BcryptPasswordHasher().hash(cfg.sysadmin_password or "")
                    u_session.add(
                        User(
                            tenant_id=cfg.tenant_id,
                            username=norm_sys,
                            password_hash=sys_hash,
                            branch_id=cfg.branch_id,
                            is_active=True,
                            roles=[role_map["administrador_sistema"]],
                        )
                    )

            await u_session.commit()
    except (OperationalError, SQLAlchemyError) as exc:
        print(f"ERROR: Database operation failed: {exc}", file=sys.stderr)
        return 3

    print(
        f"Bootstrap OK: tenant_id={cfg.tenant_id}, branch_id={cfg.branch_id}, "
        f"admin={normalized_email}"
    )
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotent single-branch pilot bootstrap (never touches db_articles)"
        )
    )
    parser.add_argument("--tenant-id", type=int, required=True)
    parser.add_argument("--tenant-name", type=str, required=True)
    parser.add_argument("--pharmacy-code", type=str, required=True)
    parser.add_argument("--branch-id", type=int, required=True)
    parser.add_argument("--branch-name", type=str, required=True)
    parser.add_argument("--admin-email", type=str, required=True)
    parser.add_argument(
        "--admin-password-env",
        type=str,
        default="PILOT_ADMIN_PASSWORD",
        help="Environment variable holding the initial admin password",
    )
    parser.add_argument("--admin-first-name", type=str, default="Administrador")
    parser.add_argument("--admin-last-name", type=str, default="Piloto")
    parser.add_argument("--admin-username", type=str, default=None)
    parser.add_argument("--sysadmin-username", type=str, default=None)
    parser.add_argument(
        "--sysadmin-password-env",
        type=str,
        default="PILOT_SYSADMIN_PASSWORD",
        help="Environment variable holding the initial sysadmin password",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    load_dotenv()
    try:
        args = parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    password = os.getenv(args.admin_password_env, "")
    try:
        validate_bcrypt_password(password)
    except ValueError as exc:
        print(
            f"ERROR: Environment variable '{args.admin_password_env}': {exc}",
            file=sys.stderr,
        )
        return 2

    sysadmin_password: Optional[str] = None
    if args.sysadmin_username:
        sysadmin_password = os.getenv(args.sysadmin_password_env, "")
        try:
            normalize_username(args.sysadmin_username)
            validate_bcrypt_password(sysadmin_password)
        except ValueError as exc:
            print(
                f"ERROR: SysAdmin config ({args.sysadmin_password_env}): {exc}",
                file=sys.stderr,
            )
            return 2

    if args.tenant_id < 1 or args.branch_id < 1:
        print("ERROR: tenant-id and branch-id must be >= 1.", file=sys.stderr)
        return 2

    cfg = BootstrapConfig(
        tenant_id=args.tenant_id,
        tenant_name=args.tenant_name.strip(),
        pharmacy_code=args.pharmacy_code.strip(),
        branch_id=args.branch_id,
        branch_name=args.branch_name.strip(),
        admin_email=args.admin_email,
        admin_password=password,
        admin_first_name=args.admin_first_name.strip(),
        admin_last_name=args.admin_last_name.strip(),
        admin_username=args.admin_username,
        sysadmin_username=args.sysadmin_username,
        sysadmin_password=sysadmin_password,
    )
    return asyncio.run(run_bootstrap(cfg))


if __name__ == "__main__":
    raise SystemExit(main())
