"""User-facing reply copy (§9, §6.3, §7). Short, no em dashes.

Single source so tests can check every string against the copy rules.
"""

import re

from app.textsafe import mask_numbers

NOT_IMAGE = "Send me a photo of your car and I'll show you how it could look after refurbishment."
UNREADABLE = "I couldn't read that photo. Send it as a normal JPEG or PNG photo."
ERROR = "Something went wrong on my side, please send the photo again in a minute."
PAUSED = "Previews are paused for now, please try again later."

NOT_CAR = "That doesn't look like a car. Send a photo of the outside of your car."
BLURRY = "The photo is too blurry or dark for a reliable preview. Try one in good light where the damage is clearly visible."
INTERIOR = "I can only preview exterior repairs right now. Send a photo of the outside of the car."
TOO_SEVERE = (
    "This looks like major damage ({reason}). A realistic preview isn't possible from a photo, "
    "a body shop inspection is the right next step."
)
NO_DAMAGE = "Your car already looks in good shape, I didn't find anything to fix."
ONE_AT_A_TIME = "One photo at a time, working on your first one."
RATE_LIMITED = "You've sent a lot of photos this hour. Please try again a bit later."
WORKING = "Got it, working on your preview (~30 sec)."
# §6.3. Not "try a clearer photo": live failures were the edit model reframing
# or redrawing the car, not photo quality (DECISIONS.md 2026-11-28).
NOT_CONFIDENT = (
    "I couldn't make a preview I'm confident keeps your car exactly as it is, so I didn't send one. "
    "You can try again, or send another photo of the damage."
)
# §9: every attempt came back without an image. Seen: IMAGE_RECITATION on a photo from the web.
NO_EDIT = (
    "The image model wouldn't edit this photo. Photos taken from the internet are sometimes blocked, "
    "one you took yourself works best."
)
DISCLAIMER = "This is an AI preview, not a guaranteed repair result."

ECHO_CAPTION = "Test mode: here is your photo back. Refurb previews are coming soon."

# Follow-ups (§2): buttons under a preview or refusal, and plain-text commands.
HELP = (
    "Send a photo of your car's damage (scratches, dents, mud, faded lights, a flat tyre) and I'll show it refurbished. "
    "After a preview, tap Try again or ask for just the after photo."
)
NOTHING_RECENT = "I don't have a recent photo from you anymore. Send the photo again and I'll make a new preview."
NO_AFTER = "I don't have a finished preview to send on its own. Send a photo, or tap Try again."
AFTER_CAPTION = "The after photo on its own. This is an AI preview, not a guaranteed repair result."
BTN_RETRY = ("retry", "Try again")
BTN_AFTER = ("after_only", "Just the after photo")

ALL = [v for k, v in dict(globals()).items() if k.isupper() and isinstance(v, str)]

_WORDS = {
    "retry": {"again", "retry", "try again", "redo", "one more", "another"},
    "after_only": {"after", "just after", "after only", "only after", "just the after photo", "single", "only the after photo"},
    "help": {"hi", "hello", "hey", "help", "start", "menu", "how", "how does this work", "?"},
}


def intent(text: str | None, reply_id: str | None) -> str | None:
    """Map a button tap or a short text to 'retry', 'after_only' or 'help' (no model call)."""
    if reply_id in ("retry", "after_only"):
        return reply_id
    words = " ".join("".join(c for c in (text or "").lower() if c.isalnum() or c in " ?").split())
    for name, options in _WORDS.items():
        if words in options:
            return name
    return None

# §6.3 specific refusal: say what went wrong in plain words. Keys are the
# verify failure keys (app/pipeline/verify.RETRY_HINTS). Order = priority.
FAILURE_REASONS = {
    "framing": "kept changing the framing of your photo",
    "same_angle": "kept changing the camera angle",
    "same_shape": "changed the shape of the car",
    "same_make_model": "changed the car itself",
    "same_colour": "changed the paint colour",
    "same_wheels": "changed the wheels",
    "same_plate": "changed or added a number plate",
    "same_background": "changed the background",
    "new_artifacts": "added things that aren't on your car",
    "repairs_done": "didn't fully repair all of the damage",
    "unchanged": "didn't visibly repair the damage",
    "judge_invalid": "couldn't be checked properly",
}
FRAMING_TIP = "A photo taken straight on, with the damaged area well inside the frame, usually works better."
DEFAULT_TIP = "You can try again, or send another photo of the damage."
NOT_CONFIDENT_SPECIFIC = "I couldn't make a preview I trust, so I didn't send one. The AI {reason}. {tip}"
ALL += [*FAILURE_REASONS.values(), FRAMING_TIP, DEFAULT_TIP, NOT_CONFIDENT_SPECIFIC]


def not_confident(
    failed: list[str] | tuple[str, ...], artifacts: list[str] | None = None, unrepaired: list[str] | None = None
) -> str:
    """§6.3 refusal naming the main reason of the last attempt, in the judge's own words when it gave some.

    `artifacts`: the judge's new_artifacts. `unrepaired`: fix-list items it saw still damaged
    (e.g. "dirt on the front wheel"). Model text is cleaned and masked first. Falls back to
    the fixed reason, then to the generic copy.
    """
    key = next((k for k in FAILURE_REASONS if k in failed), None)
    if key is None:
        return NOT_CONFIDENT
    tip = FRAMING_TIP if key in ("framing", "same_angle") else DEFAULT_TIP
    reason = FAILURE_REASONS[key]
    if key == "new_artifacts" and artifacts:
        found = _model_list(artifacts)
        if found:
            reason = f"changed things it shouldn't have: {found}"
    elif key == "repairs_done" and unrepaired:
        found = _model_list(unrepaired)
        if found:
            reason = f"didn't fully repair the {found}"
    return NOT_CONFIDENT_SPECIFIC.format(reason=reason, tip=tip)


# Judge wording that reads oddly to a car owner.
_JARGON = re.compile(
    r"\b(without authori[sz]ation|not (specified|listed|requested) (in|on) (the )?fix list|"
    r"not in the fix list|unauthori[sz]ed|unrequested|unprompted|unspecified)\b",
    re.IGNORECASE,
)


def _model_list(items: list[str], limit: int = 2) -> str:
    """Up to `limit` model-written items as one short, safe clause."""
    cleaned = []
    for item in items[:limit]:
        text = mask_numbers(clean_model_text(_JARGON.sub("", item), 70))
        text = " ".join(text.split()).strip(" ,;:")
        if text:
            cleaned.append(text[0].lower() + text[1:])
    return ", ".join(cleaned)


def clean_model_text(text: str, limit: int = 120) -> str:
    """Make model-written text safe to show a user: one line, no em dashes, capped."""
    one_line = " ".join((text or "").split())
    one_line = one_line.replace("—", ",").replace("–", "-")
    one_line = one_line.rstrip(".")
    return one_line if len(one_line) <= limit else one_line[: limit - 3].rstrip() + "..."
