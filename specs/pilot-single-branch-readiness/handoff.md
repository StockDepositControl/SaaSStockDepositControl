# Handoff Log: Single-Branch Pilot Readiness

- **Spec:** `specs/pilot-single-branch-readiness/spec.md`
- **Tasks:** `specs/pilot-single-branch-readiness/tasks.md`
- **ADR:** `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md`
- **Current Phase:** `Completed (All T1–T8 + Tier 3 Adversarial Fixes Verified)`
- **Engram Topic Key:** `spec/pilot-single-branch-readiness/decisions`

---

## 1. Handoff Status

- **Spec Status:** `Approved`
- **Last Updated By:** `Antigravity`
- **Completed Tasks:** `T1 (b6857b5), T2 (1f44b2c), T3 (6e4d88b), T4 (b0d18b8), T5 (103c211), T6 (0e9ea65), T7 (3de1a9b), T8 (0f40c6a), Adversarial Fixes (191354c), T9 Hardening by Claude Opus (2bb8d54)`
- **Pending Tasks:** `None — Final Tier 3 Re-Verification: PASS (0 blocking defects)`

---

## 2. Spec-Challenge Notes (Claude `architect/spec-challenge` — 2026-12-01)

- **Blocking Findings Resolved:**
  - `B1` (Read/write session mismatch — `register_single_audit` called unscoped `get_active_session_id` without tenant/date filter): Resolved in `S3` & `T3` — unified both read and write paths on `WorkSessionService.get_or_create_active_session(tenant_id, branch_id, now)` with explicit AC for audits registered before any dashboard visit.
  - `B2` (Per-tenant email uniqueness breaks unauthenticated login `scalar_one_or_none`): Resolved in `S6` & `T5` — enforce global case-insensitive email uniqueness with exact `409 Conflict`.
  - `B3` (`branches.id_branch` autoincrement PK vs ERP `id_sucursal` collision in Phase 2): Resolved via `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md` — Phase 1 aligns `id_branch == ERP id_sucursal` via explicit PK upsert in `bootstrap_pilot.py` and records the Phase 2 migration path (`erp_branch_id` + per-branch DB connection registry).
  - `B4` (`RUN_MIGRATIONS_ARTICLES` defaults to `true` even when unset in `.env`): Resolved in `S8` & `T8` — both `backend/docker-entrypoint.sh` and `verify-local-package.sh` fail fast whenever `ARTICLES_DATABASE_URL` is non-empty and `RUN_MIGRATIONS_ARTICLES` is not explicitly `"false"`.
- **Important Findings Resolved:**
  - Pinned exact HTTP status codes (`401`, `403`, `409`, `400`, `404`), atomic batch `403` rejection, strict tenant scoping on `GET/POST /enterprises` and `POST /branches`, explicit `(tenant_id, branch_id)` in `get_stock_positions_batch`, zero-new-dep regex email validation (avoiding `email-validator`), UTC storage of local-day `WorkSession` windows + `tzdata` in `Ask First`, safe no-op `downgrade()` for roles migration, `record_tenants` upsert in `bootstrap_pilot.py`, backend-owned `DEFAULT_DEPOSIT_ID`, `"Exportar CSV"` in `/reports`, `notFound()` assertion in `/debug`, kept existing `useCameraPermissions.ts` HTTPS guard, and split `T1`–`T8` into `<= 400`-line slices.
- **Resolution:** `Spec & tasks revised; ready for human Status: Approved`

---

## 3. Durable Decisions & Rationale

| Date | Actor | Decision | Rationale / Tradeoff | Engram / ADR Ref |
|---|---|---|---|---|
| `2026-12-01` | `Human + Antigravity` | Phase 1 targets 1-branch, 1-deposit, Web-only pilot; multi-branch DB routing deferred to Phase 2 | Each branch has its own local ERP DB (`db_articles`); validating operations in 1 branch first avoids premature multi-DB complexity | `docs/adr/0003-pilot-branch-id-and-db-articles-isolation.md` |
| `2026-12-01` | `Antigravity + Claude` | Store `work_sessions` boundaries in naive UTC derived from `APP_TIMEZONE` local dates | Keeps `opened_at`/`closed_at` in the exact same timezone as `audit_records.scan_timestamp` (UTC) while eliminating the 21:00 local-time session split | `spec/pilot-single-branch-readiness/decisions` |
| `2026-12-01` | `Antigravity + Claude` | Enforce global email uniqueness (`409 Conflict`) on `POST /api/v1/users` | Login has no `tenant_id` in request payload; global uniqueness prevents `MultipleResultsFound` (500) during authentication | `spec/pilot-single-branch-readiness/decisions` |

---

## 4. Open Questions & Blockers

- `Q1:` Resolved — `tzdata>=2024.1` approved and added to `backend/requirements.txt`.
- `Q2:` Resolved — Cloudflare Quick Tunnel + `http://localhost:8080` offline fallback documented as primary in-person demo flow in `docs/deploy/local-onpremise-runbook.md`.

## 5. Tier 3 Adversarial Diff Review Resolution (Claude `reviewer/adversarial-diff-review`)

- **Blocking #1 (`S7.6` CSV export shape):** Fixed `csvExport.ts` and `csvExport.test.ts` to match real backend `ApiShrinkageReportResponse.line_items`, `ApiGoodsReceivedReportResponse.line_items`, and `ApiDailyInventoryBalanceResponse.daily_summaries`.
- **Blocking #2 (`S2` `articles.py` tenant fallback):** Replaced `_tenant_id_from_claims` with `extract_tenant_id` (401 on missing/invalid `tenant_id`).
- **Blocking #3 (`§7` financial masking on `/stock/audit` & `/audit/batch`):** Added `AuditEntryPublicOut` and `AuditBatchPublicOut` structurally omitting `monto_valorizado` for field roles (`supervisor`, `auditor`).
- **Bootstrap pre-check:** Validated `db_users` branch/email ownership before committing `db_analytics.record_tenants`.

## 6. Next Action

- Ready for human review / merge into `main` and pilot deployment.
