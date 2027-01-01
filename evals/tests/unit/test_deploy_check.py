"""scripts/deploy_check.sh: a demo deployment without the agent switched on must not start quietly,
and a model name must fit the column it is saved in."""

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


def _column_length(table, column):
    from apps.main_api.db.models import Base

    return Base.metadata.tables[table].columns[column].type.length


def _agent_model_limit():
    from apps.main_api.agent.llm import PROVIDERS, TRANSPORTS

    longest = max(len(f"{p}//{t}") for p in PROVIDERS for t in TRANSPORTS[p])
    return _column_length("agent_runs", "model") - longest


LIMITS = {
    "PELAGIS_CV_MODEL_VERSION": lambda: _column_length("predictions", "model_version"),
    "PELAGIS_EMBEDDING_MODEL_NAME": lambda: _column_length("knowledge_chunks", "embedding_model"),
    "PELAGIS_AGENT_MODEL": _agent_model_limit,
    "PELAGIS_LLM_MODEL": _agent_model_limit,
    "PELAGIS_OPENCODE_GO_MODEL": _agent_model_limit,
    "PELAGIS_GEMINI_MODEL": _agent_model_limit,
}


@pytest.mark.parametrize("key", LIMITS)
def test_a_model_name_must_fit_its_column(tmp_path, key):
    # The script repeats the limits because it runs on the host, without Python.
    limit = LIMITS[key]()
    assert _check(tmp_path, f"{key}={'m' * limit}\n").returncode == 0
    result = _check(tmp_path, f"{key}={'m' * (limit + 1)}\n")
    assert result.returncode != 0
    assert f"{key} in " in result.stderr and f"at most {limit}" in result.stderr


def test_the_example_env_passes(tmp_path):
    example = SCRIPT.parents[1] / ".env.example"
    result = _check(tmp_path, example.read_text(encoding="utf-8"))
    assert result.returncode == 0, result.stderr
