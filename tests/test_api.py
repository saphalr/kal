import time

import pytest
from fastapi.testclient import TestClient

from app import brain, calls, main, sarvam, store

TASK = {"job": "AC रिपेयर", "job_en": "AC repair", "problem": None, "need_hi": "एक घर का AC ठंडा नहीं कर रहा।",
        "need_en": "An AC is not cooling.", "area": None, "budget_inr": 800, "window_start": None, "window_end": None,
        "days_postponed": 21, "typical_price_inr": 600, "missing_question_hi": "किसी को कब बुलाऊँ?"}


@pytest.fixture
def client(monkeypatch):
    async def extract(text, now):
        return dict(TASK)

    async def run_job(job):
        job.emit("done", booked={"shop": "चौहान; रिपेयरिंग", "total": 700, "slot_iso": "2026-12-26T11:30"}, seconds=9)
    monkeypatch.setattr(brain, "extract_task", extract)
    monkeypatch.setattr(calls, "run_job", run_job)
    main._visits.clear()
    with TestClient(main.app) as client:
        yield client


def new_job(client):
    return client.post("/api/understand", data={"text": "मेरा AC"}).json()["job_id"]


def test_full_flow(client):
    body = client.post("/api/understand", data={"text": "मेरा AC"}).json()
    assert body["task"]["missing_question_hi"] and "typical_price_inr" not in body["task"]
    job_id = body["job_id"]
    assert len(job_id) >= 20
    again = client.post("/api/understand", data={"text": "कल", "job_id": job_id}).json()
    assert again["job_id"] == job_id and again["task"]["missing_question_hi"] is None
    assert client.post(f"/api/jobs/{job_id}/start", json={"budget_inr": 900, "name": " राहुल "}).status_code == 200
    assert client.post(f"/api/jobs/{job_id}/start", json={}).status_code == 409
    time.sleep(0.05)
    seen = client.get(f"/api/jobs/{job_id}").json()
    assert seen["events"][-1]["type"] == "done" and not seen["running"]
    assert seen["task"]["budget_inr"] == 900 and seen["task"]["name"] == "राहुल"
    assert client.get(f"/api/jobs/{job_id}?after={seen['events'][-1]['seq']}").json()["events"] == []
    ics = client.get(f"/api/jobs/{job_id}/booking.ics").text
    assert "DTSTART:20261226T060000Z" in ics and "चौहान\\; रिपेयरिंग" in ics


def test_three_runs_an_hour(client):
    codes = [client.post(f"/api/jobs/{new_job(client)}/start", json={}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_bad_input_is_refused(client):
    def send(**kw):
        return client.post("/api/understand", **kw).status_code
    assert send(data={"text": "  "}) == 400
    assert send(files={"audio": ("a.exe", b"x", "application/octet-stream")}) == 415
    assert send(files={"audio": ("a.webm", b"x" * 1_000_001, "audio/webm")}) == 413
    assert send(data={"text": "कल", "job_id": "nope"}) == 404
    job_id = new_job(client)
    assert client.post(f"/api/jobs/{job_id}/start", json={"budget_inr": 5}).status_code == 422
    assert client.post(f"/api/jobs/{job_id}/answer", json={"call": "chauhan", "move": "accept"}).status_code == 409
    assert client.get("/api/jobs/guess").status_code == client.get("/api/audio/guess").status_code == 404


def test_spending_cap_stops_live_runs(client, monkeypatch):
    job_id = new_job(client)
    monkeypatch.setenv("SARVAM_DAILY_BUDGET_INR", "0.000001")
    store.add_spend("chat", 0.01)
    res = client.post(f"/api/jobs/{job_id}/start", json={})
    assert res.status_code == 503 and res.json()["detail"] == "budget"


def test_audio_is_made_once(client, monkeypatch):
    made = []

    async def speak(text, speaker):
        made.append(text)
        return b"mp3"
    monkeypatch.setattr(sarvam, "speak", speak)
    line = store.add_line(store.new_job({"text": ""}), "नमस्ते", "v")
    assert [client.get(f"/api/audio/{line}").content for _ in range(2)] == [b"mp3", b"mp3"] and made == ["नमस्ते"]


def test_jobs_are_deleted_after_a_day(client):
    job_id = new_job(client)
    line = store.add_line(job_id, "x", "v")
    store.audio_path(line).write_bytes(b"x")
    store.purge(time.time() + 23 * 3600)
    assert store.get_job(job_id)
    store.purge(time.time() + 25 * 3600)
    assert not store.get_job(job_id) and not store.get_line(line) and not store.audio_path(line).exists()


def test_requests_are_paced(monkeypatch):
    import asyncio
    clock, slept = [1000.0], []

    async def sleep(seconds):
        slept.append(seconds)
        clock[0] += seconds
    monkeypatch.setattr(sarvam.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(sarvam.asyncio, "sleep", sleep)
    sarvam._sent.clear()

    async def many():
        for _ in range(sarvam.PER_MINUTE["chat"] + 1):
            await sarvam._pace("chat")
    asyncio.run(many())
    sarvam._sent.clear()
    assert len(slept) == 1 and slept[0] > 60


def test_no_calls_for_what_only_the_customer_can_do(client, monkeypatch):
    async def extract(text, now):
        return {**TASK, "who": "user", "job": "असाइनमेंट", "job_en": "Assignment"}
    monkeypatch.setattr(brain, "extract_task", extract)
    job = client.post("/api/understand", data={"text": "my assignment"}).json()
    assert job["task"]["who"] == "user"
    assert client.post(f"/api/jobs/{job['job_id']}/start", json={}).status_code == 409
