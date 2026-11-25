# Spyne refurb-preview bot

WhatsApp bot: user sends a photo of a damaged car, bot replies with a before/after image showing the car refurbished. The hard part is keeping it the SAME car. Fix only damage, change nothing else.

## Rules
- Never send an output that failed verification. One retry max, then tell the user honestly.
- Every paid API call goes through `app/guards.py` (spend cap). No direct model calls from anywhere else.
- Webhook handler returns 200 fast. All slow work runs in a background task.
- Secrets only from env (`app/config.py`). Never log tokens, media URLs or phone numbers in full.
- Model IDs live in config, never hardcoded.
- Never automate a personal WhatsApp account. Meta Cloud API (or Twilio sandbox) only.
- Cite `docs/SYSTEM_DESIGN.md` § numbers in docstrings and commit messages (e.g. `§6.2`).
- User-facing copy: short, no em dashes, always the AI-preview disclaimer.

## Docs (read on demand, not all at once)
- `docs/SYSTEM_DESIGN.md`: § index, start here to find the right doc
- `docs/ARCHITECTURE.md`: modules, data flow, state
- `docs/API.md`: our endpoints + Meta/Gemini contracts we rely on
- `docs/PRESERVATION_RULES.md`: what to fix, what must never change, when to refuse
- `docs/DECISIONS.md`: why things are the way they are
- `docs/WORKFLOWS.md`: setup, build stages, definition of done
- `docs/TEST_PLAN.md`: fixtures, tests, mutation checks

## Commands
- Run: `uvicorn app.main:app --reload --port 8000`
- Tunnel (dev only): `ngrok http 8000`
- Test: `pytest -q`

## Session
Read `session.md` at start. Rewrite it (not append) at the end, keep it under ~40 lines. Use the handoff skill when ending a long session.
