"""§6.2 deterministic similarity check, on real fixture photos with synthetic edits.

Local changes (what a refurbish does) must pass; framing changes must fail.
"""

import io

import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.config import Settings
from app.pipeline.images import prepare
from app.pipeline.verify import Similarity, similarity
from tests.conftest import FIXTURES

CARS = FIXTURES / "cars"


def jpeg(img, quality=90):
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


@pytest.fixture(scope="module", params=["dent.jpg", "scratches.jpg", "muddy_car.jpg"])
def photo(request):
    data, _ = prepare((CARS / request.param).read_bytes())
    return data, Image.open(io.BytesIO(data)).convert("RGB")


@pytest.fixture
def minimum(settings):
    return settings.similarity_min


# --- local changes: must pass ---


def test_s6_2_identical_passes_near_one(photo, minimum):
    data, _ = photo
    r = similarity(data, data, minimum)
    assert r.passed and r.reason == "ok" and r.score > 0.999


def test_s6_2_reencoded_passes(photo, minimum):
    data, img = photo
    assert similarity(data, jpeg(img, 70), minimum).passed


def test_s6_2_small_repaired_patch_passes(photo, minimum):
    data, img = photo
    w, h = img.size
    ImageDraw.Draw(img := img.copy()).rectangle([w * 0.4, h * 0.4, w * 0.6, h * 0.6], fill=(120, 120, 120))
    assert similarity(data, jpeg(img), minimum).passed


def test_s6_2_smoothed_region_passes(photo, minimum):
    data, img = photo
    w, h = img.size
    box = (int(w * 0.3), int(h * 0.3), int(w * 0.7), int(h * 0.7))
    out = img.copy()
    out.paste(img.crop(box).filter(ImageFilter.GaussianBlur(6)), box)
    assert similarity(data, jpeg(out), minimum).passed


def test_s6_2_same_ratio_different_size_resized_and_passes(photo, minimum):
    data, img = photo
    r = similarity(data, jpeg(img.resize((img.width // 2, img.height // 2))), minimum)
    assert r.passed and r.score is not None


def test_s6_2_ratio_within_2_percent_is_compared_not_rejected(photo, minimum):
    data, img = photo
    out = img.resize((int(img.width * 0.99), img.height))  # 1% squeeze
    r = similarity(data, jpeg(out), minimum)
    assert r.reason != "aspect_ratio" and r.score is not None


# --- framing / structure changes: must fail ---


def test_s6_2_aspect_ratio_change_fails(photo, minimum):
    data, img = photo
    w, h = img.size
    cropped = img.crop((0, 0, int(w * 0.9), h))  # 10% narrower: a crop
    r = similarity(data, jpeg(cropped), minimum)
    assert r == Similarity(False, "aspect_ratio")


def test_s6_2_aspect_ratio_change_fails_even_if_content_identical(photo):
    # Mutation check: skipping the ratio check would let this pass at minimum=0.
    data, img = photo
    stretched = img.resize((int(img.width * 1.05), img.height))
    assert similarity(data, jpeg(stretched), 0.0).reason == "aspect_ratio"


@pytest.mark.parametrize("change", ["shift", "zoom", "mirror"])
def test_s6_2_framing_change_fails(photo, minimum, change):
    data, img = photo
    w, h = img.size
    if change == "shift":
        s = int(w * 0.08)
        out = Image.new("RGB", (w, h))
        out.paste(img.crop((s, 0, w, h)), (0, 0))
        out.paste(img.crop((0, 0, s, h)), (w - s, 0))
    elif change == "zoom":
        out = img.crop((int(w * 0.05), int(h * 0.05), int(w * 0.95), int(h * 0.95))).resize((w, h))
    else:
        out = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    r = similarity(data, jpeg(out), minimum)
    assert not r.passed and r.reason == "below_min" and r.score < minimum


def test_s6_2_different_car_fails(minimum):
    a, _ = prepare((CARS / "crushed.jpg").read_bytes())
    b, _ = prepare((CARS / "all_mix.jpg").read_bytes())
    assert not similarity(a, b, minimum).passed


def test_s6_2_unreadable_output_fails(photo, minimum):
    data, _ = photo
    assert similarity(data, b"not an image", minimum) == Similarity(False, "unreadable")


def test_s6_2_threshold_comes_from_config(photo):
    data, img = photo
    edited = jpeg(img, 70)
    assert similarity(data, edited, 0.5).passed
    assert not similarity(data, edited, 0.99999).passed


def test_s6_2_similarity_min_validated(settings):
    with pytest.raises(ValueError, match="similarity_min"):
        Settings(_env_file=None, **{**settings.model_dump(), "similarity_min": 1.5})


def test_s6_2_unchanged_output_fails_as_nothing_repaired(photo, settings):
    # Live judge check: an unchanged photo passed verify() and the judge claimed a fix.
    data, img = photo
    r = similarity(data, jpeg(img, 90), settings.similarity_min, settings.similarity_max)
    assert r.passed is False and r.reason == "unchanged" and r.score >= settings.similarity_max


def test_s6_2_real_edit_scores_sit_between_min_and_max(settings):
    # Real paid edits (fixtures/calibration) must not trip either bound.
    import json

    cal = FIXTURES / "calibration"
    for item in json.loads((cal / "labels.json").read_text(encoding="utf-8")):
        original, _ = prepare((CARS / item["original"]).read_bytes())
        r = similarity(original, (cal / item["edited"]).read_bytes(), settings.similarity_min, settings.similarity_max)
        assert r.reason == "ok", (item["edited"], r)


# --- edge check: content changed at the frame edge (redrawn car, invented wheel) ---

import json as _json  # noqa: E402

CAL = FIXTURES / "calibration"
LABELS = _json.loads((CAL / "labels.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("item", LABELS, ids=[i["edited"] for i in LABELS])
def test_s6_2_edge_check_on_real_edits(item, settings):
    # Redrawn-car failures (a wheel invented at the right edge) fail the edge
    # check; every good or borderline edit passes it. The red-light failure is
    # not at an edge: that one is the judge's job.
    original, _ = prepare((CARS / item["original"]).read_bytes())
    r = similarity(original, (CAL / item["edited"]).read_bytes(), settings.similarity_min, settings.similarity_max, settings.edge_similarity_min)
    if item["edge_fail"]:
        assert r.reason == "edge_changed" and r.edge_score < settings.edge_similarity_min
    else:
        assert r.passed, (item["edited"], r)


def test_s6_2_change_at_frame_edge_fails_edge_check(photo, settings):
    data, img = photo
    w, h = img.size
    out = img.copy()
    ImageDraw.Draw(out).ellipse([w * 0.9, h * 0.6, w * 1.1, h * 1.0], fill=(15, 15, 15))  # a "wheel" appears at the edge
    r = similarity(data, jpeg(out), settings.similarity_min, settings.similarity_max, settings.edge_similarity_min)
    assert r.reason == "edge_changed"


def test_s6_2_same_change_in_the_middle_passes_edge_check(photo, settings):
    data, img = photo
    w, h = img.size
    out = img.copy()
    ImageDraw.Draw(out).rectangle([w * 0.4, h * 0.4, w * 0.6, h * 0.6], fill=(120, 120, 120))  # a repaired patch
    r = similarity(data, jpeg(out), settings.similarity_min, None, settings.edge_similarity_min)  # isolate the edge check
    assert r.reason == "ok"
