"""Real phone calls through Sarvam Voice Agents. Off by default: only outbound() can dial. place_call() rings shops, ring.py the customer, and both check every lock first."""
import hmac
import os
import re

import httpx

from . import brain, calls, decide, sarvam, store
from .hindi import parse_iso, says_price, slot_hi, window_hi

BASE = "https://apps.sarvam.ai/api/outbounds"
OPEN_HOUR, CLOSE_HOUR = 10, 19
ACCOUNT = ("SARVAM_AGENTS_API_KEY", "SARVAM_ORG_ID", "SARVAM_WORKSPACE_ID", "SARVAM_CONNECTION_ID", "SARVAM_AGENT_PHONE")
SETTINGS = (*ACCOUNT, "SARVAM_APP_ID", "SARVAM_APP_VERSION", "PUBLIC_URL", "WEBHOOK_SECRET", "TOOL_TOKEN")
RUPEES_PER_MINUTE = 4  # agent plus telephony, rounded up


class Locked(Exception):
    pass


def token_ok(name, given):
    """Compare with the secret in the environment. Unset or short secrets never match."""
    want = os.getenv(name, "")
    return len(want) >= 16 and hmac.compare_digest(want.encode(), (given or "").encode())


def missing_locks(number, admin_token, now):
    allowed = {n.strip() for n in os.getenv("PHONE_ALLOWLIST", "").split(",") if n.strip()}
    return [name for name, ok in (
        ("PHONE_ENABLED", os.getenv("PHONE_ENABLED") == "true"),
        ("ADMIN_TOKEN", token_ok("ADMIN_TOKEN", admin_token)),
        ("PHONE_ALLOWLIST", bool(re.fullmatch(r"\+91\d{10}", number)) and number in allowed),
        ("calling hours", OPEN_HOUR <= now.hour < CLOSE_HOUR),
    ) if not ok]


async def outbound(app_id, version, number, variables, overrides, webhook=None):
    """Ask Sarvam to dial one number. The caller has checked the locks. Returns the attempt id."""
    env = os.environ
    body = {
        "app_config": {
            "app_id": app_id, "app_version": int(version),
            "connection_config": {"connection_id": env["SARVAM_CONNECTION_ID"], "agent_phone_number": env["SARVAM_AGENT_PHONE"]},
            "agent_variables": variables, "app_overrides": overrides},
        "user_config": {"user_phone_number": number}}
    if webhook:
        body["webhook_config"] = webhook
    url = f"{BASE}/v1/orgs/{env['SARVAM_ORG_ID']}/workspaces/{env['SARVAM_WORKSPACE_ID']}/outbounds"
    # No retry: a timeout may still have dialled, and nobody should be rung twice.
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.post(url, json=body, headers={"X-API-Key": env["SARVAM_AGENTS_API_KEY"]})
    if res.status_code >= 300:
        raise sarvam.SarvamError(f"outbound call: {res.status_code} {res.text[:300].replace(number, 'the number')}")
    return res.json()["attempt_id"]


async def place_call(job_id, number, admin_token):
    """Dial one number. Returns the attempt id."""
    now = brain.india_now()
    if locks := missing_locks(number, admin_token, now):
        raise Locked(", ".join(locks))
    if unset := [name for name in SETTINGS if not os.getenv(name)]:
        raise Locked("not configured: " + ", ".join(unset))
    if store.spent() >= sarvam.cap():
        raise sarvam.BudgetReached("cap")
    env, task = os.environ, store.get_job(job_id)["task"]
    attempt = await outbound(
        env["SARVAM_APP_ID"], env["SARVAM_APP_VERSION"], number,
        # The budget is left out on purpose: the agent cannot leak what it does not know.
        {"user_name": task.get("name") or "एक ग्राहक", "job": task["job"], "problem": task["need_hi"], "job_id": job_id,
         "wanted_time": window_hi(parse_iso(task["window_start"]), parse_iso(task["window_end"]), now)},
        {"initial_language_name": "Hindi"},
        {"url": f"{env['PUBLIC_URL'].rstrip('/')}/hooks/call/{env['WEBHOOK_SECRET']}", "metadata": {"job_id": job_id}})
    store.add_event(job_id, "phone_call", attempt_id=attempt)
    return attempt


def record_result(data):
    """Keep a webhook only if we placed that call, and only once. Returns True if it was kept."""
    attempt = data.get("attempt_id")
    job_id = attempt and store.job_of_attempt(attempt)
    if not job_id or any(e["type"] == "phone_result" and e["attempt_id"] == attempt for e in store.events(job_id)):
        return False
    seconds = data.get("duration") if isinstance(data.get("duration"), (int, float)) else 0
    store.add_spend("phone", max(0, seconds) / 60 * RUPEES_PER_MINUTE)
    turns = data.get("interaction_transcript")
    store.add_event(job_id, "phone_result", attempt_id=attempt, status=str(data.get("status"))[:40], duration=seconds,
                    variables=data.get("final_agent_variables"),
                    transcript=[{"role": str(t.get("role"))[:20], "en": str(t.get("en_text"))[:500]}
                                for t in (turns if isinstance(turns, list) else [])[:60] if isinstance(t, dict)])
    return True


async def decide_live(job_id, price, visit_charge, slot_iso, transcript):
    """Section 6 for a real call. The budget and the haggle count come from our database, never from the agent."""
    job = store.get_job(job_id)
    task, now, haggles = job["task"], brain.india_now(), job.get("phone_haggles", 0)
    budget, slot = task["budget_inr"], parse_iso(slot_iso)
    start, end = parse_iso(task["window_start"]), parse_iso(task["window_end"])
    proven = price and says_price(transcript, price) and (not visit_charge or says_price(transcript, visit_charge))
    total = price + (visit_charge or 0) if proven else None
    slot_ok = None if slot is None else start <= slot <= end if start and end else slot > now
    probs = {}
    if total is not None and slot_ok is not None:
        probs = await decide.ask_prism_move({
            "task": task["job"], "budget": budget, "wanted_time": window_hi(start, end, now),
            "latest_quote": {"total": total, "slot": slot_hi(slot, now), "slot_ok": slot_ok},
            "other_quotes": [], "haggles_used": haggles, "last_lines": transcript[-600:]})
    move, reason = decide.next_move(total, slot_ok, budget, probs, haggles, decide.near_miss(slot, start, end))
    target = decide.haggle_target(total, budget, haggles) if move == "haggle" else None
    if move == "haggle":
        store.update_job(job_id, phone_haggles=haggles + 1)
    line = calls.fill(move, calls.FALLBACK[move], {"target": target} if target else {})["hi"]
    store.add_event(job_id, "phone_decision", price=price, visit_charge=visit_charge, slot_iso=slot_iso, move=move, reason=reason, probs=probs)
    return {"move": move, "reason": reason, "say": line}
