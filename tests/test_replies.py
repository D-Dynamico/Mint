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
