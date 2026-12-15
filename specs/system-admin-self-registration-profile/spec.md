# Specification: System Administrator Role, Simple Username Registration, and User Profile

- **Change ID:** `system-admin-self-registration-profile`
- **Status:** `Approved`
- **Approved By:** `Human`
- **Approval Date:** `2026-12-15`
- **Author Agent:** Antigravity (Gemini)
- **Risk Tier:** `Tier 3 (Critical)` — touches `backend/api/v1/auth.py`, `backend/api/dependencies/auth.py`, `backend/api/v1/users.py`, `backend/api/v1/branches.py`, `backend/api/v1/enterprises.py`, `backend/migrations/**`, `docker-compose.yml`, `scripts/devops/demo.sh`, RBAC, and public API contracts.

---

## 1. Objective

Restructure user access governance, authentication, and self-service profile management across Backend and Frontend Web:

1. **Exclusive System Administrator (`administrador_sistema`):** Introduce a 4th canonical RBAC role (`administrador_sistema`, UI label `"Administrador de sistema"`) restricted to **at most 1 user per tenant** (enforced atomically with `SELECT ... FOR UPDATE` on the tenant's `enterprises` row). Only this sole profile can manage users (list, create, activate/deactivate, assign operational roles, assign branches) and manage tenant branches. Existing roles (`administrador`, `supervisor`, `auditor`) are preserved strictly for operations, field auditing, and financial reporting (`pcio_com_siva`, `monto_valorizado` remain exclusive to `administrador`).
2. **Simple Self-Registration & Username Login:** Replace email-based login with `username` + `password` login (adding a globally unique, lowercase `username` column to `db_users.users`, backfilled deterministically from existing `email` local-parts, while making `email`, `first_name`, and `last_name` nullable). Provide a simple public registration flow accepting `username`, `password`, and `confirm_password`. Self-registered users start with role `auditor`, `is_active = false`, and `branch_id = null`, awaiting branch assignment and activation by the `administrador_sistema`.
3. **Self-Service Profile Module (`/profile`):** Provide every authenticated user with a Profile screen and API to view their `username`, `role`, and assigned branch, and to update their login credentials (`username` and/or `password`) after verifying their `current_password`.

---

## 2. Assumptions & Accepted Risk Decisions

- `A1:` **Single System Administrator Invariant (Concurrency-Safe):** At most **1 user per tenant** (counting both active and inactive accounts) may hold `administrador_sistema`. Any mutation that assigns or creates `administrador_sistema` locks the tenant's `enterprises` row (`SELECT ... FOR UPDATE`) in the same database transaction before checking the count and writing. Reassigning `administrador_sistema` to the user who already holds it is a no-op (`200 OK`). The sole `administrador_sistema` cannot self-demote or self-deactivate via the API; replacing/transferring the role is performed exclusively via the operator CLI (`backend/scripts/manage_sysadmin.py`).
- `A2:` **Separation of Duties (Financial & Tenant Integrity):**
  - Financial fields (`pcio_com_siva`, `monto_valorizado`, `applied_unit_cost`) and `/api/v1/reports/**` remain strictly exclusive to `administrador`.
  - `administrador_sistema` sees public (non-financial) views of `/api/v1/articles`, `/api/v1/stock/kpis`, and `/api/v1/stock/position`, and receives `403 Forbidden` on `/api/v1/reports/**` and `/api/v1/stock/audit*`.
  - `DELETE /api/v1/enterprises/{tenant_id}` is disabled/restricted so neither `administrador` nor `administrador_sistema` can cascade-delete users via HTTP (`403 Forbidden`); branch mutations (`POST/PUT/DELETE /api/v1/branches/**`) are restricted strictly to `administrador_sistema`, and `DELETE /api/v1/branches/{branch_id}` rejects deletion (`409 Conflict`) if any active `supervisor` or `auditor` is assigned to that branch.
- `A3:` **Deterministic Username Backfill Algorithm:**
  - `username` format: `^[a-z0-9._-]{3,64}$`, stored lowercase, globally unique across `db_users.users` (`idx_users_username`).
  - Backfill processes existing `users` ordered by `user_id ASC`:
    1. Take the substring before `@` from `email` (or full `email` if no `@`), lowercase it, and replace any character outside `[a-z0-9._-]` with `_`.
    2. If the resulting string is empty, use `f"user_{user_id}"`. If length `< 3`, right-pad with `_` + `str(user_id)` (repeating `0` if still `< 3`).
    3. Truncate base to at most 64 chars.
    4. If the candidate is already taken (by an earlier `user_id`), append `f"_{user_id}"` (truncating the base prefix to `64 - len(f"_{user_id}")` chars); if still colliding, append `f"_{user_id}_{n}"` incrementing `n = 1, 2, ...` until unique.
  - Migration prints a structured stdout table (`user_id | email | username`) so operators can communicate migrated usernames to existing staff.
  - **Human Decision Pending (`Q1`):** Should `POST /api/v1/auth/login` accept ONLY `username` from day 1, or also accept legacy `email` as a fallback during a transition period? (Spec default: `username` only, using the migration mapping report.)
- `A4:` **Default Tenant & Registration Abuse Controls:**
  - `POST /api/v1/auth/register` resolves `tenant_id` via `DEFAULT_TENANT_ID` env var (must be a positive integer pointing to an existing `enterprises.tenant_id`; invalid/missing enterprise returns `503 Service Unavailable`). If `DEFAULT_TENANT_ID` is unset, it uses the sole row in `db_users.enterprises` (returning `503 Service Unavailable` if 0 or >1 enterprises exist).
  - **Abuse Controls (Default):** `PUBLIC_REGISTRATION_ENABLED` (default `true`) allows toggling registration off (`403 Forbidden`), AND a pending-account cap `MAX_PENDING_USERS_PER_TENANT` (default `50` inactive `auditor` accounts without branch) returns `429 Too Many Requests` when reached. (Human confirms in `Q2`.)
- `A5:` **Branch Requirement Before Activation (Fail-Closed):**
  - Activating a `supervisor` or `auditor` with `branch_id = null` is rejected with `400 Bad Request`.
  - Clearing (`branch_id = null`) the branch of an active `supervisor` or `auditor` is rejected with `400 Bad Request`.
  - `POST /api/v1/stock/audit` and `POST /api/v1/stock/audit/batch` fail closed with `403 Forbidden` if the caller's JWT lacks a valid numeric `branch_id` (no silent fallback to branch `1`).
- `A6:` **Password Byte Limit (bcrypt 5.0.0) & Credential Rotation:**
  - All password inputs (`register`, `create_user`, `profile/credentials`) validate `len(password) >= 8` AND `len(password.encode("utf-8")) <= 72` (preventing `bcrypt` 5.0.0 `ValueError` / `500` on multibyte or >72-byte passwords), returning `422 Unprocessable Entity` on violation.
  - `GET /api/v1/profile` and `PATCH /api/v1/profile/credentials` always reload the user from `db_users`, reject inactive users with `403 Forbidden`, and construct any refreshed JWT exclusively from fresh DB fields (`username`, `role`, `tenant_id`, `branch_id`, `user_id`).
  - **Accepted Risk (`Q3`):** Existing JWTs remain stateless until expiration (`ACCESS_TOKEN_EXPIRE_MINUTES`, default 480m) for non-profile routes; deactivated users are immediately blocked from login and profile refresh, while full immediate revocation across all routes is out of scope without a server-side token blocklist.
- `A7:` **Password Recovery Scope:** Self-registered users have no email; forgot-password/SMTP reset is out of scope. If a user forgets their password, `administrador_sistema` or an operator CLI resets it (documented as an accepted gap for v1 unless requested).

---

## 3. Tech Stack & Commands

Inherited from `AGENTS.md`:

- **Backend:** Python 3.12, FastAPI, async SQLAlchemy 2.0 + aiomysql, Pydantic v2, Alembic (`db_users`).
  - Test: `cd backend && .venv/bin/pytest`
  - Lint: `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
  - Migration (`db_users`): `alembic -c backend/migrations/alembic_users.ini upgrade head`
- **Frontend Web:** Next.js App Router, React, strict TypeScript, Vitest.
  - Test: `cd frontend-web && npm test`
  - Typecheck: `cd frontend-web && npx tsc --noEmit`
  - Lint: `cd frontend-web && npm run lint`
  - Build: `cd frontend-web && npm run build`
- **Infrastructure (Ask First / Tier 3):**
  - `docker compose config -q`

---

## 4. Per-Method RBAC Matrix & Module Boundaries

### RBAC Matrix

| Endpoint / Surface | `administrador_sistema` | `administrador` | `supervisor` | `auditor` | Unauthenticated |
|---|---|---|---|---|---|
| `POST /api/v1/auth/login` | Public | Public | Public | Public | `200`/`400`/`403` |
| `POST /api/v1/auth/register` | Public | Public | Public | Public | `201`/`403`/`409`/`422`/`429`/`503` |
| `GET /api/v1/profile` | `200` | `200` | `200` | `200` | `401` |
| `PATCH /api/v1/profile/credentials` | `200` | `200` | `200` | `200` | `401` |
| `GET/POST /api/v1/users`, `PATCH /{id}/status`, `PUT /{id}/roles`, `PATCH /{id}/branch` | `200`/`201` | `403` | `403` | `403` | `401` |
| `GET /api/v1/branches/**` | `200` | `200` | `403` | `403` | `401` |
| `POST/PUT/DELETE /api/v1/branches/**` | `200`/`201`/`204` | `403` | `403` | `403` | `401` |
| `GET /api/v1/enterprises/**` | `200` | `200` | `403` | `403` | `401` |
| `POST/PUT/DELETE /api/v1/enterprises/**` | `403` (CLI only) | `403` (CLI only) | `403` | `403` | `401` |
| `GET /api/v1/reports/**` | `403` | `200` | `403` | `403` | `401` |
| `GET /api/v1/articles/**`, `GET /api/v1/stock/kpis`, `GET /api/v1/stock/position` | `200` (masked) | `200` (with costs) | `200` (masked) | `200` (masked) | `401` |
| `POST /api/v1/stock/audit*` | `403` | `403` | `200`/`201` | `200`/`201` | `401` |

### Exact HTTP Status Contract for Auth & Profile Errors

| Scenario | HTTP Status | Error / Behaviour |
|---|---|---|
| Unknown `username` OR wrong `password` on `POST /api/v1/auth/login` | `400 Bad Request` | Identical detail `"Invalid credentials"`; dummy bcrypt verify executed when user not found |
| Valid `username` + valid `password`, but `is_active = false` on login | `403 Forbidden` | Detail `"User account is inactive"` |
| Wrong `current_password` on `PATCH /api/v1/profile/credentials` | `400 Bad Request` | Detail `"Invalid current password"` (NEVER `401`, so `httpClient.ts` does not clear session) |
| Inactive user calling `GET /api/v1/profile` or `PATCH /api/v1/profile/credentials` | `403 Forbidden` | Detail `"User account is inactive"` |
| Duplicate `username` on register, create_user, or profile update | `409 Conflict` | Detail `"Username already exists"` |
| Duplicate `administrador_sistema` on create_user or assign_roles | `409 Conflict` | Detail `"Tenant already has a system administrator"` |
| Empty credential update (neither `username` nor `new_password`), `new_password` without `confirm_new_password`, password > 72 UTF-8 bytes, forbidden extra fields | `422 Unprocessable Entity` | Pydantic validation error |
| Pending self-registered users cap reached on register | `429 Too Many Requests` | Detail `"Registration limit reached; contact the System Administrator"` |
| `DEFAULT_TENANT_ID` invalid/missing or ambiguous enterprise on register | `503 Service Unavailable` | Typed `ServiceUnavailableException` mapped in `api/exception_handlers.py` |

### Operator Upgrade & Transfer CLI (`backend/scripts/manage_sysadmin.py`)

- **Purpose:** Provision or transfer the sole `administrador_sistema` user on upgraded or existing installations without locking out administrators.
- **Usage:**
  - `python -m backend.scripts.manage_sysadmin --tenant-id <int> --promote-username <username>` (promotes an existing user in `<tenant_id>` to `administrador_sistema`; if another user already holds `administrador_sistema`, requires `--transfer-demote-to <administrador|supervisor|auditor>` to atomically demote the previous holder and promote the new one).
  - `python -m backend.scripts.manage_sysadmin --tenant-id <int> --create-username <username> --password-env <ENV_VAR>` (creates a new active `administrador_sistema` user if none exists; idempotent no-op if `<username>` is already the sole `administrador_sistema` of `<tenant_id>`).
- **Exit codes:** `0` (success / idempotent no-op), `2` (invalid args / weak or >72-byte password / missing `--transfer-demote-to` when another sysadmin exists), `3` (DB failure), `4` (tenant or target user not found / cross-tenant conflict).
- **`bootstrap_pilot.py` safety:** Seeds all 4 canonical roles (`administrador_sistema`, `administrador`, `supervisor`, `auditor`), sets deterministic `username` on provisioned accounts, supports optional `--sysadmin-username` / `--sysadmin-password-env`, and on rerun NEVER demotes an existing user who holds `administrador_sistema`.

---

## 5. Code Style & Contract Snippet

```python
_USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,64}$")

def _validate_bcrypt_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes")
    return value

class UserRole(str, Enum):
    ADMINISTRADOR_SISTEMA = "administrador_sistema"
    ADMINISTRADOR = "administrador"
    SUPERVISOR = "supervisor"
    AUDITOR = "auditor"

class LoginCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)

class UserRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., min_length=3, max_length=64)
    password: str
    confirm_password: str

class ProfileCredentialsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(..., min_length=1, max_length=128)
    username: Optional[str] = Field(default=None, min_length=3, max_length=64)
    new_password: Optional[str] = Field(default=None)
    confirm_new_password: Optional[str] = Field(default=None)
```

---

## 6. Acceptance Criteria (Behavioural & Testable)

- **`S1` (Exclusive `administrador_sistema` RBAC & Upgrade Provisioning):**
  - **Given:** Authenticated users with roles `administrador_sistema`, `administrador`, `supervisor`, and `auditor`.
  - **When:** Each calls `/api/v1/users/**` and `POST/PUT/DELETE /api/v1/branches/**`.
  - **Then:** Only `administrador_sistema` succeeds; `administrador`, `supervisor`, and `auditor` receive `403 Forbidden`. `POST/PUT/DELETE /api/v1/enterprises/**` returns `403 Forbidden` for all roles.
  - **Upgrade CLI:** Given an upgraded DB with only an `administrador` user, running `manage_sysadmin.py --tenant-id 1 --create-username sysadmin --password-env SYSADMIN_PW` exits `0` with exactly 1 active `administrador_sistema`; re-running exits `0` with no changes; promoting a second user without `--transfer-demote-to` exits `2`; with `--transfer-demote-to administrador` exits `0` and leaves exactly 1 `administrador_sistema`.

- **`S2` (Concurrency-Safe Singleton `administrador_sistema` Invariant):**
  - **Given:** A tenant already has 1 user (active or inactive) with role `administrador_sistema`.
  - **When:** `administrador_sistema` attempts `PUT /api/v1/users/{other_id}/roles` with `["administrador_sistema"]` or `POST /api/v1/users` with `role="administrador_sistema"`, OR attempts to remove `administrador_sistema` from themselves or deactivate themselves.
  - **Then:** Duplicate sysadmin returns `409 Conflict`; self-demotion/self-deactivation returns `400 Bad Request`; reassigning `["administrador_sistema"]` to self returns `200 OK` (no-op). Transaction locks `enterprises` row `FOR UPDATE` before checking count.

- **`S3` (Financial Separation & Read-Only Stock Masking):**
  - **Given:** Authenticated `administrador_sistema` and `administrador` users.
  - **When:** Both request `GET /api/v1/reports/shrinkage`, `GET /api/v1/articles`, `GET /api/v1/stock/kpis`, `GET /api/v1/stock/position`, and `POST /api/v1/stock/audit`.
  - **Then:** `administrador_sistema` receives `403` on `/api/v1/reports/**` and `POST /api/v1/stock/audit`, and receives non-financial public views (no `pcio_com_siva`, no `monto_valorizado*`) on `/api/v1/articles`, `/api/v1/stock/kpis`, and `/api/v1/stock/position`; `administrador` retains `200` on `/api/v1/reports/**` and sees financial fields.

- **`S4` (Simple Public Self-Registration -> Inactive Auditor):**
  - **Given:** No JWT; valid default tenant in `db_users.enterprises`; `PUBLIC_REGISTRATION_ENABLED=true`.
  - **When:** `POST /api/v1/auth/register` receives `{"username": "jdoe", "password": "Password123", "confirm_password": "Password123"}`.
  - **Then:** Returns `201 Created` with `username="jdoe"`, `roles=["auditor"]`, `is_active=false`, `branch_id=null`, no `access_token`; DB row has `email=null, first_name=null, last_name=null`.
  - **Error Paths:** Mismatched passwords -> `422`; password `< 8` chars or `> 72` UTF-8 bytes (e.g., 25 x 3-byte chars) -> `422`; duplicate `username` (case-insensitive) -> `409`; pending cap reached -> `429`; registration disabled -> `403`; unresolvable `DEFAULT_TENANT_ID` -> `503`.

- **`S5` (Username Login, Anti-Enumeration & Fail-Closed Branch Scope):**
  - **Given:** Registered user `jdoe` (`is_active=false`, `branch_id=null`).
  - **When:** `POST /api/v1/auth/login` is called with unknown username OR `jdoe` + wrong password.
  - **Then:** Both return identical `400 Bad Request` (`{"detail": "Invalid credentials"}`).
  - **When:** `POST /api/v1/auth/login` is called with `jdoe` + correct password while `is_active=false`.
  - **Then:** Returns `403 Forbidden` (`{"detail": "User account is inactive"}`), no JWT issued.
  - **When:** `administrador_sistema` tries to activate `jdoe` while `branch_id=null`.
  - **Then:** Returns `400 Bad Request` (branch required before activating `supervisor`/`auditor`).
  - **When:** `administrador_sistema` assigns `branch_id=1` (`PATCH /api/v1/users/{id}/branch`) and activates `jdoe` (`PATCH /api/v1/users/{id}/status`), and `jdoe` logs in.
  - **Then:** Returns `200 OK` with JWT containing `sub="jdoe"`, `username="jdoe"`, `role="auditor"`, `tenant_id`, `branch_id=1`, `user_id`. If an audit write arrives with a JWT missing `branch_id`, `POST /api/v1/stock/audit*` returns `403 Forbidden`.

- **`S6` (Branch Assignment Validation, Tenant Isolation & Safe Branch Deletion):**
  - **Given:** Authenticated `administrador_sistema` in tenant 1.
  - **When:** `PATCH /api/v1/users/{id}/branch` sets a valid tenant-1 `branch_id` -> `200 OK`.
  - **When:** `branch_id` is nonexistent or belongs to tenant 2, or `user_id` belongs to tenant 2 -> `404 Not Found`.
  - **When:** Clearing `branch_id=null` on an active `supervisor`/`auditor` -> `400 Bad Request`.
  - **When:** `DELETE /api/v1/branches/{branch_id}` is called while active `supervisor`/`auditor` users are assigned to it -> `409 Conflict`.

- **`S7` (Self-Service Profile Read & Credential Update):**
  - **Given:** Any active authenticated user (`auditor`, `supervisor`, `administrador`, `administrador_sistema`).
  - **When:** `GET /api/v1/profile` -> `200 OK` with fresh DB `user_id`, `username`, `roles`, `branch_id`, `email`, `first_name`, `last_name`, `is_active`.
  - **When:** `PATCH /api/v1/profile/credentials` with valid `current_password` and `username` and/or `new_password` + `confirm_new_password` -> `200 OK` with updated profile and fresh `access_token` built from DB state; subsequent login works with new credentials and fails with old password. Unchanged `username` with no `new_password` is a `200 OK` no-op.
  - **Error Paths:** Wrong `current_password` -> `400 Bad Request` (never `401`); deactivated user -> `403 Forbidden`; duplicate `username` -> `409 Conflict`; empty update (neither `username` nor `new_password`), `new_password` without `confirm_new_password`, mismatch, >72 UTF-8 bytes, or extra fields (`role`, `is_active`, `branch_id`, `tenant_id`) -> `422`.

- **`S8` (Database Migration Safety, Backfill & Rollback):**
  - **Given:** A `db_users` MariaDB database at revision `c3d4e5f6a7b8` seeded with existing users including colliding local-parts (`admin@a.com`, `admin@b.com`), special chars (`j+1@x.com`), and short local-parts (`a@x.com`).
  - **When:** `alembic -c backend/migrations/alembic_users.ini upgrade head` runs (and if re-run after partial step).
  - **Then:** `roles` contains `administrador_sistema`; all existing rows receive deterministic unique lowercase `username`s (`admin`, `admin_<id2>`, `j_1`, `a_<id4>`); `idx_users_username` is unique; `email`, `first_name`, `last_name` accept `NULL`; stdout prints the `user_id -> username` mapping.
  - **Rollback:** `downgrade()` refuses with a clear `RuntimeError` if any user has `email IS NULL` (preventing silent data loss or login lockout), preserves seeded roles (no `ON DELETE CASCADE`), and otherwise restores `NOT NULL` and drops `username`. Pre-upgrade backup is documented in the runbook.

- **`S9` (Frontend Web Flows & Observability):**
  - **Given:** The Next.js web application (`frontend-web`).
  - **When / Then (observable per flow):**
    1. **Login (`/login`):** Renders `Nombre de usuario` text input (`type="text"`), submits `{username, password}` to `/api/v1/auth/login`, shows link to `/register`.
    2. **Register (`/register`):** Renders `Nombre de usuario`, `Contraseña`, `Confirmar contraseña`; mismatched passwords block submit with inline error; valid submit calls `/api/v1/auth/register` and renders pending-activation confirmation mentioning `Auditor` and `Administrador de sistema`.
    3. **Sidebar & Role Badges (`Sidebar`, `TopBar`, `StatusBadge`, `/audit`):** `Gestión Usuarios` visible ONLY to `ADMINISTRADOR_SISTEMA`; `Reportes` ONLY to `ADMINISTRADOR`; `Auditoría de Stock` hidden (and direct `/audit` URL redirected) for both `ADMINISTRADOR` and `ADMINISTRADOR_SISTEMA`; `Perfil` (`/profile`) visible to all 4 roles; `TopBar` and `StatusBadge` render `"Administrador de sistema"` (not `"Auditor"`).
    4. **Users Management (`/users`):** Accessible ONLY to `ADMINISTRADOR_SISTEMA`; displays `username` (handling null `email`/`first_name`/`last_name` without crashing in `mappers.ts` or `orchestrator.py`), branch dropdown calling `PATCH /api/v1/users/{id}/branch`, role dropdown with `ADMINISTRADOR | SUPERVISOR | AUDITOR` (locked badge for `ADMINISTRADOR_SISTEMA`), and activate/deactivate toggle.
    5. **Profile (`/profile`):** Loads `/api/v1/profile`, displays read-only `username`, `role`, and `branch_id`, submits credential changes to `PATCH /api/v1/profile/credentials`, updates stored JWT and `ApiDataContext` session without logout on success, and displays inline error without logout on `400` wrong current password.

---

## 7. Risks, Edge Cases & Failure Modes

- **Null Profile Fields in Existing Consumers:** `backend/app/articles/orchestrator.py` (`audited_by`) and `frontend-web/lib/adapters/mappers.ts` (`mapApiUser`) must fall back to `username` whenever `first_name`/`last_name`/`email` are `None`/`null`.
- **Docker Compose & Env Contract:** `DEFAULT_TENANT_ID`, `PUBLIC_REGISTRATION_ENABLED`, and `MAX_PENDING_USERS_PER_TENANT` must be wired into `docker-compose.yml` and `.env.example` (Tier 3 / Ask First).
- **MariaDB Non-Transactional DDL:** Migration steps check column/index existence before altering so a retried upgrade after partial failure is safe; operator runbook mandates `mysqldump` backup before running migrations.
- **Baseline Lint/Typecheck Check:** Before implementing frontend slices, verify current `tsc --noEmit` and `npm run lint` baseline status in `frontend-web`.

---

## 8. Testing Strategy

- **Backend Domain & Unit Tests:** Extend existing `backend/tests/domain/test_auth_service.py` and `backend/tests/domain/test_user_service.py` (no colliding filenames in `tests/unit/`).
- **Backend API & Integration Tests:** Extend `backend/tests/api/test_auth_routes.py`, `backend/tests/api/test_users_routes.py`, `backend/tests/api/test_branches_routes.py`, `backend/tests/api/test_articles_routes.py`, `backend/tests/api/test_stock_routes.py`; add `backend/tests/api/test_profile_routes.py` and `backend/tests/api/test_rbac_financial_separation.py`.
- **Backend DB & Migration Tests:** Extend `backend/tests/db/test_bootstrap_pilot.py`, `backend/tests/db/test_seed_output.py`; add `backend/tests/db/test_manage_sysadmin.py` and MariaDB migration test for `c3d4e5f6a7b8 -> head` backfill & downgrade guard.
- **Frontend Web Tests:** Update `jwt.test.ts`, `mappers.test.ts`, `ApiDataClient.test.ts`, `LoginForm.test.tsx`, `Sidebar.test.tsx`, `app/users/page.test.tsx`, `app/audit/page.test.tsx`; add `RegisterForm.test.tsx` and `app/profile/page.test.tsx`.

---

## 9. Boundaries & Out of Scope

- **In Scope:** Everything in Sections 4–8 plus `docs/adr/0005-system-admin-username-auth-and-profile.md`, upgrade runbook update (`docs/deploy/local-onpremise-runbook.md`), `scripts/devops/demo.sh` login sheet alignment, and `docker-compose.yml`/`.env.example` env wiring.
- **Out of Scope (Do Not Implement):** Per-resource granular ACL tables, SMTP/email password reset, OAuth/SSO, Redis JWT revocation blocklist, changes to `db_articles` or `db_analytics`.
- **Ask First:** Adding any third-party dependency (none required); modifying `docker-compose.yml` / `.env.example` / `scripts/devops/demo.sh` (explicitly listed in tasks `T10` for approval as part of this spec).

---

## 10. Open Questions (Confirm With Human Before `Status: Approved`)

- [x] `Q1` (**Transition login — B4**): Resolved by Human — `POST /api/v1/auth/login` accepts strictly `username` only (using the migration's `user_id -> username` report).
- [x] `Q2` (**Public registration abuse control — I2**): Approved by Human — include `PUBLIC_REGISTRATION_ENABLED` (default `true`) and `MAX_PENDING_USERS_PER_TENANT` (default `50`, returning `429`) wired in `docker-compose.yml` and `.env.example`.
- [x] `Q3` (**Stale JWT acceptance & password recovery — I7 / M6**): Accepted by Human — keep stateless JWTs (with DB re-check on `/login` and `/profile`) and defer self-service password recovery (reset handled by `administrador_sistema` / CLI).
