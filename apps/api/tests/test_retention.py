"""Decision (Dec 2026): student records are kept one year after the last activity, then deleted."""
import time

from fastapi.testclient import TestClient

from lab import app as appmod
from tests.helpers import join, lesson


def test_a_lesson_idle_for_a_year_is_deleted_with_its_groups():
    c = TestClient(appmod.app)
    old = lesson(c)
    _, v = join(old["lesson"]["code"])
    fid = v["id"]
    new = lesson(c)
    appmod.STORE.db.execute("UPDATE lessons SET updated = ? WHERE id = ?", (time.time() - 366 * 86400, old["lesson"]["id"]))
    appmod.STORE.db.execute("UPDATE sessions SET updated = ? WHERE id = ?", (time.time() - 366 * 86400, fid))
    out = appmod._retention(force=True)
    assert out["lessons"] >= 1 and out["groups"] >= 1
    assert old["lesson"]["id"] not in appmod.LESSONS and fid not in appmod.FLOWS
    assert new["lesson"]["id"] in appmod.LESSONS
    assert not appmod.STORE.db.execute("SELECT 1 FROM sessions WHERE id = ?", (fid,)).fetchone()


def test_an_old_lesson_with_recent_activity_stays():
    c = TestClient(appmod.app)
    l = lesson(c)
    appmod.STORE.db.execute("UPDATE lessons SET updated = ? WHERE id = ?", (time.time() - 200 * 86400, l["lesson"]["id"]))
    appmod._retention(force=True)
    assert l["lesson"]["id"] in appmod.LESSONS
