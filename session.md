# Session

_Rewrite this file each session. Current work only. Past decisions go in docs/DECISIONS.md._

## Now
- Stage 1 (WhatsApp round trip), see docs/WORKFLOWS.md
- Live end to end: Meta -> ngrok -> /webhook -> signature ok -> parsed (text from own phone logged masked)
- Done: scaffold, config (§11), GET verify (§3.1, passed in Meta), signature (§3.2), event filter incl. photo-as-document (§3.5, §9), /health (§10), access-log query stripping (§11). 30 tests pass
- Meta IDs (not secret): app 1464380880094306, WABA 1145782664877841. App subscribed to `messages`; WABA -> app link added via `POST /{waba}/subscribed_apps` (it was missing, messages didn't arrive before that)

## Next
1. Permanent token (URGENT: temp tokens now only last ~1-2h)
2. Dedupe on message ID (§8.1) before scheduling the job
3. Echo: background job downloads the photo, uploads it back, sends it (§3.3, §3.4) via `app/whatsapp/client.py`
4. Add HR as test recipient only once the bot works (warn them about the code)

## Open questions
- Image model: check exact current Gemini image model ID in the docs before coding §5
- Gemini quality gate on fixtures (docs/WORKFLOWS.md Stage 2)

## Blockers
- Permanent system-user token: "Generate token" button not visible. Check own role is Admin (Business settings > People), system user role is Admin, app in the same business portfolio.

## Notes for next session
- Venv in `.venv`, install with `pip install -r requirements-dev.txt`
- Windows: `uvicorn --reload` hangs on reload while ngrok holds a connection. Run without --reload and restart by hand
- ngrok URL (changes on restart, then update Meta callback): https://dodge-print-crewmate.ngrok-free.dev/webhook
- Deferred: README (Stage 4)
