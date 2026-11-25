---
paths:
  - "app/whatsapp/**"
  - "app/main.py"
---
# WhatsApp code rules
- Read the raw body for the signature check before parsing JSON (§3.2). Use `hmac.compare_digest`.
- Return 200 fast. No model calls, no media downloads inside the request handler.
- Dedupe on message ID before scheduling any job (§8.1).
- Ignore status events and anything that isn't an inbound user message (§3.5).
- Media URLs expire within minutes: fetch the bytes right after resolving the ID (§3.3).
- Send images by uploaded media ID, not by public URL.
- Graph API version and phone_number_id come from config.
- Never log the token, media URLs or full phone numbers (mask to last 4 digits).
- See docs/API.md for payload shapes.
