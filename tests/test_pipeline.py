"""§2 full preview job: fake WhatsApp + fake Gemini, real fixture photo.

Gemini call order per attempt: inspect (vision) once, then edit (edit) and,
if §6.2 passes, judge (vision).
"""

import asyncio
import io
import json

import pytest
from google.genai import errors
from PIL import Image

from app import guards, replies
from app import worker as worker_module
from app.pipeline.gemini import Gemini
from app.pipeline.verify import RETRY_HINTS
from app.whatsapp.events import extract_messages
from tests.conftest import FIXTURES, PHONE_NUMBER_ID, load_webhook
from tests.fakes import FakeGenai, image_response, no_image_response, text_response
from tests.test_inspect import BASE as INSPECTION
from tests.test_judge import GOOD as JUDGE_OK

REAL_HANDLE = worker_module.handle_message
PHOTO = (FIXTURES / "cars" / "dent.jpg").read_bytes()
WA_ID = "919800000001"


class FakeWA:
    def __init__(self, data=PHOTO, mime="image/jpeg"):
        self.calls, self.data, self.mime = [], data, mime
        self.uploaded = None

    async def fetch_media(self, media_id):
        self.calls.append(("fetch",))
        return self.data, self.mime

    async def upload_media(self, data, mime):
        self.uploaded = data
        self.calls.append(("upload", mime))
        return "UP1"

    async def send_text(self, to, body):
        self.calls.append(("text", body))

    async def send_image(self, to, media_id, caption=None):
        self.calls.append(("image", media_id, caption))

    async def send_buttons(self, to, body, buttons, image_media_id=None):
        self.calls.append(("buttons", body, [b[0] for b in buttons], image_media_id))

    def texts(self):
        """Text bodies, including button messages without an image (refusals)."""
        return [c[1] for c in self.calls if c[0] == "text" or (c[0] == "buttons" and c[3] is None)]

    def preview(self):
        """The last preview message: (caption, button ids, media id) or None."""
        hits = [c for c in self.calls if c[0] == "buttons" and c[3] is not None]
        return (hits[-1][1], hits[-1][2], hits[-1][3]) if hits else None


def mirrored(data):
    buf = io.BytesIO()
    Image.open(io.BytesIO(data)).transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(buf, "JPEG")
    return buf.getvalue()


def inspection(**changes):
    return text_response(json.dumps({**INSPECTION, **changes}))


def judge(**changes):
    return text_response(json.dumps({**JUDGE_OK, **changes}))


# A real paid edit of dent.jpg: same framing, not unchanged, so it passes §6.2.
EDIT_OK = image_response((FIXTURES / "calibration" / "dent_gate3_try1.jpg").read_bytes(), "image/jpeg")


@pytest.fixture
def on(settings):
    return settings.model_copy(update={"pipeline_enabled": True})


def run(settings, *gemini_responses, wa=None, message="image_message.json"):
    wa = wa or FakeWA()
    fake = FakeGenai(*gemini_responses)
    m = extract_messages(load_webhook(message), PHONE_NUMBER_ID)[0]
    asyncio.run(REAL_HANDLE(m, settings, client=wa, gemini=Gemini(settings, client=fake)))
    return wa, fake


def edit_prompts(fake):
    return [str(c.contents) for c in fake.calls if c.model == "test-image-model"]


# --- happy path and retry ---


def test_s2_full_preview_sent_with_caption(on):
    wa, fake = run(on, inspection(), EDIT_OK, judge())
    assert wa.texts() == [replies.WORKING]
    caption, buttons, media_id = wa.preview()
    assert media_id == "UP1" and buttons == ["retry", "after_only"]
    assert replies.DISCLAIMER in caption and "scratch" in caption
    assert guards.spend.used("vision") == 2 and guards.spend.used("edit") == 1
    assert Image.open(io.BytesIO(wa.uploaded)).format == "JPEG"


def test_s6_3_judge_fail_retries_once_with_stricter_prompt(on):
    wa, fake = run(on, inspection(), EDIT_OK, judge(same_wheels=False), EDIT_OK, judge())
    prompts = edit_prompts(fake)
    assert len(prompts) == 2
    assert RETRY_HINTS["same_wheels"] not in prompts[0] and RETRY_HINTS["same_wheels"] in prompts[1]
    assert wa.preview() is not None


def test_s6_3_two_failures_send_refusal_never_the_image(on):
    wa, fake = run(on, inspection(), EDIT_OK, judge(same_colour=False), EDIT_OK, judge(same_colour=False))
    assert wa.texts()[-1] == replies.not_confident(["same_colour"])
    assert "changed the paint colour" in wa.texts()[-1]
    assert wa.preview() is None and not any(c[0] in ("image", "upload") for c in wa.calls)
    assert wa.calls[-1][2] == ["retry"]  # refusal offers Try again only
    assert guards.spend.used("edit") == 2  # max 2 edit calls per photo


def test_s6_3_no_image_twice_counts_as_two_failed_attempts(on):
    wa, fake = run(on, inspection(), no_image_response(), no_image_response())
    assert wa.texts()[-1] == replies.NO_EDIT  # the model refused, not a verification failure
    assert guards.spend.used("edit") == 2 and guards.spend.used("vision") == 1


def test_s6_2_framing_fail_retries_and_skips_judge(on):
    bad = image_response(mirrored(PHOTO), "image/jpeg")
    wa, fake = run(on, inspection(), bad, bad)
    assert "framing" in wa.texts()[-1] and replies.FRAMING_TIP in wa.texts()[-1]
    assert guards.spend.used("vision") == 1  # only the inspection, no judge calls
    assert RETRY_HINTS["framing"] in edit_prompts(fake)[1]


def test_s6_1_invalid_judge_json_is_a_failed_attempt(on):
    wa, _ = run(on, inspection(), EDIT_OK, text_response("nope"), EDIT_OK, judge())
    assert wa.preview() is not None and guards.spend.used("edit") == 2


# --- §9 stops: reply, no edit call ---


@pytest.mark.parametrize(
    "changes,reply",
    [
        ({"is_car": False}, replies.NOT_CAR),
        ({"view": "interior"}, replies.INTERIOR),
        ({"usable": False}, replies.BLURRY),
        ({"issues": []}, replies.NO_DAMAGE),
    ],
)
def test_s9_inspection_stop_replies_without_edit(on, changes, reply):
    wa, fake = run(on, inspection(**changes))
    assert wa.texts() == [replies.WORKING, reply]
    assert guards.spend.used("edit") == 0 and len(fake.calls) == 1


def test_s9_unreadable_photo_no_paid_calls(on):
    wa, fake = run(on, wa=FakeWA(data=b"not really a jpeg"))
    assert wa.texts()[-1] == replies.UNREADABLE and fake.calls == []


def test_s9_unsupported_mime_no_paid_calls(on):
    wa, fake = run(on, wa=FakeWA(mime="image/heic"))
    assert wa.texts()[-1] == replies.UNREADABLE and fake.calls == []


def test_s9_gemini_error_gets_error_reply(on):
    err = errors.ServerError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}})
    wa, _ = run(on, err)
    assert wa.texts()[-1] == replies.ERROR


# --- guards in the job ---


def test_s8_4_kill_switch_paused_before_working_no_download(on):
    s = on.model_copy(update={"generation_enabled": False})
    wa, fake = run(s)
    assert wa.calls == [("text", replies.PAUSED)] and fake.calls == []


def test_s8_4_cap_reached_mid_job_gets_paused_reply(on):
    s = on.model_copy(update={"daily_edit_cap": 0})
    wa, fake = run(s, inspection())
    assert wa.texts()[-1] == replies.PAUSED
    assert [c.model for c in fake.calls] == ["test-vision-model"]  # edit refused before the call


def test_s8_2_busy_user_told_once_and_photo_dropped(on):
    guards.user_lock.acquire(WA_ID)  # a job for this user is already running
    first, f1 = run(on)
    second, f2 = run(on)
    assert first.calls == [("text", replies.ONE_AT_A_TIME)]
    assert second.calls == []  # reply once per burst
    assert f1.calls == f2.calls == []


def test_s8_2_lock_released_after_success_and_after_error(on):
    run(on, inspection(), EDIT_OK, judge())
    assert not guards.user_lock.is_busy(WA_ID)
    run(on, errors.ServerError(503, {"error": {"message": "x", "status": "UNAVAILABLE"}}))
    assert not guards.user_lock.is_busy(WA_ID)
    wa, _ = run(on, inspection(issues=[]))  # next photo is processed, not "one at a time"
    assert replies.ONE_AT_A_TIME not in wa.texts()


def test_s8_3_rate_limit_blocks_before_download(on):
    s = on.model_copy(update={"user_jobs_per_hour": 1})
    run(s, inspection(issues=[]))
    wa, fake = run(s)
    assert wa.calls == [("text", replies.RATE_LIMITED)] and fake.calls == []


def test_s11_pipeline_off_means_echo_and_no_model_calls(settings):
    wa, fake = run(settings)  # pipeline_enabled defaults to False
    assert fake.calls == [] and wa.calls[-1] == ("image", "UP1", replies.ECHO_CAPTION)


def test_s6_3_no_image_then_failed_check_is_not_confident(on):
    wa, _ = run(on, inspection(), no_image_response(), EDIT_OK, judge(same_colour=False))
    assert wa.texts()[-1] == replies.not_confident(["same_colour"])


def test_s6_3_refusal_saves_debug_copy_only_when_enabled(on, monkeypatch, tmp_path):
    from app import debug_store

    monkeypatch.setattr(debug_store, "ROOT", tmp_path)
    run(on, inspection(), EDIT_OK, judge(same_colour=False), EDIT_OK, judge(same_colour=False))
    assert list(tmp_path.iterdir()) == []  # off by default
    s = on.model_copy(update={"debug_save_failed": True})
    run(s, inspection(), EDIT_OK, judge(same_colour=False), EDIT_OK, judge(same_colour=False))
    assert len(list(tmp_path.iterdir())) == 1


def test_s6_judge_reason_logged_masked(on, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="mint.preview"):
        run(on, inspection(), EDIT_OK, judge(same_plate=False, new_artifacts=["plate KA01XY9876 added"]), EDIT_OK, judge())
    assert "judge: plate *** added" in caplog.text and "KA01XY9876" not in caplog.text


def test_s4_inspection_detail_logged_masked(on, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="mint.worker"):
        run(on, inspection(too_severe=True, reason="Bumper torn off, plate MH12AB1234 hanging"))
    assert "inspect detail:" in caplog.text and "severe=True" in caplog.text
    assert "Bumper torn off" in caplog.text and "MH12AB1234" not in caplog.text
