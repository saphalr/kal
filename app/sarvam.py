"""The only file that talks to Sarvam: four calls, retry, cost meter, fixtures."""
import asyncio
import base64
import hashlib
import json
import os
import re
import time
from collections import defaultdict, deque
from pathlib import Path

import httpx

from . import store

BASE = "https://api.sarvam.ai"
FIXTURES = Path(__file__).parent.parent / "fixtures"
DEFAULT_CAP_INR = 150
PER_MINUTE = {"chat": 55, "prism": 110, "stt": 140, "tts": 140}  # a little under Sarvam's limits
_sent = defaultdict(deque)


class SarvamError(Exception):
    pass


class BudgetReached(SarvamError):
    pass


def cap():
    return float(os.getenv("SARVAM_DAILY_BUDGET_INR") or DEFAULT_CAP_INR)


def _fixture(api, request):
    digest = hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    return FIXTURES / f"{api}-{digest}.json"


async def _pace(api):
    """Wait for a free place in the last minute, so a busy site slows down and doesn't drop calls."""
    sent = _sent[api]
    while True:
        now = time.monotonic()
        while sent and sent[0] < now - 60:
            sent.popleft()
        if len(sent) < PER_MINUTE[api]:
            return sent.append(now)
        await asyncio.sleep(sent[0] + 60 - now + 0.05)


async def _post(api, path, request, cost, **kwargs):
    """`request` identifies the call for fixtures; KAL_FIXTURES is unset (live), "record" or "replay"."""
    mode = os.getenv("KAL_FIXTURES")
    fixture = _fixture(api, request)
    if mode in ("record", "replay") and fixture.exists():
        return json.loads(fixture.read_text(encoding="utf-8"))["response"]
    if mode == "replay":
        raise SarvamError(f"no fixture {fixture.name} for this {api} request")
    if store.spent() >= cap():
        raise BudgetReached(f"spending cap of ₹{cap():g} reached")
    key = os.getenv("SARVAM_API_KEY")
    headers = {"api-subscription-key": key} if key else {}
    error = None
    for attempt in range(4):
        if attempt:
            await asyncio.sleep(2 ** attempt)
        await _pace(api)
        try:
            async with httpx.AsyncClient(base_url=BASE, headers=headers, timeout=45) as client:
                res = await client.post(path, **kwargs)
        except httpx.TransportError as e:
            error = f"{api}: {type(e).__name__}"
            continue
        if res.status_code == 200:
            data = res.json()
            store.add_spend(api, cost(data))
            if mode == "record":
                FIXTURES.mkdir(exist_ok=True)
                fixture.write_text(json.dumps({"request": request, "response": data}, ensure_ascii=False, indent=1), encoding="utf-8")
            return data
        error = f"{api}: HTTP {res.status_code} {res.text[:300]}"
        if res.status_code != 429 and res.status_code < 500:
            break
    raise SarvamError(error)


async def transcribe(audio, filename="note.wav", content_type="audio/wav", mode="codemix"):
    fields = {"model": "saaras:v4", "mode": mode, "language_code": "hi-IN"}
    request = {**fields, "sha": hashlib.sha256(audio).hexdigest()}
    # Browser recordings carry no reliable length, so charge the 30 second maximum.
    data = await _post("stt", "/speech-to-text", request, lambda _: 0.49 / 2,
                       data=fields, files={"file": (filename, audio, content_type)})
    return data["transcript"].strip()


async def chat(system, user, schema=None, max_tokens=700, temperature=0.5, retries=2):
    body = {
        "model": "sarvam-105b",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "reasoning_effort": None,  # reasoning is on by default and can eat max_tokens
        "temperature": temperature,
        "max_tokens": max_tokens,
        "frequency_penalty": 0.2,  # without it, JSON output sometimes ends in endless blank lines
    }
    if schema:
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": "reply", "strict": True, "schema": schema}}
    data = await _post("chat", "/v1/chat/completions", body, json=body, cost=lambda d: (
        d["usage"]["prompt_tokens"] * 10 + d["usage"]["completion_tokens"] * 25) / 1e6)
    choice = data["choices"][0]
    if not schema:
        return choice["message"]["content"] or ""
    try:
        return json.loads(choice["message"]["content"])
    except (TypeError, ValueError):
        if retries and os.getenv("KAL_FIXTURES") != "replay":  # it sometimes runs on until max_tokens
            return await chat(system, user, schema, max_tokens + 200, temperature + 0.15, retries - 1)
        raise SarvamError(f"chat: unusable output, finish_reason={choice['finish_reason']}")


async def prism(state, questions):
    """Returns {question: probabilities dict} for choice and {question: float} for noul."""
    body = {"model": "sarvam-prism", "state": state, "questions": questions}
    data = await _post("prism", "/v2/systemone", body, lambda d: d["usage"]["input_tokens"] * 4 / 1e6, json=body)
    return {k: a["noul"] if a["type"] == "noul" else a["probabilities"] for k, a in data["answers"].items()}


async def speak(text, speaker, pace=1.0):
    language = "hi-IN" if re.search("[\u0900-\u097f]", text) else "en-IN"  # the same voices speak both
    body = {"model": "bulbul:v4-flash", "text": text[:2500], "language_code": language, "speaker": speaker,
            "pace": pace, "output_audio_codec": "mp3", "enable_preprocessing": True}
    data = await _post("tts", "/text-to-speech", body, lambda _: len(body["text"]) * 2 / 1000, json=body)
    return base64.b64decode(data["audios"][0])
