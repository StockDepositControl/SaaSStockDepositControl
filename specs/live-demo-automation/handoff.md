# Handoff Log: Live Demo Automation, Deterministic Hero SKUs & Runtime Demo Login

- **Spec:** `specs/live-demo-automation/spec.md`
- **Tasks:** `specs/live-demo-automation/tasks.md`
- **Current Phase:** `Ready for Implementation (Handoff to Opus 5.5)`

---

## 1. Handoff Status

- **Spec Status:** `Approved` (Approved by fede on 2026-12-02)
- **Assigned Builder:** `Opus 5.5`
- **Risk Tier:** `Tier 3 (Critical)` — touches `scripts/devops/**` and `docker-compose*.yml`
- **Completed Tasks:** None
- **Pending Tasks:** `T1`, `T2`, `T3`

---

## 2. Durable Decisions & Rationale

| Date | Actor | Decision | Rationale / Tradeoff |
| :--- | :--- | :--- | :--- |
| 2026-12-02 | Antigravity | Pass `demoAccounts` from Server Component `app/login/page.tsx` only when `process.env.DEMO_MODE === "true"` | Keeps demo credentials out of both production HTML and client JS bundles while reusing the exact same production Next.js standalone image. |
| 2026-12-02 | Antigravity | Support both Cloudflare Quick Tunnel (`trycloudflare.com`) and Named Tunnel (`CLOUDFLARE_TUNNEL_TOKEN`) | Enables zero-config HTTPS camera barcode scanning on a presenter's phone during live presencial demos while still honoring a custom domain if configured. |
| 2026-12-02 | Antigravity | Add fail-closed External-DB Safety Guard in `demo.sh` | Because `seed.py` wipes all rows and `quick-tunnel` exposes 1-click demo login, `demo.sh` must refuse to run if `.env` points to any external DB (`DB_HOST != mariadb` or any `*_DATABASE_URL` set). |
| 2026-12-02 | Antigravity | Use `docker-compose.demo.yml` override with `build:` on `backend`/`seed`/`web` and `SERVER_NAME: ":8080"` on `proxy` | Keeps base `docker-compose.yml` unchanged for production while guaranteeing local changes are built and plain HTTP on `:8080` works for `quick-tunnel`. |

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

## 4. Next Action

- **Opus 5.5** to implement `T1` → `T2` → `T3` in vertical TDD slices (`<= 400` changed lines per commit) following `specs/live-demo-automation/spec.md` (`S1`–`S5`) and `specs/live-demo-automation/tasks.md`.
- After build & local verification commands pass, run Tier 3 read-only adversarial verification before merge.
