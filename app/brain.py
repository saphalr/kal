"""Prompts and JSON schemas. Numbers from the model are only believed if the speaker said them."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import sarvam
from .hindi import DAYS, numbers, parse_iso

IST = ZoneInfo("Asia/Kolkata")


def india_now():
    return datetime.now(IST).replace(tzinfo=None, microsecond=0)


def _object(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


TEXT = {"type": "string"}
MAYBE_TEXT = {"type": ["string", "null"]}
MAYBE_INT = {"type": ["integer", "null"]}

TASK_SCHEMA = _object(
    job=MAYBE_TEXT, job_en=MAYBE_TEXT, problem=MAYBE_TEXT, area=MAYBE_TEXT, budget_inr=MAYBE_INT,
    window_start=MAYBE_TEXT, window_end=MAYBE_TEXT, days_postponed=MAYBE_INT,
    missing_question_hi=MAYBE_TEXT, typical_price_inr={"type": "integer"})

TASK_PROMPT = """You read a customer's spoken Hindi or Hinglish request for a home or repair service and fill in a form.

Calendar (India time). Now: {now}.
{calendar}

कल has two meanings. Attached to when someone should come, it is the coming day. Attached to something past ("कल से खराब है"), it is yesterday and says nothing about when to come. आज is always {today}.

Fields:
- job: two to four Hindi words for the service, e.g. "AC रिपेयर". null if no task is named.
- job_en: the same in English.
- problem: one short Hindi phrase saying what is wrong, from the customer's words only. null if not said.
- area: the neighbourhood, only if said. Otherwise null.
- budget_inr: the most the customer will pay, in rupees, only if said. Never guess. Otherwise null.
- window_start, window_end: when someone should come, as YYYY-MM-DDTHH:MM. सुबह is 08:00 to 12:00, दोपहर 12:00 to 16:00, शाम 16:00 to 20:00, a whole day 08:00 to 20:00. Use exactly these hours unless the customer names a clock time: "सुबह 10 बजे के बाद" is 10:00 to 12:00. A range of days starts on the first day and ends on the last. Both null if the customer did not say when.
- days_postponed: how many days the problem has existed or the task has been put off. A week is 7, a month is 30. null if not said.
- missing_question_hi: one short, friendly Hindi question asking for whatever is missing among job, budget and time. null if all three are known.
- typical_price_inr: a fair market price in a big Indian city for this job. Always fill it."""


def calendar(now):
    rows = []
    for n in range(8):
        day = now + timedelta(days=n)
        name = {0: "आज", 1: "कल (आने वाला)", 2: "परसों"}.get(n, "")
        rows.append(f"{day:%Y-%m-%d} {DAYS[day.weekday()]} {name}".rstrip())
    return "\n".join(rows)


async def extract_task(text, now):
    task = await sarvam.chat(TASK_PROMPT.format(now=f"{now:%Y-%m-%d %H:%M}", today=f"{now:%Y-%m-%d}",
                                                    calendar=calendar(now)),
                             text, TASK_SCHEMA, max_tokens=500, temperature=0)
    if task["budget_inr"] not in numbers(text):
        task["budget_inr"] = None  # not something the customer said
    start, end = parse_iso(task["window_start"]), parse_iso(task["window_end"])
    if not start or not end or end <= start or end <= now:
        start = end = None
    task["window_start"] = start and start.isoformat(timespec="minutes")
    task["window_end"] = end and end.isoformat(timespec="minutes")
    days = task["days_postponed"]
    task["days_postponed"] = days if days and days > 0 else None
    task["typical_price_inr"] = min(max(task["typical_price_inr"], 200), 20000)
    task["missing_question_hi"] = missing_question(task)
    return task


def missing_question(task):
    if not task["job"]:
        return "कौन सा काम करवाना है?"
    if task["budget_inr"] and task["window_start"]:
        return None
    fallback = ("ज़्यादा से ज़्यादा कितने रुपये, और कब बुलाना है?" if not task["budget_inr"] and not task["window_start"]
                else "किस दिन और किस समय बुलाना है?" if task["budget_inr"] else "ज़्यादा से ज़्यादा कितने रुपये दे सकते हैं?")
    return task["missing_question_hi"] or fallback
