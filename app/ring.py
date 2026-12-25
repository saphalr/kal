"""Rings the customer's own phone for a reminder, through Twilio. Off unless switched on, and only for numbers on the guest list."""
import logging
import os
import random
import re
import time
from xml.sax.saxutils import escape

import httpx

from . import calls, sarvam, store

log = logging.getLogger("kal")
BASE = "https://api.twilio.com"
SETTINGS = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM")
MAX_A_DAY = 10  # all numbers together
RUPEES_A_CALL = 5  # one started minute to an Indian mobile, rounded up
LATE = 15 * 60  # a computer that slept through 7 am must not ring at noon
HELLO = {"hi": "नमस्ते, मैं कल हूँ, आपका AI असिस्टेंट।", "en": "Hello, it's Kal, your AI assistant."}


class Refused(Exception):
    """The message is a key of ERRORS in app.js."""


def guests():
    return {n.strip() for n in os.getenv("PHONE_ALLOWLIST", "").split(",") if n.strip()}


def ready():
    return os.getenv("PHONE_ENABLED") == "true" and all(os.getenv(name) for name in SETTINGS) and bool(guests())


def clean(number):
    """+919876543210 from "98765 43210" or "+91-98765-43210". Without a country code it is taken as Indian."""
    number = re.sub(r"[\s().-]", "", number)
    return f"+91{number}" if re.fullmatch(r"[6-9]\d{9}", number) else number


def check(number):
    if not ready():
        raise Refused("phone off")
    if not re.fullmatch(r"\+[1-9]\d{7,14}", number) or number not in guests():
        raise Refused("phone list")


async def script(job_id, line, lang):
    """What the phone says, twice, because the first words often get lost while someone picks up."""
    words = f"{HELLO[lang]} {line[lang]}"
    say = f'<Say voice="Polly.Aditi" language="{lang}-IN">{escape(words)}</Say>'
    if site := os.getenv("PUBLIC_URL", "").rstrip("/"):  # Twilio can only fetch Kal's real voice from a public address
        line_id = store.add_line(job_id, words, calls.KAL_VOICE)
        try:
            store.audio_path(line_id).write_bytes(await sarvam.speak(words, calls.KAL_VOICE))
            say = f"<Play>{escape(site)}/api/audio/{line_id}</Play>"
        except sarvam.SarvamError as e:
            log.warning("reminder call falls back to Twilio's voice: %s", e)
    return f'<Response><Pause length="1"/>{say}<Pause length="1"/>{say}</Response>'


async def dial(job_id, number, lang):
    check(number)
    if store.count_spend("reminder_call") >= MAX_A_DAY:
        raise Refused("phone limit")
    store.add_spend("reminder_call", RUPEES_A_CALL)  # before anything is awaited, so two at once cannot pass the limit
    twiml = await script(job_id, random.choice(store.get_job(job_id)["lines"][:2]), lang)
    sid = os.environ["TWILIO_ACCOUNT_SID"]
    # No retry: a timeout may still have dialled, and nobody should be rung twice.
    try:
        async with httpx.AsyncClient(timeout=30, auth=(sid, os.environ["TWILIO_AUTH_TOKEN"])) as client:
            res = await client.post(f"{BASE}/2010-04-01/Accounts/{sid}/Calls.json", data={
                "To": number, "From": os.environ["TWILIO_FROM"], "Twiml": twiml, "Timeout": 25, "TimeLimit": 60})
    except httpx.HTTPError as e:
        log.warning("Twilio could not be reached: %s", type(e).__name__)
        raise Refused("phone failed")
    if res.status_code >= 300:
        code = re.search(r'"code":\s*(\d+)', res.text)
        log.warning("Twilio refused the call: HTTP %s, see https://www.twilio.com/docs/api/errors/%s", res.status_code, code[1] if code else "")
        raise Refused("phone failed")


async def ring_due(now=None):
    now = now or time.time()
    for job_id, number, lang, due, every, until in store.due_calls(now):
        late = now - due > LATE
        # Move the reminder on before dialling: a crash may lose a call but never repeats one.
        while every and due <= now:
            due += every * 60
        store.set_due(job_id, due) if every and due <= until else store.drop_reminder(job_id)
        if late:
            log.warning("reminder call skipped: more than %d minutes late", LATE // 60)
            continue
        try:
            await dial(job_id, number, lang)
        except Exception as e:  # one bad call must not stop the clock for the others
            log.warning("reminder call not made: %s", e)
