"""Copy rules from CLAUDE.md: short, no em dashes, disclaimer exists."""

import pytest

from app import replies


@pytest.mark.parametrize("text", replies.ALL)
def test_s9_copy_has_no_em_dashes(text):
    assert "—" not in text


@pytest.mark.parametrize("text", replies.ALL)
def test_s9_copy_is_short(text):
    assert len(text) <= 200


def test_s7_disclaimer_wording():
    assert replies.DISCLAIMER == "This is an AI preview, not a guaranteed repair result."


def test_clean_model_text():
    assert replies.clean_model_text("  a — b\n c. ") == "a , b c"
    assert len(replies.clean_model_text("x" * 500, limit=50)) == 50


# --- §6.3 specific refusal ---

from app.pipeline.verify import RETRY_HINTS  # noqa: E402


def test_s6_3_every_failure_key_has_a_plain_reason():
    for key in RETRY_HINTS:
        assert key in replies.FAILURE_REASONS, key


def test_s6_3_refusal_names_the_main_reason_with_fitting_tip():
    msg = replies.not_confident(["framing"])
    assert "framing" in msg and replies.FRAMING_TIP in msg
    msg = replies.not_confident(["same_plate", "new_artifacts"])
    assert "number plate" in msg and replies.DEFAULT_TIP in msg  # priority: plate before artifacts


def test_s6_3_unknown_or_empty_failure_falls_back_to_generic():
    assert replies.not_confident([]) == replies.NOT_CONFIDENT
    assert replies.not_confident(["something_new"]) == replies.NOT_CONFIDENT


def test_s6_3_specific_refusals_follow_copy_rules():
    for key in replies.FAILURE_REASONS:
        msg = replies.not_confident([key])
        assert "\u2014" not in msg and len(msg) < 300
