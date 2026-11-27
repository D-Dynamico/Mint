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

## 2026-11-27: Models: gemini-3.5-flash-lite (vision), gemini-3.1-flash-lite-image (edit) (§4, §5, §6.1)
Prices from aistudio.google.com/docs/pricing on 2026-11-27, verified verbatim:
- Edit: gemini-3.1-flash-lite-image, $0.0336 per 1K output image, input $0.25/1M. Stable, Google's recommended migration target. Weakness "not optimized for multi-turn sequential editing" doesn't matter: our retry is a fresh call.
- Vision: gemini-3.5-flash-lite, $0.30 in / $2.50 out per 1M, ~$0.001 per call, Stable, free tier available.
- Per photo ~$0.04 typical, ~$0.08 with retry. DAILY_EDIT_CAP=60 bounds a bad day at ~$2.50.
Rejected: gemini-3.1-flash-image ($0.067, 2x), gemini-3-pro-image ($0.134), gemini-2.5-flash-image (deprecated, shuts down 2027-03-15), gemini-2.5-flash-lite for vision (limited to accounts that used 2.5 before).
Backup for the quality gate: gemini-nano-banana-2.1 (same $0.0336 per image, "conversational editing").
Open: whether the edit model keeps the input aspect ratio (affects §6.2). Check on the first fixture.

## 2026-11-27: Free tier only for fixtures until billing works (§4, §11)
Google Cloud billing sign-up is blocked by Google's fraud check, so the key is free tier. Image models have no free tier, so edits are a stand-in until billing works. Free-tier content is used by Google to improve its products, so ONLY our own fixture photos go to Gemini. Real WhatsApp users stay on the Stage 1 echo until the project is on paid billing.

## 2026-11-27: Close-up photos of the damage are accepted (§4, §9)
First live run: sharp close-ups of a dented door and a scuffed bumper came back view="partial", usable=true, and the old rule refused every partial view. Users photograph the damage itself, so refusing close-ups would refuse the main use case. Now only usable=false or view="unclear" gets the "too blurry or dark" reply. Prompt says a close-up of the damaged area is usable.

## 2026-11-27: SSIM at 256px grayscale, placeholder SIMILARITY_MIN=0.75 (§6.2)
SSIM (scikit-image) rather than a perceptual hash: it scores structure locally, so a repaired patch costs little while a shifted frame costs a lot. Synthetic edits on 6 fixtures (dent, scratches, muddy_car, damaged_headlight, all_mix, crushed):
- Local changes: re-encode q70 >= 0.995, grey patch over 4% of the frame 0.96-0.99, blurred centre 16% 0.91-0.97, half size 0.97-1.00
- Framing changes: 8% shift 0.10-0.45, 10% zoom 0.10-0.39, mirror 0.11-0.31, different car 0.07
0.75 sits in the gap. Placeholder only: real edits also shift colour and sharpness, so retune on real edit outputs once billing works (WORKFLOWS.md Stage 2).
Rejected: perceptual hash (coarse 64-bit, a few bits per change, hard to tune), pixel MSE (punishes global colour shifts that are not identity changes).

## 2026-11-27: Judge returns fields only, we compute pass; wheels nullable (§6.1)
- No `pass` field in the judge schema: a model could say pass=true next to same_colour=false. Pass is computed from the fields (`judge_failures`).
- same_wheels is nullable like same_plate: close-ups (now accepted, see above) often show no wheel, and forcing true/false invites a guess.
- verify() runs similarity (§6.2) first: free, and a framing fail makes the judge call wasted money.
- Invalid judge JSON is a verification fail (retry path), but timeouts and cap errors propagate to the worker as errors.

## 2026-11-27: Pad off-ratio photos for the edit, crop the padding back off (§5, §6.2)
The edit model only outputs 8 ratios (API.md). 9 of 10 fixtures are within 2% of one; car_night (974x1600) is 7.6% off 9:16, so its edit would always fail §6.2. Photos more than 2% off are padded with plain grey to the nearest ratio, the prompt says the border is padding, and the border is cropped off the result.
Rejected: cropping the photo to the ratio (cuts off part of the user's car, maybe the damage), skipping the ratio request (model picks its own, unverified).
Also: the gateway method is `edit_photo`, not `edit_image`, so the §8.4 boundary test can keep flagging the SDK's raw `models.edit_image()`.

## 2026-11-27: Pipeline behind PIPELINE_ENABLED, default off (§2, §11)
The full preview job is built and unit-tested, but real users stay on the Stage 1 echo until the Gemini key is on paid billing (free-tier content may be used by Google). Flip PIPELINE_ENABLED=true only on a paid key.
The caption's fix list comes from the inspection (what we asked to fix), not the judge's issues_fixed, which claimed a fix on an unchanged photo in the live check.
Rate-limit reply added to the §9 table (it had none). Rate limit counts jobs that pass the lock, before download; refused jobs aren't counted.

## 2026-11-27: First paid edit run, prompt v2 says "no plate: don't add one" (§5, §6)
Billing works. scripts/edit_fixtures.py on dent, scratches, muddy_car (gemini-3.1-flash-lite-image):
- v1: dent PASS (ssim 0.941), scratches PASS (0.895), muddy_car failed twice: the model invented a front plate reading "DEFENDER" on a car with no visible plate. The judge caught it both times (same_plate, new_artifacts), so the honest refusal would have been sent.
- v2 (prompt adds "no number plate visible: do not add one, and add no text anywhere" when plate_visible=false; retry hint covers added plates): 3/3 PASS on the first try. ssim dent 0.946, scratches 0.894, muddy_car 0.851. 18-35s per edit.
- Ratio honoured: outputs 1200x896, 1264x848, 896x1200 for 4:3, 3:2, 3:4 inputs (all within 0.6%).
- Manual check: all three are the same car, damage fixed, background intact. muddy_car came out dark grey vs inspected "black"; plausible under the mud, judge passed it. Watch colour on heavily dirty cars.
- SSIM of real edits 0.78-0.95 vs >= 0.995 for a re-encoded original, so a "nothing repaired" upper bound is workable. SIMILARITY_MIN stays 0.75 until the quality gate's 2 runs x more fixtures.

## 2026-11-27: Quality gate, verifier calibration, judge model gemini-3.8-flash (§5, §6)
Gate runs (2 per fixable fixture, manual same-car check: colour, wheels, plate, angle, background, damage fixed, looks real):
- gate1/2 (edit v2, judge v1 on 3.5-flash-lite): 3/6 same car. 3 bad outputs (rear door redrawn into a wheel arch with an invented wheel x2, red light added to the roof) ALL passed verification. Gate failed, verifier leaked.
- gate3/4 (edit v3 adds body-shape, frame and lights to the preserve list): fewer redrawn cars, but the judge then blocked good dent repairs as "shape changed".
- gate5/6 (judge on gemini-3.8-flash): 5/6 verified; manual review found 1 leak (dent not repaired + invented wheel, judge noted "not repaired" but passed it).
Verifier fixes, measured on fixtures/calibration (real edits with manual labels, 3 judge runs each):
- Judge v1 on 3.5-flash-lite: 5 of 6 bad checks leaked.
- Judge v2 (lists `differences` first, adds same_shape): 0 leaks on the first 6, but small wording changes swung it to 2 leaks / 6 false blocks. The lite model is the limit.
- gemini-3.5-flash: good, but not on the pricing page, so not used.
- gemini-3.8-flash: 0 leaks. Price $0.75 in / $3.75 out per 1M through 2026-12-31, then $1.50 / $7.50. ~$0.01-0.015 per judge call, up to 2 per photo.
- Edge check (§6.2, deterministic): every redrawn-car output dropped a border strip to 0.68-0.76 SSIM; good edits kept all strips >= 0.87. EDGE_SIMILARITY_MIN=0.82. Risk: damage right at the frame edge could fail a good repair; fails safe (retry, then honest refusal).
- `repairs_done` field: catches "nothing visibly repaired" that the judge noticed but the old pass rule ignored.
- SIMILARITY_MAX=0.98 (nothing repaired): real edits 0.81-0.96, re-saved original >= 0.995.
- SIMILARITY_MIN stays 0.75: good real edits 0.81-0.96 (heavy mud cleaning lowest), synthetic framing changes <= 0.45.
Final calibration: 0 of 30 checks leaked. Strict blocks: a tiny leftover scratch mark (repairs_done) and a smudged watermark; both cost a retry, never a wrong preview.
Caching for repeated photos: deferred (user decision). Exact-hash only if built; perceptual matching rejected (could serve another photo's preview).

## 2026-11-27: New fixtures clean_car and faded_headlights (§4, §5, §9)
- Inspection: clean_car -> no_damage (no edit call), faded_headlights -> fixable (yellowed headlight). All 12 fixtures give the expected verdict.
- faded_headlights, 2 runs: both verified on the first try (ssim 0.878, 0.829). Haze removed, paint/frame/background intact. Lamp internals are necessarily invented (hidden by the haze); one run added a faint person reflection inside the lens (borderline, reads as a natural reflection).
- Manually reviewed first attempts on the final prompt (edit v3): 8 of 9 same car (the 9th, an invented wheel, is now caught by the edge check). Every preview the current verifier would send was manually good. Gate passes (>= 7/10).

## 2026-11-27: Flat tyres are fixable (§4, §5, §6.1)
Live test: a photo of a car with a punctured tyre was rejected as too_severe ("major damage, see a body shop"), because anything outside the fix list counted as severe. Wrong for a flat tyre, which used-car listings see often and which is a quick fix. User decision: fix it in the preview.
- Fix list adds "flat tyre (deflated or punctured, still on the rim)". A torn, shredded or off-rim tyre and a bent wheel stay too_severe.
- Judge: an inflated tyre (and the car sitting level again) is the allowed repair when on the fix list; the rim must be identical.
- All 12 fixtures still give the same verdicts. No flat-tyre fixture yet: needed to check the edit and the judge on it.
Also: the SDK's own http logger (httpx2) and google_genai INFO lines are now silenced like httpx (§11).

## 2026-11-28: "Clear photo bar too high" was really the refusal copy (§4, §6.3, §9)
User reported the quality bar felt too high on web photos. Findings:
- The §4 usable check never fired live: all 8 live inspections were fixable (plus 1 flat tyre, before tyres were fixable).
- 3 of 7 live photos ended in the §6.3 refusal, whose copy said "Try a clearer, well-lit photo", so it read as a photo-quality bar. Causes were §6.2 framing fails (ssim 0.70-0.73 below min, others edge), i.e. the edit model reframing/redrawing.
- Low quality is not the cause: 400px / JPEG q35 copies scored like the originals (0.83-0.90). Odd aspect ratios (padding path, first live run) passed at 0.885-0.890.
- Web photos hit a model refusal: IMAGE_RECITATION (no image) on the watermarked forum dent photo. Own photos won't.
Changes: refusal copy no longer blames the photo; new NO_EDIT reply when every attempt returned no image (mentions web photos); the attempt log now records which §6.2 check failed and the edge score. SIMILARITY_MIN not lowered: no evidence yet that the live fails were good edits. Revisit with the new log lines.

## 2026-11-28: Deploy config (Stage 4)
- render.yaml: free plan, Singapore (closest to India), Python 3.12.10, no --reload, healthCheckPath /health, autoDeploy off (deploys are deliberate). Secrets `sync: false` (entered in the dashboard), model IDs and caps as plain config.
- Dockerfile for the HF Space backup: python:3.12.10-slim, non-root uid 1000, port 7860, only app/ + requirements in the image (.dockerignore keeps .env, out/, fixtures out).
- Memory: ~108 MB after start, ~120 MB after a full prepare + SSIM + compose on the 10 MB fixture. Fits Render free (512 MB).
- Gallery not built yet: fixture photos are from the web (rights unclear, dent has a forum watermark). Needs own photos or explicit OK before going public.

## 2026-11-28: Debug aids for live refusals (§6, §11)
- The attempt log now includes the judge's reasons on a failed check (new_artifacts, else differences), one line, max 300 chars. Model text can quote a number plate, so any word with 3+ digits is masked (`app/textsafe.py`).
- DEBUG_SAVE_FAILED (default false): on a §6.3 refusal, saves the prepared original (metadata already stripped), each attempt and a summary to out/failed/ (gitignored). No phone number or message ID in names or JSON. Folders older than 7 days are deleted on each save. A warning is logged at startup while on. Testing only, while the developer is the only user: never on a deployed instance, and off while HR tests.
Why: live refusals could not be explained (outputs weren't kept, the log said only "framing"). Retuning thresholds needs evidence that good edits are being blocked.

## 2026-11-28: Refusal names the reason (§6.3)
First photo through Render: inspected fixable, both edits failed §6.2 (ssim 0.743 / edge 0.657, then edge 0.709), refusal in 12.7s. All credentials and models on Render confirmed working. User found the refusal vague: one fixed sentence for every failure. Now the main failure key of the last attempt maps to a plain reason ("the AI kept changing the framing of your photo", "changed or added a number plate", "didn't fully repair the damage"), with a framing-specific tip. Generic copy stays as the fallback.
Open: real photos fail on framing far more often than fixtures (4 of the last 5 refusals). Could be the model reframing real photos, or the edge/min bounds being too strict for them. Needs a refused photo reviewed by eye (run it locally with DEBUG_SAVE_FAILED) before touching thresholds.

## 2026-11-28: Severity is not structure; window contents a known judge limit (§4, §6.1)
Live photo (fixtures/cars/scratish_dent.jpeg, black sedan, sideswipe: heavy scratches + a long creased dent across the doors, panels intact) was too_severe 4/4: the model read "severe dent" as "structural". Prompt now says scratches, scraped paint and dents on a panel still in place and in shape are cosmetic at any severity; structural means crushed/folded, torn, missing or misaligned panels, or the broken items already listed. All 13 fixtures right on 2 runs (crushed, all_mix, damaged_headlight still too_severe; scratish_dent fixable).
Edits on it: 2/2 verified, repairs look real. One of them erased a green "PIZZA" item visible through the rear window; the judge passed it on every run even with windows added to its checklist. Accepted as a known limit (the car itself is unchanged): labelled `known_limit` in fixtures/calibration and reported separately by scripts/calibrate_verifier.py. Calibration: 0 leaks on car identity, 1 known-limit pass.

## 2026-11-28: Partial repairs on a second panel: better edits, known verifier limit (§4, §5, §6.1)
Live: sideswipe photo, preview sent with the rear door repaired but the front door still scratched; the judge passed it.
Shipped:
- Inspection lists damage per panel ("rear door" and "front door" as separate issues, not one).
- Edit prompt: every fix-list item must be fully repaired, including panels near the frame edge.
- Judge answers per numbered fix item (`repairs: [{item, damage_still_visible}]`); a missing answer counts as not repaired.
- Edit run on all 5 fixable fixtures after the change: 5/5 verified and manually good, the sideswipe photo with both doors repaired.
Tried and rejected for catching light leftover scratches on a secondary panel (calibration items scratish_dent_sd1, _sd4, labelled fail):
- Blanket "every panel repaired?" wording: still missed them, blocked more good edits.
- Per-item answers: about neutral, still missed sd4 2/2. Kept for structure.
- Re-inspecting the edited photo with the inspection model: found nothing on the bad ones, flagged good ones.
- gemini-3.1-pro-preview as judge: 404 on the v1 API for this key.
Known limit: a lightly half-repaired secondary panel can still be sent. Never a changed car. Next idea if it matters: inspection returns a box per damage, and a deterministic check measures how much each box changed.

## 2026-11-28: Follow-ups: Try again and Just the after photo (§2, §7, §11)
User asked about conversation: "try again" and getting just the refined image. Decided with the user: the side-by-side stays the default; the single after photo only on request.
- Preview = one interactive message (image header, caption, buttons Try again / Just the after photo). Refusal = text with Try again. Fallback to plain image/text if Meta rejects buttons.
- Typed "again", "after", "hi/help" handled by keyword (no model call). Other text keeps the "send me a photo" reply: no open-ended editing ("make it red" would break the same-car promise).
- Last prepared photo + inspection + verified edit kept per user in memory for 15 min, never on disk. A new photo replaces it. Stop verdicts (not a car, too severe...) are not kept.
- Try again: edit + verify on the kept photo, no new inspection (saves a vision call), through the same lock, rate limit (counts as a job) and kill switch. Still max 2 edits per run.
- Just the after photo: no paid calls; full edit resolution with an "AI preview" label in the corner plus the disclaimer, so a standalone image can't pass as a photo of a repaired car.

## 2026-11-28: Edge check compares structure, not texture: 2px blur, threshold 0.84 (§6.2)
Live: a dusty SUV (fixtures/cars/dirty.jpeg) was refused twice on the edge check (0.675). Reviewed by eye: a good edit, same car, framing and background. Cause: the edit model re-draws fine texture at the frame edges (cobblestones, leaves) even when nothing changes; the unblurred bottom strip scored 0.71, below the invented-wheel failures.
Measured on 18 labelled edits: with a 2px Gaussian blur at 256px the invented-wheel failures score 0.74-0.82 and every good edit 0.86+ (dusty SUV 0.89-0.91). Raw scores had no clean gap. EDGE_SIMILARITY_MIN 0.82 -> 0.84 on blurred strips. Calibration: all 3 edge failures still caught, both dusty-SUV edits pass.
The per-item repair check caught a real half-repair on this photo (wheels left dirty); the retry cleaned them.
scratish_dent_sd1/sd4 (half-repaired second door) tagged known_limit, matching the decision above.

## 2026-11-28: Cleaning is one repair; refusals in the judge's words (§6.1, §6.3)
Live: a dusty SUV was refused because the judge listed "cleaned side windows and windshield not specified in fix list" (inspection listed mud per body panel, not glass); another dirty car was refused for "debris and leaves removed from roof". Your Try again then passed. Judge rule added: if dirt/mud/dust is on the fix list, removing dirt anywhere on the car (glass, roof, trim, wheels) and loose leaves or debris is part of the repair; removing or adding a PART (antenna, mirror, roof rail, badge, wiper) is always an artifact. Calibration 2 runs x 18: 0 leaks (removed side steps and the red emblem still caught). Dusty photo end to end x2: both verified, both manually good.
User asked for a dynamic refusal instead of fixed sentences. The refusal now uses the last attempt's own reasons: the judge's new_artifacts ("removed roof antenna, added passenger side mirror", max 2) or the fix-list items it saw still damaged ("didn't fully repair the dirt on the front wheel, left side"). Model text is cleaned (one line, no em dashes, 70 chars per item), plate-like words masked, judge jargon ("without authorization", "not specified in fix list") stripped. Fixed reasons and the generic copy remain as fallbacks. No extra model call.
