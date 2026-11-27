# Decisions

Format: date, decision, why, alternatives rejected. Newest at the bottom.

## 2026-11-26: Meta WhatsApp Cloud API with the test business number
Why: official, free, real API integration. HR's number is added as a test recipient (they message the bot, it does not run on their number).
Fallback: Twilio WhatsApp sandbox (no number verification, but sessions expire after ~72h).
Rejected: unofficial libraries on a personal WhatsApp (ban risk, against ToS).

## 2026-11-26: Python + FastAPI, background tasks for generation
Why: strongest stack, used in Vera. Generation takes 10-30s, the webhook must return fast.
Rejected: a job queue (Redis/Celery). Overkill for a single instance on free hosting.

## 2026-11-26: Gemini vision for inspection and AI judge
Why: no image generation needed for these, near free.

## 2026-11-26: Gemini for image editing
Why: cheapest per image, and conversational editing suits the stricter retry prompt. Check the current model ID and price in the docs.
Rejected: GPT Image and Flux Kontext, not compared, to keep cost down.
Quality gate (WORKFLOWS.md Stage 2) decides whether it ships. Scores: TBD
| Prompt version | Passed verification | Same car (manual) | Damage fixed | Notes |
|---|---|---|---|---|

## 2026-11-26: Verification = AI judge + deterministic similarity
Why: an AI judge from the same model family may go easy on its own output. SSIM / perceptual hash catches angle, crop and background changes cheaply.
Threshold: TBD after fixture tuning.

## 2026-11-26: One retry, then honest refusal
Why: caps cost and latency, matches the "never fabricate" bar.

## 2026-11-26: Spend cap enforced in code
Why: Google Cloud budgets alert by default, they don't stop charges, so a looping bug could run up a bill. Daily caps + per-photo max of 2 edit calls + kill switch env var. Provider billing alerts as backstop.

## 2026-11-26: In-memory state for guards
Why: single free instance, no database. A restart resets dedupe and counters, accepted. Render's free disk is wiped on restart, so nothing persistent is stored there.

## 2026-11-26: Single side-by-side before/after image
Why: reads better in a chat than two separate images.

## 2026-11-26: Hosting on Render free, HF Spaces backup
Why: free HTTPS (Meta needs it). Render sleeps after ~15 min idle, kept awake by a /health ping every ~10 min. HF Spaces (Docker) sleeps only after ~2 days idle.
Rejected: Vercel/serverless (cuts off long background work), laptop + ngrok for the demo (dies when the laptop sleeps or the URL changes).

## 2026-11-26: Similarity check fails on aspect-ratio change, resizes otherwise (§6.2)
Why: the edit model can return a different resolution. A changed aspect ratio means the framing changed, which is a preservation failure. Same ratio at a different size is harmless, so resize to the original before SSIM.
Rejected: always resizing (hides crops), always failing on size mismatch (fails good outputs).

## 2026-11-26: Accepted risk: duplicate replies after a cold start (§8.1, §10)
If Render restarts or wakes from sleep, the in-memory dedupe is empty, and a Meta redelivery of an already-handled event could produce a second reply (and a second paid run). Mitigated by the /health ping keeping the instance awake. Accepted for a single-instance demo. Revisit (persist seen IDs) only if it shows up in practice.

## 2026-11-26: Photos sent as documents are treated as images (§3.3, §9)
Why: users often send car photos "as a file" to keep quality. Rejecting them would be a confusing failure for a valid photo.

## 2026-11-27: System-user token with 60-day expiry, not "Never" (§3, §11)
Why: the project only needs to run until about January 2027. A 60-day token (expires ~2027-01-26) switches itself off after that, so no live credential is left behind. Temp tokens from API Setup were rejected: they now last only ~1-2h.
If the project runs longer: generate a new token on the same system user and update `WA_TOKEN` in `.env` and in the host's secret settings.
