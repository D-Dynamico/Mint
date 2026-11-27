# Test plan

## Fixtures (`fixtures/cars/`)
- 4-5 damaged exterior shots: scratches, dent, dirt, faded headlights, a mix
- Edge cases: non-car, blurry, dark, interior, severe damage (crushed or missing panel), clean car
- `fixtures/webhooks/`: sample payloads for image message, image sent as document, text message, sticker, status update, duplicate event, burst of 3 images
Fixed set. Prompt and threshold tuning always runs on the same photos so results compare.

## Unit tests (no network, all external calls mocked)
| Module | Tests |
|---|---|
| signature | valid passes, tampered body fails, missing header fails |
| main | GET verify ok / wrong token 403; status events ignored; webhook returns 200 before the job runs |
| guards §8.1 | same message_id twice schedules one job; old entries expire |
| guards §8.2 | second photo while locked gets the notice once; lock released after an exception |
| guards §8.3 | 6th job in an hour refused |
| guards §8.4 | `charge` raises at cap before calling the model; kill switch blocks all paid calls; day rollover resets |
| worker | max 2 edit calls per photo; second verify fail sends refusal, never the image; each §9 case gives its reply and makes no edit call |
| worker errors | Gemini exception or timeout sends the "something went wrong" reply and releases the lock; edit returning no image counts as a failed attempt |
| verify | invalid judge JSON counts as fail; similarity below threshold fails even if judge passes; aspect-ratio change over 2% fails; same ratio at a different size is resized, not failed |
| compose | output under 5 MB, long side at most 2048px, caption under 1024 chars, disclaimer present |
| client | media URL fetched with Bearer header; upload then send by ID |

## Live checks (manual, cost money, run sparingly)
- Full pipeline on fixtures, log judge result + similarity score per image
- Real WhatsApp: single photo, burst, text, non-car, interior

## Mutation checks
Break it on purpose, the suite must fail:
- Remove the dedupe check
- Skip signature verification
- Allow a third edit call
- Send the image when verification fails
- Call the model directly instead of through `guards.charge`
- Drop the disclaimer from the caption
- Remove the `finally` lock release (an exception must not leave the user locked out)
- Skip the aspect-ratio check in §6.2
- Skip the `score < minimum` check in §6.2 (every framing change must still fail)
- Ignore `new_artifacts`, or treat invalid judge JSON as a pass, in §6.1
- Let verify() pass on the judge alone, skipping the §6.2 result
- Skip padding or the crop-back in §5 framing (an off-ratio photo must come back in its own framing)
- Re-enable INFO logging for `httpx` (it logs signed media URLs, §11)
- Skip the per-user lock or the rate limit in the worker (§8.2, §8.3)
- Retry without the §6.3 hints (the second prompt must name what failed)
- Skip the §6.2 upper bound or edge check, or ignore `repairs_done` in §6.1
- Log the judge's text without `mask_numbers`, or save failed previews while DEBUG_SAVE_FAILED is off (§11)
- Let Try again bypass the lock / rate limit / kill switch, drop the AI label from the single after photo, or never expire the 15-minute memory (§2 follow-ups)
- `scripts.calibrate_verifier` must report 0 leaks on `fixtures/calibration/` after any judge or threshold change (known-limit items are reported separately)
