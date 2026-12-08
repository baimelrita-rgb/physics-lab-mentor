"""Shared helpers for the API tests: a scripted model, teacher logins, and an inquiry lesson with groups."""
from fastapi.testclient import TestClient

from lab import app as appmod


class Clock:
    def __init__(self, t: float = 0.0):
        self.t = t

    def __call__(self):
        return self.t


class Fake:
    """Scripted model: returns queued outputs and records every prompt it received."""
    def __init__(self, *outs):
        self.outs, self.prompts = list(outs), []

    def __call__(self, system, user, schema, model):
        self.prompts.append(system + "\n" + user)
        out = self.outs.pop(0) if self.outs else {"text": "מה ראיתם?", "chips": []}
        if isinstance(out, Exception):
            raise out
        return out


def login(user: str, role: str = "teacher") -> TestClient:
    appmod.AUTH.add_teacher(user, user, "password-" + user, role=role)
    c = TestClient(appmod.app)
    assert c.post("/api/auth/login", json={"username": user, "password": "password-" + user}).status_code == 200
    return c


def lesson(t: TestClient | None = None, exercise_id: str = "EXP-1", **settings) -> dict:
    """Opens a lesson (the live view comes back)."""
    t = t or TestClient(appmod.app)
    r = t.post("/api/teacher/lessons", json={"exercise_id": exercise_id, "setup_ack": True, **settings})
    assert r.status_code == 200, r.text
    return r.json()


def join(code: str, label: str = "קבוצה א", members: list[str] | None = None) -> tuple[TestClient, dict]:
    """A tablet joins the lesson: (its client, the group's student view)."""
    tab = TestClient(appmod.app)
    r = tab.post("/api/join", json={"code": code, "label": label, "members": members or []})
    assert r.status_code == 200, r.text
    return tab, r.json()
