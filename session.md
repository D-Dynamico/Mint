# Session

_Rewrite this file each session. Current work only. Past decisions go in docs/DECISIONS.md._

## Now
- Stage 1 DONE (WhatsApp round trip, live). Stage 2 in progress
- Done in Stage 2: spend cap + kill switch (§8.4), Gemini gateway `app/pipeline/gemini.py` (only SDK user, charge() before each call, SDK retries off), inspection (§4) + §9 decision, shared copy in `app/replies.py`, `scripts/inspect_fixtures.py`, image prep `app/pipeline/images.py`, §6.2 similarity check + §6.1 judge + verify() in `app/pipeline/verify.py` (SSIM placeholder 0.75; judge pass computed by us, similarity first so a framing fail costs nothing), §5 edit prompt + ratio framing `app/pipeline/edit.py` (pads off-ratio photos, crops back), §8.2 lock + §8.3 rate limit, §7 compose, full worker pipeline behind PIPELINE_ENABLED (default false = echo). 252 tests
- Models: vision gemini-3.5-flash-lite, edit gemini-3.1-flash-lite-image (DECISIONS.md). Key is FREE tier: only fixtures go to Gemini, users stay on the echo
- Billing blocked by Google fraud check (user retrying / support). Edits need billing

## Inspection prompt results (10 fixtures, all valid JSON, all verdicts correct after v3)
- v1: close-ups (dent, scratches) refused as "partial" -> rule fixed, close-ups accepted
- v2: broken headlight + torn bumper called fixable (no matching issue type) -> any damage outside fix list = too_severe
- v3: pitch-dark night shot called "no damage" -> must see the paint to judge, else unusable
- Current: dent/scratches/muddy fixable; all_mix/crushed/damaged_headlight too_severe; blurry/car_night unusable; cat not_car; interiror interior
- Same verdicts on 2 consecutive runs for the first 8 (stability looks fine)
- 10 MB crushed.jpg timed out (60s) until photos were shrunk first: `app/pipeline/images.prepare()` (EXIF rotate, max 1600px, JPEG, metadata stripped). Gateway now also wraps SDK network errors as GeminiError

## Judge live check (`scripts/judge_fixtures.py`, synthetic edits on dent/scratches/muddy_car)
- 9/9 right send/block outcome: unchanged passes, colour shift and sticker fail
- Sticker always named new_artifacts; colour shift named same_colour only 1/3 (else background/artifacts), so retry hints may be off
- First colour variant was a no-op on the silver car (low saturation), fixed in the script
- GAP: an unchanged photo passes verify(), and the judge claimed "dent fixed" on it. issues_fixed is not trustworthy. Needs a "nothing was repaired" check; decide once real edits show what SSIM a genuine edit scores (re-encode alone is >= 0.995)

## Next
1. Fixtures still missing: clean well-lit car (no damage), faded/yellowed headlights (cosmetic), one more cosmetic mix. all_mix is really an edge_severe case
3. When billing works: run edits on all fixtures (script saving to out/), retune SIMILARITY_MIN, check the edit model honours the ratio, add the "nothing repaired" check, then PIPELINE_ENABLED=true
4. Stage 4: deploy (Render), README
5. Add HR as test recipient only once previews work

## Blockers
- Google Cloud billing (needed for real edits, and to retune SIMILARITY_MIN on real outputs)

## Notes for next session
- WA_TOKEN: system-user token (mint-bot), expires 2027-01-26 14:14 UTC. Extra scopes, optionally regenerate with only the two WhatsApp ones
- Meta IDs: app 1464380880094306, WABA 1145782664877841, phone number ID 1407816655757559
- Run uvicorn without --reload on Windows; ngrok URL https://dodge-print-crewmate.ngrok-free.dev/webhook (changes on restart)
- Python scripts that rewrite text files must pass encoding="utf-8" (Windows default is cp1252)
- dent.jpg has a Team-BHP watermark, car_night.jpg shows a readable plate: fine for tests, not for the public gallery
- Deferred: README (Stage 4)
