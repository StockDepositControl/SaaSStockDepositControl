# Handoff Log: System Administrator Role, Simple Username Registration, and User Profile

- **Spec:** `specs/system-admin-self-registration-profile/spec.md`
- **Tasks:** `specs/system-admin-self-registration-profile/tasks.md`
- **Current Phase:** `Verify (Antigravity + Cross-Vendor Claude Review)`
- **Engram Topic Key:** `spec/system-admin-self-registration-profile/decisions`

---

## 1. Handoff Status

- **Spec Status:** `Approved`
- **Last Updated By:** `Antigravity`
- **Completed Tasks:** `T1, T2, T3, T4, T5, T6, T7, T8, T9, T10`
- **Pending Tasks:** `Tier 3 Adversarial Diff Review`

## 2. Spec-Challenge Notes (Tier 3 Cross-Vendor Review Before Human Approval)

- **Reviewer:** Claude (`architect/spec-challenge`, Tier 3, Task `T0`, 2026-12-15)
- **Initial Verdict:** `NOT READY FOR APPROVAL` (6 Blocking `B1–B6`, 11 Important `I1–I11`, 6 Minor `M1–M6`)
- **Contradictions & Gaps Addressed in Spec v2:**
  - `B1` (Upgrade lockout): Added `backend/scripts/manage_sysadmin.py` CLI spec (create/promote/transfer, exit codes `0/2/3/4`, idempotent) and `bootstrap_pilot.py` non-demotion rule (`S1`, `T6`).
  - `B2` (T1 self-verification failure): Moved minimal `seed.py`/`bootstrap_pilot.py` `username` compatibility into `T1` and moved `LoginCredentials` change to `T3`.
  - `B3` (Migration rollback): Defined `downgrade()` refusal when `email IS NULL`, re-runnable DDL checks, and pre-upgrade backup in runbook (`S8`, `T1`, `T10`).
  - `B4` (Backfill algorithm): Specified exact `user_id ASC` local-part sanitization, padding, 64-char truncation, collision suffixing, and stdout mapping report (`A3`, `S8`). Raised `Q1` for human confirmation on transition login.
  - `B5` (Branchless activation -> branch 1): Enforced branch requirement before activating `supervisor`/`auditor`, rejected clearing branch of active `supervisor`/`auditor`, rejected deleting branch with active assigned staff (`409`), and made audit writes fail closed (`403`) when JWT lacks `branch_id` (`A5`, `S5`, `S6`).
  - `B6` (Status codes & anti-enumeration): Fixed exact status table (`400` identical + dummy bcrypt for unknown/wrong password, `403` inactive after valid password, `400` wrong `current_password` to avoid `httpClient.ts` logout on `401`, `503` unresolvable tenant) (`§4`, `S5`, `S7`).
  - `I1–I11` & `M1–M6`: Added 72-byte UTF-8 bcrypt check (`422`), registration abuse controls (`PUBLIC_REGISTRATION_ENABLED` + `MAX_PENDING_USERS_PER_TENANT` -> `429`), `FOR UPDATE` tenant lock for singleton sysadmin, per-method RBAC matrix for `branches.py`/`enterprises.py`, null-name fallback in `orchestrator.py` and `mappers.ts`, Compose env wiring (`T10`), DB reload on `/profile`, MariaDB migration test, existing test paths (`tests/domain/`), missing frontend files (`TopBar`, `StatusBadge`, `/audit` redirect), and re-sliced into `T1–T10` (`<= 400` lines each).
- **Resolution:** `Approved by Human (2026-12-15): Q1=username only, Q2=approved, Q3=accepted; building T1–T10`

## 3. Durable Decisions & Rationale

| Date | Actor | Decision | Rationale / Tradeoff | Engram / ADR Ref |
|---|---|---|---|---|
| `2026-12-15` | `Human + Antigravity` | Introduce 4th exclusive role `administrador_sistema` (max 1 per tenant, `FOR UPDATE` lock) for user/role/branch management while keeping `administrador`, `supervisor`, `auditor` for operations and financial reports. | Enforces strict separation between IAM/access governance and operational/financial reporting (`pcio_com_siva`, `monto_valorizado`). | `docs/adr/0005-system-admin-username-auth-and-profile.md` |
| `2026-12-15` | `Human + Antigravity` | Add globally unique lowercase `username` column to `db_users.users` (backfilled deterministically from `email` local-parts) and make `email`, `first_name`, `last_name` nullable. | Enables simple username+password registration/login without breaking legacy user rows or audit traceability. | `docs/adr/0005-system-admin-username-auth-and-profile.md` |
| `2026-12-15` | `Human + Antigravity` | Public self-registration creates an inactive `auditor` (`is_active=false`, `branch_id=null`) pending branch assignment and activation by `administrador_sistema`. | Prevents unauthorized floor access or silent branch-1 fallback before the System Administrator verifies the user and assigns their branch. | `docs/adr/0005-system-admin-username-auth-and-profile.md` |

## 4. Delegation Sessions

| Date | Task | Agent | Prompt ID | Tier | Status |
|---|---|---|---|---|---|
| `2026-12-15` | `T0` | `claude` | `architect/spec-challenge` | `3` | `Completed (6B / 11I / 6M addressed in v2)` |
| `2026-12-15` | `V1` | `claude` | `reviewer/adversarial-diff-review` | `3` | `FAIL (3B + I1/I2/I4/I6/I7/I9) — fixed in 851f62a, bf7cb15` |
| `2026-12-15` | `V2` | `claude` | `reviewer/adversarial-diff-review` | `3` | `FAIL (N1/N2/N3 fixed in edc9e9a; I5 added to ci.yml in 3e5b866)` |
| `2026-12-15` | `V3` | `claude` | `reviewer/adversarial-diff-review` | `3` | `PASS on S1-S7/S9; FAIL on B1/B2 (docs) + B3 (live MariaDB CI pending) — B1/B2/O1/O3/O4 fixed locally` |
| V1 | claude | - | 0762d616-e7bd-4457-b17e-95d76048b5be | - | 2026-12-15 |
| V2 | claude | - | f6beb551-5c69-4f6f-aa02-7c390a39e74b | - | 2026-12-15 |
| V3 | claude | - | f749625a-5ba9-4e48-a6d8-4940f71e4ce1 | - | 2026-12-15 |

## 5. Prompt Versions

- `architect/spec-challenge` (resolved via `ai-delegate`)

| V1 | reviewer/adversarial-diff-review@v3 | - | - | - | - |
| V2 | reviewer/adversarial-diff-review@v3 | - | - | - | - |
| V3 | reviewer/adversarial-diff-review@v3 | - | - | - | - |
| V3 | reviewer/adversarial-diff-review@v3 | - | - | - | - |
## 6. Open Questions & Blockers

- None. Spec approved on 2026-12-15.

## 7. Next Action

- Push `feat/system-admin-self-registration-profile` (with explicit user authorization) so GitHub Actions `migrations-smoke` executes the live MariaDB populated backfill + downgrade-guard check (`B3` / `S8`), closing final Tier 3 sign-off.
