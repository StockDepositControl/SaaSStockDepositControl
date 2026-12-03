# Handoff Log: Live Demo Automation, Deterministic Hero SKUs & Runtime Demo Login

- **Spec:** `specs/live-demo-automation/spec.md`
- **Tasks:** `specs/live-demo-automation/tasks.md`
- **Current Phase:** `Implemented — Tier 3 PASS, awaiting human gates`

---

## 1. Handoff Status

- **Spec Status:** `Approved` (Approved by fede on 2026-12-02)
- **Assigned Builder:** `Opus 5.5`
- **Risk Tier:** `Tier 3 (Critical)` — touches `scripts/devops/**` and `docker-compose*.yml`
- **Completed Tasks:** `T1`, `T2`, `T3`
- **Pending Tasks:** None (Tier 3 re-verification and the human review gate remain)

---

## 2. Durable Decisions & Rationale

| Date | Actor | Decision | Rationale / Tradeoff |
| :--- | :--- | :--- | :--- |
| 2026-12-02 | Antigravity | Pass `demoAccounts` from Server Component `app/login/page.tsx` only when `process.env.DEMO_MODE === "true"` | Keeps demo credentials out of both production HTML and client JS bundles while reusing the exact same production Next.js standalone image. |
| 2026-12-02 | Antigravity | Support both Cloudflare Quick Tunnel (`trycloudflare.com`) and Named Tunnel (`CLOUDFLARE_TUNNEL_TOKEN`) | Enables zero-config HTTPS camera barcode scanning on a presenter's phone during live presencial demos while still honoring a custom domain if configured. |
| 2026-12-02 | Antigravity | Add fail-closed External-DB Safety Guard in `demo.sh` | Because `seed.py` wipes all rows and `quick-tunnel` exposes 1-click demo login, `demo.sh` must refuse to run if `.env` points to any external DB (`DB_HOST != mariadb` or any `*_DATABASE_URL` set). |
| 2026-12-02 | Antigravity | Use `docker-compose.demo.yml` override with `build:` on `backend`/`seed`/`web` and `SERVER_NAME: ":8080"` on `proxy` | Keeps base `docker-compose.yml` unchanged for production while guaranteeing local changes are built and plain HTTP on `:8080` works for `quick-tunnel`. |
| 2026-12-02 | Opus 5.5 | External-DB guard checks both the `.env` (every dotenv form Compose accepts) and the rendered `docker compose config`, fails closed if it cannot render, runs before `.env` bootstrap, and also applies to `tunnel` and shell variables | Tier 3 review B1: a `^KEY=`-only reader let `export DATABASE_URL=...` reach the destructive seed. Compose's rendered config is the source of truth (it also covers `COMPOSE_ENV_FILES`). Stricter than S5.1, never weaker. |
| 2026-12-02 | Opus 5.5 | Demo images tagged `saas-stock-{backend,web}:demo-local`; `quick-tunnel` uses `restart: "no"`; `reset` seeds with `--no-deps`; `start` treats a missing tunnel URL as a warning (exit `0`, cheat sheet shows `pending`/`failed`) while `tunnel` exits non-zero | Never shadow GHCR release tags; never re-expose one-click logins after a reboot; never restart MariaDB/backend on reset; a tunnel hiccup must not break an otherwise working local demo. |
| 2026-12-02 | Opus 5.5 | `docker-compose.demo.yml` is excluded from CD `DEPLOY_FILES` (`test_cd_bundle.py` asserts it is never shipped) | The bundle carries no `backend/`/`frontend-web/` sources for its `build:` contexts, and the override enables one-click logins. |

---

## 3. Spec-Challenge Notes (`jd-judge-a`, 2026-12-02)

All 5 blocking findings and 5 advisory findings were incorporated into `spec.md` and `tasks.md`:
1. Corrected EAN-13 check digits for `DEMO-001..004` to `7790001000019`, `7790001000026`, `7790001000033`, `7790001000040`.
2. Added fail-closed External-DB Safety Guard to `S5` (`DB_HOST != mariadb` or non-empty `*_DATABASE_URL`).
3. Fixed `quick-tunnel` command to `["tunnel", "--no-autoupdate", "--url", "http://proxy:8080"]` (matching `cloudflared` image entrypoint) with `depends_on: [proxy]`.
4. Clarified named-tunnel output (`DEMO_PUBLIC_URL` or Cloudflare Zero Trust dashboard message) since `cloudflared tunnel run` does not log its public hostname.
5. Required synchronized URL/`sed`-safe password generation for `DB_PASSWORD` and `MARIADB_APP_PASSWORD`.
6. Moved demo account list into Server Component `app/login/page.tsx` so credentials never ship in client JS bundles.
7. Added `build:` to `seed` and `SERVER_NAME: ":8080"` to `proxy` in `docker-compose.demo.yml`, and full profile list in `demo.sh stop`.
8. Preserved `seed.py` 50/50 fiscal mix invariant, `CHAR(25)` padding, `lote <= 10` chars, `ghost_indices` exclusion, `+15d` near-expiry lot, and automated test for `docs/demo/barcodes.html`.

---

## 4. Build Log & Verification

Commits (`fc36f62..adb7b3c`): `fc36f62` spec, `964a32d`, `d0292b5` (T1), `5d4c235`, `a813250` (T2), `4edf2dc`, `8266de5`, `c1b0140`, `222dc8b`, `1e42ee3`, `adb7b3c` (T3 + Tier 3 fix).

Parent-executed evidence (2026-12-02):
- Backend: `pytest` → 576 passed; `ruff check .` / `ruff format --check .` clean.
- Frontend: `npm test` → 173 passed; `npx tsc --noEmit` OK; `npm run lint` 0 errors (11 pre-existing warnings in untouched files); `.next/static` contains no demo credentials.
- `npm run build` compiles (`/login` is `ƒ Dynamic`) but then aborts with Next.js `SecurityFatalError`: installed `next` 16.4.3 is flagged by `npm audit` (16.0.0–16.4.4). Pre-existing and independent of this change; the upgrade is an *Ask First* decision.
- `bash -n scripts/devops/demo.sh`, `docker compose config -q` and the demo override `config -q` with all profiles pass. Guard exercised against real Compose: `export`, spaced, `KEY: value`, CRLF, shell override and `COMPOSE_ENV_FILES` are all refused.
- `shellcheck` / `hadolint` not installed (not run).

Tier 3 adversarial review (`adversarial-verifier`, 2026-12-02): S1–S4 PASS, S5 FAIL on B1 (guard bypass) and B2 (records not updated). Both fixed in `adb7b3c` and this update, together with advisories: tunnel failures reported, guard before bootstrap, `restart: "no"`, timing validation, `reset --no-deps`, `IVA 0%` assertion.

Tier 3 re-verification (2026-12-02): S1–S5 PASS, no blocking defects. Follow-up polish: guard re-runs after `.env` bootstrap, synced passwords are single-quoted (refused if they contain `'`), and tests cover a non-zero `compose config` exit and CRLF on `DB_HOST=mariadb`; backend `pytest` → 581 passed.

## 5. Next Action

- Human gate: Gentle AI review consent on the final diff, then merge decision.
- Human decision (spec amendment, out of current scope): isolate the demo from an on-prem production install on the same host (e.g. `-p saas-stock-demo` and/or refuse when `SERVER_NAME != :8080`), since `COMPOSE_PROJECT_NAME=saas-stock` would share the `mariadb_data` volume.
- Human decision: Next.js security upgrade (blocks `npm run build`).
