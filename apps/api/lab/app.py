"""HTTP API (technical design §7, the student part). Run: uvicorn lab.app:app"""
from __future__ import annotations

import re
import os
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ability_report, assessor, brains, classview, content, lessons, llm, ops, students
from .roster import Roster, RosterError
from .ingest import load_all
from .live import FrameError, LiveStation
from .content import exercise_number
from .lessons import Lesson
from .auth import COOKIE, DEMO_USER, ROLE_LABEL, Auth, AuthError
from .store import Store
from .org import Org
from .security import RateLimiter, StationTokens, client_ip, cookie_secure, new_token
from .tutor import Tutor

app = FastAPI(title="Lab Mentor")
RECORDINGS = load_all(content.DATA)
TUTOR = Tutor()
STORE = Store(Path(os.environ.get("STATE_DIR", content.ROOT / "var" / "state")))
# Lessons and their groups (inquiry sessions of the flow skeleton, docs/21) survive a server restart.
# Retention (decision, Dec 2026): a lesson and its groups are kept for a year after their last activity,
# then deleted, on start and once a day after that.
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "365"))
STORE.purge(time.time() - RETENTION_DAYS * 86400)
LESSONS, FLOWS = STORE.load(RECORDINGS, tutor=TUTOR)
_PURGED_AT = [time.time()]


def _retention(force: bool = False) -> dict:
    """Deletes what is older than the retention period, on disk and in memory."""
    if not force and time.time() - _PURGED_AT[0] < 86400:
        return {"lessons": 0, "groups": 0}
    _PURGED_AT[0] = time.time()
    lessons, sessions = STORE.purge(time.time() - RETENTION_DAYS * 86400)
    for i in lessons:
        LESSONS.pop(i, None)
    for i in sessions:
        FLOWS.pop(i, None)
    return {"lessons": len(lessons), "groups": len(sessions)}
ORG = Org(STORE.db, STORE._lock)       # tenants, labs, stations (MVP package 4)
# The three brains must agree with each other and with the recordings, or the server does not start.
_BRAIN_PROBLEMS = brains.problems(RECORDINGS)
if _BRAIN_PROBLEMS:
    raise RuntimeError("brains are inconsistent:\n" + "\n".join(_BRAIN_PROBLEMS))


# One lock per group: two tablets of the same group, or a double tap, are applied one
# after the other instead of interleaving (QA finding F-01).
_LOCKS: dict[str, threading.Lock] = defaultdict(threading.Lock)
_LOCKS_GUARD = threading.Lock()


@contextmanager
def session_lock(sid: str):
    with _LOCKS_GUARD:
        lock = _LOCKS[sid]
    with lock:
        yield


# ---------- access protection (MVP package 3) ----------
JOIN_FAILS = RateLimiter(20, 600)        # wrong lesson codes per IP per 10 minutes
LOGIN_FAILS = RateLimiter(20, 600)       # wrong passwords per IP per 10 minutes
ANON_SESSIONS = RateLimiter(30, 3600)    # practice sessions without a lesson, per IP per hour


FLOW_COOKIE = "lab_flow"


def _set_flow_cookie(resp, f):
    resp.set_cookie(FLOW_COOKIE, f.token, path=f"/api/flows/{f.id}", httponly=True, samesite="lax",
                    secure=cookie_secure(), max_age=12 * 3600)
    return resp


def modules_of(lesson) -> dict:
    from . import modules
    return modules.lesson_modules(lesson)


def _new_flow(exercise_id: str, label: str, lesson: Lesson | None = None, members: list[str] | None = None):
    """An inquiry session on the flow skeleton (docs/21, section 6)."""
    from .flow import FlowSession
    f = FlowSession(exercise_id, label=label, lesson_id=lesson.id if lesson else None, recordings=RECORDINGS,
                    # the lesson's speed; FLOW_SPEED (demos and browser tests) overrides it
                    speed=float(os.environ.get("FLOW_SPEED") or (getattr(lesson, "run_speed", 1.0) if lesson else 1.0)),
                    scaffold_override=dict(getattr(lesson, "scaffolds", {}) or {}) if lesson else None,
                    level=getattr(lesson, "level", "") if lesson else "", simple=bool(lesson and lesson.simple_view),
                    hint_quota=lesson.hint_quota if lesson else 3,
                    # a lesson without free questions (the setting in the lesson's prep) turns the module off
                    modules={**modules_of(lesson), **({} if getattr(lesson, "allow_ask", True) else {"free_question": False})}
                    if lesson else None,
                    # faded scaffolding: "first exercise" until one of the members has finished an inquiry exercise
                    first_exercise=not any(set(members or []) & set(x.members) and x.rec.get("ended") == "done"
                                           for x in FLOWS.values()))
    f.tutor = TUTOR                                   # the AI gateway: phrasing only, by the lesson's level
    f.token = new_token()
    f.tenant_id = lesson.tenant_id if lesson else content.current_tenant()
    f.members = list(members or [])
    # docs/23, stage 10: the members' best abilities so far, for "new" behaviors in the personal summary
    f.rec["prior"] = ability_report.prior_best([x for x in FLOWS.values() if x.tenant_id == f.tenant_id], f.members, f.created)
    FLOWS[f.id] = f
    STORE.save_session(f)
    if lesson:
        lesson.session_ids.append(f.id)
        STORE.save_lesson(lesson)
    return f


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    # Requests from another site's page are refused (CSRF); the edge agent is not a browser.
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/api/") \
            and not path.startswith("/api/edge/"):
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlparse
            if urlparse(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
    rid = ops.request_id()
    try:
        # Content (and anything else tenant-scoped) is read for the caller's tenant only.
        token = content.set_tenant(_request_tenant(request))
        try:
            resp = await _guarded(request, call_next, path)
        finally:
            content._TENANT.reset(token)
    except Exception as e:                       # unhandled error: JSON log line, request id to the client
        ops.report_error(rid, request.method, path, e)
        resp = JSONResponse({"detail": "server error", "request_id": rid}, status_code=500)
    resp.headers["X-Request-ID"] = rid
    return resp


def _request_tenant(request: Request) -> str:
    path = request.url.path
    if path.startswith("/api/flows/"):
        f = FLOWS.get(path.split("/")[3])
        if f is not None:
            return f.tenant_id
    user = AUTH.user_from_cookie(request.cookies.get(COOKIE)) if path.startswith(("/api/teacher/", "/api/auth/", "/api/sessions")) else None
    return AUTH.tenant(user) if user else content.DEFAULT_TENANT


async def _guarded(request: Request, call_next, path: str):
    # A group's session answers only to the tablet that holds its token (QA finding F-05).
    if path.startswith("/api/flows/") and len(path.split("/")) > 3:
        f = FLOWS.get(path.split("/")[3])
        if f is not None and f.token and request.cookies.get(FLOW_COOKIE) != f.token:
            return JSONResponse({"detail": "this station belongs to another device"}, status_code=403)
    return await call_next(request)


class NewSession(BaseModel):
    exercise_id: str
    label: str = "עמדה 1"


class Join(BaseModel):
    code: str
    label: str = "עמדה"
    members: list[str] = []
    resume: bool = False       # "yes, continue where we stopped" (plan A3, U13)


class RosterAdd(BaseModel):
    class_name: str
    names: list[str]


class RosterEdit(BaseModel):
    class_name: str
    name: str | None = None
    active: bool | None = None


class NewLesson(BaseModel):
    exercise_id: str
    class_name: str = ""
    date: str = ""
    stations: int = 1
    hint_quota: int = 3
    allow_ask: bool = True
    deduction: str = "none"
    planned: bool = False
    setup_ack: bool = True
    safety_briefing: bool | None = None  # None: by the exercise's source (content/modules.yaml)
    simple_view: bool = False            # simple display for every group (plan U3)
    level: str = ""                      # docs/19: syllabus level id (content/brains/syllabus.yaml)
    station_check: bool = False          # groups compare the station's displays before step 1 (the wizard sets it)
    run_speed: float = 1.0               # inquiry exercises: 1, 2 or 4 times real time (simulated runs only)
    scaffolds: dict[str, bool] = {}      # inquiry exercises: the teacher's scaffold override
    modules: dict[str, bool] = {}        # docs/21 section 15: the prep screen's modules (over the old fields above)


class Text(BaseModel):
    text: str = ""
    expect: str = ""        # the group name the teacher saw on the button (improvement plan A2)


@app.get("/api/exercises")
def list_exercises():
    """Public list of the inquiry exercises: numbers only. Exercise names can reveal the answer, so only the
    teacher sees them."""
    from .flow import exercises as flow_exercises
    return [{"id": k, "number": exercise_number(k), "status": x.get("status", "draft"), "available": True}
            for k, x in flow_exercises().items()]


def _inquiry_id(exercise_id: str) -> str:
    """An old recording exercise (EX-0N) asked for by an older client or a saved link: the inquiry exercise that
    took its place (docs/23, stage 10). Anything else that is not an inquiry exercise is not found."""
    from .flow import is_inquiry, replacements
    xid = replacements().get(exercise_id, exercise_id)
    if not is_inquiry(xid):
        raise HTTPException(404, "exercise not found")
    return xid


@app.post("/api/sessions")
def create_session(body: NewSession, request: Request):
    """Practice without a lesson: only in demo mode or for a logged-in teacher (QA finding F-07)."""
    owner = AUTH.user_from_cookie(request.cookies.get(COOKIE))
    if not (AUTH.demo or owner):
        raise HTTPException(403, "practice without a lesson needs a teacher login")
    ip = client_ip(request)
    if ANON_SESSIONS.blocked(ip):
        raise HTTPException(429, "too many practice sessions")
    ANON_SESSIONS.hit(ip)
    f = _new_flow(_inquiry_id(body.exercise_id), body.label)
    if owner:                                         # only this teacher sees the practice group
        f.rec["owner"] = owner
        STORE.save_session(f)
    return _set_flow_cookie(JSONResponse(f.student_view()), f)


@app.post("/api/join")
def join(body: Join, request: Request):
    lesson = _code_lesson(body.code, request)
    from .wellbeing import scan
    # Round 3 (docs/18): a name is plain text; markup typed into it is dropped, not shown to the class.
    body.label = re.sub(r"\s+", " ", re.sub(r"<[^>]*>|[<>]", "", body.label)).strip()
    if not body.label or scan(body.label) == "offensive":                 # round 2, 4.4: a group name the whole class will see
        raise HTTPException(422, {"code": "BAD_NAME", "detail": "choose another name"})
    members = _valid_members(lesson, body.members)
    existing = _existing_group(lesson, body.label, members)
    if existing and not body.resume:
        # Plan A3: the same name (or the same students) is not a new group. The tablet offers to continue.
        raise HTTPException(409, {"code": "GROUP_EXISTS", "detail": "group exists", "label": existing.label,
                                  "stage": existing.phase_cfg(existing.phase).get("title", existing.phase)})
    if existing:
        with session_lock(existing.id):
            existing.token = new_token()                    # this tablet takes the group over; the old one is released
            existing.members = list(dict.fromkeys(existing.members + members))
            existing._log("student.resumed")                # round 2, 4.7: the teacher sees it
            existing.rec["moved"] = {"at": existing.clock()}  # an alert on the card until the teacher checks it
            STORE.save_session(existing)
        return _set_flow_cookie(JSONResponse(existing.student_view()), existing)
    f = _new_flow(_inquiry_id(lesson.exercise_id), body.label, lesson, members)
    return _set_flow_cookie(JSONResponse(f.student_view()), f)


# ---------------------------------------------------------------- inquiry flows (docs/21, docs/23 stage 4)

def _flow(fid: str):
    f = FLOWS.get(fid)
    if f is None:
        raise HTTPException(404, "session not found")
    return f


def _teacher_flow(fid: str, user: str):
    """A group the teacher may see: of a lesson the teacher owns; a group without a lesson (practice) only in
    the teacher's school, and only for the teacher who opened it (a shared server, no sharing between schools)."""
    f = _flow(fid)
    lesson = LESSONS.get(f.lesson_id) if f.lesson_id else None
    if lesson is not None:
        _lesson(f.lesson_id, user)
    elif f.tenant_id != _tenant(user) or f.rec.get("owner") not in (None, "", user) and user not in (DEMO_USER, "script"):
        raise HTTPException(404, "session not found")
    return f


def _with_names(f, view: dict) -> dict:
    """The names of the operator and the recorder (REQ-W-01), from the class roster; the record keeps ids only."""
    r = view.get("roles")
    lesson = LESSONS.get(f.lesson_id) if f.lesson_id else None
    if r and lesson:
        names = _names(lesson)
        r["operator_name"], r["recorder_name"] = names.get(r["operator"], ""), names.get(r["recorder"], "")
    return view


@app.get("/api/flows/{fid}")
def flow_view(fid: str, since: float = -1.0):
    f = _flow(fid)
    return _with_names(f, f.student_view(since))


@app.post("/api/flows/{fid}/{action}")
def flow_act(fid: str, action: str, body: dict | None = None):
    """One action of the group in the current phase: task, capture, predict, hypotheses, plan, confirm,
    conclude, transfer, loop, end_open. A refused action answers 409 with the reasons, the mentor's
    trigger and the fresh view (the refusal itself is part of the record)."""
    from .flow import FlowError
    f = _flow(fid)
    with session_lock(fid):
        try:
            f.act(action, body or {})
        except FlowError as e:
            STORE.save_session(f)
            return JSONResponse({"detail": {"code": "FLOW_REFUSED", "detail": "; ".join(e.reasons), "reasons": e.reasons,
                                            "trigger": e.trigger}, "view": _with_names(f, f.student_view())}, status_code=409)
        STORE.save_session(f)
    return _with_names(f, f.student_view())


def _same_name(a: str, b: str) -> bool:
    import re
    norm = lambda x: re.sub(r"\s+", "", x or "").lower()
    return bool(norm(a)) and norm(a) not in ("עמדה",) and norm(a) == norm(b)       # the default name is not an identity


def _existing_group(lesson: Lesson, label: str, members: list[str]):
    for sid in lesson.session_ids:
        s = FLOWS.get(sid)
        # Only the name counts: one student in two groups is allowed (QA P-06) and flagged to the teacher.
        if s and _same_name(s.label, label):
            return s
    return None


def _code_lesson(code: str, request: Request) -> Lesson:
    """Lesson by code, with a limit on wrong codes per IP (QA finding F-04)."""
    ip = client_ip(request)
    if JOIN_FAILS.blocked(ip):
        raise HTTPException(429, "too many wrong codes, try again in a few minutes")
    try:
        return _open_lesson(code)
    except HTTPException:
        JOIN_FAILS.hit(ip)
        raise


ROSTER = Roster(STORE.root)


def _names(lesson: Lesson) -> dict[str, str]:
    return {x["id"]: x["name"] for x in ROSTER.students(lesson.owner, lesson.class_name)}


def _live(lesson: Lesson) -> dict:
    """Live lesson view plus the names of each group's students (from the class roster)."""
    out = lessons.live(lesson, FLOWS)
    names = _names(lesson)
    for c in out["cards"]:
        c["member_names"] = [names.get(m, "?") for m in c.get("members", [])]
    out["lesson"]["class_name"] = lesson.class_name
    out["lesson"]["number"] = exercise_number(lesson.exercise_id)      # "תרגיל 3", or an inquiry exercise's name
    out["lesson"].update(brains.level_tag(lesson.level))
    out["closes_in_s"] = None if lesson.closed or lesson.planned else int(_lesson_seconds(lesson) - (lesson.clock() - lesson.started))
    # QA P-06: the same student marked in two groups is allowed (a slip is possible) but flagged.
    seen: dict[str, list[str]] = {}
    for c in out["cards"]:
        for m in c.get("members", []):
            seen.setdefault(m, []).append(c["label"])
    for m, groups in seen.items():
        if len(groups) > 1:
            out["alerts"].append({"kind": "duplicate_member", "title": "תלמיד בשתי קבוצות",
                                  "text": f"{names.get(m, '?')} מסומן/ת גם ב{' וגם ב'.join(groups)}.",
                                  "suggest": "פתחו את יומן הקבוצה ותקנו את רשימת התלמידים."})
    return out


# Lesson lifecycle (MVP package 2). A lesson ends when the teacher ends it, or automatically
# LESSON_HOURS after it started. Ending stops new joins and frees the code; groups that are
# still working may finish their exercise (decision of the project owner).
LESSON_HOURS = float(os.environ.get("LESSON_HOURS", "4"))


def _lesson_seconds(lesson: Lesson) -> float:
    return LESSON_HOURS * 3600 + getattr(lesson, "extended_s", 0)


def _close(lesson: Lesson, when: float | None = None):
    lesson.closed, lesson.closed_at = True, when or lesson.clock()
    STORE.save_lesson(lesson)


def _expire_lessons():
    for lesson in list(LESSONS.values()):
        if not lesson.closed and not lesson.planned and lesson.clock() - lesson.started > _lesson_seconds(lesson):
            _close(lesson, lesson.started + _lesson_seconds(lesson))


def _new_code() -> str:
    """Join codes are unique among lessons that are open or planned (QA finding F-02)."""
    import secrets
    taken = {l.code for l in LESSONS.values() if not l.closed}
    while True:
        code = f"{secrets.randbelow(1_000_000):06d}"
        if code not in taken:
            return code


def _open_lesson(code: str) -> Lesson:
    _expire_lessons()
    lesson = next((l for l in LESSONS.values()
                   if l.code == code.strip() and not l.closed and not l.planned), None)
    if not lesson:
        if any(l.code == code.strip() and l.closed for l in LESSONS.values()):
            raise HTTPException(410, "lesson ended")      # round 3: say so, not "code not found"
        raise HTTPException(404, "lesson code not found")
    return lesson


def _valid_members(lesson: Lesson, ids: list[str]) -> list[str]:
    allowed = {s["id"] for s in ROSTER.students(lesson.owner, lesson.class_name, active_only=True)}
    if any(i not in allowed for i in ids) or len(set(ids)) > 8:
        raise HTTPException(422, "unknown student")
    return list(dict.fromkeys(ids))


@app.get("/api/join/{code}")
def join_info(code: str, request: Request):
    """Names to tick on the join screen (anyone with the lesson code sees the class list)."""
    lesson = _code_lesson(code, request)
    taken = {m for sid in lesson.session_ids if sid in FLOWS for m in FLOWS[sid].members}
    return {"class_name": lesson.class_name,
            "roster": [{"id": s["id"], "name": s["name"], "taken": s["id"] in taken}
                       for s in ROSTER.students(lesson.owner, lesson.class_name, active_only=True)]}


# ---------- edge (live station) ----------
# Each edge agent authenticates with a device token. Set EDGE_TOKEN in production.
# One token per station (tools/add_station.py); the demo token works only with DEMO=1 (F-06).
STATION_TOKENS = StationTokens(STORE.root)
STATIONS: dict[str, LiveStation] = {}


def _device(token: str | None, station_id: str):
    if not STATION_TOKENS.valid(station_id, token):
        raise HTTPException(401, "device token required")


def _station(station_id: str) -> LiveStation:
    return STATIONS.setdefault(station_id, LiveStation(station_id))


@app.post("/api/edge/stations/{station_id}/obs")
def edge_obs(station_id: str, frames: list[dict] | dict, x_device_token: str | None = Header(None)):
    """One obs.v1 frame, or a list of them (an agent flushing its offline buffer)."""
    _device(x_device_token, station_id)
    st = _station(station_id)
    accepted = 0
    for f in frames if isinstance(frames, list) else [frames]:
        try:
            accepted += st.ingest(f)
        except FrameError as e:
            raise HTTPException(422, {"code": "BAD_FRAME", "detail": str(e), "seq": f.get("seq")})
    return {"accepted": accepted, "last_seq": st.last_seq}


@app.post("/api/edge/stations/{station_id}/status")
def edge_status(station_id: str, body: dict, x_device_token: str | None = Header(None)):
    _device(x_device_token, station_id)
    _station(station_id).heartbeat(body)
    return {"ok": True}


# ---------- teacher ----------
# Teacher login (lab/auth.py). With no accounts defined the teacher screens run in demo mode.
# TEACHER_TOKEN, when set, still lets scripts call the teacher API with an X-Teacher-Token header.
TEACHER_TOKEN = os.environ.get("TEACHER_TOKEN", "")
AUTH = Auth(STORE.root)


def require_teacher(request: Request) -> str:
    if TEACHER_TOKEN and request.headers.get("x-teacher-token") == TEACHER_TOKEN:
        return "script"
    if AUTH.demo:
        return DEMO_USER
    user = AUTH.user_from_cookie(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "login required")
    return user


def _tenant(user: str) -> str:
    return content.DEFAULT_TENANT if user in (DEMO_USER, "script") else AUTH.tenant(user)


def _owns(user: str, lesson: Lesson) -> bool:
    """Same tenant always; within it, the teacher's own lessons (demo / script see the default tenant)."""
    if lesson.tenant_id != _tenant(user):
        return False
    return user in (DEMO_USER, "script") or lesson.owner in ("", user)


def _sees_station(user: str, station_id: str) -> bool:
    labs = [] if user in (DEMO_USER, "script") else AUTH.labs(user)
    return ORG.visible(station_id, _tenant(user), labs)


def _lesson(lid: str, user: str) -> Lesson:
    lesson = LESSONS.get(lid)
    if not lesson or not _owns(user, lesson):
        raise HTTPException(404, "lesson not found")    # another teacher's lesson looks like no lesson
    return lesson


class Login(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(body: Login, request: Request):
    ip = client_ip(request)
    if LOGIN_FAILS.blocked(ip):
        raise HTTPException(429, "locked")
    try:
        cookie = AUTH.login(body.username, body.password)
    except AuthError as e:
        LOGIN_FAILS.hit(ip)
        raise HTTPException(429 if str(e) == "locked" else 401, str(e))
    user = body.username.strip().lower()
    resp = JSONResponse({"user": user, "name": AUTH.name(user)})
    resp.set_cookie(COOKIE, cookie, max_age=12 * 3600, httponly=True, samesite="lax",
                    secure=cookie_secure(), path="/")
    return resp


@app.post("/api/auth/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@app.get("/api/auth/me")
def me(request: Request):
    if AUTH.demo:
        return {"user": DEMO_USER, "name": "מצב הדגמה", "demo": True, "tenant": content.DEFAULT_TENANT,
                "role": "content_admin", "can_approve": True}
    user = AUTH.user_from_cookie(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "login required")
    return {"user": user, "name": AUTH.name(user), "demo": False, "tenant": AUTH.tenant(user),
            "role": AUTH.role(user), "role_label": ROLE_LABEL.get(AUTH.role(user), ""), "can_approve": AUTH.can_approve(user)}


@app.post("/api/teacher/lessons")
def create_lesson(body: NewLesson, user: str = Depends(require_teacher)):
    body.exercise_id = _inquiry_id(body.exercise_id)
    from .flow import exercises as _all_exercises
    if not _exercise_visible(_all_exercises().get(body.exercise_id) or {}, _tenant(user)):
        raise HTTPException(404, "exercise not found")
    if not 0 <= body.hint_quota <= 3 or body.deduction not in ("none", "per_hint") or not 1 <= body.stations <= 40:
        raise HTTPException(422, "invalid lesson settings")
    if not body.setup_ack:
        raise HTTPException(409, "setup and safety list not confirmed")
    if body.level and body.level not in brains.level_ids():
        raise HTTPException(422, "unknown level")
    if body.run_speed not in (1.0, 2.0, 4.0):
        raise HTTPException(422, "run speed must be 1, 2 or 4")
    from . import modules
    unknown = [k for k in body.modules if k not in modules.registry()]
    if unknown:
        raise HTTPException(422, f"unknown module {unknown[0]}")
    fields = {"allow_ask": body.allow_ask, "safety_briefing": body.safety_briefing, "station_check": body.station_check,
              "simple_view": body.simple_view, **modules.lesson_fields(body.modules)}
    lesson = Lesson(body.exercise_id, owner=user if user not in (DEMO_USER, "script") else "",
                    class_name=body.class_name.strip()[:40], date=body.date[:10], stations=body.stations,
                    hint_quota=body.hint_quota, deduction=body.deduction, **fields,
                    level=body.level, planned=body.planned, tenant_id=_tenant(user),
                    run_speed=body.run_speed, scaffolds=dict(body.scaffolds))
    lesson.modules = modules.lesson_modules(lesson) | {k: v for k, v in modules.resolve(body.modules, body.exercise_id, body.level).items()
                                                       if not modules.registry()[k].get("lesson_field")}
    lesson.code = _new_code()
    LESSONS[lesson.id] = lesson
    STORE.save_lesson(lesson)
    return _live(lesson)


@app.get("/api/teacher/modules")
def teacher_modules(exercise_id: str = "", level: str = "", user: str = Depends(require_teacher)):
    """The prep screen's modules (docs/21 section 15), with their defaults for this exercise and level."""
    from . import modules
    return {"groups": modules.groups(), "modules": modules.options(exercise_id, level)}


@app.get("/api/teacher/exercises")
def teacher_exercises(user: str = Depends(require_teacher)):
    """The lesson wizard's library: the inquiry exercises (docs/21), by archetype and source."""
    return _inquiry_exercises()


def _exercise_visible(x: dict, tenant: str | None = None) -> bool:
    """The shared library, and the exercises this school made itself (no sharing between schools)."""
    return x.get("tenant") in (None, tenant or content.current_tenant())


def _inquiry_exercises() -> list[dict]:
    """Exercises of the flow skeleton (docs/21), with their facts for the library (minutes, grades, prior knowledge)."""
    from .flow import archetype, exercises as flow_exercises
    out = []
    for k, x in flow_exercises().items():
        if not _exercise_visible(x):
            continue                            # another school's generated exercise
        a = archetype(x["archetype"])
        meta = x.get("meta") or {}
        out.append({"id": k, "number": x["title"].split("·")[0].strip(), "title": x["title"], "subtitle": a["title"],
                    "status": x.get("status", "draft"), "available": True, "goal": (x.get("texts") or {}).get("task", ""),
                    "meta_minutes": meta.get("minutes", 55), "meta_grades": meta.get("grades", ""), "meta_prior": meta.get("prior", ""),
                    "levels_ok": brains.levels_for_cards(x["cards"]) if x.get("cards") else brains.level_ids(),
                    "replaces": x.get("replaces"),
                    "kind": "inquiry", "source": x["source"]["kind"],
                    # prep (docs/23, stage 8): the library by archetype and source, and what the teacher can set
                    "archetype": x["archetype"], "archetype_title": a["title"], "station_title": brains.station(x["station"]).get("title", ""),
                    "generated": bool(x.get("generated_by")),
                    "scaffold_keys": sorted({s for lv in (a.get("scaffolds") or {}).values() for s in (lv or {})}),
                    "scaffolds_by_level": {lv: sorted(k for k, on in (d or {}).items() if on) for lv, d in (a.get("scaffolds") or {}).items()}})
    return out


@app.get("/api/teacher/levels")
def teacher_levels(user: str = Depends(require_teacher)):
    """docs/19: the syllabus levels a lesson can be set to (from content/brains/syllabus.yaml)."""
    return {"levels": [{k: l.get(k) for k in ("id", "grade", "units", "label", "simple_default")} for l in brains.levels()],
            "default": brains.level(None)["id"]}


@app.get("/api/teacher/lessons")
def list_lessons(user: str = Depends(require_teacher)):
    _expire_lessons()
    _retention()
    return [{"id": l.id, "code": l.code, "exercise_id": l.exercise_id, "number": exercise_number(l.exercise_id),
             "title": lessons.title(l.exercise_id),
             "joined": len(l.session_ids), "stations": l.stations, "class_name": l.class_name, "date": l.date,
             "planned": l.planned, "closed": l.closed, "has_note": bool(l.handoff_note), **brains.level_tag(l.level),
             **lessons.attention(l, FLOWS)}
            for l in LESSONS.values() if _owns(user, l)]


def _roster_owner(user: str) -> str:
    return "" if user in (DEMO_USER, "script") else user


@app.get("/api/teacher/roster")
def roster_get(class_name: str, user: str = Depends(require_teacher)):
    return ROSTER.students(_roster_owner(user), class_name)


@app.post("/api/teacher/roster")
def roster_add(body: RosterAdd, user: str = Depends(require_teacher)):
    _not_substitute(user)
    try:
        before = {s["name"] for s in ROSTER.students(_roster_owner(user), body.class_name.strip()[:40], active_only=True)}
        items = ROSTER.add(_roster_owner(user), body.class_name.strip()[:40], body.names[:200])
        # QA I-06: a name that is already on the list is not added twice; say which, so the teacher can tell them apart.
        clean = [" ".join(n.split())[:40] for n in body.names[:200] if n.strip()]
        skipped = sorted({n for n in clean if n in before} | {n for n in clean if clean.count(n) > 1})
        return {"students": items, "skipped": skipped}
    except RosterError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/teacher/roster/{student_id}")
def roster_edit(student_id: str, body: RosterEdit, user: str = Depends(require_teacher)):
    _not_substitute(user)
    try:
        return ROSTER.update(_roster_owner(user), body.class_name, student_id, body.name, body.active)
    except RosterError as e:
        raise HTTPException(404, str(e))


def _class_lessons(user: str) -> list[Lesson]:
    return [l for l in LESSONS.values() if _owns(user, l)]


@app.get("/api/teacher/students")
def students_overview(class_name: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    return students.overview(_class_lessons(user), class_name,
                             ROSTER.students(_roster_owner(user), class_name), FLOWS)


@app.get("/api/teacher/students/{student_id}")
def student_detail(student_id: str, class_name: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    d = students.detail(_class_lessons(user), class_name,
                        ROSTER.students(_roster_owner(user), class_name), student_id, FLOWS)
    if not d:
        raise HTTPException(404, "student not found")
    return d


def _who(user: str) -> str:
    return {"demo": "מצב הדגמה", "script": "סקריפט"}.get(user) or AUTH.name(user)


def _is_substitute(user: str) -> bool:
    return user not in (DEMO_USER, "script") and AUTH.role(user) == "substitute"


def _not_substitute(user: str):
    """A substitute runs lessons; editing content, rosters and long-term reports are for teachers (plan A7)."""
    if user not in (DEMO_USER, "script") and AUTH.role(user) == "substitute":
        raise HTTPException(403, "this is not available for a substitute teacher")


# ---------- exercise generator (architecture doc: "מחולל התרגילים") ----------
@app.post("/api/teacher/demo-class")
def demo_class(user: str = Depends(require_teacher)):
    """Round 3 (docs/18): a new teacher creates the demo class from a button, not a terminal command.
    Running it again replaces the earlier demo class of this teacher."""
    _not_substitute(user)
    from . import demo
    for lid, l in list(LESSONS.items()):
        if l.class_name == demo.CLASS and l.owner == user:
            for sid in l.session_ids:
                FLOWS.pop(sid, None)
            LESSONS.pop(lid, None)
            STORE.delete_lesson(lid, l.session_ids)
    built = demo.build(_roster_owner(user), ROSTER, RECORDINGS)
    for lesson, groups in built:
        lesson.owner = user
        for f in groups:
            f.tutor, f.token, f.tenant_id = TUTOR, new_token(), lesson.tenant_id
            FLOWS[f.id] = f
            STORE.save_session(f)
        LESSONS[lesson.id] = lesson
        STORE.save_lesson(lesson)
    return {"class_name": demo.CLASS, "students": len(demo.NAMES), "lessons": len(built)}


@app.get("/api/teacher/classes")
def classes(user: str = Depends(require_teacher)):
    out = classview.class_names([l for l in LESSONS.values() if _owns(user, l) and not l.planned])
    known = {c["name"] for c in out}
    # Classes that so far have only a roster (no lesson yet).
    return out + [{"name": c, "lessons": 0, "years": [], **brains.level_tag("")} for c in ROSTER.classes(_roster_owner(user)) if c not in known]


@app.get("/api/teacher/class")
def class_over_time(name: str, days: int | None = None, year: str | None = None, user: str = Depends(require_teacher)):
    if days is not None and not 1 <= days <= 3650:
        raise HTTPException(422, "days out of range")
    names = {x["id"]: x["name"] for x in ROSTER.students(_roster_owner(user), name)} if name else {}
    return classview.build([l for l in LESSONS.values() if _owns(user, l)], FLOWS, name, days, year=year, names=names or None)


# ---------- users and roles (round 2, 6.2): the coordinator manages the school's accounts ----------
def _coordinator(user: str):
    if user not in (DEMO_USER, "script") and AUTH.role(user) != "content_admin":
        raise HTTPException(403, "for the department coordinator")


class NewUser(BaseModel):
    username: str
    name: str = ""
    role: str = "teacher"


class UserPatch(BaseModel):
    role: str | None = None
    active: bool | None = None


@app.get("/api/teacher/users")
def users_list(user: str = Depends(require_teacher)):
    _coordinator(user)
    from .auth import ROLE_LABEL
    t = _tenant(user)
    return [{"username": u, "name": d.get("name", u), "role": d.get("role", "teacher"),
             "role_label": ROLE_LABEL.get(d.get("role", "teacher"), ""), "active": d.get("active", True), "me": u == user}
            for u, d in sorted(AUTH.teachers().items()) if d.get("tenant", "default") == t]


@app.post("/api/teacher/users")
def users_add(body: NewUser, user: str = Depends(require_teacher)):
    """A new account with a one-time password. The coordinator hands it over; it is shown only once."""
    _coordinator(user)
    import secrets
    from .auth import AuthError
    if body.username.strip().lower() in AUTH.teachers():
        raise HTTPException(409, "username exists")
    pw = secrets.token_urlsafe(9)
    try:
        AUTH.add_teacher(body.username, body.name, pw, tenant=_tenant(user), role=body.role)
    except AuthError as e:
        raise HTTPException(422, str(e))
    return {"username": body.username.strip().lower(), "password": pw}


@app.patch("/api/teacher/users/{username}")
def users_patch(username: str, body: UserPatch, user: str = Depends(require_teacher)):
    _coordinator(user)
    from .auth import AuthError
    d = AUTH.teachers().get(username)
    if not d or d.get("tenant", "default") != _tenant(user):
        raise HTTPException(404, "no such user")
    if username == user and (body.active is False or (body.role and body.role != "content_admin")):
        raise HTTPException(409, "you cannot remove your own coordinator access")
    try:
        AUTH.update(username, role=body.role, active=body.active)
    except AuthError as e:
        raise HTTPException(422, str(e))
    return users_list(user)


class LimitApproval(BaseModel):
    note: str = ""


@app.get("/api/teacher/safety-limits")
def safety_limits(user: str = Depends(require_teacher)):
    from . import envelope
    return [{"id": r["id"], "title": r["title"], "min": r.get("min"), "max": r.get("max"), "source": r.get("source", ""),
             "status": r["status"], "approved_by": r.get("approved_by"), "approved_at": r.get("approved_at"),
             "note": r.get("approval_note", "")} for r in envelope.rules()]


@app.post("/api/teacher/safety-limits/{rule_id}/approve")
def safety_limit_approve(rule_id: str, body: LimitApproval, user: str = Depends(require_teacher)):
    """Round 2, 6.3: the coordinator confirms a proposed threshold after checking it with Talem."""
    _coordinator(user)
    from . import envelope
    if not body.note.strip():
        raise HTTPException(422, "write who checked it and how")
    try:
        envelope.approve(rule_id, _who(user), body.note.strip())
    except KeyError:
        raise HTTPException(404, "no such rule")
    return safety_limits(user)


@app.get("/api/teacher/trend")
def trend_report(year: str | None = None, user: str = Depends(require_teacher)):
    """The coordinator's report: movement of the average grade per class and school year, in the tenant."""
    if user not in (DEMO_USER, "script") and AUTH.role(user) not in ("content_admin",):
        raise HTTPException(403, "for the department coordinator")
    tenant = _tenant(user)
    users = AUTH.teachers()
    return classview.trend([l for l in LESSONS.values() if l.tenant_id == tenant], FLOWS, year,
                           teacher_name=lambda o: users.get(o, {}).get("name") or o or "הדגמה")


@app.get("/api/teacher/prep/stations")
def prep_stations(user: str = Depends(require_teacher)):
    """Stations a lesson can run on: recorded and simulated stations of brain 2; live stations are listed for information."""
    # The recorded stations come from brain 2 (each station type lists its instances).
    # A recorded or simulated station can run a lesson; the default station type comes first.
    order = sorted(brains.stations().values(), key=lambda st: not st.get("default"))
    out = [{**i, "station_type": st["id"], "usable": i.get("mode") in ("recording", "sim")} for st in order for i in st.get("instances", [])]
    for k, v in STATIONS.items():
        if not _sees_station(user, k):
            continue
        out.append({"id": k, "name": f"עמדה חיה {k}", "mode": "live", "status": "מחוברת" if v.connected else "מנותקת",
                    "components": [], "usable": False, "reason": "תרגול על נתונים חיים ייפתח אחרי שהחיבור לעמדה יאושר"})
    return out


def _inquiry_preview(exercise_id: str) -> dict:
    """The prep page of an inquiry exercise (docs/23, stage 8): its phases as the students get them, the hints,
    what changes during the run, the scaffolds by level and the abilities; the key for the teacher only."""
    from .flow import FlowSession
    from .flow import teacher as flow_teacher
    from . import abilities
    f = FlowSession(exercise_id, recordings=RECORDINGS)
    hyps = brains.knowledge()["hypotheses"]
    key = f.ex.get("key") or {}
    ctl = (f.station.get("controls") or {}).get(key.get("control", ""), {})
    src = f.ex["source"]
    events = [{"when": (f"{e['when']['delay_s']:g} שניות אחרי שמירת הבסיס" if "after" in e.get("when", {}) else
                        "כשהמורה מפעיל/ה" if e.get("when", {}).get("teacher_trigger") else f"בשנייה {e.get('when', {}).get('at_s', 0):g}"),
               "text": e.get("log", ""), "teacher": bool(e.get("when", {}).get("teacher_trigger"))}
              for e in (getattr(f.engine.source, "sc", {}) or {}).get("events", [])]
    a = f.archetype
    v = f.student_view()
    names = {"sim": "סימולציה", "recording": "הקלטה", "live": "עמדה חיה"}
    lost = [f.role_name(r) for r in f.required_signals() if r in f.unrecorded_roles()]
    # REQ-R-07: a fresh group of this exercise, checked before the lesson: nothing recorded yet, nothing predicted yet
    ready = [{"ok": True, "text": f"מקור ההרצה: {names.get(src['kind'], src['kind'])}, ובטאבלט מופיע התג ״{names.get(src['kind'], src['kind'])}״"},
             {"ok": not any(v["series"].values()) and not v["records"]["table"], "text": "הגרפים והטבלה ריקים בכניסת הקבוצה"},
             {"ok": not v["records"]["predictions"] and not v["records"]["plan"], "text": "התחזית פתוחה: עוד לא נכתבה תחזית"},
             {"ok": v["phase"] == (v["phases"][0]["key"] if v["phases"] else v["phase"]), "text": "הקבוצה מתחילה בשלב הראשון"},
             {"ok": not lost, "text": "כל האותות שהתרגיל דורש נמצאים במקור" + (f" (חסר: {', '.join(lost)})" if lost else "")}]
    return {"kind": "inquiry", "id": exercise_id, "number": f.ex["title"].split("·")[0].strip(), "title": f.ex["title"],
            "ready": ready,
            "subtitle": a["title"], "status": f.ex.get("status", "draft"), "station": f.station.get("title", ""),
            "source": src["kind"], "task": f._fill((f.ex.get("texts") or {}).get("task", "")),
            "phases": [{"title": t, "prompt": f._fill(f.phase_cfg(p).get("prompt", ""))}
                       for p, t in zip(f.active_phases(), flow_teacher.phase_titles(exercise_id))],
            "hints": [f._fill(h) for h in f.hints],
            "events": events, "abilities": [abilities.texts().get(x, {}).get("title", x) for x in a.get("abilities", [])],
            "scaffolds_by_level": {lv: sorted(k for k, on in (d or {}).items() if on) for lv, d in (a.get("scaffolds") or {}).items()},
            "scaffold_keys": sorted({k for d in (a.get("scaffolds") or {}).values() for k in (d or {})}),
            "key": {"cause": (hyps.get(key.get("cause", "")) or {}).get("label", ""), "control": ctl.get("label", ""),
                    "conclusion": key.get("conclusion", "") if key.get("conclusion") != "-" else ""}}


@app.get("/api/teacher/prep/{exercise_id}")
def prep_preview(exercise_id: str, user: str = Depends(require_teacher)):
    """One-page preview of what the students will see, plus the key (teacher only)."""
    return _inquiry_preview(_inquiry_id(exercise_id))


@app.get("/api/teacher/prep/{exercise_id}/sheet")
def prep_sheet(exercise_id: str, level: str = "", user: str = Depends(require_teacher)):
    """A page to print before the lesson (plan A8, U9)."""
    from . import prepsheet
    return Response(prepsheet.inquiry_html(_inquiry_preview(_inquiry_id(exercise_id)), level),
                    media_type="text/html; charset=utf-8")


class Note(BaseModel):
    text: str = ""


@app.post("/api/teacher/lessons/{lid}/extend")
def lesson_extend(lid: str, user: str = Depends(require_teacher)):
    """The lesson was about to close by itself and the class is still working: one more hour (plan L8)."""
    lesson = _lesson(lid, user)
    if lesson.closed:
        raise HTTPException(409, "lesson already ended")
    lesson.extended_s = getattr(lesson, "extended_s", 0) + 3600
    STORE.save_lesson(lesson)
    return _live(lesson)


@app.post("/api/teacher/lessons/{lid}/note")
def lesson_note(lid: str, body: Note, user: str = Depends(require_teacher)):
    """A note for the regular teacher, any time during the lesson or after it (plan U9, round 2 4.1)."""
    lesson = _lesson(lid, user)
    lesson.handoff_note = body.text.strip()[:600]
    lesson.handoff_by = user
    STORE.save_lesson(lesson)
    return _live(lesson)


class LevelChange(BaseModel):
    level: str


@app.post("/api/teacher/lessons/{lid}/level")
def lesson_level(lid: str, body: LevelChange, user: str = Depends(require_teacher)):
    """docs/20, B1: the teacher changes the class level mid-lesson (the class turned out younger or older). Every
    group follows from its next words: cards, checks, the glossary and the mentor's style. The regular teacher's
    decision, not a substitute's."""
    _not_substitute(user)
    lesson = _lesson(lid, user)
    if body.level not in brains.level_ids():
        raise HTTPException(422, "unknown level")
    if lesson.closed:
        raise HTTPException(409, "lesson already ended")
    old, lesson.level = lesson.level, body.level
    STORE.save_lesson(lesson)
    for sid in lesson.session_ids:
        s = FLOWS.get(sid)
        if not s:
            continue
        with session_lock(sid):
            s.level = body.level
            s._log("teacher.level", by="teacher", teacher=user, origin="teacher", **{"from": old, "to": body.level})
            STORE.save_session(s)
    return _live(lesson)


@app.get("/api/teacher/lessons/{lid}")
def lesson_live(lid: str, user: str = Depends(require_teacher)):
    _expire_lessons()
    return _live(_lesson(lid, user))


class Snapshot(BaseModel):
    session_id: str
    text: str


@app.post("/api/teacher/lessons/{lid}/snapshots")
def add_snapshot(lid: str, body: Snapshot, user: str = Depends(require_teacher)):
    """A group's reasoning picked for the class discussion. Shown on the projector without the group's name."""
    lesson = _lesson(lid, user)
    if body.session_id not in lesson.session_ids or body.session_id not in FLOWS or not body.text.strip():
        raise HTTPException(422, "unknown group or empty text")
    if not any(x["session_id"] == body.session_id and x["text"] == body.text for x in lesson.snapshots):
        # the group's leading explanation and last measurements (docs/23, stage 10), never its name
        from .flow import teacher as flow_teacher
        disc = flow_teacher.discussion(FLOWS[body.session_id])
        lesson.snapshots.append({"id": new_token()[:10], "session_id": body.session_id, "attempt": None,
                                 "text": body.text.strip()[:300],
                                 # the explanation itself on the projector is not repeated as its label
                                 "hypothesis": "" if body.text.strip() == disc["hypothesis"] else disc["hypothesis"],
                                 "readings": disc["readings"]})
        lesson.snapshots = lesson.snapshots[-12:]
        STORE.save_lesson(lesson)
    return _live(lesson)


@app.delete("/api/teacher/lessons/{lid}/snapshots/{snap_id}")
def remove_snapshot(lid: str, snap_id: str, user: str = Depends(require_teacher)):
    lesson = _lesson(lid, user)
    lesson.snapshots = [x for x in lesson.snapshots if x["id"] != snap_id]
    STORE.save_lesson(lesson)
    return _live(lesson)


@app.post("/api/teacher/lessons/{lid}/confirm_all")
def lesson_confirm_all(lid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)                         # round 2, 4.1: grades are the regular teacher's
    lesson = _lesson(lid, user)
    from .flow import FlowError
    from .flow import teacher as flow_teacher
    res = {"confirmed": [], "review": []}
    for sid in lesson.session_ids:
        f = FLOWS.get(sid)
        if not f or (f.rec.get("teacher_abilities") or {}).get("scores"):
            continue                              # a grade the teacher already confirmed stays as it is
        if not f.rec["ended"] and not lesson.closed:
            res["review"].append({"id": sid, "label": f.label, "reason": "עוד עובדת"})
            continue                              # a group still working is not graded yet
        with session_lock(sid):
            try:
                flow_teacher.act(f, "confirm_suggested", {}, by=user)
            except FlowError as e:
                res["review"].append({"id": sid, "label": f.label, "reason": "; ".join(e.reasons)})
                continue
            res["confirmed"].append(sid)
            STORE.save_session(f)
    return dict(_live(lesson), confirm_result=res)


class Share(BaseModel):
    share: str


@app.post("/api/teacher/lessons/{lid}/share")
def lesson_share(lid: str, body: Share, user: str = Depends(require_teacher)):
    """Round 3 (docs/18, decision 1): what students see after their grade is confirmed."""
    _not_substitute(user)
    if body.share not in ("note", "grade", "none"):
        raise HTTPException(422, "share must be note, grade or none")
    lesson = _lesson(lid, user)
    lesson.share = body.share
    STORE.save_lesson(lesson)
    return _live(lesson)


@app.post("/api/teacher/lessons/{lid}/{action}")
def lesson_action(lid: str, action: str, user: str = Depends(require_teacher)):
    lesson = _lesson(lid, user)
    if action not in ("pause", "resume", "close", "open", "warn5", "close_all"):
        raise HTTPException(404, "unknown action")
    if action == "open":
        if lesson.planned:
            lesson.planned, lesson.started = False, lesson.clock()
            STORE.save_lesson(lesson)
        return _live(lesson)
    from .flow import teacher as flow_teacher
    for sid in lesson.session_ids:
        f = FLOWS.get(sid)
        if f is None or f.rec["ended"]:
            continue
        with session_lock(sid):
            if action in ("pause", "resume"):
                flow_teacher.act(f, action, {}, by=user)
            elif action == "warn5":                                         # round 2, 4.3
                flow_teacher.act(f, "message", {"text": "נשארו 5 דקות לסוף השיעור. סיימו את השלב שאתם בו."}, by=user)
            elif action == "close_all":
                f.rec["paused"] = True
                f.sync_clock()
            STORE.save_session(f)
    if action == "warn5":
        lesson.warned_at = lesson.clock()
        STORE.save_lesson(lesson)
    if action in ("close", "close_all") and not lesson.closed:
        _close(lesson)
    return _live(lesson)


@app.get("/api/teacher/stations")
def stations(user: str = Depends(require_teacher)):
    return [{"station": k, "connected": v.connected, "samples": len(v.samples), "lab": ORG.station(k)["lab"]}
            for k, v in STATIONS.items() if _sees_station(user, k)]


@app.get("/api/teacher/stations/{station_id}/monitor")
def station_monitor(station_id: str, user: str = Depends(require_teacher)):
    if station_id not in STATIONS or not _sees_station(user, station_id):
        raise HTTPException(404, "station has not connected yet")      # another school's station looks like none
    return STATIONS[station_id].monitor()


@app.get("/api/teacher/lessons/{lid}/export.csv")
def export(lid: str, by: str = "group", user: str = Depends(require_teacher)):
    _not_substitute(user)
    lesson = _lesson(lid, user)
    if by not in ("group", "student"):
        raise HTTPException(422, "by must be group or student")
    active = {x["id"] for x in ROSTER.students(lesson.owner, lesson.class_name, active_only=True)} if lesson.class_name else set()
    import csv as _csv
    import io as _io
    from .flow import teacher as flow_teacher
    from .security import csv_safe
    buf = _io.StringIO()
    w = _csv.writer(buf)
    flows = [FLOWS[i] for i in lesson.session_ids if i in FLOWS]
    for row in flow_teacher.csv_rows(flows, by, _names(lesson), lesson, active or None):        # by ability
        w.writerow([csv_safe(x) for x in row])
    body = "\ufeff" + buf.getvalue()
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="lesson-{lesson.code}-grades-{by}.csv"'})


@app.post("/api/teacher/sessions/{sid}/{action}")
def session_action(sid: str, action: str, body: Text | None = None, user: str = Depends(require_teacher)):
    """The buttons of a group's card in the live lesson; each is one of the flow's own teacher actions."""
    f = _teacher_flow(sid, user)
    flow_name = {"hold_release": "problem_done", "release": None, "offtopic_done": "concern_done"}.get(action, action)
    if flow_name is None:
        raise HTTPException(409, {"code": "FLOW_REFUSED", "detail": "הפעולה הזו עוד לא קיימת בניסוי חקר"})
    if body and body.expect and body.expect != f.label:
        raise HTTPException(409, f"הכרטיס השתנה: הפעולה לא נשלחה ל{f.label}. נסו שוב מהכרטיס של {body.expect}.")
    return teacher_flow_act(sid, flow_name, FlowTeacherAct(text=body.text if body else ""), user)


@app.get("/api/health")
def health():
    """For the load balancer / container HEALTHCHECK: the database answers and the content loads."""
    try:
        STORE.db.execute("SELECT 1").fetchone()
        from .flow import exercises as flow_exercises
        flow_exercises()
    except Exception as e:
        ops.log("health_failed", error=type(e).__name__, message=str(e)[:200])
        return JSONResponse({"ok": False}, status_code=503)
    return {"ok": True, "version": ops.version(), "uptime_s": int(time.time() - ops.STARTED),
            "sessions": len(FLOWS), "lessons_open": sum(1 for l in LESSONS.values() if not l.closed)}


@app.get("/api/status")
def status():
    return {"llm": TUTOR.live, "llm_configured": llm.enabled(),
            "ai_provider": TUTOR.gw.provider_name, "ai_label": TUTOR.gw.provider_label, "model_phrase": llm.MODEL_PHRASE,
            "model_classify": llm.MODEL_CLASSIFY, "recordings": sorted(RECORDINGS),
            "demo": AUTH.demo, "teacher_accounts": AUTH.has_accounts}


@app.get("/api/teacher/students/{student_id}/assist")
def student_assist(student_id: str, class_name: str, user: str = Depends(require_teacher)):
    """Item 3: one student over time (Students page). Names never reach the model."""
    _not_substitute(user)
    roster = ROSTER.students(_roster_owner(user), class_name)
    d = students.detail(_class_lessons(user), class_name, roster, student_id, FLOWS)
    if not d:
        raise HTTPException(404, "student not found")
    return assessor.student_report(TUTOR.gw, d, [x["name"] for x in roster])


# ---------------------------------------------------------------- exercise generator v2 (docs/23, stage 6)

class GenerateBody(BaseModel):
    archetype: str
    station: str
    control: str | None = None
    level: str | None = None


@app.get("/api/teacher/generator2/options")
def generator2_options(user: str = Depends(require_teacher)):
    """What can be generated: archetypes, stations with their controls (brain 2), levels."""
    from .flow import archetypes
    return {"archetypes": [{"id": k, "title": a["title"], "question": a["question"]} for k, a in archetypes().items()
                           if "set_control" in a.get("tests_allowed", [])],   # only what the generator can build
            "stations": [{"id": k, "title": st["title"], "role_names": st.get("role_names", {}), "controls": [{"key": c, "label": v.get("label", c), "labels": v.get("labels") or {}}
                          for c, v in (st.get("controls") or {}).items() if v.get("cause")]}
                         for k, st in sorted(brains.stations().items(), key=lambda kv: not kv[1].get("default"))],
            "levels": [{"id": l["id"], "label": l["label"]} for l in brains.levels()]}


@app.post("/api/teacher/generator2")
def generator2_new(body: GenerateBody, user: str = Depends(require_teacher)):
    _not_substitute(user)
    from . import generator2
    try:
        prop = generator2.generate(body.archetype, body.station, body.control, body.level)
    except (generator2.GeneratorError, KeyError) as e:
        raise HTTPException(422, str(e))
    generator2.save(prop, _tenant(user))
    return prop


@app.get("/api/teacher/generator2/proposals")
def generator2_list(user: str = Depends(require_teacher)):
    from . import generator2
    return generator2.proposals(_tenant(user))


@app.post("/api/teacher/generator2/{pid}/accept")
def generator2_accept(pid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    from . import generator2
    try:
        xid = generator2.accept(pid, _tenant(user))
    except generator2.GeneratorError as e:
        raise HTTPException(409, str(e))
    return {"exercise_id": xid}


@app.delete("/api/teacher/generator2/{pid}")
def generator2_drop(pid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    from . import generator2
    generator2.drop(pid, _tenant(user))
    return {"ok": True}


# ---------------------------------------------------------------- teacher side of inquiry flows (stage 4; full in stage 8)

@app.get("/api/teacher/flows/{fid}")
def teacher_flow(fid: str, user: str = Depends(require_teacher)):
    f = _teacher_flow(fid, user)                    # the teacher of that lesson only
    return f.teacher_view()


@app.get("/api/teacher/flows/{fid}/mirror")
@app.get("/api/teacher/sessions/{fid}/mirror")
def teacher_flow_mirror(fid: str, since: float = -1.0, user: str = Depends(require_teacher)):
    """REQ-R-02: what the group sees on its tablet, read only, without the group's device token.
    The same student view, so the teacher sees exactly the student's screen and nothing more."""
    f = _teacher_flow(fid, user)
    return _with_names(f, f.student_view(since))


@app.get("/api/teacher/flows/{fid}/assist")
def flow_assist(fid: str, user: str = Depends(require_teacher)):
    """The assessment assistant for an inquiry group (docs/23, stage 10). A suggestion; the teacher confirms.
    Names of the class never reach the model or the report."""
    _not_substitute(user)
    f = _teacher_flow(fid, user)
    lesson = LESSONS.get(f.lesson_id) if f.lesson_id else None
    names = [x["name"] for x in ROSTER.students(lesson.owner, lesson.class_name)] if lesson else []
    return assessor.flow_assessment(TUTOR.gw, f, names)


class TriggerBody(BaseModel):
    event_id: str


@app.post("/api/teacher/flows/{fid}/trigger")
def teacher_flow_trigger(fid: str, body: TriggerBody, user: str = Depends(require_teacher)):
    """A scripted event the teacher starts (requirement document 3: the teacher triggers the fault)."""
    from .run import ActionError
    f = _teacher_flow(fid, user)
    with session_lock(fid):
        try:
            f.engine.trigger(body.event_id)
        except ActionError as e:
            raise HTTPException(409, {"code": "TRIGGER_REFUSED", "detail": "; ".join(e.reasons)})
        f._log("teacher.trigger", by="teacher", origin="teacher", event_id=body.event_id)
        STORE.save_session(f)
    return f.teacher_view()


class FlowTeacherAct(BaseModel):
    text: str = ""
    hold: bool = False
    gate: str = ""
    scenario: str = ""
    scores: dict[str, int] | None = None
    scaffolds: dict[str, bool] | None = None
    locked: bool = True
    on: bool | None = None                # the simple display: on or off (missing: toggle)


GRADE_ACTIONS = {"abilities", "confirm_suggested", "lock"}


class GroupEdit(BaseModel):
    label: str | None = None
    members: list[str] | None = None
    into: str | None = None


def _group_of_lesson(fid: str, user: str):
    f = _flow(fid)
    if not f.lesson_id or f.lesson_id not in LESSONS:
        raise HTTPException(409, "הקבוצה לא שייכת לשיעור")
    return f, _lesson(f.lesson_id, user)


@app.post("/api/teacher/flows/{fid}/rename")
def flow_rename(fid: str, body: GroupEdit, user: str = Depends(require_teacher)):
    """The teacher fixes a group's name (a typo, or two groups that typed the same name)."""
    f, lesson = _group_of_lesson(fid, user)
    label = re.sub(r"\s+", " ", re.sub(r"<[^>]*>|[<>]", "", body.label or "")).strip()[:40]
    from .wellbeing import scan
    if not label or scan(label) == "offensive":
        raise HTTPException(422, "כתבו שם לקבוצה")
    if any(_same_name(FLOWS[i].label, label) for i in lesson.session_ids if i in FLOWS and i != fid):
        raise HTTPException(409, "יש כבר קבוצה בשם הזה בשיעור")
    with session_lock(fid):
        old, f.label = f.label, label
        f._log("teacher.renamed", by="teacher", origin="teacher", teacher=user, text=f"המורה שינה/תה את שם הקבוצה: {old} ← {label}")
        STORE.save_session(f)
    return f.teacher_view()


@app.post("/api/teacher/flows/{fid}/members")
def flow_members(fid: str, body: GroupEdit, user: str = Depends(require_teacher)):
    """The teacher corrects who is in the group (the names come from the class roster)."""
    f, lesson = _group_of_lesson(fid, user)
    members = _valid_members(lesson, body.members or [])
    with session_lock(fid):
        f.members = members
        names = {s["id"]: s["name"] for s in ROSTER.students(lesson.owner, lesson.class_name)}
        f._log("teacher.members", by="teacher", origin="teacher", teacher=user,
               text="המורה עדכן/ה את חברי הקבוצה: " + (", ".join(names.get(m, m) for m in members) or "בלי שמות"))
        STORE.save_session(f)
    return f.teacher_view()


@app.post("/api/teacher/flows/{fid}/merge")
def flow_merge(fid: str, body: GroupEdit, user: str = Depends(require_teacher)):
    """Two cards that are one group (it joined twice): the other card's members join this one, and the other
    card leaves the lesson. Its tablet is told to continue on this group's tablet. Its work is not copied."""
    f, lesson = _group_of_lesson(fid, user)
    other = FLOWS.get(body.into or "")
    if other is None or other.id == fid or other.id not in lesson.session_ids:
        raise HTTPException(404, "אין קבוצה כזו בשיעור")
    first, second = sorted([fid, other.id])               # always the same order, so two merges cannot deadlock
    with session_lock(first), session_lock(second):
        f.members = list(dict.fromkeys(f.members + other.members))
        other.rec["merged_into"] = {"id": f.id, "label": f.label}
        other.rec["ended"] = other.rec["ended"] or "merged"
        other.engine.hold()
        lesson.session_ids = [i for i in lesson.session_ids if i != other.id]
        f._log("teacher.merged", by="teacher", origin="teacher", teacher=user, text=f"המורה איחד/ה לכאן את {other.label}")
        STORE.save_session(f)
        STORE.save_session(other)
        STORE.save_lesson(lesson)
    return f.teacher_view()


@app.post("/api/teacher/flows/{fid}/act/{name}")
def teacher_flow_act(fid: str, name: str, body: FlowTeacherAct, user: str = Depends(require_teacher)):
    """What the teacher does with an inquiry group (docs/23, stage 8): message, stop and explain, resume,
    hint, answer a hand or a problem, approve a gate, an additional test scenario, end with missing information,
    scaffolds, abilities."""
    from .flow import teacher as flow_teacher
    from .flow.session import FlowError
    f = _teacher_flow(fid, user)
    if name in GRADE_ACTIONS:
        _not_substitute(user)
    with session_lock(fid):
        try:
            flow_teacher.act(f, name, body.model_dump(exclude_none=True), by=user)
        except FlowError as e:
            raise HTTPException(409, {"code": "FLOW_REFUSED", "detail": "; ".join(e.reasons), "reasons": e.reasons})
        STORE.save_session(f)
    return f.teacher_view()


# Built front end (apps/web/dist). Any non-API path serves the single-page app.
DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    # Files at the root of the build (manifest, icon) are served as themselves; anything else is the app.
    ROOT_FILES = {"manifest.webmanifest": "application/manifest+json", "icon.svg": "image/svg+xml"}

    @app.get("/{path:path}")
    def spa(path: str):
        if path in ROOT_FILES and (DIST / path).is_file():
            return FileResponse(DIST / path, media_type=ROOT_FILES[path])
        return FileResponse(DIST / "index.html")
