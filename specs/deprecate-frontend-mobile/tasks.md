# Implementation Tasks: Deprecate & Remove `frontend-mobile`

- **Spec Reference:** `specs/deprecate-frontend-mobile/spec.md` (`Status` must be `Approved` before execution)
- **Delivery Strategy:** Reviewable work-unit slices, dependency-ordered.

---

## Task Breakdown

### `T1`: Remove CI/CD workflows and Dependabot config for `frontend-mobile`
- **Covers Spec IDs:** `S1` (partial), `S2`
- **Dependencies:** `None`
- **Route:** `inline`
- **Risk Tier:** `medium (CI/CD pipeline modification)`
- **Target Modules / Files:**
  - Delete `.github/workflows/mobile-release.yml`
  - Edit `.github/workflows/ci.yml` (remove `mobile` output, `mobile` path filter, `mobile` job, and `mobile` from `ci-success.needs`)
  - Edit `.github/dependabot.yml` (remove `/frontend-mobile` entry)
- **Acceptance Criteria:**
  - [x] `.github/workflows/mobile-release.yml` deleted.
  - [x] `.github/workflows/ci.yml` and `.github/dependabot.yml` parse as valid YAML and contain zero `frontend-mobile` / `mobile` job references.
- **Verification Command:** `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml')); yaml.safe_load(open('.github/dependabot.yml'))"` and `! grep -rn "frontend-mobile\|mobile-release" .github/`
- **Status:** `[x] done (uncommitted working tree)`

---

### `T2`: Remove `frontend-mobile/` workspace directory
- **Covers Spec IDs:** `S1`, `S4`
- **Dependencies:** `T1`
- **Route:** `inline`
- **Risk Tier:** `low (pure deletion of out-of-scope workspace; reversible via git)`
- **Target Modules / Files:**
  - Delete `frontend-mobile/`
- **Acceptance Criteria:**
  - [x] `frontend-mobile/` directory removed cleanly.
  - [x] `shared/` preserved and `frontend-web` + `backend` + `docker compose` checks pass with zero regressions.
- **Verification Command:** `(cd backend && .venv/bin/pytest -q && .venv/bin/ruff check .) && (cd frontend-web && npm test && npx tsc --noEmit && npm run build) && docker compose config -q`
- **Status:** `[x] done (uncommitted working tree)`

---

### `T3`: Clean up agent definitions, active docs, and record ADR
- **Covers Spec IDs:** `S3`
- **Dependencies:** `T2`
- **Route:** `inline`
- **Risk Tier:** `low (documentation & agent config)`
- **Target Modules / Files:**
  - Delete `.agents/agents/mobile_development/`
  - Edit `antigravity.yaml`, `AGENTS.md`, `GLOSSARY.md`, `.agents/agents/web_development/agent.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/MANUAL_TESTING_AND_DEMO_GUIDE.md`
  - Create `docs/adr/0002-deprecate-frontend-mobile.md`
- **Acceptance Criteria:**
  - [x] Zero active dead references to `frontend-mobile`, `mobile-release`, or `mobile-development-agent` outside `specs/`, `docs/health-audit-report.md`, and `docs/adr/`.
  - [x] `docs/adr/0002-deprecate-frontend-mobile.md` created.
- **Verification Command:** `! grep -rn --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.codegraph --exclude-dir=specs --exclude=health-audit-report.md --exclude-dir=adr "frontend-mobile\|mobile-release\|mobile-development-agent" .`
- **Status:** `[x] done (uncommitted working tree)`
