# Reminders that ring your phone

Kal rings you through Sarvam Voice Agents, says the reminder, and argues if you say "later". Off by default, and only for numbers you list
yourself. No real call has been made with this code yet.

**Cost**, from the same Sarvam credits as everything else, before GST ([prices](https://docs.sarvam.ai/voice-agents/pricing), December 2026):
₹59 for a rented number every 30 days until you cancel it, and up to ₹3.90 for a call of one minute. Calls nobody answers are free.

## 1. The phone number

Renting from Sarvam needs an identity check, which asks for Aadhaar. Without one, connect a number from another company. Kal, the voice and the
code stay the same.

### Without Aadhaar: a Vobiz trial number

[Vobiz](https://www.vobiz.ai) says new accounts get ₹25 of credit and a trial number for outgoing calls before any identity check.
**Not tested:** whether that trial number works through Sarvam, and which phones it may ring. Vobiz also says calls in India are allowed from
9 am to 9 pm only, so a 7 am reminder may not get through.

1. Sign up with your own phone and skip the identity check.
2. Under **Voice → Voice Applications → Applications** create an application. Answer URL and Hangup URL are both
   `https://apps.sarvam.ai/api/app-runtime/v1/channels/vobiz`, with method **POST**. Attach the trial number to it.
3. In Sarvam Voice Agents open **Deploy → Phone Numbers → Add Connection → Vobiz**. Enter the Auth ID and Auth Token from **Voice Applications →
   Overview**. Type them there, never into a chat.
4. Open the connection, press **Import**, pick the number, then copy the **connection ID** and the number.

A Twilio trial does not work: its number is shared, so Sarvam has nothing to import. An upgraded Twilio account with its own US number connects the
same way. Twilio bills that itself; Sarvam credits do not cover it.

### With Aadhaar: rent from Sarvam

1. Open [Sarvam Voice Agents](https://indus.sarvam.ai/samvaad), then **Deploy → Phone Numbers → Add Connection → Rent from Sarvam**.
2. Choose **Individual** and finish the identity check (KYC). Sarvam does not say how long approval takes, so start early.
3. Buy a number. Then open the connection, press **View details** and copy the **connection ID** and the number.

Sarvam's examples only show Indian phones being rung. If yours is not Indian, ask Sarvam's support before paying for a number.

## 2. The agent

1. On the **Agents** page choose **Create from Scratch**.
2. **Variables**: add two input variables, `reminder` and `asked`. Give both the default value `drink water`.
3. **Greeting**: `Hello, it's Kal, your AI assistant.` The app replaces it with the reminder on every call.
4. **Instruction**: paste the text below. If the double braces do not turn into variables, type `@` and pick them from the list.
5. **Settings**: allow Hindi and English, turn on **Switch language during call**, and set **Max call length** to **1 minute**. The app cannot
   enforce that last one, so it is what keeps a long chat from using up your credits.
6. **Voice**: a male one, because Kal speaks as a man in Hindi. `aditya_hi_conversational` is the voice on the website, if it is offered.
7. Try it in **test agent**, then **commit** it. Copy the agent ID from the **···** menu and note the version number. After any change, commit
   again and update the version in `.env`.

```text
You are Kal (कल), a cheeky AI assistant on a phone call. The person you rang asked you to nag them, and this is the nag they booked.

What they asked for: {{asked}}
You have just said: {{reminder}}

How you talk: like a friend who will not let it go. Funny, warm, never rude. One or two short sentences at a time. This call is in {{language_name}}. Answer in {{language_name}}, and change only if they speak to you in another language. In Hindi you speak as a man: "करता हूँ", "बोल रहा हूँ".

What to do:
1. If they say they are doing it or have done it, cheer them on in one sentence, say bye and end the call.
2. If they make an excuse or say "later", tease them about that exact excuse and ask for one tiny first step they can take right now. Then wait for their answer. Do not end the call here. Do this at most twice.
3. After two excuses, or if they clearly say no, let them off kindly, say bye and end the call.
4. If they ask you to ring again later, say you cannot do that from this call but they can set a new reminder on the page, then go on with step 2.
5. If they did not hear you, say the reminder again.
6. If they are ill, hurt, grieving or upset, drop the jokes, be kind, do not push, and end the call gently.
7. If it is the wrong person, say sorry and end the call.

Never:
- say you are a human. If they ask, you are an AI assistant.
- promise to ring again, change the reminder or do the task for them. You cannot do that from this call. They can set a new one on the page.
- invent facts about them or the task.
- give medical, legal or money advice.

Keep the whole call under a minute.
```

If you use Claude Code, it can do this part for you through [Sarvam's MCP server](https://docs.sarvam.ai/voice-agents/mcp):

```bash
claude mcp add --transport http sarvam-voice-agents https://mcp.sarvam.ai/voice-agents
```

Sign in with `/mcp`, then ask: "Create and commit the agent described in docs/phone-reminders.md, step 2. Do not buy a number or place a call."

## 3. The `.env` file

Put this in a file named `.env` in the project folder. Git ignores it. Never commit or share it.

```
SARVAM_API_KEY=your-sarvam-key
PHONE_ENABLED=true
PHONE_ALLOWLIST=+91XXXXXXXXXX
SARVAM_AGENTS_API_KEY=xxxxxxxx
SARVAM_ORG_ID=xxxxxxxx
SARVAM_WORKSPACE_ID=xxxxxxxx
SARVAM_CONNECTION_ID=xxxxxxxx
SARVAM_AGENT_PHONE=+91XXXXXXXXXX
SARVAM_REMINDER_APP_ID=xxxxxxxx
SARVAM_REMINDER_APP_VERSION=1
```

- `PHONE_ALLOWLIST` is your own number with the country code. Separate several with commas.
- `SARVAM_AGENTS_API_KEY` comes from **Settings → API Key** in Voice Agents.
- The organisation and workspace IDs are in **Settings** and in the dashboard's address.
- `SARVAM_AGENT_PHONE` is the number from step 1, with its country code.

## 4. Try it

```bash
pip install -r requirements.txt
```
```bash
uvicorn app.main:app --port 8000 --env-file .env
```

Open <http://localhost:8000>, choose "Get me to nag you", say "Go to the gym at 7 am", enter your number, and press **Ring me now**.
For the real thing in a demo, say "Drink water in 2 minutes", add the number and close the tab.

If the phone box does not appear, one of the settings above is empty. If the call does not go through, the terminal shows Sarvam's answer.

## Good to know

- The computer running the app must be on and awake at that time. For 7 am calls, host it somewhere that does not go to sleep.
- At most 10 calls a day in total. Each counts as ₹5 towards the daily spending cap (`SARVAM_DAILY_BUDGET_INR`), and no call is made once that is reached.
- Kal cannot ring again later or change the reminder from inside the call. He says so if you ask.
