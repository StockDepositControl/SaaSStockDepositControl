# Implementation Tasks: Single-Branch Pilot Readiness

- **Spec Reference:** `specs/pilot-single-branch-readiness/spec.md` (`Status` must be `Approved` before execution)
- **ADR Reference:** `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md`
- **Delivery Strategy:** Vertical slices (`<= 400` authored changed lines per commit), TDD (`Red -> Green -> Refactor`), dependency-ordered.
- **Overall Risk Tier:** `Tier 3 (Critical)` — requires cross-vendor adversarial diff audit after build.

---

## Task Breakdown

### `T1`: Harden Enterprise & Branch RBAC + Strict Tenant Isolation
- **Covers Spec IDs:** `S1`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `high (Tier 3: auth, RBAC, public API contracts)`
- **Target Modules / Files:**
  - `backend/api/v1/enterprises.py`
  - `backend/api/v1/branches.py`
  - `backend/tests/api/test_enterprises_routes.py` (new)
  - `backend/tests/api/test_branches_routes.py` (new)
- **Acceptance Criteria:**
  - [ ] RED tests written and observed failing for `S1` (`401` unauthenticated, `403` non-admin, tenant-scoped `GET /enterprises`, `403` `POST /enterprises`, cross-tenant `403` on enterprises & branches, `POST /branches` tenant match).
  - [ ] Minimal implementation passes GREEN with zero regressions.
- **Verification Command:** `cd backend && pytest tests/api/test_enterprises_routes.py tests/api/test_branches_routes.py && ruff check . && ruff format --check .`
- **Status:** `[x] done (commit: b6857b5)`

---

### `T2`: Block Cross-Branch Tampering, Remove Silent Claim Fallbacks & Fix Empty-Role Escalation
- **Covers Spec IDs:** `S2`
- **Dependencies:** `T1`
- **Route:** `inline`
- **Risk Tier:** `high (Tier 3: tenant_auth middleware, auth service, stock/reports/users/articles APIs)`
- **Target Modules / Files:**
  - `backend/api/middlewares/tenant_auth.py`
  - `backend/app/users/services.py`
  - `backend/api/v1/stock.py`
  - `backend/api/v1/reports.py`
  - `backend/api/v1/users.py`
  - `backend/api/v1/articles.py`
  - `backend/adapters/repositories/stock_repository.py`
  - `backend/app/movements/ports.py`
  - `backend/app/movements/services.py`
  - `backend/tests/api/` & `backend/tests/unit/`
- **Acceptance Criteria:**
  - [ ] RED tests written and observed failing for `S2` (cross-branch `403` on single audit & stock position, atomic `403` on mixed-branch batch, `401` on missing `tenant_id` claim, `403` on empty-role login, middleware `branch_id=None` leaves `sucursal_id=None`, explicit `(tenant_id, branch_id)` in `get_stock_positions_batch`).
  - [ ] Minimal implementation passes GREEN and preserves existing RBAC/masking tests.
- **Verification Command:** `cd backend && pytest tests/api/ tests/unit/ && ruff check . && ruff format --check .`
- **Status:** `[x] done (commit: 1f44b2c)`

---

### `T3`: Unify Active Work Sessions (Local TZ -> UTC), Session-Scoped Effective Stock & Deposit Filter
- **Covers Spec IDs:** `S3`, `S4`
- **Dependencies:** `T2`
- **Route:** `inline`
- **Risk Tier:** `high (Tier 3: public /stock & /articles contracts, stock accuracy, requirements.txt)`
- **Target Modules / Files:**
  - `backend/requirements.txt` (`tzdata`, pending `Q1` approval)
  - `backend/app/work_sessions/services.py`
  - `backend/adapters/repositories/work_session_repository.py`
  - `backend/app/movements/ports.py`
  - `backend/app/movements/services.py`
  - `backend/adapters/repositories/audit_repository.py`
  - `backend/api/v1/stock.py` (configurable `DEFAULT_DEPOSIT_ID` + unified session resolver)
  - `backend/api/v1/articles.py` (configurable `DEFAULT_DEPOSIT_ID`)
  - `backend/tests/unit/` & `backend/tests/db/`
- **Acceptance Criteria:**
  - [ ] RED tests written and observed failing for `S3` (audit before dashboard visit lands in today's session; prior-day audit does not override fresh `db_articles.stock_real`; deposit filter isolates `warehouse_id`) and `S4` (`America/Argentina/Buenos_Aires` `23:30Z` & `01:30Z` share one UTC-bounded session; `03:05Z` opens next day).
  - [ ] Minimal implementation passes GREEN across full backend suite.
- **Verification Command:** `cd backend && pytest && ruff check . && ruff format --check .`
- **Status:** `[x] done (commit: 6e4d88b)`

---

### `T4`: Canonical Roles Migration & Idempotent Pilot Bootstrap CLI
- **Covers Spec IDs:** `S5`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `high (Tier 3: db_users Alembic migration + production provisioning CLI)`
- **Target Modules / Files:**
  - `backend/migrations/versions_users/<rev>_seed_canonical_roles.py` (new, no-op `downgrade()`)
  - `backend/scripts/bootstrap_pilot.py` (new)
  - `backend/tests/db/test_bootstrap_pilot.py` (new)
- **Acceptance Criteria:**
  - [ ] RED tests written and observed failing for `S5` (roles seeded, safe no-op downgrade, `bootstrap_pilot` upserts enterprise + branch + `record_tenants` + admin user, idempotent re-run exits `0`, zero calls to `db_articles`, exit codes `2`/`3`/`4`).
  - [ ] Minimal implementation passes GREEN.
- **Verification Command:** `cd backend && pytest tests/db/test_bootstrap_pilot.py && ruff check . && ruff format --check .`
- **Status:** `[x] done (commit: b0d18b8)`

---

### `T5`: Backend Admin User Creation (`POST /api/v1/users`) with Global Email Uniqueness
- **Covers Spec IDs:** `S6` (backend)
- **Dependencies:** `T2`, `T4`
- **Route:** `inline`
- **Risk Tier:** `high (Tier 3: user provisioning API, bcrypt hashing, global email uniqueness)`
- **Target Modules / Files:**
  - `backend/app/users/models.py`
  - `backend/app/users/ports.py`
  - `backend/app/users/services.py`
  - `backend/adapters/repositories/user_repository.py`
  - `backend/api/v1/users.py`
  - `backend/tests/api/test_users_routes.py`
- **Acceptance Criteria:**
  - [ ] RED tests written and observed failing for `S6` backend (`201 Created` + login roundtrip, global case-insensitive `409 Conflict`, `403` non-admin, `404` invalid/cross-tenant branch, `400` when branch omitted and admin `branch_id=None`, zero new deps).
  - [ ] Minimal implementation passes GREEN.
- **Verification Command:** `cd backend && pytest tests/api/test_users_routes.py && ruff check . && ruff format --check .`
- **Status:** `[x] done (commit: 103c211)`

---

### `T6`: Web User Context, `"Nuevo Usuario"` Modal & `/users` + `/dashboard` Fake-Data Removal
- **Covers Spec IDs:** `S6` (web), `S7` (1–3)
- **Dependencies:** `T5`
- **Route:** `inline`
- **Risk Tier:** `medium (web user management & operator dashboard accuracy)`
- **Target Modules / Files:**
  - `frontend-web/lib/ports/DataClientPort.ts`
  - `frontend-web/lib/adapters/ApiDataClient.ts`
  - `frontend-web/lib/context/ApiDataContext.tsx`
  - `frontend-web/lib/mocks/MockDataContext.tsx`
  - `frontend-web/components/users/CreateUserModal.tsx` (new)
  - `frontend-web/components/users/CreateUserModal.test.tsx` (new)
  - `frontend-web/app/users/page.tsx`
  - `frontend-web/app/dashboard/page.tsx`
  - `frontend-web/app/dashboard/page.test.tsx` (new/updated)
- **Acceptance Criteria:**
  - [ ] RED Vitest tests written and observed failing for `tenant_id`/`branch_id` persistence in user context, `CreateUserModal` validation + submission + `409` error handling, and removal of hardcoded fake dashboard metrics and `getMockLastActive()`.
  - [ ] Minimal implementation passes GREEN.
- **Verification Command:** `cd frontend-web && npm test && npx tsc --noEmit && npm run lint`
- **Status:** `[x] done (commit: 0e9ea65)`

---

### `T7`: Web `/debug` Production Guard, `/audit` Stock Position Lookup & `/reports` CSV Export
- **Covers Spec IDs:** `S7` (4–7)
- **Dependencies:** `T3`, `T6`
- **Route:** `inline`
- **Risk Tier:** `medium (web production security, audit accuracy & report export)`
- **Target Modules / Files:**
  - `frontend-web/app/debug/page.tsx`
  - `frontend-web/app/debug/page.test.tsx` (new)
  - `frontend-web/app/audit/page.tsx`
  - `frontend-web/lib/adapters/ApiDataClient.ts` (omit hardcoded `id_deposito: 1`, wire `getStockPosition`)
  - `frontend-web/app/reports/page.tsx`
  - `frontend-web/components/reportes/GlobalFilters.tsx`
  - `frontend-web/lib/utils/csvExport.ts` (new) + `csvExport.test.ts` (new)
- **Acceptance Criteria:**
  - [ ] RED Vitest tests written and observed failing for `/debug` calling `notFound()` in `NODE_ENV=production`, `/audit` using `/api/v1/stock/position` without hardcoded `id_deposito: 1`, and `"Exportar CSV"` generating valid RFC-4180 CSV.
  - [ ] Existing `lib/hooks/useCameraPermissions.test.ts` passes unchanged; `npm run build` succeeds.
- **Verification Command:** `cd frontend-web && npm test && npx tsc --noEmit && npm run lint && npm run build`
- **Status:** `[x] done (commit: 3de1a9b)`

---

### `T8`: Docker Compose Env Forwarding, Read-Only `db_articles` Guard & Pilot Runbook
- **Covers Spec IDs:** `S8`
- **Dependencies:** `T3`, `T4`
- **Route:** `inline`
- **Risk Tier:** `high (Tier 3: docker-compose.yml, docker-entrypoint.sh, docker/mariadb, scripts/devops)`
- **Target Modules / Files:**
  - `docker-compose.yml`
  - `.env.example`
  - `backend/docker-entrypoint.sh`
  - `docker/mariadb/01-init-dbs.sh`
  - `scripts/devops/verify-local-package.sh`
  - `docs/deploy/local-onpremise-runbook.md`
- **Acceptance Criteria:**
  - [ ] Rendered `docker compose config` contains `CORS_ORIGINS`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `APP_TIMEZONE`, `DEFAULT_DEPOSIT_ID`, `DB_NAME_ARTICLES`, `DB_NAME_USERS`, `DB_NAME_ANALYTICS` in `backend.environment`.
  - [ ] Shell verification tests confirm non-zero exit when: (a) `ARTICLES_DATABASE_URL` is set and `RUN_MIGRATIONS_ARTICLES` is unset or `true` (both `docker-entrypoint.sh` and `verify-local-package.sh`), (b) `MARIADB_APP_PASSWORD` is empty (`01-init-dbs.sh`), (c) `SECRET_KEY` is weak or `< 32` chars (`verify-local-package.sh`).
  - [ ] `local-onpremise-runbook.md` documents `bootstrap_pilot.py` and HTTPS camera scanning setup.
- **Verification Command:** `docker compose config -q && docker compose --profile with-db config -q && docker compose --profile demo config -q && docker compose --profile tunnel config -q && docker compose -f docker-compose.yml -f docker-compose.public.yml config -q && bash -n scripts/devops/deploy.sh scripts/devops/verify-local-package.sh docker/mariadb/01-init-dbs.sh backend/docker-entrypoint.sh`
- **Status:** `[x] done (commit: 0f40c6a)`
