"""Make model-written text safe to log (§11)."""

import re

_DIGITS = re.compile(r"\b\w*\d\w*\d\w*\d\w*\b")  # any word with 3+ digits: plates, phone numbers


def mask_numbers(text: str) -> str:
    """The judge may quote a number plate ("plate MH12AB1234 added"): mask it."""
    return _DIGITS.sub("***", text)
