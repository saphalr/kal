"""Save one finished real run, with its audio, as the page's free "Recorded run".

Run `python -m app.demo "..."` first, then: python scripts/record_run.py JOB_ID
"""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import brain, main, sarvam, store  # noqa: E402

OUT = Path(__file__).parent.parent / "static" / "recorded"


async def save(job_id):
    job, events = store.get_job(job_id), store.events(job_id)
    if not job or not events or not events[-1].get("booked"):
        sys.exit("That job does not exist or did not end in a booking.")
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.mp3"):
        old.unlink()

    async def voice(n, holder, key="line"):
        line = store.get_line(holder[key])
        (OUT / f"{n}.mp3").write_bytes(await sarvam.speak(line["text"], line["speaker"]))
        holder[key] = str(n)
    spoken, summary = [e for e in events if e["type"] == "line"], events[-1]["summary"]
    await asyncio.gather(*(voice(n, holder) for n, holder in enumerate(spoken)),
                         voice(len(spoken), summary), voice(len(spoken) + 1, summary, "line_en"))
    (OUT / "run.json").write_text(json.dumps(
        {"recorded": datetime.fromtimestamp(events[0]["ts"], brain.IST).isoformat(timespec="minutes"), "text": job["text"],
         "task": main.public_task(job["task"]), "events": events}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(events)} events to {OUT}. Estimated spend in the last 24 h: ₹{store.spent():.2f}")


asyncio.run(save(sys.argv[1]))
