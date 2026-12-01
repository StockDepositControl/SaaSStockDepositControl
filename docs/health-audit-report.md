# Onboarding & Health Audit Report (Legacy / Production)

- **Repository:** `SaaSStockDepositControl`
- **Date:** `2026-11-30`
- **Prompt Used:** `reviewer/health-audit@v1` (read-only)
- **Baseline Commit:** `62cf60f` (`main`, post-`v1.0`, PR #43)

## 1. Executive Summary & Top 5 Risks

El proyecto es un monorepo maduro (**post-`v1.0`**, 43 PRs mergeados) con arquitectura hexagonal bien preservada en `backend/` (FastAPI + SQLAlchemy 2.0 async + 3 DBs lógicas MariaDB), un cliente web productivo en `frontend-web/` (Next.js 16 + React 19 + Vitest), y CI/CD en GitHub Actions con despliegue contenerizado (`docker-compose.yml` + Caddy). **`frontend-mobile/` queda explícitamente fuera del alcance del proyecto** (candidato a retiro/deprecación). Las suites en alcance pasan en verde (**436 tests en backend**, **152 tests en frontend-web**, `tsc --noEmit` OK en web, `ruff check .` OK, `docker compose config -q` OK).

**Top 5 Risks:**
1. **Ruta `/debug` sin guarda de entorno en Next.js (`frontend-web/app/debug/page.tsx:10-92`):** Expone una consola interactiva de 498 líneas con cambio de identidad mock y botón `client.resetData()` sin restricción de `NODE_ENV !== 'production'`.
2. **Aislamiento parcial en `TenantAuthMiddleware` (`backend/api/middlewares/tenant_auth.py:21-45`):** Si `branch_id` o `user_id` falla la conversión `int(...)` tras haberse seteado `tenant_id`, el `except ValueError: pass` deja el `ContextVar` parcialmente poblado; además no hay limpieza explícita en `finally`.
3. **CORS permisivo para redes privadas en producción (`backend/api/main.py:73-82`):** `local_network_regex` con `allow_credentials=True`, `allow_methods=["*"]` y `allow_headers=["*"]` está activo incondicionalmente sin discriminar `ENVIRONMENT=production`.
4. **Deuda de gobernanza e higiene de secretos (`AGENTS.md`, `.gitignore:1-10`, `backend/requirements.txt:1-12`):** `AGENTS.md` carece de `## High-Risk Surfaces` (falla `ai-workflow doctor`), `.gitignore` solo ignora `.env` (faltan `.env.*`, `*.pem`, `*.key`), y `backend/requirements.txt` usa rangos abiertos (`>=`) sin lockfile.
5. **Deuda técnica y observabilidad básica (`backend/adapters/database/connection.py:104`, `backend/api/main.py:29`):** 1052 deprecation warnings en `pytest` (`datetime.utcnow()`, `StaticPool`), logging no estructurado sin `request_id`/`tenant_id`, y sin suite E2E automatizada.

## 2. Eight-Axis Audit Findings

### 2.1 Architecture
- **Fortalezas:** Separación hexagonal limpia en `backend/app/` (7 módulos de dominio: `articles`, `branches`, `enterprises`, `movements`, `reports`, `users`, `work_sessions`), `backend/adapters/` (repositorios SQLAlchemy, multi-tenant, JWT/bcrypt) y `backend/api/` (routers versionados `/api/v1/*`). Tres motores/pools separados (`db_articles`, `db_users`, `db_analytics`) con migraciones Alembic independientes.
- **Puntos de atención:**
  - `backend/api/main.py:11` manipula `sys.path.insert(0, ...)` en tiempo de importación en lugar de empaquetar `backend` con `pyproject.toml`.
  - `frontend-web/app/audit/page.tsx` (644 líneas) y `frontend-web/app/debug/page.tsx` (498 líneas) concentran lógica de estado/UI que conviene modularizar.
  - `frontend-mobile/` y `shared/` (si ya no comparte código con mobile) quedan fuera de alcance y son candidatos a retiro ordenado.

### 2.2 Tech Debt
- **1052 warnings en `pytest`:** Mayoritariamente por `datetime.utcnow()` deprecado (`backend/scripts/seed.py:469,528`, modelos SQLAlchemy y tests), `SADeprecationWarning` por `StaticPool` inferido vía `mode=memory` (`backend/adapters/database/connection.py:104`, `backend/tests/db/conftest.py:17-19`) y `HTTP_422_UNPROCESSABLE_ENTITY` (`backend/tests/api/test_users_routes.py`).
- **Specs históricas sin archivar:** `specs/` mezcla 20 archivos planos `SPEC-*.md` del flujo SDD anterior con 6 carpetas de specs `Approved` (5 ya completadas/mergeadas: `catalog-audited-by-attribution`, `catalog-server-pagination-search`, `ci-fixes`, `fix-search-stock-enrichment`, `portable-deployment-cicd`; y `local-onpremise-deployment` con T1–T3 hechas y T4 pendiente).
- **Archivo sobrante de init:** `.gitlab-ci.yml` generado por `ai-workflow init` no aplica porque el CI/CD oficial corre en GitHub Actions (`.github/workflows/`).

### 2.3 Security
- **Fortalezas:** Validación estricta de `SECRET_KEY` en producción (`backend/api/main.py:35-46`), containers non-root, single-origin proxy con Caddy, `gitleaks` configurado (`.gitleaks.toml`), permisos mínimos y actions pineadas por SHA en `.github/workflows/ci.yml:16-39`.
- **Hallazgos:**
  - `frontend-web/app/debug/page.tsx:10-92`: ruta `/debug` accesible sin guard de entorno.
  - `backend/api/middlewares/tenant_auth.py:21-45`: parsing parcial de claims en `ContextVar` sin reset en `finally`.
  - `backend/api/main.py:73-82`: `allow_origin_regex` de LAN privada siempre activo con `allow_credentials=True`.
  - `.gitignore:1-10`: faltan `.env.*` (excepto `.env.example`), `*.pem` y `*.key` (`PROJ-GITIGNORE`).

### 2.4 Dependencies
- `backend/requirements.txt:1-12`: todas las dependencias están declaradas con `>=` sin archivo lock (`requirements.lock` / hashes), reduciendo reproducibilidad de builds.
- **Deriva de runtime Python:** El venv local (`backend/.venv`) corre sobre **Python 3.14**, mientras CI (`.github/workflows/ci.yml:77`) y `AGENTS.md` especifican **Python 3.12**.
- `frontend-web/package.json` (Next `^16.4.3`, React `19.2.4`, Vitest `^2.1.8`) mantiene lockfile actualizado. (`frontend-mobile/` queda fuera de alcance.)

### 2.5 Infra
- **Fortalezas:** `docker compose config -q` y `bash -n` sobre `scripts/devops/deploy.sh`, `scripts/devops/verify-local-package.sh` y `docker/mariadb/01-init-dbs.sh` pasan sin errores. `.github/workflows/ci.yml` valida `ruff`, `pytest`, smoke test de las 3 DBs en MariaDB 10.11 (incluyendo `downgrade`/`upgrade` de reversibilidad), web, mobile y Docker. Existen `cd.yml` y `mobile-release.yml`.
- **Hallazgos:**
  - `specs/local-onpremise-deployment/handoff.md`: queda pendiente `T4` para cerrar el paquete on-premise.
  - `justfile` y `Makefile` recién generados por `ai-workflow init` aún contienen placeholders y deben conectarse a los comandos reales del monorepo.

### 2.6 Observability
- **Fortalezas:** Health check multi-DB real en `backend/api/v1/health.py:18-62` (`GET /health` y `GET /api/v1/health`), probando `db_articles`, `db_users` y `db_analytics` y devolviendo `503` si alguna falla.
- **Brechas:** Logging basado únicamente en `logging.getLogger(__name__)` sin formato estructurado JSON, sin `request_id` / `tenant_id` en el contexto de logs, y sin métricas exportables (Prometheus/OTel) ni alertas definidas.

### 2.7 Tests
- **Backend:** `436 passed, 1052 warnings` (`ruff check .` OK). Buena cobertura por capas (`unit/`, `domain/`, `adapters/`, `api/`, `db/`, `reports/`).
- **Frontend Web:** `19 test files, 152 passed`, `npx tsc --noEmit` OK.
- **Frontend Mobile:** **Fuera de alcance** (excluido del plan de pruebas y candidato a deprecación/retiro junto con `.github/workflows/mobile-release.yml` y el job `mobile` de `ci.yml`).
- **E2E:** No hay suite E2E automatizada (Playwright/Cypress) integrada al contrato de comandos (`e2e`).

### 2.8 Docs
- **Fortalezas:** Documentación abundante y valiosa (`README.md`, `GLOSSARY.md`, `docs/ARCHITECTURE.md`, `docs/API_DOCUMENTATION.md`, `docs/openapi.json`, `docs/deploy/local-onpremise-runbook.md`, `docs/diagrams/*.mmd`, `docs/cliente/*`, `docs/adr/0001-catalog-audited-by-attribution.md`).
- **Brechas:**
  - `AGENTS.md` carece de `## High-Risk Surfaces` (bloquea `ai-workflow doctor --project`).
  - Solo existe 1 ADR (`0001-catalog-audited-by-attribution.md`) pese a decisiones arquitectónicas críticas previas (3 DBs lógicas, single-origin Caddy, RBAC por campo).
  - Las carpetas Diátaxis recién creadas (`docs/{tutorials,how-to,reference,explanation}/index.md`) están vacías y deberían enlazar a la documentación ya existente.

## 3. Prioritized Backlog (Impact x Effort x Risk)
| ID | Axis | Finding (`file:line`) | Impact | Effort | Risk | Target Spec |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `B-01` | `Security` | Ruta `/debug` sin guarda de entorno (`frontend-web/app/debug/page.tsx:10-92`) | `H` | `S` | `H` | `harden-debug-and-cors` |
| `B-02` | `Security` | `TenantAuthMiddleware` deja `ContextVar` parcial y sin `finally` (`backend/api/middlewares/tenant_auth.py:21-45`) | `H` | `S` | `H` | `harden-tenant-auth-middleware` |
| `B-03` | `Security` | `local_network_regex` CORS activo en producción (`backend/api/main.py:73-82`) | `M` | `S` | `H` | `harden-debug-and-cors` |
| `B-04` | `Docs` | `AGENTS.md` sin `## High-Risk Surfaces` y `.gitignore` sin `*.pem`/`*.key`/`.env.*` | `M` | `S` | `M` | `workflow-v3-alignment` |
| `B-05` | `Tech Debt` | Retiro/deprecación de `frontend-mobile/` y workflows asociados (`.github/workflows/mobile-release.yml`, job `mobile` en `ci.yml`) | `M` | `S` | `L` | `deprecate-frontend-mobile` |
| `B-06` | `Tech Debt` | 1052 deprecation warnings (`datetime.utcnow()`, `StaticPool`) en backend (`backend/adapters/database/connection.py:104`) | `M` | `M` | `L` | `backend-deprecation-cleanup` |
| `B-07` | `Dependencies` | `backend/requirements.txt:1-12` sin pineo/lockfile y deriva Python 3.12 vs 3.14 local | `M` | `S` | `M` | `backend-dependency-pinning` |
| `B-08` | `Observability` | Logs no estructurados sin `request_id`/`tenant_id` (`backend/api/main.py:29`) | `M` | `M` | `L` | `structured-logging-observability` |
| `B-09` | `Infra` | Cerrar tarea pendiente `T4` de `specs/local-onpremise-deployment/` y alinear `justfile`/`Makefile` | `M` | `S` | `L` | `local-onpremise-deployment` |

## 4. Characterization Test Plan
- **Backend multi-tenant & auth (`backend/api/middlewares/tenant_auth.py`, `backend/api/v1/auth.py`):** Fijar comportamiento observable para tokens válidos, expirados, claims `tenant_id`/`branch_id`/`user_id` malformados y ausencia de contaminación entre requests consecutivos.
- **Flujo crítico de auditoría y catálogo (`backend/api/v1/articles.py`, `backend/api/v1/stock.py`, `backend/app/articles/orchestrator.py`):** Mantener como red de seguridad las regresiones de enriquecimiento de stock, atribución `audited_by` y enmascaramiento RBAC por rol (`AUDITOR`, `SUPERVISOR`, `ADMINISTRADOR`).
- **Health & Migrations (`backend/api/v1/health.py`, `backend/migrations/`):** Asegurar tests determinísticos de respuesta `200`/`503` con fallos parciales en cualquiera de las 3 DBs lógicas.

## 5. Strangler Fig Plan
El proyecto ya cuenta con arquitectura hexagonal limpia en el backend, por lo que no requiere reescritura mayor; las migraciones incrementales recomendadas son:
1. **Deprecación ordenada de `frontend-mobile/`:** Excluir o retirar `frontend-mobile/`, `.github/workflows/mobile-release.yml` y el job `mobile` en `.github/workflows/ci.yml` mediante una spec `--type deprecation` y checklist `docs/decommission-checklist.md`.
2. **Descomposición de vistas web sobredimensionadas:** Extraer hooks/subcomponentes de `frontend-web/app/audit/page.tsx` (644 LOC) manteniendo los tests existentes en `frontend-web/app/audit/page.test.tsx` en verde -> retirar código monolítico.
3. **Transición ordenada de specs SDD v2 -> ai-workflow v3.1:** Mantener `specs/SPEC-*.md` como histórico (o mover a `specs/archive/` en un cambio dedicado), cerrar `T4` de `local-onpremise-deployment`, y operar todos los nuevos cambios desde `ai-workflow new-spec <slug>` con triage de Tiers.
