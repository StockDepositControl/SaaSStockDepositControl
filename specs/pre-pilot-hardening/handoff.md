# Handoff Log: Pre-Pilot Security, Observability & Demo Isolation Hardening

- **Spec:** `specs/pre-pilot-hardening/spec.md`
- **Tasks:** `specs/pre-pilot-hardening/tasks.md`
- **Current Phase:** `Completed (T1–T4 + Tier 3 Adversarial PASS; pending human Gentle AI consent & PR)`
- **Engram Topic Key:** `spec/pre-pilot-hardening/decisions`

---

## 1. Handoff Status

- **Spec Status:** `Approved` (Approved by `fede` on `2026-12-03`)
- **Assigned Builder:** `Opus 5.5`
- **Last Updated By:** `Antigravity` on `2026-12-03`
- **Completed Tasks:** `T1` (`f3f4771`), `T2` (`d882bb9`), `T3` (`abe3367`), `T4` (`355b521`)
- **Pending Tasks:** None — Tier 3 cross-vendor adversarial diff review (`jd-judge-b`, 2026-12-03): **PASS (`S1`–`S4` PASS, 0 blocking findings, 0 advisories)**.
- **Parent-Executed Verification (2026-12-03):** Backend `pytest` -> `708 passed` (+127 tests), `ruff check .` & `ruff format --check .` clean, `bash -n scripts/devops/demo.sh` OK, `docker compose config -q` & demo override OK.

## 2. Spec-Challenge Notes (`jd-judge-a`, 2026-12-03)

All 6 blocking findings (`B1`–`B6`) and 6 advisory findings (`A1`–`A6`) were resolved and incorporated into `spec.md` and `tasks.md`:

- **Blocking Findings Resolved:**
  - `B1` (`S1` `bool` claim bypass & `user_id`/`id_usuario` precedence): Rejected `isinstance(raw, bool)` in `_parse_optional_int`; specified `user_id`/`id_usuario` resolution and conflict rejection.
  - `B2` (`S2` `load_dotenv()` + import-time `CORSMiddleware` breaking `test_cors.py` when `.env` has `ENVIRONMENT=production`): Introduced `create_app(environment=..., cors_origins=...)` factory (preserving module-level `app = create_app()`) and isolated `test_cors.py` from host `.env`.
  - `B3` (`S3` `X-Request-ID` on unhandled 500 vs Starlette `ServerErrorMiddleware`): Scoped `X-Request-ID` header guarantee to handled responses while guaranteeing structured JSON `WARNING` log (`status_code: 500`) before re-raising unhandled exceptions.
  - `B4` (`S3` middleware ordering & `BaseHTTPMiddleware` AnyIO task context copy): Locked middleware order (`CORSMiddleware` -> `RequestObservabilityMiddleware` -> `TenantAuthMiddleware`) and made `request.state.tenant_id` / `request.state.branch_id` a required contract in `S1`/`S3`.
  - `B5` (`S4` failing on `.env.example`'s default `COMPOSE_PROJECT_NAME=saas-stock` breaking fresh `demo.sh start`): Changed guard to resolve `demo_project="${DEMO_COMPOSE_PROJECT_NAME:-saas-stock-demo}"`, pass `-p "${demo_project}"`, and fail closed iff `demo_project == "saas-stock"` or matches effective `COMPOSE_PROJECT_NAME`.
  - `B6` (`S4` guard bypassed on `stop`/`status`): Required `guard_demo_project_name` to run before dispatch and inside `compose()`, tested for `start`, `stop`, and `status`.
- **Advisory Findings Resolved (`A1`–`A6`):** Unconditional `(None, None, None)` binding on invalid/unauthenticated requests, case-insensitive `Bearer` splitting, stripping `*` from production `CORS_ORIGINS`, strict `WARNING` > `DEBUG` > `INFO` precedence (including slow `/health`) + stdout handler for `backend.api.access`, `-p "${demo_project}"` in `demo.sh` log hints + charset validation + host port note, and aligned test paths (`test_tenant_auth_middleware.py`).
- **Resolution:** `Spec & tasks revised; ready for human Status: Approved`

## 3. Durable Decisions & Rationale

| Date | Actor | Decision | Rationale / Tradeoff | Engram / ADR Ref |
| :--- | :--- | :--- | :--- | :--- |
| `2026-12-03` | `Antigravity + jd-judge-a` | Use `request.state` (`tenant_id`/`branch_id`) for outer observability middleware alongside `ContextVar`s | Starlette's `BaseHTTPMiddleware` copies the AnyIO task context, so inner `ContextVar` mutations are invisible to outer middleware; `request.state` guarantees accurate access-log attribution. | `specs/pre-pilot-hardening/spec.md` |
| `2026-12-03` | `Antigravity + jd-judge-a` | Introduce `create_app(environment, cors_origins)` app factory in `backend/api/main.py` | Keeps module-level `app = create_app()` backwards-compatible for `uvicorn` while making CORS configuration deterministically testable regardless of host `.env`. | `specs/pre-pilot-hardening/spec.md` |
| `2026-12-03` | `Antigravity` | Use Python stdlib JSON logging (`backend.api.access`) instead of adding `structlog` | Zero new dependencies before pilot while giving full `request_id`/`tenant_id`/`duration_ms` visibility in Docker logs. | `specs/pre-pilot-hardening/spec.md` |
| `2026-12-03` | `Antigravity + jd-judge-a` | Isolate `demo.sh` via `-p saas-stock-demo` and guard before dispatch (incl. `stop`/`status`) | Prevents accidental collision with production on-premise `saas-stock` containers and `mariadb_data` volume while coexisting cleanly with `.env.example`'s `COMPOSE_PROJECT_NAME=saas-stock`. | `specs/live-demo-automation/handoff.md` |
| `2026-12-03` | `Opus 5.5` | `_parse_optional_int` keeps the literal `int(raw)` contract (spec `S1`), so a float claim such as `5.0` is accepted and `5.7` truncates to `5` | Spec-literal; JWTs are server-signed by `AuthService` with integer claims, so floats cannot arrive from a valid token. Tighten only if a future spec requires it. | `backend/api/middlewares/tenant_auth.py` |
| `2026-12-03` | `Opus 5.5` | `backend.api.access` uses a `StreamHandler` subclass that resolves `sys.stdout` at emit time; logger keeps `propagate=True` | A handler bound to the import-time stream breaks when stdout is swapped (pytest capture, reloads). Propagation keeps `caplog` working; no duplicates under uvicorn because root has no handler there. | `backend/api/middlewares/observability.py` |
| `2026-12-03` | `Opus 5.5` | CORS preflights answered by the outermost `CORSMiddleware` produce no access log / `X-Request-ID` | Direct consequence of the locked middleware order (`B4`); preflights are short-circuited before observability runs. | `specs/pre-pilot-hardening/spec.md` (`S3`) |
| `2026-12-03` | `Opus 5.5` | `guard_demo_project_name` also runs inside `guard_bundled_database` and matches the charset under `LC_ALL=C` | `guard_compose_resolved` silences stderr of its `compose` subshell, so an explicit guard keeps the refusal message visible after `.env` bootstrap; `LC_ALL=C` keeps `[a-z]` ASCII-only regardless of operator locale. | `scripts/devops/demo.sh` |
| `2026-12-03` | `Opus 5.5` | Accepted side effect: with `-p saas-stock-demo`, Compose interpolates `COMPOSE_PROJECT_NAME` as the demo project, so the proxy image becomes `ghcr.io/<owner>/saas-stock-demo-proxy:<tag>` (built locally from `docker/caddy`) | Verified with `docker compose -p saas-stock-demo ... config --images`. Strengthens isolation (demo `--build` no longer re-tags the production proxy image); `backend`/`web`/`seed` already use fixed `*:demo-local` tags. If that tag is not published, Compose falls back to building the proxy from its `build:` context on first `start` (not exercised live in this slice). | `docker-compose.yml`, `docker-compose.demo.yml` (unchanged) |

## 4. Open Questions & Blockers

- None.

## 5. Next Action

- Run Tier 3 cross-vendor `adversarial-verifier` on `git diff 2b2f2e8..355b521` against `S1`–`S4` with parent-executed evidence: backend `pytest` 708 passed (baseline 581), `ruff check .` + `ruff format --check .` clean, `bash -n scripts/devops/demo.sh` OK, `docker compose -f docker-compose.yml -f docker-compose.demo.yml config -q` OK.
- Then the Live Responsive Browser QA pass.
