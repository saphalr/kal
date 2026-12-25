"""Nothing here can ring a phone: the outbound address is swapped for a fake server on this machine."""
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import brain, decide, main, phone, store

ADMIN, TOOL, HOOK = "admin-token-for-tests", "tool-token-for-tests!", "webhook-secret-for-tests"
NUMBER = "+919999900000"
OPEN = {"PHONE_ENABLED": "true", "ADMIN_TOKEN": ADMIN, "PHONE_ALLOWLIST": f"+919999900001, {NUMBER}", "TOOL_TOKEN": TOOL,
        "WEBHOOK_SECRET": HOOK, "PUBLIC_URL": "https://kal.example", "SARVAM_AGENTS_API_KEY": "k", "SARVAM_ORG_ID": "org",
        "SARVAM_WORKSPACE_ID": "ws", "SARVAM_APP_ID": "app", "SARVAM_APP_VERSION": "3", "SARVAM_CONNECTION_ID": "conn",
        "SARVAM_AGENT_PHONE": "+911111111111"}
TASK = {"job": "AC रिपेयर", "budget_inr": 800, "window_start": "2026-12-26T06:00", "window_end": "2026-12-26T12:00",
        "need_hi": "एक घर का AC ठंडा नहीं कर रहा।", "name": None}


@pytest.fixture
def dialled(monkeypatch, tmp_path):
    """Every request the fake Sarvam server receives."""
    monkeypatch.setattr(store, "DATA", tmp_path)  # pretend calls must not reach the real spending meter
    monkeypatch.setattr(store, "_db", None)
    seen = []

    class Fake(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers["X-API-Key"], json.loads(body)))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"attempt_id": f"attempt-{seen[-1][2]['webhook_config']['metadata']['job_id']}"}).encode())

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setattr(phone, "BASE", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    for name, value in OPEN.items():
        monkeypatch.setenv(name, value)
    clock(monkeypatch, 12)
    yield seen
    server.shutdown()


def clock(monkeypatch, hour, minute=0):
    monkeypatch.setattr(brain, "india_now", lambda: datetime(2026, 12, 25, hour, minute))


@pytest.fixture
def client():
    with TestClient(main.app) as client:
        yield client


def ring(client, number=NUMBER, token=ADMIN):
    job_id = store.new_job({"task": TASK})
    return job_id, client.post("/api/phone/call", json={"job_id": job_id, "number": number}, headers={"X-Admin-Token": token})


def test_with_every_lock_open_one_call_is_built(client, dialled):
    job_id, res = ring(client)
    assert res.json() == {"attempt_id": f"attempt-{job_id}"}
    [(path, key, body)] = dialled
    assert path == "/v1/orgs/org/workspaces/ws/outbounds" and key == "k"
    assert body["user_config"] == {"user_phone_number": NUMBER} and body["app_config"]["app_version"] == 3
    assert body["webhook_config"] == {"url": f"https://kal.example/hooks/call/{HOOK}", "metadata": {"job_id": job_id}}
    assert "800" not in json.dumps(body)  # the budget never leaves


@pytest.mark.parametrize("name,value", [
    ("PHONE_ENABLED", None), ("PHONE_ENABLED", "false"), ("PHONE_ENABLED", "1"),
    ("ADMIN_TOKEN", None), ("ADMIN_TOKEN", ""), ("ADMIN_TOKEN", "short"),
    ("PHONE_ALLOWLIST", None), ("PHONE_ALLOWLIST", "+919999900001"), ("PHONE_ALLOWLIST", NUMBER + "1"),
    *((setting, None) for setting in phone.SETTINGS)])
def test_each_missing_setting_blocks_the_call(client, dialled, monkeypatch, name, value):
    monkeypatch.delenv(name) if value is None else monkeypatch.setenv(name, value)
    token = value if name == "ADMIN_TOKEN" and value is not None else ADMIN
    assert ring(client, token=token)[1].status_code == 403 and not dialled


@pytest.mark.parametrize("hour,minute,open_", [(9, 59, False), (10, 0, True), (18, 59, True), (19, 0, False), (2, 0, False)])
def test_calling_hours(client, dialled, monkeypatch, hour, minute, open_):
    clock(monkeypatch, hour, minute)
    assert (ring(client)[1].status_code == 200) is open_ and bool(dialled) is open_


def test_wrong_token_or_number_blocks_the_call(client, dialled):
    for number, token in ((NUMBER, ""), (NUMBER, "wrong"), ("+918888800000", ADMIN), ("+1" + NUMBER[1:], ADMIN), ("", ADMIN)):
        assert ring(client, number, token)[1].status_code == 403
    assert not dialled


def test_spending_cap_blocks_the_call(client, dialled, monkeypatch):
    store.add_spend("chat", 0.01)
    monkeypatch.setenv("SARVAM_DAILY_BUDGET_INR", "0.000001")
    assert ring(client)[1].status_code == 503 and not dialled


def test_webhook_needs_the_secret_and_a_known_attempt(client, dialled):
    job_id, _ = ring(client)
    result = {"attempt_id": f"attempt-{job_id}", "status": "connected", "duration": 60, "final_agent_variables": {"price": "650"},
              "interaction_transcript": [{"role": "user", "en_text": "650 rupees"}]}
    assert client.post("/hooks/call/wrong", json=result).status_code == 404
    assert client.post(f"/hooks/call/{HOOK}", json={**result, "attempt_id": "unknown"}).status_code == 404
    assert client.post(f"/hooks/call/{HOOK}", json=result).status_code == 200
    assert client.post(f"/hooks/call/{HOOK}", json=result).status_code == 404  # only once
    kept = [e for e in store.events(job_id) if e["type"] == "phone_result"]
    assert len(kept) == 1 and kept[0]["transcript"] == [{"role": "user", "en": "650 rupees"}]


def test_decide_tool_follows_section_6(client, dialled, monkeypatch):
    async def eager(state):
        return {"accept": 0.97, "haggle": 0.01, "next_shop": 0.01, "ask_user": 0.01}
    monkeypatch.setattr(decide, "ask_prism_move", eager)
    job_id = store.new_job({"task": TASK})

    def ask(token=TOOL, **quote):
        return client.post("/tools/decide", json={"job_id": job_id, **quote}, headers={"Authorization": f"Bearer {token}"})
    good = {"slot_iso": "2026-12-26T11:00"}
    assert ask(token="wrong").status_code == 403
    assert ask(price="", slot_iso="").json()["move"] == "clarify"
    assert ask(price=500, transcript="900 रुपये लगेंगे", **good).json()["move"] == "clarify"  # the shop never said 500
    over = ask(price=900, transcript="900 रुपये लगेंगे", **good).json()
    assert over["move"] == "haggle" and "₹720" in over["say"]
    fine = dict(price=600, visit_charge=150, transcript="600 रुपये और 150 visit charge")
    assert ask(**fine, **good).json()["move"] == "accept"
    assert ask(**fine, slot_iso="2026-12-26T18:00").json()["move"] == "next_shop"
    assert ask(price=600, visit_charge=250, transcript="600 और 250 रुपये", **good).json()["move"] == "haggle"
    assert ask(price=900, transcript="900 रुपये", **good).json()["move"] == "next_shop"  # two haggles are used up
