"""Consistent, encrypted backup of all server state while the server runs (MVP package 6).

    python3 tools/backup.py --new-key            # print a new key; keep it OUTSIDE the server (password manager)
    BACKUP_KEY=... python3 tools/backup.py       # -> var/backups/lab-YYYYmmdd-HHMMSS.tar.gz.enc
    python3 tools/backup.py /mnt/offsite --keep 30 --every 24 --require-key

One archive holds a consistent copy of the database (SQLite online backup) plus the other state
files: teacher accounts, class rosters, station token hashes, per-tenant content edits and the
cookie signing key. With BACKUP_KEY set the archive is encrypted and authenticated (Fernet:
AES-128-CBC + HMAC-SHA256), so a copy in object storage or on a teacher's drive reveals nothing
and cannot be altered unnoticed. Without a key the archive is written in the clear and a warning
is printed; --require-key refuses instead (the cloud deployment uses it).
Restore with tools/restore.py.
"""
import argparse
import io
import os
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from lab.store import Store  # noqa: E402

STATE_FILES = ("teachers.json", "rosters.json", "stations.json", "secret.key", "content_overrides*.json")


def fernet(key: str | None):
    if not key:
        return None
    from cryptography.fernet import Fernet
    return Fernet(key.encode())


def backup(state: Path, target: Path, keep: int, key: str | None = None) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    f = fernet(key)
    out = target / f"lab-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz{'.enc' if f else ''}"
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "lab.db"
        Store(state).backup(db)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            tar.add(db, arcname="lab.db")
            for pattern in STATE_FILES:
                for p in sorted(state.glob(pattern)):
                    tar.add(p, arcname=p.name)
        data = f.encrypt(buf.getvalue()) if f else buf.getvalue()
    part = out.with_name(out.name + ".part")
    part.write_bytes(data)
    os.chmod(part, 0o600)
    os.replace(part, out)
    for old in sorted(target.glob("lab-*.tar.gz*"))[:-keep]:
        if not old.name.endswith(".part"):
            old.unlink()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", default=str(ROOT / "var" / "backups"))
    ap.add_argument("--keep", type=int, default=14, help="how many backups to keep")
    ap.add_argument("--every", type=float, default=0, help="hours between backups; 0 = once and exit")
    ap.add_argument("--require-key", action="store_true", help="refuse to write an unencrypted backup")
    ap.add_argument("--new-key", action="store_true", help="print a new BACKUP_KEY and exit")
    a = ap.parse_args()
    if a.new_key:
        from cryptography.fernet import Fernet
        print(Fernet.generate_key().decode())
        return
    key = os.environ.get("BACKUP_KEY", "").strip() or None
    if not key:
        if a.require_key:
            sys.exit("BACKUP_KEY is not set: refusing to write an unencrypted backup (see --new-key).")
        print("warning: BACKUP_KEY is not set, the backup is NOT encrypted", file=sys.stderr)
    state = Path(os.environ.get("STATE_DIR", ROOT / "var" / "state"))
    while True:
        print(backup(state, Path(a.target), a.keep, key), flush=True)
        if not a.every:
            break
        time.sleep(a.every * 3600)


if __name__ == "__main__":
    main()
