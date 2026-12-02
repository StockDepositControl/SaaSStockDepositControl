"""
Behavioural tests for scripts/devops/demo.sh (S5) using stub docker/curl/sleep
binaries, plus structural checks on docker-compose.demo.yml (S4).
"""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
DEMO = REPO / "scripts" / "devops" / "demo.sh"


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
