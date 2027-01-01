"""Restoring a database archive must not touch logos and recordings in the volume."""
import importlib.util
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent / "scripts" / "prod_restore.py"
spec = importlib.util.spec_from_file_location("prod_restore", SCRIPT)
prod_restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prod_restore)

pytestmark = pytest.mark.skipif(os.name == "nt", reason="tar reads C:/ as a remote host")


def _run(tmp_path: Path, name: str, valid: bool = True) -> tuple[int, Path]:
    target = tmp_path / "target"
    (target / "name-audio").mkdir(parents=True)
    (target / "name-audio" / "one.mp3").write_text("sound")
    for suffix in ("", "-wal", "-shm"):
        (target / f"wyniki.sqlite3{suffix}").write_text("current")
    restore = tmp_path / "restore"
    restore.mkdir()
    if valid:
        saved = tmp_path / "wyniki.sqlite3"
        saved.write_text("saved")
        with tarfile.open(restore / name, "w:gz") as archive:
            archive.add(saved, "wyniki.sqlite3")
    else:
        (restore / name).write_text("not an archive")
    command = prod_restore.restore_command(name, target.as_posix(), restore.as_posix())
    return subprocess.run(["sh", "-c", command], capture_output=True).returncode, target


def test_database_archive_replaces_only_the_database(tmp_path):
    code, target = _run(tmp_path, "wyniki-db-20270102T000000Z.tar.gz")
    assert code == 0
    assert (target / "wyniki.sqlite3").read_text() == "saved"
    assert (target / "name-audio" / "one.mp3").exists()
    assert sorted(path.name for path in target.iterdir()) == ["name-audio", "wyniki.sqlite3"]


def test_full_archive_replaces_the_whole_volume(tmp_path):
    code, target = _run(tmp_path, "wyniki-data-20261231T000000Z.tar.gz")
    assert code == 0
    assert [path.name for path in target.iterdir()] == ["wyniki.sqlite3"]


def test_damaged_archive_changes_nothing(tmp_path):
    code, target = _run(tmp_path, "wyniki-db-20270102T000000Z.tar.gz", valid=False)
    assert code != 0
    assert (target / "wyniki.sqlite3").read_text() == "current"
