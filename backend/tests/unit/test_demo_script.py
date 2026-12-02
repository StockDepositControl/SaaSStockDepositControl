"""
Behavioural tests for scripts/devops/demo.sh (S5) using stub docker/curl/sleep
binaries, plus structural checks on docker-compose.demo.yml (S4).
"""

import os
import shutil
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
esac
"""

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
        **(env or {}),
    }
    result = subprocess.run(
        ["bash", str(DEMO), *args],
        env=full_env,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return result, calls


def compose_calls(calls, verb):
    return [c for c in calls if c.startswith("docker compose") and f" {verb}" in c]


def test_script_has_valid_bash_syntax():
    assert subprocess.run(["bash", "-n", str(DEMO)], check=False).returncode == 0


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
    assert tunnel["networks"] == ["backend-net"]

    # The production base file never enables demo mode.
    assert "DEMO_MODE" not in base
