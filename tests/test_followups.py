"""§2 follow-ups: Try again, Just the after photo, help, buttons and the 15-minute memory."""

import asyncio
import io
import json

import httpx
import pytest
from PIL import Image

from app import guards, replies
from app.pipeline.gemini import Gemini
from app.recent import Recent
from app.whatsapp.client import WhatsAppClient, WhatsAppError
from app.whatsapp.events import extract_messages
from tests.conftest import PHONE_NUMBER_ID, load_webhook
from tests.fakes import FakeGenai
from tests.test_pipeline import EDIT_OK, REAL_HANDLE, FakeWA, inspection, judge, run

WA_ID = "919800000001"


@pytest.fixture
def on(settings):
    return settings.model_copy(update={"pipeline_enabled": True})


def _handle(settings, message, *gemini, wa=None):
    wa = wa or FakeWA()
    fake = FakeGenai(*gemini)
    asyncio.run(REAL_HANDLE(message, settings, client=wa, gemini=Gemini(settings, client=fake)))
    return wa, fake


def tap(settings, button, *gemini, wa=None):
    """A reply-button tap from the test user."""
    payload = load_webhook("button_reply.json")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["interactive"]["button_reply"]["id"] = button
    return _handle(settings, extract_messages(payload, PHONE_NUMBER_ID)[0], *gemini, wa=wa)


def text(settings, body):
    payload = load_webhook("text_message.json")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["text"]["body"] = body
    return _handle(settings, extract_messages(payload, PHONE_NUMBER_ID)[0])[0]


def refused(settings):
    """A photo that ends in the §6.3 refusal (both edits change the colour)."""
    return run(settings, inspection(), EDIT_OK, judge(same_colour=False), EDIT_OK, judge(same_colour=False))


# --- parsing ---


def test_s2_button_tap_parsed_as_reply_id():
    m = extract_messages(load_webhook("button_reply.json"), PHONE_NUMBER_ID)[0]
    assert m.type == "interactive" and m.reply_id == "retry" and not m.is_photo


def test_s2_text_body_parsed():
    m = extract_messages(load_webhook("text_message.json"), PHONE_NUMBER_ID)[0]
    assert m.text == "hi" and m.reply_id is None


@pytest.mark.parametrize(
    "body,expected",
    [
        ("again", "retry"), ("Try again!", "retry"), ("RETRY", "retry"),
        ("after", "after_only"), ("just the after photo", "after_only"),
        ("hi", "help"), ("Help", "help"), ("make it red", None), ("", None),
    ],
)  # fmt: skip
def test_s2_text_intent(body, expected):
    assert replies.intent(body, None) == expected


def test_s2_button_ids_win_over_text():
    assert replies.intent("hello", "retry") == "retry"
    assert replies.intent(None, "after_only") == "after_only"
    assert replies.intent(None, "something_else") is None


# --- help and unknown text ---


def test_s2_help_text(on):
    assert text(on, "hi").texts() == [replies.HELP]


def test_s2_unknown_text_gets_photo_prompt(on):
    assert text(on, "make it red").texts() == [replies.NOT_IMAGE]  # no open-ended editing


def test_s2_followups_off_when_pipeline_off(settings):
    assert text(settings, "again").texts() == [replies.NOT_IMAGE]


# --- Just the after photo ---


def test_s2_after_only_sends_labelled_edit_without_paid_calls(on):
    run(on, inspection(), EDIT_OK, judge())  # a preview was sent
    used = (guards.spend.used("vision"), guards.spend.used("edit"))
    wa, fake = tap(on, "after_only")
    assert wa.calls[-1][0] == "image" and wa.calls[-1][2] == replies.AFTER_CAPTION
    assert fake.calls == [] and (guards.spend.used("vision"), guards.spend.used("edit")) == used
    img = Image.open(io.BytesIO(wa.uploaded))
    assert img.format == "JPEG" and max(img.size) <= 2048


def test_s7_after_only_carries_ai_label():
    edit = EDIT_OK.candidates[0].content.parts[0].inline_data.data
    from app.pipeline.compose import after_only

    plain = Image.open(io.BytesIO(edit)).convert("RGB")
    labelled = Image.open(io.BytesIO(after_only(edit))).convert("RGB").resize(plain.size)
    w, h = plain.size
    corner = (int(w * 0.85), int(h * 0.92), w - 2, h - 2)
    diff = sum(abs(a - b) for a, b in zip(plain.crop(corner).tobytes(), labelled.crop(corner).tobytes()))
    assert diff / (len(plain.crop(corner).tobytes())) > 20  # the bottom-right corner was painted


def test_s2_after_only_without_recent_job(on):
    wa, _ = tap(on, "after_only")
    assert wa.texts() == [replies.NOTHING_RECENT]


def test_s2_after_only_after_a_refusal_has_nothing_to_send(on):
    refused(on)
    wa, _ = tap(on, "after_only")
    assert wa.texts() == [replies.NO_AFTER]


# --- Try again ---


def test_s2_retry_reuses_photo_and_inspection(on):
    refused(on)
    vision_before = guards.spend.used("vision")
    wa, fake = tap(on, "retry", EDIT_OK, judge())
    assert wa.texts()[0] == replies.WORKING and wa.preview() is not None
    assert [c.model for c in fake.calls] == ["test-image-model", "test-vision-model"]  # edit + judge, no inspection
    assert guards.spend.used("vision") == vision_before + 1


def test_s2_typed_again_works_like_the_button(on):
    refused(on)
    payload = load_webhook("text_message.json")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["text"]["body"] = "try again"
    wa, _ = _handle(on, extract_messages(payload, PHONE_NUMBER_ID)[0], EDIT_OK, judge())
    assert wa.preview() is not None


def test_s2_retry_without_recent_job(on):
    wa, fake = tap(on, "retry")
    assert wa.texts() == [replies.NOTHING_RECENT] and fake.calls == []


def test_s8_3_retry_counts_toward_rate_limit(on):
    s = on.model_copy(update={"user_jobs_per_hour": 1})
    refused(s)
    wa, fake = tap(s, "retry")
    assert wa.texts() == [replies.RATE_LIMITED] and fake.calls == []


def test_s8_4_retry_respects_kill_switch(on):
    refused(on)
    wa, fake = tap(on.model_copy(update={"generation_enabled": False}), "retry")
    assert wa.texts() == [replies.PAUSED] and fake.calls == []


def test_s8_2_retry_while_busy_is_dropped(on):
    refused(on)
    guards.user_lock.acquire(WA_ID)
    wa, fake = tap(on, "retry")
    assert wa.texts() == [replies.ONE_AT_A_TIME] and fake.calls == []


def test_s2_stop_verdicts_are_not_kept_for_retry(on):
    run(on, inspection(is_car=False))
    wa, _ = tap(on, "retry")
    assert wa.texts() == [replies.NOTHING_RECENT]


def test_s6_3_retry_never_sends_a_failed_output(on):
    refused(on)
    wa, _ = tap(on, "retry", EDIT_OK, judge(same_wheels=False), EDIT_OK, judge(same_wheels=False))
    assert wa.preview() is None and "wheels" in wa.texts()[-1]
    assert guards.spend.used("edit") == 4  # 2 per photo job, each job capped at 2


# --- buttons on the wire ---


def test_s2_buttons_rejected_falls_back_to_plain_image(on):
    class NoButtons(FakeWA):
        async def send_buttons(self, *a, **k):
            raise WhatsAppError("send message: HTTP 400 (code 131009: interactive not allowed)")

    wa, _ = run(on, inspection(), EDIT_OK, judge(), wa=NoButtons())
    assert wa.calls[-1][0] == "image" and replies.DISCLAIMER in wa.calls[-1][2]


def _client(settings):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.OUT"}]})

    return WhatsAppClient(settings, transport=httpx.MockTransport(handler)), seen


def test_s2_send_buttons_payload_with_image_header(settings):
    async def go():
        c, seen = _client(settings)
        async with c:
            await c.send_buttons(WA_ID, "caption", [replies.BTN_RETRY, replies.BTN_AFTER], "UP1")
        return json.loads(seen[-1].content)

    body = asyncio.run(go())
    inter = body["interactive"]
    assert body["type"] == "interactive" and inter["type"] == "button"
    assert inter["header"] == {"type": "image", "image": {"id": "UP1"}} and inter["body"] == {"text": "caption"}
    assert [b["reply"]["id"] for b in inter["action"]["buttons"]] == ["retry", "after_only"]


def test_s2_send_buttons_text_only_has_no_header(settings):
    async def go():
        c, seen = _client(settings)
        async with c:
            await c.send_buttons(WA_ID, "refusal", [replies.BTN_RETRY])
        return json.loads(seen[-1].content)

    assert "header" not in asyncio.run(go())["interactive"]


@pytest.mark.parametrize("buttons", [[], [("a", "1"), ("b", "2"), ("c", "3"), ("d", "4")], [("x", "a title that is too long")]])
def test_s2_send_buttons_rejects_invalid(settings, buttons):
    async def go():
        c, _ = _client(settings)
        async with c:
            await c.send_buttons(WA_ID, "x", buttons)

    with pytest.raises(ValueError):
        asyncio.run(go())


def test_s2_button_titles_fit_whatsapp_limit():
    assert all(len(title) <= 20 for _, title in (replies.BTN_RETRY, replies.BTN_AFTER))


# --- memory ---


def test_s11_recent_expires_after_ttl():
    now = [0.0]
    r = Recent(ttl=900, clock=lambda: now[0])
    r.put("a", b"photo", None)
    now[0] = 899
    assert r.get("a") is not None
    now[0] = 901
    assert r.get("a") is None and len(r) == 0


def test_s11_new_photo_replaces_old_job():
    r = Recent()
    r.put("a", b"old", None)
    r.put("a", b"new", None)
    assert r.get("a").photo == b"new" and len(r) == 1
