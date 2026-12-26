# Status

| Milestone | State |
|---|---|
| M0 Smoke test | done |
| M1 Understand the task | done |
| M2 Decide | done |
| M3 Full job in the terminal | done |
| M4 The web page | done |
| M5 Excuse Court and share card | done |
| M6 You be the shopkeeper | done |
| M7 Phone adapter, off | done (tested only against a fake server) |
| M8 Proof and polish | done |
| Talking character and reminders (asked for after M8) | done |
| English page with a Hindi switch, new design, telephone instead of the parrot (asked for after that) | done |

## Decisions I made

- The repo is private for now, because that was the latest instruction. The hackathon needs it public.
- Work is on `build/overnight`; `main` only has GitHub's initial commit.
- Speech to text uses `codemix`: it keeps "₹800" and "AC" as digits and Latin letters, which suits the number check. `transcribe` was also correct.
- Auth: every endpoint takes `api-subscription-key` (docs llms.txt says so for all of them, chat included). The proxy adds the key here, so the code sends no header when `SARVAM_API_KEY` is unset. I could not test a self-sent key.
- The spending cap counts a rolling 24 hours, not a calendar day, so it does not reset at midnight during this run.
- Browser recordings have no reliable length, so each transcription is charged as the full 30 seconds in the meter. The meter overstates, never understates.
- A budget is used only if the number parser also finds it in what the customer said. Otherwise Kal asks.
- Extraction has two fields beyond the plan: `job_en` (English subtitle) and `typical_price_inr`. The second only sets the simulated shops' prices and is never shown to Kal.
- A booking also fails if the shop's "yes" contains a different amount, whatever Prism says.
- `data/shops.json` holds multipliers of a typical price for the job, not fixed rupees, so the three shops also work for a tap or an RO.
- The simulator decides in code how far a shop comes down after each push. Left to the model, shops contradicted their own prices.
- Kal's introduction ("I am an AI assistant") and the booking read-back are fixed text, because the model sometimes skipped them.
- If the model writes its own haggle amount, code swaps in the amount from section 6. Other lines with unknown numbers are replaced by a fixed line.
- Prism's question includes one sentence of calling policy (haggle first, accept once the shop has come down). Without it Prism was often under 0.6 and Kal kept asking the customer. The rules in section 6 are unchanged.
- Before shortlisting, Kal asks once about extra charges, unless the shop has already covered it.
- If the customer taps yes on an `ask_user` card, that tap can approve a price over the original budget, for that quote only.
- `missing_question_hi` is chosen in code from three fixed questions. The model's own wording sounded bookish.
- The model sometimes wrote endless blank lines instead of finishing its JSON (5 of 25 test calls). A `frequency_penalty` of 0.2 brought that to 0 of 40 for Kal's longer turns, but short JSON replies still broke about half the time (6 of 12). Short lines (shopkeeper, judge) now use plain text: 12 of 12 worked. Worth sending to Sarvam as feedback.
- Kal once claimed another shop had quoted ₹730 when none had. Code now blocks any line about another shop that does not contain that shop's real price.
- The page shows call lines at reading speed (about 1.3 s each), so it runs a little behind the server. The "done in N seconds" figure is the server's real time.
- Subtitles that come back as romanised Hindi are replaced by the translation Kal made while listening. I applied the same rule once to the saved example run; nothing else in it was edited.
- Excuse Court drops the joke if Prism gives even a 25% chance that something painful was mentioned, or if a word list matches. In that case the dial is hidden too.
- Shopkeeper game: the brief says the job costs you ₹500, and Kal's hidden budget is a random ₹900 to ₹1,400. Whoever gets the bigger share of the gap wins. The plan did not say how to score it.
- In the game there is no customer to ask, so when the rules say `ask_user`, code answers: accept within budget, else haggle, else leave.
- In the game Kal first offers at most 75% of its budget, then 90%. Section 6 as written offered the full budget first, which gave the secret away. Section 6 is unchanged for normal runs.
- Games skip the one-run queue (they are slow and make about one chat call per turn), but at most 3 run at once.
- The browser cannot see Kal's budget or decisions until the game ends; the server holds them back.
- A real call never tells the voice agent the budget. `/tools/decide` reads it from our database, and counts haggles itself.
- A failed outbound request is never retried, because it may already have dialled.
- Requests are paced to stay under Sarvam's per-minute limits. The first evaluation attempt hit HTTP 429 and lost a call.
- If a shop asks whether Kal is a person, code adds "जी, मैं इंसान नहीं, AI असिस्टेंट हूँ।" In one test the model dodged the question.
- आज, कल and परसों are checked in code. The model picked the wrong date in 2 of 10 tries for one sentence, and in 10 of 10 for
  "पंखा परसों से ख़राब है, कल सुबह…". After the fixes, 40 of 40 tries were right.
- The plan said Hindi first. You asked for English with a Hindi switch, so the page starts in English and Kal talks to you in English. His calls to the shops stay in Hindi.
- The design is an old Indian STD/PCO phone booth: painted wall, sign lettering, LED meters, printed bill. Kal is a red telephone with legs, one inline SVG, no library. The parrot, the calendar and Baloo 2 are gone.
- "तीन हफ़्ते" and "three weeks" are turned into days by code, because the model once read three weeks as 3 days. "By 10 am" is also read by code: the model returned 10 to 12 in 8 of 8 tries before the fix.
- "After 5 pm" often came back with no end time and then quietly became "any time that day". Code now ends it at 8 pm.
- The mouth reads a copy of the clip. The sound never passes through the animation, so a drawing bug cannot silence Kal.
- Reminder times are read by plain code, never by the model. If no time was said, Kal asks.
- Reminders are kept in the visitor's browser, and on the server until they are over, up to 8 days.
- Medicine and doctor reminders use fixed wording. In testing the model said insulin "will show its effect soon" and pushed a dose that might
  already have been taken.
- An unanswered reminder comes back: hourly ones at the next hour, one-off ones after 10 minutes.

## Needs a human

1. **Make the repo public** before the leaderboard scan. It is private, as you asked.
2. **Merge the pull request** into `main`.
3. **Deploy.** The Dockerfile is tested, but nothing is deployed. The host needs `SARVAM_API_KEY`, and `FORWARDED_ALLOW_IPS` so limits apply per visitor.
4. **A native Hindi speaker** should read `docs/sample_run.txt`, play the shopkeeper game, and mark robotic lines, including the new Hindi page text. The judge's jokes need this most.
5. **Real voices and phones.** Everything was tested with synthetic speech in desktop Chromium. Try an iPhone, an Android phone and a noisy room.
6. **Real calls:** follow `docs/phone-setup.md`. The phone code has never touched the real service.
7. Feedback worth sending to Sarvam: strict-JSON replies that run on with blank lines until `max_tokens` (details under Decisions).

## Checks

### M0
```
OK    tts aditya_hi_conversational        2.59s  93204 bytes
OK    tts advait_hi_character             0.64s  30511 bytes
OK    tts mani_hi_conversational          0.51s  13792 bytes
OK    tts tarun_hi_conversational         0.52s  15046 bytes
OK    tts aparna_hi_customer              0.54s  16300 bytes
OK    stt codemix                         1.14s  मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा। budget ₹800, कल सुबह किसी को बुला दो।
OK    stt transcribe                      0.71s  मेरा एसी 3 हफ़्ते से ठंडा नहीं कर रहा। बजट 800 रुपये। कल सुबह किसी को बुला दो।
OK    chat                                0.53s
OK    prism                               0.41s  {'confirmed': 0.969}
```

### M1
`pytest` on 13 varied requests and 15 number phrases: all pass from saved real responses. The first live attempt failed 3 requests
(plain शाम became 17:00, and one "आज शाम" became tomorrow). I fixed the prompt, not the tests.

### M2
`pytest`: every combination of price, slot, budget, probabilities and haggle count is checked. None accepts over budget,
at a wrong time, or without a budget.

### M3
`docs/sample_run.txt` is one unedited live run. In my test runs a job took 5 to 14 seconds and cost about ₹0.15 to ₹0.45 without audio.
Offline tests cover: over-budget quotes with Prism forced to "accept", a shop changing the price at the call back, failures, and the 8-line limit.
Known weak spots in the Hindi: subtitles are sometimes loose, and Kal repeats "थोड़ा ज़्यादा हो गया" across calls. A native speaker should read it.

### M4
Driven in Chromium at 390 px and 1280 px: recorded run; live run from a fake microphone playing Bulbul audio; a typed request
with the follow-up question; an `ask_user` card; the queue with two visitors; the calendar file. No console errors, no sideways scroll.
Screenshots are in `docs/screens/`. Not tested: a real phone, Safari, or a real human voice.

### M5
`tests/test_court.py`: 13 painful reasons (illness, death, money, breakup, anxiety, Hindi, Hinglish and English) never reach the judge;
5 silly ones do. From real saved Prism answers: painful reasons scored 0.69 to 0.96 on the sensitive question, silly ones 0.03 to 0.10.
Those are my own 18 examples, so treat it as a small sample. Screens at 390 px and 1280 px are in `docs/screens/`.
Weak spot: the judge's jokes are uneven. Some are good, some only half make sense.

### M6
Driven in Chromium with Bulbul clips as the microphone. Before the offer change: a deal at ₹700 against a hidden ₹750 budget
(shopkeeper won), and a shop that never moved from ₹1,400 (no deal). After it: Kal opened at ₹560 on a ₹750 budget and left at ₹1,100.
No console errors or sideways scroll. Offline tests: no wording gets Kal over budget; the budget is absent from every response until the end.

### M7
`tests/test_phone.py`, with a local fake server counting requests: every missing setting, a wrong token, an unlisted number, a time outside
10:00 to 19:00 and a reached spending cap each lead to **zero** outbound requests. Not tested: the real Voice Agents service.
The request body matches the published OpenAPI file. The webhook body follows the plan and is unconfirmed.

### M8
- Evaluation: 20 jobs per run, always the same 20 requests. The code was fixed between runs, and the README shows only the last one.

  | Run | Booked, of 19 possible | Confirmed total over budget | Wrong time | Average saving | What it led to |
  |---|---|---|---|---|---|
  | 1 | 15 | 0 | 0 | 20% | showed a wrong date being read for "परसों", so days are now checked in code |
  | 2 | 14 | 0 | 1 | 16% | the model gave no date, so code now fills it in from the words |
  | 3 | 12 | 0 | 1 | 18% | the model gave a window with no length, now repaired too |
  | 4 (published) | 13 | 0 | 0 | 17% | |

  I also changed one measure after run 2. It had counted a booking as over budget when the simulated shop waived its scripted visit charge,
  said the price was all-in and confirmed it. Those are now a separate row (1, 2, 2 and 1 bookings in the four runs).
  20 jobs is a small sample: zero wrong bookings here does not prove there are never any.
- Docker: the image built here and served the page, the script and the recorded run as a non-root user; the phone route answered "locked".
  The build used a local copy of the base image with this sandbox's network certificate added. The Dockerfile itself was unchanged.
- Fresh clone, following the README: the page loads and the recorded run plays to the end at 390 px and 1280 px, with no console errors.
- `pytest` in a fresh clone with the internet cut off: `144 passed`.
- Review: no secrets in tracked files; the page never uses `innerHTML`; `place_call()` is the only code that can dial, and it checks all four locks itself.

### Parrot and reminders (the first version; the parrot is now the telephone)
- `pytest`: `175 passed`, including 25 spoken times in Hindi, Hinglish and English.
- Real run in Chromium: a spoken "एक मिनट बाद पानी पीने की याद दिलाना" (synthetic voice) was set 2.5 s after the recording ended. The parrot came
  60 s later, spoke, and raised a notification.
- Clock moved forward in the browser: due, ignored, snoozed, done, page reloaded, last hour. Correct, also when every audio clip fails to load.
- In the recorded run the beak moves on Kal's lines and stays shut on the shop's.
- 320, 390, 768 and 1280 px: nothing overflows. With reduced motion on, only the beak moves.
- Not tested: a real phone, Safari, a locked screen, or a real notification pop-up (the notification was checked with a stand-in).
- Fixed on the way: switching from one call's audio to another left the first button stuck on "रोकिए".

### English, new design, telephone
- `pytest`: `198 passed` offline. The saved chat replies the tests use were recorded again from the live API.
- Reminder wording: 24 of 24 live tries usable, after 23 of 24 before the last fix.
- "परसों शाम पाँच बजे के बाद", "tomorrow after 5 pm" and "कल सुबह 10 बजे तक": 24 of 24 live tries right.
- Real run in Chromium at 390 px with synthetic speech in English: request, court, card without a budget, three live calls, three "ask me" cards,
  booking, bill, share card. The language was switched in the middle of the calls while one was playing.
- Shopkeeper game at 1280 px, played by voice in English against Kal's Hindi: finished, the shop won.
- A spoken "remind me to drink water in one minute" was set 2.3 s after the recording ended. Kal walked in 60 s later, rang and spoke.
- Clock moved forward in the browser: due, ignored, snoozed, done, page reloaded, last hour. Correct, also when every audio clip fails to load.
- 320, 390, 768 and 1280 px, both languages: nothing overflows, no console errors. With reduced motion on, only the mouth moves.
- Not tested: a real phone, Safari, a real voice, a locked screen, a real notification pop-up.

### Not only repairs
- You asked why it was only about ACs. It already took other jobs, but the prompts, the shop names, Kal's questions and every example assumed a repair. All of that is general now.
- Live reading of 11 other requests (haircut, cake, tutor, sofa, dentist, tailor, movers, passport, pizza, dog bath, tap): all 11 understood after the change. Before it, the passport worked and the pizza did not.
- Exact times: "tomorrow at 6 pm" used to turn into the whole day. Now 18:00 to 19:00, 12 of 12 live tries, and 24 of 24 tries for four other requests had the right time and budget.
- Fifth run of the 20-job evaluation, ten repairs and ten other chores: 14 booked of 19 possible (7 repairs, 7 others), 16% average saving, none over budget, none at a wrong time. It ran before the exact-time fix; its requests name no exact time.
- `pytest`: `202 passed` offline.
- In Chromium with live calls: the cake example booked at ₹920 after an "ask me" card, and the cake shop game played by voice. The free example is a new real run, a haircut.
- 320, 390, 768 and 1280 px: nothing overflows, no console errors.

### Things only you can do
- You said an app about procrastination should be general. "Finish my assignment", "go to the gym", "call mom" and "apply for jobs" used to get "What needs doing?".
  Now 105B says who has to do it. A shop job goes to the calls, the rest goes to a reminder. A request with a price is always a shop job.
- 20 of 20 varied requests were sorted sensibly in one live round (my own examples, my own judgement). A passport renewal counted as yours to do.
- If it guesses "shop" and you would rather do it yourself, the card has a "Nag me" button. The other way round you have to say "get someone to...".
- `pytest`: `210 passed` offline. In Chromium with live calls at 390 and 1280 px: assignment, excuse, verdict, pick a time, Kal rings. No console errors, no overflow at 320, 390 and 1280 px.
- The 20-job evaluation was not run again after this change. One full shop job was, and it booked.
- The third trade in the shop game is mehndi instead of AC repair. The footer now says plainly that it is a demo.

### Reminders that ring your phone
- You said keeping the site open is not feasible. A reminder can now take a phone number, and the server rings it. Setup: `docs/phone-reminders.md`.
- It went through Twilio first. You asked why not Sarvam, so it now goes through Sarvam Voice Agents and the Twilio code is gone.
- Off by default. Only numbers in `PHONE_ALLOWLIST`, at most 10 calls a day in total, and none over the daily spending cap. The one-minute limit is a setting in Sarvam's dashboard. The 10:00 to 19:00 rule for shops does
  not apply here, because the person picks the time for their own phone.
- A call is never dialled twice, and is skipped if the server wakes up more than 15 minutes late.
- To open this to strangers, their number needs a check first (a code by SMS). That is not built.
- Reminder times now follow the visitor's own time zone. Before, "7 am" always meant India time.
- You can answer back now. I tried Kal's instructions as text on `sarvam-105b`: 10 short pretend calls (5 situations, twice each). He teased, waited, dropped it
  for a fever, said he is an AI, and stopped after two excuses. Sarvam's phone agent uses its own model, so this is a hint, not proof.
- Tested against a fake Sarvam server only, in `tests/test_ring.py` and in Chromium. **No real call was made.** `pytest`: `247 passed` offline.
- Sarvam's identity check asks for Aadhaar, which you do not have. A number from another company can be connected
  to Sarvam instead, with no change to the code. A Twilio trial did not work: it has no number of its own. A Vobiz trial did not either: Sarvam refused
  to import the number. You asked the organisers for a Sarvam number. Without one, the demo uses the simulated shops and no real calls.
- Needs from you: the number and the agent. Both ways are in `docs/phone-reminders.md`.

### The cake order that went wrong
You asked for a cake delivered at 10 am for ₹700. Kal dropped ₹600 at 9:30 without asking and booked ₹700 at 10. Replaying it showed five faults, all fixed:
- "At 10 am" was stored as 10 to 11, and any other time counted as wrong. Prism voted 78 to 85% to walk away. Now an offer within two hours
  of the wanted time is put to you if it fits the budget, and haggled first if it does not. If you don't answer in 60 seconds he moves on.
  This adds one rule to section 6 of the plan.
- He asked the shops about "tomorrow morning". An exact time is now said out loud: "tomorrow at 10 AM".
- He dropped "delivered to my address" when the sentence also held a time. Now only the time is taken out.
- The model copied details from the prompt's own examples: "a one kilo chocolate cake", "a tap is leaking". The examples are neutral now, and it is told not to copy.
- The details line once read "flowers for ₹500", and that line reaches the shop. Code now drops it if it holds the budget.

Checks: `pytest` `234 passed` offline. Two live runs of the same order in Chromium: he asked about 9:30 both times. In the second, the ₹600 shop added
₹180 for delivery after a yes, and he left. Sixth run of the 20-job evaluation, on this code: 16 booked of 19 possible (8 repairs, 8 others), 20% average
saving, none over budget, none at a wrong time. 20 jobs is too few to say the change caused the rise from 14.

### Different shops for different jobs
- You asked why every job rang the same three shops. The names were fixed in `data/shops.json`. Now 16 kinds of job have three shops each (a cake rings Maida Mahal,
  Phoonk Maro Cakes and Cream Raja), and prices, extra charges, free hours and order change every time. Anything else gets the original three.
- The names are invented jokes. I did not check whether a real shop uses any of them.
- The three voices and characters behind the names are still the same.
- Prism picks the kind of shop, in its own question asked at the same time as the form. Inside the form, the list of trades made the model invent a leaking tap again.
  22 of 22 varied requests got a fitting kind in one live round, by my own judgement (a passport photo went to paperwork).
- The opening line no longer says the time twice.
- The saved example is a new real haircut run, booked in 10 seconds. The shop that went over budget was turned down by hand.
- Kal once said "wants a haircut., at home". He now says one sentence, and home only if you asked for it (24 of 24 live tries for eight requests).
- "This evening" is always 16:00 to 20:00 now. The model once started it at 18:00. 12 of 12 varied time phrases were read right in one live round.
- `pytest`: `242 passed` offline. Seventh run of the 20-job evaluation, made just before those last two fixes: 16 booked of 19 possible (9 repairs, 7 others), 17% average saving, none over
  budget, none at a wrong time.

### A profile, encryption and getting ready to go online
- You asked for profiles, encryption and something deployable. This is the small version you picked: a profile without a password. PLAN.md rules out a login system
  before the deadline, and rushed passwords are how data leaks.
- One new dependency, `cryptography`, because Python has no encryption of its own.
- Everything people type, transcripts, profiles and numbers are encrypted. An older database is encrypted in place at the first start.
- On your own computer the key is made for you in `data/kal.key`, next to the database, so there it protects little. Online the key must come from the host.
- A job made with a profile opens only for that profile. A profile can be deleted with everything made under it.
- Uploads over 1.2 MB are refused before they are read. Online, plain http is sent to https.
- `pytest`: `262 passed` offline, among them a stranger trying every route of somebody else's job, and searching the raw database files for a name, a number and an
  address. In Chromium at 320, 390, 768 and 1280 px.
- Not done: a real deployment, sign-up, phone number checks by SMS, encrypted audio files, an outside security check.

### Less text on the page (Sadhana's design round)

- One question, one main button and one text box on the home screen. Small actions are icons with a name for screen readers.
- A shop's card shows its latest line. The whole call, Prism's percentages and the overruled decisions are behind **Full call**.
- The privacy list is folded, and the "Privacy" link opens it. The shops are still labelled as AI on every screen.
- When Kal asks about a price over the budget, he now says so.
- Words on screen at 390 px, same made-up content before and after, saved run for the calls: home 122 to 36, confirm 91 to 53, reminders 71 to 23, profile 140 to 24,
  calls 515 to 88 at the same moment of the run. The home screen fits a 390 by 844 phone without scrolling.
- Checked in Chromium at 320, 390, 768 and 1280 px in English, 390 and 1280 px in Hindi, plus one live cake order. Not checked on a real phone or in Safari.
- The new Hindi lines have not been reviewed by a native speaker.

## Live API calls made and estimated spend

- Estimated total: **₹108** over all sessions, from the meter in the code. The cap is ₹150 in any 24 hours. 4,520 chat, 1,629 Prism, 31 transcription and 201 speech calls.
- The meter showed ₹12 more for a while: re-recording the tests also ran the fake phone test against the real meter, three times. No call was made. The rows are removed and the test now uses its own meter.
- The total is an estimate from list prices. Transcriptions are charged as a full 30 seconds each, so it leans high.
- Real phone calls placed: **0**.

## How to run it

```bash
pip install -r requirements.txt
```
```bash
python -m app.demo "मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा, बजट 800 रुपये, कल सुबह किसी को बुला दो।"
```
```bash
uvicorn app.main:app --port 8000
```
```bash
pytest
```
