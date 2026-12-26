# Kal (कल)

You tell Kal about something you keep putting off, and he works out who has to do it.

- **Someone else can** (a haircut, a cake, a leaking tap): Kal, an AI assistant, talks to three shops at once, haggles in Hindi, calls the best one
  back to confirm, and books it.
- **Only you can** (an assignment, the gym, calling your mom): he hears your excuse, then turns up at the time you pick and nags you.

कल (kal) is Hindi for tomorrow.

Built for the Sarvam Year-End Hackathon 2026, track: Stop Procrastinating.

![Kal talking to three shops at once, each with its price and latest line](docs/screens/calls-1280.png)

> **What is simulated:** the three shops are fictional and played by Sarvam 105B from private instructions Kal never sees. No real phone rings and
> no real repair is booked. The code for real calls is in the repo, switched off, and has only been tested against a fake server.

## Try it

The page is in English. The switch at the top right turns all of it to Hindi, at any moment. You can talk or type in English, Hindi or Hinglish.
The calls to the shops are always in Hindi, with English subtitles.

- **Watch a demo** replays one saved real run, free of charge.
- Tap Kal and talk, type, or tap one of the examples. A haircut starts phone calls, an assignment starts nagging.
- **Be the shop**: Kal rings *you*. It has a secret budget. You bake cakes, clean sofas or do mehndi, a new one each round. See who gets the better deal.
- **Nag me**: say what and when ("remind me to drink water every hour"). Kal walks in at that time, rings, and says it out loud. Set up a Sarvam phone number and he rings your phone instead, and argues if you say "later".

<img src="docs/screens/reminder-390.png" width="260" alt="Kal, a red telephone with legs, standing on a sign that says to drink the water, with Done and 10 more minutes buttons">

## Run it yourself

You need Python 3.13 and a [Sarvam API key](https://dashboard.sarvam.ai). Run these inside the cloned folder:

```bash
pip install -r requirements.txt
```
```bash
export SARVAM_API_KEY=your-key
```
```bash
uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>. Tests need no key and no network: `pytest`. One job in the terminal: `python -m app.demo`.

## How it works

1. **Understand.** Saaras writes down the voice note, in Hindi or English. 105B decides whether a shop or only you can do it, and turns it into a job, a budget and a time window.
   If a booking is missing something, Kal asks one question. If only you can do it, steps 3 to 5 are replaced by a reminder.
2. **Excuse Court (optional).** You explain the delay. Prism scores how genuine it is, and a filmi judge rules. If you mention illness, loss, money trouble or
   distress, there is no joke.
3. **Permission.** Tapping "Ring them" lets Kal book on its own, but only within that budget and time.
4. **Three calls at once.** On every turn 105B reports what it heard and drafts one line for each possible move.
   Prism picks a move: accept, haggle, next shop, or ask me. Then plain code in [`app/decide.py`](app/decide.py) has the last word.
5. **Call back.** Kal reads out the total and the time. It books only if Prism is at least 80% sure the shop said a clear yes, and the shop named no new amount.

**The red telephone** is Kal. His mouth follows the loudness of the real audio clip, on every line Kal speaks. For reminders, plain code reads the
time, 105B writes three lines, and Bulbul speaks them. If you ignore him he comes back and complains. Reminders about medicine or doctors use
fixed, plain wording, because the model invented health claims in testing.

What keeps it honest:

- **Numbers never come from the model.** It writes `₹{target}`, and code fills in the amount. A price counts only if a Hindi number parser finds it in the shop's own words.
- **A good offer at a slightly different time is your call.** Up to two hours off and within budget, Kal stops and asks instead of walking away.
- **Total means total.** A visit charge mentioned late in the call is added before comparing with the budget.
- **Shopkeepers can't give orders.** Nothing said on a call can change the budget or skip a rule.
- **You can see every decision**, including when a rule overrules Prism. Tap **Full call** on a shop's card.

| Sarvam product | Its job here |
|---|---|
| Saaras v4 | Turns the voice note, the excuse and the human shopkeeper's speech into text |
| Sarvam 105B | Reads the task, understands quotes, writes Kal's lines, plays the simulated shops, writes the reminders |
| Sarvam Prism | Decides accept / haggle / next / ask, picks the shop, tells which kind of shop a job needs, scores the excuse, checks that the shop really said yes |
| Bulbul v4 Flash | Voices Kal, the judge and the simulated shops, only when someone listens |
| Voice Agents | Real phone calls: adapter written, switched off, not yet used |

## Measured results

| Measure | Result |
|---|---|
| Jobs run | 20 of 20 |
| Jobs where some shop could meet the budget and time | 19 |
| Booked | 16 (16 of the 19 possible ones) |
| Average saving against that shop's opening total | 17% |
| Bookings where the total the shop confirmed was over budget | 0 |
| Bookings at a wrong time | 0 |
| Bookings where the simulated shop agreed to less than its script allows (waived its visit charge) | 1 |
| Bookings where Kal's total was higher than the shop's | 0 |
| Decisions where a rule overrode Prism | 15 of 128 (12%) |
| Questions put to the customer (nobody answered in this test) | 14 |
| Calls that failed on an API error | 0 |
| Estimated cost per job, text only (from the run before, because audio for another task was on the meter during this one) | ₹0.28 |

Twenty different simulated jobs, ten repairs and ten others such as a haircut, a cake and a tutor, text only, run live on 25 December 2026 with `python scripts/evaluate.py`. Every job is in
[`docs/evaluation.json`](docs/evaluation.json). How to read it:

- The requests were in Hindi, and none names an exact hour, so this run does not show how often Kal asks about a slightly different time.
- It is a small test against simulated shops. The savings depend on how willing I made them to bargain, so they say nothing about real shops.
- Kal is cautious. It left 3 of the 19 possible jobs unbooked. When it is unsure it asks the customer, and nobody was there to answer.
- Two older runs each booked one job at a wrong time, because the model gave no usable date. That was fixed before this run.
  All seven runs are listed in [`STATUS.md`](STATUS.md).

## Limits

- The Hindi has not been reviewed by a native speaker yet. The judge's jokes are hit and miss.
- Kal's jokes come from a language model. Some land, some are odd.
- Kal does not take a delivery address yet. The pretend shops do not need one, a real one would.
- The shops are pretend. Each of 16 kinds of job has its own three names, but the same three characters (cheap and rushed, expensive and
  polite, hidden charge) play them all.
- Simulated shops are more cooperative than real ones, so expect real savings to differ.
- Speech was tested with synthetic voices, not with real people, noisy rooms or real phones.
- Reminders on the page need it open in some tab. A phone that locks its screen may pause them.
- Reminders by phone call are off until the owner sets them up, and ring only numbers on the owner's list. They were tested against a fake
  Sarvam server only, not a real phone. The server has to be running at that time. One ring, no second try if nobody picks up.
- One live run at a time; others wait in a queue. Three live runs per visitor per hour, and a daily spending cap (`SARVAM_DAILY_BUDGET_INR`, default ₹150).
- An optional profile (name, number, area, language) fills in the forms. No password: it belongs to one browser and goes after 30 days without a visit.
- What people say and type is encrypted in the database. Spoken audio files are not.
- Jobs are deleted after 24 hours, reminders when they are over. Voice recordings are sent to Sarvam for transcription and never saved by this app.

## Deploy

Step by step, with what is and is not protected: [`docs/deploy.md`](docs/deploy.md). The `Dockerfile` runs one worker, on purpose: the queue and the
limits live in memory.
Reminders that ring your phone: [`docs/phone-reminders.md`](docs/phone-reminders.md).
Real calls to shops: [`docs/phone-setup.md`](docs/phone-setup.md).

Fonts: Yatra One, Mukta and DSEG7, SIL Open Font License, copies and licences in `static/fonts`.
