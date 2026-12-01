# ADR-0003: Single-Branch Pilot ID Alignment & Read-Only `db_articles` Isolation

- **Status:** Proposed
- **Date:** 2026-12-01
- **Spec:** `specs/pilot-single-branch-readiness/spec.md`

## Context

The platform is being rolled out in two phases for a multi-branch pharmacy enterprise where **each branch maintains its own local ERP MariaDB (`db_articles`)**:

1. **Phase 1 (Pilot):** Deploy on-premise in 1 pilot branch (1 single deposit, Web-only with HTTPS camera scanning) to validate operational fit.
2. **Phase 2 (Multi-Branch):** Expand to branches 2..N of the same enterprise.

Two architectural tensions were identified during pre-pilot audit and Tier 3 Spec-Challenge:

1. **Branch PK vs. ERP `id_sucursal`:** `SQLAlchemyStockRepository` queries `db_articles.stock_por_deposito` using `id_empresa == tenant_id` and `id_sucursal == branch_id`. However, `db_users.branches.id_branch` is a global autoincrement primary key. In Phase 2, two separate branch ERPs could both use `id_sucursal = 1`, causing a PK collision if `branches.id_branch` is expected to equal `id_sucursal` globally.
2. **Accidental DDL on External ERP (`db_articles`):** `RUN_MIGRATIONS_ARTICLES` defaults to `true` in `docker-compose.yml` and `backend/docker-entrypoint.sh`. If an operator configures `ARTICLES_DATABASE_URL` pointing to a live pharmacy ERP and forgets to set `RUN_MIGRATIONS_ARTICLES=false`, container startup attempts to run Alembic migrations against the ERP database.

## Decision

1. **Phase 1 Branch ID Alignment (Explicit Debt Documented):**
   - For the Phase 1 single-branch pilot, `backend/scripts/bootstrap_pilot.py` explicitly upserts `db_users.enterprises(tenant_id=<erp_id_empresa>)` and `db_users.branches(id_branch=<erp_id_sucursal>, tenant_id=<erp_id_empresa>)` so `stock_por_deposito` queries align with zero schema changes to `db_users.branches`.
   - **Phase 2 Migration Path:** Before onboarding Branch 2 with its own ERP database, we will introduce an explicit `erp_branch_id` mapping column (plus per-branch `db_articles` connection configuration or branch-local deployment topology) so internal `branches.id_branch` is decoupled from external ERP `id_sucursal`.

2. **Fail-Closed Read-Only Guard for `db_articles`:**
   - Whenever `ARTICLES_DATABASE_URL` is non-empty, both `backend/docker-entrypoint.sh` and `scripts/devops/verify-local-package.sh` MUST fail fast (exit non-zero) unless `RUN_MIGRATIONS_ARTICLES` is explicitly set to `false`.
   - `.env.example` documents `RUN_MIGRATIONS_ARTICLES=false` for hybrid on-premise deployments.

## Consequences

- **Positive:** Phase 1 ships quickly with zero unnecessary multi-DB abstraction and guarantees the pharmacy's external ERP database is protected against accidental Alembic migrations even when `.env` omits `RUN_MIGRATIONS_ARTICLES`.
- **Negative / Tradeoff:** Phase 2 will require a non-breaking additive migration (`erp_branch_id` / connection registry) before connecting a second branch whose local ERP reuses `id_sucursal = 1`.
