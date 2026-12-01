# Specification: `000-characterization-baseline`

- **Change ID:** `000-characterization-baseline`
- **Status:** `Draft`
- **Tier:** `Tier 2`
- **Surfaces:** `tests/**`, `backend/tests/**`, `frontend-web/**`

## 1. Objective
Capture current observable production behaviors of high-risk or uncovered legacy surfaces (backend + frontend-web) with deterministic characterization tests before performing security hardening (`B-01`..`B-03`) or deprecation cleanup (`B-06`). `frontend-mobile/` is explicitly out of scope.

## 2. Current Verified Baseline (`2026-11-30`, commit `62cf60f`)
- **Backend:** `436 passed` (`pytest`), `ruff check .` clean (`1052` deprecation warnings recorded).
- **Frontend Web:** `19 files / 152 passed` (`vitest run`), `npx tsc --noEmit` clean.
- **Frontend Mobile:** Out of scope (candidate for deprecation/removal).
- **Infrastructure:** `docker compose config -q` and `bash -n` clean.

## 3. Target Characterization Surfaces
1. **`TenantAuthMiddleware` isolation (`backend/api/middlewares/tenant_auth.py`):** Lock down current behavior for missing/malformed `tenant_id`, `branch_id`, and `user_id` claims and verify zero `ContextVar` leakage across sequential requests.
2. **CORS & Production Guards (`backend/api/main.py`):** Lock down `validate_production_secret_key` and current CORS headers per `ENVIRONMENT`.
3. **Multi-DB Health Probe (`backend/api/v1/health.py`):** Lock down `200`/`503` payload shape when 1 of 3 logical databases (`db_articles`, `db_users`, `db_analytics`) fails.

## 4. Acceptance Criteria
- **`S0.1`:** Key legacy entrypoints listed in §3 have repeatable characterization tests passing on the unmodified codebase.
- **`S0.2`:** Characterization suite runs offline in CI without production credentials or external side effects.
- **`S0.3`:** Baseline test counts do not regress (`backend >= 436`, `frontend-web >= 152`).
