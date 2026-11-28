"""Restore server state from a backup made by tools/backup.py (MVP package 6).

    STOP THE SERVER FIRST, then:
    BACKUP_KEY=... python3 tools/restore.py var/backups/lab-20261128-020000.tar.gz.enc --yes

The archive is decrypted (if it ends in .enc), checked (database integrity, expected tables, no
paths outside the state folder), and only then put in place. The current state folder is kept
next to it as state.before-restore-<time>, so a restore can itself be undone.
    --check     only verify the archive and print what it holds; change nothing
"""
import argparse
import io
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"lab.db", "teachers.json", "rosters.json", "stations.json", "secret.key"}


class RestoreError(Exception):
    pass


def open_archive(path: Path, key: str | None) -> bytes:
    data = path.read_bytes()
    if path.name.endswith(".enc"):
        if not key:
            raise RestoreError("this backup is encrypted: set BACKUP_KEY")
        from cryptography.fernet import Fernet, InvalidToken
        try:
            data = Fernet(key.encode()).decrypt(data)
        except (InvalidToken, ValueError):
            raise RestoreError("wrong BACKUP_KEY, or the file was changed after the backup")
    return data


def unpack(data: bytes, into: Path) -> dict:
    """Extract into a fresh folder and verify. Returns a short summary."""
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        names = tar.getnames()
        for n in names:
            if "/" in n or n.startswith(".") or not (n in ALLOWED or (n.startswith("content_overrides") and n.endswith(".json"))):
                raise RestoreError(f"unexpected file in the archive: {n!r}")
        tar.extractall(into, filter="data")
    db = into / "lab.db"
    if not db.exists():
        raise RestoreError("the archive has no database")
    con = sqlite3.connect(db)
    try:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RestoreError("the database in the archive is damaged")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"sessions", "lessons", "meta"} <= tables:
            raise RestoreError("the database in the archive is not a lab mentor database")
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sessions", "lessons")}
    finally:
        con.close()
    return {"files": sorted(names), **counts}


def restore(archive: Path, state: Path, key: str | None) -> Path:
    data = open_archive(archive, key)
    staging = Path(tempfile.mkdtemp(prefix="restore-", dir=state.parent))
    try:
        unpack(data, staging)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    kept = state.with_name(f"{state.name}.before-restore-{time.strftime('%Y%m%d-%H%M%S')}")
    if state.exists():
        state.rename(kept)
    staging.rename(state)
    os.chmod(state, 0o700)
    return kept


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive")
    ap.add_argument("--check", action="store_true", help="verify only")
    ap.add_argument("--yes", action="store_true", help="confirm: the server is stopped, replace the state")
    a = ap.parse_args()
    key = os.environ.get("BACKUP_KEY", "").strip() or None
    state = Path(os.environ.get("STATE_DIR", ROOT / "var" / "state"))
    try:
        if a.check or not a.yes:
            with tempfile.TemporaryDirectory() as tmp:
                info = unpack(open_archive(Path(a.archive), key), Path(tmp))
            print(f"תקין: {info['lessons']} שיעורים, {info['sessions']} קבוצות · {', '.join(info['files'])}")
            if not a.check:
                print("לשחזור בפועל: עצרו את השרת והריצו שוב עם --yes")
            return
        kept = restore(Path(a.archive), state, key)
        print(f"שוחזר אל {state}. המצב הקודם נשמר ב־{kept}. הפעילו את השרת.")
    except RestoreError as e:
        sys.exit(f"השחזור נעצר: {e}")


if __name__ == "__main__":
    main()
