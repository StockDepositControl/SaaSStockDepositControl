# Specification: Live Demo Automation, Deterministic Hero SKUs & Runtime Demo Login

- **Change ID:** `live-demo-automation`
- **Status:** `Approved`
- **Approved By:** fede
- **Approval Date:** 2026-12-02
- **Risk Tier:** `Tier 3 (Critical)` — touches `scripts/devops/**` and `docker-compose*.yml` (`AGENTS.md` High-Risk Surfaces)
- **Author Agent:** Antigravity (Gemini)
- **Date:** 2026-12-02

---

## 1. Objective

Streamline and automate the end-to-end live stakeholder demo workflow for a local presenter laptop + mobile web barcode scanning over HTTPS tunnel, eliminating manual `.env` bootstrapping, slow volume resets, random catalog hunting, and repetitive live credential typing—without compromising production security invariants or requiring separate production container images.

---

## 2. Assumptions & Constraints

- `A1:` Presenters run the demo on their own machine (`localhost:8080`) and connect a mobile phone browser over HTTPS via a Cloudflare Tunnel so WebRTC/camera barcode scanning (`html5-qrcode` / `BarcodeDetector`) works under browser secure-context rules.
- `A2:` Production deployments (`docker-compose.yml` alone) MUST remain unaffected: `DEMO_MODE` defaults to unset/`false`, production `web` images must never render demo credentials or ship demo credentials in client JS bundles unless `DEMO_MODE=true` is explicitly provided at runtime, and base `docker-compose.yml` retains its GHCR image contract.
- `A3:` `backend/scripts/seed.py` already deletes existing table rows before seeding, enabling fast idempotent resets (`~3s`) without `docker compose down -v`. Because seeding is destructive, `demo.sh` MUST fail closed if `.env` targets an external database.
- `A4:` EAN-13 barcode scanners reject codes with invalid GS1 modulo-10 check digits (weights `1,3,1,3,...` from left); every Hero SKU barcode MUST be a mathematically valid 13-digit EAN-13 code.

---

## 3. Acceptance Criteria (Falsifiable `Given / When / Then`)

### `S1`: Deterministic Hero SKUs with Valid EAN-13 Barcodes (`backend/scripts/seed.py`)
- **Given** `run_seed(count=500, shrinkage_rate=0.30, goods_received_rate=0.15)` is executed against the 3 databases,
- **When** querying `articulos`, `stock_por_deposito`, `lotes_por_deposito`, `codigos_barra_articulo`, and `audit_records`,
- **Then**:
  1. Total seeded articles equals `count` (when `count >= 4`), and the exact 50/50 fiscal mix (`count // 2` Medicamentos `id_familia="01"`) is preserved (`test_seed_fiscal_mix_distribution` passes unchanged).
  2. Four deterministic Hero SKUs always exist (`id_articulo` padded with `.ljust(25)` to match `CHAR(25)`, `lote` ≤ 10 chars) with exact attributes:
     - `DEMO-001` — `Ibuprofeno 600mg x 20 comp`, Familia `01` (`Medicamentos`, 0% VAT), `pcio_com_siva = 2450.00`, `stock_real = 20`, valid EAN-13 **`7790001000019`**, with 2 lots: one expired (`today - 45d`) and one near-expiry (`today + 15d`, strictly `< today + 30d`).
     - `DEMO-002` — `Amoxicilina 500mg x 16 comp`, Familia `01` (`Medicamentos`, 0% VAT), `pcio_com_siva = 3800.00`, `stock_real = 30`, valid EAN-13 **`7790001000026`**, with 1 safe lot (`today + 180d`).
     - `DEMO-003` — `Crema Hidratante Dermaglós 200g`, Familia `02` (`Perfumería`, 21% VAT), `pcio_com_siva = 8500.00`, `stock_real = 15`, valid EAN-13 **`7790001000033`**, with 1 safe lot (`today + 240d`).
     - `DEMO-004` — `Protector Solar FPS 50 150ml`, Familia `03` (`Cosmética`, 21% VAT), `pcio_com_siva = 11200.00`, `stock_real = 0`, valid EAN-13 **`7790001000040`**, with 1 zero-stock lot (`today + 180d`).
  3. Every Hero SKU's `cod_barra` passes standard GS1 EAN-13 modulo-10 check-digit validation (`ean13_with_check_digit`).
  4. Hero SKUs are excluded from random `ghost_indices` and pre-seeded `audit_records` sampling (all 4 start unaudited / `Pendientes` with their exact deterministic stock).

### `S2`: Offline Printable EAN-13 Barcode Sheet (`docs/demo/barcodes.html`)
- **Given** `docs/demo/barcodes.html` is opened locally in a browser with zero internet access,
- **When** the page loads (and verified by an automated test in `test_seed_hero_articles.py`),
- **Then**:
  1. All 4 Hero SKUs (`DEMO-001`..`DEMO-004`) render with valid, scannable **inline `<svg>`** EAN-13 barcodes (`7790001000019`, `7790001000026`, `7790001000033`, `7790001000040`) and zero external CDN (`http://` / `https://`) script/stylesheet/image references.
  2. Each card displays the SKU, product name, family/VAT rate, theoretical stock, and suggested live-demo action (Baja `17`, Exacto `30`, Alta `18`, Sin Stock).

### `S3`: Runtime-Gated Quick-Login Role Buttons on `/login` (`frontend-web/`)
- **Given** the Next.js standalone `web` container or dev server serving `/login`,
- **When** `DEMO_MODE` is unset or not equal to `"true"` (production default),
- **Then**:
  1. `/login` (`app/login/page.tsx`, Server Component with `export const dynamic = "force-dynamic"`) passes `demoAccounts={undefined}` to `<LoginForm />`.
  2. Zero demo quick-login buttons and zero demo email/password literals appear in the rendered HTML, DOM, or client-side `LoginForm.tsx` bundle.
- **When** `DEMO_MODE=true` is set in the server runtime environment (without rebuilding the image),
- **Then**:
  1. The Server Component passes the 3 demo accounts (`auditor@globalmedica.com`, `supervisor@globalmedica.com`, `admin@globalmedica.com`, password `123456`) as props to `<LoginForm />`.
  2. `<LoginForm />` renders 3 compact role buttons (`Auditor`, `Supervisor`, `Administrador`). Clicking any button invokes `login(email, password)` and redirects to `/dashboard` on success (or displays the error banner on failure).

### `S4`: Local Demo Compose Override (`docker-compose.demo.yml`)
- **Given** `docker compose -f docker-compose.yml -f docker-compose.demo.yml` with profiles `with-db`, `demo`, and `quick-tunnel`,
- **When** running `docker compose -f docker-compose.yml -f docker-compose.demo.yml --profile with-db --profile demo --profile quick-tunnel config -q`,
- **Then** validation exits `0`, and:
  1. `backend`, `seed`, and `web` include local `build:` contexts (`./backend` and `./frontend-web`) so local changes run without pushing to GHCR.
  2. `web` receives `DEMO_MODE: "true"` at runtime.
  3. `proxy` overrides `SERVER_NAME: ":8080"` so plain HTTP on `:8080` works even if `.env` has a domain configured.
  4. `quick-tunnel` (profile `quick-tunnel`) runs `cloudflare/cloudflared:latest` with `command: ["tunnel", "--no-autoupdate", "--url", "http://proxy:8080"]`, `depends_on: [proxy]`, on `backend-net`.
  5. Base `docker-compose.yml` remains untouched.

### `S5`: Single-Command Demo Orchestrator (`scripts/devops/demo.sh`)
- **Given** a fresh or existing workspace at `DEMO_ROOT` (defaulting to repo root),
- **When** running `./scripts/devops/demo.sh <command>`:
  1. **External-DB Safety Guard (applies to `start` and `reset`):** If `.env` sets `DB_HOST` to any non-empty value other than `mariadb`, OR sets any of `DATABASE_URL`, `ARTICLES_DATABASE_URL`, `USERS_DATABASE_URL`, `ANALYTICS_DATABASE_URL` to a non-empty value, `demo.sh` MUST abort immediately with a clear error message and exit non-zero before starting containers or seeding.
  2. `start [--no-tunnel] [--build]`:
     - Bootstraps `.env` from `.env.example` (`chmod 600`) if absent. For empty `SECRET_KEY`, generates a 48-byte URL-safe secret; for empty `DB_PASSWORD` / `MARIADB_APP_PASSWORD`, sets **both to the same** alphanumeric/hex password (avoiding `| & \ @ / # % :`); for empty `MARIADB_ROOT_PASSWORD`, generates an alphanumeric/hex password. Never prints secrets to stdout/stderr and never overwrites non-empty values.
     - Starts `mariadb`, `backend`, `web`, `proxy` using `docker-compose.yml` + `docker-compose.demo.yml` (`--profile with-db`, passing `--build` when requested), waits for `http://127.0.0.1:${HTTP_PORT:-8080}/api/v1/health` to report `"status":"healthy"`.
     - Executes the one-shot `seed` service (`--profile demo`, using `--build` if requested).
     - Unless `--no-tunnel` is passed:
       - If `CLOUDFLARE_TUNNEL_TOKEN` is non-empty in `.env`: starts `--profile tunnel` (`cloudflared`) and prints `DEMO_PUBLIC_URL` (if set in `.env`) or a note to open the hostname configured in Cloudflare Zero Trust.
       - Otherwise: starts `--profile quick-tunnel` and polls `quick-tunnel` logs (up to `TUNNEL_TIMEOUT`, default `30`s) to extract and print the live `https://*.trycloudflare.com` URL.
     - Prints a structured Demo Cheat Sheet (local URL, HTTPS tunnel URL/status, `docs/demo/barcodes.html`, 3 demo credentials, and the 4 Hero SKUs with their valid EAN-13 codes).
     - Exits `0` on success, non-zero on guard/health/prerequisite failure.
  3. `reset`: Enforces the External-DB Safety Guard, runs `seed` against the running stack without dropping volumes or restarting MariaDB/backend, verifies `/api/v1/health`, and exits `0`.
  4. `tunnel`: Starts the tunnel (named or quick-tunnel) if not running and prints the active `trycloudflare.com` URL (or `DEMO_PUBLIC_URL` / named-tunnel status).
  5. `status`: Prints container status, health probe result, and active quick-tunnel URL (if running).
  6. `stop`: Runs `down` across `--profile with-db --profile demo --profile tunnel --profile quick-tunnel` so all containers (including `mariadb` and tunnels) stop cleanly while preserving volumes.
- **And** `bash -n scripts/devops/demo.sh` exits `0`, and `backend/tests/unit/test_demo_script.py` verifies all subcommands and the external-DB guard via stub binaries.

---

## 4. Module & File Boundaries

| Component | Target Files | Risk |
| :--- | :--- | :--- |
| Hero SKUs & EAN-13 helper | `backend/scripts/seed.py`, `backend/tests/db/test_seed_hero_articles.py` | Low |
| Offline Barcode Sheet | `docs/demo/barcodes.html` | Low |
| Runtime Demo Login | `frontend-web/app/login/page.tsx`, `frontend-web/components/auth/LoginForm.tsx`, `frontend-web/components/auth/LoginForm.test.tsx` | Low–Medium |
| Demo Compose Override | `docker-compose.demo.yml` | High (Tier 3) |
| Demo CLI Orchestrator | `scripts/devops/demo.sh`, `backend/tests/unit/test_demo_script.py` | High (Tier 3) |
| Docs Update | `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md` | Low |

---

## 5. Verification Commands

- **Backend tests:** `cd backend && ./.venv/bin/pytest tests/db/test_seed_hero_articles.py tests/db/test_seed_output.py tests/db/test_seed_urls.py tests/unit/test_demo_script.py`
- **Backend lint:** `cd backend && ./.venv/bin/ruff check . && ./.venv/bin/ruff format --check .`
- **Frontend tests & typecheck & build:** `cd frontend-web && npm test && npx tsc --noEmit && npm run lint && npm run build`
- **Compose validation:** `docker compose config -q && docker compose -f docker-compose.yml -f docker-compose.demo.yml --profile with-db --profile demo --profile quick-tunnel config -q`
- **Shell syntax:** `bash -n scripts/devops/demo.sh`
