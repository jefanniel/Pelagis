"""scripts/deploy_check.sh: a demo deployment without the agent switched on must not start quietly."""

import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")]
SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "deploy_check.sh"
BOTH = "PELAGIS_AGENT_ENABLED=1\nPELAGIS_AGENT_WORKER_ENABLED=1\n"


def _check(tmp_path, text):
    env = tmp_path / ".env"
    env.write_bytes(text.encode())
    return subprocess.run(["sh", SCRIPT.as_posix(), env.as_posix()], capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("text,named", [
    ("PELAGIS_DEMO_DATA=1\n", ["PELAGIS_AGENT_ENABLED", "PELAGIS_AGENT_WORKER_ENABLED"]),
    ("PELAGIS_DEMO_DATA=1\nPELAGIS_AGENT_ENABLED=1\n", ["PELAGIS_AGENT_WORKER_ENABLED"]),
    ("PELAGIS_DEMO_DATA=1\nPELAGIS_AGENT_ENABLED=\nPELAGIS_AGENT_WORKER_ENABLED=1\n", ["PELAGIS_AGENT_ENABLED"]),
    ("PELAGIS_DEMO_DATA=true\nPELAGIS_AGENT_ENABLED=0\nPELAGIS_AGENT_WORKER_ENABLED=1\n", ["PELAGIS_AGENT_ENABLED"]),
    ("PELAGIS_DEMO_DATA=1\n# PELAGIS_AGENT_ENABLED=1\nPELAGIS_AGENT_WORKER_ENABLED=1\n", ["PELAGIS_AGENT_ENABLED"]),
    (f"PELAGIS_DEMO_DATA=1\n{BOTH}PELAGIS_AGENT_ENABLED=0\n", ["PELAGIS_AGENT_ENABLED"]),  # the last line wins
])
def test_a_demo_without_the_agent_fails_and_names_what_is_missing(tmp_path, text, named):
    result = _check(tmp_path, text)
    assert result.returncode != 0 and "DEPLOY CHECK FAILED" in result.stderr
    for key in ("PELAGIS_AGENT_ENABLED", "PELAGIS_AGENT_WORKER_ENABLED"):
        assert (f"{key} must be 1" in result.stderr) is (key in named)


@pytest.mark.parametrize("text", [
    f"PELAGIS_DEMO_DATA=1\n{BOTH}",
    f"PELAGIS_DEMO_DATA=1\r\n{BOTH}".replace("=1\n", "=1\r\n"),
    'PELAGIS_DEMO_DATA="1"\nPELAGIS_AGENT_ENABLED=true # on\nPELAGIS_AGENT_WORKER_ENABLED=\'1\'\n',
    "PELAGIS_DEMO_DATA=0\n",
    "",
])
def test_a_complete_demo_or_no_demo_passes(tmp_path, text):
    result = _check(tmp_path, text)
    assert result.returncode == 0, result.stderr


def test_a_missing_env_file_fails(tmp_path):
    result = subprocess.run(["sh", SCRIPT.as_posix(), (tmp_path / "none").as_posix()], capture_output=True, text=True)
    assert result.returncode != 0 and "not found" in result.stderr
