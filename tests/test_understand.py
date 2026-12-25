import asyncio
import re
from datetime import datetime

import pytest

from app import sarvam
from app.brain import extract_task
from app.hindi import amounts, numbers, said_span, says_hour, slot_hi, window_hi

NOW = datetime(2026, 12, 25, 10, 0)  # a Friday


@pytest.mark.parametrize("text,value", [
    ("ढाई सौ", 250), ("सवा तीन सौ", 325), ("साढ़े चार सौ", 450), ("पौने पाँच सौ", 475), ("डेढ़ हज़ार", 1500),
    ("650", 650), ("₹1,200", 1200), ("पाँच सौ पचास", 550), ("एक हज़ार दो सौ पचास", 1250), ("सवा सौ", 125),
    ("saadhe chaar sau", 450), ("८०० रुपये", 800), ("12 सौ", 1200), ("पाँच सौ निन्यानवे", 599), ("1.5 हज़ार", 1500),
])
def test_number(text, value):
    assert numbers(text) == [value]


def test_numbers_in_a_sentence():
    assert numbers("विज़िट के डेढ़ सौ अलग, काम के 650, साढ़े दस बजे") == [150, 650, 10.5]
    assert numbers("650-700 लगेंगे") == [650, 700]
    assert numbers("देखते हैं भाई") == []


def test_hours():
    assert says_hour("साढ़े दस बजे", datetime(2026, 12, 26, 10, 30))
    assert says_hour("शाम पाँच बजे", datetime(2026, 12, 26, 17, 0))
    assert not says_hour("ग्यारह बजे", datetime(2026, 12, 26, 10, 0))


def test_dates_in_hindi():
    assert slot_hi(datetime(2026, 12, 26, 10, 30), NOW) == "कल सुबह साढ़े 10 बजे"
    assert slot_hi(datetime(2026, 12, 30, 13, 30), NOW) == "बुधवार, 30 दिसंबर दोपहर डेढ़ बजे"
    assert window_hi(datetime(2026, 12, 26, 8), datetime(2026, 12, 26, 12), NOW) == "कल सुबह"
    assert window_hi(datetime(2026, 12, 26, 10), datetime(2026, 12, 26, 11), NOW) == "कल सुबह 10 बजे"


# text, budget, window start, window end, days postponed, word expected in the job
REQUESTS = [
    ("मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा, बजट 800 रुपये, कल सुबह किसी को बुला दो।", 800, "2026-12-26T08:00", "2026-12-26T12:00", 21, "AC"),
    ("कल से नल टपक रहा है, आज शाम को किसी प्लंबर को भेज दो, पाँच सौ तक।", 500, "2026-12-25T16:00", "2026-12-25T20:00", 1, "नल|प्लंबर|प्लंबिंग"),
    ("कल शाम को गीज़र ठीक करवाना है, डेढ़ हज़ार से ज़्यादा नहीं दूँगा।", 1500, "2026-12-26T16:00", "2026-12-26T20:00", None, "गीज़र"),
    ("washing machine ek mahine se kharab hai, parso subah koi aa jaye, budget 1200", 1200, "2026-12-27T08:00", "2026-12-27T12:00", 30, "मशीन|washing"),
    ("यार पंखा आवाज़ कर रहा है, कल दोपहर को बुला लो।", None, "2026-12-26T12:00", "2026-12-26T16:00", None, "पंखा|पंखे|फैन|fan"),
    ("RO की सर्विस करानी है, साढ़े चार सौ रुपये में हो जाए तो बढ़िया।", 450, None, None, None, "RO"),
    ("दरवाज़े का ताला अटक रहा है दस दिन से, लाजपत नगर में, रविवार को आ जाएँ, सात सौ तक।", 700, "2026-12-27T08:00", "2026-12-27T20:00", 10, "ताल"),
    ("फ्रिज कल रात से बंद है! आज ही चाहिए कोई, दो हज़ार तक दे दूँगी।", 2000, "2026-12-25", "2026-12-25", 1, "फ्रिज|फ़्रिज"),
    ("सोफ़ा साफ़ करवाना है, सोमवार शाम, budget ₹1,800", 1800, "2026-12-28T16:00", "2026-12-28T20:00", None, "सोफ़ा|सोफा"),
    ("कल और परसों में कभी भी इलेक्ट्रीशियन बुला दो, switchboard दो हफ़्ते से जल रहा है, 600 रुपये।", 600, "2026-12-26", "2026-12-27", 14, "इलेक्ट्री|स्विच|switch|बिजली"),
    ("बजट ढाई सौ है, साइकिल का पंक्चर, परसों शाम पाँच बजे के बाद।", 250, "2026-12-27T17:00", "2026-12-27T20:00", None, "पंक्चर|पंचर|साइकिल"),
    ("कल एक आदमी आया था पर चिमनी साफ़ नहीं की, अब कल सुबह किसी और को भेजो, 900 में।", 900, "2026-12-26T08:00", "2026-12-26T12:00", None, "चिमनी"),
    ("My AC hasn't been cooling for three weeks. Budget 800 rupees, send someone tomorrow morning.", 800, "2026-12-26T08:00", "2026-12-26T12:00", 21, "AC|एसी"),
    ("Kitchen tap is leaking, can someone come this evening?", None, "2026-12-25T16:00", "2026-12-25T20:00", None, "नल|tap|प्लंबर"),
    ("Geyser repair tomorrow after 5 pm, budget 900", 900, "2026-12-26T17:00", "2026-12-26T20:00", None, "गीज़र|गीजर|गैज़र|Geyser|geyser"),
    ("कल सुबह 10 बजे तक प्लंबर भेज दो, 500 में", 500, "2026-12-26T08:00", "2026-12-26T10:00", None, "प्लंबर|प्लम्बर|प्लंबिंग"),
    ("Haircut tomorrow at 6 pm, under 400. I've been putting it off for a month.", 400, "2026-12-26T18:00", "2026-12-26T19:00", 30, "हेयरकट|बाल"),
    ("कल शाम 6 बजे हेयरकट, 300 में", 300, "2026-12-26T18:00", "2026-12-26T19:00", None, "हेयरकट|बाल"),
    ("1 kg chocolate birthday cake tomorrow evening, budget 900", 900, "2026-12-26T16:00", "2026-12-26T20:00", None, "केक"),
    ("कुत्ते को नहलाना है कल सुबह, 800 तक", 800, "2026-12-26T08:00", "2026-12-26T12:00", None, "कुत्त|डॉग"),
    ("Fix my geyser day after tomorrow, under fifteen hundred", 1500, "2026-12-27T08:00", "2026-12-27T20:00", None, "गीज़र|गीजर|गैज़र|Geyser|geyser"),
    ("नमस्ते, सुनो ना, कुछ काम करवाना था।", None, None, None, None, None),
]


@pytest.mark.parametrize("text,budget,start,end,days,job", REQUESTS)
def test_request(text, budget, start, end, days, job):
    task = asyncio.run(extract_task(text, NOW))
    assert task["budget_inr"] == budget
    assert (task["window_start"] or "").startswith(start or "") and bool(task["window_start"]) == bool(start)
    assert (task["window_end"] or "").startswith(end or "")
    if days:
        assert task["days_postponed"] == days
    if job:
        assert any(word.lower() in task["job"].lower() for word in job.split("|"))
    else:
        assert task["job"] is None
    assert "मेर" not in (task["need_hi"] or "")
    assert "टाल" not in (task["problem"] or "") and "देरी" not in (task["problem"] or "")
    assert bool(task["missing_question_hi"]) == (not (budget and start and job))


def test_amounts_are_money_only():
    assert amounts("कल सुबह 11 बजे, 700 रुपये लगेंगे") == {700}
    assert amounts("₹600 काम के, ₹240 visit, कुल ₹840") == {600, 240, 840}
    assert amounts("ठीक है, 11 बजे") == set()


@pytest.mark.parametrize("text,day", [
    ("गीज़र गरम नहीं कर रहा, परसों शाम को किसी को बुला दो।", 2),
    ("पंखा परसों से ख़राब है, कल सुबह किसी को बुला दो", 1),
    ("कल फ्रिज बंद हो गया, आज शाम को भेजो", 0),
    ("AC theek karana hai kal subah", 1),
    ("कल या परसों, जब हो सके", None),
    ("नल कल से टपक रहा है", None),
    ("पंखा कल टूट गया कल सुबह भेजो", None),   # too tangled: leave it to the model
    ("कलकत्ता वाला पंखा ठीक करना है", None),
])
def test_day_words(text, day):
    from app.hindi import said_day
    assert said_day(text) == day


@pytest.mark.parametrize("start,end", [
    (None, None), ("2026-12-27T16:00", "2026-12-27T20:00"), ("2026-12-26T16:00", "2026-12-26T16:00"), ("2026-12-26T20:00", "2026-12-26T16:00")])
def test_code_repairs_a_missing_or_wrong_date(monkeypatch, start, end):
    from datetime import datetime

    from app import brain, sarvam

    async def chat(*args, **kwargs):
        return {"job": "गीज़र रिपेयर", "job_en": "Geyser repair", "problem": None, "need_hi": "x", "need_en": "x", "area": None, "budget_inr": None,
                "window_start": start, "window_end": end, "days_postponed": None, "typical_price_inr": 500}
    monkeypatch.setattr(sarvam, "chat", chat)
    task = asyncio.run(brain.extract_task("गीज़र ख़राब है, परसों शाम को किसी को बुला दो", datetime(2026, 12, 24, 22, 0)))
    assert (task["window_start"], task["window_end"]) == ("2026-12-26T16:00", "2026-12-26T20:00")


@pytest.mark.parametrize("text,days", [
    ("मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा", 21), ("hasn't been cooling for three weeks", 21), ("washing machine ek mahine se kharab hai", 30),
    ("दस दिन से अटक रहा है", 10), ("broken for a month", 30), ("डेढ़ महीने से", 45), ("फ्रिज कल रात से बंद है", None), ("come any day", None)])
def test_spans(text, days):
    assert said_span(text) == days


@pytest.mark.parametrize("text,who", [
    ("Finish my assignment, it's been two weeks", "user"), ("Study for my maths exam", "user"), ("Find me a maths tutor, tomorrow evening, 600", "shop"),
    ("माँ को फ़ोन करना है", "user"), ("I keep putting off going to the gym", "user"), ("Get my sofa cleaned tomorrow morning", "shop"), ("नल टपक रहा है", "shop")])
def test_who_has_to_do_it(text, who):
    task = asyncio.run(extract_task(text, NOW))
    assert task["who"] == who and task["job"]
    assert bool(task["missing_question_hi"]) == (who == "shop" and not (task["budget_inr"] and task["window_start"]))


@pytest.mark.parametrize("text,invented", [
    ("Get a plumber tomorrow morning, 500", "tap|leak|नल"), ("Order a cake for tomorrow evening, 700", "chocolate|birthday|kilo|चॉकलेट|किलो"),
    ("Get flowers delivered tomorrow at 6 pm, 500", "500|पाँच सौ")])
def test_shops_hear_nothing_invented_and_no_budget(text, invented):
    task = asyncio.run(extract_task(text, NOW))
    assert task["job"] and not re.search(invented, " ".join(filter(None, (task[k] for k in ("job", "job_en", "problem", "need_hi", "need_en")))), re.I)


def test_budget_never_hides_in_the_details(monkeypatch):
    async def chat(*args, **kwargs):
        return {"who": "shop", "job": "फूल", "job_en": "flowers", "problem": "500 रुपये में फूल", "need_hi": "फूल चाहिए।", "need_en": "Flowers.",
                "area": None, "budget_inr": 500, "window_start": None, "window_end": None, "days_postponed": None, "typical_price_inr": 500}
    monkeypatch.setattr(sarvam, "chat", chat)
    assert asyncio.run(extract_task("flowers for 500", NOW))["problem"] is None


@pytest.mark.parametrize("text,trade", [
    ("केक चाहिए कल शाम, 900 तक", "bakery"), ("नल टपक रहा है, कल सुबह, 500 तक", "plumbing"), ("Haircut tomorrow at 6 pm, under 400", "salon_beauty"),
    ("Find me a maths tutor, tomorrow evening, 600", "tuition"), ("मेरा AC ठंडा नहीं कर रहा", "appliance_repair")])
def test_trade(text, trade):
    assert asyncio.run(extract_task(text, NOW))["trade"] == trade
