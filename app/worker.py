"""Background job per inbound message (§2 steps 5 to 14).

Runs after the webhook has already returned 200. Never raises: every
failure ends in a reply to the user.

PIPELINE_ENABLED=false (default): photos are echoed (Stage 1), no model
calls. True: the full preview pipeline:
lock -> rate limit -> "working" -> download -> prepare -> inspect (§4) ->
decide (§9) -> edit (§5) -> verify (§6) -> one stricter retry (§6.3) ->
compose (§7) -> send. Edit/verify/retry lives in app/pipeline/preview.py
(max 2 edit calls per photo). Lock released in `finally`.

Follow-ups (pipeline on): a preview comes with "Try again" and "Just the
after photo" buttons, a refusal with "Try again". Typed "again", "after",
"help" work too. The last photo per user is kept in memory for 15 minutes
(app/recent.py) so Try again needs no new inspection.
"""

import logging
import time
from collections.abc import Awaitable, Callable

from app import guards, replies
from app.config import Settings
from app.debug_store import save_failed
from app.guards import CapReached
from app.pipeline import compose as composer
from app.pipeline.gemini import Gemini
from app.pipeline.images import UnreadableImage, prepare
from app.pipeline.inspect import Inspection, decide, inspect
from app.pipeline.preview import generate
from app.recent import recent
from app.redact import mask_phone
from app.textsafe import mask_numbers
from app.whatsapp.client import MediaTooLarge, WhatsAppClient, WhatsAppError
from app.whatsapp.events import InboundMessage

log = logging.getLogger("mint.worker")

# §9 reply copy lives in app/replies.py.
REPLY_NOT_IMAGE = replies.NOT_IMAGE
REPLY_UNREADABLE = replies.UNREADABLE
REPLY_ERROR = replies.ERROR
ECHO_CAPTION = replies.ECHO_CAPTION

SUPPORTED_MIME = {"image/jpeg", "image/png"}


async def handle_message(
    msg: InboundMessage, settings: Settings, client: WhatsAppClient | None = None, gemini: Gemini | None = None
) -> None:
    """Never raises: every failure ends in a reply to the user (§2 step 13)."""
    owns_client = client is None
    client = client or WhatsAppClient(settings)
    who = mask_phone(msg.wa_id)
    try:
        if not msg.is_photo:
            await _non_photo(msg, settings, client, gemini)
            return
        if not settings.pipeline_enabled:
            await _echo(msg, client)
            log.info("echo sent to %s", who)
            return
        await _guarded(msg, settings, client, lambda: _run_pipeline(msg, settings, client, gemini or Gemini(settings)))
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


async def _non_photo(msg: InboundMessage, settings: Settings, client: WhatsAppClient, gemini: Gemini | None) -> None:
    """Text, button taps and everything else. Follow-ups only when the pipeline is on."""
    who = mask_phone(msg.wa_id)
    action = replies.intent(msg.text, msg.reply_id) if settings.pipeline_enabled else None
    if action == "help":
        await client.send_text(msg.wa_id, replies.HELP)
    elif action == "after_only":
        await _send_after(msg.wa_id, client)
    elif action == "retry":
        job = recent.get(msg.wa_id)
        if job is None:
            await client.send_text(msg.wa_id, replies.NOTHING_RECENT)
        else:
            g = gemini or Gemini(settings)
            await _guarded(
                msg, settings, client, lambda: _generate_and_reply(msg.wa_id, job.photo, job.inspection, settings, client, g)
            )
    else:
        await client.send_text(msg.wa_id, REPLY_NOT_IMAGE)
    log.info("non-image (%s) from %s: %s", msg.type, who, action or "sent prompt")


async def _send_after(wa_id: str, client: WhatsAppClient) -> None:
    """The verified edit on its own, labelled "AI preview". No paid calls."""
    job = recent.get(wa_id)
    if job is None or job.after is None:
        await client.send_text(wa_id, replies.NO_AFTER if job else replies.NOTHING_RECENT)
        return
    media_id = await client.upload_media(composer.after_only(job.after), "image/jpeg")
    await client.send_image(wa_id, media_id, replies.AFTER_CAPTION)


async def _echo(msg: InboundMessage, client: WhatsAppClient) -> None:
    """Download right away, the media URL expires within minutes (§3.3)."""
    data, mime = await client.fetch_media(msg.media_id)
    if mime not in SUPPORTED_MIME:
        await client.send_text(msg.wa_id, REPLY_UNREADABLE)
        return
    media_id = await client.upload_media(data, mime)
    await client.send_image(msg.wa_id, media_id, ECHO_CAPTION)


async def _guarded(
    msg: InboundMessage, settings: Settings, client: WhatsAppClient, job: Callable[[], Awaitable[None]]
) -> None:
    """Lock, rate limit and kill switch around any paid job: a new photo or a Try again (§8.2-§8.4)."""
    who = mask_phone(msg.wa_id)
    if not guards.user_lock.acquire(msg.wa_id):  # §8.2
        if guards.user_lock.first_busy_notice(msg.wa_id):
            await client.send_text(msg.wa_id, replies.ONE_AT_A_TIME)
        log.info("busy: dropped extra request from %s", who)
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
        await job()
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
    issues = ", ".join(f"{i.type}@{i.location}({i.severity})" for i in inspection.issues) or "-"
    log.info(
        "inspect detail: view=%s usable=%s severe=%s issues=%s reason=%s",
        inspection.view, inspection.usable, inspection.too_severe,
        mask_numbers(issues)[:200], mask_numbers(" ".join(inspection.reason.split()))[:200],
    )  # fmt: skip
    if not verdict.proceed:
        await client.send_text(msg.wa_id, verdict.reply)
        return
    recent.put(msg.wa_id, photo, inspection)  # for Try again (memory only, 15 min)
    await _generate_and_reply(msg.wa_id, photo, inspection, settings, client, gemini)


async def _generate_and_reply(
    wa_id: str, photo: bytes, inspection: Inspection, settings: Settings, client: WhatsAppClient, gemini: Gemini
) -> None:
    """Edit + verify + one retry, then the preview (with buttons) or the honest refusal (§5-§7)."""
    who = mask_phone(wa_id)
    t0 = time.monotonic()
    preview = await generate(photo, inspection, gemini, settings)
    if preview.image is None:
        save_failed(photo, inspection, preview, settings)  # no-op unless DEBUG_SAVE_FAILED
        no_image = all(a.output is None for a in preview.attempts)
        # §6.3: never send a failed output. Say which kind of failure it was.
        text = replies.NO_EDIT if no_image else _refusal(preview, inspection)
        await _with_buttons(client, wa_id, text, [replies.BTN_RETRY])
        log.info("no confident preview for %s in %.1fs", who, time.monotonic() - t0)
        return
    image = composer.compose(photo, preview.image)
    media_id = await client.upload_media(image, "image/jpeg")
    await _with_buttons(client, wa_id, composer.caption(inspection), [replies.BTN_RETRY, replies.BTN_AFTER], media_id)
    recent.set_after(wa_id, preview.image)
    log.info("preview sent to %s after %d edit(s) in %.1fs", who, len(preview.attempts), time.monotonic() - t0)


def _refusal(preview, inspection: Inspection) -> str:
    """§6.3 refusal from the last checked attempt, in the judge's own words where it gave some."""
    last = next((a.verification for a in reversed(preview.attempts) if a.verification), None)
    if last is None:
        return replies.not_confident(())
    j = last.judgement
    artifacts = j.new_artifacts if j else None
    unrepaired = None
    if j:
        still = {r.item for r in j.repairs if r.damage_still_visible}
        unrepaired = [f"{i.type} on the {i.location}" for n, i in enumerate(inspection.issues, 1) if n in still]
    return replies.not_confident(last.failed, artifacts, unrepaired)


async def _with_buttons(
    client: WhatsAppClient, wa_id: str, body: str, buttons: list[tuple[str, str]], image_media_id: str | None = None
) -> None:
    """Send with reply buttons; if WhatsApp rejects the interactive message, send it plain."""
    try:
        await client.send_buttons(wa_id, body, buttons, image_media_id)
    except WhatsAppError as e:
        log.warning("buttons rejected, sending plain: %s", e)
        if image_media_id:
            await client.send_image(wa_id, image_media_id, body)
        else:
            await client.send_text(wa_id, body)


async def _safe_reply(client: WhatsAppClient, to: str, text: str) -> None:
    try:
        await client.send_text(to, text)
    except Exception as e:  # noqa: BLE001
        log.error("could not send error reply to %s: %s", mask_phone(to), e)
