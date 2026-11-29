# Workflows

## Setup
1. Create the venv and install:
   - Windows (PowerShell): `python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements-dev.txt`
   - macOS/Linux: `python -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt`
2. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` on Windows, `cp` elsewhere), fill in values. `.env` is gitignored, never commit it.
3. Meta: create app, add WhatsApp product, note `phone_number_id`, add test recipients (own number first, then HR with a heads-up about the code).
4. Create a system user, generate a system-user token (60-day expiry, see DECISIONS.md) with `whatsapp_business_messaging` and `whatsapp_business_management`. Do this on day one.
5. Set a billing alert in Gemini as a backstop. Real cap is in code (§8.4).
6. `uvicorn app.main:app --reload --port 8000`, `ngrok http 8000`, set webhook URL (ending in `/webhook`) + verify token in the Meta dashboard, subscribe to `messages`. On Windows, drop `--reload`: it hangs while ngrok holds a connection.
7. Link the WhatsApp Business Account to the app, or messages never reach the webhook even though verify passed: `POST https://graph.facebook.com/<version>/<WABA_ID>/subscribed_apps` with the token. Check with a `GET` on the same URL.
8. Paid Gemini key before `PIPELINE_ENABLED=true` (image models have no free tier; free-tier content may be used by Google).

## Build stages (exit criteria)
### Stage 1: WhatsApp round trip
- [x] GET verify passes in the Meta dashboard
- [x] Signature check rejects a tampered body (unit tests)
- [x] Send a photo, get the same photo back (live, ~4.6s)
- [x] Sending the same event twice produces one reply (dedupe, unit tests)
- [x] Status events are ignored (unit tests)

### Stage 2: AI pipeline
- [x] Inspection returns valid JSON on all fixtures
- [x] Edit runs on all fixtures, outputs saved under `out/` for review (fixable ones; others stop at inspection)
- [x] Quality gate: Gemini run twice on every fixture, each output scored for verification pass (judge + similarity) and a manual same-car check (colour, wheels, plate, angle, background, damage fixed, looks real). Gate passes if the manual same-car score is at least 7/10. Table recorded in DECISIONS.md
- [x] Verifier calibration: zero outputs that fail your manual check get past verification (0/30 on fixtures/calibration, 10 labelled edits)
- [ ] Prompt versions compared the same way, best one kept, scores in DECISIONS.md
- [x] Every paid call goes through `guards.charge`

Time-box prompt tuning (2-3 hours max). Verification catches what tuning misses.

### Stage 3: Verification + edge cases
- [x] Judge + similarity both wired, threshold tuned and recorded
- [x] One retry then honest refusal (unit tests, fake Gemini)
- [ ] Every row of the §9 edge-case table has a test or manual check
- [ ] Burst of 3 photos gives one result + one "one at a time" message (unit-tested with the lock; live check needs billing)
- [x] Caps and kill switch tested

### Stage 4: Deploy + polish
- [x] Deployed on Render (https://mint-bot-tzj7.onrender.com), [x] /health ping set up (UptimeRobot or cron-job.org, ~10 min)
- [ ] HF Space backup builds (Dockerfile, port 7860, secrets in Space settings)
- [x] Webhook pointed at the deployed URL, ngrok gone
- [ ] Message the bot yourself before sending details to HR
- [x] README: what it does, how verification works, setup, note that the first reply may take a few extra seconds
- [x] render.yaml + Dockerfile ready (app runs from env vars alone, ~120 MB RAM)
- [ ] Gallery: 5-6 before/after pairs, including a couple where verification caught a bad output
- [ ] Demo video (if required)

## Definition of done (any change)
- Tests pass, new behaviour has a test
- No paid call outside `guards.charge`
- Secrets and full phone numbers not in logs
- § cited in docstring and commit
- DECISIONS.md updated if a choice changed, session.md rewritten
