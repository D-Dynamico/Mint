"""§6.1 AI judge and §6 overall verify(). Fake Gemini, real fixture photos."""

import asyncio
import io
import json

import pytest
from PIL import Image

from app import guards
from app.guards import CapReached
from app.pipeline.gemini import Gemini, GeminiError
from app.pipeline.images import prepare
from app.pipeline.inspect import Inspection
from app.pipeline.verify import (
    IDENTITY_FIELDS,
    RETRY_HINTS,
    Judgement,
    build_judge_prompt,
    judge,
    judge_failures,
    verify,
)
from tests.conftest import FIXTURES
from tests.fakes import FakeGenai, text_response
from tests.test_inspect import BASE as INSPECTION

GOOD = {
    "differences": ["scratch on rear left door is gone"],
    "same_make_model": True,
    "same_shape": True,
    "same_colour": True,
    "same_wheels": True,
    "same_plate": True,
    "same_angle": True,
    "same_background": True,
    "issues_fixed": ["scratch removed from rear left door"],
    "repairs": [{"item": 1, "damage_still_visible": False}],
    "new_artifacts": [],
}


def j(**changes) -> Judgement:
    return Judgement.model_validate({**GOOD, **changes})


@pytest.fixture(scope="module")
def photo():
    data, _ = prepare((FIXTURES / "cars" / "scratches.jpg").read_bytes())
    return data


@pytest.fixture(scope="module")
def edited():
    """A real paid edit of scratches.jpg (passes §6.2: not unchanged, same framing)."""
    return (FIXTURES / "calibration" / "scratches_gate1.jpg").read_bytes()


@pytest.fixture
def inspection():
    return Inspection.model_validate(INSPECTION)


def run_verify(settings, original, edited, *responses, inspection=None):
    fake = FakeGenai(*responses)
    insp = inspection or Inspection.model_validate(INSPECTION)
    out = asyncio.run(verify(original, edited, "image/jpeg", insp, Gemini(settings, client=fake), settings))
    return out, fake


# --- judge_failures: the §6.1 pass rule, computed by us ---


def test_s6_1_all_true_passes():
    assert judge_failures(j()) == []


@pytest.mark.parametrize("field", IDENTITY_FIELDS)
def test_s6_1_any_identity_false_fails(field):
    assert judge_failures(j(**{field: False})) == [field]


@pytest.mark.parametrize("field", ["same_wheels", "same_plate"])
def test_s6_1_null_where_not_visible_passes(field):
    assert judge_failures(j(**{field: None})) == []


def test_s6_1_new_artifacts_fail_even_if_identity_all_true():
    assert judge_failures(j(new_artifacts=["extra badge on the boot"])) == ["new_artifacts"]


def test_s6_1_model_pass_field_is_ignored():
    # A model saying "pass": true must not override a failed field.
    out = Judgement.model_validate({**GOOD, "same_colour": False, "pass": True})
    assert judge_failures(out) == ["same_colour"]


@pytest.mark.parametrize("field", ["same_make_model", "same_shape", "same_colour", "same_angle", "same_background"])
def test_s6_1_null_not_allowed_for_always_visible_fields(field):
    with pytest.raises(ValueError):
        Judgement.model_validate({**GOOD, field: None})


def test_s6_3_every_failure_has_a_retry_hint():
    for key in (*IDENTITY_FIELDS, "new_artifacts", "framing", "judge_invalid"):
        assert RETRY_HINTS[key] and "—" not in RETRY_HINTS[key]


# --- prompt and call ---


def test_s6_1_prompt_carries_fix_list_and_identity(inspection):
    p = build_judge_prompt(inspection)
    assert "scratch on rear left door" in p
    assert "pearl white hatchback" in p and "Maruti Suzuki" in p and "plate visible" in p


def test_s6_1_judge_sends_before_then_after(settings, inspection):
    fake = FakeGenai(text_response(json.dumps(GOOD)))
    asyncio.run(judge(b"BEFORE", b"AFTER", "image/png", inspection, Gemini(settings, client=fake)))
    call = fake.calls[0]
    assert call.model == "test-vision-model" and call.config.response_schema is Judgement
    blobs = [p.inline_data for p in call.contents if getattr(p, "inline_data", None)]
    assert [(b.data, b.mime_type) for b in blobs] == [(b"BEFORE", "image/jpeg"), (b"AFTER", "image/png")]
    assert guards.spend.used("vision") == 1


# --- verify(): similarity AND judge ---


def test_s6_pass_needs_both(settings, photo, edited):
    out, fake = run_verify(settings, photo, edited, text_response(json.dumps(GOOD)))
    assert out.passed and out.failed == () and out.judgement is not None
    assert len(fake.calls) == 1


def test_s6_judge_fail_fails_even_if_similarity_passes(settings, photo, edited):
    out, _ = run_verify(settings, photo, edited, text_response(json.dumps({**GOOD, "same_wheels": False})))
    assert out.similarity.passed and not out.passed
    assert out.failed == ("same_wheels",)
    assert out.retry_hints == ["the wheels changed, keep the original wheels exactly"]


def test_s6_2_similarity_fail_fails_even_if_judge_would_pass_and_skips_judge(settings, photo):
    mirrored = io.BytesIO()
    Image.open(io.BytesIO(photo)).transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(mirrored, "JPEG")
    out, fake = run_verify(settings, photo, mirrored.getvalue(), text_response(json.dumps(GOOD)))
    assert not out.passed and out.failed == ("framing",)
    assert fake.calls == [] and guards.spend.used("vision") == 0  # no money spent on a known fail


@pytest.mark.parametrize("bad", ["not json", '{"same_colour": true}', json.dumps({**GOOD, "same_angle": "maybe"})])
def test_s6_1_invalid_judge_json_is_a_fail(settings, photo, edited, bad):
    out, _ = run_verify(settings, photo, edited, text_response(bad))
    assert not out.passed and out.failed == ("judge_invalid",) and out.judgement is None


def test_s6_1_gemini_error_propagates_not_a_silent_pass(settings, photo, edited):
    from google.genai import errors

    err = errors.ServerError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}})
    with pytest.raises(GeminiError):
        run_verify(settings, photo, edited, err)


def test_s8_4_judge_respects_vision_cap(settings, photo, edited):
    s = settings.model_copy(update={"daily_vision_cap": 0})
    with pytest.raises(CapReached):
        run_verify(s, photo, edited, text_response(json.dumps(GOOD)))


def test_s6_2_unchanged_edit_fails_without_judge_call(settings, photo):
    out, fake = run_verify(settings, photo, photo, text_response(json.dumps(GOOD)))
    assert not out.passed and out.failed == ("unchanged",) and fake.calls == []
    assert out.retry_hints == [RETRY_HINTS["unchanged"]]


def test_s6_1_repairs_not_done_fails_even_if_identity_all_true():
    # gate5: judge noted "dent was not repaired" but every identity field was true.
    assert judge_failures(j(repairs=[{"item": 1, "damage_still_visible": True}]), 1) == ["repairs_done"]
    assert RETRY_HINTS["repairs_done"]


def test_s6_1_second_panel_half_repaired_fails():
    # Live: rear door repaired, front door still scratched, single yes/no passed it.
    two = [{"item": 1, "damage_still_visible": False}, {"item": 2, "damage_still_visible": True}]
    assert judge_failures(j(repairs=two), 2) == ["repairs_done"]


def test_s6_1_missing_answer_for_an_item_fails():
    assert judge_failures(j(repairs=[{"item": 1, "damage_still_visible": False}]), 2) == ["repairs_done"]


def test_s6_1_all_items_repaired_passes():
    two = [{"item": 1, "damage_still_visible": False}, {"item": 2, "damage_still_visible": False}]
    assert judge_failures(j(repairs=two), 2) == []


def test_s6_1_judge_prompt_numbers_fix_items():
    insp = Inspection.model_validate({**INSPECTION, "issues": [
        {"type": "dent", "location": "rear door, left side", "severity": "severe"},
        {"type": "scratch", "location": "front door, left side", "severity": "severe"}]})
    p = build_judge_prompt(insp)
    assert "1. dent on rear door, left side" in p and "2. scratch on front door, left side" in p
