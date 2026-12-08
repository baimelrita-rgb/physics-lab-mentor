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

from . import ability_report, assessor, authoring, brains, classview, content, editor, envelope, llm, ops, setup, students, teacher
from .roster import Roster, RosterError
from .ingest import load_all, resolve
from .live import FrameError, LiveStation
from .content import exercise_number
from .session import PHASES, STEPS, GuardError, Session
from .teacher import Lesson
from .auth import COOKIE, DEMO_USER, ROLE_LABEL, Auth, AuthError
from .store import Store
from .org import Org
from .security import (SESSION_COOKIE, RateLimiter, StationTokens, client_ip, cookie_secure, demo_mode,
                       new_token)
from .tutor import Tutor

app = FastAPI(title="Lab Mentor")
RECORDINGS = load_all(content.DATA)
TUTOR = Tutor()
LOG = content.ROOT / "var" / "learning_log.jsonl"
SPEED = float(os.environ.get("REPLAY_SPEED", "1"))
STORE = Store(Path(os.environ.get("STATE_DIR", content.ROOT / "var" / "state")))
# Sessions and lessons survive a server restart.
SESSIONS, LESSONS = STORE.load(RECORDINGS, log_path=LOG, replay_speed=SPEED, tutor=TUTOR)
FLOWS = STORE.flows                 # inquiry sessions of the flow skeleton (docs/21); teacher screens join in stage 8
for _s in SESSIONS.values():                      # sessions saved before round 2 learn their lesson's hint policy
    if _s.lesson_id in LESSONS:
        _s.hint_policy = LESSONS[_s.lesson_id].deduction
ORG = Org(STORE.db, STORE._lock)       # tenants, labs, stations (MVP package 4)
# The three brains must agree with each other and with the recordings, or the server does not start.
_BRAIN_PROBLEMS = brains.problems(RECORDINGS)
if _BRAIN_PROBLEMS:
    raise RuntimeError("brains are inconsistent:\n" + "\n".join(_BRAIN_PROBLEMS))


def _session(sid: str) -> Session:
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "session not found")
    return s


# One lock per session: two tablets of the same group, or a double tap, are applied one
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
                    modules=modules_of(lesson) if lesson else None,
                    # faded scaffolding: "first exercise" until one of the members has finished an inquiry exercise
                    first_exercise=not any(set(members or []) & set(x.members) and x.rec.get("ended") == "done"
                                           for x in FLOWS.values()))
    f.tutor = TUTOR                                   # the AI gateway: phrasing only, by the lesson's level
    f.token = new_token()
    f.tenant_id = lesson.tenant_id if lesson else content.current_tenant()
    f.members = list(members or [])
    # docs/23, stage 10: the members' best abilities so far, for "new" behaviors in the personal summary
    f.rec["prior"] = ability_report.prior_best(FLOWS.values(), f.members, f.created)
    FLOWS[f.id] = f
    STORE.save_session(f)
    if lesson:
        lesson.session_ids.append(f.id)
        STORE.save_lesson(lesson)
    return f


def _set_group_cookie(resp, s: Session):
    resp.set_cookie(SESSION_COOKIE, s.token, path=f"/api/sessions/{s.id}", httponly=True, samesite="lax",
                    secure=cookie_secure(), max_age=12 * 3600)
    return resp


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
    if path.startswith("/api/sessions/"):
        s = SESSIONS.get(path.split("/")[3])
        if s is not None:
            return s.tenant_id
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
    if path.startswith("/api/sessions/"):
        sid = path.split("/")[3]
        s = SESSIONS.get(sid)
        if s is not None:
            if s.token and request.cookies.get(SESSION_COOKIE) != s.token:
                return JSONResponse({"detail": "this station belongs to another device"}, status_code=403)
            if not s.token:                     # released by the teacher, or created before tokens: claim it
                s.token = new_token()
                STORE.save_session(s)
                return _set_group_cookie(await call_next(request), s)
    return await call_next(request)


def _run(sid: str, fn):
    s = _session(sid)
    with session_lock(sid):
        try:
            fn(s)
        except GuardError as e:
            raise HTTPException(409, {"code": "STATE_GUARD_FAILED", "detail": str(e)})
        finally:
            STORE.save_session(s)
        return s.student_view()


class NewSession(BaseModel):
    exercise_id: str
    label: str = "עמדה 1"


class Join(BaseModel):
    code: str
    label: str = "עמדה"
    members: list[str] = []
    resume: bool = False       # "yes, continue where we stopped" (plan A3, U13)


class Merge(BaseModel):
    into: str


class Locked(BaseModel):
    locked: bool


class RosterAdd(BaseModel):
    class_name: str
    names: list[str]


class RosterEdit(BaseModel):
    class_name: str
    name: str | None = None
    active: bool | None = None


class Members(BaseModel):
    members: list[str]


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
    safety_briefing: bool = True
    simple_view: bool = False            # simple display for every group (plan U3)
    level: str = ""                      # docs/19: syllabus level id (content/brains/syllabus.yaml)
    station_check: bool = False          # groups compare the station's displays before step 1 (the wizard sets it)
    run_speed: float = 1.0               # inquiry exercises: 1, 2 or 4 times real time (simulated runs only)
    scaffolds: dict[str, bool] = {}      # inquiry exercises: the teacher's scaffold override
    modules: dict[str, bool] = {}        # docs/21 section 15: the prep screen's modules (over the old fields above)


class Scores(BaseModel):
    scores: list[int]
    note: str = ""


class Choice(BaseModel):
    choice: int


class Prediction(BaseModel):
    directions: dict[str, str] = {}
    text: str = ""
    sketch: dict[str, list] = {}


class Code(BaseModel):
    code: str


class OpenChannel(BaseModel):
    expectation: str | None = None


class ReadingIn(BaseModel):
    channel: str
    t: int


class Reason(BaseModel):
    text: str = ""
    cited: list[str] = []


class Text(BaseModel):
    text: str = ""
    expect: str = ""        # the group name the teacher saw on the button (improvement plan A2)


@app.get("/api/exercises")
def list_exercises():
    """Public list: numbers only. Exercise names can reveal the answer, so only the teacher sees them."""
    exs = content.exercises()["exercises"]
    return [{"id": k, "number": exercise_number(k), "status": v["status"],
             "available": resolve(RECORDINGS, v["recording"]) is not None} for k, v in exs.items()]


def _new_session(exercise_id: str, label: str, lesson: Lesson | None = None, members: list[str] | None = None) -> Session:
    tenant = lesson.tenant_id if lesson else content.current_tenant()
    with content.use_tenant(tenant):               # the session pins its tenant's content version
        ex = content.exercises()["exercises"].get(exercise_id)
        rec = resolve(RECORDINGS, ex["recording"]) if ex else None
        if not rec:
            raise HTTPException(404, "exercise or recording not available")
        s = Session(exercise_id, rec, log_path=LOG, replay_speed=SPEED, token=new_token(), tenant_id=tenant,
                    label=label.strip()[:30] or "עמדה", lesson_id=lesson.id if lesson else None, tutor=TUTOR)
    if lesson:
        s.hint_quota, s.allow_ask, s.pace_limit = lesson.hint_quota, lesson.allow_ask, lesson.pace_limit
        s.hint_policy = lesson.deduction           # round 2, 3.3: a hint counts once, in the total or in the aspect
        s.share = lesson.share
        from .wellbeing import briefing
        s.require_safety_ack = bool(getattr(lesson, "safety_briefing", True) and briefing(brains.station_type_of(s.ex)))
        s.require_station_check = bool(getattr(lesson, "station_check", False) and s.check_items())
        s.members = list(members or [])
    s.require_comprehension = True
    s.simple = bool(lesson and getattr(lesson, 'simple_view', False))
    s.level = getattr(lesson, "level", "") if lesson else ""
    SESSIONS[s.id] = s
    STORE.save_session(s)
    if lesson:
        lesson.session_ids.append(s.id)
        STORE.save_lesson(lesson)
    return s


@app.post("/api/sessions")
def create_session(body: NewSession, request: Request):
    """Practice without a lesson: only in demo mode or for a logged-in teacher (QA finding F-07)."""
    if not (AUTH.demo or AUTH.user_from_cookie(request.cookies.get(COOKIE))):
        raise HTTPException(403, "practice without a lesson needs a teacher login")
    ip = client_ip(request)
    if ANON_SESSIONS.blocked(ip):
        raise HTTPException(429, "too many practice sessions")
    ANON_SESSIONS.hit(ip)
    from .flow import is_inquiry
    if is_inquiry(body.exercise_id):
        f = _new_flow(body.exercise_id, body.label)
        return _set_flow_cookie(JSONResponse(f.student_view()), f)
    s = _new_session(body.exercise_id, body.label)
    return _set_group_cookie(JSONResponse(s.student_view()), s)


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
                                  "stage": PHASES[existing.phase()]})
    if existing:
        with session_lock(existing.id):
            existing.token = new_token()                    # this tablet takes the group over; the old one is released
            existing.members = list(dict.fromkeys(existing.members + members))
            existing.moved_at = existing.clock()            # round 2, 4.7: the teacher sees it
            existing._log("student.resumed")
            STORE.save_session(existing)
        return _set_group_cookie(JSONResponse(existing.student_view()), existing)
    from .flow import is_inquiry
    if is_inquiry(lesson.exercise_id):
        f = _new_flow(lesson.exercise_id, body.label, lesson, members)
        return _set_flow_cookie(JSONResponse(f.student_view()), f)
    s = _new_session(lesson.exercise_id, body.label, lesson, members)
    return _set_group_cookie(JSONResponse(s.student_view()), s)


# ---------------------------------------------------------------- inquiry flows (docs/21, docs/23 stage 4)

def _flow(fid: str):
    f = FLOWS.get(fid)
    if f is None:
        raise HTTPException(404, "session not found")
    return f


@app.get("/api/flows/{fid}")
def flow_view(fid: str, since: float = -1.0):
    return _flow(fid).student_view(since)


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
                                            "trigger": e.trigger}, "view": f.student_view()}, status_code=409)
        STORE.save_session(f)
    return f.student_view()


def _same_name(a: str, b: str) -> bool:
    import re
    norm = lambda x: re.sub(r"\s+", "", x or "").lower()
    return bool(norm(a)) and norm(a) not in ("עמדה",) and norm(a) == norm(b)       # the default name is not an identity


def _existing_group(lesson: Lesson, label: str, members: list[str]):
    for sid in lesson.session_ids:
        s = SESSIONS.get(sid)
        # Only the name counts: one student in two groups is allowed (QA P-06) and flagged to the teacher.
        if s and not s.merged_into and _same_name(s.label, label):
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


def _live(lesson: Lesson, sessions: dict) -> dict:
    """Live lesson view plus the names of each group's students (from the class roster)."""
    out = teacher.live(lesson, sessions)
    from .flow import teacher as flow_teacher
    flows = [FLOWS[i] for i in lesson.session_ids if i in FLOWS]
    if out["lesson"].get("kind") == "inquiry":
        out["steps"] = flow_teacher.phase_titles(lesson.exercise_id)
    if flows:                                  # inquiry groups (docs/23, stage 8): their own cards, same screen
        fc = [flow_teacher.card(f, len(out["cards"]) + i + 1) for i, f in enumerate(flows)]
        out["cards"] += fc
        out["working"] += sum(1 for f in flows if not f.rec["ended"])
        out["alerts"] = sorted(out["alerts"] + [dict(a, station=c["label"], session=c["id"]) for c in fc for a in c["alerts"]],
                               key=lambda a: teacher.URGENCY.get(a["kind"], 2))
        out["attention"] += [c["id"] for c in sorted(fc, key=lambda c: (c["urgency"], c["index"])) if c["urgency"] <= 1]
        # docs/23, stage 10: the inquiry groups' misconceptions in the lesson's summary line
        counts = {m["id"]: m["count"] for m in out["misconceptions"]}
        for f in flows:
            for m in flow_teacher.misconceptions(f):
                counts[m] = counts.get(m, 0) + 1
        out["misconceptions"] = sorted(({"id": m, "label": teacher.MISCONCEPTIONS.get(m, m), "count": n}
                                        for m, n in counts.items()), key=lambda x: -x["count"])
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


def _detail(s: Session) -> dict:
    out = teacher.detail(s)
    lesson = LESSONS.get(s.lesson_id) if s.lesson_id else None
    out["members"] = s.members
    from .grading import total as _total
    final = s.teacher_scores or [x if x is not None else 0 for x in teacher.rubric(s)]
    out["total"] = _total(final, s, lesson.deduction if lesson else "none")
    out["other_groups"] = [{"id": o.id, "label": o.label} for o in (SESSIONS.get(i) for i in (lesson.session_ids if lesson else []))
                           if o and o.id != s.id and not o.merged_into]
    out["roster"] = [{"id": x["id"], "name": x["name"]}
                     for x in ROSTER.students(lesson.owner, lesson.class_name, active_only=True)] if lesson else []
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
    taken = {m for sid in lesson.session_ids if sid in SESSIONS for m in SESSIONS[sid].members}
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


def _teacher_session(sid: str, user: str) -> Session:
    s = _session(sid)
    lesson = LESSONS.get(s.lesson_id) if s.lesson_id else None
    if (lesson and not _owns(user, lesson)) or s.tenant_id != _tenant(user):
        raise HTTPException(404, "session not found")
    return s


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
    from .flow import is_inquiry
    if body.exercise_id not in content.exercises()["exercises"] and not is_inquiry(body.exercise_id):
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
    return _live(lesson, SESSIONS)


@app.get("/api/teacher/modules")
def teacher_modules(exercise_id: str = "", level: str = "", user: str = Depends(require_teacher)):
    """The prep screen's modules (docs/21 section 15), with their defaults for this exercise and level."""
    from . import modules
    return {"groups": modules.groups(), "modules": modules.options(exercise_id, level)}


@app.get("/api/teacher/exercises")
def teacher_exercises(user: str = Depends(require_teacher)):
    """The lesson wizard's library. A recording exercise that has a skeleton version (docs/23, stage 10:
    `replaces`) is listed only as that version, so new lessons run on the skeleton; the old one stays for
    lessons already given and for older clients."""
    from .flow import replacements
    exs = content.exercises()["exercises"]
    replaced = replacements()
    return [{"id": k, "number": exercise_number(k), "title": v["title"], "subtitle": v["subtitle"],
             "status": v["status"], "available": resolve(RECORDINGS, v["recording"]) is not None,
             "goal": v["goal"], **{f"meta_{m}": (v.get("meta") or {}).get(m, "") for m in ("minutes", "grades", "prior")},
             "levels_ok": brains.levels_for_cards(v.get("cards", []))}
            for k, v in exs.items() if k not in replaced] + _inquiry_exercises()


def _inquiry_exercises() -> list[dict]:
    """Exercises of the flow skeleton (docs/21), listed with the recording exercises in the lesson wizard."""
    from .flow import archetype, exercises as flow_exercises
    out = []
    old_exs = content.exercises()["exercises"]
    for k, x in flow_exercises().items():
        a = archetype(x["archetype"])
        old = old_exs.get(x.get("replaces") or "") or {}       # the recording exercise it replaces: its facts
        meta = old.get("meta") or {}
        out.append({"id": k, "number": x["title"].split("·")[0].strip(), "title": x["title"], "subtitle": a["title"],
                    "status": x.get("status", "draft"), "available": True, "goal": (x.get("texts") or {}).get("task", ""),
                    "meta_minutes": meta.get("minutes", 55), "meta_grades": meta.get("grades", ""), "meta_prior": meta.get("prior", ""),
                    "levels_ok": brains.levels_for_cards(old["cards"]) if old.get("cards") else brains.level_ids(),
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
    return [{"id": l.id, "code": l.code, "exercise_id": l.exercise_id, "number": exercise_number(l.exercise_id),
             "title": content.exercises()["exercises"].get(l.exercise_id, {}).get("title", l.exercise_id),
             "joined": len(l.session_ids), "stations": l.stations, "class_name": l.class_name, "date": l.date,
             "planned": l.planned, "closed": l.closed, "has_note": bool(l.handoff_note), **brains.level_tag(l.level),
             **_attention(l)}
            for l in LESSONS.values() if _owns(user, l)]


def _attention(lesson: Lesson) -> dict:
    """Groups that need the teacher now, for the live-lesson badge in the header (UI plan, item 10)."""
    if lesson.closed or lesson.planned:
        return {"attention": 0, "safety": 0}
    pairs = [teacher.attention(SESSIONS[i]) for i in lesson.session_ids if i in SESSIONS]
    return {"attention": sum(a for a, _ in pairs), "safety": sum(b for _, b in pairs)}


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


@app.post("/api/teacher/sessions/{sid}/members")
def set_members(sid: str, body: Members, user: str = Depends(require_teacher)):
    s = _teacher_session(sid, user)
    lesson = LESSONS.get(s.lesson_id) if s.lesson_id else None
    if not lesson:
        raise HTTPException(409, "not part of a lesson")
    with session_lock(sid):
        s.members = _valid_members(lesson, body.members)
        s._log("teacher.members", members=s.members)
        STORE.save_session(s)
    return {"members": s.members}


def _class_lessons(user: str) -> list[Lesson]:
    return [l for l in LESSONS.values() if _owns(user, l)]


@app.get("/api/teacher/students")
def students_overview(class_name: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    return students.overview(_class_lessons(user), SESSIONS, class_name,
                             ROSTER.students(_roster_owner(user), class_name), flows=FLOWS)


@app.get("/api/teacher/students/{student_id}")
def student_detail(student_id: str, class_name: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    d = students.detail(_class_lessons(user), SESSIONS, class_name,
                        ROSTER.students(_roster_owner(user), class_name), student_id, flows=FLOWS)
    if not d:
        raise HTTPException(404, "student not found")
    return d


class ContentEdit(BaseModel):
    changes: dict
    version: str | None = None          # QA F-08: the version the editor was opened on


def _who(user: str) -> str:
    return {"demo": "מצב הדגמה", "script": "סקריפט"}.get(user) or AUTH.name(user)


def _is_substitute(user: str) -> bool:
    return user not in (DEMO_USER, "script") and AUTH.role(user) == "substitute"


def _not_substitute(user: str):
    """A substitute runs lessons; editing content, rosters and long-term reports are for teachers (plan A7)."""
    if user not in (DEMO_USER, "script") and AUTH.role(user) == "substitute":
        raise HTTPException(403, "this is not available for a substitute teacher")


def _can_approve(user: str) -> bool:
    return user in (DEMO_USER, "script") or AUTH.can_approve(user)


@app.get("/api/teacher/content")
def content_list(user: str = Depends(require_teacher)):
    exs = content.exercises()["exercises"]
    layer = content.overrides()
    return [{"id": k, "number": exercise_number(k), "title": v["title"], "subtitle": v["subtitle"],
             "status": v["status"], "errors": len(editor.validate(k)),
             "edited": k in layer.get("exercises", {}) or k in layer.get("answer_key", {})} for k, v in exs.items()]


class Review(BaseModel):
    on: bool


@app.get("/api/teacher/content-review")
def content_review_get(user: str = Depends(require_teacher)):
    return {"review": editor.review_on(), "can_set": user in (DEMO_USER, "script") or AUTH.role(user) == "content_admin"}


@app.post("/api/teacher/content-review")
def content_review(body: Review, user: str = Depends(require_teacher)):
    """Round 2, 6.3: the coordinator turns two-step approval on or off for the school."""
    _coordinator(user)
    editor.set_review(body.on)
    return {"review": editor.review_on()}


@app.get("/api/teacher/content/export.yaml")
def content_export(user: str = Depends(require_teacher)):
    return Response(editor.export_yaml(), media_type="text/yaml; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="content-changes.yaml"'})


@app.get("/api/teacher/content/{eid}")
def content_get(eid: str, user: str = Depends(require_teacher)):
    try:
        return editor.current(eid)
    except editor.EditError as e:
        raise HTTPException(404, str(e))


@app.put("/api/teacher/content/{eid}")
def content_save(eid: str, body: ContentEdit, user: str = Depends(require_teacher)):
    _not_substitute(user)
    try:
        res = editor.save(eid, body.changes, _who(user), body.version, direct=_can_approve(user))
    except editor.Conflict:
        raise HTTPException(409, "התרגיל נשמר בינתיים על ידי מורה אחר. טענו מחדש כדי לראות את הנוסח החדש, ואז ערכו שוב.")
    except editor.EditError as e:
        raise HTTPException(422, str(e))
    return dict(res, exercise=editor.current(eid))


@app.post("/api/teacher/content/{eid}/{action}")
def content_action(eid: str, action: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    try:
        if action in ("approve", "revert") and not _can_approve(user):
            raise HTTPException(403, "only the tenant's content approver can do this")
        if action == "approve":
            return editor.approve(eid, _who(user))
        if action == "revert":
            return editor.revert(eid, _who(user))
    except editor.EditError as e:
        raise HTTPException(409, str(e))
    raise HTTPException(404, "unknown action")


# ---------- exercise generator (architecture doc: "מחולל התרגילים") ----------
def _proposal_view(p: dict) -> dict:
    ex = p["exercise"]
    return {"id": p["id"], "label": p["label"], "ok": p["ok"], "provider": p["provider"], "created": p["created"],
            "checks": p["checks"], "title": ex["title"], "subtitle": ex["subtitle"],
            "student": {"goal": ex["goal"], "check": ex["check"], "predict": ex["predict"]["prompt"],
                        "observe": ex["observe_prompt"], "hints": ex["hints"], "recheck": ex["recheck_prompt"],
                        "exit": ex["exit_question"]},
            "structure": {"stop_s": ex["stop_s"], "windows": ex["windows"],
                          "initial": [content.channel_index()[c]["name"] for c in ex["initial_channels"]],
                          "hypotheses": [content.exercises()["hypotheses"][h] for h in ex["hypothesis_options"]]},
            "teacher": {"cause": content.exercises()["hypotheses"][p["key"]["cause"]], "conclusion": p["key"]["conclusion"],
                        "evidence": [e["label"] for e in p["key"]["evidence"]]}}


@app.get("/api/teacher/generator")
def generator_home(user: str = Depends(require_teacher)):
    return {"labels": authoring.label_rows(), "provider": TUTOR.gw.provider_name, "provider_label": TUTOR.gw.provider_label,
            "proposals": [_proposal_view(p) for p in sorted(authoring.proposals().values(), key=lambda x: x["created"], reverse=True)]}


@app.post("/api/teacher/generator/proposals/{pid}/add")
def generator_add(pid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    try:
        eid = authoring.add_to_library(pid, _who(user))
    except authoring.AuthoringError as e:
        raise HTTPException(409, str(e))
    return {"exercise_id": eid}


@app.delete("/api/teacher/generator/proposals/{pid}")
def generator2_drop(pid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    authoring.drop_proposal(pid)
    return {"ok": True}


@app.post("/api/teacher/generator/{rid}")
def generator_run(rid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    """Label -> structure (code) -> texts (AI gateway) -> validators -> proposal."""
    try:
        p = authoring.generate(rid, RECORDINGS, TUTOR.gw)
    except authoring.AuthoringError as e:
        raise HTTPException(404, str(e))
    except llm.LLMError as e:
        raise HTTPException(503, f"AI unavailable: {e}")
    authoring.save_proposal(p)
    return _proposal_view(p)


@app.post("/api/teacher/demo-class")
def demo_class(user: str = Depends(require_teacher)):
    """Round 3 (docs/18): a new teacher creates the demo class from a button, not a terminal command.
    Running it again replaces the earlier demo class of this teacher."""
    _not_substitute(user)
    from . import demo
    for lid, l in list(LESSONS.items()):
        if l.class_name == demo.CLASS and l.owner == user:
            for sid in l.session_ids:
                SESSIONS.pop(sid, None)
                FLOWS.pop(sid, None)
            LESSONS.pop(lid, None)
            STORE.delete_lesson(lid, l.session_ids)
    rec = resolve(RECORDINGS, content.exercises()["exercises"]["EX-01"]["recording"])
    built = demo.build(_roster_owner(user), rec, ROSTER, recordings=RECORDINGS)
    from .flow import FlowSession
    for lesson, sessions in built:
        lesson.owner = user
        for s in sessions:
            if isinstance(s, FlowSession):              # docs/23, stage 10: the demo's inquiry lessons
                s.tutor, s.token, s.tenant_id = TUTOR, new_token(), lesson.tenant_id
                FLOWS[s.id] = s
            else:
                SESSIONS[s.id] = s
            STORE.save_session(s)
        LESSONS[lesson.id] = lesson
        STORE.save_lesson(lesson)
    return {"class_name": demo.CLASS, "students": len(demo.NAMES), "lessons": len(built),
            "inquiry_lessons": len(demo.INQ_PLANS)}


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
    return classview.build([l for l in LESSONS.values() if _owns(user, l)], SESSIONS, name, days, year=year, names=names or None,
                           flows=FLOWS)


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
    return classview.trend([l for l in LESSONS.values() if l.tenant_id == tenant], SESSIONS, year,
                           teacher_name=lambda o: users.get(o, {}).get("name") or o or "הדגמה", flows=FLOWS)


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
    return {"kind": "inquiry", "id": exercise_id, "number": f.ex["title"].split("·")[0].strip(), "title": f.ex["title"],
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
    data = content.exercises()
    ex = data["exercises"].get(exercise_id)
    if not ex:
        from .flow import is_inquiry
        if is_inquiry(exercise_id):
            return _inquiry_preview(exercise_id)
        raise HTTPException(404, "exercise not found")
    key = content.answer_key()[exercise_id]
    rec = resolve(RECORDINGS, ex["recording"])
    cards = data["knowledge_cards"]
    chan = {c["key"]: c["name"] for g in content.channels()["groups"] for c in g["channels"]}
    return {
        "id": exercise_id, "number": exercise_number(exercise_id), "title": ex["title"], "subtitle": ex["subtitle"],
        "status": ex["status"],
        "student": {
            "goal": ex["goal"],
            "cards": [cards[c]["title"] for c in ex["cards"]],
            "check": ex["check"]["question"],
            "predict": ex["predict"]["prompt"],
            "observe": ex["observe_prompt"],
            "stop_s": ex["stop_s"],
            "hypotheses": [data["hypotheses"][h] for h in ex["hypothesis_options"]],
            "channels": [chan.get(c, c) for c in ex["initial_channels"] + ex["openable_channels"]],
            "hints": ex["hints"],
            "recheck": ex.get("recheck_prompt"),
            "exit": ex["exit_question"],
        },
        "key": {
            "check_answer": ex["check"]["choices"][key["check_answer"]],
            "cause": data["hypotheses"].get(key["cause"], key["cause"]),
            "evidence": [e["label"] for e in key["evidence"]],
            "conclusion": key["conclusion"],
        },
        "timeline": {
            "duration": len(rec.samples) if rec else 0, "stop_s": ex["stop_s"], "windows": ex.get("windows", {}),
            "runs": len(ex["recording"].split("+")),
        },
        "setup": dict(setup.teacher_setup(exercise_id, rec), mode="recording",
                      note="במצב הקלטה התלמידים לא מפעילים את העמדה: הנתונים מנוגנים מהקלטה. "
                           "ההגדרות כאן הן מצב ההתחלה שצריך לכוון בעמדה פיזית כדי לשחזר את התרגיל."),
    }


@app.get("/api/teacher/prep/{exercise_id}/sheet")
def prep_sheet(exercise_id: str, level: str = "", user: str = Depends(require_teacher)):
    """A page to print before the lesson (plan A8, U9)."""
    from . import prepsheet
    ex = content.exercises()["exercises"].get(exercise_id)
    if not ex:
        from .flow import is_inquiry
        if is_inquiry(exercise_id):                            # docs/23, stage 10: inquiry exercises print too
            return Response(prepsheet.inquiry_html(_inquiry_preview(exercise_id), level), media_type="text/html; charset=utf-8")
        raise HTTPException(404, "exercise not found")
    return Response(prepsheet.html(exercise_id, resolve(RECORDINGS, ex["recording"]), level), media_type="text/html; charset=utf-8")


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
    return _live(lesson, SESSIONS)


@app.post("/api/teacher/lessons/{lid}/note")
def lesson_note(lid: str, body: Note, user: str = Depends(require_teacher)):
    """A note for the regular teacher, any time during the lesson or after it (plan U9, round 2 4.1)."""
    lesson = _lesson(lid, user)
    lesson.handoff_note = body.text.strip()[:600]
    lesson.handoff_by = user
    STORE.save_lesson(lesson)
    return _live(lesson, SESSIONS)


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
        s = FLOWS.get(sid) or SESSIONS.get(sid)
        if not s:
            continue
        with session_lock(sid):
            s.level = body.level
            extra = {"origin": "teacher"} if sid in FLOWS else {}
            s._log("teacher.level", by="teacher", teacher=user, **extra, **{"from": old, "to": body.level})
            STORE.save_session(s)
    return _live(lesson, SESSIONS)


@app.get("/api/teacher/lessons/{lid}")
def lesson_live(lid: str, user: str = Depends(require_teacher)):
    _expire_lessons()
    return _live(_lesson(lid, user), SESSIONS)


class Pace(BaseModel):
    step: int


@app.post("/api/teacher/lessons/{lid}/pace")
def lesson_pace(lid: str, body: Pace, user: str = Depends(require_teacher)):
    """Hold the class at a step for a discussion (-1 = free pace). Groups already past it keep going."""
    lesson = _lesson(lid, user)
    if not -1 <= body.step < len(STEPS):
        raise HTTPException(422, "step out of range")
    lesson.pace_limit = body.step
    STORE.save_lesson(lesson)
    for sid in lesson.session_ids:
        if sid in SESSIONS:
            with session_lock(sid):
                SESSIONS[sid].pace_limit = body.step
                SESSIONS[sid]._log("teacher.pace", step=body.step)
                STORE.save_session(SESSIONS[sid])
    return _live(lesson, SESSIONS)


class Snapshot(BaseModel):
    session_id: str
    text: str
    attempt: int | None = None        # which reason (round 2, 4.6): its own hypothesis and readings


@app.post("/api/teacher/lessons/{lid}/snapshots")
def add_snapshot(lid: str, body: Snapshot, user: str = Depends(require_teacher)):
    """A group's reasoning picked for the class discussion. Shown on the projector without the group's name."""
    lesson = _lesson(lid, user)
    if body.session_id not in lesson.session_ids or not body.text.strip():
        raise HTTPException(422, "unknown group or empty text")
    if body.session_id in FLOWS and not any(x["session_id"] == body.session_id and x["text"] == body.text for x in lesson.snapshots):
        # an inquiry group (docs/23, stage 10): its leading explanation and last measurements, never its name
        from .flow import teacher as flow_teacher
        disc = flow_teacher.discussion(FLOWS[body.session_id])
        lesson.snapshots.append({"id": new_token()[:10], "session_id": body.session_id, "attempt": None,
                                 "text": body.text.strip()[:300],
                                 # the explanation itself on the projector is not repeated as its label
                                 "hypothesis": "" if body.text.strip() == disc["hypothesis"] else disc["hypothesis"],
                                 "readings": disc["readings"]})
        lesson.snapshots = lesson.snapshots[-12:]
        STORE.save_lesson(lesson)
    elif not any(x["session_id"] == body.session_id and x["text"] == body.text and x.get("attempt") == body.attempt
                 for x in lesson.snapshots):
        s = SESSIONS.get(body.session_id)
        atts = s.attempts if s else []
        # Round 2, 4.6: the snapshot shows the hypothesis and the readings of that reason, as they were then.
        a = atts[body.attempt] if body.attempt is not None and 0 <= body.attempt < len(atts) else \
            next((x for x in reversed(atts) if x.get("text") == body.text.strip()), None)
        hyp_code = (a or {}).get("hypothesis") or (s.hypothesis if s else None)
        hyp = content.exercises()["hypotheses"].get(hyp_code, "") if hyp_code else ""
        cited = set((a or {}).get("cited", []))
        used = [r for r in (s.readings if s else []) if not cited or r["id"] in cited][:6]
        # plan U12: the graph's evidence and the reasoning side by side, never the group's name
        lesson.snapshots.append({"id": new_token()[:10], "session_id": body.session_id, "attempt": body.attempt,
                                 "text": body.text.strip()[:300],
                                 "hypothesis": hyp, "readings": [{"name": r["name"], "t": r["t"], "value": r["value"], "unit": r["unit"]} for r in used]})
        lesson.snapshots = lesson.snapshots[-12:]
        STORE.save_lesson(lesson)
    return _live(lesson, SESSIONS)


@app.delete("/api/teacher/lessons/{lid}/snapshots/{snap_id}")
def remove_snapshot(lid: str, snap_id: str, user: str = Depends(require_teacher)):
    lesson = _lesson(lid, user)
    lesson.snapshots = [x for x in lesson.snapshots if x["id"] != snap_id]
    STORE.save_lesson(lesson)
    return _live(lesson, SESSIONS)


@app.post("/api/teacher/lessons/{lid}/confirm_all")
def lesson_confirm_all(lid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)                         # round 2, 4.1: grades are the regular teacher's
    lesson = _lesson(lid, user)
    res = {"confirmed": [], "review": []}
    for sid in lesson.session_ids:
        s = SESSIONS.get(sid)
        if not s:
            continue
        with session_lock(sid):
            was = s.teacher_scores
            item = teacher.confirm_suggested(s)
            if item:
                res["review"].append(item)
            elif was is None and s.teacher_scores is not None:
                res["confirmed"].append(sid)
                STORE.save_session(s)
    return dict(_live(lesson, SESSIONS), confirm_result=res)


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
    for sid in lesson.session_ids:
        if sid in SESSIONS:
            SESSIONS[sid].share = body.share
            STORE.save_session(SESSIONS[sid])
    STORE.save_lesson(lesson)
    return _live(lesson, SESSIONS)


class Rename(BaseModel):
    label: str


@app.post("/api/teacher/sessions/{sid}/rename")
def rename_group(sid: str, body: Rename, user: str = Depends(require_teacher)):
    """Round 2, 4.4: the teacher fixes a group's name (a rude or a duplicate one)."""
    s = _teacher_session(sid, user)
    label = body.label.strip()[:30]
    from .wellbeing import scan
    if not label or scan(label) == "offensive":
        raise HTTPException(422, "choose another name")
    with session_lock(sid):
        s._log("teacher.renamed", old=s.label, new=label)
        s.label = label
        STORE.save_session(s)
    return _detail(s)


@app.post("/api/teacher/sessions/{sid}/merge")
def merge_groups(sid: str, body: Merge, user: str = Depends(require_teacher)):
    """Plan A3: two groups that are really one. The students and the readings stay with `into`; this group
    leaves the lesson's list (its record is kept, marked as merged)."""
    a, b = _teacher_session(sid, user), _teacher_session(body.into, user)
    if a.id == b.id or a.lesson_id != b.lesson_id or not a.lesson_id:
        raise HTTPException(409, "groups must be two groups of the same lesson")
    lesson = LESSONS[a.lesson_id]
    with session_lock(a.id), session_lock(b.id):
        b.members = list(dict.fromkeys(b.members + a.members))
        a.merged_into = b.id
        a.merged_label = b.label
        a._log("teacher.merged", into=b.id)
        b._log("teacher.merged_from", source=a.id, label=a.label)
        lesson.session_ids = [x for x in lesson.session_ids if x != a.id]
        STORE.save_session(a); STORE.save_session(b); STORE.save_lesson(lesson)
    return _live(lesson, SESSIONS)


@app.post("/api/teacher/lessons/{lid}/{action}")
def lesson_action(lid: str, action: str, user: str = Depends(require_teacher)):
    lesson = _lesson(lid, user)
    if action not in ("pause", "resume", "close", "open", "warn5", "close_all"):
        raise HTTPException(404, "unknown action")
    if action == "open":
        if lesson.planned:
            lesson.planned, lesson.started = False, lesson.clock()
            STORE.save_lesson(lesson)
        return _live(lesson, SESSIONS)
    from .flow import teacher as flow_teacher
    for sid in lesson.session_ids:
        if sid in FLOWS:                         # inquiry groups (docs/23, stage 8)
            f = FLOWS[sid]
            with session_lock(sid):
                if action in ("pause", "resume") and not f.rec["ended"]:
                    flow_teacher.act(f, action, {}, by=user)
                elif action == "warn5" and not f.rec["ended"]:
                    flow_teacher.act(f, "message", {"text": "נשארו 5 דקות לסוף השיעור. סיימו את השלב שאתם בו."}, by=user)
                elif action == "close_all" and not f.rec["ended"]:
                    f.rec["paused"] = True
                    f.sync_clock()
                STORE.save_session(f)
            continue
        if sid not in SESSIONS:
            continue
        with session_lock(sid):
            if action == "pause":
                SESSIONS[sid].pause()
            elif action == "resume":
                SESSIONS[sid].resume()
            elif action == "warn5" and SESSIONS[sid].state != "CLOSED":      # round 2, 4.3
                SESSIONS[sid].send_message("נשארו 5 דקות לסוף השיעור. סיימו את השלב שאתם בו.")
            elif action == "close_all":
                SESSIONS[sid].lesson_closed = True
                SESSIONS[sid].stopped = SESSIONS[sid].state != "CLOSED"
            elif action == "close":
                SESSIONS[sid].lesson_closed = True
            STORE.save_session(SESSIONS[sid])
    if action == "warn5":
        lesson.warned_at = lesson.clock()
        STORE.save_lesson(lesson)
    if action in ("close", "close_all") and not lesson.closed:
        _close(lesson)
    return _live(lesson, SESSIONS)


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
    flows = [FLOWS[i] for i in lesson.session_ids if i in FLOWS]
    if flows:                                  # an inquiry lesson: abilities instead of the old rubric
        import csv as _csv
        import io as _io
        from .flow import teacher as flow_teacher
        from .security import csv_safe
        buf = _io.StringIO()
        w = _csv.writer(buf)
        for row in flow_teacher.csv_rows(flows, by, _names(lesson), lesson, active or None):
            w.writerow([csv_safe(x) for x in row])
        body = "\ufeff" + buf.getvalue()
    else:
        body = teacher.export_csv(lesson, SESSIONS, by, _names(lesson), active)
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="lesson-{lesson.code}-grades-{by}.csv"'})


@app.post("/api/teacher/sessions/{sid}/scores")
def confirm(sid: str, body: Scores, user: str = Depends(require_teacher)):
    _not_substitute(user)
    s = _teacher_session(sid, user)
    with session_lock(sid):
        try:
            teacher.confirm_scores(s, body.scores, body.note)
        except teacher.ScoreError as e:
            raise HTTPException(409, {"code": "SCORE_REFUSED", "detail": str(e)})
        except ValueError as e:
            raise HTTPException(422, str(e))
        STORE.save_session(s)
    return _detail(s)


class NoteBody(BaseModel):
    note: str = ""


@app.post("/api/teacher/sessions/{sid}/note")
def session_note(sid: str, body: NoteBody, user: str = Depends(require_teacher)):
    _not_substitute(user)
    s = _teacher_session(sid, user)
    with session_lock(sid):
        try:
            teacher.set_note(s, body.note)
        except teacher.ScoreError as e:
            raise HTTPException(409, {"code": "SCORE_REFUSED", "detail": str(e)})
        STORE.save_session(s)
    return _detail(s)


@app.post("/api/teacher/sessions/{sid}/lock")
def lock_grade(sid: str, body: Locked, user: str = Depends(require_teacher)):
    _not_substitute(user)
    s = _teacher_session(sid, user)
    with session_lock(sid):
        try:
            teacher.set_lock(s, body.locked)
        except teacher.ScoreError as e:
            raise HTTPException(409, {"code": "CONFIRM_FIRST", "detail": str(e)})
        STORE.save_session(s)
    return _detail(s)


@app.get("/api/teacher/sessions/{sid}")
def session_detail(sid: str, user: str = Depends(require_teacher)):
    d = _detail(_teacher_session(sid, user))
    if _is_substitute(user):                     # round 2, 4.1: no answer key and no grade tools for a substitute
        d["expected"] = None
        d["substitute"] = True
    return d


@app.post("/api/teacher/sessions/{sid}/{action}")
def session_action(sid: str, action: str, body: Text | None = None, user: str = Depends(require_teacher)):
    if sid in FLOWS:                            # an inquiry group: the same buttons, the flow's own actions
        flow_name = {"hold_release": "problem_done", "release": None, "simple": None, "offtopic_done": "concern_done"}.get(action, action)
        if flow_name is None:
            raise HTTPException(409, {"code": "FLOW_REFUSED", "detail": "הפעולה הזו עוד לא קיימת בניסוי חקר"})
        if body and body.expect and body.expect != FLOWS[sid].label:
            raise HTTPException(409, f"הכרטיס השתנה: הפעולה לא נשלחה ל{FLOWS[sid].label}. נסו שוב מהכרטיס של {body.expect}.")
        return teacher_flow_act(sid, flow_name, FlowTeacherAct(text=body.text if body else ""), user)
    s = _teacher_session(sid, user)
    if action not in ("pause", "resume", "hint", "message", "release", "hand_done", "concern_done", "hold_release", "simple", "offtopic_done"):
        raise HTTPException(404, "unknown action")
    if action == "release":                     # the group moves to another tablet: next device claims it
        with session_lock(sid):
            s.token = ""
            s._log("teacher.released_device")
            STORE.save_session(s)
        return _detail(s)
    if body and body.expect and body.expect != s.label:
        raise HTTPException(409, f"הכרטיס השתנה: הפעולה לא נשלחה ל{s.label}. נסו שוב מהכרטיס של {body.expect}.")
    with session_lock(sid):
        try:
            if action == "pause":
                s.pause()
            elif action == "resume":
                s.resume()
            elif action == "hint":
                s.teacher_hint(body.text if body else "")
            elif action == "hand_done":
                s.hand_done()
            elif action == "concern_done":
                s.concern_done()
            elif action == "offtopic_done":                # round 2: "off topic" alerts can be cleared too
                s.offtopic_seen = len(s.asks)
            elif action == "hold_release":
                s.release_hold()
            elif action == "simple":                      # plan U3: the teacher switches a group's display
                s.simple = not s.simple
                s._log("teacher.simple", on=s.simple)
            else:
                s.send_message(body.text if body else "")
        except GuardError as e:
            raise HTTPException(409, {"code": "STATE_GUARD_FAILED", "detail": str(e)})
        STORE.save_session(s)
    return _detail(s)


@app.get("/api/sessions/{sid}")
def get_session(sid: str):
    return _session(sid).student_view()


class UiState(BaseModel):
    key: str
    value: dict | list | str | int | bool | None = None


@app.post("/api/sessions/{sid}/ui")
def save_ui(sid: str, body: UiState):
    s = _session(sid)
    with session_lock(sid):
        try:
            s.save_ui(body.key, body.value)
        except GuardError as e:
            raise HTTPException(422, str(e))
        STORE.save_session(s)
    return {"ok": True}


@app.post("/api/sessions/{sid}/back")
def back(sid: str):
    return _run(sid, lambda s: s.back_to_evidence())


@app.post("/api/sessions/{sid}/advance")
def advance(sid: str):
    return _run(sid, lambda s: s.advance())


@app.post("/api/sessions/{sid}/theory")
def theory(sid: str, body: Choice):
    return _run(sid, lambda s: s.answer_theory(body.choice))


@app.post("/api/sessions/{sid}/prediction")
def prediction(sid: str, body: Prediction):
    return _run(sid, lambda s: s.submit_prediction(body.directions, body.text, body.sketch))


@app.post("/api/sessions/{sid}/hypothesis")
def hypothesis(sid: str, body: Code):
    return _run(sid, lambda s: s.choose_hypothesis(body.code))


@app.post("/api/sessions/{sid}/channels/{key}/open")
def open_channel(sid: str, key: str, body: OpenChannel):
    return _run(sid, lambda s: s.open_channel(key, body.expectation))


@app.post("/api/sessions/{sid}/channels/{key}/close")
def close_channel(sid: str, key: str):
    return _run(sid, lambda s: s.close_channel(key))


@app.post("/api/sessions/{sid}/readings")
def add_reading(sid: str, body: ReadingIn):
    return _run(sid, lambda s: s.add_reading(body.channel, body.t))


@app.delete("/api/sessions/{sid}/readings/{rid}")
def remove_reading(sid: str, rid: str):
    return _run(sid, lambda s: s.remove_reading(rid))


@app.post("/api/sessions/{sid}/hints")
def hint(sid: str):
    return _run(sid, lambda s: s.request_hint())


@app.post("/api/sessions/{sid}/ask")
def ask(sid: str, body: Text):
    return _run(sid, lambda s: s.ask(body.text))


@app.get("/api/health")
def health():
    """For the load balancer / container HEALTHCHECK: the database answers and the content loads."""
    try:
        STORE.db.execute("SELECT 1").fetchone()
        content.exercises()
    except Exception as e:
        ops.log("health_failed", error=type(e).__name__, message=str(e)[:200])
        return JSONResponse({"ok": False}, status_code=503)
    return {"ok": True, "version": ops.version(), "uptime_s": int(time.time() - ops.STARTED),
            "sessions": len(SESSIONS), "lessons_open": sum(1 for l in LESSONS.values() if not l.closed)}


@app.get("/api/status")
def status():
    return {"llm": TUTOR.live, "llm_configured": llm.enabled(),
            "ai_provider": TUTOR.gw.provider_name, "ai_label": TUTOR.gw.provider_label, "model_phrase": llm.MODEL_PHRASE,
            "model_classify": llm.MODEL_CLASSIFY, "recordings": sorted(RECORDINGS),
            "demo": AUTH.demo, "teacher_accounts": AUTH.has_accounts}


@app.post("/api/sessions/{sid}/reason")
def reason(sid: str, body: Reason):
    return _run(sid, lambda s: s.submit_reason(body.text, body.cited))


class Hand(BaseModel):
    raised: bool


@app.post("/api/sessions/{sid}/hand")
def hand(sid: str, body: Hand):
    return _run(sid, lambda s: s.raise_hand(body.raised))


class Problem(BaseModel):
    text: str = ""
    kind: str = "danger"              # danger: stop the station | tablet: the tablet or screen | other


@app.post("/api/sessions/{sid}/contradiction/keep")
def keep_hypothesis(sid: str):
    """After the "does this fit your hypothesis?" question the group keeps it (plan L5)."""
    return _run(sid, lambda s: s.dismiss_contradiction())


@app.post("/api/sessions/{sid}/safety_ack")
def safety_ack(sid: str):
    return _run(sid, lambda s: s.acknowledge_safety())


class StationCheck(BaseModel):
    key: str
    result: str | None = None


@app.post("/api/sessions/{sid}/station_check")
def station_check(sid: str, body: StationCheck):
    """One value compared on the station's display: ok, bad (calls the teacher) or cleared."""
    return _run(sid, lambda s: s.check_station(body.key, body.result))


@app.post("/api/sessions/{sid}/problem")
def problem(sid: str, body: Problem):
    """The red "problem at the station" button (improvement plan U7)."""
    if body.kind in ("tablet", "other"):           # round 2, 3.6: not every problem is a danger
        return _run(sid, lambda s: s.raise_hand(True, reason=("הטאבלט או המסך לא עובדים" if body.kind == "tablet" else "בעיה אחרת")
                                                        + (f": {body.text.strip()[:120]}" if body.text.strip() else "")))
    return _run(sid, lambda s: s.report_problem(body.text))


class Extension(BaseModel):
    value: float


@app.post("/api/sessions/{sid}/reflection")
def reflection(sid: str):
    """Item 5: the group's personal wrap-up after the exercise. Written once, then kept."""
    return _run(sid, lambda s: s.write_reflection(_member_names(s)))


def _member_names(s: Session) -> list[str]:
    """Every roster name in the lesson's class: none of them may reach the model or the report."""
    lesson = LESSONS.get(s.lesson_id) if s.lesson_id else None
    return [x["name"] for x in ROSTER.students(lesson.owner, lesson.class_name)] if lesson else []


@app.get("/api/teacher/sessions/{sid}/assist")
def session_assist(sid: str, user: str = Depends(require_teacher)):
    """Item 3: the assessment assistant for one group. A suggestion; the teacher confirms the grade."""
    _not_substitute(user)
    s = _teacher_session(sid, user)
    lesson = LESSONS.get(s.lesson_id) if s.lesson_id else None
    return assessor.group_assessment(TUTOR.gw, s, lesson.deduction if lesson else "none", _member_names(s))


@app.get("/api/teacher/students/{student_id}/assist")
def student_assist(student_id: str, class_name: str, user: str = Depends(require_teacher)):
    """Item 3: one student over time (Students page). Names never reach the model."""
    _not_substitute(user)
    roster = ROSTER.students(_roster_owner(user), class_name)
    d = students.detail(_class_lessons(user), SESSIONS, class_name, roster, student_id, flows=FLOWS)
    if not d:
        raise HTTPException(404, "student not found")
    return assessor.student_report(TUTOR.gw, d, [x["name"] for x in roster])


@app.post("/api/sessions/{sid}/extension")
def extension_answer(sid: str, body: Extension):
    return _run(sid, lambda s: s.submit_extension(body.value))


@app.post("/api/sessions/{sid}/exit")
def exit_answer(sid: str, body: Text):
    return _run(sid, lambda s: s.submit_exit(body.text))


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
    return {"archetypes": [{"id": k, "title": a["title"], "question": a["question"]} for k, a in archetypes().items()],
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
    generator2.save(prop)
    return prop


@app.get("/api/teacher/generator2/proposals")
def generator2_list(user: str = Depends(require_teacher)):
    from . import generator2
    return generator2.proposals()


@app.post("/api/teacher/generator2/{pid}/accept")
def generator2_accept(pid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    from . import generator2
    try:
        xid = generator2.accept(pid)
    except generator2.GeneratorError as e:
        raise HTTPException(409, str(e))
    return {"exercise_id": xid}


@app.delete("/api/teacher/generator2/{pid}")
def generator2_drop(pid: str, user: str = Depends(require_teacher)):
    _not_substitute(user)
    from . import generator2
    generator2.drop(pid)
    return {"ok": True}


# ---------------------------------------------------------------- teacher side of inquiry flows (stage 4; full in stage 8)

@app.get("/api/teacher/flows/{fid}")
def teacher_flow(fid: str, user: str = Depends(require_teacher)):
    f = _flow(fid)
    if f.lesson_id and f.lesson_id in LESSONS:
        _lesson(f.lesson_id, user)                    # the teacher of that lesson only
    return f.teacher_view()


@app.get("/api/teacher/flows/{fid}/assist")
def flow_assist(fid: str, user: str = Depends(require_teacher)):
    """The assessment assistant for an inquiry group (docs/23, stage 10). A suggestion; the teacher confirms.
    Names of the class never reach the model or the report."""
    _not_substitute(user)
    f = _flow(fid)
    lesson = LESSONS.get(f.lesson_id) if f.lesson_id else None
    if lesson:
        _lesson(f.lesson_id, user)
    names = [x["name"] for x in ROSTER.students(lesson.owner, lesson.class_name)] if lesson else []
    return assessor.flow_assessment(TUTOR.gw, f, names)


class TriggerBody(BaseModel):
    event_id: str


@app.post("/api/teacher/flows/{fid}/trigger")
def teacher_flow_trigger(fid: str, body: TriggerBody, user: str = Depends(require_teacher)):
    """A scripted event the teacher starts (requirement document 3: the teacher triggers the fault)."""
    from .run import ActionError
    f = _flow(fid)
    if f.lesson_id and f.lesson_id in LESSONS:
        _lesson(f.lesson_id, user)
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


GRADE_ACTIONS = {"abilities", "confirm_suggested", "lock"}


@app.post("/api/teacher/flows/{fid}/act/{name}")
def teacher_flow_act(fid: str, name: str, body: FlowTeacherAct, user: str = Depends(require_teacher)):
    """What the teacher does with an inquiry group (docs/23, stage 8): message, stop and explain, resume,
    hint, answer a hand or a problem, approve a gate, an additional test scenario, end with missing information,
    scaffolds, abilities."""
    from .flow import teacher as flow_teacher
    from .flow.session import FlowError
    f = _flow(fid)
    if f.lesson_id and f.lesson_id in LESSONS:
        _lesson(f.lesson_id, user)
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
