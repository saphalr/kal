# Status

| Milestone | State |
|---|---|
| M0 Smoke test | done |
| M1 Understand the task | done |
| M2 Decide | done |
| M3 Full job in the terminal | not started |
| M4 The web page | not started |
| M5 Excuse Court and share card | not started |
| M6 You be the shopkeeper | not started |
| M7 Phone adapter, off | not started |
| M8 Proof and polish | not started |

## Decisions I made

- The repo is private for now, because that was the latest instruction. The hackathon needs it public.
- Work is on `build/overnight`; `main` only has GitHub's initial commit.

## Needs a human

- Make the repo public before the leaderboard scan.

- Speech to text uses `codemix`: it keeps "₹800" and "AC" as digits and Latin letters, which suits the number check. `transcribe` was also correct.
- Auth: every endpoint takes `api-subscription-key` (docs llms.txt says so for all of them, chat included). The proxy adds the key here, so the code sends no header when `SARVAM_API_KEY` is unset. I could not test a self-sent key.
- The spending cap counts a rolling 24 hours, not a calendar day, so it does not reset at midnight during this run.
- Browser recordings have no reliable length, so each transcription is charged as the full 30 seconds in the meter. The meter overstates, never understates.
- A budget is used only if the number parser also finds it in what the customer said. Otherwise Kal asks.
- Extraction has two fields beyond the plan: `job_en` (English subtitle) and `typical_price_inr`. The second only sets the simulated shops' prices and is never shown to Kal.
- A booking also fails if the shop's "yes" contains a different amount, whatever Prism says.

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

## Live API calls made and estimated spend

- One Bulbul call before this repo existed (7 characters, about ₹0.01).

## How to run it

Nothing to run yet.
