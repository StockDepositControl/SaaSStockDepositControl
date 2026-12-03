#!/usr/bin/env bash
# ==============================================================================
# SaaS Stock Deposit Control — Live Demo Orchestrator
#
#   demo.sh start [--no-tunnel] [--build]   bootstrap .env, start stack, seed
#   demo.sh reset                           re-seed the running stack (~3s)
#   demo.sh tunnel                          start/show the HTTPS tunnel
#   demo.sh status                          containers, health and tunnel URL
#   demo.sh stop                            stop every demo container (keeps volumes)
#
# Demo only: seeding wipes all rows, so the script refuses to run against any
# database other than the bundled `mariadb` container.
#
# Isolation: every Compose call uses its own project (-p, default
# `saas-stock-demo`, override with DEMO_COMPOSE_PROJECT_NAME), so containers,
# networks and the `mariadb_data` volume never collide with an on-premise
# `saas-stock` installation. The script refuses to target the production project.
# Running both stacks at the same time still needs distinct HTTP_PORT and
# MARIADB_PORT values in .env.
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# DEMO_ROOT lets tests (and unusual layouts) point the script at another tree.
PROJECT_ROOT="${DEMO_ROOT:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
ENV_FILE="${PROJECT_ROOT}/.env"
ENV_EXAMPLE="${PROJECT_ROOT}/.env.example"

HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"
HEALTH_INTERVAL="${HEALTH_INTERVAL:-5}"
TUNNEL_TIMEOUT="${TUNNEL_TIMEOUT:-30}"
TUNNEL_STATUS=""

PRODUCTION_PROJECT="saas-stock"
demo_project="${DEMO_COMPOSE_PROJECT_NAME:-saas-stock-demo}"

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
  tunnel                         Start the HTTPS tunnel (named if CLOUDFLARE_TUNNEL_TOKEN
                                 is set, otherwise a trycloudflare.com quick tunnel).
  status                         Show containers, health and the quick-tunnel URL.
  stop                           Stop all demo containers (volumes are kept).
EOF
}

# --- .env helpers (never source .env, never print values) ---------------------

# Shared awk prelude: does this .env line assign ENV_KEY? Accepts the forms the
# Compose dotenv parser accepts: CRLF, leading blanks, `export `, blanks around
# the separator and YAML-style `KEY: value`. Sets `rest` to the raw value.
ENV_LINE_AWK='
    function assigns(raw,    line) {
        line = raw
        sub(/\r$/, "", line)
        sub(/^[ \t]+/, "", line)
        sub(/^export[ \t]+/, "", line)
        if (substr(line, 1, length(key)) != key) return 0
        rest = substr(line, length(key) + 1)
        if (rest !~ /^[ \t]*[=:]/) return 0
        sub(/^[ \t]*[=:][ \t]*/, "", rest)
        return 1
    }
'

# Last assignment wins; quotes and unquoted ` # comments` are stripped.
env_get() {
    [ -f "${ENV_FILE}" ] || return 0
    ENV_KEY="$1" awk "${ENV_LINE_AWK}"'
        BEGIN { key = ENVIRON["ENV_KEY"]; found = 0 }
        assigns($0) {
            q = substr(rest, 1, 1)
            if (q == "\"" || q == "\047") {
                rest = substr(rest, 2)
                stop = index(rest, q)
                if (stop > 0) rest = substr(rest, 1, stop - 1)
            } else {
                sub(/[ \t]+#.*$/, "", rest)
                sub(/[ \t]+$/, "", rest)
            }
            value = rest
            found = 1
        }
        END { if (found) printf "%s", value }
    ' "${ENV_FILE}"
}

# Replace every assignment of KEY (any accepted form) with a single KEY=value,
# or append it. The value travels via the environment, so any character is
# safe (no sed escaping).
env_set() {
    local key="$1" tmp
    tmp="$(mktemp "${ENV_FILE}.XXXXXX")"
    ENV_KEY="${key}" ENV_VALUE="$2" awk "${ENV_LINE_AWK}"'
        BEGIN { key = ENVIRON["ENV_KEY"]; val = ENVIRON["ENV_VALUE"]; done = 0 }
        assigns($0) { if (!done) print key "=" val; done = 1; next }
        { print }
        END { if (!done) print key "=" val }
    ' "${ENV_FILE}" > "${tmp}"
    chmod 600 "${tmp}"
    mv "${tmp}" "${ENV_FILE}"
}

# Copy a (possibly user-chosen) secret into KEY so Compose reads it back
# unchanged: values with blanks, $, quotes, backslashes, backticks or a leading
# # are single-quoted (literal in Compose). A value with a single quote cannot
# be expressed that way, so refuse instead of writing a mismatching password.
env_set_literal() {
    local key="$1" value="$2"
    case "${value}" in
        *"'"*) die "Cannot copy the password into ${key}: it contains a single quote. Set DB_PASSWORD and MARIADB_APP_PASSWORD to the same value manually." ;;
        *[[:space:]]* | *'$'* | *'"'* | *'\'* | *'`'* | '#'*) env_set "${key}" "'${value}'" ;;
        *) env_set "${key}" "${value}" ;;
    esac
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
        env_set_literal DB_PASSWORD "${app_pw}"
        log_info "Synchronized DB_PASSWORD with MARIADB_APP_PASSWORD."
    elif [ -z "${app_pw}" ]; then
        env_set_literal MARIADB_APP_PASSWORD "${db_pw}"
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

# Values never reach stdout/stderr: messages name the variable only.
guard_env_file() {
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

# Source of truth: the configuration Compose would actually run, which also
# reflects other env files and interpolation the .env reader cannot see.
guard_compose_resolved() {
    local rendered var hosts host
    rendered="$(compose --profile with-db --profile demo config --format json 2>/dev/null)" ||
        die "Refusing to run: could not render the Compose configuration to rule out an external database."
    for var in "${EXTERNAL_DB_URL_VARS[@]}"; do
        if grep -Eq "\"${var}\"[[:space:]]*:[[:space:]]*\"[^\"]" <<< "${rendered}"; then
            die "Refusing to run: ${var} resolves to a value in the Compose configuration (external database)."
        fi
    done
    hosts="$(grep -Eo '"DB_HOST"[[:space:]]*:[[:space:]]*"[^"]*"' <<< "${rendered}" |
        sed -E 's/^.*:[[:space:]]*"//; s/"$//' || true)"
    [ -n "${hosts}" ] ||
        die "Refusing to run: DB_HOST not found in the Compose configuration; cannot rule out an external database."
    while IFS= read -r host; do
        if [ -n "${host}" ] && [ "${host}" != "mariadb" ]; then
            die "Refusing to run: DB_HOST resolves to an external database in the Compose configuration."
        fi
    done <<< "${hosts}"
}

# Runs before any command and before every Compose call: the demo must never
# operate on the production Compose project (containers, network, volumes).
guard_demo_project_name() {
    local LC_ALL=C production_project
    [[ "${demo_project}" =~ ^[a-z0-9][a-z0-9_-]*$ ]] ||
        die "DEMO_COMPOSE_PROJECT_NAME must match ^[a-z0-9][a-z0-9_-]*\$ (lowercase letters, digits, '_' and '-')."
    production_project="$(effective_value COMPOSE_PROJECT_NAME)"
    if [ "${demo_project}" = "${PRODUCTION_PROJECT}" ] || [ "${demo_project}" = "${production_project}" ]; then
        die "Refusing to run: demo project '${demo_project}' is the production Compose project. Set DEMO_COMPOSE_PROJECT_NAME to a dedicated name (default: saas-stock-demo)."
    fi
}

guard_bundled_database() {
    guard_demo_project_name
    guard_env_file
    guard_compose_resolved
}

# Non-numeric or zero values would make the wait loops spin forever.
validate_timing() {
    local name
    for name in HEALTH_TIMEOUT TUNNEL_TIMEOUT; do
        [[ "${!name}" =~ ^[0-9]+$ ]] || die "${name} must be a non-negative integer (seconds)."
    done
    [[ "${HEALTH_INTERVAL}" =~ ^[1-9][0-9]*$ ]] || die "HEALTH_INTERVAL must be a positive integer (seconds)."
}

# --- Compose & health ---------------------------------------------------------

require_compose() {
    docker compose version >/dev/null 2>&1 || die "Docker Compose v2 ('docker compose') is required."
    [ -f "${PROJECT_ROOT}/docker-compose.yml" ] || die "docker-compose.yml not found in ${PROJECT_ROOT}."
    [ -f "${PROJECT_ROOT}/docker-compose.demo.yml" ] || die "docker-compose.demo.yml not found in ${PROJECT_ROOT}."
}

compose() {
    guard_demo_project_name
    docker compose -p "${demo_project}" --project-directory "${PROJECT_ROOT}" \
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
            die "Stack did not become healthy within ${HEALTH_TIMEOUT}s. Check: docker compose -p ${demo_project} logs backend"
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

# --- Tunnels -----------------------------------------------------------------

quick_tunnel_url() {
    compose --profile quick-tunnel logs --no-color quick-tunnel 2>/dev/null |
        grep -Eo 'https://[A-Za-z0-9-]+\.trycloudflare\.com' | tail -n 1 || true
}

wait_for_quick_tunnel_url() {
    local elapsed=0 url
    while :; do
        url="$(quick_tunnel_url)"
        if [ -n "${url}" ]; then
            printf '%s' "${url}"
            return 0
        fi
        [ "${elapsed}" -ge "${TUNNEL_TIMEOUT}" ] && return 1
        sleep 1
        elapsed=$((elapsed + 1))
    done
}

# Sets TUNNEL_STATUS; returns non-zero when no public URL could be determined.
start_tunnel() {
    if [ -n "$(effective_value CLOUDFLARE_TUNNEL_TOKEN)" ]; then
        log_info "Starting named Cloudflare Tunnel..."
        if ! compose --profile with-db --profile tunnel up -d cloudflared; then
            TUNNEL_STATUS="failed to start (check: docker compose -p ${demo_project} logs cloudflared)"
            log_warn "Named tunnel failed to start."
            return 1
        fi
        local public_url
        public_url="$(effective_value DEMO_PUBLIC_URL)"
        TUNNEL_STATUS="${public_url:-named tunnel running; open the public hostname configured in Cloudflare Zero Trust}"
        return 0
    fi

    log_info "Starting Cloudflare Quick Tunnel (timeout ${TUNNEL_TIMEOUT}s)..."
    if ! compose --profile with-db --profile quick-tunnel up -d quick-tunnel; then
        TUNNEL_STATUS="failed to start (check: docker compose -p ${demo_project} logs quick-tunnel)"
        log_warn "Quick tunnel failed to start."
        return 1
    fi
    local url
    if url="$(wait_for_quick_tunnel_url)"; then
        TUNNEL_STATUS="${url}"
        return 0
    fi
    TUNNEL_STATUS="pending (run: ./scripts/devops/demo.sh tunnel)"
    log_warn "Quick tunnel URL not found within ${TUNNEL_TIMEOUT}s; check: docker compose -p ${demo_project} logs quick-tunnel"
    return 1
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
    # Before bootstrap: never touch a .env that points at real data.
    guard_bundled_database
    bootstrap_env
    # Again: a freshly created .env comes from .env.example, which is unchecked.
    guard_bundled_database

    log_info "Starting mariadb, backend, web and proxy..."
    compose --profile with-db up -d ${build[@]+"${build[@]}"} mariadb backend web proxy
    wait_for_health
    run_seed ${build[@]+"${build[@]}"}

    TUNNEL_STATUS="disabled (--no-tunnel)"
    if [ "${tunnel}" = true ]; then
        # A missing tunnel URL must not fail an otherwise working local demo.
        start_tunnel || true
    fi
    print_cheat_sheet "${TUNNEL_STATUS}"
}

cmd_reset() {
    require_compose
    [ -f "${ENV_FILE}" ] || die ".env not found; run 'demo.sh start' first."
    guard_bundled_database
    probe_health || die "Stack is not running or not healthy; run 'demo.sh start' first."
    # --no-deps: the stack is already healthy; never restart mariadb/backend.
    run_seed --no-deps
    wait_for_health
    log_info "Demo data reset."
}

cmd_tunnel() {
    require_compose
    [ -f "${ENV_FILE}" ] || die ".env not found; run 'demo.sh start' first."
    # A public tunnel with one-click demo logins must never front real data.
    guard_bundled_database
    start_tunnel || die "Tunnel is not available: ${TUNNEL_STATUS}"
    log_info "HTTPS tunnel: ${TUNNEL_STATUS}"
}

cmd_status() {
    require_compose
    compose "${ALL_PROFILES[@]}" ps

    if probe_health; then
        log_info "Health: healthy ($(health_url))"
    else
        log_info "Health: unreachable ($(health_url))"
    fi

    local running url
    running="$(compose "${ALL_PROFILES[@]}" ps --status running --services 2>/dev/null || true)"
    if grep -qx 'quick-tunnel' <<< "${running}"; then
        url="$(quick_tunnel_url)"
        log_info "Quick tunnel: ${url:-starting (URL not in logs yet)}"
    elif grep -qx 'cloudflared' <<< "${running}"; then
        log_info "Named tunnel: running"
    else
        log_info "Tunnel: not running"
    fi
}

cmd_stop() {
    require_compose
    compose "${ALL_PROFILES[@]}" down
    log_info "Demo stopped (volumes preserved)."
}

main() {
    local command="${1:-}"
    [ $# -gt 0 ] && shift
    validate_timing
    guard_demo_project_name
    case "${command}" in
        start) cmd_start "$@" ;;
        reset) cmd_reset ;;
        tunnel) cmd_tunnel ;;
        status) cmd_status ;;
        stop) cmd_stop ;;
        -h | --help | help) usage ;;
        *)
            usage
            exit 2
            ;;
    esac
}

main "$@"
