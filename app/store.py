"""SQLite: jobs, their events, spoken lines, profiles and the spending ledger. Everything people say or type is encrypted."""
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

DATA = Path(os.getenv("KAL_DATA", Path(__file__).parent.parent / "data"))
KEEP_SECONDS = 24 * 3600
KEEP_PROFILE = 30 * 24 * 3600  # since it was last used
_lock = threading.Lock()
_db = _box = None
SEALED = (("jobs", "data"), ("events", "data"), ("lines", "text"), ("reminders", "number"))


def online():
    return os.getenv("KAL_ONLINE") == "true"


def _key():
    """KAL_KEY, or on your own computer a key file made on first use."""
    if key := os.getenv("KAL_KEY"):
        return key
    if online():
        raise RuntimeError("KAL_KEY is not set. Kal will not run online without an encryption key. See docs/deploy.md.")
    path = DATA / "kal.key"
    if not path.exists():
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(Fernet.generate_key())
    return path.read_bytes()


def _seal(text):
    if not _db and not _box:
        _q("SELECT 1")  # opens the database, and with it the key
    return _box.encrypt(text.encode()).decode()


def _unseal(sealed):
    return _box.decrypt(sealed).decode()


def _unlock(db):
    """Check that the key fits this database. A database from before encryption is encrypted now."""
    if check := db.execute("SELECT value FROM meta WHERE name='check'").fetchone():
        try:
            return _unseal(check[0])
        except InvalidToken:
            raise RuntimeError("The encryption key does not fit kal.db. Put the old key back, or delete kal.db to start empty.") from None
    if "owner" not in [row[1] for row in db.execute("PRAGMA table_info(jobs)")]:
        db.execute("ALTER TABLE jobs ADD COLUMN owner TEXT")
    db.execute("BEGIN")
    for table, col in SEALED:
        for rowid, plain in db.execute(f"SELECT rowid, {col} FROM {table} WHERE {col} IS NOT NULL").fetchall():
            db.execute(f"UPDATE {table} SET {col}=? WHERE rowid=?", (_seal(plain), rowid))
    db.execute("INSERT INTO meta VALUES('check', ?)", (_seal("kal"),))
    db.execute("COMMIT")
    db.execute("VACUUM")  # leaves no readable copy in the file
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _q(sql, args=()):
    global _db, _box
    with _lock:
        if _db is None:
            DATA.mkdir(parents=True, exist_ok=True)
            try:
                _box = Fernet(_key())
            except ValueError:
                raise RuntimeError("KAL_KEY is not a valid key. See docs/deploy.md for how to make one.") from None
            db = sqlite3.connect(DATA / "kal.db", check_same_thread=False, isolation_level=None)
            db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA secure_delete=ON;
                CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, created REAL, data TEXT, owner TEXT);
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, job_id TEXT, ts REAL, type TEXT, data TEXT);
                CREATE INDEX IF NOT EXISTS events_job ON events(job_id, seq);
                CREATE TABLE IF NOT EXISTS lines(id TEXT PRIMARY KEY, job_id TEXT, text TEXT, speaker TEXT);
                CREATE TABLE IF NOT EXISTS reminders(job_id TEXT PRIMARY KEY, due REAL, every INTEGER, until REAL, number TEXT, lang TEXT);
                CREATE TABLE IF NOT EXISTS spend(ts REAL, api TEXT, inr REAL);
                CREATE TABLE IF NOT EXISTS profiles(id TEXT PRIMARY KEY, used REAL, data TEXT);
                CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value TEXT);
            """)
            _unlock(db)
            _db = db
        cur = _db.execute(sql, args)
        return cur.fetchall()


def new_job(data, owner=None):
    job_id = secrets.token_urlsafe(16)
    _q("INSERT INTO jobs(id, created, data, owner) VALUES(?,?,?,?)", (job_id, time.time(), _seal(json.dumps(data, ensure_ascii=False)), owner))
    return job_id


def get_job(job_id):
    rows = _q("SELECT data FROM jobs WHERE id=?", (job_id,))
    return json.loads(_unseal(rows[0][0])) if rows else None


def owner_of(job_id):
    rows = _q("SELECT owner FROM jobs WHERE id=?", (job_id,))
    return rows[0][0] if rows else None


def update_job(job_id, **changes):
    data = {**get_job(job_id), **changes}
    _q("UPDATE jobs SET data=? WHERE id=?", (_seal(json.dumps(data, ensure_ascii=False)), job_id))
    return data


def add_event(job_id, type_, **data):
    # Only while the job exists: a call still running must not bring back what somebody just deleted.
    _q("INSERT INTO events(job_id, ts, type, data) SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM jobs WHERE id=?)",
       (job_id, time.time(), type_, _seal(json.dumps(data, ensure_ascii=False)), job_id))


def events(job_id, after=0):
    rows = _q("SELECT seq, ts, type, data FROM events WHERE job_id=? AND seq>? ORDER BY seq", (job_id, after))
    return [{"seq": s, "ts": ts, "type": t, **json.loads(_unseal(d))} for s, ts, t, d in rows]


def job_of_attempt(attempt_id):
    rows = _q("SELECT job_id, data FROM events WHERE type='phone_call'")
    return next((job_id for job_id, data in rows if json.loads(_unseal(data))["attempt_id"] == str(attempt_id)), None)


def add_line(job_id, text, speaker):
    line_id = secrets.token_urlsafe(12)
    _q("INSERT INTO lines SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM jobs WHERE id=?)", (line_id, job_id, _seal(text), speaker, job_id))
    return line_id


def get_line(line_id):
    rows = _q("SELECT job_id, text, speaker FROM lines WHERE id=?", (line_id,))
    return {"job_id": rows[0][0], "text": _unseal(rows[0][1]), "speaker": rows[0][2]} if rows else None


def audio_path(line_id):
    (DATA / "audio").mkdir(parents=True, exist_ok=True)
    return DATA / "audio" / f"{line_id}.mp3"


def _delete_job(job_id):
    for (line_id,) in _q("SELECT id FROM lines WHERE job_id=?", (job_id,)):
        audio_path(line_id).unlink(missing_ok=True)
    for table, col in (("reminders", "job_id"), ("events", "job_id"), ("lines", "job_id"), ("jobs", "id")):
        _q(f"DELETE FROM {table} WHERE {col}=?", (job_id,))


def purge(now=None):
    """Delete jobs older than 24 hours, with their events and audio, and unused profiles. A reminder keeps its job until it is over."""
    now = now or time.time()
    _q("DELETE FROM reminders WHERE until<?", (now,))
    for (job_id,) in _q("SELECT id FROM jobs WHERE created<? AND id NOT IN (SELECT job_id FROM reminders)", (now - KEEP_SECONDS,)):
        _delete_job(job_id)
    _q("DELETE FROM profiles WHERE used<?", (now - KEEP_PROFILE,))


def profile_id(secret):
    """Only this hash of the cookie is stored, so nobody can become you with a stolen database."""
    return hashlib.sha256(secret.encode()).hexdigest()


def get_profile(owner):
    rows = _q("UPDATE profiles SET used=? WHERE id=? RETURNING data", (time.time(), owner))
    return json.loads(_unseal(rows[0][0])) if rows else None


def set_profile(owner, data):
    _q("INSERT OR REPLACE INTO profiles VALUES(?,?,?)", (owner, time.time(), _seal(json.dumps(data, ensure_ascii=False))))


def forget_person(owner):
    """The profile, and every job and reminder made with it."""
    for (job_id,) in _q("SELECT id FROM jobs WHERE owner=?", (owner,)):
        _delete_job(job_id)
    _q("DELETE FROM profiles WHERE id=?", (owner,))


def add_reminder(job_id, due, every, until):
    _q("INSERT INTO reminders(job_id, due, every, until) VALUES(?,?,?,?)", (job_id, due, every, until))


def set_number(job_id, number, lang):
    """False if the reminder is over or was forgotten."""
    return bool(_q("UPDATE reminders SET number=?, lang=? WHERE job_id=? RETURNING 1", (_seal(number), lang, job_id)))


def get_number(job_id):
    rows = _q("SELECT number FROM reminders WHERE job_id=?", (job_id,))
    return _unseal(rows[0][0]) if rows and rows[0][0] else None


def due_calls(now):
    rows = _q("SELECT job_id, number, lang, due, every, until FROM reminders WHERE number IS NOT NULL AND due<=?", (now,))
    return [(job_id, _unseal(number), *rest) for job_id, number, *rest in rows]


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
