"""SQLite: jobs, their events, spoken lines, and the spending ledger."""
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

DATA = Path(os.getenv("KAL_DATA", Path(__file__).parent.parent / "data"))
KEEP_SECONDS = 24 * 3600
_lock = threading.Lock()
_db = None


def _q(sql, args=()):
    global _db
    with _lock:
        if _db is None:
            DATA.mkdir(parents=True, exist_ok=True)
            _db = sqlite3.connect(DATA / "kal.db", check_same_thread=False, isolation_level=None)
            _db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, created REAL, data TEXT);
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, job_id TEXT, ts REAL, type TEXT, data TEXT);
                CREATE INDEX IF NOT EXISTS events_job ON events(job_id, seq);
                CREATE TABLE IF NOT EXISTS lines(id TEXT PRIMARY KEY, job_id TEXT, text TEXT, speaker TEXT);
                CREATE TABLE IF NOT EXISTS reminders(job_id TEXT PRIMARY KEY, due REAL, every INTEGER, until REAL, number TEXT, lang TEXT);
                CREATE TABLE IF NOT EXISTS spend(ts REAL, api TEXT, inr REAL);
            """)
        cur = _db.execute(sql, args)
        return cur.fetchall()


def new_job(data):
    job_id = secrets.token_urlsafe(16)
    _q("INSERT INTO jobs VALUES(?,?,?)", (job_id, time.time(), json.dumps(data, ensure_ascii=False)))
    return job_id


def get_job(job_id):
    rows = _q("SELECT data FROM jobs WHERE id=?", (job_id,))
    return json.loads(rows[0][0]) if rows else None


def update_job(job_id, **changes):
    data = {**get_job(job_id), **changes}
    _q("UPDATE jobs SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), job_id))
    return data


def add_event(job_id, type_, **data):
    _q("INSERT INTO events(job_id, ts, type, data) VALUES(?,?,?,?)",
       (job_id, time.time(), type_, json.dumps(data, ensure_ascii=False)))


def events(job_id, after=0):
    rows = _q("SELECT seq, ts, type, data FROM events WHERE job_id=? AND seq>? ORDER BY seq", (job_id, after))
    return [{"seq": s, "ts": ts, "type": t, **json.loads(d)} for s, ts, t, d in rows]


def job_of_attempt(attempt_id):
    rows = _q("SELECT job_id FROM events WHERE type='phone_call' AND json_extract(data,'$.attempt_id')=?", (str(attempt_id),))
    return rows[0][0] if rows else None


def add_line(job_id, text, speaker):
    line_id = secrets.token_urlsafe(12)
    _q("INSERT INTO lines VALUES(?,?,?,?)", (line_id, job_id, text, speaker))
    return line_id


def get_line(line_id):
    rows = _q("SELECT id, text, speaker FROM lines WHERE id=?", (line_id,))
    return dict(zip(("id", "text", "speaker"), rows[0])) if rows else None


def audio_path(line_id):
    (DATA / "audio").mkdir(parents=True, exist_ok=True)
    return DATA / "audio" / f"{line_id}.mp3"


def purge(now=None):
    """Delete jobs older than 24 hours, with their events and audio. A reminder keeps its job until it is over."""
    now = now or time.time()
    _q("DELETE FROM reminders WHERE until<?", (now,))
    for (job_id,) in _q("SELECT id FROM jobs WHERE created<? AND id NOT IN (SELECT job_id FROM reminders)", (now - KEEP_SECONDS,)):
        for (line_id,) in _q("SELECT id FROM lines WHERE job_id=?", (job_id,)):
            audio_path(line_id).unlink(missing_ok=True)
        for table, col in (("events", "job_id"), ("lines", "job_id"), ("jobs", "id")):
            _q(f"DELETE FROM {table} WHERE {col}=?", (job_id,))


def add_reminder(job_id, due, every, until):
    _q("INSERT INTO reminders(job_id, due, every, until) VALUES(?,?,?,?)", (job_id, due, every, until))


def set_number(job_id, number, lang):
    """False if the reminder is over or was forgotten."""
    return bool(_q("UPDATE reminders SET number=?, lang=? WHERE job_id=? RETURNING 1", (number, lang, job_id)))


def get_number(job_id):
    rows = _q("SELECT number FROM reminders WHERE job_id=?", (job_id,))
    return rows[0][0] if rows else None


def due_calls(now):
    return _q("SELECT job_id, number, lang, due, every, until FROM reminders WHERE number IS NOT NULL AND due<=?", (now,))


def set_due(job_id, due):
    _q("UPDATE reminders SET due=? WHERE job_id=?", (due, job_id))


def drop_reminder(job_id):
    _q("DELETE FROM reminders WHERE job_id=?", (job_id,))


def count_spend(api, seconds=24 * 3600):
    return _q("SELECT COUNT(*) FROM spend WHERE api=? AND ts>?", (api, time.time() - seconds))[0][0]


def add_spend(api, inr):
    _q("INSERT INTO spend VALUES(?,?,?)", (time.time(), api, inr))


def spent(seconds=24 * 3600):
    """Estimated rupees spent in the last 24 hours (rolling, so midnight does not reset the cap)."""
    return _q("SELECT COALESCE(SUM(inr),0) FROM spend WHERE ts>?", (time.time() - seconds,))[0][0]


def spend_by_api():
    return {api: (n, round(inr, 2)) for api, n, inr in
            _q("SELECT api, COUNT(*), SUM(inr) FROM spend GROUP BY api")}
