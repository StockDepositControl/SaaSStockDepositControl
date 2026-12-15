# ADR-0005: Exclusive System Administrator Role, Username Auth, and Self-Service Profile

- **Status:** Accepted
- **Date:** 2026-12-15
- **Spec:** `specs/system-admin-self-registration-profile/spec.md`

## Context

Previously, any user with the operational `administrador` role could manage users and roles, login required an email address, there was no public self-registration, and users had no way to view their role/username or change their own credentials.

Business governance now requires:
1. A single exclusive **Administrador de sistema** (`administrador_sistema`) per tenant responsible solely for user access, role assignment, and branch assignment, strictly separated from financial reporting (`administrador`, `pcio_com_siva`, `monto_valorizado`).
2. Simple self-registration with `username` and confirmed password, starting as an inactive `auditor` without a branch until enabled and assigned a branch by `administrador_sistema`.
3. Username-based authentication and a self-service **Perfil** module (`/profile`).

## Decision

1. **4th Canonical RBAC Role with Concurrency-Safe Singleton Invariant:**
   - Added `administrador_sistema` alongside `administrador`, `supervisor`, and `auditor`.
   - Restricted `/api/v1/users/**` and branch write operations (`POST/PUT/DELETE /api/v1/branches/**`) strictly to `administrador_sistema`. Disabled HTTP enterprise mutations (`POST/PUT/DELETE /api/v1/enterprises/**` -> `403`, CLI only) to prevent cascade-deleting tenant users/sysadmin.
   - Enforced at most 1 `administrador_sistema` per tenant inside the database transaction via `SELECT ... FROM enterprises WHERE tenant_id = :tid FOR UPDATE` before checking existing holders.
   - Preserved financial separation: `/api/v1/reports/**` and `pcio_com_siva` / `monto_valorizado*` remain strictly exclusive to `administrador`.
   - Added idempotent operator CLI `backend/scripts/manage_sysadmin.py` for initial upgrade provisioning and atomic role transfer (`--transfer-demote-to`).

2. **Username Identifier & Nullable Legacy Profile Columns (`db_users`):**
   - Added globally unique lowercase `username VARCHAR(64) NOT NULL` (`idx_users_username`) in Alembic revision `d4e5f6a7b8c9`, deterministically backfilled from existing `email` local-parts ordered by `user_id ASC` with collision suffixing and stdout mapping output.
   - Relaxed `email`, `first_name`, and `last_name` to nullable; added `username` fallbacks in `ArticleCatalogOrchestrator` (`audited_by`) and frontend `mapToDomainUser`.
   - `downgrade()` refuses when NULL profile rows exist to prevent silent data loss or lockout, and never deletes seeded roles.

3. **Fail-Closed Branch Scope, Anti-Enumeration Login & Public Registration Abuse Controls:**
   - `POST /api/v1/auth/register` creates an inactive `auditor` (`is_active=false`, `branch_id=null`), gated by `PUBLIC_REGISTRATION_ENABLED` (`403`), `MAX_PENDING_USERS_PER_TENANT` (`429`), `DEFAULT_TENANT_ID` resolution (`503`), and bcrypt 72-byte UTF-8 password validation (`422`).
   - `UserService` rejects activating a `supervisor`/`auditor` without a branch (`400`), rejects clearing an active operator's branch (`400`), and `DELETE /api/v1/branches/{id}` rejects deleting a branch with active operators (`409`). Audit writes fail closed (`403`) if JWT `branch_id` is absent.
   - `POST /api/v1/auth/login` runs dummy bcrypt verification on unknown usernames and returns identical `400 "Invalid credentials"` for unknown username or wrong password, returning `403 "User account is inactive"` only after verifying a valid password.

4. **Self-Service Profile (`/api/v1/profile`, `/profile`):**
   - Reloads user state from `db_users` (rejecting inactive accounts with `403`).
   - `PATCH /api/v1/profile/credentials` uses `extra="forbid"`, validates `current_password` (returning `400`, never `401`, so `httpClient.ts` does not clear the session on typos), and returns a fresh signed JWT built from DB state.

## Consequences

- **Positive:**
  - Clear separation of duties between IAM (`administrador_sistema`), financial reporting (`administrador`), and floor auditing (`supervisor`/`auditor`).
  - Zero-friction self-registration without risking unauthorized branch access before sysadmin approval.
  - Self-service credential updates without forced logouts or mass-assignment risk.
- **Negative / Accepted Tradeoffs:**
  - Existing JWTs remain stateless until expiration (`ACCESS_TOKEN_EXPIRE_MINUTES`) on non-profile routes; immediate cross-route revocation is deferred (would require a server-side token blocklist).
  - Self-service password recovery is out of scope for v1 (no reset endpoint or CLI is included in this change; password resets remain a future enhancement / manual operator DB intervention).
