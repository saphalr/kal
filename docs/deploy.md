# Putting Kal online

Written for [Railway](https://railway.com), because Kal needs a server that never sleeps and a small disk. Not tried yet: the online
settings were tested on a normal computer, but neither the container nor a real deployment was. Any host that runs a Dockerfile with a disk works the same way.

**Cost** ([prices](https://railway.com/pricing), December 2026): a new account gets $5 of credit for 30 days without a card. After that the Hobby plan is $5 a month.
When the credit runs out, the site stops.

## 1. Make the encryption key

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Save it in a password manager. It locks everything people tell Kal. If you lose it, the saved data cannot be read again, by you or anyone.
Never put it in the repo or a chat.

## 2. Create the service

1. On Railway choose **New Project**, then deploy from the GitHub repo. It finds the `Dockerfile` by itself.
2. Add a **volume** to the service with the mount path `/srv/store`.
3. Under **Variables** add:

| Name | Value |
|---|---|
| `SARVAM_API_KEY` | your Sarvam key |
| `KAL_KEY` | the key from step 1 |
| `SARVAM_DAILY_BUDGET_INR` | the most Kal may spend in 24 hours, like `150` |
| `RAILWAY_RUN_UID` | `0`, because Railway's volumes belong to root |
| `FORWARDED_ALLOW_IPS` | `100.64.0.0/10`, so the hourly limits count each visitor separately. See the check below |

4. Under **Settings → Networking** generate a domain. HTTPS comes with it.
5. Keep **one replica**, and keep **serverless** (sleeping) off. Queues live in memory, and a sleeping server rings nobody.

For reminders on your own phone add the settings from [phone-reminders.md](phone-reminders.md) as well. Kal still rings only numbers in `PHONE_ALLOWLIST`.

## 3. Check it

- The page opens with `https://`, and `http://` jumps to it.
- Save a profile, reload, and your name is in the top bar. Deploy again, and it is still there. If not, the volume is missing.
- The deploy log shows visitors' addresses. If every visitor shows up as `100.something`, fix `FORWARDED_ALLOW_IPS`: otherwise all visitors share one limit.
- If the start fails with a message about `KAL_KEY`, that is on purpose. Kal will not run online without the right key.

## What is protected, and what is not

- What people type, transcripts, profiles and phone numbers are encrypted in the database. The key lives in the host's settings, not next to the data.
- Someone who gets into your Railway account has both. Turn on two-factor login there and on GitHub.
- The spoken audio files are not encrypted. They sit on the volume and are deleted with their job, within about a day.
- A profile opens only with a random cookie that page scripts cannot read. The database holds just a hash of it. On a shared computer, the next
  person has the same profile, so delete it when done.
- There are no accounts, no recovery and no check that a phone number is really yours. That is why Kal rings only listed numbers.
- Nobody from outside has tested the security.
