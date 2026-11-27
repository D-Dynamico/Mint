"""§4 inspection schema and §9 decision mapping."""

import asyncio
import json

import pytest

from app import replies
from app.pipeline.gemini import Gemini, ModelOutputInvalid
from app.pipeline.inspect import Inspection, decide, inspect
from tests.fakes import FakeGenai, text_response

BASE = {
    "is_car": True,
    "view": "exterior",
    "usable": True,
    "issues": [{"type": "scratch", "location": "rear left door", "severity": "minor"}],
    "too_severe": False,
    "reason": "Light scratches on the rear left door.",
    "car_identity": {"make_guess": "Maruti Suzuki", "colour": "pearl white", "body_style": "hatchback", "plate_visible": True},
}


def insp(**changes) -> Inspection:
    return Inspection.model_validate({**BASE, **changes})


def test_s4_inspect_parses_model_json(settings):
    fake = FakeGenai(text_response(json.dumps(BASE)))
    out = asyncio.run(inspect(b"img", "image/jpeg", Gemini(settings, client=fake)))
    assert out.car_identity.colour == "pearl white"
    assert fake.calls[0].config.response_schema is Inspection


def test_s4_bad_view_value_is_invalid(settings):
    fake = FakeGenai(text_response(json.dumps({**BASE, "view": "aerial"})))
    with pytest.raises(ModelOutputInvalid):
        asyncio.run(inspect(b"img", "image/jpeg", Gemini(settings, client=fake)))


def test_s4_missing_identity_is_invalid(settings):
    bad = {k: v for k, v in BASE.items() if k != "car_identity"}
    fake = FakeGenai(text_response(json.dumps(bad)))
    with pytest.raises(ModelOutputInvalid):
        asyncio.run(inspect(b"img", "image/jpeg", Gemini(settings, client=fake)))


def test_s4_fixable_proceeds():
    v = decide(insp())
    assert v.proceed and v.reply is None


def test_s4_usable_close_up_proceeds():
    # A sharp close-up of a dented door is what users actually send.
    assert decide(insp(view="partial")).proceed


@pytest.mark.parametrize(
    "changes, code, reply",
    [
        ({"is_car": False}, "not_car", replies.NOT_CAR),
        ({"view": "interior"}, "interior", replies.INTERIOR),
        ({"usable": False}, "unusable", replies.BLURRY),
        ({"view": "partial", "usable": False}, "unusable", replies.BLURRY),
        ({"view": "unclear"}, "unusable", replies.BLURRY),
        ({"issues": []}, "no_damage", replies.NO_DAMAGE),
    ],
)
def test_s9_stop_cases(changes, code, reply):
    v = decide(insp(**changes))
    assert not v.proceed and v.code == code and v.reply == reply


def test_s9_not_car_wins_over_everything():
    assert decide(insp(is_car=False, view="interior", usable=False, too_severe=True)).code == "not_car"


def test_s9_too_severe_names_the_damage():
    v = decide(insp(too_severe=True, reason="The front end is crushed."))
    assert v.code == "too_severe" and not v.proceed
    assert v.reply.startswith("This looks like major damage (the front end is crushed).")


def test_s9_too_severe_reason_is_cleaned():
    v = decide(insp(too_severe=True, reason="Roof caved in — pillars bent\n" + "x" * 300))
    assert "—" not in v.reply and "\n" not in v.reply
    assert len(v.reply) < 300


def test_s9_too_severe_empty_reason_has_fallback():
    assert "(the damage is extensive)" in decide(insp(too_severe=True, reason="  ")).reply
