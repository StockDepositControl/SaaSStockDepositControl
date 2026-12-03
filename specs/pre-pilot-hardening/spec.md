# Specification: Pre-Pilot Security, Observability & Demo Isolation Hardening

- **Change ID:** `pre-pilot-hardening`
- **Status:** `Approved`
- **Approved By:** `fede`
- **Approval Date:** `2026-12-03`
- **Risk Tier:** `Tier 3 (Critical)` — touches `backend/api/middlewares/tenant_auth.py`, `backend/adapters/database/multi_tenant.py`, and `scripts/devops/demo.sh` (`AGENTS.md ## High-Risk Surfaces`).
- **Author Agent:** Antigravity (Gemini)

---

## 1. Objective

Harden the SaaS Stock Deposit Control backend and live-demo tooling before the first on-premise pharmacy pilot installation by closing four concrete production-readiness gaps:

1. **Multi-tenant request context isolation (`B-02`):** `TenantAuthMiddleware` currently mutates async `ContextVar`s one by one without atomic parsing, accepts `bool` as `int`, ignores `id_usuario`, and never resets `ContextVar`s in a `finally` block.
2. **Production CORS restriction (`B-03`):** `backend/api/main.py` unconditionally enables `local_network_regex` with `allow_credentials=True`, even when `ENVIRONMENT=production` behind the single-origin Caddy proxy.
3. **Structured request observability (`B-08`):** Backend logs are currently unstructured plain text without `request_id`, `tenant_id`, `branch_id`, or `duration_ms`, slowing down field diagnostics during an on-premise pilot.
4. **Demo vs. on-premise host isolation:** `scripts/devops/demo.sh` currently shares the default Compose project name (`saas-stock`) and `mariadb_data` volume with a production on-premise installation if both are ever executed on the same host.

---

## 2. Assumptions

- `A1:` Production on-premise deployments serve both `frontend-web` and `backend` behind the single-origin Caddy proxy (relative `/api/v1/*` requests), so credentialed cross-origin LAN requests are unnecessary in `ENVIRONMENT=production` unless explicitly whitelisted in `CORS_ORIGINS`.
- `A2:` Local development (`ENVIRONMENT=development` or unset) must retain the existing private-LAN CORS regex. Because `.env.example` sets `ENVIRONMENT=production` and `backend/api/main.py` runs `load_dotenv()`, `create_app(...)` isolates test suites from host `.env` files while keeping module-level `app = create_app()` for `uvicorn`.
- `A3:` Zero new third-party Python or shell dependencies are introduced; structured JSON logging uses Python standard library (`json`, `logging`, `time`, `uuid`, `contextvars`).
- `A4:` Starlette `BaseHTTPMiddleware` executes downstream handlers in a copied AnyIO task `Context`. Therefore, outer middleware (`RequestObservabilityMiddleware`) reads `request.state.tenant_id` / `request.state.branch_id` populated by inner `TenantAuthMiddleware`, rather than relying on `ContextVar` propagation back outward.

---

## 3. Tech Stack & Commands

Inherited from `AGENTS.md`:

- **Runtime / Stack:** Python 3.12, FastAPI, Starlette, async SQLAlchemy 2.0, Bash (`scripts/devops/demo.sh`), Docker Compose v2.
- **Backend Test Command:** `cd backend && source .venv/bin/activate && pytest`
- **Backend Focused Tests:** `cd backend && source .venv/bin/activate && pytest tests/api/test_tenant_auth_middleware.py tests/api/test_s2_tenant_branch_hardening.py tests/api/test_cors.py tests/api/test_request_observability.py tests/unit/test_demo_script.py`
- **Backend Lint / Format:** `cd backend && source .venv/bin/activate && ruff check . && ruff format --check .`
- **Infra / Shell Validation:** `bash -n scripts/devops/demo.sh && docker compose -f docker-compose.yml -f docker-compose.demo.yml config -q`

---

## 4. Project Structure & Module Boundaries

- **`backend/adapters/database/multi_tenant.py`:** Owns request-scoped `ContextVar`s (`tenant_id_context`, `sucursal_id_context`, `user_id_context`, `request_id_context`) and token-based `bind_request_context(...)` / `reset_request_context(tokens)` plus `set_request_id` / `get_request_id` / `reset_request_id` helpers (preserving existing `get_*`/`set_*` public functions for backwards compatibility).
- **`backend/api/middlewares/tenant_auth.py`:** Parses `Authorization` header (case-insensitive `Bearer`, tolerant of whitespace), decodes JWT, validates and parses all numeric claims (`tenant_id`, `branch_id`, `user_id`/`id_usuario`) atomically rejecting `bool`, sets `request.state.tenant_id` and `request.state.branch_id` alongside `ContextVar`s, executes `await call_next(request)` inside `try ... finally`, and always restores prior `ContextVar` state via `reset_request_context(tokens)`.
- **`backend/api/middlewares/observability.py`:** New request observability middleware that propagates/generates `X-Request-ID`, binds/resets `request_id_context`, measures `duration_ms`, attaches `X-Request-ID` to every handled HTTP response, and emits a single structured JSON access log record to `backend.api.access` (with dedicated `StreamHandler(sys.stdout)` fallback when unconfigured so logs appear in `uvicorn`/Docker stdout).
- **`backend/api/main.py`:** Extracts pure helper `build_cors_config(environment: str, cors_origins: str) -> dict` and app factory `create_app(environment: Optional[str] = None, cors_origins: Optional[str] = None) -> FastAPI`, exporting module-level `app = create_app()`.
  - **Locked Middleware Order (outermost -> innermost):**
    1. `CORSMiddleware` (outermost — added last in FastAPI/Starlette)
    2. `RequestObservabilityMiddleware` (middle — wraps request timing, `X-Request-ID`, and reads `request.state.tenant_id` / `request.state.branch_id` after `call_next`)
    3. `TenantAuthMiddleware` (innermost — binds `ContextVar`s + `request.state`, resets `ContextVar`s in `finally`)
    4. FastAPI routers & `exception_handlers`
- **`scripts/devops/demo.sh`:** Resolves `demo_project="${DEMO_COMPOSE_PROJECT_NAME:-saas-stock-demo}"`, validates its charset and refuses production project names before dispatching *any* command (including `stop` and `status`), passes `-p "${demo_project}"` on every `docker compose` call, and includes `-p "${demo_project}"` in operator log hints.

---

## 5. Code Style & Contract Snippet

```python
# backend/adapters/database/multi_tenant.py
@dataclass(frozen=True)
class RequestContextTokens:
    tenant_id: contextvars.Token[Optional[int]]
    sucursal_id: contextvars.Token[Optional[int]]
    user_id: contextvars.Token[Optional[int]]

def bind_request_context(
    *,
    tenant_id: Optional[int],
    sucursal_id: Optional[int],
    user_id: Optional[int],
) -> RequestContextTokens: ...

def reset_request_context(tokens: RequestContextTokens) -> None: ...
```

```python
# backend/api/main.py
def build_cors_config(
    environment: str,
    cors_origins: str,
) -> dict[str, object]:
    """
    Returns kwargs for CORSMiddleware:
    - In production (`environment.strip().lower() == "production"`):
      `allow_origin_regex` is None; wildcard `*` entries are stripped from
      `CORS_ORIGINS` (incompatible with `allow_credentials=True`).
    - Otherwise (development/test):
      `allow_origin_regex` permits RFC-1918 LAN and localhost origins.
    """

def create_app(
    *,
    environment: Optional[str] = None,
    cors_origins: Optional[str] = None,
) -> FastAPI: ...
```

---

## 6. Acceptance Criteria (Behavioural & Testable)

- **`S1` (Atomic Multi-Tenant Context Binding, `request.state` Attribution & Guaranteed Reset):**
  - **Given** a request arrives at `TenantAuthMiddleware`.
  - **When** parsing claims from a `Bearer` token (`parts = header.split()`, `len(parts) == 2`, `parts[0].lower() == "bearer"`):
    - Integer parser `_parse_optional_int(raw)` returns `None` if `raw is None`, raises `ValueError` if `isinstance(raw, bool)` or `int(raw)` fails.
    - User ID resolution: parse `user_id` and `id_usuario` if present; if both are present and disagree, raise `ValueError`; otherwise use whichever is present.
    - All three claims (`tenant_id`, `branch_id`, resolved `user_id`) are parsed **before** any mutation.
  - **Then**
    1. If the token is missing, invalid, or **any** present claim is `bool`/non-integer/conflicting, `TenantAuthMiddleware` unconditionally binds `(None, None, None)` to the `ContextVar`s and sets `request.state.tenant_id = None`, `request.state.branch_id = None` (zero partial context).
    2. If all claims are valid, `TenantAuthMiddleware` binds `(tenant_id, branch_id, user_id)` to the `ContextVar`s and sets `request.state.tenant_id = tenant_id`, `request.state.branch_id = branch_id`.
    3. After `dispatch()` exits (both normal return and raised exception inside `call_next`), `get_tenant_id()`, `get_sucursal_id()`, and `get_user_id()` are restored to their pre-request values via `reset_request_context(tokens)` in `finally`.
    4. A subsequent unauthenticated request in the same worker process observes `None` for all three context vars and `request.state` fields.

- **`S2` (Production CORS Hardening & Testable App Factory):**
  - **Given** `build_cors_config(environment, cors_origins)` and `create_app(environment=..., cors_origins=...)`.
  - **When** `environment="production"` (case-insensitive, stripped) and `cors_origins=""` (or `"*"`):
    - **Then** `allow_origin_regex` is `None` and `allow_origins == []`; `OPTIONS` and `GET` requests with `Origin: http://192.168.1.5:8080` or `Origin: http://localhost:3000` receive **no** `access-control-allow-origin` header.
  - **When** `environment="production"` and `cors_origins="https://farmacia.example.com, *, https://admin.example.com"`:
    - **Then** `allow_origin_regex` is `None`, `allow_origins == ["https://farmacia.example.com", "https://admin.example.com"]` (`*` stripped), `Origin: https://farmacia.example.com` receives `access-control-allow-origin: https://farmacia.example.com`, and `Origin: http://192.168.1.5:8080` receives **no** `access-control-allow-origin` header.
  - **When** `environment="development"` (or unset when not overridden by `.env`):
    - **Then** `allow_origin_regex` matches `localhost`, `127.0.0.1`, and RFC-1918 LAN origins; `backend/tests/api/test_cors.py` builds its dev client via `create_app(environment="development", cors_origins="")` so it passes reliably regardless of host `.env`.

- **`S3` (Structured JSON Request Logging & `X-Request-ID` Correlation):**
  - **Given** an HTTP request hits the FastAPI application (`CORSMiddleware` -> `RequestObservabilityMiddleware` -> `TenantAuthMiddleware` -> routes).
  - **When** the client sends a valid `X-Request-ID: req-abc-123` (matching `^[A-Za-z0-9._-]{1,64}$`) OR omits/sends an invalid `X-Request-ID` (spaces, CRLF, >64 chars).
  - **Then**
    1. Every **handled** HTTP response (including 2xx, 4xx, and responses returned by `exception_handlers.py`) includes an `X-Request-ID` header equal to the sanitized incoming value, or a newly generated UUIDv4 string if absent/invalid.
    2. Logger `backend.api.access` emits exactly one valid JSON string per request (including when an unhandled exception propagates to Starlette's `ServerErrorMiddleware`, logged with `status_code: 500` before re-raising) containing keys: `event` (`"http_request"`), `request_id`, `method`, `path`, `status_code`, `duration_ms` (float >= 0), `tenant_id` (`int | None`), `branch_id` (`int | None`).
    3. For an authenticated request with valid JWT (`tenant_id=5`, `branch_id=2`), the emitted JSON record contains `"tenant_id": 5` and `"branch_id": 2` (read from `request.state`).
    4. Log level precedence (strictly ordered):
       - `WARNING` if `status_code >= 500` OR `duration_ms >= SLOW_REQUEST_THRESHOLD_MS` (default `1000` ms; invalid/negative env values fall back to `1000`), even on `/health` / `/api/v1/health`.
       - Else `DEBUG` if `path in {"/health", "/api/v1/health"}` and `status_code < 400`.
       - Else `INFO`.
    5. Sensitive values (`Authorization` header, JWT token, query parameters) never appear in the log payload.
    6. `request_id_context` is reset in `finally` after request completion.
    7. Logger `backend.api.access` is configured with `INFO` level and a `StreamHandler(sys.stdout)` (attached only once if no handlers exist) so logs emit under `uvicorn`/Docker without duplicating lines.

- **`S4` (Demo Compose Project Isolation in `scripts/devops/demo.sh`):**
  - **Given** `scripts/devops/demo.sh` is invoked with any subcommand (`start`, `reset`, `tunnel`, `status`, `stop`).
  - **When** resolving the demo project name (`demo_project="${DEMO_COMPOSE_PROJECT_NAME:-saas-stock-demo}"`) **before** command dispatch (and inside `compose()`):
    1. If `demo_project` does not match `^[a-z0-9][a-z0-9_-]*$`, fail closed (exit code `1`).
    2. If `demo_project == "saas-stock"` OR `demo_project` equals the effective `COMPOSE_PROJECT_NAME` from shell/`.env`, fail closed (exit code `1`) with an error refusing to target the production Compose project (while allowing `.env`'s default `COMPOSE_PROJECT_NAME=saas-stock` to coexist safely with default `demo_project=saas-stock-demo`).
    3. Every `docker compose` call in `demo.sh` (including `guard_compose_resolved`, `start`, `reset`, `tunnel`, `status`, `stop`) passes `-p "${demo_project}"`.
    4. Operator troubleshooting hints in `demo.sh` (`docker compose logs ...`) include `-p "${demo_project}"`.

---

## 7. Risks, Edge Cases & Failure Modes

- **Unhandled 500 `X-Request-ID` Boundary:** Starlette's `ServerErrorMiddleware` wraps outside all `app.add_middleware(...)` layers, so a truly unhandled exception produces a fresh 500 response without `X-Request-ID`, while `RequestObservabilityMiddleware` still guarantees the structured JSON `WARNING` log (`status_code: 500`) with `request_id`, `tenant_id`, and `branch_id` before re-raising.
- **Host Port Collision on Simultaneous Demo + Production:** `-p saas-stock-demo` fully isolates containers, Docker networks, and the `mariadb_data` volume, preventing any data destruction. However, if both stacks are started *simultaneously* on the same host, operators must still set non-colliding `HTTP_PORT` / `MARIADB_PORT` in `.env` (documented in `demo.sh` / runbook).
- **Invalid `SLOW_REQUEST_THRESHOLD_MS`:** Non-numeric or negative values fall back safely to `1000` ms rather than crashing startup.
- **Header Injection in `X-Request-ID`:** Strict regex `^[A-Za-z0-9._-]{1,64}$` prevents CRLF injection or oversized log payloads.

---

## 8. Testing Strategy

- **Unit & Middleware Tests (`T1` — `backend/tests/api/test_tenant_auth_middleware.py`):** Cover `bind_request_context`/`reset_request_context`, valid JWT, `user_id` vs `id_usuario` precedence & conflict, `bool` claim rejection, malformed claims leaving `(None, None, None)`, `request.state` population, exception inside `call_next` (reset guaranteed), case-insensitive `Bearer` spacing, and sequential request isolation.
- **CORS Tests (`T2` — `backend/tests/api/test_cors.py`):** Unit tests for `build_cors_config` + `TestClient(create_app(...))` integration tests for `ENVIRONMENT=production` (empty, `*`, and explicit `CORS_ORIGINS`) and `ENVIRONMENT=development` (isolated from host `.env`).
- **Observability Tests (`T3` — `backend/tests/api/test_request_observability.py`):** `caplog`-based tests verifying JSON structure, `X-Request-ID` propagation & sanitization, `tenant_id`/`branch_id` attribution via `request.state`, strict log level precedence (`WARNING` > `DEBUG` > `INFO`, including slow `/health`), unhandled 500 logging, secret/query-param exclusion, and `request_id_context` reset.
- **Shell Behavioural Tests (`T4` — `backend/tests/unit/test_demo_script.py`):** Assert `-p saas-stock-demo` on all `docker compose` calls (`start`, `reset`, `tunnel`, `status`, `stop`), verify fresh `.env` with `COMPOSE_PROJECT_NAME=saas-stock` works with default `saas-stock-demo`, and verify `DEMO_COMPOSE_PROJECT_NAME=saas-stock`, custom matching `COMPOSE_PROJECT_NAME`, and invalid charsets fail closed on `start`, `stop`, and `status`.

---

## 9. Boundaries & Out of Scope

- **In Scope:** `S1`–`S4` above (`multi_tenant.py`, `tenant_auth.py`, `observability.py`, `main.py`, `demo.sh`, and their tests).
- **Out of Scope (Do Not Implement):**
  - External APM / OpenTelemetry / Prometheus exporters.
  - Database schema or Alembic migrations.
  - Frontend changes (handled separately in the upcoming Live Responsive Browser QA pass).
  - Fixing all 1410 `datetime.utcnow()` deprecation warnings (separate cleanup slice).
- **Ask First:** Adding any third-party dependency, changing public API response schemas, or modifying `docker-compose.yml` production service definitions.

---

## 10. Open Questions

- None. All 6 Spec-Challenge blocking findings (`B1`–`B6`) and 6 advisory findings (`A1`–`A6`) have been incorporated; awaiting explicit human `Status: Approved`.
