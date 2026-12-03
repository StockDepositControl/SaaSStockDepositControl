# Implementation Tasks: Pre-Pilot Security, Observability & Demo Isolation Hardening

- **Spec Reference:** `specs/pre-pilot-hardening/spec.md` (`Status` must be `Approved` before execution)
- **Delivery Strategy:** Vertical slices (`<= 400` changed lines per commit), TDD (`Red -> Green -> Refactor`), dependency-ordered.

---

## Task Breakdown

### `T1`: Atomic Multi-Tenant Context Binding, `request.state` & `finally` Reset (`S1`)
- **Covers Spec IDs:** `S1`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `high (touches backend/adapters/database/multi_tenant.py and backend/api/middlewares/tenant_auth.py)`
- **Target Modules / Files:**
  - `backend/adapters/database/multi_tenant.py`
  - `backend/api/middlewares/tenant_auth.py`
  - `backend/tests/api/test_tenant_auth_middleware.py`
- **Acceptance Criteria:**
  - [x] RED tests written in `backend/tests/api/test_tenant_auth_middleware.py` covering `bool` claim rejection, `user_id`/`id_usuario` precedence & conflict, atomic `(None, None, None)` binding on malformed claims, `request.state.tenant_id`/`branch_id`, `finally` reset on return & exception, case-insensitive `Bearer` parsing, and sequential request isolation.
  - [x] `bind_request_context` / `reset_request_context` implemented with `ContextVar.reset(token)` preserving existing `get_*`/`set_*` API.
  - [x] `TenantAuthMiddleware` implements `S1` and passes all existing `test_s2_tenant_branch_hardening.py` tests.
- **Verification Command:** `cd backend && source .venv/bin/activate && pytest tests/api/test_tenant_auth_middleware.py tests/api/test_s2_tenant_branch_hardening.py && ruff check . && ruff format --check .`
- **Status:** `[x] done` — commit `f3f4771` — 42 passed (`test_tenant_auth_middleware.py` + `test_s2_tenant_branch_hardening.py`); ruff check/format clean

---

### `T2`: Production CORS Hardening & `create_app()` Factory (`S2`)
- **Covers Spec IDs:** `S2`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `medium (security boundary in backend/api/main.py)`
- **Target Modules / Files:**
  - `backend/api/main.py`
  - `backend/tests/api/test_cors.py`
- **Acceptance Criteria:**
  - [x] RED tests written in `backend/tests/api/test_cors.py` for `build_cors_config` and `create_app(environment="production", ...)` (empty `CORS_ORIGINS`, `*` stripped, explicit allowlist) plus `.env`-isolated dev client via `create_app(environment="development", cors_origins="")`.
  - [x] `build_cors_config` and `create_app` implemented in `backend/api/main.py` (preserving module-level `app = create_app()`).
  - [x] All CORS and startup security tests pass GREEN regardless of host `.env`.
- **Verification Command:** `cd backend && source .venv/bin/activate && pytest tests/api/test_cors.py tests/unit/test_startup_security.py && ruff check . && ruff format --check .`
- **Status:** `[x] done` — commit `d882bb9` — 54 passed (`test_cors.py` + `test_startup_security.py`); ruff check/format clean

---

### `T3`: Structured JSON Request Logging & `X-Request-ID` Correlation (`S3`)
- **Covers Spec IDs:** `S3`
- **Dependencies:** `T1`, `T2`
- **Route:** `inline`
- **Risk Tier:** `medium (middleware ordering & log hygiene)`
- **Target Modules / Files:**
  - `backend/adapters/database/multi_tenant.py` (`request_id_context` + helpers)
  - `backend/api/middlewares/observability.py`
  - `backend/api/main.py` (locked middleware order: `CORSMiddleware` -> `RequestObservabilityMiddleware` -> `TenantAuthMiddleware`)
  - `backend/tests/api/test_request_observability.py`
- **Acceptance Criteria:**
  - [x] RED tests written in `backend/tests/api/test_request_observability.py` covering `X-Request-ID` propagation/sanitization/generation on handled responses, JSON payload schema, `tenant_id`/`branch_id` via `request.state`, strict log level precedence (`WARNING` > `DEBUG` > `INFO`, including slow `/health`), unhandled 500 logging, secret/query-param exclusion, stdout handler setup, and `request_id_context` reset.
  - [x] `RequestObservabilityMiddleware` implemented with stdlib only (zero new dependencies) and wired in `create_app()`.
  - [x] Full backend test suite passes with zero regressions.
- **Verification Command:** `cd backend && source .venv/bin/activate && pytest tests/api/test_request_observability.py && ruff check . && ruff format --check .`
- **Status:** `[x] done` — commit `abe3367` — 33 passed (`test_request_observability.py`); full backend suite 665 passed; ruff check/format clean

---

### `T4`: Isolate `demo.sh` Compose Project Name (`S4`)
- **Covers Spec IDs:** `S4`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `high (touches scripts/devops/demo.sh)`
- **Target Modules / Files:**
  - `scripts/devops/demo.sh`
  - `backend/tests/unit/test_demo_script.py`
- **Acceptance Criteria:**
  - [x] RED tests written in `backend/tests/unit/test_demo_script.py` asserting `-p saas-stock-demo` on `start`, `reset`, `tunnel`, `status`, `stop`, coexistence with `.env`'s default `COMPOSE_PROJECT_NAME=saas-stock`, and fail-closed refusal for `DEMO_COMPOSE_PROJECT_NAME=saas-stock`, custom matching `COMPOSE_PROJECT_NAME`, and invalid charsets across `start`, `stop`, and `status`.
  - [x] `guard_demo_project_name` runs before dispatch (and inside `compose()`), passes `-p "${demo_project}"`, and updates `docker compose logs` hints in `scripts/devops/demo.sh`.
  - [x] `bash -n scripts/devops/demo.sh` and full `test_demo_script.py` pass GREEN.
- **Verification Command:** `bash -n scripts/devops/demo.sh && cd backend && source .venv/bin/activate && pytest tests/unit/test_demo_script.py`
- **Status:** `[x] done` — commit `355b521` — `bash -n` OK; 124 passed (`test_demo_script.py`); compose demo config -q OK
