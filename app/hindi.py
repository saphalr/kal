"""Hindi numbers, clock times and dates. Every price and time shown or spoken comes from here, not the model."""
import re
import unicodedata
from datetime import datetime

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
    part = "" if end and (end - start).total_seconds() > 5 * 3600 else (
        " morning" if start.hour < 12 else " afternoon" if start.hour < 15 else " evening")
    return slot_en(start, now).split(" at ")[0] + part


def window_hi(start, end, now):
    if not start:
        return "जल्दी से जल्दी"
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


DAY_WORDS = {"आज": 0, "aaj": 0, "कल": 1, "kal": 1, "परसों": 2, "परसो": 2, "parso": 2, "parson": 2}
_PAST = re.compile(r"(?<!\w)(था|थी|थे|गया|गयी|गई|गए|हुआ|हुई|tha|thi|gaya|gayi)(?!\w)")


def said_day(text):
    """0, 1 or 2 if the speaker named exactly one coming day (आज, कल, परसों). None if unsure.
    "परसों से ख़राब है" and "कल टूट गया" are about the past, so they don't count."""
    found = set()
    for clause in re.split(r"[,।.?!\n]|\sऔर\s|\sपर\s", text.lower()):
        if _PAST.search(clause):
            continue
        words = clause.split()
        found |= {DAY_WORDS[w] for w, after in zip(words, words[1:] + [""]) if w in DAY_WORDS and after not in ("से", "se")}
    return found.pop() if len(found) == 1 else None


def said_hours(text):
    """(start, end) hours for सुबह, दोपहर or शाम, or the whole working day."""
    parts = {(8, 12): r"सुबह|subah", (12, 16): r"दोपहर|dopahar|dopahr", (16, 20): r"शाम|shaam|sham\b"}
    found = [hours for hours, words in parts.items() if re.search(words, text.lower())]
    return found[0] if len(found) == 1 else (8, 20)


def parse_iso(text):
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None) if text else None
    except (TypeError, ValueError):
        return None
