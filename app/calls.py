"""One call loop. The mode only changes who answers: a simulated shopkeeper or a human in the browser."""
import asyncio
import logging
import random
import re
import time
from datetime import datetime, timedelta

from . import brain, decide, sarvam, store
from .hindi import amounts, numbers, parse_iso, says_hour, says_price, slot_en, slot_hi, window_en, window_hi

log = logging.getLogger("kal")
SHOPS = brain.SHOP_DATA["characters"]
HOURS = ["09:30", "10:00", "11:30", "13:00", "16:00", "17:00", "18:30", "19:00"]
KAL_VOICE = "aditya_hi_conversational"
MAX_LINES = 8
ASK_SECONDS = 60

# Kal always says it is an AI, so this part is never left to the model.
INTROS = [
    {"hi": "नमस्ते! मेरा नाम कल है, मैं एक AI असिस्टेंट हूँ, {user} की तरफ़ से फ़ोन कर रहा हूँ।",
     "en": "Hello! My name is Kal. I'm an AI assistant, calling for {user}."},
    {"hi": "हैलो जी, मैं AI असिस्टेंट हूँ, नाम है कल। {user} के लिए फ़ोन किया है।",
     "en": "Hello, I'm an AI assistant, my name is Kal. I'm calling for {user}."},
    {"hi": "नमस्कार! {user} की तरफ़ से फ़ोन है। मैं उनका AI असिस्टेंट, कल।",
     "en": "Hello! This call is for {user}. I'm their AI assistant, Kal."},
]
QUESTIONS = [
    {"hi": "{window} हो पाएगा? और सब मिलाकर कितना लगेगा?", "en": "Could you do it {window}? And how much in total?"},
    {"hi": "{window} के लिए हो सकता है क्या? पूरा ख़र्चा कितना आएगा?", "en": "Is {window} possible? What would it cost, all in?"},
    {"hi": "{window} हो जाएगा? और कुल पैसे कितने लगेंगे?", "en": "Can it be done {window}? And what's the total?"},
]
EXTRAS = [
    {"hi": "₹{price} और {slot}, ठीक है। बस ये बताइए, कोई और charge अलग से तो नहीं लगेगा?",
     "en": "₹{price}, {slot}, fine. Is there any other charge on top?"},
    {"hi": "अच्छा, ₹{price} में {slot}। इसमें सब आ गया ना, अलग से कोई charge तो नहीं?",
     "en": "So ₹{price}, {slot}. That covers everything, no extra charges?"},
    {"hi": "चलिए ₹{price} ठीक लग रहा है। बाद में कोई और charge तो नहीं जुड़ेगा?",
     "en": "₹{price} sounds all right. No other charge gets added later?"},
]
# Used when the model's line breaks a rule, such as writing its own number.
FALLBACK = {
    "accept": {"hi": "ठीक है जी, ग्राहक से पूछकर दो मिनट में वापस फ़ोन करता हूँ।", "en": "All right, I'll check with the customer and call back in two minutes."},
    "haggle": {"hi": "थोड़ा कम कीजिए ना, सब मिलाकर ₹{target} में हो जाएगा?", "en": "Can you come down a bit? ₹{target}, all included?"},
    "next_shop": {"hi": "ठीक है जी, अभी रहने देते हैं। समय देने के लिए शुक्रिया।", "en": "All right, let's leave it for now. Thanks for your time."},
    "ask_user": {"hi": "एक मिनट रुकिए, मैं ग्राहक से पूछ लेता हूँ।", "en": "One minute, let me ask the customer."},
    "clarify": {"hi": "एक बार साफ़ बता दीजिए, कुल कितने रुपये और कितने बजे?", "en": "Could you say clearly: how much in total, and what time?"},
}
NEED_PRICE = {"hi": "कुल कितने रुपये लगेंगे, एक बार साफ़ बता दीजिए?", "en": "How much in total? Please say it clearly once."}
NEED_TIME = {"hi": "और कितने बजे हो पाएगा, पक्का time बता दीजिए?", "en": "And what time exactly?"}
OTHER_SHOP = re.compile("दूसर|दुकान|कहीं और|किसी और|और जगह|other shop|another shop|elsewhere", re.I)
NOT_ENGLISH = re.compile("[\u0900-\u097f]|\\b(hai|hain|nahi|nahin|mein|lagega|lagenge|hoga|raha|rahi|aur|ka|ki|ke)\\b", re.I)
ASKS_IF_HUMAN = re.compile("इंसान|इन्सान|रोबोट|असली आदमी|कंप्यूटर|कम्प्यूटर|रिकॉर्डिंग|एआई|ए आई|\\b(robot|computer|recording|human|bot|AI)\\b", re.I)
SAYS_AI = {"hi": "जी, मैं इंसान नहीं, AI असिस्टेंट हूँ।", "en": "I'm not a person, I'm an AI assistant."}
NO_EXTRAS = re.compile("(कोई|और|extra|एक्स्ट्रा|अलग|अतिरिक्त).*(नहीं|नही)")
ABOUT_EXTRAS = re.compile("चार्ज|charge|विज़िट|विजिट|visit|अलग|एक्स्ट्रा|extra|ऊपर से|शामिल|इसी में|फ़ीस|फीस|fee", re.I)


def fill(move, line, values):
    """Put real numbers into a line. A line that breaks a rule is replaced by the fallback.

    A value is either the same in both languages or a (Hindi, English) pair."""
    allowed = {v for v in values.values() if isinstance(v, (int, float))}
    claim = move == "haggle" and OTHER_SHOP.search(line["hi"] + line["en"])
    honest = not claim or "{other}" in line["hi"] or values.get("other") in numbers(line["hi"])
    if move == "haggle" and honest and "{target}" not in line["hi"]:
        # The model tends to guess an offer. Keep its words, use our number.
        guess = {g for g in re.findall(r"₹\s?([\d,]+)", line["hi"]) if int(g.replace(",", "") or 0) not in allowed}
        if len(guess) == 1:
            line = {lang: re.sub(rf"(?<!\d){guess_}(?!\d)", "{target}", text) for guess_ in guess for lang, text in line.items()}
    bare = re.sub(r"\{\w+\}", " ", line["hi"])
    wanted = set(re.findall(r"\{(\w+)\}", line["hi"] + line["en"]))
    risky = [n for n in numbers(bare) if n >= 13] + [n for t in re.findall(r"\d[\d,.:]*", bare) for n in numbers(t)]
    if (not honest or any(n not in allowed for n in risky) or re.search(r"[{}]", bare)
            or not wanted <= set(values) or move == "haggle" and "{target}" not in line["hi"]):
        log.info("fallback for %s: %s", move, line["hi"])
        line = FALLBACK[move]
    line = {lang: " ".join(text.split()) for lang, text in line.items()}

    def put(text, lang):
        return re.sub(r"\{(\w+)\}", lambda m: str(v[lang] if isinstance(v := values[m[1]], tuple) else v), text)
    return {"hi": put(line["hi"], 0), "en": put(line["en"], 1)}


SAID_WHEN = (re.compile(r"(?:(?:आज|कल|परसों)\s+)?(?:(?:सुबह|दोपहर|शाम|रात)\s+)?(?:साढ़े\s+|सवा\s+|पौने\s+)?\S+\s+बजे\s*(?:तक\s+)?"
                        r"|(?:आज|कल|परसों)\s+(?:(?:सुबह|दोपहर|शाम|रात)\s+)?(?:(?:को|में|के लिए|तक)\s+)?"),
             re.compile(r"(?:\s+(?:today|tonight|tomorrow))?(?:\s+(?:at|by|around|before|after))?\s+\d[\d:]*\s*[ap]m\b"
                        r"|(?:\s+(?:for|by))?\s+(?:today|tonight|tomorrow)(?:\s+(?:morning|afternoon|evening|night))?\b", re.I))


def _need(task):
    """The request in one sentence. The question after it names the time, so a time in here is taken out."""
    hi, en = (rx.sub("", re.match(r"[^।.?!]*[।.?!]?", task[key] or "")[0]) for rx, key in zip(SAID_WHEN, ("need_hi", "need_en")))
    if not hi or not en or any(n >= 13 for n in numbers(hi)) or re.search(r"[\d{}]|मेर[ाीे]|हमार[ाीे]", hi + en):
        return {"hi": f"{task['job']} का काम है।", "en": f"It's about {task['job_en']}."}
    return {"hi": hi, "en": en}


def shops_for(task, dice=random):
    """The same three characters behind names that fit the job, with new prices, extra charges and free hours each time."""
    names = brain.SHOP_DATA["trades"].get(task.get("trade")) or [(s["name"], s["name_en"], s["owner"]) for s in SHOPS]
    shops = [{**s, "name": name, "name_en": name_en, "owner": owner,
              "opening_x": s["opening_x"] * dice.uniform(0.85, 1.2), "floor_x": s["floor_x"] * dice.uniform(0.9, 1.1),
              "visit_x": dice.choice([0, 0.25, 0.4]) if s["visit_x"] else 0,
              "times": sorted(dice.sample(HOURS, 3))} for s, (name, name_en, owner) in zip(SHOPS, names)]
    dice.shuffle(shops)
    return shops


class SimKeeper:
    """Sarvam 105B plays the shopkeeper from a private persona that Kal's prompts never see."""

    def __init__(self, shop, task, now):
        self.shop, self.job, self.earlier = shop, f"{task['job']} ({task['problem'] or 'no details'})", ()
        price = task["typical_price_inr"]
        first = parse_iso(task["window_start"]) or now + timedelta(days=1)
        slots = [datetime.combine(first.date() + timedelta(days=d), datetime.strptime(t, "%H:%M").time())
                 for d in (0, 1) for t in shop["times"]]
        opening, floor = _tens(price * shop["opening_x"]), _tens(price * shop["floor_x"])
        self.prices = [opening, _tens((opening + floor) / 2), floor]
        self.price, self.pushes = opening, 0
        self.persona = {"visit": _tens(price * shop["visit_x"]),
                        "slots": ", ".join(slot_hi(s, now) for s in slots if s > now + timedelta(hours=1))}

    async def answer(self, transcript):
        last_price = self.price
        offers = [n for n in amounts(transcript[-1][1]) if n < last_price]
        if offers and not self.earlier and self.pushes < 2:
            self.pushes += 1
            self.price = min(last_price, max(self.prices[self.pushes], min(offers)))
        return await brain.shopkeeper_line(self.shop, self.persona, self.price, last_price, self.job,
                                           transcript, self.earlier)

    def call_back(self, transcript):
        self.earlier = list(transcript)


def _tens(amount):
    return int(round(amount / 10) * 10)


class Job:
    """Everything one run shares: the task, quotes so far, and the questions waiting for the customer."""
    running = {}

    def __init__(self, job_id, task, ask_seconds=ASK_SECONDS):
        self.id, self.task, self.now, self.ask_seconds = job_id, task, brain.india_now(), ask_seconds
        self.user = (task["name"], task["name"]) if task.get("name") else ("अपने एक ग्राहक", "a customer")
        self.start, self.end = parse_iso(task["window_start"]), parse_iso(task["window_end"])
        self.quotes, self.waiting = {}, {}
        Job.running[job_id] = self

    def emit(self, type_, **data):
        store.add_event(self.id, type_, **data)

    def say(self, call, who, line, voice):
        self.emit("line", call=call, who=who, text=line["hi"], en=line["en"], line=store.add_line(self.id, line["hi"], voice))

    def slot_ok(self, slot):
        if slot is None:
            return None
        return self.start <= slot <= self.end if self.start else slot > self.now

    def offer_limit(self, haggles):
        """The most Kal offers while haggling."""
        return self.task["budget_inr"]

    async def ask(self, call, **about):
        """Pause this call and let the customer choose. No answer in time means move on."""
        future = self.waiting[call] = asyncio.get_running_loop().create_future()
        self.emit("ask", call=call, seconds=self.ask_seconds, **about)
        try:
            move = await asyncio.wait_for(future, self.ask_seconds)
        except TimeoutError:
            move = None
        del self.waiting[call]
        self.emit("answer", call=call, move=move or "next_shop", timed_out=move is None)
        return move or "next_shop"


def hear_money(said, heard, price, visit, asked_extras):
    """Update (price, visit charge) from what the model heard, believing only numbers the shopkeeper really said.
    The third value is True if the model heard a number that was not said."""
    new_price, new_visit = heard["price"], heard["visit_charge"]
    unproven = (bool(new_price) and new_price != price and not says_price(said, new_price)
                or bool(new_visit) and new_visit != visit and not says_price(said, new_visit))
    if unproven:
        return price, visit, True
    money = amounts(said)
    if new_price is None and price is None and len(money) == 1 and new_visit not in money:
        new_price = min(money)  # the model missed the only amount in the line
    if new_visit and new_visit == new_price:  # one amount cannot be both
        new_visit = 0 if NO_EXTRAS.search(said) else None
    if new_visit:
        visit = new_visit
        # "600 plus 240 visit, 840 in all": 840 is the total, not the work price.
        if new_price and (new_price - visit == price or says_price(said, new_price - visit)):
            new_price -= visit
    elif new_visit == 0 and (asked_extras or ABOUT_EXTRAS.search(said)):
        visit = 0
    price = new_price or price
    stated = [n for part in re.split("कुल|सब मिला|टोटल|total", said, flags=re.I)[1:] for n in numbers(part)[:1] if n in money]
    if price and stated and stated[-1] > price + (visit or 0):
        visit = stated[-1] - price  # the shop's own total is higher than what was heard, so believe the shop
    return price, visit, False


async def run_call(job, shop, keeper, variant=0):
    """Returns the shortlisted quote, or None."""
    call, budget = shop["id"], job.task["budget_inr"]
    transcript = []
    price = visit = slot = approved = None
    haggles = clarifies = 0
    asked_extras = False

    def kal_says(move, line, **values):
        line = fill(move, line, values)
        if len(transcript) > 1 and ASKS_IF_HUMAN.search(transcript[-1][1]) and "AI" not in line["hi"]:
            line = {lang: f"{SAYS_AI[lang]} {line[lang]}" for lang in line}  # the model sometimes dodges this
        transcript.append(("kal", line["hi"]))
        job.say(call, "kal", line, KAL_VOICE)

    def finish(result, why):
        job.emit("call_end", call=call, result=result, reason=why)

    job.emit("call_start", call=call, shop=shop["name"], shop_en=shop["name_en"])
    parts = INTROS[variant % 3], _need(job.task), QUESTIONS[variant % 3]
    kal_says("opening", {lang: " ".join(p[lang] for p in parts) for lang in ("hi", "en")}, user=job.user,
             window=(window_hi(job.start, job.end, job.now), window_en(job.start, job.end, job.now)))
    while True:
        reply = await keeper.answer(transcript)
        if not reply:
            finish("no_answer", "the shop stopped answering")
            return None
        transcript.append(("shop", reply["hi"]))
        job.say(call, "shop", reply, shop["voice"])
        last = len(transcript) >= MAX_LINES

        others = [q["total"] for s, q in job.quotes.items() if s != call and q["slot_ok"]]
        known = {"price": price, "visit_charge": visit, "time": slot and slot_hi(slot, job.now)}
        turn = await brain.kal_turn(job.task, job.user[0], job.now, shop["name"], transcript, known,
                                    bool(others) and min(others) < (price or 0) + (visit or 0), variant + haggles)
        heard, lines = turn["heard"], turn["lines"]
        if NOT_ENGLISH.search(reply["en"] or "है"):
            job.emit("subtitle", call=call, en=heard["en"])

        price, visit, unproven = hear_money(reply["hi"], heard, price, visit, asked_extras)
        offered = parse_iso(heard["slot_iso"])
        if offered and offered > job.now and says_hour(reply["hi"], offered):
            slot = offered
        total = None if price is None or unproven else price + (visit or 0)
        slot_ok = job.slot_ok(slot)
        values = {}
        if slot:  # lets the model's lines repeat the agreed hour
            values |= {"hour": slot.hour % 12 or 12, "half_hour": (slot.hour % 12 or 12) + slot.minute / 60}
        if total is not None:
            values["price"] = total
            if haggles < 2:
                values["target"] = decide.haggle_target(total, job.offer_limit(haggles), haggles)
        if slot:
            values["slot"] = slot_hi(slot, job.now), slot_en(slot, job.now)
        if others and (total is None or min(others) < total):
            values["other"] = min(others)
        quote = {"shop": shop["name"], "shop_en": shop["name_en"], "price": price, "visit_charge": visit, "total": total,
                 "slot": slot and slot_hi(slot, job.now), "slot_en": slot and slot_en(slot, job.now), "slot_iso": slot and slot.isoformat(timespec="minutes"), "slot_ok": slot_ok}
        if total is not None and slot:
            job.quotes[call] = quote

        # Decide.
        probs = None
        if total is None or slot_ok is None:
            move, reason = decide.next_move(None, None, budget, {}, haggles)
            clarifies += 1
            if clarifies > 2 or last:
                move, reason = "next_shop", "still unclear after asking"
        elif approved and total <= approved["total"] and slot == approved["slot"]:
            move, reason = "accept", "nothing added to the agreed price"
        else:
            probs = await decide.ask_prism_move({
                "task": job.task["job"], "budget": budget, "wanted_time": window_hi(job.start, job.end, job.now),
                "latest_quote": {k: quote[k] for k in ("total", "slot", "slot_ok")},
                "other_quotes": [{"total": q["total"], "slot_ok": q["slot_ok"]} for s, q in job.quotes.items() if s != call],
                "haggles_used": haggles, "last_lines": [f"{who}: {text}" for who, text in transcript[-4:]]})
            move, reason = decide.next_move(total, slot_ok, budget, probs, 2 if last else haggles,
                                            decide.near_miss(slot, job.start, job.end))
        job.emit("decision", call=call, heard=heard, quote=quote, probs=probs, move=move, reason=reason,
                 overridden=bool(probs) and move != max(probs, key=probs.get))

        # Act.
        if move == "ask_user":
            if not last:
                kal_says("ask_user", lines["ask_user"], **values)
            move = await job.ask(call, quote=quote, reason=reason, can_haggle=haggles < 2 and len(transcript) < MAX_LINES)
            reason = "the customer decided"
            if move == "haggle" and (haggles >= 2 or len(transcript) >= MAX_LINES):
                move = "next_shop"
        room = MAX_LINES - len(transcript)
        if move == "accept":
            approved = {"total": total, "slot": slot}
            if visit is None and not asked_extras and room >= 2:
                asked_extras = True
                kal_says("accept", EXTRAS[variant % len(EXTRAS)], **values)
                continue
            if room:
                kal_says("accept", lines["accept"], **values)
            finish("shortlisted", reason)
            return {**quote, "transcript": transcript}
        if move == "next_shop" or room < 2:
            if room:
                kal_says("next_shop", lines["next_shop"], **values)
            finish("dropped", reason)
            return None
        if move == "haggle":
            haggles += 1
        elif unproven or (price is None) != (slot is None):
            lines["clarify"] = NEED_TIME if total is not None else NEED_PRICE
        kal_says(move, lines[move], **values)


async def call_back(job, shop, keeper, quote):
    """Read the total and time aloud and get a clear yes. Returns True only if really booked."""
    call = shop["id"] + "-back"
    job.emit("call_start", call=call, shop=shop["name"], shop_en=shop["name_en"], back=True)
    who = f"{job.task['name']} के नाम पर " if job.task.get("name") else ""
    line = {"hi": f"{shop['owner']}, मैं कल, वही AI असिस्टेंट। {who}पक्का कर देते हैं: {quote['slot']}, "
                  f"सब मिलाकर कुल ₹{quote['total']}। ठीक है ना?",
            "en": f"It's Kal again, the AI assistant. Let's confirm: {quote['slot_en']}, ₹{quote['total']} in total. All right?"}
    job.say(call, "kal", line, KAL_VOICE)
    if hasattr(keeper, "call_back"):
        keeper.call_back(quote["transcript"])
    reply = await keeper.answer([("kal", line["hi"])])
    booked, p = False, None
    if reply:
        job.say(call, "shop", reply, shop["voice"])
        booked, p = await decide.shop_confirmed(line["hi"], reply["hi"], quote["total"],
                                                (quote["price"], quote["visit_charge"]))
        job.emit("confirm", call=call, p=p, booked=booked)
        job.say(call, "kal", {"hi": "बढ़िया, बुकिंग पक्की। बहुत शुक्रिया!", "en": "Great, it's booked. Thank you!"} if booked
                else {"hi": "अच्छा, फिर अभी रहने देते हैं। शुक्रिया।", "en": "All right, let's leave it then. Thanks."}, KAL_VOICE)
    job.emit("call_end", call=call, result="booked" if booked else "not_confirmed", reason="")
    return booked


async def run_job(job, shops=None, keeper=SimKeeper):
    """Call every shop at once, pick one, call it back and book. Always ends with a "done" event."""
    started = time.time()
    shops = shops or shops_for(job.task)
    booked = None
    try:
        job.emit("status", status="calling")
        keepers = {s["id"]: keeper(s, job.task, job.now) for s in shops}
        results = await asyncio.gather(*(run_call(job, s, keepers[s["id"]], i)
                                         for i, s in enumerate(shops)), return_exceptions=True)
        quotes = {}
        for shop, result in zip(shops, results):
            if isinstance(result, Exception):
                if not isinstance(result, sarvam.SarvamError):
                    raise result
                job.emit("call_end", call=shop["id"], result="failed", reason=_public(result))
            elif result:
                quotes[shop["id"]] = result
        if quotes:
            by_id = {s["id"]: s for s in shops}
            facts = {k: job.task[k] for k in ("job", "problem", "budget_inr")}
            order, probs = await decide.choose_shop(facts, {
                s: {k: q[k] for k in ("shop", "total", "slot")} for s, q in quotes.items()})
            job.emit("choice", order=order, probs=probs)
            for shop_id in order:
                try:
                    ok = await call_back(job, by_id[shop_id], keepers[shop_id], quotes[shop_id])
                except sarvam.SarvamError as e:
                    ok = False
                    job.emit("call_end", call=shop_id + "-back", result="failed", reason=_public(e))
                if ok:
                    booked = {k: v for k, v in quotes[shop_id].items() if k != "transcript"} | {"shop_id": shop_id}
                    break
        job.emit("done", booked=booked, seconds=round(time.time() - started),
                 days_postponed=job.task["days_postponed"], summary=summary(job, booked))
    except sarvam.SarvamError as e:
        job.emit("done", booked=None, seconds=round(time.time() - started), error=_public(e),
                 days_postponed=job.task["days_postponed"], summary=summary(job, None))
    finally:
        Job.running.pop(job.id, None)
    return booked


# ---- You be the shopkeeper: the same run_call, with a visitor on the other end ----
VISITOR_SHOP = {"id": "you", "name": "आपकी दुकान", "name_en": "Your shop", "voice": "mani_hi_conversational"}
GAME_COST = 500  # what the brief says the job costs the visitor
GAME_JOBS = [  # in the order of SHOP_JOBS in static/app.js
    {"job": "बर्थडे केक", "job_en": "Birthday cake", "problem": "एक किलो का चॉकलेट केक", "need_hi": "एक किलो का चॉकलेट केक चाहिए।", "need_en": "A customer needs a one-kilo chocolate cake."},
    {"job": "सोफ़ा सफ़ाई", "job_en": "Sofa cleaning", "problem": "सोफ़ा बहुत गंदा है", "need_hi": "एक घर में सोफ़ा साफ़ करवाना है।", "need_en": "A sofa needs cleaning."},
    {"job": "मेहंदी", "job_en": "Mehndi", "problem": "दोनों हाथों पर मेहंदी", "need_hi": "एक ग्राहक को दोनों हाथों पर मेहंदी लगवानी है।", "need_en": "A customer wants mehndi on both hands."},
]
SPEAK_SECONDS = 90


class HumanKeeper:
    """The visitor. Each answer waits for the browser to send words."""

    def __init__(self, job, seconds=SPEAK_SECONDS):
        self.job, self.seconds, self.turn = job, seconds, None

    async def answer(self, transcript):
        self.turn = asyncio.get_running_loop().create_future()
        self.job.emit("turn", call=VISITOR_SHOP["id"])
        try:
            return {"hi": await asyncio.wait_for(self.turn, self.seconds), "en": ""}
        except TimeoutError:
            return None


class Game(Job):
    """Kal has a budget the visitor cannot see. There is no customer to ask, so code plays a plain one."""

    def __init__(self, job_id, budget, now=None, kind=0):
        tomorrow = (now or brain.india_now()).date() + timedelta(days=1)
        super().__init__(job_id, {
            **GAME_JOBS[kind], "area": None, "budget_inr": budget,
            "window_start": f"{tomorrow}T09:00", "window_end": f"{tomorrow}T20:00", "days_postponed": None})
        self.keeper = HumanKeeper(self)

    def offer_limit(self, haggles):
        return self.task["budget_inr"] * (0.75 if haggles == 0 else 0.9)  # offering the whole budget would reveal it

    async def ask(self, call, quote, reason, can_haggle):
        if quote["total"] <= self.task["budget_inr"] and quote["slot_ok"]:
            return "accept"
        return "haggle" if can_haggle and quote["slot_ok"] else "next_shop"


def game_budget():
    return random.randrange(900, 1401, 50)


def who_won(total, budget, cost=GAME_COST):
    """Between the shop's cost and Kal's budget lies the money to fight over. The bigger share wins."""
    if total is None:
        return "nobody"
    yours, kals = total - cost, budget - total
    return "you" if yours > kals else "kal" if kals > yours else "tie"


async def run_game(game):
    started, quote, error = time.time(), None, None
    try:
        quote = await run_call(game, VISITOR_SHOP, game.keeper, 1)
    except sarvam.SarvamError as e:
        error = _public(e)
    total = quote and quote["total"]
    budget = game.task["budget_inr"]
    game.emit("done", total=total, slot=quote and quote["slot"], slot_en=quote and quote["slot_en"], budget=budget,
              cost=GAME_COST, winner=who_won(total, budget), seconds=round(time.time() - started), error=error)
    Job.running.pop(game.id, None)


def _public(error):
    log.warning("%s", error)
    return "budget" if isinstance(error, sarvam.BudgetReached) else "sarvam"


def voiced(job_id, line, voice=KAL_VOICE):
    """A line for the customer, who may be reading in either language. Speech is only made for the one they play."""
    return {**line, "line": store.add_line(job_id, line["hi"], voice), "line_en": store.add_line(job_id, line["en"] or line["hi"], voice)}


def summary(job, booked):
    if booked:
        line = {"hi": f"हो गया! {booked['shop']}, {booked['slot']}। कुल ₹{booked['total']} लगेंगे।",
                "en": f"Booked. {booked['shop_en']}, {booked['slot_en']}. ₹{booked['total']}, all in."}
    else:
        line = {"hi": "इस बार बात नहीं बनी। कोई booking नहीं हुई है।", "en": "No luck this time. Nothing got booked."}
    return voiced(job.id, line)
