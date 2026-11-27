# Architecture

## Layout
```
app/
  main.py           FastAPI app: GET/POST /webhook, GET /health
  config.py         env settings (pydantic-settings), model IDs, caps
  worker.py         background job: orchestrates §4 to §7, retry, edge cases
  guards.py         dedupe, per-user lock, rate limit, spend cap (§8)
  whatsapp/
    client.py       fetch_media, upload_media, send_text, send_image (§3.3, §3.4)
    signature.py    HMAC check (§3.2)
  pipeline/
    gemini.py       the ONLY module that imports the Gemini SDK; calls guards.charge before every model call (§8.4)
    inspect.py      Gemini vision: car? usable? issues? severity? (§4)
    edit.py         image edit call + prompt builder (§5)
    verify.py       AI judge + similarity score (§6)
    compose.py      side-by-side before/after with Pillow (§7)
tests/
fixtures/cars/      fixed damaged-car photos + edge-case photos
fixtures/calibration/  real edits with manual labels, for verifier calibration
```
Keep `whatsapp/client.py` behind a small interface (`fetch_media`, `send_text`, `send_image`) so a Twilio adapter can drop in if the Meta route breaks. Don't build the adapter unless needed.

## §2 Message flow
1. Meta POSTs to `/webhook`. Check signature (§3.2). Bad signature: 403.
2. Skip anything that isn't an inbound user message (status updates etc, §3.5). Return 200.
3. Dedupe on `message.id` (§8.1). Seen before: return 200, do nothing.
4. Schedule background job, return 200 immediately. Target under 1s.
5. Job: non-image message gets a short "send me a photo of your car" reply. An image sent as a document counts as an image (§9).
6. Job: image message. Try per-user lock (§8.2). Busy: send "one photo at a time, working on your first one" once per burst, then drop the photo.
7. Check rate limit and spend cap (§8.3, §8.4). Over: polite reply, stop.
8. Send "Got it, working on your preview (~30 sec)".
9. Download media right away, the URL expires within minutes (§3.3).
10. Inspect (§4). Not a car / blurry / interior / too severe: reply with the reason, stop.
11. Edit (§5), verify (§6). Fail: one retry with a stricter prompt (§6.3). Fail again: honest "couldn't make a reliable preview" reply.
12. Compose before/after (§7), upload, send with caption: fixes list + AI-preview disclaimer.
13. Any exception (download, Gemini error, timeout) gets the "something went wrong" reply from §9, never silence.
14. Release lock in `finally`. Log timings, verification scores and call count (no full phone numbers).
15. Follow-ups (pipeline on). The preview is one interactive message: image header, caption, buttons "Try again" and "Just the after photo". A refusal has "Try again". Typed "again", "after", "hi/help" work too, without model calls. The last prepared photo, its inspection and verified edit are kept per user in memory for 15 minutes (`app/recent.py`). Try again reruns edit + verify on the kept photo (no new inspection) through the same lock, rate limit and kill switch. Just the after photo sends the kept edit alone with an "AI preview" label; no paid calls. Any other text gets the "send me a photo" reply: no open-ended editing.

## §7 Composition and copy
- One side-by-side image (reads better in chat than two messages). Labels "Before" / "After", small "AI preview" footer.
- Resize so the long side is at most 2048px, JPEG quality ~85, keep under WhatsApp's 5 MB image limit.
- Caption under 1024 chars: what was fixed as a short list, then "This is an AI preview, not a guaranteed repair result."

## §8 Guards
All state is in memory (single instance, see DECISIONS.md). A restart resets it, which is acceptable.
- §8.1 Dedupe: dict of message_id to timestamp, drop entries older than 24h. Checked before scheduling the job.
- §8.2 Per-user lock: set of wa_ids with a job running. Always released in `finally`.
- §8.3 Rate limit: max `USER_JOBS_PER_HOUR` (default 5) photo jobs per user per hour.
- §8.4 Spend cap:
  - Counter of paid calls per UTC day. Edit calls count toward `DAILY_EDIT_CAP` (default 60), vision calls toward `DAILY_VISION_CAP` (default 300).
  - Every paid call goes through `guards.charge(kind)`, which raises `CapReached` before the call, not after. A refused call isn't counted; an allowed call is counted even if the model call then fails (it may still be billed).
  - The kill switch raises `GenerationPaused`, a subclass of `CapReached`, so one `except CapReached` gives the §9 "paused" reply for both.
  - `tests/test_paid_call_boundary.py` fails if the Gemini SDK is imported, or a model method called, anywhere but `app/pipeline/gemini.py`, or if that module has fewer `charge(` calls than model calls.
  - Max edit calls per photo is 2 (first try + one retry), enforced in `worker.py` and asserted in tests.
  - `GENERATION_ENABLED=false` env var is a kill switch: bot replies "previews are paused" and makes no paid calls.
  - A Gemini billing alert is a backstop only. Google Cloud budgets alert by default, they don't stop charges, so the in-code cap is the real limit.

## §11 Config
Env vars, see `.env.example`. Settings loaded once in `config.py`. Model IDs, Graph API version, caps and thresholds are all config.
