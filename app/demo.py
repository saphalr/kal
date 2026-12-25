"""Run one full job in the terminal: python -m app.demo "मेरा AC ..." """
import asyncio
import logging
import os
import sys

from . import brain, calls, sarvam, store

DEFAULT = "मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा, बजट 800 रुपये, कल सुबह किसी को बुला दो।"


def transcript(events):
    """Group a job's events into readable calls."""
    names, by_call, tail = {}, {}, []
    for e in events:
        if e["type"] == "call_start":
            names[e["call"]] = f"{e['shop']} ({e['shop_en']}, simulated)" + (" | CALL BACK" if e.get("back") else "")
            by_call[e["call"]] = []
        elif e["type"] == "line":
            who = "कल  " if e["who"] == "kal" else "shop"
            by_call[e["call"]].append(f"  {who} | {e['text']}\n       | {e['en']}")
        elif e["type"] == "decision":
            bars = "  ".join(f"{k} {v:.0%}" for k, v in (e["probs"] or {}).items())
            q = e["quote"]
            if e["move"] == "clarify":
                by_call[e["call"]].append(f"    heard: {e['heard']}")
            by_call[e["call"]].append(f"    -> {e['move'].upper()} ({e['reason']}{', RULE OVERRODE PRISM' if e['overridden'] else ''})"
                                      f"  total={q['total']} slot={q['slot']} ok={q['slot_ok']}\n       {bars}")
        elif e["type"] in ("ask", "answer", "confirm", "call_end"):
            by_call[e["call"]].append(f"    ** {e['type']}: " + ", ".join(
                f"{k}={v}" for k, v in e.items() if k in ("reason", "move", "p", "booked", "result", "timed_out")))
        elif e["type"] == "choice":
            tail.append(f"CHOICE: {' > '.join(e['order'])}  {e['probs'] or ''}")
        elif e["type"] == "done":
            tail.append(f"DONE in {e['seconds']} s: {e['summary']['hi']}\n  {e['summary']['en']}" + (f"  error={e['error']}" if e.get("error") else ""))
    return "\n\n".join(f"=== {names[c]}\n" + "\n".join(rows) for c, rows in by_call.items()) + "\n\n" + "\n".join(tail)


async def main(text):
    before = store.spent()
    task = await brain.extract_task(text, brain.india_now())
    print(f"REQUEST: {text}\nTASK: {task}\n")
    if not task["job"]:
        return print(task["missing_question_hi"])
    job_id = store.new_job({"text": text, "task": task})
    await calls.run_job(calls.Job(job_id, task, ask_seconds=0.1))
    print(transcript(store.events(job_id)))
    print(f"\nJob {job_id}: keep it as the page's example with scripts/record_run.py {job_id}")
    print(f"Estimated Sarvam cost of this run (no audio): ₹{store.spent() - before:.2f}")


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "WARNING"), format="%(name)s: %(message)s")
    logging.getLogger("httpx").setLevel("WARNING")
    try:
        asyncio.run(main(" ".join(sys.argv[1:]) or DEFAULT))
    except sarvam.SarvamError as e:
        sys.exit(f"Stopped: {e}")
