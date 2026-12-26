"""The profile, who may open what, and what a stolen database gives away."""
import sqlite3
import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import brain, main, store

ME = {"name": " Asha  Rao ", "number": "99999 00000", "area": "Lajpat Nagar", "lang": "hi"}
SAVED = {"name": "Asha Rao", "number": "+919999900000", "area": "Lajpat Nagar", "lang": "hi"}


@pytest.fixture
def people(monkeypatch, tmp_path):
    """Two browsers on an empty database."""
    monkeypatch.setattr(store, "DATA", tmp_path)
    monkeypatch.setattr(store, "_db", None)
    main._visits.clear()

    async def extract(text, now):
        return {"who": "shop", "job": "केक", "area": None, "window_start": None, "window_end": None, "missing_question_hi": None}

    async def write_reminder(text):
        return [{"hi": text, "en": text}] * 4
    monkeypatch.setattr(brain, "extract_task", extract)
    monkeypatch.setattr(brain, "write_reminder", write_reminder)
    return TestClient(main.app), TestClient(main.app)


def ask(browser):
    return browser.post("/api/understand", data={"text": "cake to 14 Secret Street"}).json()


def test_save_read_change_and_fill_in(people):
    asha, stranger = people
    assert asha.get("/api/profile").json() == {"profile": None}
    res = asha.put("/api/profile", json=ME)
    cookie = res.headers["set-cookie"]
    assert res.json() == {"profile": SAVED} and "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" not in cookie
    secret = asha.cookies[main.COOKIE]
    assert asha.put("/api/profile", json={**ME, "name": "Asha"}).json()["profile"]["name"] == "Asha"
    assert asha.cookies[main.COOKIE] == secret and len(store._q("SELECT id FROM profiles")) == 1
    assert ask(asha)["task"]["area"] == "Lajpat Nagar" and ask(stranger)["task"]["area"] is None
    assert stranger.get("/api/profile").json() == {"profile": None}


@pytest.mark.parametrize("change", [{"number": "call me"}, {"number": "+0123"}, {"name": "x" * 41}, {"area": "x" * 61}, {"lang": "fr"}])
def test_bad_details_are_refused(people, change):
    assert people[0].put("/api/profile", json={**ME, **change}).status_code == 422
    assert store._q("SELECT id FROM profiles") == []


def test_a_planted_cookie_is_not_adopted(people):
    asha, _ = people
    asha.cookies.set(main.COOKIE, "chosen-by-an-attacker")
    asha.put("/api/profile", json=ME)
    assert store.get_profile(store.profile_id("chosen-by-an-attacker")) is None


def test_a_stranger_cannot_open_my_things(people):
    asha, stranger = people
    asha.put("/api/profile", json=ME)
    stranger.put("/api/profile", json=ME)  # has a profile too, so a cookie alone is not enough
    job = ask(asha)["job_id"]
    nag = asha.post("/api/remind", data={"text": "drink water in 2 minutes"}).json()
    line = nag["lines"][0]["line"]
    store.audio_path(line).write_bytes(b"mp3")
    tries = [("GET", f"/api/jobs/{job}", {}), ("GET", f"/api/jobs/{job}/booking.ics", {}), ("GET", f"/api/audio/{line}", {}),
             ("POST", f"/api/jobs/{job}/start", {"json": {}}), ("POST", f"/api/jobs/{job}/answer", {"json": {"call": "a", "move": "accept"}}),
             ("POST", "/api/understand", {"data": {"text": "hi", "job_id": job}}), ("POST", "/api/court", {"data": {"text": "hi", "job_id": job}}),
             ("POST", f"/api/remind/{nag['id']}/phone", {"json": {"number": "9999900000"}}), ("DELETE", f"/api/remind/{nag['id']}", {})]
    for browser in (stranger, TestClient(main.app)):
        for method, path, body in tries:
            assert browser.request(method, path, **body).status_code == 404, path
    assert asha.get(f"/api/jobs/{job}").status_code == 200 and asha.get(f"/api/audio/{line}").content == b"mp3"
    assert asha.delete(f"/api/remind/{nag['id']}").status_code == 200


def test_delete_removes_everything(people):
    asha, stranger = people
    asha.put("/api/profile", json=ME)
    mine, theirs = ask(asha)["job_id"], ask(stranger)["job_id"]
    nag = asha.post("/api/remind", data={"text": "drink water in 2 minutes"}).json()
    store.audio_path(nag["lines"][0]["line"]).write_bytes(b"mp3")
    assert asha.delete("/api/profile").status_code == 200 and main.COOKIE not in asha.cookies
    store.add_event(mine, "line", text="a call that was still running")
    store.add_line(mine, "and its words", "voice")
    assert [r[0] for r in store._q("SELECT id FROM jobs")] == [theirs]
    for table in ("profiles", "events", "lines", "reminders"):
        assert store._q(f"SELECT * FROM {table}") == [], table
    assert list((store.DATA / "audio").iterdir()) == []


def files(folder):
    return b"".join(p.read_bytes() for p in folder.glob("kal.db*"))


def test_a_stolen_database_shows_nothing(people, tmp_path):
    asha, _ = people
    asha.put("/api/profile", json=ME)
    job = ask(asha)["job_id"]
    store.add_event(job, "line", text="Secret Street, please")
    nag = asha.post("/api/remind", data={"text": "drink water in 2 minutes"}).json()["id"]
    assert store.set_number(nag, "+919999900000", "en") and store.get_number(nag) == "+919999900000"
    raw = files(tmp_path)
    for secret in ("Asha", "99999", "Lajpat", "Secret Street", "drink water", asha.cookies[main.COOKIE]):
        assert secret.encode() not in raw, secret


def test_an_old_database_is_encrypted_in_place(monkeypatch, tmp_path):
    old = sqlite3.connect(tmp_path / "kal.db")
    old.executescript("""
        CREATE TABLE jobs(id TEXT PRIMARY KEY, created REAL, data TEXT);
        CREATE TABLE events(seq INTEGER PRIMARY KEY, job_id TEXT, ts REAL, type TEXT, data TEXT);
        CREATE TABLE lines(id TEXT PRIMARY KEY, job_id TEXT, text TEXT, speaker TEXT);
        CREATE TABLE reminders(job_id TEXT PRIMARY KEY, due REAL, every INTEGER, until REAL, number TEXT, lang TEXT);
        CREATE TABLE spend(ts REAL, api TEXT, inr REAL);
        INSERT INTO jobs VALUES('j', 1, '{"text": "old secret"}');
        INSERT INTO events VALUES(1, 'j', 1, 'line', '{"text": "old secret"}');
        INSERT INTO lines VALUES('l', 'j', 'old secret', 'v');
        INSERT INTO reminders VALUES('j', 1, NULL, 9e9, '+919999900000', 'en'), ('k', 1, NULL, 9e9, NULL, NULL);
        INSERT INTO spend VALUES(1, 'chat', 2.5);""")
    old.commit()
    old.close()
    monkeypatch.setattr(store, "DATA", tmp_path)
    monkeypatch.setattr(store, "_db", None)
    assert store.get_job("j") == {"text": "old secret"} and store.owner_of("j") is None
    assert store.events("j")[0]["text"] == store.get_line("l")["text"] == "old secret"
    assert store.get_number("j") == "+919999900000" and store.get_number("k") is None and store.spent(9e9) == 2.5
    assert b"old secret" not in files(tmp_path) and b"99999" not in files(tmp_path)


def test_unused_profiles_go_after_30_days(people):
    asha, _ = people
    asha.put("/api/profile", json=ME)
    store.purge(time.time() + 29 * 86400)
    assert asha.get("/api/profile").json()["profile"] == SAVED
    store.purge(time.time() + 31 * 86400)
    assert asha.get("/api/profile").json() == {"profile": None}


def test_online_needs_the_right_key(monkeypatch, tmp_path):
    def start(**env):
        monkeypatch.setattr(store, "_db", None)
        for name in ("KAL_KEY", "KAL_ONLINE"):
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        with TestClient(main.app):
            pass
    monkeypatch.setattr(store, "DATA", tmp_path)
    with pytest.raises(RuntimeError, match="KAL_KEY is not set"):
        start(KAL_ONLINE="true")
    with pytest.raises(RuntimeError, match="not a valid key"):
        start(KAL_ONLINE="true", KAL_KEY="password123")
    start()  # on your own computer the key is made for you, once
    key = (tmp_path / "kal.key").read_text()
    start()
    start(KAL_ONLINE="true", KAL_KEY=key)
    with pytest.raises(RuntimeError, match="does not fit"):
        start(KAL_KEY=Fernet.generate_key().decode())


def test_online_is_https_only(people, monkeypatch):
    monkeypatch.setenv("KAL_ONLINE", "true")
    browser = TestClient(main.app, base_url="https://kal.example")
    res = browser.get("/?a=1", headers={"x-forwarded-proto": "http"}, follow_redirects=False)
    assert res.status_code == 308 and res.headers["location"] == "https://kal.example/?a=1"
    res = browser.put("/api/profile", json=ME, headers={"x-forwarded-proto": "https"})
    assert "Secure" in res.headers["set-cookie"] and res.headers["strict-transport-security"]


def test_huge_bodies_are_refused(people):
    asha, _ = people
    assert asha.post("/api/understand", data={"text": "x" * main.MAX_BODY}).status_code == 413
    assert asha.post("/api/understand", content=(b"x" for _ in range(3))).status_code == 413


def test_the_first_thing_a_script_does_may_be_a_write(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DATA", tmp_path)
    monkeypatch.setattr(store, "_db", None)
    monkeypatch.setattr(store, "_box", None)
    assert store.get_job(store.new_job({"text": "hi"})) == {"text": "hi"}
