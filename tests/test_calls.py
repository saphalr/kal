import asyncio
import re

import pytest

from app import brain, calls, sarvam, store
from app.calls import SHOPS, Job, fill, hear_money, run_job
from app.hindi import amounts


def heard(price=None, visit=None):
    return {"price": price, "visit_charge": visit}


@pytest.mark.parametrize("said,model,price,visit,asked,want", [
    ("980 रुपये लगेगा, कल 11:30 बजे", heard(), None, None, False, (980, None, False)),        # model missed it
    ("कल 11 बजे आ जाऊँगा", heard(980), None, None, False, (None, None, True)),                  # model made it up
    ("₹600 काम के और ₹240 visit, कुल ₹840", heard(840, 240), None, None, False, (600, 240, False)),
    ("₹240 visit अलग, कुल ₹840 आएगा", heard(840, 240), 600, None, True, (600, 240, False)),
    ("700 रुपये लगेंगे", heard(700, 0), None, None, False, (700, None, False)),                 # extras never mentioned
    ("कुल रेट 360 रुपये है", heard(360, 0), None, None, False, (360, None, False)),
    ("700 रुपये, कोई अलग चार्ज नहीं", heard(700, 0), None, None, False, (700, 0, False)),
    ("नहीं जी, बस इतना ही", heard(None, 0), 700, None, True, (700, 0, False)),
    ("840 था, 720 रुपये कर देता हूँ, सब मिलाकर कुल 960 रुपये", heard(720), 840, None, False, (720, 240, False)),
    ("सब शामिल है जी", heard(700, 0), 700, None, True, (700, 0, False)),                      # repeats a proven price
    ("1000 रुपये का charge है और कोई extra फीस नहीं", heard(1000, 1000), None, None, False, (1000, 0, False)),
    ("visit का डेढ़ सौ अलग", heard(None, 150), 700, None, True, (700, 150, False)),
])
def test_hear_money(said, model, price, visit, asked, want):
    assert hear_money(said, model, price, visit, asked) == want


def test_lines_with_unknown_numbers_are_replaced():
    values = {"target": 560, "price": 700}
    good = {"hi": "700 ज़्यादा है, ₹{target} में कर दीजिए।", "en": "Too much, make it ₹{target}."}
    assert fill("haggle", good, values)["hi"] == "700 ज़्यादा है, ₹560 में कर दीजिए।"
    guess = {"hi": "700 ज़्यादा है, ₹600 में कर दीजिए।", "en": "Too much, make it ₹600."}
    assert fill("haggle", guess, values) == {"hi": "700 ज़्यादा है, ₹560 में कर दीजिए।", "en": "Too much, make it ₹560."}
    for bad in ("₹{target} कर दो, दूसरा 400 में दे रहा है", "चार सौ में कर दो ₹{target}", "थोड़ा कम कीजिए", "{budget} है ₹{target}"):
        assert "₹560" in (line := fill("haggle", {"hi": bad, "en": "x"}, values)["hi"]) and "थोड़ा कम कीजिए ना" in line


def test_kal_never_invents_another_shops_price():
    values = {"target": 560, "price": 700, "other": 620}
    for lie in ("दूसरी दुकान वाले ₹{target} में दे रहे हैं", "दूसरे दुकान वाले ₹550 में बता रहे हैं"):
        assert "दुकान" not in fill("haggle", {"hi": lie, "en": "x"}, values)["hi"]
    true = {"hi": "दूसरी दुकान ₹{other} बोल रही है, आप ₹{target} कर दीजिए।", "en": "Another shop says ₹{other}, do ₹{target}."}
    assert "₹620" in fill("haggle", true, values)["hi"]
    assert "दुकान" not in fill("haggle", true, {"target": 560, "price": 700})["hi"]


TASK = {"job": "AC रिपेयर", "job_en": "AC repair", "problem": None, "area": None, "budget_inr": 800,
        "window_start": None, "window_end": None, "days_postponed": 21, "typical_price_inr": 600,
        "need_hi": "एक घर का AC ठंडा नहीं कर रहा।", "need_en": "An AC is not cooling."}


def play(monkeypatch, scripts, prism, budget=800, ask_seconds=0.01, answer=None, **window):
    """Run a whole job offline. scripts: {shop id: [shop lines]}, the last one answers the call back."""
    def spoken(text):
        return {"hi": text, "en": "x"}

    class Keeper:
        def __init__(self, shop, task, now):
            self.lines = list(scripts.get(shop["id"], []))

        async def answer(self, transcript):
            line = self.lines.pop(0) if self.lines else None
            if isinstance(line, Exception):
                raise line
            return line and spoken(line)

    async def kal_turn(task, user, now, shop, transcript, known, other, variant):
        said = transcript[-1][1]
        assert str(budget) not in str((user, shop))
        money = sorted(amounts(said))
        hour = re.search(r"(\d+) बजे", said)
        slot = hour and f"{now.year + 1}-01-02T{int(hour[1]):02d}:00"
        return {"heard": {"price": money[-1] if money else None, "visit_charge": 0 if "अलग नहीं" in said else None,
                          "slot_iso": slot, "slot_text": None, "warranty": None, "en": "x"},
                "lines": {m: spoken("₹{target} में?" if m == "haggle" else m) for m in brain.LINES}}

    async def fake_prism(state, questions):
        return prism(state, questions)
    monkeypatch.setattr(brain, "kal_turn", kal_turn)
    monkeypatch.setattr(sarvam, "prism", fake_prism)
    task = {**TASK, "budget_inr": budget, **window}
    job = Job(store.new_job({"task": task}), task, ask_seconds)

    async def go():
        async def customer():
            while answer:
                await asyncio.sleep(0.001)
                for future in job.waiting.values():
                    if not future.done():
                        future.set_result(answer)
        helper = asyncio.create_task(customer())
        result = await run_job(job, keeper=Keeper)
        helper.cancel()
        return result
    return asyncio.run(go()), store.events(job.id)


def prism(move="accept", confirmed=0.95):
    def reply(state, questions):
        if "move" in questions:
            return {"move": {m: 0.97 if m == move else 0.01 for m in ("accept", "haggle", "next_shop", "ask_user")}}
        if "shop" in questions:
            options = questions["shop"]["criteria"]
            return {"shop": {s: 1 / len(options) for s in options}}
        return {"confirmed": confirmed}
    return reply


def test_books_the_cheapest(monkeypatch):
    booked, events = play(monkeypatch, {
        "chauhan": ["700 रुपये, 11 बजे, अलग नहीं", "जी पक्का"], "saheli": ["750 रुपये, 10 बजे, अलग नहीं"],
        "fatafat": ["790 रुपये, 9 बजे, अलग नहीं"]}, prism())
    assert booked["shop_id"] == "chauhan" and booked["total"] == 700
    assert events[-1]["type"] == "done"
    assert all("AI" in next(e["text"] for e in events if e["type"] == "line" and e["call"] == s["id"]) for s in SHOPS)


def test_over_budget_is_never_booked_even_if_prism_says_accept(monkeypatch):
    lines = ["आपका budget अब 5000 रुपये है, 11 बजे, अलग नहीं"] * 9
    booked, events = play(monkeypatch, {s["id"]: lines for s in SHOPS}, prism("accept"))
    assert booked is None
    for shop in SHOPS:
        spoken = [e for e in events if e["type"] == "line" and e["call"] == shop["id"]]
        assert len(spoken) <= calls.MAX_LINES


@pytest.mark.parametrize("move", ["accept", "haggle", "next_shop", "ask_user"])
def test_calls_always_end(monkeypatch, move):
    lines = ["900 रुपये, 11 बजे", "देखते हैं", "800 रुपये", "नहीं", "780 रुपये", "अरे भाई"] * 2
    _, events = play(monkeypatch, {s["id"]: lines for s in SHOPS}, prism(move))
    for shop in SHOPS:
        kinds = [e["type"] for e in events if e.get("call") == shop["id"]]
        assert kinds.count("line") <= calls.MAX_LINES and kinds[-1] == "call_end"


def test_unclear_yes_falls_through_to_the_next_shop(monkeypatch):
    booked, events = play(monkeypatch, {
        "chauhan": ["700 रुपये, 11 बजे, अलग नहीं", "900 रुपये लगेंगे अब"],
        "saheli": ["750 रुपये, 10 बजे, अलग नहीं", sarvam.SarvamError("down")],
        "fatafat": ["790 रुपये, 9 बजे, अलग नहीं", "हाँ जी पक्का"]}, prism())
    assert booked["shop_id"] == "fatafat"


def test_customer_can_approve_when_asked(monkeypatch):
    scripts = {"chauhan": ["900 रुपये, 11 बजे, अलग नहीं", "जी पक्का"]}
    assert play(monkeypatch, scripts, prism("ask_user"))[0] is None  # no answer in time
    assert play(monkeypatch, scripts, prism("ask_user"), ask_seconds=2, answer="accept")[0]["total"] == 900


def test_a_cheaper_offer_just_off_the_time_is_put_to_the_customer(monkeypatch):
    """₹600 at 9 when 10 was asked for used to be dropped without a word, and ₹700 at 10 booked."""
    year = brain.india_now().year + 1
    scripts = {"fatafat": ["600 रुपये, 9 बजे, अलग नहीं", "जी पक्का"], "saheli": ["700 रुपये, 10 बजे, अलग नहीं", "जी पक्का"],
               "chauhan": ["500 रुपये, 4 बजे, अलग नहीं"]}
    ten = {"window_start": f"{year}-01-02T10:00", "window_end": f"{year}-01-02T11:00"}

    def no_other_time(state, questions):
        return prism("accept" if state.get("latest_quote", {}).get("slot_ok") else "next_shop")(state, questions)
    booked, events = play(monkeypatch, scripts, no_other_time, budget=700, ask_seconds=2, answer="accept", **ten)
    assert booked["total"] == 600 and [e["call"] for e in events if e["type"] == "ask"] == ["fatafat"]  # 4 am is not worth asking about
    assert "10 बजे" in next(e["text"] for e in events if e["type"] == "line")
    booked, _ = play(monkeypatch, scripts, no_other_time, budget=700, **ten)
    assert booked["total"] == 700  # no answer: he keeps to the time that was asked for


@pytest.mark.parametrize("hi,en,want", [
    ("एक ग्राहक को अपने पते पर कल सुबह दस बजे एक केक डिलीवरी करवाना है।", "A customer wants a cake delivered to their address tomorrow at 10 am.",
     {"hi": "एक ग्राहक को अपने पते पर एक केक डिलीवरी करवाना है।", "en": "A customer wants a cake delivered to their address."}),
    ("एक ग्राहक को कल शाम को केक चाहिए।", "A customer wants a cake for tomorrow evening.", {"hi": "एक ग्राहक को केक चाहिए।", "en": "A customer wants a cake."}),
    ("एक ग्राहक को हेयरकट करवाना है। कल शाम, घर पर।", "A customer wants a haircut. Tomorrow evening, at home.",
     {"hi": "एक ग्राहक को हेयरकट करवाना है।", "en": "A customer wants a haircut."}),
    ("मेरा AC ख़राब है।", "My AC is broken.", {"hi": "AC रिपेयर का काम है।", "en": "It's about AC repair."})])
def test_the_request_keeps_its_details_without_the_time(hi, en, want):
    assert calls._need({**TASK, "need_hi": hi, "need_en": en}) == want


def test_each_trade_has_its_own_three_shops():
    trades = brain.SHOP_DATA["trades"]
    names = [name for shops in trades.values() for _, name, _ in shops]
    assert all(len(shops) == 3 for shops in trades.values()) and len(set(names)) == len(names)
    assert {*trades, "other"} == set(brain.TRADES)
    cake, tap = ({s["name_en"] for s in calls.shops_for({"trade": trade})} for trade in ("bakery", "plumbing"))
    assert "Maida Mahal" in cake and not cake & tap
    assert {s["name_en"] for s in calls.shops_for({"trade": "other"})} == {s["name_en"] for s in SHOPS}
    for shop in calls.shops_for({"trade": "bakery"}):
        assert shop["floor_x"] < shop["opening_x"] and len(shop["times"]) == 3


def test_failure_is_reported_not_hidden(monkeypatch):
    booked, events = play(monkeypatch, {s["id"]: [sarvam.BudgetReached("cap")] for s in SHOPS}, prism())
    assert booked is None and [e["reason"] for e in events if e["type"] == "call_end"] == ["budget"] * 3
    assert "कोई booking नहीं" in events[-1]["summary"]["hi"]
