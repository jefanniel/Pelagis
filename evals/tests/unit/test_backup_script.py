"""scripts/backup.sh, the nightly database backup (review finding 22): it makes
its own directory, keeps a dump only if pg_dump produced one, and prunes old
dumps. `docker compose` is replaced by a stub through $COMPOSE."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit,
              pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")]

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "backup.sh"


def _run(tmp_path, stub_body: str):
    stub = tmp_path / "compose.sh"
    stub.write_text(stub_body, newline="\n")
    backups = tmp_path / "nested" / "backups"
    env = {**os.environ, "COMPOSE": f"sh {stub.as_posix()}", "PELAGIS_BACKUP_DIR": backups.as_posix()}
    result = subprocess.run(["sh", SCRIPT.as_posix()], env=env, capture_output=True, text=True, timeout=60)
    return result, backups


def test_a_fresh_vm_gets_its_backup_directory_and_a_dump(tmp_path):
    result, backups = _run(tmp_path, 'printf "PGDMP-fake-archive"\n')
    assert result.returncode == 0, result.stderr
    [dump] = list(backups.glob("pelagis-*.dump"))
    assert dump.read_bytes().startswith(b"PGDMP")
    assert not list(backups.glob("*.partial"))


@pytest.mark.parametrize("stub", ['exit 1\n', 'printf ""\n', 'echo "pg_dump: error: connection refused"\n'])
def test_a_failed_dump_fails_loudly_and_leaves_nothing_that_looks_like_a_backup(tmp_path, stub):
    result, backups = _run(tmp_path, stub)
    assert result.returncode != 0
    assert list(backups.glob("pelagis-*")) == []


def test_dumps_older_than_two_weeks_are_pruned(tmp_path):
    backups = tmp_path / "nested" / "backups"
    backups.mkdir(parents=True)
    old, recent = backups / "pelagis-2026-11-01.dump", backups / "pelagis-2026-12-10.dump"
    for f in (old, recent):
        f.write_bytes(b"PGDMP")
    month_ago = time.time() - 30 * 86400
    os.utime(old, (month_ago, month_ago))
    result, _ = _run(tmp_path, 'printf "PGDMP-fake-archive"\n')
    assert result.returncode == 0, result.stderr
    assert not old.exists() and recent.exists()
