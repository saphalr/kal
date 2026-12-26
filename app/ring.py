"""Rings the customer's own phone for a reminder, through Sarvam Voice Agents. Off unless switched on, and only for numbers on the guest list."""
import logging
import os
import random
import re
import time

import httpx

from . import phone, sarvam, store

log = logging.getLogger("kal")
SETTINGS = (*phone.ACCOUNT, "SARVAM_REMINDER_APP_ID", "SARVAM_REMINDER_APP_VERSION")
MAX_A_DAY = 10  # all numbers together
RUPEES_A_CALL = 5  # one minute of agent and line with GST, rounded up. Unanswered calls are free, but count here too
LATE = 15 * 60  # a computer that slept through 7 am must not ring at noon
HELLO = {"hi": "नमस्ते, मैं कल हूँ, आपका AI असिस्टेंट।", "en": "Hello, it's Kal, your AI assistant."}


class Refused(Exception):
    """The message is a key of ERRORS in app.js."""


def guests():
    return {n.strip() for n in os.getenv("PHONE_ALLOWLIST", "").split(",") if n.strip()}


def ready():
    return (os.getenv("PHONE_ENABLED") == "true" and all(os.getenv(name) for name in SETTINGS)
            and os.environ["SARVAM_REMINDER_APP_VERSION"].isdecimal() and bool(guests()))


def clean(number):
    """+919876543210 from "98765 43210" or "+91-98765-43210". Without a country code it is taken as Indian."""
    number = re.sub(r"[\s().-]", "", number)
    return f"+91{number}" if re.fullmatch(r"[6-9]\d{9}", number) else number


def is_number(number):
    return bool(re.fullmatch(r"\+[1-9]\d{7,14}", number))


def check(number):
    if not ready():
        raise Refused("phone off")
    if not is_number(number) or number not in guests():
        raise Refused("phone list")


async def dial(job_id, number, lang):
    check(number)
    if store.count_spend("reminder_call") >= MAX_A_DAY or store.spent() >= sarvam.cap():
        raise Refused("phone limit")
    store.add_spend("reminder_call", RUPEES_A_CALL)  # before anything is awaited, so two at once cannot pass the limit
    job = store.get_job(job_id)
    line = random.choice(job["lines"][:2])[lang]
    try:
        await phone.outbound(
            os.environ["SARVAM_REMINDER_APP_ID"], os.environ["SARVAM_REMINDER_APP_VERSION"], number,
            {"reminder": line, "asked": job["text"][:300]},
            {"initial_bot_message": f"{HELLO[lang]} {line}", "initial_language_name": {"hi": "Hindi", "en": "English"}[lang]})
    except (httpx.HTTPError, sarvam.SarvamError) as e:
        log.warning("Sarvam did not place the call: %s", str(e) or type(e).__name__)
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
