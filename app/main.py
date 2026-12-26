"""Routes, rate limits and static files."""
import asyncio
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import Body, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import brain, calls, phone, ring, sarvam, store
from .hindi import parse_iso, reminder_time, window_en, window_hi

STATIC = Path(__file__).parent.parent / "static"
MAX_UPLOAD = 1_000_000
MAX_BODY = 1_200_000  # an upload and its form fields
COOKIE = "kal_me"
AUDIO_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3", "audio/wav": "wav"}
LIMITS = {"run": 3, "understand": 20, "game": 6, "speak": 60, "phone": 10, "profile": 30}  # per visitor per hour

_visits = defaultdict(deque)
_tasks = set()
_one_run = asyncio.Lock()
_queue = []
MAX_GAMES = 3  # games are slow and light, so they skip the queue, but share its rate limit
_audio_locks = defaultdict(asyncio.Lock)


@asynccontextmanager
async def lifespan(_):
    store.spent()  # opens the database, so a missing or wrong key stops the start

    async def purge_hourly():
        while True:
            store.purge()
            await asyncio.sleep(3600)

    async def ring_phones():
        while True:
            await ring.ring_due()
            await asyncio.sleep(5)
    tasks = [asyncio.create_task(purge_hourly()), asyncio.create_task(ring_phones())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="Kal", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    if store.online() and request.headers.get("x-forwarded-proto") == "http":
        return RedirectResponse(request.url.replace(scheme="https"), 308)
    size = request.headers.get("content-length", "0")
    chunked = "transfer-encoding" in request.headers and not request.url.path.startswith(("/hooks/", "/tools/"))
    response = Response(status_code=413) if chunked or not size.isdecimal() or int(size) > MAX_BODY else await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; media-src 'self' blob:; img-src 'self' blob: data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
    if store.online():
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"  # job ids are secrets
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(sarvam.SarvamError)
async def sarvam_error(_, error):
    calls.log.warning("%s", error)
    budget = isinstance(error, sarvam.BudgetReached)
    return Response('{"detail":"%s"}' % ("budget" if budget else "sarvam"), 503, media_type="application/json")


def limit(request, kind):
    # Behind a proxy, run uvicorn with FORWARDED_ALLOW_IPS set so client.host is the visitor.
    visits, now = _visits[kind, request.client.host], time.time()
    while visits and visits[0] < now - 3600:
        visits.popleft()
    if len(visits) >= LIMITS[kind]:
        raise HTTPException(429, "limit")
    visits.append(now)


def keep(work):
    task = asyncio.create_task(work)
    _tasks.add(task)  # asyncio only holds a weak reference
    task.add_done_callback(_tasks.discard)


def me(request):
    secret = request.cookies.get(COOKIE)
    return secret and store.profile_id(secret)


def owner(request):
    """Whose job this will be: nobody's without a saved profile."""
    return me(request) if store.get_profile(me(request) or "") else None


def job_or_404(job_id, request=None):
    """With a request, a job made with a profile opens only for that profile."""
    job = store.get_job(job_id)
    if not job or request and store.owner_of(job_id) not in (None, me(request)):
        raise HTTPException(404, "not found")
    return job


def public_task(task):
    now, start, end = brain.india_now(), parse_iso(task["window_start"]), parse_iso(task["window_end"])
    return {k: v for k, v in task.items() if k != "typical_price_inr"} | {
        "window_hi": start and window_hi(start, end, now), "window_en": start and window_en(start, end, now)}


async def heard(audio, text):
    """Text from a recording (never saved to disk) or from the typed fallback."""
    if audio is None:
        text = (text or "").strip()[:500]
        if not text:
            raise HTTPException(400, "empty")
        return text
    kind = (audio.content_type or "").split(";")[0]
    if kind not in AUDIO_TYPES:
        raise HTTPException(415, "audio type")
    data = await audio.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "too big")
    text = await sarvam.transcribe(data, f"note.{AUDIO_TYPES[kind]}", kind)
    if not text:
        raise HTTPException(422, "silence")
    return text[:500]


@app.post("/api/understand")
async def understand(request: Request, audio: UploadFile | None = File(None), text: str | None = Form(None),
                     job_id: str | None = Form(None)):
    """Read a voice note. With job_id, the words answer Kal's one question about an earlier note."""
    limit(request, "understand")
    earlier = job_or_404(job_id, request) if job_id else None
    if earlier and earlier.get("started"):
        raise HTTPException(409, "already started")
    said = await heard(audio, text)
    full = f"{earlier['text']}\nसवाल: {earlier['task']['missing_question_hi']}\nजवाब: {said}" if earlier else said
    task = await brain.extract_task(full, brain.india_now())
    if not task["area"] and task.get("who") != "user" and (profile := store.get_profile(me(request) or "")):
        task["area"] = profile["area"] or None
    if earlier:
        if task["job"]:
            task["missing_question_hi"] = task["missing_question_en"] = None  # only ever one question
        store.update_job(job_id, text=full, task=task)
    else:
        job_id = store.new_job({"text": said, "task": task}, owner(request))
    return {"job_id": job_id, "said": said, "task": public_task(task)}


JUDGE_VOICE = "advait_hi_character"


@app.post("/api/court")
async def court(request: Request, job_id: str = Form(), audio: UploadFile | None = File(None), text: str | None = Form(None)):
    """बहाना कोर्ट: optional, and never a joke about something painful."""
    limit(request, "understand")
    job = job_or_404(job_id, request)
    if job.get("game"):
        raise HTTPException(404, "not found")
    reason = await heard(audio, text)
    verdict = await brain.judge_excuse(reason, job["task"]["job"])
    voice = JUDGE_VOICE if verdict["kind"] == "joke" else calls.KAL_VOICE
    return {**verdict, "said": reason, "line": calls.voiced(job_id, verdict["line"], voice)}


@app.post("/api/remind")
async def remind(request: Request, audio: UploadFile | None = File(None), text: str | None = Form(None),
                 utc_offset: int = Form(330, ge=-720, le=840)):
    """Kal's words for a reminder. The browser keeps the list and the clock, unless a phone number is added below."""
    limit(request, "understand")
    said = await heard(audio, text)
    now = brain.india_now() + timedelta(minutes=utc_offset - 330)  # "7 am" is 7 am where the customer is
    when = reminder_time(said, now)
    if not when:
        return {"said": said, "when": None}
    first, every, until, hi, en = when
    if first > now + timedelta(days=7):
        raise HTTPException(422, "far")
    label, *lines = await brain.write_reminder(said)
    until = min(until or first + timedelta(days=1), first + timedelta(days=1))
    job_id = store.new_job({"text": said, "started": True, "task": {}, "lines": lines}, owner(request))  # "started": there is no chore to run
    due = time.time() + (first - now).total_seconds()
    store.add_reminder(job_id, due, every, due + (until - first).total_seconds())
    okay = {"hi": f"ठीक है, {hi} याद दिलाऊँगा।", "en": f"Got it. I'll ring you {en}."}
    return {"said": said, "when": {"hi": hi, "en": en}, "label": label, "every": every,
            "first_in": (first - now).total_seconds(), "until_in": (until - now).total_seconds(),
            "id": job_id, "can_phone": ring.ready(),
            "okay": calls.voiced(job_id, okay), "lines": [calls.voiced(job_id, line) for line in lines]}


class MyPhone(BaseModel):
    number: str = Field("", max_length=30)  # empty: the one already saved for this reminder
    lang: Literal["hi", "en"] = "en"
    now: bool = False


@app.post("/api/remind/{job_id}/phone")
async def remind_by_phone(job_id: str, body: MyPhone, request: Request):
    """The customer's own number, for this reminder only. With now, ring once straight away as a test."""
    limit(request, "phone")
    job_or_404(job_id, request)
    number = ring.clean(body.number) or store.get_number(job_id) or ""
    try:
        ring.check(number)
        if not store.set_number(job_id, number, body.lang):
            raise HTTPException(404, "not found")
        if body.now:
            await ring.dial(job_id, number, body.lang)
    except ring.Refused as e:
        raise HTTPException(403, str(e))
    return {"number": f"••••{number[-4:]}"}


@app.delete("/api/remind/{job_id}")
async def forget_reminder(job_id: str, request: Request):
    job_or_404(job_id, request)
    store.drop_reminder(job_id)
    return {"ok": True}


class Profile(BaseModel):
    name: str = Field("", max_length=40)
    number: str = Field("", max_length=30)
    area: str = Field("", max_length=60)
    lang: Literal["hi", "en"] = "en"


def remember(response, secret):
    response.set_cookie(COOKIE, secret, max_age=store.KEEP_PROFILE, httponly=True, samesite="strict", secure=store.online())


@app.get("/api/profile")
async def read_profile(request: Request, response: Response):
    profile = store.get_profile(me(request) or "")
    if profile:
        remember(response, request.cookies[COOKIE])  # another 30 days
    return {"profile": profile}


@app.put("/api/profile")
async def save_profile(body: Profile, request: Request, response: Response):
    """No password: the secret cookie in this browser is the only way in."""
    limit(request, "profile")
    number = ring.clean(body.number)
    if number and not ring.is_number(number):
        raise HTTPException(422, "bad number")
    # A cookie we do not know is never adopted, so nobody can plant one and read the profile later.
    known = store.get_profile(me(request) or "")
    secret = request.cookies[COOKIE] if known else secrets.token_urlsafe(32)
    profile = {"name": " ".join(body.name.split()), "number": number, "area": " ".join(body.area.split()), "lang": body.lang}
    store.set_profile(store.profile_id(secret), profile)
    remember(response, secret)
    return {"profile": profile}


@app.delete("/api/profile")
async def delete_profile(request: Request, response: Response):
    if me(request):
        store.forget_person(me(request))
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=store.online())
    return {"ok": True}


class Start(BaseModel):
    budget_inr: int | None = Field(None, ge=50, le=100000)
    name: str | None = Field(None, max_length=40)


@app.post("/api/jobs/{job_id}/start")
async def start(job_id: str, body: Start, request: Request):
    """The tap on "कॉल करो": permission to call, and to book within this budget and time."""
    job = job_or_404(job_id, request)
    if job.get("started") or not job["task"]["job"] or job["task"].get("who") == "user":
        raise HTTPException(409, "cannot start")
    limit(request, "run")
    if store.spent() >= sarvam.cap():
        raise sarvam.BudgetReached("cap")
    task = {**job["task"], "budget_inr": body.budget_inr, "name": " ".join((body.name or "").split()) or None}
    store.update_job(job_id, task=task, started=True)
    run = calls.Job(job_id, task)
    _queue.append(job_id)

    async def go():
        try:
            if _one_run.locked():
                run.emit("status", status="queued", ahead=len(_queue) - 1)
            async with _one_run:
                await calls.run_job(run)
        except Exception:
            calls.log.exception("run failed")
            run.emit("done", booked=None, error="sarvam", seconds=0, days_postponed=None, summary=calls.summary(run, None))
        finally:
            _queue.remove(job_id)
            calls.Job.running.pop(job_id, None)
    keep(go())
    return {"ok": True}


@app.get("/api/jobs/{job_id}")
async def read_job(job_id: str, request: Request, after: int = 0):
    job = job_or_404(job_id, request)
    if job.get("game"):
        raise HTTPException(404, "not found")
    return {"task": public_task(job["task"]), "events": store.events(job_id, after), "running": job_id in calls.Job.running}


class Answer(BaseModel):
    call: str
    move: str = Field(pattern="^(accept|haggle|next_shop)$")


@app.post("/api/jobs/{job_id}/answer")
async def answer(job_id: str, body: Answer, request: Request):
    job_or_404(job_id, request)
    run = calls.Job.running.get(job_id)
    future = run and run.waiting.get(body.call)
    if not future or future.done():
        raise HTTPException(409, "not waiting")
    future.set_result(body.move)
    return {"ok": True}


@app.get("/api/audio/{line_id}")
async def audio(line_id: str, request: Request):
    """Speech is made only when somebody listens, then cached."""
    line = store.get_line(line_id)
    if not line:
        raise HTTPException(404, "not found")
    job_or_404(line["job_id"], request)
    path = store.audio_path(line_id)
    async with _audio_locks[line_id]:
        if not path.exists():
            speech = await sarvam.speak(line["text"], line["speaker"])
            if not store.get_line(line_id):  # deleted while it was being made
                raise HTTPException(404, "not found")
            path.write_bytes(speech)
    _audio_locks.pop(line_id, None)
    return FileResponse(path, media_type="audio/mpeg")


@app.post("/api/game")
async def game(request: Request, kind: int = Body(0, embed=True, ge=0, lt=len(calls.GAME_JOBS))):
    """You be the shopkeeper: the visitor has just picked up Kal's call."""
    if sum(isinstance(j, calls.Game) for j in calls.Job.running.values()) >= MAX_GAMES:
        raise HTTPException(429, "busy")
    limit(request, "game")
    if store.spent() >= sarvam.cap():
        raise sarvam.BudgetReached("cap")
    job_id = store.new_job({"text": "", "game": True, "started": True, "task": {}})
    run = calls.Game(job_id, calls.game_budget(), kind=kind)

    async def go():
        try:
            await calls.run_game(run)
        except Exception:
            calls.log.exception("game failed")
            run.emit("done", total=None, winner="nobody", error="sarvam")
        finally:
            calls.Job.running.pop(job_id, None)
    keep(go())
    return {"job_id": job_id}


SECRETS = {"decision", "subtitle"}  # these show Kal's thinking, so they wait for the reveal


@app.get("/api/game/{job_id}")
async def read_game(job_id: str, after: int = 0):
    if not job_or_404(job_id).get("game"):
        raise HTTPException(404, "not found")
    events = store.events(job_id)
    over = any(e["type"] == "done" for e in events)
    return {"over": over, "running": job_id in calls.Job.running,
            "events": [e for e in events if e["seq"] > after and (over or e["type"] not in SECRETS)]}


@app.post("/api/game/{job_id}/speak")
async def speak(request: Request, job_id: str, audio: UploadFile | None = File(None), text: str | None = Form(None)):
    limit(request, "speak")
    run = calls.Job.running.get(job_id)
    turn = isinstance(run, calls.Game) and run.keeper.turn
    if not turn or turn.done():
        raise HTTPException(409, "not your turn")
    said = await heard(audio, text)
    if turn.done():
        raise HTTPException(409, "not your turn")
    turn.set_result(said)
    return {"said": said}


class PhoneCall(BaseModel):
    job_id: str
    number: str = Field(max_length=20)


@app.post("/api/phone/call")
async def phone_call(body: PhoneCall, x_admin_token: str = Header("")):
    """Off unless every lock in app/phone.py is open."""
    if phone.missing_locks(body.number, x_admin_token, brain.india_now()):
        raise HTTPException(403, "locked")  # before the job lookup, so a stranger learns nothing
    if not job_or_404(body.job_id)["task"].get("job"):
        raise HTTPException(409, "cannot start")
    try:
        return {"attempt_id": await phone.place_call(body.job_id, body.number, x_admin_token)}
    except phone.Locked as e:
        raise HTTPException(403, str(e))


@app.post("/hooks/call/{secret}")
async def call_hook(secret: str, body: dict):
    if not phone.token_ok("WEBHOOK_SECRET", secret) or not phone.record_result(body):
        raise HTTPException(404, "not found")
    return {"ok": True}


class Quote(BaseModel):
    job_id: str
    price: int | None = Field(None, ge=0, le=1_000_000)
    visit_charge: int | None = Field(None, ge=0, le=1_000_000)
    slot_iso: str | None = Field(None, max_length=40)
    transcript: str = Field("", max_length=20_000)

    @field_validator("price", "visit_charge", "slot_iso", mode="before")
    @classmethod
    def blank(cls, value):
        return None if value in ("", "null", "None") else value  # agents send empty strings


@app.post("/tools/decide")
async def tool_decide(body: Quote, authorization: str = Header("")):
    """The voice agent asks this in the middle of a real call, so real calls follow the same rules."""
    if not phone.token_ok("TOOL_TOKEN", authorization.removeprefix("Bearer ")):
        raise HTTPException(403, "locked")
    if not job_or_404(body.job_id)["task"].get("job"):
        raise HTTPException(404, "not found")
    return await phone.decide_live(body.job_id, body.price, body.visit_charge, body.slot_iso, body.transcript)


def _ics(text):
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


@app.get("/api/jobs/{job_id}/booking.ics")
async def booking_ics(job_id: str, request: Request):
    task = job_or_404(job_id, request)["task"]
    booked = next((e.get("booked") for e in store.events(job_id) if e["type"] == "done"), None)
    if not booked:
        raise HTTPException(404, "nothing booked")

    def utc(when):
        return when.replace(tzinfo=brain.IST).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    begin = datetime.fromisoformat(booked["slot_iso"])
    rows = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Kal//HI", "BEGIN:VEVENT", f"UID:{job_id}@kal",
            f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", f"DTSTART:{utc(begin)}",
            f"DTEND:{utc(begin + timedelta(hours=1))}", "SUMMARY:" + _ics(f"{task['job']}: {booked['shop']}"),
            "DESCRIPTION:" + _ics(f"कुल ₹{booked['total']}। Simulated shop: this is a demo booking."),
            "END:VEVENT", "END:VCALENDAR", ""]
    return Response("\r\n".join(rows), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="kal.ics"'})


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
