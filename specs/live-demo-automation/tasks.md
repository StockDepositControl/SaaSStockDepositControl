# Implementation Tasks: Live Demo Automation, Deterministic Hero SKUs & Runtime Demo Login

- **Spec Reference:** `specs/live-demo-automation/spec.md` (`Status` must be `Approved` before execution)
- **Delivery Strategy:** Vertical slices (`<= 400` changed lines per commit), TDD (`Red -> Green -> Refactor`), dependency-ordered.

---

## Task Breakdown

### `T1`: Deterministic Hero SKUs with Valid EAN-13 Barcodes (`seed.py`) + Offline Barcode Sheet
- **Covers Spec IDs:** `S1`, `S2`
- **Dependencies:** None
- **Risk Tier:** `low`
- **Target Files:**
  - `backend/scripts/seed.py`
  - `backend/tests/db/test_seed_hero_articles.py`
  - `docs/demo/barcodes.html`
- **Acceptance Criteria:**
  - [x] Add `ean13_with_check_digit()` helper and 4 deterministic `HERO_ARTICLES` (`DEMO-001`..`DEMO-004`, padded `.ljust(25)`, `lote <= 10` chars) with valid EAN-13 codes (`7790001000019`, `7790001000026`, `7790001000033`, `7790001000040`), preserving total `count` and exact 50/50 fiscal mix (`test_seed_fiscal_mix_distribution`), and excluding Hero SKUs from `ghost_indices` and pre-seeded `audit_records`.
  - [x] Add self-contained offline HTML barcode sheet (`docs/demo/barcodes.html`) with inline `<svg>` EAN-13 barcodes for all 4 Hero SKUs and zero external CDN URLs.
  - [x] Add `backend/tests/db/test_seed_hero_articles.py` verifying EAN-13 check digits, Hero SKU attributes/FEFO dates, unaudited status, and `docs/demo/barcodes.html` SVG/offline assertions.
- **Verification Command:** `cd backend && ./.venv/bin/pytest tests/db/test_seed_hero_articles.py tests/db/test_seed_output.py tests/db/test_seed_urls.py && ./.venv/bin/ruff check scripts/seed.py tests/db/test_seed_hero_articles.py`
- **Status:** `[x] done` — `964a32d` (hero SKUs + EAN-13), `d0292b5` (offline barcode sheet)

---

### `T2`: Runtime-Gated Demo Quick-Login Buttons on `/login`
- **Covers Spec IDs:** `S3`
- **Dependencies:** None
- **Risk Tier:** `low`
- **Target Files:**
  - `frontend-web/app/login/page.tsx`
  - `frontend-web/components/auth/LoginForm.tsx`
  - `frontend-web/components/auth/LoginForm.test.tsx`
- **Acceptance Criteria:**
  - [x] Convert `app/login/page.tsx` into a dynamic Server Component (`export const dynamic = "force-dynamic"`) that reads `process.env.DEMO_MODE === "true"` at runtime and passes `demoAccounts` as props ONLY when enabled (zero demo credentials in client bundle `LoginForm.tsx`).
  - [x] Render 3 role quick-login buttons (`Auditor`, `Supervisor`, `Administrador`) strictly when `demoAccounts` is non-empty; render nothing demo-related when omitted/empty.
  - [x] Add `frontend-web/components/auth/LoginForm.test.tsx` (Vitest + RTL) covering both omitted/empty `demoAccounts` and active `demoAccounts` (click triggers `login` + redirect to `/dashboard` and handles errors).
- **Verification Command:** `cd frontend-web && npm test && npx tsc --noEmit && npm run lint && npm run build`
- **Status:** `[x] done` — `5d4c235` (extract `LoginForm`), `a813250` (runtime-gated quick-login)

---

### `T3`: Demo Compose Override (`docker-compose.demo.yml`), Single-Command `demo.sh` & Docs Update
- **Covers Spec IDs:** `S4`, `S5`
- **Dependencies:** `T1`, `T2`
- **Risk Tier:** `high` (Tier 3: `docker-compose*.yml`, `scripts/devops/**`)
- **Target Files:**
  - `docker-compose.demo.yml`
  - `scripts/devops/demo.sh`
  - `backend/tests/unit/test_demo_script.py`
  - `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`
- **Acceptance Criteria:**
  - [x] Create `docker-compose.demo.yml` with local `build:` contexts (`backend`, `seed`, `web`), `DEMO_MODE: "true"` on `web`, `SERVER_NAME: ":8080"` on `proxy`, and `quick-tunnel` service (`command: ["tunnel", "--no-autoupdate", "--url", "http://proxy:8080"]`, `depends_on: [proxy]`).
  - [x] Create `scripts/devops/demo.sh` supporting `start [--no-tunnel] [--build]`, `reset`, `tunnel`, `status`, `stop`, external-DB safety guard (fail closed if `DB_HOST != mariadb` or any `*_DATABASE_URL` is set), `.env` auto-bootstrap (`0600`, synchronized `DB_PASSWORD`/`MARIADB_APP_PASSWORD`), health wait, seed run, named/quick tunnel handling, and cheat-sheet output.
  - [x] Add `backend/tests/unit/test_demo_script.py` using stub binaries (`docker`, `curl`, `sleep`) covering all subcommands, external-DB guard, `.env` bootstrap, quick-tunnel URL extraction, named-tunnel status, and error paths.
  - [x] Document the new 1-command demo workflow in `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`.
- **Verification Command:** `bash -n scripts/devops/demo.sh && docker compose -f docker-compose.yml -f docker-compose.demo.yml --profile with-db --profile demo --profile quick-tunnel config -q && (cd backend && ./.venv/bin/pytest tests/unit/test_demo_script.py)`
- **Status:** `[x] done` — `4edf2dc` (compose override), `8266de5` + `c1b0140` (demo.sh start/reset/stop + tests), `222dc8b` (tunnel/status + docs), `1e42ee3` (CD bundle test excludes demo override), `adb7b3c` (Tier 3 fix: guard bypass B1 + hardening)
