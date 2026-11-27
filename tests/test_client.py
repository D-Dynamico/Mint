"""§3.3 media and §3.4 sending, against a mocked Meta API (no network)."""

import asyncio
import json

import httpx
import pytest

from app.whatsapp.client import MAX_MEDIA_BYTES, MediaTooLarge, WhatsAppClient, WhatsAppError

MEDIA_URL = "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=SECRETMEDIA"
JPEG = b"\xff\xd8\xff\xe0fakejpeg"


def run(coro):
    return asyncio.run(coro)


def make_client(settings, handler):
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)

    return WhatsAppClient(settings, transport=httpx.MockTransport(wrapped)), seen


def meta_api(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.url.host == "lookaside.fbsbx.com":
        return httpx.Response(200, content=JPEG)
    if path == "/v25.0/900000000000001":
        return httpx.Response(200, json={"url": MEDIA_URL, "mime_type": "image/jpeg", "file_size": len(JPEG)})
    if path.endswith("/media"):
        return httpx.Response(200, json={"id": "UPLOADED1"})
    if path.endswith("/messages"):
        return httpx.Response(200, json={"messages": [{"id": "wamid.OUT"}]})
    return httpx.Response(404, json={"error": {"code": 100, "message": "nope"}})


def test_s3_3_fetch_media_uses_bearer_on_both_requests(settings):
    async def go():
        c, seen = make_client(settings, meta_api)
        async with c:
            data, mime = await c.fetch_media("900000000000001")
        return data, mime, seen

    data, mime, seen = run(go())
    assert data == JPEG and mime == "image/jpeg"
    assert len(seen) == 2
    assert all(r.headers["Authorization"] == "Bearer test-token" for r in seen)
    assert seen[1].url.host == "lookaside.fbsbx.com"


def test_s3_3_upload_then_send_by_id(settings):
    async def go():
        c, seen = make_client(settings, meta_api)
        async with c:
            mid = await c.upload_media(JPEG, "image/jpeg")
            await c.send_image("919800000001", mid, "cap")
        return mid, seen

    mid, seen = run(go())
    assert mid == "UPLOADED1"
    upload, send = seen
    assert upload.url.path == "/v25.0/100000000000001/media"
    assert b'name="messaging_product"' in upload.content and JPEG in upload.content
    body = json.loads(send.content)
    assert body["type"] == "image" and body["image"] == {"id": "UPLOADED1", "caption": "cap"}
    assert "link" not in body["image"]  # §3.3: by ID, never by URL


def test_s3_4_send_text_payload(settings):
    async def go():
        c, seen = make_client(settings, meta_api)
        async with c:
            await c.send_text("919800000001", "hello")
        return seen

    body = json.loads(run(go())[0].content)
    assert body == {
        "messaging_product": "whatsapp", "recipient_type": "individual",
        "to": "919800000001", "type": "text", "text": {"body": "hello"},
    }


def test_s3_3_media_too_large_by_declared_size(settings):
    def handler(request):
        return httpx.Response(200, json={"url": MEDIA_URL, "mime_type": "image/jpeg", "file_size": MAX_MEDIA_BYTES + 1})

    async def go():
        c, _ = make_client(settings, handler)
        async with c:
            await c.fetch_media("900000000000001")

    with pytest.raises(MediaTooLarge):
        run(go())


def test_s11_errors_never_contain_media_url(settings):
    def handler(request):
        if request.url.host == "lookaside.fbsbx.com":
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, json={"url": MEDIA_URL, "mime_type": "image/jpeg"})

    async def go():
        c, _ = make_client(settings, handler)
        async with c:
            await c.fetch_media("900000000000001")

    with pytest.raises(WhatsAppError) as e:
        run(go())
    assert "SECRETMEDIA" not in str(e.value) and "lookaside" not in str(e.value)
    assert e.value.__cause__ is None


def test_s3_4_meta_error_raises_with_code(settings):
    def handler(request):
        return httpx.Response(401, json={"error": {"code": 190, "message": "Session has expired"}})

    async def go():
        c, _ = make_client(settings, handler)
        async with c:
            await c.send_text("919800000001", "hi")

    with pytest.raises(WhatsAppError, match="HTTP 401 .*190"):
        run(go())
