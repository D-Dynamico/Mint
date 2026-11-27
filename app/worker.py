"""Background job per inbound message (§2 steps 5 to 14).

Runs after the webhook has already returned 200. Never raises: every
failure ends in a reply to the user.

PIPELINE_ENABLED=false (default): photos are echoed (Stage 1), no model
calls. True: the full preview pipeline:
lock -> rate limit -> "working" -> download -> prepare -> inspect (§4) ->
decide (§9) -> edit (§5) -> verify (§6) -> one stricter retry (§6.3) ->
compose (§7) -> send. Max 2 edit calls per photo. Lock released in `finally`.
"""

import logging
import time

from app import guards, replies
from app.config import Settings
from app.guards import CapReached
from app.pipeline import compose as composer
from app.pipeline.edit import edit
from app.pipeline.gemini import Gemini
from app.pipeline.images import UnreadableImage, prepare
from app.pipeline.inspect import decide, inspect
from app.pipeline.verify import verify
from app.redact import mask_phone
from app.whatsapp.client import MediaTooLarge, WhatsAppClient
from app.whatsapp.events import InboundMessage

log = logging.getLogger("mint.worker")

# §9 reply copy lives in app/replies.py.
REPLY_NOT_IMAGE = replies.NOT_IMAGE
REPLY_UNREADABLE = replies.UNREADABLE
REPLY_ERROR = replies.ERROR
ECHO_CAPTION = replies.ECHO_CAPTION

SUPPORTED_MIME = {"image/jpeg", "image/png"}
MAX_EDIT_ATTEMPTS = 2  # first try + one retry (§6.3, §8.4)


async def handle_message(
    msg: InboundMessage, settings: Settings, client: WhatsAppClient | None = None, gemini: Gemini | None = None
) -> None:
    """Never raises: every failure ends in a reply to the user (§2 step 13)."""
    owns_client = client is None
    client = client or WhatsAppClient(settings)
    who = mask_phone(msg.wa_id)
    try:
        if not msg.is_photo:
            await client.send_text(msg.wa_id, REPLY_NOT_IMAGE)
            log.info("non-image (%s) from %s: sent prompt", msg.type, who)
            return
        if not settings.pipeline_enabled:
            await _echo(msg, client)
            log.info("echo sent to %s", who)
            return
        await _preview(msg, settings, client, gemini)
    except (MediaTooLarge, UnreadableImage):
        await _safe_reply(client, msg.wa_id, REPLY_UNREADABLE)
        log.info("unreadable or too large photo from %s", who)
    except CapReached as e:  # also GenerationPaused (kill switch)
        await _safe_reply(client, msg.wa_id, replies.PAUSED)
        log.warning("paid call refused for %s: %s", who, e)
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


async def _preview(msg: InboundMessage, settings: Settings, client: WhatsAppClient, gemini: Gemini | None) -> None:
    who = mask_phone(msg.wa_id)
    if not guards.user_lock.acquire(msg.wa_id):  # §8.2
        if guards.user_lock.first_busy_notice(msg.wa_id):
            await client.send_text(msg.wa_id, replies.ONE_AT_A_TIME)
        log.info("busy: dropped extra photo from %s", who)
        return
    try:
        if not guards.rate_limit.allow(msg.wa_id, settings.user_jobs_per_hour):  # §8.3
            await client.send_text(msg.wa_id, replies.RATE_LIMITED)
            log.info("rate limited %s", who)
            return
        if not settings.generation_enabled:  # §8.4 kill switch: say so before "working"
            await client.send_text(msg.wa_id, replies.PAUSED)
            return
        await client.send_text(msg.wa_id, replies.WORKING)
        await _run_pipeline(msg, settings, client, gemini or Gemini(settings))
    finally:
        guards.user_lock.release(msg.wa_id)  # §8.2: always, even on error


async def _run_pipeline(msg: InboundMessage, settings: Settings, client: WhatsAppClient, gemini: Gemini) -> None:
    who = mask_phone(msg.wa_id)
    t0 = time.monotonic()
    data, mime = await client.fetch_media(msg.media_id)  # §3.3: right away
    if mime not in SUPPORTED_MIME:
        await client.send_text(msg.wa_id, REPLY_UNREADABLE)
        return
    photo, _ = prepare(data)

    inspection = await inspect(photo, "image/jpeg", gemini)
    verdict = decide(inspection)
    log.info("inspect %s: %s (%.1fs)", who, verdict.code, time.monotonic() - t0)
    if not verdict.proceed:
        await client.send_text(msg.wa_id, verdict.reply)
        return

    hints: list[str] | None = None
    for attempt in range(1, MAX_EDIT_ATTEMPTS + 1):
        out = await edit(photo, inspection, gemini, hints)
        if out is None:  # §9: no image counts as a failed attempt
            log.info("edit %d for %s: no image", attempt, who)
            continue
        result = await verify(photo, out[0], out[1], inspection, gemini, settings)
        log.info(
            "edit %d for %s: %s ssim=%s failed=%s",
            attempt, who, "pass" if result.passed else "fail",
            f"{result.similarity.score:.3f}" if result.similarity.score is not None else "-",
            ",".join(result.failed) or "-",
        )  # fmt: skip
        if result.passed:
            image = composer.compose(photo, out[0])
            media_id = await client.upload_media(image, "image/jpeg")
            await client.send_image(msg.wa_id, media_id, composer.caption(inspection))
            log.info("preview sent to %s after %d edit(s) in %.1fs", who, attempt, time.monotonic() - t0)
            return
        hints = result.retry_hints

    await client.send_text(msg.wa_id, replies.NOT_CONFIDENT)  # §6.3: never send a failed output
    log.info("no confident preview for %s in %.1fs", who, time.monotonic() - t0)


async def _safe_reply(client: WhatsAppClient, to: str, text: str) -> None:
    try:
        await client.send_text(to, text)
    except Exception as e:  # noqa: BLE001
        log.error("could not send error reply to %s: %s", mask_phone(to), e)
