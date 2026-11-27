"""FastAPI app: webhook endpoints and health check (§2, §3.1, §3.2, §3.5, §10).

The handler does no slow work: no model calls, no media downloads. Dedupe
(§8.1) and the background job (§2 steps 4+) are added in the next step.
"""

import hmac
import json
import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.responses import PlainTextResponse

from app.config import Settings, get_settings
from app.redact import install_log_redaction, mask_phone
from app.whatsapp.events import extract_messages
from app.whatsapp.signature import verify_signature

log = logging.getLogger("mint")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
install_log_redaction()  # §11: no verify token in access logs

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
async def receive_webhook(request: Request, settings: SettingsDep) -> Response:
    """Inbound events (§2 steps 1-2). Signature first, on raw bytes (§3.2)."""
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
        log.info("inbound msg type=%s photo=%s from=%s", m.type, m.is_photo, mask_phone(m.wa_id))
        # TODO(§8.1, §2): dedupe on m.id, then schedule the background job.

    return Response(status_code=200)
