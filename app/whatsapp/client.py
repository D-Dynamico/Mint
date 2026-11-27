"""WhatsApp Cloud API client (§3.3, §3.4).

Small interface on purpose (fetch_media, upload_media, send_text,
send_image) so a Twilio adapter could replace it (ARCHITECTURE.md).
Errors never include media URLs, tokens or phone numbers (§11).
"""

import httpx

from app.config import Settings

MAX_MEDIA_BYTES = 10 * 1024 * 1024  # §9: larger photos get the "couldn't read" reply
TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class WhatsAppError(Exception):
    """A Meta API call failed. Message is safe to log."""


class MediaTooLarge(WhatsAppError):
    pass


class WhatsAppClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._s = settings
        self._http = httpx.AsyncClient(
            base_url=settings.graph_base_url,
            headers={"Authorization": f"Bearer {settings.wa_token.get_secret_value()}"},
            timeout=TIMEOUT,
            transport=transport,
        )

    async def __aenter__(self) -> "WhatsAppClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self._http.aclose()

    async def fetch_media(self, media_id: str) -> tuple[bytes, str]:
        """Resolve a media ID and download the bytes right away (§3.3).

        The URL from step 1 expires within minutes, so step 2 follows directly.
        Both requests carry the Bearer header.
        """
        meta = await self._call("resolve media", "GET", f"/{media_id}")
        url, mime = meta.get("url"), meta.get("mime_type", "")
        if not url:
            raise WhatsAppError("resolve media: no url in response")
        size = meta.get("file_size")
        if isinstance(size, int) and size > MAX_MEDIA_BYTES:
            raise MediaTooLarge(f"media is {size} bytes")

        try:
            async with self._http.stream("GET", url) as r:
                if r.status_code != 200:
                    raise WhatsAppError(f"download media: HTTP {r.status_code}")
                chunks, total = [], 0
                async for chunk in r.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_MEDIA_BYTES:
                        raise MediaTooLarge("media over size limit")
                    chunks.append(chunk)
        except httpx.HTTPError as e:
            raise WhatsAppError(f"download media: {type(e).__name__}") from None
        return b"".join(chunks), mime

    async def upload_media(self, data: bytes, mime: str) -> str:
        """Upload an image, return its media ID (§3.3). We send by ID, never by URL."""
        body = await self._call(
            "upload media",
            "POST",
            f"/{self._s.wa_phone_number_id}/media",
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": ("image", data, mime)},
        )
        media_id = body.get("id")
        if not media_id:
            raise WhatsAppError("upload media: no id in response")
        return media_id

    async def send_text(self, to: str, body: str) -> None:
        """Free-form text reply (§3.4)."""
        await self._send(to, {"type": "text", "text": {"body": body}})

    async def send_image(self, to: str, media_id: str, caption: str | None = None) -> None:
        """Image by uploaded media ID, optional caption (§3.4)."""
        image = {"id": media_id}
        if caption:
            image["caption"] = caption
        await self._send(to, {"type": "image", "image": image})

    async def send_buttons(
        self, to: str, body: str, buttons: list[tuple[str, str]], image_media_id: str | None = None
    ) -> None:
        """Reply buttons (max 3, title max 20 chars), optional image header (§3.4).

        A tap comes back as an inbound `interactive` message with the button id.
        """
        if not 1 <= len(buttons) <= 3 or any(len(title) > 20 for _, title in buttons):
            raise ValueError("WhatsApp allows 1-3 buttons with titles of at most 20 characters")
        interactive: dict = {
            "type": "button",
            "body": {"text": body[:1024]},
            "action": {"buttons": [{"type": "reply", "reply": {"id": i, "title": t}} for i, t in buttons]},
        }
        if image_media_id:
            interactive["header"] = {"type": "image", "image": {"id": image_media_id}}
        await self._send(to, {"type": "interactive", "interactive": interactive})

    async def _send(self, to: str, message: dict) -> None:
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, **message}
        await self._call("send message", "POST", f"/{self._s.wa_phone_number_id}/messages", json=payload)

    async def _call(self, op: str, method: str, path: str, **kwargs) -> dict:
        try:
            r = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as e:
            raise WhatsAppError(f"{op}: {type(e).__name__}") from None
        if r.status_code >= 400:
            raise WhatsAppError(f"{op}: HTTP {r.status_code} {_meta_error(r)}")
        try:
            return r.json()
        except ValueError:
            raise WhatsAppError(f"{op}: response is not JSON") from None


def _meta_error(r: httpx.Response) -> str:
    """Meta's error code and message. Safe: Meta doesn't echo tokens in them."""
    try:
        err = r.json().get("error", {})
        return f"(code {err.get('code')}: {err.get('message', '')[:200]})"
    except ValueError:
        return ""
