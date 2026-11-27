"""Vision inspection (§4): is it a car, is the photo usable, what's damaged.

Schema from docs/PRESERVATION_RULES.md §4. `car_identity` is reused by the
AI judge (§6.1). `decide()` maps an inspection to a §9 stop or a go-ahead.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app import replies
from app.pipeline.gemini import Gemini


class Issue(BaseModel):
    type: str  # e.g. "scratch", "dent", "dirt", "faded headlight"
    location: str  # e.g. "rear left door"
    severity: Literal["minor", "moderate", "severe"]


class CarIdentity(BaseModel):
    make_guess: str
    colour: str
    body_style: str
    plate_visible: bool


class Inspection(BaseModel):
    is_car: bool
    view: Literal["exterior", "interior", "partial", "unclear"]
    usable: bool
    issues: list[Issue]
    too_severe: bool
    reason: str
    car_identity: CarIdentity


PROMPT = """You inspect a single photo for a car refurbishment preview service. Answer ONLY with JSON for the given schema.

Fields:
- is_car: true only if the main subject is a real car (not a toy, drawing, screenshot of a car ad, motorbike or truck cab interior).
- view: "exterior" if most of the car's outside is visible; "interior" if taken inside the car; "partial" if it's a close-up of part of the outside (one door, a bumper corner, a headlight); "unclear" if you can't tell what part of the car this is.
- usable: true if the photo is sharp enough and well enough lit to see the damage clearly. A close-up of the damaged area IS usable. false if it is blurry, too dark, overexposed, or the damaged area is cut off or hidden.
  You must be able to actually see the paint surface to judge it. Night shots, heavy shadow, or a car that is small and far away in the frame: usable=false, even if the car is recognisable. Never conclude "no damage" from a photo where you can't see the paint clearly.
- issues: every visible cosmetic problem that a refurbishment could fix. Allowed types: scratch, swirl marks, dent, scuffed bumper, cracked bumper paint, dirt, mud, water spots, faded headlight, yellowed headlight, oxidised paint, dull trim, dirty wheels, flat tyre (a deflated or punctured tyre that is still on the rim). Give a short location (e.g. "front bumper, left side") and a severity. List each panel separately: damage on two doors is two issues ("front door, left side" and "rear door, left side"), never one issue naming both. Do NOT list things that are not damage (stickers, aftermarket parts, reflections, the colour). Empty list if the car looks clean and undamaged.
- too_severe: true for damage a photo preview can't honestly fix: structural or crash damage, crushed, torn or missing panels, a bumper pulled away from the body or hanging loose, panel gaps from an impact, broken or cracked headlight / tail light housings, a tyre that is torn, shredded or off the rim, a bent or broken wheel, broken or missing glass, deployed airbags, fire damage, flood damage, rust holes.
  IMPORTANT: if you see ANY damage that is not one of the allowed issue types above, set too_severe=true and name it in reason. Never leave damage out just because it has no matching type.
  BUT severity is not structure. Scratches, scraped or missing paint, scuffs and dents on a panel that is still in its normal place and shape are cosmetic bodywork and NOT too_severe, however large or deep: a long creased dent across a door with heavy scratches is a "dent" + "scratch" with severity "severe", not too_severe. Only call it structural when a panel is crushed or folded out of shape, torn, missing, pushed in so the door or panel no longer lines up, or when something on the list above is broken.
- reason: one short plain sentence a car owner would understand. If too_severe, name the damage (e.g. "the front end is crushed"). Otherwise summarise what you found.
- car_identity: make_guess (brand, or "unknown"), colour (specific, e.g. "metallic dark blue"), body_style (e.g. "hatchback", "sedan", "SUV"), plate_visible (true if a number plate is readable or clearly visible).

Be conservative: when unsure whether the photo is usable, say usable=false."""


async def inspect(image: bytes, mime: str, gemini: Gemini) -> Inspection:
    """One vision call (charged by the gateway). Raises ModelOutputInvalid on bad JSON."""
    return await gemini.vision_json([(image, mime)], PROMPT, Inspection)


@dataclass(frozen=True)
class Verdict:
    proceed: bool
    code: str  # for logs and tests
    reply: str | None = None  # §9 reply when we stop


def decide(i: Inspection) -> Verdict:
    """Map an inspection to a §9 stop or go-ahead. Order matters: most basic problem first."""
    if not i.is_car:
        return Verdict(False, "not_car", replies.NOT_CAR)
    if i.view == "interior":
        return Verdict(False, "interior", replies.INTERIOR)
    # Close-ups ("partial") are fine: users photograph the damage (DECISIONS.md 2026-11-27).
    if not i.usable or i.view == "unclear":
        return Verdict(False, "unusable", replies.BLURRY)
    if i.too_severe:
        reason = replies.clean_model_text(i.reason) or "the damage is extensive"
        return Verdict(False, "too_severe", replies.TOO_SEVERE.format(reason=reason[0].lower() + reason[1:]))
    if not i.issues:
        return Verdict(False, "no_damage", replies.NO_DAMAGE)  # §9: no edit call
    return Verdict(True, "fixable")
