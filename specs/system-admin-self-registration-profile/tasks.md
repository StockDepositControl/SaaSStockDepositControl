# Implementation Tasks: System Administrator Role, Simple Username Registration, and User Profile

- **Spec Reference:** `specs/system-admin-self-registration-profile/spec.md` (`Status` must be `Approved` before execution)
- **Delivery Strategy:** Vertical slices (`<= 400` authored changed lines per commit), TDD (`Red -> Green -> Refactor`), dependency-ordered.

---

## Task Breakdown

### `T1`: `db_users` Migration (`username` + nullable profile fields + `administrador_sistema` role) & Seed Compatibility
- **Covers Spec IDs:** `S8`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `high (backend/migrations/**, db_users schema)`
- **Target Modules / Files:**
  - `backend/adapters/repositories/models/users.py`
  - `backend/migrations/versions_users/<rev>_add_username_and_sysadmin_role.py`
  - `backend/scripts/seed.py` (minimal `username` + `administrador_sistema` role compatibility)
  - `backend/scripts/bootstrap_pilot.py` (minimal `username` + `administrador_sistema` role compatibility; never demote existing sysadmin)
  - `backend/tests/db/test_users_migration_username.py` (including MariaDB upgrade/backfill/downgrade guard)
  - `backend/tests/db/test_bootstrap_pilot.py`, `backend/tests/db/test_seed_output.py`
- **Acceptance Criteria:**
  - [x] RED tests fail on migration backfill (colliding local-parts, special chars, short local-parts, downgrade refusal when `email IS NULL`) and seed/bootstrap `username` support.
  - [x] Minimal implementation passes GREEN; `tests/db/` passes completely without breaking `LoginCredentials` (untouched until `T3`).
- **Verification Command:** `cd backend && .venv/bin/pytest tests/db/ && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- **Status:** `[x] done (commits: a1560d1, 64ea993)`

---

### `T2`: Domain User Models, Repository Extensions, and Null-Safe `audited_by` Fallback
- **Covers Spec IDs:** Foundation for `S1`–`S7`, `I5`
- **Dependencies:** `T1`
- **Route:** `inline`
- **Risk Tier:** `high (backend/app/users/, repository transaction locking)`
- **Target Modules / Files:**
  - `backend/app/users/models.py` (`UserRole.ADMINISTRADOR_SISTEMA`, `username` + nullable `email`/`first_name`/`last_name` on `UserBase`/`UserResponse`, bcrypt 72-byte validator)
  - `backend/app/users/ports.py`
  - `backend/adapters/repositories/user_repository.py` (`get_by_username`, `get_password_hash_by_username`, `get_password_hash_by_id`, `exists_by_username_globally`, `count_users_with_role` + `FOR UPDATE` tenant lock, `update_branch`, `update_credentials`, `get_default_tenant_id`, `count_pending_auditors`)
  - `backend/app/articles/orchestrator.py` (fallback to `username` when `first_name`/`last_name` are null)
  - `backend/tests/adapters/test_user_repository.py`
- **Acceptance Criteria:**
  - [x] RED tests cover all new repository methods, `FOR UPDATE` singleton lock path, and `orchestrator.py` null-name fallback.
  - [x] Implementation passes GREEN; existing `tests/domain/` and `tests/api/` still pass.
- **Verification Command:** `cd backend && .venv/bin/pytest tests/adapters/test_user_repository.py tests/domain/ && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- **Status:** `[x] done (commits: 215391d, 6f16549)`

---

### `T3`: Username Login & Public Self-Registration (`POST /api/v1/auth/login`, `POST /api/v1/auth/register`)
- **Covers Spec IDs:** `S4`, `S5` (login & registration)
- **Dependencies:** `T2`
- **Route:** `inline`
- **Risk Tier:** `high (backend/api/v1/auth.py, exception handlers)`
- **Target Modules / Files:**
  - `backend/app/exceptions.py` (`ServiceUnavailableException`, `TooManyRequestsException` or equivalent)
  - `backend/api/exception_handlers.py` (map `503` and `429`)
  - `backend/app/users/models.py` (`LoginCredentials` -> `username`, `UserRegisterRequest`)
  - `backend/app/users/services.py` (`AuthService.authenticate` with dummy bcrypt anti-enumeration + `403` inactive; `AuthService.register` with `DEFAULT_TENANT_ID`, `PUBLIC_REGISTRATION_ENABLED`, `MAX_PENDING_USERS_PER_TENANT`)
  - `backend/api/v1/auth.py`
  - `backend/tests/domain/test_auth_service.py`
  - `backend/tests/api/test_auth_routes.py`
- **Acceptance Criteria:**
  - [x] RED tests assert exact status codes (`201`, `200`, `400` identical on unknown/wrong password, `403` inactive / disabled, `409` duplicate, `422` mismatch & >72 UTF-8 bytes, `429` pending cap, `503` unresolvable tenant).
  - [x] Implementation passes GREEN.
- **Verification Command:** `cd backend && .venv/bin/pytest tests/domain/test_auth_service.py tests/api/test_auth_routes.py && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- **Status:** `[x] done (commits: 6de1759, 3fb4c79)`

---

### `T4`: Self-Service Profile API (`GET /api/v1/profile`, `PATCH /api/v1/profile/credentials`)
- **Covers Spec IDs:** `S7`
- **Dependencies:** `T3`
- **Route:** `inline`
- **Risk Tier:** `high (credential rotation, JWT refresh, mass-assignment protection)`
- **Target Modules / Files:**
  - `backend/app/users/models.py` (`UserProfileResponse`, `ProfileCredentialsUpdateRequest` with `extra="forbid"`, `ProfileCredentialsUpdateResponse`)
  - `backend/app/users/services.py` (`AuthService.get_profile`, `AuthService.update_profile_credentials`)
  - `backend/api/v1/profile.py`
  - `backend/api/main.py`
  - `backend/tests/domain/test_auth_service.py`
  - `backend/tests/api/test_profile_routes.py`
- **Acceptance Criteria:**
  - [x] RED tests assert `GET /api/v1/profile` DB reload + `403` on inactive user, `PATCH /api/v1/profile/credentials` `400` on wrong `current_password` (never `401`), `409` on duplicate username, `422` on empty update / missing confirmation / extra fields / >72 bytes, no-op on unchanged username, and fresh JWT from DB state.
  - [x] Implementation passes GREEN.
- **Verification Command:** `cd backend && .venv/bin/pytest tests/domain/test_auth_service.py tests/api/test_profile_routes.py && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- **Status:** `[x] done (commit: f4d565f)`

---

### `T5`: Exclusive `administrador_sistema` RBAC, Singleton Guard, Branch Assignment & Fail-Closed Audit Scope
- **Covers Spec IDs:** `S1`, `S2`, `S3`, `S5` (fail-closed audit), `S6`
- **Dependencies:** `T4`
- **Route:** `inline`
- **Risk Tier:** `high (RBAC, users/branches/enterprises/stock routers, financial separation)`
- **Target Modules / Files:**
  - `backend/app/users/services.py` (`UserService` singleton lock, branch-required-before-activation, `update_branch`)
  - `backend/api/v1/users.py` (`administrador_sistema` only + `PATCH /{user_id}/branch`)
  - `backend/api/v1/branches.py` (per-method RBAC + `409` on delete with active `supervisor`/`auditor`)
  - `backend/api/v1/enterprises.py` (per-method RBAC: `GET` for `administrador_sistema`/`administrador`; `POST/PUT/DELETE` -> `403`)
  - `backend/api/v1/stock.py` (read-only includes `administrador_sistema` masked; audit writes fail closed `403` if `branch_id` missing)
  - `backend/tests/domain/test_user_service.py`
  - `backend/tests/api/test_users_routes.py`
  - `backend/tests/api/test_rbac_financial_separation.py`
- **Acceptance Criteria:**
  - [x] RED tests assert full RBAC matrix (Section 4), singleton invariant (`409`), self-protection (`400`), branch-before-activation (`400`), branch deletion conflict (`409`), fail-closed audit writes (`403`), and financial masking on `/articles`, `/stock/kpis`, `/stock/position`, `/reports/**`.
  - [x] Full backend test suite + ruff pass with zero errors.
- **Verification Command:** `cd backend && .venv/bin/pytest && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- **Status:** `[x] done (commits: 0f8ca0b, 0b9d2c0)`

---

### `T6`: Operator SysAdmin Provision/Transfer CLI (`backend/scripts/manage_sysadmin.py`)
- **Covers Spec IDs:** `S1` (upgrade provisioning & transfer)
- **Dependencies:** `T5`
- **Route:** `inline`
- **Risk Tier:** `high (identity bootstrap/transfer CLI)`
- **Target Modules / Files:**
  - `backend/scripts/manage_sysadmin.py`
  - `backend/tests/db/test_manage_sysadmin.py`
- **Acceptance Criteria:**
  - [x] RED tests verify create, promote, transfer (`--transfer-demote-to`), idempotent rerun, exit codes `0/2/3/4`, and upgraded-DB scenario (DB with only `administrador` -> exactly 1 active `administrador_sistema`).
  - [x] Full backend test suite + ruff pass.
- **Verification Command:** `cd backend && .venv/bin/pytest tests/db/test_manage_sysadmin.py && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- **Status:** `[x] done (commit: 66dbe6d)`

---

### `T7`: Frontend Data Contracts, JWT/Role Mappers, and Null-Safe User Mapping
- **Covers Spec IDs:** `S9` (data layer), `I5`
- **Dependencies:** `T5`
- **Route:** `inline`
- **Risk Tier:** `medium (frontend auth/session contracts)`
- **Target Modules / Files:**
  - `frontend-web/lib/types/domain.ts`
  - `frontend-web/lib/types/api.ts`
  - `frontend-web/lib/utils/jwt.ts`
  - `frontend-web/lib/adapters/mappers.ts` (null-safe fallback to `username`)
  - `frontend-web/lib/ports/DataClientPort.ts`
  - `frontend-web/lib/adapters/ApiDataClient.ts`
  - `frontend-web/lib/context/DataContext.tsx`
  - `frontend-web/lib/context/ApiDataContext.tsx`
  - `frontend-web/lib/mocks/MockDataContext.tsx`, `frontend-web/lib/mocks/seed-data.ts`
  - `frontend-web/lib/utils/jwt.test.ts`, `frontend-web/lib/adapters/mappers.test.ts`, `frontend-web/lib/adapters/ApiDataClient.test.ts`
- **Acceptance Criteria:**
  - [x] RED tests cover `ADMINISTRADOR_SISTEMA` JWT mapping, null `email`/`first_name`/`last_name` mapping, `login(username, password)`, `register`, `getProfile`, `updateProfileCredentials` (token refresh without logout), `getBranches`, `updateUserBranch`.
  - [x] Implementation passes GREEN (`npm test`, `npx tsc --noEmit`).
- **Verification Command:** `cd frontend-web && npm test && npx tsc --noEmit`
- **Status:** `[x] done (commit: 12df6cd)`

---

### `T8`: Frontend Login (`/login`) and Simple Self-Registration (`/register`)
- **Covers Spec IDs:** `S4`, `S5`, `S9` (flows 1 & 2)
- **Dependencies:** `T7`
- **Route:** `inline`
- **Risk Tier:** `medium (frontend auth forms)`
- **Target Modules / Files:**
  - `frontend-web/app/login/page.tsx`
  - `frontend-web/components/auth/LoginForm.tsx`
  - `frontend-web/app/register/page.tsx`
  - `frontend-web/components/auth/RegisterForm.tsx`
  - `frontend-web/components/auth/LoginForm.test.tsx`
  - `frontend-web/components/auth/RegisterForm.test.tsx`
- **Acceptance Criteria:**
  - [x] RED tests verify username input + `/register` link in `LoginForm`, and password-confirmation validation + pending-activation message in `RegisterForm`.
  - [x] Implementation passes GREEN.
- **Verification Command:** `cd frontend-web && npx vitest run components/auth/ && npx tsc --noEmit`
- **Status:** `[x] done (commit: 79d2e2a)`

---

### `T9`: Frontend SysAdmin Users (`/users`), Profile (`/profile`), Sidebar, TopBar, StatusBadge & `/audit` Guard
- **Covers Spec IDs:** `S1`, `S2`, `S6`, `S7`, `S9` (flows 3, 4 & 5)
- **Dependencies:** `T8`
- **Route:** `inline`
- **Risk Tier:** `medium (frontend RBAC UI & profile management)`
- **Target Modules / Files:**
  - `frontend-web/components/layout/Sidebar.tsx`, `Sidebar.test.tsx`
  - `frontend-web/components/layout/TopBar.tsx`
  - `frontend-web/components/ui/StatusBadge.tsx`
  - `frontend-web/app/audit/page.tsx`, `app/audit/page.test.tsx`
  - `frontend-web/app/users/page.tsx`, `app/users/page.test.tsx`, `components/users/CreateUserModal.tsx`, `CreateUserModal.test.tsx`
  - `frontend-web/app/profile/page.tsx`, `app/profile/page.test.tsx`
- **Acceptance Criteria:**
  - [x] RED tests verify role visibility matrix in `Sidebar`, `"Administrador de sistema"` badge in `TopBar`/`StatusBadge`, direct `/audit` redirect for `ADMINISTRADOR_SISTEMA`, `/users` branch dropdown + locked sysadmin badge + sysadmin-only guard, and `/profile` view + credential update (no logout on `400`).
  - [x] Full frontend verification (`npm test`, `npx tsc --noEmit`, `npm run lint`, `npm run build`) passes.
- **Verification Command:** `cd frontend-web && npm test && npx tsc --noEmit && npm run lint && npm run build`
- **Status:** `[x] done (commits: 7e0c7dc, 9c1437e)`

---

### `T10`: Infrastructure Env Wiring, Demo Script Alignment, Runbook & ADR-0005
- **Covers Spec IDs:** `S1`, `S4`, `S8` (ops & docs)
- **Dependencies:** `T6`, `T9`
- **Route:** `inline`
- **Risk Tier:** `high (docker-compose.yml, scripts/devops/demo.sh — Ask First)`
- **Target Modules / Files:**
  - `docker-compose.yml`, `.env.example` (wire `DEFAULT_TENANT_ID`, `PUBLIC_REGISTRATION_ENABLED`, `MAX_PENDING_USERS_PER_TENANT`)
  - `scripts/devops/demo.sh` (update login sheet for username + `sysadmin` account)
  - `docs/deploy/local-onpremise-runbook.md` (pre-upgrade backup + `manage_sysadmin.py` upgrade step)
  - `docs/adr/0005-system-admin-username-auth-and-profile.md`
- **Acceptance Criteria:**
  - [x] `docker compose config -q` (and profiles), `bash -n scripts/devops/demo.sh`, and existing demo script tests pass.
  - [x] ADR-0005 and Engram decision record saved.
- **Verification Command:** `docker compose config -q && docker compose --profile with-db config -q && bash -n scripts/devops/demo.sh`
- **Status:** `[x] done (commit: e1fa228)`
