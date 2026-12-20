"""The Docker images install pinned versions, and the pins cover what pyproject.toml asks for."""

import re
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]
LOCKS = {"api": "gemini", "cv": "cv", "cv-gpu": "cv"}  # lock file -> extra


def _pins(name):
    text = (ROOT / "requirements" / f"{name}.txt").read_text(encoding="utf-8")
    return {canonicalize_name(m[1]): m[2] for m in re.finditer(r"^([\w.-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", text, re.M)}


@pytest.mark.parametrize("name,extra", LOCKS.items())
def test_the_lock_satisfies_pyproject(name, extra):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    pins = _pins(name)
    for line in project["dependencies"] + project["optional-dependencies"][extra]:
        wanted = Requirement(line)
        assert canonicalize_name(wanted.name) in pins, f"{line}: run scripts/lock_requirements.sh"
        assert wanted.specifier.contains(pins[canonicalize_name(wanted.name)].split("+")[0]), line


def test_every_pin_has_a_hash():
    for name in LOCKS:
        blocks = re.split(r"\n(?=\S)", (ROOT / "requirements" / f"{name}.txt").read_text(encoding="utf-8"))
        assert [b.split()[0] for b in blocks if "==" in b.split("\n")[0] and "--hash=" not in b] == []


def test_the_images_install_from_the_locks_only():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    installs = re.findall(r"pip install[^\n]*", dockerfile)
    assert len(installs) == 1 and "--require-hashes" in installs[0] and "requirements" in installs[0]
    assert "!requirements/" in (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for compose in ("docker-compose.yml", "docker-compose.prod.yml"):
        used = re.findall(r"^\s+REQUIREMENTS: (\S+)", (ROOT / compose).read_text(encoding="utf-8"), re.M)
        assert used and all((ROOT / "requirements" / f"{u}.txt").exists() for u in used)
