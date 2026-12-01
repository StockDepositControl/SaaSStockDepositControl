# Specification: Single-Branch Pilot Readiness (Web-Only, Hybrid On-Premise)

- **Change ID:** `pilot-single-branch-readiness`
- **Risk Tier:** `Tier 3 (Critical)` — touches `backend/api/v1/*`, `backend/api/middlewares/tenant_auth.py`, `backend/migrations/**`, `backend/docker-entrypoint.sh`, `docker/**`, `docker-compose.yml`, `scripts/devops/**`
- **Status:** `Approved`
- **Approved By:** `Human`
- **Approval Date:** `2026-12-01`
- **Author Agent:** Antigravity (Gemini)
- **Spec-Challenge:** Completed by Claude (`architect/spec-challenge`), all blocking (`B1`–`B4`) and important (`1`–`12`) findings resolved below.

---

## 1. Objective

Prepare **SaaS Stock Deposit Control** for a real production pilot in **one pharmacy branch (`Branch`)** of an **Enterprise (`tenant_id`)**, operating exclusively through the **Web application (`frontend-web/`)** with **browser camera barcode scanning** and **Hybrid On-Premise** connectivity (read-only `db_articles` against the branch's local ERP MariaDB, bundled MariaDB for `db_users` and `db_analytics`).

This change closes every P0 security, data-integrity, user-provisioning, web-UX, and deployment blocker uncovered during the pre-pilot codebase audit and Tier 3 Spec-Challenge.

---

## 2. Assumptions

- `A1:` Each pharmacy branch has its own local ERP MariaDB (`db_articles`). Phase 1 deploys for **1 pilot branch** only; multi-branch DB routing / central consolidation belongs to Phase 2 (see `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md`).
- `A2:` The pilot branch operates with **1 single deposit**. The backend owns `DEFAULT_DEPOSIT_ID` (default `1`, configurable via env) and applies it whenever `id_deposito` is omitted by clients — avoiding build-time `NEXT_PUBLIC_*` coupling in `frontend-web/Dockerfile`.
- `A3:` `frontend-mobile/` has already been deprecated and removed on `main` (`docs/adr/0002-deprecate-frontend-mobile.md`). All operators (`auditor`, `supervisor`) and administrators (`administrador`) use `frontend-web/`.
- `A4:` Field operators scan barcodes via the **web camera** (`BarcodeScannerModal` / `useCameraPermissions.ts`, which already enforces `window.isSecureContext`), requiring **HTTPS** (`--profile tunnel` or `docker-compose.public.yml`).
- `A5:` Pilot operations occur in Argentina (`APP_TIMEZONE=America/Argentina/Buenos_Aires`, `UTC-3`), configurable via env. Stored `work_sessions.opened_at` / `closed_at` remain in **naive UTC** (consistent with `audit_records.scan_timestamp`), computed from local-day boundaries.
- `A6:` `db_articles` is strictly **read-only** in production. When `ARTICLES_DATABASE_URL` is configured, `db_articles` migrations MUST NOT run (`RUN_MIGRATIONS_ARTICLES=false` enforced by both entrypoint and verification script).

---

## 3. Tech Stack & Commands

Inherited from `AGENTS.md`:

- **Backend (`cd backend`):** Python 3.12 (container runtime), FastAPI, async SQLAlchemy 2.0 + `aiomysql`, Pydantic v2, Alembic (3 DBs).
  - Test: `pytest`
  - Lint / Format: `ruff check . && ruff format --check .`
- **Frontend Web (`cd frontend-web`):** Next.js 16.4 App Router, React 19, TypeScript 5, Vitest (colocated `*.test.ts(x)` files).
  - Test: `npm test`
  - Typecheck: `npx tsc --noEmit`
  - Lint: `npm run lint`
  - Build: `npm run build`
- **Infrastructure (repo root):**
  - Compose: `docker compose config -q`, `docker compose --profile with-db config -q`, `docker compose --profile demo config -q`, `docker compose --profile tunnel config -q`, `docker compose -f docker-compose.yml -f docker-compose.public.yml config -q`
  - Shell syntax: `bash -n scripts/devops/deploy.sh scripts/devops/verify-local-package.sh docker/mariadb/01-init-dbs.sh backend/docker-entrypoint.sh`

---

## 4. Project Structure & Module Boundaries

- **Auth & Tenant Isolation (`backend/api/v1/{enterprises,branches,stock,articles,reports,users}.py`, `backend/api/middlewares/tenant_auth.py`, `backend/adapters/repositories/stock_repository.py`, `backend/app/users/services.py`):**
  - Protect enterprise/branch CRUD with `RoleChecker(["administrador"])` and strict tenant ownership checks.
  - Eliminate silent `tenant_id=1` / `branch_id=1` fallbacks when JWT claims are missing; reject malformed/missing tenant claims with `401 Unauthorized`.
  - Enforce branch ownership on `/api/v1/stock/*` for non-admin roles (`auditor`, `supervisor`), reject mixed-branch `/audit/batch` atomically with `403 Forbidden`, reject empty-role login with `403 Forbidden`, and pass explicit `(tenant_id, branch_id)` into `StockRepositoryPort.get_stock_positions_batch()`.
- **Unified Active Work Sessions & Effective Stock (`backend/app/work_sessions/services.py`, `backend/adapters/repositories/work_session_repository.py`, `backend/app/movements/{ports,services}.py`, `backend/adapters/repositories/audit_repository.py`, `backend/api/v1/{stock,articles}.py`):**
  - Both read and write paths resolve the active session exclusively via `WorkSessionService.get_or_create_active_session(tenant_id, branch_id, current_dt)` (always filtered by `tenant_id`, `branch_id`, and UTC window derived from `APP_TIMEZONE` local date).
  - `StockLookupService.get_effective_stock()` queries `audit_records` scoped to `active_session_id` (plus `tenant_id`, `branch_id`, `deposit_id`), so prior-day audits never override fresh `db_articles.stock_real`.
  - `AuditRepositoryPort.get_latest_audits_for_articles()` filters by `warehouse_id == deposit_id` in addition to `session_id`.
- **User Provisioning & Production Bootstrap (`backend/api/v1/users.py`, `backend/app/users/{models,ports,services}.py`, `backend/adapters/repositories/user_repository.py`, `backend/scripts/bootstrap_pilot.py`, `backend/migrations/versions_users/`):**
  - Idempotent Alembic migration seeding the 3 canonical roles (`administrador`, `supervisor`, `auditor`) with a non-destructive no-op `downgrade()`.
  - Idempotent production CLI `backend/scripts/bootstrap_pilot.py` (zero calls to `db_articles`) that upserts `db_users.enterprises`, `db_users.branches` (with explicit `id_branch == ERP id_sucursal` per ADR-0003), `db_analytics.record_tenants` (upserting any migration-seeded row cleanly), and the first active `administrador` user.
  - Admin-only `POST /api/v1/users` endpoint creating `administrador`, `supervisor`, or `auditor` users in the caller's `tenant_id`, enforcing **global** case-insensitive email uniqueness (`409 Conflict`) so unauthenticated login never hits `MultipleResultsFound`.
- **Web Application (`frontend-web/`):**
  - Persist `tenant_id` and `branch_id` into `DataContext` user state; omit hardcoded `id_deposito: 1` so backend `DEFAULT_DEPOSIT_ID` applies.
  - Wire `"Nuevo Usuario"` modal on `/users` to `POST /api/v1/users`; remove `getMockLastActive()` fake timestamps and hardcoded fake `/dashboard` fallback metrics.
  - Call `notFound()` in `/debug` when `process.env.NODE_ENV === "production"`.
  - Fetch authoritative theoretical stock in `/audit` via `GET /api/v1/stock/position` and update `/reports` export button to `"Exportar CSV"` exporting RFC-4180 `.csv`.
  - Keep existing `useCameraPermissions.ts` HTTPS Secure Context guard passing regression tests.
- **Infrastructure & Ops (`docker-compose.yml`, `.env.example`, `backend/docker-entrypoint.sh`, `docker/mariadb/01-init-dbs.sh`, `scripts/devops/verify-local-package.sh`, `docs/deploy/local-onpremise-runbook.md`):**
  - Forward `CORS_ORIGINS`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `APP_TIMEZONE`, `DEFAULT_DEPOSIT_ID`, and `DB_NAME_*` in `x-backend-env`.
  - Enforce fail-fast read-only protection for `db_articles` when `ARTICLES_DATABASE_URL` is set (both in `backend/docker-entrypoint.sh` and `verify-local-package.sh`, even when `RUN_MIGRATIONS_ARTICLES` is unset).
  - Fail fast in `01-init-dbs.sh` when `MARIADB_APP_PASSWORD` is empty; align `verify-local-package.sh` `SECRET_KEY` validation with `backend/api/main.py` (`INSECURE_SECRET_KEYS` + min 32 chars).

---

## 5. Code Style & Contract Snippets

```python
# POST /api/v1/users (Admin only — tenant_id strictly from JWT claims; no new deps)
class UserCreateRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=5, max_length=255)  # regex + strip().lower() validator
    password: str = Field(..., min_length=8, max_length=128)
    branch_id: Optional[int] = Field(default=None, ge=1)
    role: UserRole  # administrador | supervisor | auditor

# Bootstrap CLI contract (idempotent, never touches db_articles)
# Exit codes: 0=success, 2=invalid args/weak password/missing env, 3=DB error, 4=conflict
# python -m backend.scripts.bootstrap_pilot \
#   --tenant-id 1 --tenant-name "Farmacia Central" --pharmacy-code "FARM-001" \
#   --branch-id 1 --branch-name "Sucursal Centro" \
#   --admin-email "admin@empresa.com" --admin-password-env PILOT_ADMIN_PASSWORD
```

---

## 6. Acceptance Criteria (Behavioural & Testable)

- **`S1` (Enterprise & Branch Endpoints Require Admin Auth & Strict Tenant Scope):**
  - **Given:** Unauthenticated callers, non-admin callers (`auditor`/`supervisor`), or an `administrador` of `tenant_id = 1`.
  - **When:** Calling any route under `/api/v1/enterprises` or `/api/v1/branches`.
  - **Then:**
    1. Unauthenticated requests return `401 Unauthorized`; non-admin authenticated requests return `403 Forbidden`.
    2. `GET /api/v1/enterprises` returns only `[Enterprise(tenant_id=1)]` (never other tenants).
    3. `GET/PUT/DELETE /api/v1/enterprises/{tenant_id}` with `tenant_id != 1` returns `403 Forbidden`; `POST /api/v1/enterprises` returns `403 Forbidden` (provisioning is CLI-only).
    4. `GET /api/v1/branches/tenant/{tenant_id}` or `GET/PUT/DELETE /api/v1/branches/{branch_id}` targeting another tenant returns `403 Forbidden`.
    5. `POST /api/v1/branches` enforces `tenant_id == claims["tenant_id"]` (returns `403 Forbidden` if payload specifies another `tenant_id`).

- **`S2` (Cross-Branch Tampering Blocked, No Silent Fallbacks & Explicit Batch/Role Rules):**
  - **Given:** An authenticated `auditor` or `supervisor` with JWT `tenant_id = 1, branch_id = 1`.
  - **When:**
    1. Sending `POST /api/v1/stock/audit` or `GET /api/v1/stock/position` with `id_sucursal = 2`.
    2. Sending `POST /api/v1/stock/audit/batch` containing 1 item for `id_sucursal = 1` and 1 item for `id_sucursal = 2`.
    3. Sending any authenticated request to `/api/v1/stock/*`, `/api/v1/reports/*`, `/api/v1/users/*` with a JWT missing `tenant_id`.
    4. Authenticating a user whose `roles` list is empty.
  - **Then:**
    1. Returns `403 Forbidden` and persists zero audit records.
    2. Rejects the **entire batch atomically** with `403 Forbidden` and persists zero audit records.
    3. Returns `401 Unauthorized` (never silently defaults `tenant_id` to `1`).
    4. Login returns `403 Forbidden` (never escalates to `"administrador"`).
    5. `TenantAuthMiddleware` leaves `sucursal_id` unset (`None`) when JWT `branch_id` is `None`; `StockRepositoryPort.get_stock_positions_batch(tenant_id, branch_id, deposit_id, article_ids)` uses explicit parameters rather than `ContextVar` fallbacks.

- **`S3` (Unified Active Session on Read & Write, Session-Scoped Effective Stock & Deposit Filter):**
  - **Given:** Article `A1` has `db_articles.stock_real = 60` in Deposit `1`, an audit record from **yesterday's** session with `audit_quantity = 10` in Deposit `1`, and **no** dashboard/catalog request has been made today.
  - **When:**
    1. Calling `GET /api/v1/stock/position?id_articulo=A1` today.
    2. Registering an audit via `POST /api/v1/stock/audit` today before any `/stock/kpis` or `/articles` call.
    3. Querying `get_latest_audits_for_articles(session_id, deposit_id=2, article_ids=["A1"])` after `A1` was audited in Deposit `1` in today's session.
  - **Then:**
    1. `GET /api/v1/stock/position` returns `stock_real = 60` (ignoring yesterday's audit).
    2. `POST /api/v1/stock/audit` creates today's `WorkSession` via `get_or_create_active_session(tenant_id, branch_id, now)` and attaches the new `AuditRecord` to **today's** session (never yesterday's), computing `delta_stock` against `60`.
    3. `get_latest_audits_for_articles(..., deposit_id=2, ...)` returns `{}` (zero cross-deposit contamination).

- **`S4` (Local-Timezone Daily Work Sessions Stored in UTC):**
  - **Given:** `APP_TIMEZONE=America/Argentina/Buenos_Aires` (`UTC-3`).
  - **When:** Calling `WorkSessionService.get_or_create_active_session(tenant_id=1, branch_id=1, current_dt=...)` at `2026-12-01T23:30:00Z` (`20:30` local) and at `2026-12-02T01:30:00Z` (`22:30` local), and then at `2026-12-02T03:05:00Z` (`00:05` local on Dec 2).
  - **Then:**
    1. The first two calls return the **exact same** `WorkSession` with `opened_at = 2026-12-01 03:00:00` (naive UTC) and `closed_at = 2026-12-02 02:59:59` (naive UTC, whole-second precision matching MariaDB `DATETIME`).
    2. The third call creates a **new** `WorkSession` for local date `2026-12-02` (`opened_at = 2026-12-02 03:00:00` UTC).
    3. Lookup queries filter by `tenant_id`, `branch_id`, and `opened_at <= now_utc <= closed_at`.

- **`S5` (Canonical Roles Migration & Idempotent Pilot Bootstrap CLI):**
  - **Given:** Fresh migrated `db_users` and `db_analytics` databases (including migration `b1c2d3e4f5a6`'s default `record_tenants(1, 'Default Tenant', 'FARMA-000')`), with `db_articles` unreachable/unconfigured.
  - **When:** Running `alembic -c backend/migrations/alembic_users.ini upgrade head`, then executing `python -m backend.scripts.bootstrap_pilot` twice with valid arguments (`--tenant-id`, `--branch-id`, `--pharmacy-code`, `--admin-email`, `--admin-password-env`).
  - **Then:**
    1. `db_users.roles` contains `administrador`, `supervisor`, `auditor`; running `alembic downgrade -1` is a safe no-op that does NOT delete existing `roles` or `user_roles`.
    2. First CLI run upserts `enterprises(tenant_id)`, `branches(id_branch, tenant_id)`, `record_tenants(tenant_id, pharmacy_code)`, and the active `administrador` user with bcrypt hash; exits `0`.
    3. Second CLI run is idempotent (no duplicate rows, exits `0`).
    4. Zero connections or queries are made to `db_articles`.
    5. Invalid/weak password (`< 8` chars) or missing password env var exits `2`; DB connection failure exits `3`; conflicting `pharmacy_code` belonging to a different `tenant_id` exits `4`.

- **`S6` (Admin User Creation API with Global Email Uniqueness & Web Modal):**
  - **Given:** An authenticated `administrador` in `tenant_id = 1, branch_id = 1`.
  - **When:** Submitting `POST /api/v1/users` with `first_name`, `last_name`, `email`, `password` (`>= 8` chars), `role` (`administrador | supervisor | auditor`), and optional `branch_id`.
  - **Then:**
    1. Returns `201 Created` with `UserResponse` (never exposing `password_hash`); the created user can immediately log in via `POST /api/v1/auth/login`.
    2. If `email` (case-insensitive) already exists in **any** tenant, returns **exact `409 Conflict`** and persists nothing.
    3. If caller is non-admin, returns `403 Forbidden`. If `branch_id` belongs to another tenant or does not exist, returns `404 Not Found`. If `branch_id` is omitted and caller has `branch_id = None`, returns `400 Bad Request`.
    4. On Web `/users`, clicking `"Nuevo Usuario"` opens `CreateUserModal`, validates required fields + password `>= 8` chars, calls `POST /api/v1/users`, surfaces `409` duplicate email errors cleanly, and refreshes the table on `201`.

- **`S7` (Web Production Cleanup, User Context, Audit Position & CSV Export):**
  - **Given:** `frontend-web/` configured with `NEXT_PUBLIC_DATA_SOURCE=api`.
  - **When:**
    1. Logging in via `ApiDataClient.login()`: `DataContext` user state exposes `tenant_id` and `branch_id` decoded from JWT.
    2. Loading `/dashboard` as `auditor`/`supervisor` with empty in-memory logs: displays real KPI data (or `0`/empty state), **never** hardcoded `28`, `87`, `"Paracetamol 500mg"`, or `"Desde 08:30 AM"`.
    3. Loading `/users`: no fake `getMockLastActive()` strings are rendered.
    4. Rendering `/debug` when `process.env.NODE_ENV === "production"`: invokes Next.js `notFound()`.
    5. Auditing an article on `/audit`: calls `GET /api/v1/stock/position` for authoritative `stock_real` and omits hardcoded `id_deposito: 1` (relying on backend `DEFAULT_DEPOSIT_ID`).
    6. Clicking `"Exportar CSV"` on `/reports`: downloads a `.csv` file with headers and rows for the active report tab (`shrinkage`, `goods_received`, or `net_balance`).
    7. Existing `useCameraPermissions.test.ts` HTTPS Secure Context tests continue passing.

- **`S8` (Docker Compose Env Forwarding, Read-Only `db_articles` Guard & Script Hardening):**
  - **Given:** `.env` with `CORS_ORIGINS`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `APP_TIMEZONE`, `DEFAULT_DEPOSIT_ID`, `DB_NAME_*`, and `ARTICLES_DATABASE_URL`.
  - **When:** Rendering `docker compose config`, running `backend/docker-entrypoint.sh`, `docker/mariadb/01-init-dbs.sh`, and `scripts/devops/verify-local-package.sh`.
  - **Then:**
    1. Rendered `docker compose config` includes `CORS_ORIGINS`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `APP_TIMEZONE`, `DEFAULT_DEPOSIT_ID`, `DB_NAME_ARTICLES`, `DB_NAME_USERS`, `DB_NAME_ANALYTICS` in `backend.environment`.
    2. `backend/docker-entrypoint.sh` exits non-zero (refuses to start) if `ARTICLES_DATABASE_URL` is non-empty and `RUN_MIGRATIONS_ARTICLES` is NOT explicitly `"false"` (catching both `true` and unset).
    3. `docker/mariadb/01-init-dbs.sh` exits non-zero if `MARIADB_APP_PASSWORD` is empty.
    4. `scripts/devops/verify-local-package.sh` exits non-zero if `SECRET_KEY` is in `{"", "changeme", "changeme_secret_key", "secret"}` or `< 32` chars, OR if `ARTICLES_DATABASE_URL` is non-empty and `RUN_MIGRATIONS_ARTICLES` is not `"false"`.
    5. `.env.example` documents `APP_TIMEZONE`, `DEFAULT_DEPOSIT_ID`, and `RUN_MIGRATIONS_ARTICLES=false` for hybrid mode; `docs/deploy/local-onpremise-runbook.md` documents `bootstrap_pilot.py` and HTTPS setup for web camera scanning.

---

## 7. Risks, Edge Cases & Failure Modes

- **Deploy-Day Timezone Transition:** Because `S4` queries `opened_at <= now_utc <= closed_at`, any pre-existing UTC-dated `OPEN` session from before deploy day naturally expires at `23:59:59 UTC` (`20:59:59` local); on the next shift, `get_or_create_active_session` creates the new local-aligned UTC window cleanly.
- **Container `tzdata` Availability:** `python:3.12-slim` may omit system `/usr/share/zoneinfo`. `backend/requirements.txt` will add `tzdata` (flagged in `§9 Ask First`) so `zoneinfo.ZoneInfo("America/Argentina/Buenos_Aires")` works deterministically in slim containers and CI.
- **Role Masking Invariant:** All touched routes (`/api/v1/stock/*`, `/api/v1/articles/*`, `/api/v1/reports/*`) must preserve structural omission of `pcio_com_siva`, `monto_valorizado`, and `applied_unit_cost` for `supervisor` and `auditor`.
- **Phase 2 Multi-Branch Debt:** Explicitly documented in `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md` (when Branch 2..N are added with separate ERP DBs, introduce `erp_branch_id` + per-branch `db_articles` pool registry).

---

## 8. Testing Strategy

- **Backend (`cd backend && pytest && ruff check . && ruff format --check .`):**
  - New API tests for `enterprises` and `branches` auth/RBAC/tenant isolation (`S1`).
  - Cross-branch `403`, atomic batch rejection, missing-claim `401`, empty-role `403`, and explicit-arg `get_stock_positions_batch` tests (`S2`).
  - Write-before-dashboard active session test, prior-session isolation test, deposit isolation test, and `UTC-3` boundary tests (`S3`, `S4`).
  - Migration upgrade + no-op downgrade test + `bootstrap_pilot.py` idempotency & exit-code tests (`S5`).
  - `POST /api/v1/users` happy path + login roundtrip, global `409` duplicate email, `403`/`404`/`400` error paths (`S6`).
- **Frontend Web (`cd frontend-web && npm test && npx tsc --noEmit && npm run lint && npm run build`):**
  - Colocated Vitest tests for `CreateUserModal` & `/users` (`S6`), `ApiDataClient` JWT user fields, `/dashboard` no-fake-data, `/debug` `notFound()` in production, `/audit` `/api/v1/stock/position` call, `/reports` CSV export, and `useCameraPermissions.test.ts` regression (`S7`).
- **Infrastructure (`repo root`):**
  - `docker compose config` assertions for all profiles (`default`, `with-db`, `demo`, `tunnel`, `public`) + shell harness tests asserting non-zero exit codes for `01-init-dbs.sh`, `docker-entrypoint.sh`, and `verify-local-package.sh` (`S8`).

---

## 9. Boundaries & Out of Scope

- **In Scope:** `S1`–`S8` and `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md`.
- **Out of Scope (Phase 2):** Multi-branch Web selector UI, multi-deposit UI/API, per-branch `db_articles` connection registry, per-engine TLS split, `FULLTEXT` search rewrite.
- **Ask First (Explicit Approval Requested With This Spec):**
  1. Adding `tzdata` to `backend/requirements.txt` so `zoneinfo.ZoneInfo` works reliably inside `python:3.12-slim` containers (needed for `S4`). *(Zero other new dependencies — email validation uses Pydantic regex validator, no `email-validator` needed.)*
  2. Adding one Alembic revision in `backend/migrations/versions_users/` to seed canonical roles (`S5`).

---

## 10. Open Questions

- [x] `Q1:` Approved adding `tzdata` to `backend/requirements.txt` for deterministic `America/Argentina/Buenos_Aires` timezone support in Docker.
- [x] `Q2:` For in-person demo & \$0 HTTPS web camera scanning, document **Cloudflare Quick Tunnel** (`cloudflared tunnel --url http://proxy:8080`) + `http://localhost:8080` offline fallback as primary demo flow, alongside Named Tunnel / Tailscale for permanent branch server install.
