# Preservation rules (domain rules)

The core product rule: fix damage, preserve identity. When in doubt, refuse honestly rather than fabricate.

## What to fix
Scratches, swirl marks, dents (any size, as long as the panel is still in place and in shape: severity is not structure), scuffed or cracked bumper paint, dirt and mud, water spots, faded or yellowed headlights, oxidised paint, dull trim, dirty wheels (clean, never replace), flat or deflated tyres still on the rim (inflate, same tyre and rim).

## What must never change
- Make, model, trim, body style
- Paint colour and finish (gloss/matte/metallic), exact shade
- Wheels: design, size, colour
- Badges, logos, number plate (text and position)
- Camera angle, framing, crop
- Background, surroundings, lighting direction, time of day
- Aftermarket parts present in the original (spoilers, roof racks, stickers)

## §4 Inspection output (JSON schema)
```
is_car: bool
view: "exterior" | "interior" | "partial" | "unclear"
usable: bool           # sharp and lit enough to see the damage; a close-up of the damaged area counts
issues: [ {type, location, severity: "minor"|"moderate"|"severe"} ]
too_severe: bool       # structural/crash damage, torn or missing panels, loose bumper, broken lights or glass, torn/shredded/off-rim tyre, bent wheel, airbags, burnt, crushed. ANY damage outside the fix list counts
reason: str            # one line, user-facing if we stop
car_identity: {make_guess, colour, body_style, plate_visible: bool}
```
`car_identity` is reused by verification (§6.1).

## §5 Edit prompt
Built from the inspection. Always two parts:
1. Fix list: name each detected issue and its location.
2. Preserve list: the full "must never change" list above, plus the detected colour and body style.
End with: "Change nothing that is not on the fix list. Output the same photo with only these repairs."
Stricter retry prompt (§6.3) adds the specific check that failed (e.g. "the wheels changed, keep the original wheels exactly").

## §6.1 AI judge
Gemini vision gets before + after, returns JSON:
```
differences: [str],   # listed first: makes the judge look before it answers
same_make_model: bool, same_shape: bool, same_colour: bool, same_wheels: bool | null,
same_plate: bool | null, same_angle: bool, same_background: bool,
issues_fixed: [str], repairs_done: bool, new_artifacts: [str]
```
Pass only if every identity field is true (or null where not visible), `repairs_done` is true and `new_artifacts` is empty. Judge model: `JUDGE_MODEL` (calibrated choice in DECISIONS.md). We compute pass from the fields; the model is not asked for an overall verdict. Similarity (§6.2) runs first and a fail there skips the judge call. Each failed field maps to a hint for the §6.3 stricter prompt.

## §6.2 Deterministic check
The judge is a Gemini model grading an image made by a Gemini model, so it may go easy on its own output. This check matters most. Add a check that isn't an AI:
- Size mismatch: the edit model may return a different resolution. If the aspect ratio differs from the original by more than 2%, fail (framing or crop changed). Otherwise resize the output to the original's dimensions before comparing. Never compare images of different sizes.
- Downscale both to 256px grayscale, compute SSIM (scikit-image) or a perceptual hash distance.
- Refurbishment changes surfaces a bit. A changed angle, crop or background changes the structure a lot. Fail below `SIMILARITY_MIN`.
- Fail at or above `SIMILARITY_MAX`: the edit repaired nothing.
- Edge check: SSIM of each 12% border strip. Any strip below `EDGE_SIMILARITY_MIN` fails: the model reframed or invented something at the frame edge (seen: a wheel the original didn't show).
- Tune `SIMILARITY_MIN` on the fixtures: log scores for good and bad outputs, pick a threshold between them, record it in DECISIONS.md.
Overall pass = judge pass AND similarity pass.

## §6.3 Retry
At most one retry, with the stricter prompt. Second failure: send the refusal naming the main reason from the last attempt, in the judge's own words when it gave some (`replies.not_confident`: its new_artifacts, or the fix items still damaged), e.g. "I couldn't make a preview I trust, so I didn't send one: the AI kept changing the framing of your photo. A photo taken straight on, with the damaged area well inside the frame, usually works better." Generic fallback: "I couldn't make a preview I'm confident keeps your car exactly as it is, so I didn't send one. You can try again, or send another photo of the damage." If every attempt returned no image, send the §9 "model wouldn't edit" reply instead. Never send a failed output.

## §9 Edge cases (reply copy, keep short)
| Case | Reply |
|---|---|
| Not a car | "That doesn't look like a car. Send a photo of the outside of your car." |
| Blurry / dark / damage cut off or unclear (close-ups of the damage are fine) | "The photo is too blurry or dark for a reliable preview. Try one in good light where the damage is clearly visible." |
| Interior shot | "I can only preview exterior repairs right now. Send a photo of the outside of the car." |
| Too severe | "This looks like major damage (reason). A realistic preview isn't possible from a photo, a body shop inspection is the right next step." |
| No visible damage | "Your car already looks in good shape, I didn't find anything to fix." No edit call. |
| Several photos at once | Process the first, reply once: "One photo at a time, working on your first one." |
| Non-image message (text, sticker, video, audio, location, non-image document) | "Send me a photo of your car and I'll show you how it could look after refurbishment." |
| Photo sent as a document (`type: document`, `mime_type` image/jpeg or image/png) | Treat exactly like an image message. Not an edge case for the user. |
| Unsupported image format (e.g. HEIC, animated webp) or larger than 10 MB | "I couldn't read that photo. Send it as a normal JPEG or PNG photo." No paid calls. |
| Edit model returns no image (safety block, text-only reply, IMAGE_RECITATION on web photos) | Counts as a failed attempt, follows §6.3 (one retry). If both attempts gave no image: "The image model wouldn't edit this photo. Photos taken from the internet are sometimes blocked, one you took yourself works best." |
| Media download fails, Gemini error or timeout (60s per call) | "Something went wrong on my side, please send the photo again in a minute." Log the error, release the lock. A failed paid call still counts toward the cap. |
| Cap reached / paused | "Previews are paused for now, please try again later." |
| Over the per-user rate limit (§8.3) | "You've sent a lot of photos this hour. Please try again a bit later." No download, no paid calls. |
