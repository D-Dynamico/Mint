# Session

_Rewrite this file each session. Current work only. Past decisions go in docs/DECISIONS.md._

## Now
- Stage 1 (WhatsApp round trip), see docs/WORKFLOWS.md
- Not started: repo scaffold, Meta app, test number

## Next
1. Create Meta app, get test number, add own number + HR number as test recipients (warn HR about the verification code)
2. Generate permanent system-user token (temp token dies in 24h)
3. Webhook GET verify + POST receive with signature check (§3.1, §3.2)
4. Echo: download incoming photo, upload it back, send it (§3.3)

## Open questions
- Image model: check exact current Gemini image model ID in the docs before coding §5
- Gemini quality gate on fixtures (docs/WORKFLOWS.md Stage 2)

## Blockers
- None

## Notes for next session
- 2026-11-26 doc review done: added .gitignore, Windows setup commands, §6.2 size-mismatch rule, new §9 rows (document photos, unsupported format, no-image output, errors/timeouts), cold-start dedupe risk in DECISIONS.md
- Deferred: README (Stage 4)
