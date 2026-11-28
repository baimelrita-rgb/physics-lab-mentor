"""MVP package 6: encrypted backup, verified restore, end to end."""
import importlib.util
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from lab import content
from lab.auth import Auth
from lab.ingest import load_all, resolve
from lab.session import Session
from lab.store import Store

TOOLS = Path(__file__).resolve().parents[3] / "tools"


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


backup_tool, restore_tool = _tool("backup"), _tool("restore")


@pytest.fixture
def state(tmp_path):
    st = tmp_path / "state"
    store = Store(st)
    s = Session("EX-01", resolve(load_all(content.DATA), "E03"))
    s.label = "קבוצה שגובתה"
    store.save_session(s)
    Auth(st).add_teacher("rita", "ריטה", "password-rita")
    store.db.close()
    return st, s.id


def test_encrypted_backup_restores_end_to_end(tmp_path, state):
    st, sid = state
    key = Fernet.generate_key().decode()
    out = backup_tool.backup(st, tmp_path / "bk", keep=3, key=key)
    assert out.name.endswith(".tar.gz.enc")
    assert b"rita" not in out.read_bytes() and b"lab.db" not in out.read_bytes()      # nothing readable

    # wrong key and a changed file are both refused, and nothing is touched
    with pytest.raises(restore_tool.RestoreError):
        restore_tool.restore(out, st, Fernet.generate_key().decode())
    bad = tmp_path / "bad.tar.gz.enc"
    raw = bytearray(out.read_bytes()); raw[60] ^= 1; bad.write_bytes(bytes(raw))
    with pytest.raises(restore_tool.RestoreError):
        restore_tool.restore(bad, st, key)
    assert (st / "lab.db").exists() and not list(tmp_path.glob("state.before-restore-*"))

    # lose the data, then restore
    (st / "teachers.json").unlink()
    kept = restore_tool.restore(out, st, key)
    assert kept.exists()
    sessions, _ = Store(st).load(load_all(content.DATA), log_path=None, replay_speed=1, tutor=None)
    assert sessions[sid].label == "קבוצה שגובתה"
    assert Auth(st).login("rita", "password-rita")


def test_require_key_and_retention(tmp_path, state, monkeypatch):
    st, _ = state
    for _ in range(3):
        backup_tool.backup(st, tmp_path / "bk", keep=2)
        import time; time.sleep(1.05)
    assert len(list((tmp_path / "bk").glob("lab-*.tar.gz"))) == 2
    monkeypatch.delenv("BACKUP_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["backup.py", str(tmp_path / "bk2"), "--require-key"])
    with pytest.raises(SystemExit):
        backup_tool.main()


def test_archive_with_foreign_file_is_refused(tmp_path):
    import io, tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"x"
        info = tarfile.TarInfo("../evil.sh"); info.size = 1
        tar.addfile(info, io.BytesIO(data))
    with pytest.raises(restore_tool.RestoreError):
        restore_tool.unpack(buf.getvalue(), tmp_path)
