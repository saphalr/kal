"""Routes, rate limits and static files."""
import asyncio
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import brain, calls, sarvam, store
from .hindi import parse_iso, window_en, window_hi

STATIC = Path(__file__).parent.parent / "static"
MAX_UPLOAD = 1_000_000
AUDIO_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3", "audio/wav": "wav"}
LIMITS = {"run": 3, "understand": 20}  # per visitor per hour

_visits = defaultdict(deque)
_tasks = set()
_one_run = asyncio.Lock()
_queue = []
_audio_locks = defaultdict(asyncio.Lock)


@asynccontextmanager
async def lifespan(_):
    async def purge_hourly():
        while True:
            store.purge()
            await asyncio.sleep(3600)
    task = asyncio.create_task(purge_hourly())
    yield
    task.cancel()


app = FastAPI(title="Kal", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; media-src 'self' blob:; img-src 'self' blob: data:; frame-ancestors 'none'; base-uri 'none'")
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


def job_or_404(job_id):
    job = store.get_job(job_id)
    if not job:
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
    earlier = job_or_404(job_id) if job_id else None
    if earlier and earlier.get("started"):
        raise HTTPException(409, "already started")
    said = await heard(audio, text)
    full = f"{earlier['text']}\nसवाल: {earlier['task']['missing_question_hi']}\nजवाब: {said}" if earlier else said
    task = await brain.extract_task(full, brain.india_now())
    if earlier:
        if task["job"]:
            task["missing_question_hi"] = None  # only ever one question
        store.update_job(job_id, text=full, task=task)
    else:
        job_id = store.new_job({"text": said, "task": task})
    return {"job_id": job_id, "said": said, "task": public_task(task)}


JUDGE_VOICE = "advait_hi_character"


@app.post("/api/court")
async def court(request: Request, job_id: str = Form(), audio: UploadFile | None = File(None), text: str | None = Form(None)):
    """बहाना कोर्ट: optional, and never a joke about something painful."""
    limit(request, "understand")
    job = job_or_404(job_id)
    reason = await heard(audio, text)
    verdict = await brain.judge_excuse(reason, job["task"]["job"])
    voice = JUDGE_VOICE if verdict["kind"] == "joke" else calls.KAL_VOICE
    return {**verdict, "said": reason, "line_id": store.add_line(job_id, verdict["line"]["hi"], voice)}


class Start(BaseModel):
    budget_inr: int | None = Field(None, ge=50, le=100000)
    name: str | None = Field(None, max_length=40)


@app.post("/api/jobs/{job_id}/start")
async def start(job_id: str, body: Start, request: Request):
    """The tap on "कॉल करो": permission to call, and to book within this budget and time."""
    job = job_or_404(job_id)
    if job.get("started") or not job["task"]["job"]:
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
    background = asyncio.create_task(go())
    _tasks.add(background)
    background.add_done_callback(_tasks.discard)
    return {"ok": True}


@app.get("/api/jobs/{job_id}")
async def read_job(job_id: str, after: int = 0):
    job = job_or_404(job_id)
    return {"task": public_task(job["task"]), "events": store.events(job_id, after), "running": job_id in calls.Job.running}


class Answer(BaseModel):
    call: str
    move: str = Field(pattern="^(accept|haggle|next_shop)$")


@app.post("/api/jobs/{job_id}/answer")
async def answer(job_id: str, body: Answer):
    job_or_404(job_id)
    run = calls.Job.running.get(job_id)
    future = run and run.waiting.get(body.call)
    if not future or future.done():
        raise HTTPException(409, "not waiting")
    future.set_result(body.move)
    return {"ok": True}


@app.get("/api/audio/{line_id}")
async def audio(line_id: str):
    """Speech is made only when somebody listens, then cached."""
    line = store.get_line(line_id)
    if not line:
        raise HTTPException(404, "not found")
    path = store.audio_path(line_id)
    async with _audio_locks[line_id]:
        if not path.exists():
            path.write_bytes(await sarvam.speak(line["text"], line["speaker"]))
    _audio_locks.pop(line_id, None)
    return FileResponse(path, media_type="audio/mpeg")


def _ics(text):
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


@app.get("/api/jobs/{job_id}/booking.ics")
async def booking_ics(job_id: str):
    task = job_or_404(job_id)["task"]
    booked = next((e["booked"] for e in store.events(job_id) if e["type"] == "done"), None)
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
