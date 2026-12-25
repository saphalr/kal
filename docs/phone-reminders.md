# Reminders that ring your phone

Off by default, and only for numbers you list yourself. No real call has been made with this code yet.

## 1. Twilio

1. Sign up at <https://www.twilio.com/try-twilio> with the country your phone is in, and verify that phone. A trial can only ring verified numbers.
2. Get the trial phone number. For calls to India it must not be an Indian number.
3. In the Console, open Voice, Settings, Geo permissions and make sure your country is ticked.
4. Copy the Account SID, the Auth Token and the Twilio number.

## 2. The `.env` file

Put this in a file named `.env` in the project folder. Git ignores it. Never commit or share it.

```
SARVAM_API_KEY=your-sarvam-key
PHONE_ENABLED=true
PHONE_ALLOWLIST=+91XXXXXXXXXX
TWILIO_ACCOUNT_SID=ACxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxx
TWILIO_FROM=+1XXXXXXXXXX
```

`PHONE_ALLOWLIST` is your own number with the country code. Separate several with commas.

## 3. Try it

```bash
pip install -r requirements.txt
```
```bash
uvicorn app.main:app --port 8000 --env-file .env
```

Open <http://localhost:8000>, choose "Get me to nag you", say "Go to the gym at 7 am", enter your number, and press **Ring me now**.
For the real thing in a demo, say "Drink water in 2 minutes", add the number and close the tab.

If the call does not go through, the terminal shows a link that explains Twilio's error. The common ones:

| Code | Meaning |
|---|---|
| 21219 | The number is not verified in your Twilio trial |
| 21215 | Your country is not ticked in Geo permissions |
| 20003 | Wrong Account SID or Auth Token |

## Good to know

- A trial call starts with a short message from Twilio before Kal speaks.
- On your own computer Twilio's voice reads the line. For Kal's real voice, put the site online and set `PUBLIC_URL` to its https address.
- The computer running the app must be on and awake at that time. For 7 am calls, host it somewhere that does not go to sleep.
- At most 10 calls a day in total, one minute each.
