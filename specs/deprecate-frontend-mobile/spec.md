# Deprecation Specification: `deprecate-frontend-mobile`

- **Change ID:** `deprecate-frontend-mobile`
- **Type:** `deprecation`
- **Tier:** `Tier 2` (touches CI/CD workflows `.github/workflows/ci.yml`, `.github/workflows/mobile-release.yml`, and removes an entire monorepo workspace)
- **Surfaces:** `frontend-mobile/**`, `.github/workflows/ci.yml`, `.github/workflows/mobile-release.yml`, `.github/dependabot.yml`, `antigravity.yaml`, `.agents/agents/mobile_development/**`, `AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`
- **Status:** `Approved`
- **Approved By:** `fede`
- **Approval Date:** `2026-11-30`
- **Created:** `2026-11-30`

---

## 1. Target & Replacement

- **Deprecated capability / workspace:** `frontend-mobile/` (Expo SDK 57 / React Native client), its release workflow (`.github/workflows/mobile-release.yml`), CI job (`mobile` in `.github/workflows/ci.yml`), Dependabot entry (`.github/dependabot.yml`), agent config (`mobile-development-agent` in `antigravity.yaml` and `.agents/agents/mobile_development/`), and active documentation references.
- **Replacement path:** Responsive web application (`frontend-web/`, Next.js 16 + camera barcode scanner over single-origin Caddy HTTPS).
- **Out of scope (preserved):**
  - `shared/` (remains referenced via `@shared/*` in `frontend-web/tsconfig.json` and `frontend-web/vite.config.ts`).
  - Historical specs under `specs/SPEC-*.md` and completed `specs/*/` directories (kept as historical archive).
- **Sunset date:** Immediate upon `Status: Approved` (component was never released to production and is explicitly out of project scope).

## 2. Deprecation & Decommission Steps

1. Remove CI/CD automation and Dependabot entries for `frontend-mobile` (`.github/workflows/mobile-release.yml`, `mobile` path filter + job + `ci-success.needs` entry in `.github/workflows/ci.yml`, and `/frontend-mobile` ecosystem block in `.github/dependabot.yml`).
2. Remove the `frontend-mobile/` directory completely.
3. Remove agent configuration (`mobile-development-agent` in `antigravity.yaml` and `.agents/agents/mobile_development/`) and update active project documentation (`AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`).
4. Record architectural decision in `docs/adr/0002-deprecate-frontend-mobile.md`.

## 3. Acceptance Criteria (Deterministic & Falsifiable)

- **`S1` (Workspace Removal):**
  - **Given:** The repository root `/home/fede/Proyectos/SaaSStockDepositControl`.
  - **When:** `deprecate-frontend-mobile` is applied.
  - **Then:** `frontend-mobile/` and `.github/workflows/mobile-release.yml` no longer exist in the repository.

- **`S2` (CI/CD & Dependabot Integrity):**
  - **Given:** `.github/workflows/ci.yml` and `.github/dependabot.yml`.
  - **When:** Validated after removing the `mobile` path filter, `mobile` job, `ci-success.needs` reference, and `/frontend-mobile` Dependabot entry.
  - **Then:** Both YAML files parse cleanly, `ci-success` only depends on `[changes, backend, migrations-smoke, web, docker, security]`, and zero references to `frontend-mobile` remain under `.github/`.

- **`S3` (Zero Active Dead References & Agent Cleanup):**
  - **Given:** Active operational files (`AGENTS.md`, `antigravity.yaml`, `.agents/agents/`, `README.md`, `docs/ARCHITECTURE.md`, `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`).
  - **When:** Searching for `frontend-mobile`, `mobile-release`, or `mobile-development-agent` outside `specs/` and `docs/health-audit-report.md` / `docs/adr/`.
  - **Then:** Zero dead references remain, and `docs/adr/0002-deprecate-frontend-mobile.md` documents the decision.

- **`S4` (Zero Regressions on Remaining Stack):**
  - **Given:** `backend/`, `frontend-web/`, `shared/`, and `docker-compose.yml`.
  - **When:** Running backend tests + lint (`pytest`, `ruff check .`), web tests + typecheck + build (`npm test`, `npx tsc --noEmit`, `npm run build`), and `docker compose config -q`.
  - **Then:** All checks pass with zero regressions (`backend >= 436 passed`, `frontend-web >= 152 passed`).

## 4. Non-Functional Requirements

| Axis | Target / Justification |
| :--- | :--- |
| **Performance** | Smaller repository and faster CI runs (no unused Expo/RN job). |
| **Security** | Reduced npm supply-chain attack surface and removal of unused `EAS` release workflow. |
| **Accessibility** | Unchanged (`frontend-web` remains the single responsive UI). |
| **Privacy/PII** | N/A — `frontend-mobile` stored no production user data. |
| **Availability** | Zero impact on production services (`backend` + `frontend-web` + Caddy). |
| **Cost** | Eliminates unused CI minutes and Dependabot PR noise for mobile. |
| **Compatibility** | Reversible via `git revert` of the deprecation commits; `shared/` preserved for `frontend-web`. |
