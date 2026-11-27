# Session

_Rewrite this file each session. Current work only. Past decisions go in docs/DECISIONS.md._

## Now (2026-11-28)
- Stages 1-3 DONE. Bot is LIVE on Render (laptop server stopped), PIPELINE_ENABLED=true, paid Gemini key. Branch stage2/inspection, 295 tests
- Pipeline: prepare -> inspect -> decide -> edit -> verify (similarity + edge + judge) -> one stricter retry -> compose. Shared loop in `app/pipeline/preview.py`
- Models (all in .env): vision gemini-3.5-flash-lite, edit gemini-3.1-flash-lite-image, judge gemini-3.8-flash (price doubles 2027-01-01)
- Quality gate passed, verifier calibrated: `fixtures/calibration/` (12 labelled real edits), `scripts.calibrate_verifier --runs 3` must show 0 leaks
- Thresholds: SIMILARITY_MIN 0.75, SIMILARITY_MAX 0.98, EDGE_SIMILARITY_MIN 0.82
- Follow-ups: preview has buttons Try again / Just the after photo (15-min memory, app/recent.py); typed again/after/help work
- Fixtures: 13 photos, all verdicts right. Fixable: dent, scratches, muddy_car, faded_headlights. Flat tyres now fixable but no fixture yet
- Stage 4 DEPLOYED 2026-11-28: Render srv-dc4t63h5efls73al0i2g, https://mint-bot-tzj7.onrender.com (free, Singapore, branch stage2/inspection, autoDeploy off). Meta webhook moved there, verified

## Learned from live testing
- 3 of 7 live photos refused: §6.2 fails (edit model reframing/redrawing), not photo quality. Refusal copy no longer says "try a clearer photo"
- Web photos can get IMAGE_RECITATION (model won't edit an image it recognises). Own photos work best; NO_EDIT reply covers it
- Dent is the hard case (model redraws rear door/wheel or skips the dent): caught, costs retries
- Known limit: a second panel can be sent lightly half-repaired; no AI check catches it (DECISIONS.md 2026-11-28). Idea: per-damage boxes + deterministic change check
- Rate limit (5/hour) was hit during testing; raise USER_JOBS_PER_HOUR for test sessions

## Next
1. Own test session with phone-camera photos. Optional DEBUG_SAVE_FAILED=true (saves refusals to out/failed/, 7 days) to review refusals by eye; retune thresholds only if good edits are blocked
2. Save a flat-tyre photo as fixtures/cars/flat_tyre.jpg, run edit_fixtures + calibrate on it
3. Set up external /health ping every ~10 min (free plan sleeps after 15 min idle). Stop laptop server + ngrok. Send a real photo end to end
4. Add HR as test recipient (they send the Meta code), warn them first. DEBUG_SAVE_FAILED must be off
5. Gallery for README: needs own photos (fixture rights unclear)
6. Optional: one more cosmetic-mix fixture. Work on branches off main (main = Render)

## Blockers
- None

## Notes for next session
- WA_TOKEN: system-user token (mint-bot), expires 2027-01-26 14:14 UTC. Extra scopes, optionally regenerate with only the two WhatsApp ones
- Meta IDs: app 1464380880094306, WABA 1145782664877841, phone number ID 1407816655757559
- Run uvicorn without --reload on Windows; ngrok URL https://dodge-print-crewmate.ngrok-free.dev/webhook (changes on restart)
- Python scripts that rewrite text files must pass encoding="utf-8" (Windows default is cp1252)
- dent.jpg has a forum watermark, car_night.jpg a readable plate: fine for tests, not for a public gallery
- Caching repeated photos: deferred by user decision
