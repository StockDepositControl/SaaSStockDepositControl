# ADR 0002: Deprecate and Remove `frontend-mobile`

- **Status:** Accepted
- **Date:** 2026-11-30
- **Spec:** `specs/deprecate-frontend-mobile/spec.md`

## Context

The monorepo originally included an Expo / React Native client (`frontend-mobile/`) alongside the Next.js web application (`frontend-web/`). During the `ai-workflow` v3.1 onboarding audit, `frontend-mobile/` was confirmed out of scope for the project: it was never released to production, had zero automated tests, and added CI/CD and Dependabot maintenance overhead. Meanwhile, `frontend-web/` already provides responsive mobile-friendly views and camera barcode scanning behind the single-origin Caddy proxy.

## Decision

Remove `frontend-mobile/` cleanly from the repository, along with:
- `.github/workflows/mobile-release.yml`
- The `mobile` path filter, `mobile` job, and `ci-success.needs` dependency in `.github/workflows/ci.yml`
- The `/frontend-mobile` entry in `.github/dependabot.yml`
- `.agents/agents/mobile_development/` and `mobile-development-agent` in `antigravity.yaml`
- Active documentation references in `AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md`, and `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`

Preserve `shared/` because `frontend-web/tsconfig.json` and `frontend-web/vite.config.ts` still map `@shared/*`.

## Consequences

- **Positive:** Smaller repository, faster CI pipelines, reduced npm supply-chain surface, and clearer project scope (`backend/` + `frontend-web/`).
- **Negative:** Native Expo/React Native code is no longer in `HEAD`.
- **Reversibility:** Fully recoverable from git history (`git revert` or checking out prior commit `62cf60f`).
