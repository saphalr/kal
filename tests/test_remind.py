import asyncio
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import brain, main, sarvam
from app.hindi import reminder_time

NOW = datetime(2026, 12, 25, 14, 20)  # a Friday afternoon


@pytest.mark.parametrize("text,first,every", [
    ("हर घंटे पानी पीने की याद दिलाना", "25T15:20", 60),
    ("हर 45 मिनट में 2 गिलास पानी", "25T15:05", 45),
    ("har do ghante me paani", "25T16:20", 120),
    ("हर आधे घंटे में उठकर चलने को बोलना", "25T14:50", 30),
    ("remind me to drink water every hour", "25T15:20", 60),
    ("शाम 5 बजे से हर घंटे पानी", "25T17:00", 60),
    ("2 गोली खानी है, 10 मिनट बाद याद दिलाना", "25T14:30", None),
    ("डेढ़ घंटे बाद दूध बंद करना है", "25T15:50", None),
    ("घंटे भर में नहीं, साढ़े तीन घंटे के बाद फ़ोन करना है", "25T17:50", None),
    ("remind me in 20 minutes to call home", "25T14:40", None),
    ("रात 9 बजे दवाई की याद दिलाना", "25T21:00", None),
    ("पाँच बजे माँ को फ़ोन करना है", "25T17:00", None),
    ("साढ़े पाँच बजे चाय", "25T17:30", None),
    ("5:30 pm gym", "25T17:30", None),
    ("8 बजे दूध लेना है", "25T20:00", None),
    ("कल सुबह 8 बजे टिफ़िन", "26T08:00", None),
    ("सुबह 10 बजे बिल भरना है", "26T10:00", None),
    ("रात 12 बजे बर्थडे विश करना है", "26T00:00", None),
    ("आज रात 1 बजे मैच है", "26T01:00", None),
    ("call mom at 9 tonight", "25T21:00", None),
    ("remind me to pay the bill tomorrow at 10 am", "26T10:00", None),
    ("turn off the gas in half an hour", "25T14:50", None),
    ("stretch every half hour", "25T14:50", 30),
    ("check the oven in an hour", "25T15:20", None),
    ("water the plants in the evening", "25T18:00", None),
    ("gym at 6", "25T18:00", None),
    ("take the bins out at 7:30 in the evening", "25T19:30", None),
    ("शाम को पौधों में पानी डालना है", "25T18:00", None),
    ("शाम 6 बजे 30 मिनट टहलना है", "25T18:00", None),
])
def test_reads_the_time(text, first, every):
    got = reminder_time(text, NOW)
    assert (got[0].isoformat(timespec="minutes"), got[1]) == (f"2026-12-{first}", every)


def test_reads_the_end():
    for text in ("हर घंटे पानी, रात 9 बजे तक", "water every hour until 9 pm", "water every hour till 9"):
        assert reminder_time(text, NOW)[1:3] == (60, datetime(2026, 12, 25, 21))


@pytest.mark.parametrize("text", ["पानी पीने की याद दिलाना", "थोड़ी देर बाद याद दिलाना", "आज सुबह 9 बजे दवाई", "30 मिनट टहलना है", "drink water", "walk for 30 minutes"])
def test_unclear_time_is_asked_about(text):
    assert reminder_time(text, NOW) is None


@pytest.fixture
def client(monkeypatch):
    async def write(text):
        return [{"hi": "पानी पीना", "en": "Drink water"}] + [{"hi": f"पानी पीजिए {n}", "en": "Drink"} for n in range(3)]
    monkeypatch.setattr(brain, "write_reminder", write)
    monkeypatch.setattr(brain, "india_now", lambda: NOW)
    main._visits.clear()
    with TestClient(main.app) as client:
        yield client


def test_remind_route(client):
    def send(text):
        return client.post("/api/remind", data={"text": text})
    got = send("हर घंटे पानी, रात 9 बजे तक").json()
    assert (got["first_in"], got["every"], got["until_in"]) == (3600, 60, 24000)
    assert got["okay"]["hi"] == "ठीक है, हर घंटे याद दिलाऊँगा।" and len({x["line"] for x in got["lines"]}) == 3
    assert send("पानी पीना है").json() == {"said": "पानी पीना है", "when": None}
    far = send("कल शाम 5 बजे").json()
    assert (far["first_in"], far["until_in"], far["can_phone"]) == (96000, 182400, False)
    assert send("in 200 hours").json()["detail"] == "far"
    assert send(" ").status_code == 400
    nepal = client.post("/api/remind", data={"text": "रात 9 बजे पानी", "utc_offset": 345}).json()
    assert nepal["first_in"] == send("रात 9 बजे पानी").json()["first_in"] - 900


@pytest.mark.parametrize("text", ["रात 9 बजे दवाई", "sugar ki dawai raat 9 baje", "सुबह 10 बजे इंसुलिन लेना है", "remind me to take my pills at 9 pm"])
def test_health_reminders_use_fixed_words(monkeypatch, text):
    async def chat(*args, **kwargs):
        return "दवाई लेना | Take medicine\n" + "असर दिखाएगी। | It will work soon.\n" * 3
    monkeypatch.setattr(sarvam, "chat", chat)
    label, *lines = asyncio.run(brain.write_reminder(text))
    assert label["en"] == "Take medicine" and lines == brain.careful_lines(label)
