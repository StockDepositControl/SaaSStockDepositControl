# ADR-0004: Live Demo Runtime Gating & Fail-Closed External-DB Guard

- **Status:** Accepted
- **Date:** 2026-12-02
- **Spec:** `specs/live-demo-automation/spec.md`

## Context

Presenters run live stakeholder demos on a laptop (`localhost:8080`) and scan barcodes from a phone over HTTPS, because the browser camera only works in a secure context. Before this change, every demo meant bootstrapping `.env` by hand, resetting volumes slowly, hunting the random catalog for scannable products and typing credentials live.

Automating this touched three risky areas:

1. **Demo credentials in production.** Quick-login buttons need the seeded demo credentials, but the same Next.js standalone `web` image is deployed to production.
2. **Destructive seeding.** `backend/scripts/seed.py` deletes every row before seeding. A one-command `demo.sh` that seeds automatically could wipe a real database if `.env` pointed to one.
3. **Production compose contract.** `docker-compose.yml` is the GHCR-image contract shipped by CD. Demo needs (local builds, `DEMO_MODE`, a quick tunnel) must not leak into it.

## Decision

1. **Runtime-gated demo login through a Server Component.**
   - `frontend-web/app/login/page.tsx` is a Server Component with `export const dynamic = "force-dynamic"`.
   - It reads `process.env.DEMO_MODE === "true"` on each request.
   - Only when that check passes does it hand the demo accounts to the client `LoginForm` as props.
   - The credentials live only in the server module, so they never reach the client bundle.
   - The same image enables or disables demo mode at runtime, with no rebuild.

2. **A separate override file for local demos.**
   - `docker-compose.demo.yml` builds `backend`, `seed` and `web` from local sources, tagged `*:demo-local` so they never shadow GHCR release tags.
   - It sets `DEMO_MODE=true` on `web` and `SERVER_NAME=:8080` on `proxy`.
   - It adds a `quick-tunnel` service (Cloudflare Quick Tunnel) with `restart: "no"`.
   - The base `docker-compose.yml` is unchanged.
   - The CD bundle (`DEPLOY_FILES`) must never ship the demo override; `backend/tests/unit/test_cd_bundle.py` enforces this.

3. **A fail-closed External-DB Guard in `scripts/devops/demo.sh`.**
   - **Where it runs:** before `start` and again after bootstrapping `.env`; before `reset`; before `tunnel`, because the tunnel exposes one-click logins publicly.
   - **What it refuses:** any `DB_HOST` other than `mariadb`, or any non-empty `DATABASE_URL` / `*_DATABASE_URL`.
   - **What it checks:**
     - shell variables, which take precedence the way Compose gives them precedence;
     - the `.env` file, parsed in every form Compose accepts (`export`, blanks, `KEY: value`, CRLF, inline comments);
     - the configuration Compose actually renders (`docker compose config --format json`), which is the source of truth because it also reflects other env files and interpolation.
   - **Failing closed:** if the configuration cannot be rendered, or no `DB_HOST` is found, the guard refuses.
   - **No leaks:** error messages name the variable, never its value.

4. **Deterministic Hero SKUs.**
   - `seed.py` always creates `DEMO-001`..`DEMO-004` with GS1-valid EAN-13 codes, so the offline sheet `docs/demo/barcodes.html` scans reliably.
   - The Hero SKUs count towards the total and the 50/50 fiscal mix.
   - They are excluded from ghost and pre-audit sampling, so they always start unaudited.

## Consequences

- **Positive:**
  - One command (`./scripts/devops/demo.sh start`) gives a seeded, healthy stack with an HTTPS URL for the phone.
  - `demo.sh reset` restores the demo in seconds without touching volumes.
  - Production images, HTML and client bundles carry no demo credentials unless an operator sets `DEMO_MODE=true` at runtime.
- **Negative / tradeoffs:**
  - The guard over-refuses rather than under-refuses. For example, `DB_HOST=MariaDB` is rejected even though Docker DNS would resolve it.
  - A synced password that contains a single quote is refused, because Compose cannot read it back literally.
  - `docker compose config` is the guard's dependency, so the guard needs Docker Compose v2.
- **Open risk (needs a spec amendment):** the guard only protects against *external* databases. On a host that already runs an on-premise install using the bundled MariaDB, both share `COMPOSE_PROJECT_NAME=saas-stock` and therefore the `mariadb_data` volume. `demo.sh` must not be used on such a host until the demo is isolated (for example `-p saas-stock-demo`, or refusing when `SERVER_NAME != :8080`).
