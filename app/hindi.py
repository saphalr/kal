"""Hindi numbers, clock times and dates. Every price and time shown or spoken comes from here, not the model."""
import re
import unicodedata
from datetime import datetime, timedelta

_WORDS = """शून्य/ज़ीरो/zero एक/ek/one दो/do/two तीन/teen/three चार/char/chaar/four पाँच/paanch/panch/five
छह/छः/छ/छे/chhe/chhah/six सात/saat/seven आठ/aath/eight नौ/nau/nine दस/das/ten ग्यारह/gyarah/eleven
बारह/barah/twelve तेरह/terah/thirteen चौदह/chaudah/fourteen पंद्रह/पन्द्रह/pandrah/fifteen सोलह/solah/sixteen
सत्रह/satrah/seventeen अठारह/अट्ठारह/atharah/eighteen उन्नीस/unnis/nineteen बीस/bees/twenty इक्कीस बाईस/बाइस
तेईस/तेइस चौबीस पच्चीस/pachchis/pachees छब्बीस सत्ताईस/सत्ताइस अट्ठाईस/अठाईस/अट्ठाइस उनतीस/उन्तीस तीस/tees/thirty
इकतीस/इकत्तीस बत्तीस तैंतीस/तेंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस/chalis/forty इकतालीस
बयालीस/बियालीस तैंतालीस/तिरालीस चौवालीस/चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास/उनंचास
पचास/pachas/pachaas/fifty इक्यावन बावन तिरपन/तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन/अठावन उनसठ
साठ/saath/sixty इकसठ बासठ तिरसठ/तिरेसठ चौंसठ/चौसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर/sattar/seventy
इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी/उनासी अस्सी/assi/eighty इक्यासी बयासी
तिरासी चौरासी पचासी छियासी सत्तासी/सतासी अट्ठासी/अठासी नवासी नब्बे/nabbe/ninety इक्यानवे/इक्यानबे बानवे/बानबे
तिरानवे/तिरानबे चौरानवे/चौरानबे पंचानवे/पचानवे/पंचानबे छियानवे/छियानबे सत्तानवे/सत्तानबे अट्ठानवे/अठानवे/अट्ठानबे
निन्यानवे/निन्यानबे""".split()


def _norm(text):
    text = unicodedata.normalize("NFD", text.lower()).replace("\u093c", "")  # drop nukta: ढ़ = ढ
    return text.replace("ँ", "ं").translate(str.maketrans("०१२३४५६७८९", "0123456789"))


UNITS = {_norm(w): n for n, group in enumerate(_WORDS) for w in group.split("/")}
UNITS |= {_norm(w): 1.5 for w in ("डेढ़", "dedh", "derh")} | {_norm(w): 2.5 for w in ("ढाई", "अढ़ाई", "dhai", "dhaai")}
OFFSETS = {_norm(w): v for v, ws in {0.25: "सवा sava sawa", 0.5: "साढ़े साढे saadhe sadhe",
                                    -0.25: "पौने पौन paune"}.items() for w in ws.split()}
SCALES = {_norm(w): v for v, ws in {100: "सौ sau hundred", 1000: "हज़ार हजार hazar hazaar thousand k",
                                   100000: "लाख lakh"}.items() for w in ws.split()}
_TOKEN = re.compile(r"\d+:\d\d|\d[\d,]*(?:\.\d+)?|[^\W\d_][\w\u0900-\u0963]*|\S")


def numbers(text):
    """Every number said in the text: "साढ़े चार सौ" -> [450], "11:30" -> [11.5]."""
    found, total, last_scale, unit, offset = [], 0, None, None, None

    def flush():
        nonlocal total, last_scale, unit, offset
        if last_scale or unit is not None:
            value = total + (unit or 0)
            found.append(int(value) if value == int(value) else value)
        total, last_scale, unit, offset = 0, None, None, None

    for token in _TOKEN.findall(_norm(text)):
        if token in SCALES:
            scale = SCALES[token]
            if last_scale and scale >= last_scale:
                flush()
            total += (1 + (offset or 0) if unit is None else unit) * scale
            last_scale, unit, offset = scale, None, None
        elif token in OFFSETS:
            if unit is not None:
                flush()
            offset = OFFSETS[token]
        elif token in UNITS or token[0].isdigit():
            if token in UNITS:
                value = UNITS[token]
            elif ":" in token:
                value = int(token.split(":")[0]) + int(token.split(":")[1]) / 60
            else:
                value = float(token.replace(",", ""))
            if unit is not None or (last_scale and value >= last_scale):
                pending, offset = offset, None
                flush()
                offset = pending
            unit, offset = value + (offset or 0), None
        elif token not in "₹-":
            flush()
        elif unit is not None or last_scale:
            flush()
    flush()
    return found


def amounts(text):
    """Only the numbers marked as money: "₹700", "700 रुपये", "सात सौ रुपये"."""
    text = _norm(text)
    parts = re.split(r"(?:रुपय\w*|रुपए|रुपे|rupees?|rupaye|rs\b)", text)
    before = [n[-1] for part in parts[:-1] if (n := numbers(part))]
    return set(before) | {n[0] for part in text.split("₹")[1:] if (n := numbers(part))}


def says_price(text, price):
    return price in numbers(text)


def says_hour(text, when):
    """True if the text names this clock hour ("साढ़े दस", "10:30", "दस बजे")."""
    hour = when.hour % 12 or 12
    exact = hour + when.minute / 60
    return any(abs(n - exact) < 0.01 or n in (hour, when.hour) for n in numbers(text))


MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
DAYS = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()


def day_hi(when, now):
    gap = (when.date() - now.date()).days
    return {0: "आज", 1: "कल", 2: "परसों"}.get(gap) or f"{DAYS[when.weekday()]}, {when.day} {MONTHS[when.month - 1]}"


def slot_hi(when, now):
    """2026-12-26T10:30 -> "कल सुबह साढ़े 10 बजे"."""
    part = ("सुबह" if 4 <= when.hour < 12 else "दोपहर" if 12 <= when.hour < 16
            else "शाम" if 16 <= when.hour < 20 else "रात")
    hour = when.hour % 12 or 12
    clock = {0: f"{hour}", 15: f"सवा {hour}", 30: {1: "डेढ़", 2: "ढाई"}.get(hour, f"साढ़े {hour}"),
             45: f"पौने {hour % 12 + 1}"}.get(when.minute, f"{hour}:{when.minute:02d}")
    return f"{day_hi(when, now)} {part} {clock} बजे"


def slot_en(when, now):
    gap = (when.date() - now.date()).days
    day = {0: "today", 1: "tomorrow"}.get(gap) or f"{when:%A} {when.day} {when:%B}"
    return f"{day} at {when.hour % 12 or 12}:{when:%M} {when:%p}".replace(":00 ", " ")


def window_en(start, end, now):
    if not start:
        return "soon"
    if end and end - start <= timedelta(hours=1):
        return slot_en(start, now)
    part = "" if end and (end - start).total_seconds() > 5 * 3600 else (
        " morning" if start.hour < 12 else " afternoon" if start.hour < 15 else " evening")
    return slot_en(start, now).split(" at ")[0] + part


def window_hi(start, end, now):
    if not start:
        return "जल्दी से जल्दी"
    if end and end - start <= timedelta(hours=1):  # an exact time: the shop has to hear it
        return slot_hi(start, now)
    day = day_hi(start, now)
    if end and end.date() != start.date():
        return f"{day} से {day_hi(end, now)} के बीच"
    if start.hour <= 9 and end and end.hour >= 18:
        return f"{day} किसी भी समय"
    if (start.hour, start.minute) >= (15, 0):
        return f"{day} शाम"
    if start.hour >= 12:
        return f"{day} दोपहर"
    return f"{day} सुबह" if not end or end.hour <= 13 else f"{day} दिन में"


DAY_WORDS = {"today": 0, "tonight": 0, "tomorrow": 1, "आज": 0, "aaj": 0, "कल": 1, "kal": 1, "परसों": 2, "परसो": 2, "parso": 2, "parson": 2}
_PAST = re.compile(r"(?<!\w)(था|थी|थे|गया|गयी|गई|गए|हुआ|हुई|tha|thi|gaya|gayi)(?!\w)")


def said_day(text):
    """0, 1 or 2 if the speaker named exactly one coming day (आज, कल, परसों). None if unsure.
    "परसों से ख़राब है" and "कल टूट गया" are about the past, so they don't count."""
    found = set()
    for clause in re.split(r"[,।.?!\n]|\sऔर\s|\sपर\s", text.lower().replace("day after tomorrow", "परसों")):
        if _PAST.search(clause):
            continue
        words = clause.split()
        found |= {DAY_WORDS[w] for w, after in zip(words, words[1:] + [""]) if w in DAY_WORDS and after not in ("से", "se")}
    return found.pop() if len(found) == 1 else None


_DEADLINE = re.compile(r"(\S+\s+\S+)\s*(?:बजे|baje)\s*(?:तक|से पहले|tak|se pehle)|\b(?:by|before)\s+([\d:]+)")


def said_deadline(text, when):
    """True if this hour was said as the latest time: "10 बजे तक", "by 10 am"."""
    return any(says_hour(" ".join(found), when) for found in _DEADLINE.findall(text.lower()))


_SPANS = ((7, re.compile(r"हफ़?्त|सप्ताह|haft|weeks?$")), (30, re.compile(r"मही?न|mahin|months?$")), (365, re.compile(r"साल|saal|years?$")), (1, re.compile(r"दिन|din$|days?$")))


def said_span(text):
    """How many days "तीन हफ़्ते" or "three weeks" is. None unless exactly one length of time was said with a number."""
    words, found = re.findall(r"[\w\u0900-\u0963]+", text.lower()), []
    for i, word in enumerate(words):
        days = next((n for n, unit in _SPANS if unit.match(word)), None)
        amount = days and (_amount(words[max(0, i - 2):i]) or (words[i - 1:i] in (["a"], ["एक"], ["ek"]) and 1))
        if amount:
            found.append(round(amount * days))
    return found[0] if len(found) == 1 else None


def said_hours(text):
    """(start, end) hours for सुबह, दोपहर or शाम, or the whole working day."""
    parts = {(8, 12): r"सुबह|subah|morning", (12, 16): r"दोपहर|dopahar|dopahr|afternoon", (16, 20): r"शाम|shaam|sham\b|evening"}
    found = [hours for hours, words in parts.items() if re.search(words, text.lower())]
    return found[0] if len(found) == 1 else (8, 20)


_HOUR = re.compile(r"घंट|घण्ट|gh[ae]?nt|hour|hrs?$")
_MINUTE = re.compile(r"मिनट|मिनिट|min(ute|at|it)?s?$")
_CLOCK = re.compile(r"बजे|बजकर|ba?je|[ap]m$|clock$")
_AT = {"at", "by", "until", "till"}
_FRACTIONS = {"आधे": 0.5, "आधा": 0.5, "aadhe": 0.5, "adhe": 0.5, "half": 0.5, "पौन": 0.75, "पौने": 0.75, "सवा": 1.25}
_PARTS = {"सुबह": "am", "subah": "am", "am": "am", "दोपहर": "noon", "dopahar": "noon", "dopehar": "noon", "शाम": "pm", "shaam": "pm",
          "sham": "pm", "pm": "pm", "रात": "night", "raat": "night", "morning": "am", "afternoon": "noon", "evening": "pm", "night": "night", "tonight": "night"}
_USUAL = {"am": 8, "noon": 13, "pm": 18, "night": 21}  # "शाम को", with no clock time


def _amount(words):
    words = [w for w in words if w not in ("a", "an")]
    if words and words[-1] in _FRACTIONS:
        return _FRACTIONS[words[-1]]
    found = numbers(" ".join(words))
    return found[-1] if found else None


def _next_time(hour, part, day, now):
    """The next moment a clock shows this hour. day is 0, 1, 2 or None if no day was named."""
    half = hour % 12
    late = {"am": False, "pm": True, "noon": half < 6, "night": half >= 5}.get(part)
    hours = [hour % 24] if hour > 12 else [half, half + 12] if late is None else [half + 12 * late]
    midnight = datetime(now.year, now.month, now.day)
    times = [midnight + timedelta(days=d + (part == "night" and h < 5 and day is not None), hours=h)
             for d in ([0, 1] if day is None else [day]) for h in hours]
    return min((t for t in times if t > now), default=None)


def reminder_time(text, now):
    """(first, every, until, hi, en) for "हर घंटे", "10 मिनट बाद" or "शाम 5 बजे". None if no time was said.
    every is in minutes, or None for a one-off. until is None if no end was named."""
    words = re.findall(r"[\w\u0900-\u0963:.]+", re.sub(r"(\d)([^\W\d_])", r"\1 \2", text.lower()))
    words = [w.strip(".") for w in words if w.strip(".")]
    every = after = first = until = None
    day = said_day(text)
    for i, word in enumerate(words):
        unit = 60 if _HOUR.match(word) else 1 if _MINUTE.match(word) else None
        if unit:
            before = words[max(0, i - 4):i]
            repeat = next((n for n, w in enumerate(before) if w in ("हर", "प्रति", "har", "every")), None)
            follows = re.match(r"(के |ke )?(बाद|में|baad|bad|me|mein|later)\b", " ".join(words[i + 1:i + 3]))
            if repeat is not None:
                every = round((_amount(before[repeat + 1:]) or 1) * unit)
            elif follows or {"in", "after"} & set(before[-3:]):
                amount = _amount(before[-3:]) or (1 if unit == 60 else None)
                after = amount and round(amount * unit)
        elif _CLOCK.match(word) or word in _AT and numbers(" ".join(words[i + 1:i + 2])) and not _CLOCK.match(" ".join(words[i + 2:i + 3])):
            hour = _amount(words[i + 1:i + 2] if word in _AT else words[max(0, i - 2):i])
            part = _PARTS.get(word) or next((_PARTS[w] for w in words[max(0, i - 4):i][::-1] + words[i + 1:i + 5] if w in _PARTS), None)
            when = _next_time(hour, part, day, now) if hour and hour <= 24 else None
            if words[i + 1:i + 2] in (["तक"], ["tak"]) or {"until", "till"} & set(words[max(0, i - 2):i + 1]):
                until = when
            else:
                first = first or when
    if every:
        first = first or now + timedelta(minutes=every)
        n = every // 60 if every % 60 == 0 else every
        unit_hi, unit_en = ("घंटे", "hour") if every % 60 == 0 else ("मिनट", "minute")
        return first, every, until, f"हर {unit_hi}" if n == 1 else f"हर {n} {unit_hi}", f"every {unit_en}" if n == 1 else f"every {n} {unit_en}s"
    if after:
        first = now + timedelta(minutes=after)
        hours = after % 60 == 0
        n = after // 60 if hours else after
        return first, None, None, f"{n} {'घंटे' if hours else 'मिनट'} बाद", f"in {n} {'hour' if hours else 'minute'}{'s' if n > 1 else ''}"
    if not first and not any(_CLOCK.match(w) for w in words) and not re.search(r"\bat \d", text.lower()):
        part = next((_PARTS[w] for w in words if w in _PARTS), None)
        first = part and _next_time(_USUAL[part], None, day, now)
    first = first or until
    return first and (first, None, None, slot_hi(first, now), slot_en(first, now))


def parse_iso(text):
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None) if text else None
    except (TypeError, ValueError):
        return None
