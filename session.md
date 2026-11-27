# Session

_Rewrite this file each session. Current work only. Past decisions go in docs/DECISIONS.md._

## Now
- Stage 1 (WhatsApp round trip) DONE. All exit criteria ticked in docs/WORKFLOWS.md
- Live: photo echoed back in ~4.6s, text gets the §9 "send me a photo" reply
- Built: config (§11), verify (§3.1), signature (§3.2), event filter (§3.5, §9), dedupe (§8.1), WhatsApp client (§3.3, §3.4), echo worker with §9 error replies, /health (§10), log redaction (verify token, httpx URLs, phone numbers, §11). 54 tests pass, dedupe + signature mutation checks verified
- Meta IDs (not secret): app 1464380880094306, WABA 1145782664877841, phone number ID 1407816655757559. WABA -> app link was added by API (`POST /{waba}/subscribed_apps`)

## Next (Stage 2: AI pipeline)
1. Check current Gemini vision + image model IDs and per-image price in the Gemini docs; fill VISION_MODEL / IMAGE_MODEL / GEMINI_API_KEY
2. `guards.charge(kind)` spend cap (§8.4) BEFORE any Gemini code
3. Fixtures: 4-5 damaged car photos + edge cases in `fixtures/cars/`
4. Inspection (§4) with pydantic schema, then edit (§5), outputs to `out/`
5. Per-user lock (§8.2) + rate limit (§8.3) before the pipeline replaces the echo
6. Add HR as test recipient only once previews work (warn them about the code)

## Open questions
- Gemini quality gate on fixtures (docs/WORKFLOWS.md Stage 2)

## Blockers
- None

## Notes for next session
- WA_TOKEN: system-user token (mint-bot, Car Polish portfolio 3004797236585421), expires 2027-01-26 14:14 UTC. Has extra scopes (business_management etc), optionally regenerate with only the two WhatsApp ones
- Run without --reload on Windows (reload hangs while ngrok holds a connection), restart by hand
- ngrok URL (changes on restart, then update Meta callback): https://dodge-print-crewmate.ngrok-free.dev/webhook
- Deferred: README (Stage 4)
