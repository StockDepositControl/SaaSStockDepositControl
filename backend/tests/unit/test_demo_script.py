"""
Behavioural tests for scripts/devops/demo.sh (S5) using stub docker/curl/sleep
binaries, plus structural checks on docker-compose.demo.yml (S4).
"""

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
DEMO = REPO / "scripts" / "devops" / "demo.sh"

DOCKER_STUB = """#!/usr/bin/env bash
echo "docker $*" >> "$CALLS_LOG"
case "$*" in
  "compose version"*) exit "${STUB_COMPOSE_VERSION_RC:-0}" ;;
  *" logs "*) printf '%s\\n' "${STUB_TUNNEL_LOG:-}" ;;
  *" ps "*) printf '%s\\n' "${STUB_PS:-}" ;;
  *" run "*) exit "${STUB_SEED_RC:-0}" ;;
  *" config "*)
    printf '%s\\n' "${STUB_CONFIG:-$SAFE_CONFIG}"
    exit "${STUB_CONFIG_RC:-0}"
    ;;
  *" up "*)
    case "$*" in
      *"${STUB_UP_FAIL:-__never__}"*) exit 1 ;;
    esac
    ;;
esac
"""

# Shape of `docker compose config --format json` for a bundled-DB stack.
SAFE_CONFIG = (
    '{"services": {"seed": {"environment": {"DB_HOST": "mariadb", '
    '"DATABASE_URL": "", "ARTICLES_DATABASE_URL": "", '
    '"USERS_DATABASE_URL": "", "ANALYTICS_DATABASE_URL": ""}}}}'
)

CURL_STUB = """#!/usr/bin/env bash
echo "curl $*" >> "$CALLS_LOG"
if [ -n "${STUB_UNHEALTHY:-}" ]; then
  exit 7
fi
echo '{"status": "healthy"}'
"""

SLEEP_STUB = """#!/usr/bin/env bash
echo "sleep $*" >> "$CALLS_LOG"
"""

SAFE_ENV = (
    "SECRET_KEY=k" + "x" * 40 + "\n"
    "DB_HOST=mariadb\n"
    "DB_PASSWORD=apppw\n"
    "MARIADB_APP_PASSWORD=apppw\n"
    "MARIADB_ROOT_PASSWORD=rootpw\n"
    "HTTP_PORT=8080\n"
    "CLOUDFLARE_TUNNEL_TOKEN=\n"
)

HERO_CODES = ["7790001000019", "7790001000026", "7790001000033", "7790001000040"]


@pytest.fixture
def sandbox(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    shutil.copy(REPO / ".env.example", root / ".env.example")
    (root / ".env").write_text(SAFE_ENV)
    (root / "docker-compose.yml").write_text("services: {}\n")
    (root / "docker-compose.demo.yml").write_text("services: {}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (
        ("docker", DOCKER_STUB),
        ("curl", CURL_STUB),
        ("sleep", SLEEP_STUB),
    ):
        path = bin_dir / name
        path.write_text(body)
        path.chmod(0o755)
    return tmp_path, root


def run_demo(sandbox, *args, env=None):
    tmp_path, root = sandbox
    log = tmp_path / "calls.log"
    full_env = {
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "DEMO_ROOT": str(root),
        "CALLS_LOG": str(log),
        "SAFE_CONFIG": SAFE_CONFIG,
        **(env or {}),
    }
    result = subprocess.run(
        ["bash", str(DEMO), *args],
        env=full_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,  # a hang (e.g. an endless wait loop) fails instead of blocking
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return result, calls


def compose_calls(calls, verb):
    return [c for c in calls if c.startswith("docker compose") and f" {verb}" in c]


def env_values(root):
    values = {}
    for line in (root / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            values[key] = value
    return values


def test_script_has_valid_bash_syntax():
    assert subprocess.run(["bash", "-n", str(DEMO)], check=False).returncode == 0


def test_unknown_command_prints_usage_and_fails(sandbox):
    result, calls = run_demo(sandbox, "explode")
    assert result.returncode == 2
    assert "Usage" in result.stderr + result.stdout
    assert not compose_calls(calls, "up")


# --- External-DB Safety Guard -----------------------------------------------


@pytest.mark.parametrize("command", ["start", "reset"])
@pytest.mark.parametrize(
    "env_line",
    [
        "DB_HOST=db.example.com",
        "DB_HOST=host.docker.internal",
        "DATABASE_URL=mysql+aiomysql://u:p@db.example.com/db_articles",
        "ARTICLES_DATABASE_URL=mysql+aiomysql://u:p@erp/db_articles",
        "USERS_DATABASE_URL=mysql+aiomysql://u:p@x/db_users",
        "ANALYTICS_DATABASE_URL=mysql+aiomysql://u:p@x/db_analytics",
    ],
)
def test_guard_refuses_external_database(sandbox, command, env_line):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + env_line + "\n")

    result, calls = run_demo(sandbox, command, "--no-tunnel")

    assert result.returncode != 0
    assert "external database" in result.stderr.lower()
    assert not compose_calls(calls, "up")
    assert not compose_calls(calls, "run")


@pytest.mark.parametrize("command", ["start", "reset"])
def test_guard_honours_shell_environment_overrides(sandbox, command):
    # Compose gives shell variables precedence over .env, so the guard must too.
    result, calls = run_demo(
        sandbox,
        command,
        "--no-tunnel",
        env={"DATABASE_URL": "mysql+aiomysql://u:p@prod/db"},
    )
    assert result.returncode != 0
    assert not compose_calls(calls, "up")
    assert not compose_calls(calls, "run")


@pytest.mark.parametrize("command", ["start", "reset", "tunnel"])
@pytest.mark.parametrize(
    "env_line",
    [
        "export DATABASE_URL=mysql+aiomysql://u:p@prod/db_articles",
        "   DB_HOST=erp.internal",
        "DB_HOST = erp.internal  # on-prem ERP",
        "USERS_DATABASE_URL: mysql+aiomysql://u:p@prod/db_users",
        'export   ARTICLES_DATABASE_URL="mysql+aiomysql://u:p@erp/db"',
        "DB_HOST=erp.internal\r",
    ],
)
def test_guard_parses_every_dotenv_form_compose_accepts(sandbox, command, env_line):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + env_line + "\n")

    result, calls = run_demo(sandbox, command)

    assert result.returncode != 0
    assert "external database" in result.stderr.lower()
    assert not compose_calls(calls, "up")
    assert not compose_calls(calls, "run")


@pytest.mark.parametrize("command", ["start", "reset", "tunnel"])
@pytest.mark.parametrize(
    "config",
    [
        '{"services": {"seed": {"environment": {"DB_HOST": "db.example.com"}}}}',
        '{"services": {"seed": {"environment": {"DATABASE_URL": "mysql://x@y/z"}}}}',
        '{"x": {"ANALYTICS_DATABASE_URL" : "mysql://x@y/db_analytics"}}',
    ],
)
def test_guard_refuses_values_resolved_by_compose(sandbox, command, config):
    # Compose may resolve values the script never sees in .env (other env
    # files, interpolation); its rendered config is the source of truth.
    result, calls = run_demo(sandbox, command, env={"STUB_CONFIG": config})

    assert result.returncode != 0
    assert "external database" in result.stderr.lower()
    assert not compose_calls(calls, "up")
    assert not compose_calls(calls, "run")
    assert "mysql://x@y" not in result.stdout + result.stderr


def test_guard_fails_closed_when_compose_config_has_no_db_host(sandbox):
    result, calls = run_demo(sandbox, "start", env={"STUB_CONFIG": "not json"})
    assert result.returncode != 0
    assert "DB_HOST not found" in result.stderr
    assert not compose_calls(calls, "up")


def test_guard_fails_closed_when_compose_config_cannot_render(sandbox):
    # Even a safe-looking partial output is ignored when compose exits non-zero.
    result, calls = run_demo(sandbox, "start", env={"STUB_CONFIG_RC": "1"})
    assert result.returncode != 0
    assert "could not render" in result.stderr
    assert not compose_calls(calls, "up")


def test_guard_strips_crlf_from_bundled_db_host(sandbox):
    _, root = sandbox
    (root / ".env").write_text(
        SAFE_ENV.replace("DB_HOST=mariadb\n", "DB_HOST=mariadb\r\n")
    )
    result, _ = run_demo(sandbox, "start", "--no-tunnel")
    assert result.returncode == 0, result.stderr


def test_guard_rechecks_env_created_by_bootstrap(sandbox):
    _, root = sandbox
    (root / ".env").unlink()
    (root / ".env.example").write_text("DB_HOST=erp.internal\n")

    result, calls = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode != 0
    assert "external database" in result.stderr.lower()
    assert not compose_calls(calls, "up")


def test_guard_runs_before_env_bootstrap(sandbox):
    _, root = sandbox
    original = "DB_HOST=erp.internal\nDB_PASSWORD=erp-secret\n"
    (root / ".env").write_text(original)

    result, _ = run_demo(sandbox, "start")

    assert result.returncode != 0
    assert (root / ".env").read_text() == original


def test_guard_accepts_bundled_mariadb_with_inline_comment(sandbox):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + "DB_HOST=mariadb  # bundled\n")
    result, _ = run_demo(sandbox, "start", "--no-tunnel")
    assert result.returncode == 0, result.stderr


def test_guard_accepts_bundled_mariadb_and_empty_urls(sandbox):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + "DATABASE_URL=\nDB_HOST=\n")
    result, _ = run_demo(sandbox, "start", "--no-tunnel")
    assert result.returncode == 0, result.stderr


# --- .env bootstrap -----------------------------------------------------------


def test_start_bootstraps_env_with_generated_secrets(sandbox):
    _, root = sandbox
    (root / ".env").unlink()

    result, _ = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode == 0, result.stderr
    env_file = root / ".env"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    values = env_values(root)
    assert re.fullmatch(r"[A-Za-z0-9_-]{64,}", values["SECRET_KEY"])
    assert re.fullmatch(r"[0-9a-f]{32,}", values["DB_PASSWORD"])
    assert values["DB_PASSWORD"] == values["MARIADB_APP_PASSWORD"]
    assert re.fullmatch(r"[0-9a-f]{32,}", values["MARIADB_ROOT_PASSWORD"])
    assert values["MARIADB_ROOT_PASSWORD"] != values["DB_PASSWORD"]
    output = result.stdout + result.stderr
    for key in ("SECRET_KEY", "DB_PASSWORD", "MARIADB_ROOT_PASSWORD"):
        assert values[key] not in output


def test_start_fills_only_empty_values_and_syncs_app_password(sandbox):
    _, root = sandbox
    (root / ".env").write_text(
        "SECRET_KEY=keep-this-secret-key-value-0123456789abcdef\n"
        "DB_HOST=mariadb\n"
        "DB_PASSWORD=\n"
        "MARIADB_APP_PASSWORD=existing|pw&with/odd#chars\n"
        "MARIADB_ROOT_PASSWORD=\n"
    )

    result, _ = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode == 0, result.stderr
    values = env_values(root)
    assert values["SECRET_KEY"] == "keep-this-secret-key-value-0123456789abcdef"
    assert values["MARIADB_APP_PASSWORD"] == "existing|pw&with/odd#chars"
    assert values["DB_PASSWORD"] == values["MARIADB_APP_PASSWORD"]
    assert values["MARIADB_ROOT_PASSWORD"]
    assert "existing|pw" not in result.stdout + result.stderr


def test_start_quotes_synced_password_with_special_characters(sandbox):
    _, root = sandbox
    (root / ".env").write_text(
        SAFE_ENV.replace("DB_PASSWORD=apppw\n", "DB_PASSWORD=\n").replace(
            "MARIADB_APP_PASSWORD=apppw\n", 'MARIADB_APP_PASSWORD="p$w #x "\n'
        )
    )

    result, _ = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode == 0, result.stderr
    # Single quotes: Compose reads the value literally (no $ interpolation,
    # no comment stripping, spaces kept).
    assert "DB_PASSWORD='p$w #x '\n" in (root / ".env").read_text()


def test_start_refuses_to_sync_unquotable_password(sandbox):
    _, root = sandbox
    (root / ".env").write_text(
        SAFE_ENV.replace("DB_PASSWORD=apppw\n", "DB_PASSWORD=\n").replace(
            "MARIADB_APP_PASSWORD=apppw\n", 'MARIADB_APP_PASSWORD="it\'s $x"\n'
        )
    )

    result, calls = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode != 0
    assert "DB_PASSWORD" in result.stderr
    assert "it's" not in result.stdout + result.stderr
    assert not compose_calls(calls, "up")


def test_start_respects_export_prefixed_and_spaced_values(sandbox):
    _, root = sandbox
    (root / ".env").write_text(
        "export SECRET_KEY=keep-this-secret-key-value-0123456789abcdef\n"
        "DB_HOST=mariadb\n"
        "  DB_PASSWORD = shared-pw\n"
        "MARIADB_APP_PASSWORD=\n"
        "MARIADB_ROOT_PASSWORD: rootpw\n"
    )

    result, _ = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode == 0, result.stderr
    text = (root / ".env").read_text()
    assert text.count("SECRET_KEY") == 1
    assert "keep-this-secret-key-value-0123456789abcdef" in text
    assert text.count("DB_PASSWORD") == 1
    assert text.count("MARIADB_ROOT_PASSWORD") == 1
    assert env_values(root)["MARIADB_APP_PASSWORD"] == "shared-pw"


@pytest.mark.parametrize(
    "var,value",
    [
        ("HEALTH_TIMEOUT", "abc"),
        ("HEALTH_INTERVAL", "0"),
        ("HEALTH_INTERVAL", "-5"),
        ("TUNNEL_TIMEOUT", "1.5"),
    ],
)
def test_invalid_timing_values_fail_fast(sandbox, var, value):
    result, calls = run_demo(sandbox, "start", env={var: value})
    assert result.returncode != 0
    assert var in result.stderr
    assert not compose_calls(calls, "up")


# --- start ---------------------------------------------------------------------


def test_start_runs_stack_waits_for_health_and_seeds(sandbox):
    result, calls = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode == 0, result.stderr
    ups = compose_calls(calls, "up")
    assert len(ups) == 1
    assert "-f " in ups[0] and "docker-compose.demo.yml" in ups[0]
    assert "--profile with-db" in ups[0]
    assert re.search(r"up -d mariadb backend web proxy$", ups[0])
    assert "--build" not in ups[0]
    curls = [c for c in calls if c.startswith("curl ")]
    assert curls and "http://127.0.0.1:8080/api/v1/health" in curls[0]
    runs = compose_calls(calls, "run")
    assert len(runs) == 1
    assert "--profile demo" in runs[0] and runs[0].endswith("seed")
    # Health is confirmed before seeding.
    assert calls.index(curls[0]) < calls.index(runs[0])
    assert not any("tunnel" in c for c in compose_calls(calls, "up"))


def test_start_build_flag_rebuilds_stack_and_seed(sandbox):
    result, calls = run_demo(sandbox, "start", "--no-tunnel", "--build")
    assert result.returncode == 0, result.stderr
    assert "--build" in compose_calls(calls, "up")[0]
    assert "--build" in compose_calls(calls, "run")[0]


def test_start_prints_cheat_sheet(sandbox):
    result, _ = run_demo(sandbox, "start", "--no-tunnel")
    out = result.stdout
    assert "http://localhost:8080" in out
    assert "docs/demo/barcodes.html" in out
    for email in ("auditor@", "supervisor@", "admin@"):
        assert f"{email}globalmedica.com" in out
    assert "123456" in out
    for sku, code in zip(
        ("DEMO-001", "DEMO-002", "DEMO-003", "DEMO-004"), HERO_CODES, strict=True
    ):
        assert sku in out and code in out


def test_start_fails_when_stack_never_becomes_healthy(sandbox):
    result, calls = run_demo(
        sandbox, "start", "--no-tunnel", env={"STUB_UNHEALTHY": "1"}
    )
    assert result.returncode != 0
    assert "healthy" in result.stderr.lower()
    assert not compose_calls(calls, "run")


def test_start_fails_when_docker_compose_is_missing(sandbox):
    result, calls = run_demo(
        sandbox, "start", "--no-tunnel", env={"STUB_COMPOSE_VERSION_RC": "1"}
    )
    assert result.returncode != 0
    assert not compose_calls(calls, "up")


def test_start_fails_when_seed_fails(sandbox):
    result, _ = run_demo(sandbox, "start", "--no-tunnel", env={"STUB_SEED_RC": "3"})
    assert result.returncode != 0


# --- reset ---------------------------------------------------------------------


def test_reset_reseeds_running_stack_without_restarting(sandbox):
    result, calls = run_demo(sandbox, "reset")

    assert result.returncode == 0, result.stderr
    assert not compose_calls(calls, "up")
    assert not compose_calls(calls, "down")
    runs = compose_calls(calls, "run")
    assert len(runs) == 1 and runs[0].endswith("seed")
    assert "--build" not in runs[0]
    # --no-deps: never (re)start mariadb/backend while re-seeding.
    assert "--no-deps" in runs[0]
    # Health is probed before seeding (stack must be up) and verified after it.
    run_at = calls.index(runs[0])
    assert any(c.startswith("curl ") for c in calls[:run_at])
    assert any(c.startswith("curl ") for c in calls[run_at + 1 :])


def test_reset_refuses_when_stack_is_not_running(sandbox):
    result, calls = run_demo(sandbox, "reset", env={"STUB_UNHEALTHY": "1"})
    assert result.returncode != 0
    assert not compose_calls(calls, "run")


# --- stop ----------------------------------------------------------------------


def test_stop_downs_every_profile_and_keeps_volumes(sandbox):
    result, calls = run_demo(sandbox, "stop")

    assert result.returncode == 0, result.stderr
    downs = compose_calls(calls, "down")
    assert len(downs) == 1
    for profile in ("with-db", "demo", "tunnel", "quick-tunnel"):
        assert f"--profile {profile} " in downs[0]
    assert " -v" not in downs[0] and "--volumes" not in downs[0]


# --- tunnels ------------------------------------------------------------------

QUICK_LOG = (
    "INF Requesting new quick Tunnel on trycloudflare.com...\n"
    "INF |  https://old-stale-url.trycloudflare.com  |\n"
    "INF |  https://brave-demo-fox.trycloudflare.com  |\n"
)


def test_start_opens_quick_tunnel_and_prints_its_url(sandbox):
    result, calls = run_demo(sandbox, "start", env={"STUB_TUNNEL_LOG": QUICK_LOG})

    assert result.returncode == 0, result.stderr
    ups = compose_calls(calls, "up")
    assert len(ups) == 2
    assert "--profile quick-tunnel" in ups[1] and ups[1].endswith("quick-tunnel")
    assert compose_calls(calls, "logs")
    assert "https://brave-demo-fox.trycloudflare.com" in result.stdout
    assert "old-stale-url" not in result.stdout
    # The tunnel is opened only after the stack is healthy and seeded.
    assert calls.index(compose_calls(calls, "run")[0]) < calls.index(ups[1])


def test_start_reports_pending_quick_tunnel_after_timeout(sandbox):
    result, calls = run_demo(sandbox, "start", env={"TUNNEL_TIMEOUT": "3"})

    assert result.returncode == 0, result.stderr
    assert "trycloudflare" not in result.stdout.split("HTTPS tunnel")[1].split("\n")[0]
    assert "tunnel url" in result.stderr.lower()
    assert len(compose_calls(calls, "logs")) == 4  # t = 0, 1, 2, 3


def test_start_uses_named_tunnel_when_token_is_configured(sandbox):
    _, root = sandbox
    (root / ".env").write_text(
        SAFE_ENV
        + "CLOUDFLARE_TUNNEL_TOKEN=tok-secret-123\n"
        + "DEMO_PUBLIC_URL=https://demo.example.com\n"
    )

    result, calls = run_demo(sandbox, "start")

    assert result.returncode == 0, result.stderr
    ups = compose_calls(calls, "up")
    assert "--profile tunnel" in ups[1] and ups[1].endswith("cloudflared")
    assert not any("quick-tunnel" in c for c in ups)
    assert "https://demo.example.com" in result.stdout
    assert "tok-secret-123" not in result.stdout + result.stderr


def test_named_tunnel_without_public_url_points_to_zero_trust(sandbox):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + "CLOUDFLARE_TUNNEL_TOKEN=tok\n")
    result, _ = run_demo(sandbox, "start")
    assert result.returncode == 0, result.stderr
    assert "Zero Trust" in result.stdout


def test_tunnel_command_starts_quick_tunnel_and_prints_url(sandbox):
    result, calls = run_demo(sandbox, "tunnel", env={"STUB_TUNNEL_LOG": QUICK_LOG})

    assert result.returncode == 0, result.stderr
    assert compose_calls(calls, "up")[0].endswith("quick-tunnel")
    assert "https://brave-demo-fox.trycloudflare.com" in result.stdout


@pytest.mark.parametrize(
    "env_extra,service",
    [({}, "quick-tunnel"), ({"named": True}, "cloudflared")],
)
def test_tunnel_command_fails_when_compose_up_fails(sandbox, env_extra, service):
    _, root = sandbox
    if env_extra:
        (root / ".env").write_text(SAFE_ENV + "CLOUDFLARE_TUNNEL_TOKEN=tok\n")
    result, _ = run_demo(
        sandbox, "tunnel", env={"STUB_UP_FAIL": service, "STUB_TUNNEL_LOG": QUICK_LOG}
    )
    assert result.returncode != 0
    assert "running" not in result.stdout.lower()


def test_start_reports_failed_tunnel_without_failing_local_demo(sandbox):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + "CLOUDFLARE_TUNNEL_TOKEN=tok\n")
    result, _ = run_demo(sandbox, "start", env={"STUB_UP_FAIL": "cloudflared"})
    assert result.returncode == 0, result.stderr
    tunnel_line = result.stdout.split("HTTPS tunnel")[1].split("\n")[0]
    assert "failed" in tunnel_line.lower()


def test_tunnel_command_fails_when_url_never_appears(sandbox):
    result, _ = run_demo(sandbox, "tunnel", env={"TUNNEL_TIMEOUT": "2"})
    assert result.returncode != 0


def test_tunnel_command_refuses_external_database(sandbox):
    # A public tunnel with one-click demo logins must never front real data.
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + "DB_HOST=erp.internal\n")
    result, calls = run_demo(sandbox, "tunnel", env={"STUB_TUNNEL_LOG": QUICK_LOG})
    assert result.returncode != 0
    assert not compose_calls(calls, "up")


# --- status --------------------------------------------------------------------


def test_status_reports_containers_health_and_quick_tunnel(sandbox):
    result, calls = run_demo(
        sandbox,
        "status",
        env={"STUB_PS": "proxy\nquick-tunnel", "STUB_TUNNEL_LOG": QUICK_LOG},
    )

    assert result.returncode == 0, result.stderr
    assert compose_calls(calls, "ps")
    assert "healthy" in result.stdout.lower()
    assert "https://brave-demo-fox.trycloudflare.com" in result.stdout


def test_status_reports_unreachable_stack_without_tunnel(sandbox):
    result, calls = run_demo(
        sandbox, "status", env={"STUB_UNHEALTHY": "1", "STUB_PS": "proxy"}
    )

    assert result.returncode == 0, result.stderr
    assert "unreachable" in result.stdout.lower()
    assert not compose_calls(calls, "logs")


# --- docker-compose.demo.yml (S4) -------------------------------------------


def test_demo_compose_override_contract():
    yaml = pytest.importorskip("yaml")
    base = (REPO / "docker-compose.yml").read_text()
    demo = yaml.safe_load((REPO / "docker-compose.demo.yml").read_text())
    services = demo["services"]

    assert services["backend"]["build"]["context"] == "./backend"
    assert services["seed"]["build"]["context"] == "./backend"
    assert services["web"]["build"]["context"] == "./frontend-web"
    assert services["web"]["environment"]["DEMO_MODE"] == "true"
    assert services["proxy"]["environment"]["SERVER_NAME"] == ":8080"

    tunnel = services["quick-tunnel"]
    assert tunnel["profiles"] == ["quick-tunnel"]
    assert tunnel["image"] == "cloudflare/cloudflared:latest"
    assert tunnel["command"] == [
        "tunnel",
        "--no-autoupdate",
        "--url",
        "http://proxy:8080",
    ]
    assert tunnel["depends_on"] == ["proxy"]
    # Never come back on its own (e.g. after a reboot) with one-click logins.
    assert tunnel["restart"] == "no"
    assert tunnel["networks"] == ["backend-net"]

    # The production base file never enables demo mode.
    assert "DEMO_MODE" not in base


# --- Demo Compose project isolation (pre-pilot-hardening S4) ------------------

DEMO_PROJECT_FLAG = "-p saas-stock-demo"
TUNNEL_URL = "https://demo-abc.trycloudflare.com"


def stack_calls(calls):
    return [
        c
        for c in calls
        if c.startswith("docker compose") and not c.startswith("docker compose version")
    ]


@pytest.mark.parametrize(
    "args",
    [("start",), ("start", "--no-tunnel"), ("reset",), ("tunnel",), ("status",)]
    + [("stop",)],
)
def test_every_compose_call_targets_the_demo_project(sandbox, args):
    result, calls = run_demo(sandbox, *args, env={"STUB_TUNNEL_LOG": TUNNEL_URL})

    assert result.returncode == 0, result.stderr
    assert stack_calls(calls)
    for call in stack_calls(calls):
        assert call.startswith(f"docker compose {DEMO_PROJECT_FLAG} "), call


def test_fresh_env_with_default_production_project_name_coexists(sandbox):
    _, root = sandbox
    (root / ".env").unlink()

    result, calls = run_demo(sandbox, "start", "--no-tunnel")

    assert result.returncode == 0, result.stderr
    assert env_values(root)["COMPOSE_PROJECT_NAME"] == "saas-stock"
    assert compose_calls(calls, "up")
    assert all(DEMO_PROJECT_FLAG in c for c in stack_calls(calls))


def test_custom_demo_project_name_is_used(sandbox):
    result, calls = run_demo(
        sandbox, "status", env={"DEMO_COMPOSE_PROJECT_NAME": "pharmacy_demo-2"}
    )

    assert result.returncode == 0, result.stderr
    assert all(" -p pharmacy_demo-2 " in c for c in stack_calls(calls))


@pytest.mark.parametrize("command", ["start", "stop", "status"])
@pytest.mark.parametrize(
    ("shell_env", "env_line"),
    [
        ({"DEMO_COMPOSE_PROJECT_NAME": "saas-stock"}, ""),
        ({"DEMO_COMPOSE_PROJECT_NAME": "pharmacy"}, "COMPOSE_PROJECT_NAME=pharmacy"),
        (
            {
                "DEMO_COMPOSE_PROJECT_NAME": "pharmacy",
                "COMPOSE_PROJECT_NAME": "pharmacy",
            },
            "",
        ),
        ({}, "COMPOSE_PROJECT_NAME=saas-stock-demo"),
    ],
)
def test_production_project_name_is_refused(sandbox, command, shell_env, env_line):
    _, root = sandbox
    (root / ".env").write_text(SAFE_ENV + env_line + "\n")

    result, calls = run_demo(sandbox, command, env=shell_env)

    assert result.returncode == 1
    assert "production compose project" in result.stderr.lower()
    assert not stack_calls(calls)


@pytest.mark.parametrize("command", ["start", "stop", "status"])
@pytest.mark.parametrize(
    "name", ["Saas-Demo", "-demo", "_demo", "demo name", "demo;rm", "../demo", "dé"]
)
def test_invalid_demo_project_name_fails_closed(sandbox, command, name):
    result, calls = run_demo(
        sandbox, command, env={"DEMO_COMPOSE_PROJECT_NAME": name, "LC_ALL": "C.UTF-8"}
    )

    assert result.returncode == 1
    assert "DEMO_COMPOSE_PROJECT_NAME" in result.stderr
    assert not stack_calls(calls)


def test_health_timeout_hint_targets_demo_project(sandbox):
    result, _ = run_demo(
        sandbox,
        "start",
        "--no-tunnel",
        env={"STUB_UNHEALTHY": "1", "HEALTH_TIMEOUT": "0"},
    )

    assert result.returncode == 1
    assert f"docker compose {DEMO_PROJECT_FLAG} logs backend" in result.stderr


def test_tunnel_failure_hint_targets_demo_project(sandbox):
    result, _ = run_demo(sandbox, "tunnel", env={"STUB_UP_FAIL": "quick-tunnel"})

    assert result.returncode == 1
    assert f"docker compose {DEMO_PROJECT_FLAG} logs quick-tunnel" in result.stderr
