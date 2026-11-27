"""FastAPI app: webhook endpoints and health check (§2, §3.1, §3.2, §3.5, §10).

The handler does no slow work: no model calls, no media downloads. It
dedupes (§8.1), schedules the background job (§2 step 4) and returns 200.
"""

import hmac
import json
import logging
from typing import Annotated

from fastapi import BackgroundTasks, Depends, FastAPI, Query, Request, Response
from fastapi.responses import PlainTextResponse

from app import worker
from app.config import Settings, get_settings
from app.debug_store import warn_if_enabled
from app.guards import dedupe
from app.redact import install_log_redaction, mask_phone
from app.whatsapp.events import extract_messages
from app.whatsapp.signature import verify_signature

log = logging.getLogger("mint")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
install_log_redaction()  # §11: no verify token in access logs
warn_if_enabled(get_settings())  # loud while DEBUG_SAVE_FAILED stores user photos

app = FastAPI(title="Mint refurb-preview bot")

SettingsDep = Annotated[Settings, Depends(get_settings)]


@app.get("/health")
def health() -> dict:
    """Keep-alive target (§10). Makes no external calls."""
    return {"ok": True}


@app.get("/webhook")
def verify_webhook(
    settings: SettingsDep,
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> Response:
    """Meta verification handshake (§3.1): echo the challenge if the token matches."""
    expected = settings.wa_verify_token.get_secret_value()
    if mode == "subscribe" and token and challenge is not None and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    return Response(status_code=403)


@app.post("/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks, settings: SettingsDep) -> Response:
    """Inbound events (§2 steps 1-4). Signature first, on raw bytes (§3.2)."""
    raw = await request.body()
    if not verify_signature(
        raw,
        request.headers.get("X-Hub-Signature-256"),
        settings.wa_app_secret.get_secret_value(),
    ):
        log.warning("webhook rejected: bad signature")
        return Response(status_code=403)

    try:
        payload = json.loads(raw)
    except ValueError:
        log.warning("webhook rejected: body is not JSON")
        return Response(status_code=400)

    messages = extract_messages(payload, settings.wa_phone_number_id)  # §3.5
    for m in messages:
        if not dedupe.first_time(m.id):  # §8.1, before scheduling anything
            log.info("duplicate msg ignored from=%s", mask_phone(m.wa_id))
            continue
        log.info("inbound msg type=%s photo=%s from=%s", m.type, m.is_photo, mask_phone(m.wa_id))
        background.add_task(worker.handle_message, m, settings)  # runs after the 200

    return Response(status_code=200)
