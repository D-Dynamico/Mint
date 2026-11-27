"""Background job per inbound message (§2 steps 5+).

Stage 1: echo. A photo comes straight back so the WhatsApp round trip can be
tested. Inspection, edit, verification and composition (§4 to §7) replace the
echo in Stage 2. Runs after the webhook has already returned 200.
"""

import logging

from app.config import Settings
from app.redact import mask_phone
from app.whatsapp.client import MediaTooLarge, WhatsAppClient
from app.whatsapp.events import InboundMessage

log = logging.getLogger("mint.worker")

# §9 reply copy. Short, no em dashes.
REPLY_NOT_IMAGE = "Send me a photo of your car and I'll show you how it could look after refurbishment."
REPLY_UNREADABLE = "I couldn't read that photo. Send it as a normal JPEG or PNG photo."
REPLY_ERROR = "Something went wrong on my side, please send the photo again in a minute."
ECHO_CAPTION = "Test mode: here is your photo back. Refurb previews are coming soon."

SUPPORTED_MIME = {"image/jpeg", "image/png"}


async def handle_message(msg: InboundMessage, settings: Settings, client: WhatsAppClient | None = None) -> None:
    """Never raises: every failure ends in a reply to the user (§2 step 13)."""
    owns_client = client is None
    client = client or WhatsAppClient(settings)
    who = mask_phone(msg.wa_id)
    try:
        if not msg.is_photo:
            await client.send_text(msg.wa_id, REPLY_NOT_IMAGE)
            log.info("non-image (%s) from %s: sent prompt", msg.type, who)
            return
        await _echo(msg, client)
        log.info("echo sent to %s", who)
    except MediaTooLarge:
        await _safe_reply(client, msg.wa_id, REPLY_UNREADABLE)
        log.info("media too large from %s", who)
    except Exception as e:  # noqa: BLE001 - the user must always get a reply
        log.error("job failed for %s: %s", who, e)
        await _safe_reply(client, msg.wa_id, REPLY_ERROR)
    finally:
        if owns_client:
            await client.__aexit__(None, None, None)


async def _echo(msg: InboundMessage, client: WhatsAppClient) -> None:
    """Download right away, the media URL expires within minutes (§3.3)."""
    data, mime = await client.fetch_media(msg.media_id)
    if mime not in SUPPORTED_MIME:
        await client.send_text(msg.wa_id, REPLY_UNREADABLE)
        return
    media_id = await client.upload_media(data, mime)
    await client.send_image(msg.wa_id, media_id, ECHO_CAPTION)


async def _safe_reply(client: WhatsAppClient, to: str, text: str) -> None:
    try:
        await client.send_text(to, text)
    except Exception as e:  # noqa: BLE001
        log.error("could not send error reply to %s: %s", mask_phone(to), e)
