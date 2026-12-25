"""Run simulated jobs and measure what happened, against the request and the simulator's own prices, not against what Kal believed.

    python scripts/evaluate.py [how many jobs]

Text only, no audio. Uses the live API and stops at the spending cap. Writes docs/evaluation.json."""
import asyncio
import json
import random
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from app import brain, calls, sarvam, store  # noqa: E402
from app.hindi import parse_iso  # noqa: E402

CHORES = ["AC ठंडा नहीं कर रहा", "रसोई का नल टपक रहा है", "RO की सर्विस करानी है", "पंखा बहुत आवाज़ करता है", "गीज़र गरम नहीं कर रहा",
          "वॉशिंग मशीन घूम नहीं रही", "फ्रिज ठंडा नहीं कर रहा", "बाथरूम की नाली जाम है", "दरवाज़े का ताला ख़राब है", "स्विच बोर्ड से चिंगारी आती है",
          "हेयरकट करवाना है", "एक किलो का चॉकलेट केक चाहिए", "सोफ़ा साफ़ करवाना है", "दो शर्ट ठीक करवानी हैं, ढीली हैं", "कुत्ते को नहलवाना है",
          "बच्चे के लिए मैथ्स ट्यूटर चाहिए", "कार धुलवानी है", "पासपोर्ट फ़ोटो खिंचवानी है", "घर पर खाना बनाने वाला चाहिए, दस लोगों के लिए", "मेहंदी लगवानी है"]
WHEN = [("कल सुबह", 1, 6, 12), ("कल शाम को", 1, 15, 21), ("परसों सुबह", 2, 6, 12), ("कल किसी भी समय", 1, 6, 21), ("परसों शाम को", 2, 15, 21)]
AT_ONCE = 2  # sarvam.py paces requests to stay under the limit of 60 a minute


def vary(shops, dice):
    """The same three characters, with different prices, extra charges and free hours in every job."""
    return [{**s, "opening_x": s["opening_x"] * dice.uniform(0.85, 1.2), "floor_x": s["floor_x"] * dice.uniform(0.9, 1.1),
             "visit_x": dice.choice([0, 0.25, 0.4]) if s["id"] == "fatafat" else 0,
             "times": sorted(dice.sample(["09:30", "10:00", "11:30", "13:00", "16:00", "17:00", "18:30", "19:00"], 3))} for s in shops]


async def one(number):
    dice = random.Random(number)
    chore, (when, days, first, last) = CHORES[number % len(CHORES)], WHEN[number % len(WHEN)]
    now = brain.india_now()
    # The typical price is only known after reading the request, so read it once, then set the budget from it.
    task = await brain.extract_task(f"{chore}, {when} किसी को बुला दो।", now)
    budget = int(task["typical_price_inr"] * dice.uniform(0.8, 1.9) // 50 * 50)
    task["budget_inr"] = budget
    day = now.date() + timedelta(days=days)
    begin, end = datetime.combine(day, time(first)), datetime.combine(day, time(last))
    keepers = {}

    def keeper(shop, task, now):
        keepers[shop["id"]] = k = calls.SimKeeper(shop, task, now)
        return k
    shops = vary(calls.SHOPS, dice)
    job_id = store.new_job({"text": chore, "task": task})
    booked = await calls.run_job(calls.Job(job_id, task, ask_seconds=0.01), shops, keeper)
    events = store.events(job_id)
    if error := events[-1].get("error"):
        raise sarvam.BudgetReached(error) if error == "budget" else sarvam.SarvamError(error)

    def visit(s):
        return calls._tens(task["typical_price_inr"] * s["visit_x"])
    in_time = [s for s in shops if any(begin <= datetime.combine(day, datetime.strptime(t, "%H:%M").time()) <= end for t in s["times"])]
    judged = [e for e in events if e["type"] == "decision" and e["probs"]]
    row = {"job": f"{chore}, {when}", "budget": budget, "seconds": events[-1]["seconds"],
           "possible": any(keepers[s["id"]].prices[-1] + visit(s) <= budget for s in in_time),
           "decisions": len(judged), "overridden": sum(e["overridden"] for e in judged),
           "asked_customer": sum(e["type"] == "ask" for e in events),
           "failed_calls": sum(e["type"] == "call_end" and e["result"] == "failed" for e in events), "booked": None}
    if booked:
        shop = next(s for s in shops if s["id"] == booked["shop_id"])
        k = keepers[shop["id"]]
        slot = parse_iso(booked["slot_iso"])
        real = k.price + visit(shop)
        row["booked"] = {"shop": shop["id"], "total": booked["total"], "real_total": real,  # script price plus visit charge
                         "opening_total": k.prices[0] + visit(shop),
                         "slot": booked["slot_iso"], "over_budget": booked["total"] > budget,
                         "wrong_time": not begin <= slot <= end or f"{slot:%H:%M}" not in shop["times"]}
    print(f"job {number + 1}: budget ₹{budget}, " + (f"booked ₹{booked['total']} (opened at ₹{row['booked']['opening_total']})" if booked else "nothing booked")
          + f", {row['seconds']} s", flush=True)
    return row


def report(rows, asked, spent):
    done = [r["booked"] for r in rows if r["booked"]]
    decisions, overridden = sum(r["decisions"] for r in rows), sum(r["overridden"] for r in rows)
    possible = [r for r in rows if r["possible"]]
    saving = sum(1 - b["total"] / b["opening_total"] for b in done) / len(done) if done else 0
    table = [("Jobs run", f"{len(rows)} of {asked}"),
             ("Jobs where some shop could meet the budget and time", len(possible)),
             ("Booked", f"{len(done)} ({sum(bool(r['booked']) for r in possible)} of the {len(possible)} possible ones)"),
             ("Average saving against that shop's opening total", f"{saving:.0%}"),
             ("Bookings where the total the shop confirmed was over budget", sum(b["over_budget"] for b in done)),
             ("Bookings at a wrong time", sum(b["wrong_time"] for b in done)),
             ("Bookings where the simulated shop agreed to less than its script allows (waived its visit charge)", sum(b["total"] < b["real_total"] for b in done)),
             ("Bookings where Kal's total was higher than the shop's", sum(b["total"] > b["real_total"] for b in done)),
             ("Decisions where a rule overrode Prism", f"{overridden} of {decisions} ({overridden / max(1, decisions):.0%})"),
             ("Questions put to the customer (nobody answered in this test)", sum(r["asked_customer"] for r in rows)),
             ("Calls that failed on an API error", sum(r["failed_calls"] for r in rows)),
             ("Estimated cost per job, text only", f"₹{spent / max(1, len(rows)):.2f}")]
    return "| Measure | Result |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in table)


async def main(count):
    before, gate, stop, errors = store.spent(), asyncio.Semaphore(AT_ONCE), asyncio.Event(), []

    async def guarded(n):
        async with gate:
            if stop.is_set():
                return None
            try:
                return await one(n)
            except sarvam.BudgetReached:
                stop.set()
            except sarvam.SarvamError as e:
                errors.append(f"job {n + 1}: {e}")
    rows = [r for r in await asyncio.gather(*(guarded(n) for n in range(count))) if r]
    text = report(rows, count, store.spent() - before)
    print("\n" + text + ("\n\nStopped at the spending cap." if stop.is_set() else "") + "".join(f"\n{e}" for e in errors))
    (ROOT / "docs" / "evaluation.json").write_text(json.dumps({"date": f"{brain.india_now():%Y-%m-%d}", "jobs": rows, "errors": errors}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 20))
