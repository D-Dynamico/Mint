# System design index

Stable § numbers. Cite them in docstrings and commits. Never renumber; add new sections at the end of a block.

| § | Topic | Doc | Code |
|---|---|---|---|
| §1 | Overview and quality bar | this file | |
| §2 | End-to-end message flow | ARCHITECTURE.md | `app/main.py`, `app/worker.py` |
| §3.1 | Webhook verification (GET) | API.md | `app/main.py` |
| §3.2 | Signature check (X-Hub-Signature-256) | API.md | `app/whatsapp/signature.py` |
| §3.3 | Media download and upload | API.md | `app/whatsapp/client.py` |
| §3.4 | Sending text and images | API.md | `app/whatsapp/client.py` |
| §3.5 | Ignoring status and non-message events | API.md | `app/main.py` |
| §4 | Vision inspection (is it a car, usable, issues, severity) | PRESERVATION_RULES.md | `app/pipeline/inspect.py` |
| §5 | Image edit prompt and call | PRESERVATION_RULES.md | `app/pipeline/edit.py` |
| §6.1 | Verification: AI judge | PRESERVATION_RULES.md | `app/pipeline/verify.py` |
| §6.2 | Verification: deterministic similarity check | PRESERVATION_RULES.md | `app/pipeline/verify.py` |
| §6.3 | Retry policy | PRESERVATION_RULES.md | `app/worker.py` |
| §7 | Before/after composition and reply copy | ARCHITECTURE.md | `app/pipeline/compose.py` |
| §8.1 | Dedupe by message ID | ARCHITECTURE.md | `app/guards.py` |
| §8.2 | Per-user lock (one photo at a time) | ARCHITECTURE.md | `app/guards.py` |
| §8.3 | Per-user rate limit | ARCHITECTURE.md | `app/guards.py` |
| §8.4 | Global spend cap and kill switch | ARCHITECTURE.md | `app/guards.py` |
| §9 | Edge cases | PRESERVATION_RULES.md | `app/worker.py` |
| §10 | Hosting and keep-alive | WORKFLOWS.md | `Dockerfile`, `/health` |
| §11 | Config and secrets | ARCHITECTURE.md | `app/config.py`, `.env.example` |

## §1 Overview and quality bar
Making a car look refurbished is easy. Keeping it the same car is the product. The bot fixes visible damage (scratches, dents, dirt, faded headlights, scuffed bumpers) and preserves identity: make, model, paint colour, wheels, badges, number plate, camera angle, background, lighting. If it cannot do that reliably, it says so instead of sending a bad preview. Same "never fabricate" principle as Vera.
