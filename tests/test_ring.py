"""Nothing here can ring a phone: Sarvam's address is swapped for a fake server on this machine."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import main, phone, ring, store

NUMBER = "+919999900000"
OPEN = {"PHONE_ENABLED": "true", "PHONE_ALLOWLIST": f"{NUMBER}, +9779800000000", "SARVAM_AGENTS_API_KEY": "k", "SARVAM_ORG_ID": "org",
        "SARVAM_WORKSPACE_ID": "ws", "SARVAM_CONNECTION_ID": "conn", "SARVAM_AGENT_PHONE": "+911111111111",
        "SARVAM_REMINDER_APP_ID": "nag", "SARVAM_REMINDER_APP_VERSION": "2"}
LINES = [{"hi": "जिम जाइए", "en": "Gym now"}] * 3


@pytest.fixture
def rung(monkeypatch, tmp_path):
    """Every call the fake Sarvam was asked to make. Set rung.status to make it refuse."""
    monkeypatch.setattr(store, "DATA", tmp_path)
    monkeypatch.setattr(store, "_db", None)
    main._visits.clear()

    class Calls(list):
        status = 200
    seen = Calls()

    class Fake(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["X-API-Key"], body))
            self.send_response(seen.status)
            self.end_headers()
            self.wfile.write(json.dumps({"attempt_id": "a1", "detail": NUMBER}).encode())

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setattr(phone, "BASE", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    for name, value in OPEN.items():
        monkeypatch.setenv(name, value)
    yield seen
    server.shutdown()


def reminder(due_in, every=None, lasts=86400):
    job_id = store.new_job({"text": "gym at 7", "started": True, "task": {}, "lines": LINES})
    due = time.time() + due_in
    store.add_reminder(job_id, due, every, due + lasts)
    return job_id


def attach(job_id, number=NUMBER, **more):
    return TestClient(main.app).post(f"/api/remind/{job_id}/phone", json={"number": number, **more})


def test_rings_once_when_due_and_forgets_the_number(rung):
    job_id = reminder(60)
    assert attach(job_id, "99999 00000").json() == {"number": "••••0000"}
    asyncio.run(ring.ring_due())
    assert rung == []
    asyncio.run(ring.ring_due(time.time() + 61))
    asyncio.run(ring.ring_due(time.time() + 70))
    assert rung == [("/v1/orgs/org/workspaces/ws/outbounds", "k", {
        "app_config": {
            "app_id": "nag", "app_version": 2, "connection_config": {"connection_id": "conn", "agent_phone_number": "+911111111111"},
            "agent_variables": {"reminder": "Gym now", "asked": "gym at 7"},
            "app_overrides": {"initial_bot_message": "Hello, it's Kal, your AI assistant. Gym now", "initial_language_name": "English"}},
        "user_config": {"user_phone_number": NUMBER}})]
    assert store.get_number(job_id) is None


def test_repeating_reminder_moves_on_and_ends(rung):
    attach(reminder(0, every=60, lasts=7200))
    now = time.time()
    for hours in range(5):
        asyncio.run(ring.ring_due(now + hours * 3600 + 1))
    assert len(rung) == 3 and store.due_calls(now + 1e6) == []


def test_late_forgotten_or_refused_calls(rung, caplog):
    attach(reminder(-ring.LATE - 5))
    forgotten = reminder(0)
    attach(forgotten)
    TestClient(main.app).delete(f"/api/remind/{forgotten}")
    asyncio.run(ring.ring_due())
    assert rung == []
    rung.status = 400
    attach(reminder(0))
    asyncio.run(ring.ring_due(time.time() + 1))
    asyncio.run(ring.ring_due(time.time() + 6))
    assert len(rung) == 1  # a refused call is not dialled again
    assert "400" in caplog.text and NUMBER not in caplog.text


@pytest.mark.parametrize("name,value", [("PHONE_ENABLED", "false"), ("PHONE_ENABLED", ""), ("PHONE_ALLOWLIST", ""),
                                        ("PHONE_ALLOWLIST", "+919999900001"), ("SARVAM_REMINDER_APP_VERSION", "v2"), *((name, "") for name in ring.SETTINGS)])
def test_each_lock_blocks(rung, monkeypatch, name, value):
    job_id = reminder(0)
    attach(job_id)
    monkeypatch.setenv(name, value)  # closed after the number was saved: the clock must not dial either
    assert attach(job_id, now=True).status_code == 403
    asyncio.run(ring.ring_due(time.time() + 1))
    assert rung == []


def test_ring_me_now_and_the_daily_limit(rung, monkeypatch):
    monkeypatch.setitem(main.LIMITS, "phone", 100)
    job_id = reminder(3600)
    assert attach(job_id, "+1 555 123 4567").json()["detail"] == "phone list"
    assert attach("nobody").status_code == 404
    assert attach(job_id, "", now=True).json()["detail"] == "phone list"  # no number saved yet
    attach(job_id, lang="hi")
    for _ in range(ring.MAX_A_DAY):
        assert attach(job_id, "", now=True, lang="hi").status_code == 200
    assert attach(job_id, "", now=True).json()["detail"] == "phone limit"
    assert len(rung) == ring.MAX_A_DAY and rung[0][2]["app_config"]["app_overrides"] == {
        "initial_bot_message": f"{ring.HELLO['hi']} जिम जाइए", "initial_language_name": "Hindi"} and store.get_number(job_id) == NUMBER


def test_no_call_over_the_spending_cap(rung, monkeypatch):
    store.add_spend("chat", 10)
    monkeypatch.setenv("SARVAM_DAILY_BUDGET_INR", "10")
    assert attach(reminder(3600), now=True).json()["detail"] == "phone limit" and rung == []


def test_purge_waits_for_the_reminder(rung):
    kept, plain = reminder(3 * 86400), store.new_job({})
    store.purge(time.time() + 2 * 86400)
    assert store.get_job(kept) and not store.get_job(plain)
    store.purge(time.time() + 5 * 86400)
    assert not store.get_job(kept)
