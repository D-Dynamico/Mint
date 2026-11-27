# Session

_Rewrite this file each session. Current work only. Past decisions go in docs/DECISIONS.md._

## Now
- Stage 1 DONE (WhatsApp round trip, live). Stage 2 in progress
- Done in Stage 2: spend cap + kill switch (§8.4), Gemini gateway `app/pipeline/gemini.py` (only SDK user, charge() before each call, SDK retries off), inspection (§4) + §9 decision, shared copy in `app/replies.py`, `scripts/inspect_fixtures.py`, image prep `app/pipeline/images.py`, §6.2 similarity check + §6.1 judge + verify() in `app/pipeline/verify.py` (SSIM placeholder 0.75; judge pass computed by us, similarity first so a framing fail costs nothing), §5 edit prompt + ratio framing `app/pipeline/edit.py` (pads off-ratio photos, crops back), §8.2 lock + §8.3 rate limit, §7 compose, full worker pipeline behind PIPELINE_ENABLED (default false = echo). 252 tests
- Models: vision gemini-3.5-flash-lite, edit gemini-3.1-flash-lite-image (DECISIONS.md). Key is FREE tier: only fixtures go to Gemini, users stay on the echo
- LIVE since 2026-11-27 23:40: PIPELINE_ENABLED=true in .env, paid key, server on laptop + ngrok

## Inspection prompt results (10 fixtures, all valid JSON, all verdicts correct after v3)
- v1: close-ups (dent, scratches) refused as "partial" -> rule fixed, close-ups accepted
- v2: broken headlight + torn bumper called fixable (no matching issue type) -> any damage outside fix list = too_severe
- v3: pitch-dark night shot called "no damage" -> must see the paint to judge, else unusable
- Current: dent/scratches/muddy fixable; all_mix/crushed/damaged_headlight too_severe; blurry/car_night unusable; cat not_car; interiror interior
- Same verdicts on 2 consecutive runs for the first 8 (stability looks fine)
- 10 MB crushed.jpg timed out (60s) until photos were shrunk first: `app/pipeline/images.prepare()` (EXIF rotate, max 1600px, JPEG, metadata stripped). Gateway now also wraps SDK network errors as GeminiError

## Quality gate + calibration (details in DECISIONS.md 2026-11-27)
- Gate exposed 3 bad edits passing verification (invented wheel at frame edge x2, red light). Fixed with: judge v2 (differences first, same_shape, repairs_done), JUDGE_MODEL=gemini-3.8-flash (in .env), deterministic edge check, SIMILARITY_MAX
- fixtures/calibration: 10 real edits with manual labels; `scripts.calibrate_verifier --runs 3`: 0/30 leaks
- Dent is the hard case: model often redraws the rear door/wheel or skips the dent. Now caught, but costs retries/refusals

## Next
1. Watch live logs: `sim=`, `edge=` and `judge:` lines per attempt. DEBUG_SAVE_FAILED=true (own testing only, NOT while HR tests) keeps refused photos in out/failed/ for 7 days. If good edits fail on SIMILARITY_MIN/edge, retune (need the photo as a fixture)
2. Add fixtures/cars/flat_tyre.jpg, run edit_fixtures + calibrate on it (flat tyres now fixable, unverified)
3. Optional fixture: one more cosmetic mix (clean_car + faded_headlights added, all 12 verdicts right, gate passed)
4. Stage 4: README + render.yaml + Dockerfile done. Left: deploy on Render (user's account, after HR test), /health ping, move webhook, gallery (needs own photos)

## Blockers
- None. Paid key now: user photos may go to Gemini once PIPELINE_ENABLED=true

## Notes for next session
- WA_TOKEN: system-user token (mint-bot), expires 2027-01-26 14:14 UTC. Extra scopes, optionally regenerate with only the two WhatsApp ones
- Meta IDs: app 1464380880094306, WABA 1145782664877841, phone number ID 1407816655757559
- Run uvicorn without --reload on Windows; ngrok URL https://dodge-print-crewmate.ngrok-free.dev/webhook (changes on restart)
- Python scripts that rewrite text files must pass encoding="utf-8" (Windows default is cp1252)
- dent.jpg has a Team-BHP watermark, car_night.jpg shows a readable plate: fine for tests, not for the public gallery
- Deferred: README (Stage 4)
