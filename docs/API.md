# API

## Our endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | `/webhook` | Meta verification handshake (§3.1) |
| POST | `/webhook` | Inbound messages and statuses |
| GET | `/health` | Keep-alive target for UptimeRobot / cron-job.org. Returns `{"ok": true}`, makes no external calls |

## §3.1 Verification (GET /webhook)
Meta sends `hub.mode=subscribe`, `hub.verify_token`, `hub.challenge`. If the token matches `WA_VERIFY_TOKEN`, return the challenge as plain text with 200. Otherwise 403.

## §3.2 Signature check
Header `X-Hub-Signature-256: sha256=<hex>`. Compute HMAC-SHA256 of the **raw request body bytes** with `WA_APP_SECRET`, compare with `hmac.compare_digest`. Read the raw body before parsing JSON. Mismatch: 403.

## §3.3 Media
Incoming image comes as a media ID, not a file: `messages[0].image.id` for a normal photo, or `messages[0].document.id` when the user sends it "as a file" (check `document.mime_type` is image/jpeg or image/png, §9).
1. `GET https://graph.facebook.com/{ver}/{media_id}` with `Authorization: Bearer {token}` returns `url`, `mime_type`.
2. `GET {url}` with the same Bearer header returns the bytes. The URL expires within minutes, so fetch right after step 1.

Outgoing image:
1. `POST /{ver}/{phone_number_id}/media`, multipart: `file`, `type=image/jpeg`, `messaging_product=whatsapp`. Returns `id`.
2. Send by that ID (§3.4).

## §3.4 Sending
`POST /{ver}/{phone_number_id}/messages`
- Text: `{"messaging_product":"whatsapp","to":wa_id,"type":"text","text":{"body":...}}`
- Image: `{"messaging_product":"whatsapp","to":wa_id,"type":"image","image":{"id":media_id,"caption":...}}`

Free-form replies are only allowed within 24h of the user's last message. Every reply here is user-initiated, so that's fine.

## §3.5 Events to ignore
- `entry[].changes[].value.statuses` (sent/delivered/read): return 200, do nothing.
- Messages with no `messages` key, or from our own number.
- Several photos sent together arrive as separate events, one per photo. Handled by the per-user lock (§8.2).

Meta may deliver the same event more than once even when we reply fast. Dedupe (§8.1) is required, not optional.

## Gemini (vision + image edit)
- Vision (§4, §6.1): request JSON output against a fixed schema, validate with pydantic. Invalid JSON counts as a failed check, never a pass.
- Image edit (§5): model ID from `IMAGE_MODEL`. Check the current model name and per-image price in the Gemini docs before use.
- Edit output ratio: `ImageConfig.aspect_ratio` accepts only "1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "21:9" (google-genai 3.6.1). We request the nearest; photos more than 2% off are padded to it and the padding is cropped off the result (`app/pipeline/edit.py`). Unverified until billing: whether the model honours the requested ratio exactly.

## Interactive messages (§2 follow-ups)
- Send: `type: interactive`, `interactive.type: button`, optional `header: {type: image, image: {id}}`, `body.text` (max 1024), `action.buttons`: 1 to 3 `{type: reply, reply: {id, title}}`, title max 20 chars. If Meta rejects it, the worker resends as a plain image or text.
- Receive: a tap arrives as an inbound message `type: interactive`, `interactive.button_reply.id` (our ids: `retry`, `after_only`). Free-form replies are allowed: the user wrote within the last 24h.

## Test setup facts
- Meta test number: in development mode the bot can only message numbers added as test recipients (a small fixed number of them). Each recipient confirms with a code from Meta.
- Temporary access token expires in 24h. Use a permanent system-user token.
- Twilio sandbox fallback: testers send "join <code>". Sessions expire after about 72h, then testers re-join.
