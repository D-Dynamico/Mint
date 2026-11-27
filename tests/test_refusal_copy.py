"""§6.3 refusal in the judge's own words: specific, cleaned, masked, with fallbacks."""

from app import replies
from tests.test_followups import on  # noqa: F401 (fixture)
from tests.test_pipeline import EDIT_OK, inspection, judge, run


def test_s6_3_artifacts_named_in_the_refusal():
    msg = replies.not_confident(["new_artifacts"], ["Removed roof antenna", "Added passenger side mirror"])
    assert "removed roof antenna, added passenger side mirror" in msg


def test_s6_3_at_most_two_artifacts():
    msg = replies.not_confident(["new_artifacts"], ["a one", "b two", "c three"])
    assert "a one, b two" in msg and "c three" not in msg


def test_s6_3_judge_jargon_stripped():
    msg = replies.not_confident(["new_artifacts"], ["Debris removed from roof without authorization"])
    assert "debris removed from roof" in msg and "authori" not in msg
    msg = replies.not_confident(["new_artifacts"], ["cleaned windows not specified in fix list"])
    assert "fix list" not in msg


def test_s11_plates_masked_in_the_refusal():
    msg = replies.not_confident(["new_artifacts"], ["plate MH12AB1234 added"])
    assert "MH12AB1234" not in msg and "***" in msg


def test_s6_3_unrepaired_items_named():
    msg = replies.not_confident(["repairs_done"], None, ["dirt on the front wheel, left side"])
    assert "didn't fully repair the dirt on the front wheel, left side" in msg


def test_s6_3_falls_back_to_fixed_reason_without_details():
    assert "added things that aren't on your car" in replies.not_confident(["new_artifacts"], [])
    assert "didn't fully repair all of the damage" in replies.not_confident(["repairs_done"], None, [])
    assert replies.not_confident([]) == replies.NOT_CONFIDENT


def test_s6_3_dynamic_refusal_follows_copy_rules():
    msg = replies.not_confident(["new_artifacts"], ["x " * 200, "y — z"])
    assert "—" not in msg and len(msg) < 400 and "\n" not in msg


def test_s6_3_worker_uses_judge_words(on):  # noqa: F811
    bad = judge(new_artifacts=["Removed roof antenna"])
    wa, _ = run(on, inspection(), EDIT_OK, bad, EDIT_OK, bad)
    assert "removed roof antenna" in wa.texts()[-1]


def test_s6_3_worker_names_the_unrepaired_panel(on):  # noqa: F811
    still = judge(repairs=[{"item": 1, "damage_still_visible": True}])
    wa, _ = run(on, inspection(), EDIT_OK, still, EDIT_OK, still)
    assert "didn't fully repair the scratch on the rear left door" in wa.texts()[-1]
