"""Stage 1 echo job and §9 replies, with a fake WhatsApp client."""

import asyncio

import pytest

from app import worker as worker_module
from app.whatsapp.client import MediaTooLarge, WhatsAppError
from app.whatsapp.events import extract_messages
from tests.conftest import PHONE_NUMBER_ID, load_webhook

# The autouse `jobs` fixture replaces worker.handle_message; keep the real one.
REAL_HANDLE = worker_module.handle_message


class FakeClient:
    def __init__(self, mime="image/jpeg", fetch_error=None, send_error=None):
        self.calls = []
        self.mime, self.fetch_error, self.send_error = mime, fetch_error, send_error

    async def fetch_media(self, media_id):
        self.calls.append(("fetch", media_id))
        if self.fetch_error:
            raise self.fetch_error
        return b"bytes", self.mime

    async def upload_media(self, data, mime):
        self.calls.append(("upload", mime))
        return "UP1"

    async def send_text(self, to, body):
        self.calls.append(("text", body))
        if self.send_error:
            raise self.send_error

    async def send_image(self, to, media_id, caption=None):
        self.calls.append(("image", media_id))


def msg(name):
    return extract_messages(load_webhook(name), PHONE_NUMBER_ID)[0]


def run_job(name, settings, fake):
    asyncio.run(REAL_HANDLE(msg(name), settings, client=fake))
    return fake.calls


def test_s2_photo_is_echoed_by_media_id(settings):
    calls = run_job("image_message.json", settings, FakeClient())
    assert calls == [("fetch", "900000000000001"), ("upload", "image/jpeg"), ("image", "UP1")]


def test_s9_photo_sent_as_document_is_echoed(settings):
    calls = run_job("image_document.json", settings, FakeClient())
    assert calls[0] == ("fetch", "900000000000002") and calls[-1] == ("image", "UP1")


@pytest.mark.parametrize("fixture", ["text_message.json", "sticker.json", "pdf_document.json"])
def test_s9_non_image_gets_prompt_and_no_download(settings, fixture):
    calls = run_job(fixture, settings, FakeClient())
    assert calls == [("text", worker_module.REPLY_NOT_IMAGE)]


def test_s9_unsupported_mime_gets_unreadable_reply(settings):
    calls = run_job("image_message.json", settings, FakeClient(mime="image/heic"))
    assert calls[-1] == ("text", worker_module.REPLY_UNREADABLE)
    assert not any(c[0] == "image" for c in calls)


def test_s9_too_large_gets_unreadable_reply(settings):
    calls = run_job("image_message.json", settings, FakeClient(fetch_error=MediaTooLarge("big")))
    assert calls[-1] == ("text", worker_module.REPLY_UNREADABLE)


def test_s9_api_error_gets_error_reply(settings):
    calls = run_job("image_message.json", settings, FakeClient(fetch_error=WhatsAppError("HTTP 500")))
    assert calls[-1] == ("text", worker_module.REPLY_ERROR)


def test_s9_job_never_raises_even_if_error_reply_fails(settings):
    fake = FakeClient(fetch_error=WhatsAppError("x"), send_error=WhatsAppError("y"))
    run_job("image_message.json", settings, fake)  # must not raise


def test_s9_reply_copy_has_no_em_dashes():
    for text in (worker_module.REPLY_NOT_IMAGE, worker_module.REPLY_UNREADABLE,
                 worker_module.REPLY_ERROR, worker_module.ECHO_CAPTION):
        assert "—" not in text
