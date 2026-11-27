"""§5 edit prompt, aspect-ratio framing and the edit call. Fake Gemini, real fixtures."""

import asyncio
import io

import pytest
from PIL import Image

from app import guards
from app.pipeline.edit import CLOSING, MUST_NOT_CHANGE, SUPPORTED_RATIOS, build_prompt, edit, frame, nearest_ratio, unframe
from app.pipeline.gemini import Gemini
from app.pipeline.images import prepare
from app.pipeline.inspect import Inspection
from app.pipeline.verify import ASPECT_TOLERANCE, RETRY_HINTS, similarity
from tests.conftest import FIXTURES
from tests.fakes import FakeGenai, image_response, no_image_response
from tests.test_inspect import BASE

CARS = FIXTURES / "cars"


@pytest.fixture
def inspection():
    return Inspection.model_validate(
        {**BASE, "issues": [*BASE["issues"], {"type": "dent", "location": "front bumper, left side", "severity": "moderate"}]}
    )


def fixture(name):
    return prepare((CARS / name).read_bytes())[0]


def size(data):
    return Image.open(io.BytesIO(data)).size


def scaled(data, factor):
    img = Image.open(io.BytesIO(data))
    buf = io.BytesIO()
    img.resize((round(img.width * factor), round(img.height * factor))).save(buf, "PNG")
    return buf.getvalue()


# --- prompt ---


def test_s5_prompt_names_every_issue_and_location(inspection):
    p = build_prompt(inspection)
    assert "scratch on the rear left door (minor)" in p
    assert "dent on the front bumper, left side (moderate)" in p


def test_s5_prompt_has_full_preserve_list_and_identity(inspection):
    p = build_prompt(inspection)
    for item in MUST_NOT_CHANGE:
        assert item in p
    assert "pearl white hatchback" in p


def test_s5_prompt_ends_with_closing_line(inspection):
    assert build_prompt(inspection).endswith(CLOSING)
    assert build_prompt(inspection, [RETRY_HINTS["same_wheels"]]).endswith(CLOSING)


def test_s6_3_retry_prompt_adds_failed_checks_only_on_retry(inspection):
    hint = RETRY_HINTS["same_wheels"]
    assert hint not in build_prompt(inspection)
    strict = build_prompt(inspection, [hint, RETRY_HINTS["framing"]])
    assert hint in strict and RETRY_HINTS["framing"] in strict and "extra strict" in strict


def test_s5_padding_note_only_when_padded(inspection):
    assert "padding" not in build_prompt(inspection)
    assert "padding" in build_prompt(inspection, padded=True)


def test_s5_prompt_has_no_em_dash(inspection):
    assert "—" not in build_prompt(inspection, list(RETRY_HINTS.values()), padded=True)


# --- framing ---


@pytest.mark.parametrize(
    "w,h,expected", [(720, 540, "4:3"), (540, 360, "3:2"), (387, 516, "3:4"), (800, 800, "1:1"), (974, 1600, "9:16"), (2400, 1000, "21:9")]
)
def test_s5_nearest_ratio(w, h, expected):
    assert nearest_ratio(w, h) == expected


def test_s5_close_ratio_sent_unchanged():
    photo = fixture("dent.jpg")  # 720x540, exactly 4:3
    f = frame(photo)
    assert f.image is photo and f.ratio == "4:3" and f.box is None


def test_s6_2_far_ratio_padded_to_supported_ratio():
    photo = fixture("car_night.jpg")  # 0.609, 7.6% off 9:16
    f = frame(photo)
    assert f.ratio == "9:16" and f.box is not None
    w, h = size(f.image)
    assert abs(w / h - SUPPORTED_RATIOS["9:16"]) / SUPPORTED_RATIOS["9:16"] < 0.01
    assert size(f.image)[1] > size(photo)[1]  # padded top/bottom, nothing cropped


def test_s6_2_wide_photo_padded_left_right():
    buf = io.BytesIO()
    Image.new("RGB", (1000, 800), (200, 0, 0)).save(buf, "JPEG")  # 1.25: 6% off 4:3
    f = frame(buf.getvalue())
    assert f.ratio == "4:3" and size(f.image) == (1067, 800)


# --- edit call ---


def test_s5_edit_sends_prompt_and_ratio(settings, inspection):
    photo = fixture("dent.jpg")
    fake = FakeGenai(image_response(b"EDITED", "image/png"))
    out = asyncio.run(edit(photo, inspection, Gemini(settings, client=fake)))
    assert out == (b"EDITED", "image/png")
    call = fake.calls[0]
    assert call.config.image_config.aspect_ratio == "4:3"
    assert CLOSING in str(call.contents)
    assert guards.spend.used("edit") == 1


def test_s6_2_padded_edit_comes_back_in_original_framing_and_passes(settings, inspection):
    # The model returns the padded frame at a different resolution: after unframing,
    # the result must have the photo's own ratio and pass the similarity check.
    photo = fixture("car_night.jpg")
    returned = scaled(frame(photo).image, 0.8)
    fake = FakeGenai(image_response(returned, "image/png"))
    out = asyncio.run(edit(photo, inspection, Gemini(settings, client=fake)))
    assert out is not None and out[1] == "image/jpeg"
    (w, h), (ow, oh) = size(out[0]), size(photo)
    assert abs(w / h - ow / oh) / (ow / oh) <= ASPECT_TOLERANCE
    assert similarity(photo, out[0], settings.similarity_min).passed


def test_s9_edit_without_image_returns_none(settings, inspection):
    fake = FakeGenai(no_image_response())
    assert asyncio.run(edit(fixture("car_night.jpg"), inspection, Gemini(settings, client=fake))) is None
    assert guards.spend.used("edit") == 1


def test_s9_unreadable_padded_output_returns_none():
    f = frame(fixture("car_night.jpg"))
    assert unframe(b"garbage", f) is None


def test_s5_no_plate_visible_says_do_not_add_one(inspection):
    # Live run: the model invented a plate on a car that had none.
    no_plate = inspection.model_copy(update={"car_identity": inspection.car_identity.model_copy(update={"plate_visible": False})})
    assert "do not add one" in build_prompt(no_plate)
    assert "do not add one" not in build_prompt(inspection)  # BASE has a visible plate
