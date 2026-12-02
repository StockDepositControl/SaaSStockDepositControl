#!/usr/bin/env bash
# ==============================================================================
# SaaS Stock Deposit Control — Live Demo Orchestrator
#
#   demo.sh start [--no-tunnel] [--build]   bootstrap .env, start stack, seed
#   demo.sh reset                           re-seed the running stack (~3s)
#   demo.sh stop                            stop every demo container (keeps volumes)
#
# Demo only: seeding wipes all rows, so the script refuses to run against any
# database other than the bundled `mariadb` container.
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# DEMO_ROOT lets tests (and unusual layouts) point the script at another tree.
PROJECT_ROOT="${DEMO_ROOT:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
ENV_FILE="${PROJECT_ROOT}/.env"
ENV_EXAMPLE="${PROJECT_ROOT}/.env.example"

HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"
HEALTH_INTERVAL="${HEALTH_INTERVAL:-5}"

EXTERNAL_DB_URL_VARS=(DATABASE_URL ARTICLES_DATABASE_URL USERS_DATABASE_URL ANALYTICS_DATABASE_URL)
ALL_PROFILES=(--profile with-db --profile demo --profile tunnel --profile quick-tunnel)

log_info() { echo "[demo] $*"; }
log_warn() { echo "[demo] WARN: $*" >&2; }
die() {
    echo "[demo] ERROR: $*" >&2
    exit 1
}

usage() {
    cat >&2 <<'EOF'
Usage: demo.sh <command> [options]

Commands:
  start [--no-tunnel] [--build]  Bootstrap .env, start the stack, wait for health,
                                 seed demo data and print the cheat sheet.
  reset                          Re-seed the running stack (no volume reset).
  stop                           Stop all demo containers (volumes are kept).
EOF
}

# --- .env helpers (never source .env, never print values) ---------------------

# Last assignment wins, surrounding quotes stripped.
env_get() {
    local key="$1" value
    [ -f "${ENV_FILE}" ] || return 0
    value="$(grep -E "^${key}=" "${ENV_FILE}" | tail -n 1 | cut -d= -f2-)" || true
    value="${value%$'\r'}"
    value="${value#\"}"
    value="${value%\"}"
    value="${value#\'}"
    value="${value%\'}"
    printf '%s' "${value}"
}

# Replace (or append) KEY=value; the value travels via the environment so any
# character is safe (no sed escaping).
env_set() {
    local key="$1" tmp
    tmp="$(mktemp "${ENV_FILE}.XXXXXX")"
    ENV_KEY="${key}" ENV_VALUE="$2" awk '
        BEGIN { key = ENVIRON["ENV_KEY"]; val = ENVIRON["ENV_VALUE"]; done = 0 }
        index($0, key "=") == 1 { print key "=" val; done = 1; next }
        { print }
        END { if (!done) print key "=" val }
    ' "${ENV_FILE}" > "${tmp}"
    chmod 600 "${tmp}"
    mv "${tmp}" "${ENV_FILE}"
}

random_hex() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
random_urlsafe() { head -c 48 /dev/urandom | base64 | tr '+/' '-_' | tr -d '=\n'; }

bootstrap_env() {
    if [ ! -f "${ENV_FILE}" ]; then
        [ -f "${ENV_EXAMPLE}" ] || die "Neither .env nor .env.example found in ${PROJECT_ROOT}."
        (umask 077 && cp "${ENV_EXAMPLE}" "${ENV_FILE}")
        log_info "Created .env from .env.example."
    fi
    chmod 600 "${ENV_FILE}"

    if [ -z "$(env_get SECRET_KEY)" ]; then
        env_set SECRET_KEY "$(random_urlsafe)"
        log_info "Generated SECRET_KEY."
    fi

    local db_pw app_pw
    db_pw="$(env_get DB_PASSWORD)"
    app_pw="$(env_get MARIADB_APP_PASSWORD)"
    if [ -z "${db_pw}" ] && [ -z "${app_pw}" ]; then
        db_pw="$(random_hex)"
        env_set DB_PASSWORD "${db_pw}"
        env_set MARIADB_APP_PASSWORD "${db_pw}"
        log_info "Generated DB_PASSWORD / MARIADB_APP_PASSWORD."
    elif [ -z "${db_pw}" ]; then
        env_set DB_PASSWORD "${app_pw}"
        log_info "Synchronized DB_PASSWORD with MARIADB_APP_PASSWORD."
    elif [ -z "${app_pw}" ]; then
        env_set MARIADB_APP_PASSWORD "${db_pw}"
        log_info "Synchronized MARIADB_APP_PASSWORD with DB_PASSWORD."
    elif [ "${db_pw}" != "${app_pw}" ]; then
        log_warn "DB_PASSWORD and MARIADB_APP_PASSWORD differ; the backend may fail to connect."
    fi

    if [ -z "$(env_get MARIADB_ROOT_PASSWORD)" ]; then
        env_set MARIADB_ROOT_PASSWORD "$(random_hex)"
        log_info "Generated MARIADB_ROOT_PASSWORD."
    fi
}

# --- External-DB Safety Guard -------------------------------------------------

# Compose gives shell variables precedence over .env, so both are checked.
effective_value() {
    local key="$1"
    if [ -n "${!key:-}" ]; then
        printf '%s' "${!key}"
    else
        env_get "${key}"
    fi
}

guard_bundled_database() {
    local host var
    host="$(effective_value DB_HOST)"
    if [ -n "${host}" ] && [ "${host}" != "mariadb" ]; then
        die "Refusing to run: DB_HOST points to an external database. The demo seed wipes all data; use DB_HOST=mariadb."
    fi
    for var in "${EXTERNAL_DB_URL_VARS[@]}"; do
        if [ -n "$(effective_value "${var}")" ]; then
            die "Refusing to run: ${var} is set (external database). The demo seed wipes all data; unset it to use the bundled MariaDB."
        fi
    done
}

# --- Compose & health ---------------------------------------------------------

require_compose() {
    docker compose version >/dev/null 2>&1 || die "Docker Compose v2 ('docker compose') is required."
    [ -f "${PROJECT_ROOT}/docker-compose.yml" ] || die "docker-compose.yml not found in ${PROJECT_ROOT}."
    [ -f "${PROJECT_ROOT}/docker-compose.demo.yml" ] || die "docker-compose.demo.yml not found in ${PROJECT_ROOT}."
}

compose() {
    docker compose --project-directory "${PROJECT_ROOT}" \
        -f "${PROJECT_ROOT}/docker-compose.yml" \
        -f "${PROJECT_ROOT}/docker-compose.demo.yml" "$@"
}

http_port() {
    local port
    port="$(env_get HTTP_PORT)"
    printf '%s' "${port:-8080}"
}

health_url() { printf 'http://127.0.0.1:%s/api/v1/health' "$(http_port)"; }

probe_health() {
    local body
    body="$(curl -fsS --max-time 5 "$(health_url)" 2>/dev/null)" || return 1
    printf '%s' "${body}" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"healthy"'
}

wait_for_health() {
    local elapsed=0
    log_info "Waiting for $(health_url) (timeout ${HEALTH_TIMEOUT}s)..."
    until probe_health; do
        if [ "${elapsed}" -ge "${HEALTH_TIMEOUT}" ]; then
            die "Stack did not become healthy within ${HEALTH_TIMEOUT}s. Check: docker compose logs backend"
        fi
        sleep "${HEALTH_INTERVAL}"
        elapsed=$((elapsed + HEALTH_INTERVAL))
    done
    log_info "Stack is healthy."
}

run_seed() {
    local build_flag=("$@")
    log_info "Seeding demo data..."
    compose --profile with-db --profile demo run --rm ${build_flag[@]+"${build_flag[@]}"} seed ||
        die "Seeding failed."
}

# --- Cheat sheet --------------------------------------------------------------

print_cheat_sheet() {
    local tunnel_line="$1"
    cat <<EOF

================================ DEMO CHEAT SHEET ================================
 Local URL     : http://localhost:$(http_port)
 HTTPS tunnel  : ${tunnel_line}
 Barcode sheet : ${PROJECT_ROOT}/docs/demo/barcodes.html  (docs/demo/barcodes.html)

 Demo logins (password 123456) — quick-login buttons on /login:
   Auditor        auditor@globalmedica.com
   Supervisor     supervisor@globalmedica.com
   Administrador  admin@globalmedica.com

 Hero SKUs (EAN-13)       Theoretical stock   Suggested action
   DEMO-001 7790001000019        20            Baja 17 (count 3) + FEFO lots
   DEMO-002 7790001000026        30            Exacto 30
   DEMO-003 7790001000033        15            Alta 18 (count 33)
   DEMO-004 7790001000040         0            Sin Stock

 Reset data: ./scripts/devops/demo.sh reset    Stop: ./scripts/devops/demo.sh stop
==================================================================================
EOF
}

# --- Commands -----------------------------------------------------------------

cmd_start() {
    local tunnel=true build=()
    while [ $# -gt 0 ]; do
        case "$1" in
            --no-tunnel) tunnel=false ;;
            --build) build=(--build) ;;
            *)
                usage
                exit 2
                ;;
        esac
        shift
    done

    require_compose
    bootstrap_env
    guard_bundled_database

    log_info "Starting mariadb, backend, web and proxy..."
    compose --profile with-db up -d ${build[@]+"${build[@]}"} mariadb backend web proxy
    wait_for_health
    run_seed ${build[@]+"${build[@]}"}

    local tunnel_line="disabled (--no-tunnel)"
    if [ "${tunnel}" = true ]; then
        tunnel_line="not started (run: ./scripts/devops/demo.sh tunnel)"
    fi
    print_cheat_sheet "${tunnel_line}"
}

cmd_reset() {
    require_compose
    [ -f "${ENV_FILE}" ] || die ".env not found; run 'demo.sh start' first."
    guard_bundled_database
    probe_health || die "Stack is not running or not healthy; run 'demo.sh start' first."
    run_seed
    wait_for_health
    log_info "Demo data reset."
}

cmd_stop() {
    require_compose
    compose "${ALL_PROFILES[@]}" down
    log_info "Demo stopped (volumes preserved)."
}

main() {
    local command="${1:-}"
    [ $# -gt 0 ] && shift
    case "${command}" in
        start) cmd_start "$@" ;;
        reset) cmd_reset ;;
        stop) cmd_stop ;;
        -h | --help | help) usage ;;
        *)
            usage
            exit 2
            ;;
    esac
}

main "$@"
