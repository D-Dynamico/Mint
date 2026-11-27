"""§7 before/after composition and caption."""

import io

from PIL import Image

from app import replies
from app.pipeline.compose import CAPTION_LIMIT, MAX_BYTES, MAX_SIDE, caption, compose
from app.pipeline.images import prepare
from app.pipeline.inspect import Inspection
from tests.conftest import FIXTURES
from tests.test_inspect import BASE


def photo(name="dent.jpg"):
    return prepare((FIXTURES / "cars" / name).read_bytes())[0]


def test_s7_side_by_side_wider_than_two_photos():
    p = photo()
    out = Image.open(io.BytesIO(compose(p, p)))
    w, h = Image.open(io.BytesIO(p)).size
    assert out.format == "JPEG" and out.width > 2 * w and out.height > h


def test_s7_after_resized_to_before():
    p = photo()
    small = io.BytesIO()
    Image.open(io.BytesIO(p)).resize((360, 270)).save(small, "PNG")
    out = Image.open(io.BytesIO(compose(p, small.getvalue())))
    assert out.width > 2 * 720  # both halves at the original's size


def test_s7_long_side_capped_and_under_5mb():
    p = photo("crushed.jpg")  # 1600 wide -> 3212 side by side
    data = compose(p, p)
    assert max(Image.open(io.BytesIO(data)).size) <= MAX_SIDE and len(data) <= MAX_BYTES


def test_s7_caption_lists_fixes_then_disclaimer():
    c = caption(Inspection.model_validate(BASE))
    assert "scratch, rear left door" in c
    assert c.endswith(replies.DISCLAIMER)
    assert "—" not in c


def test_s7_caption_under_whatsapp_limit_with_many_issues():
    many = [{"type": "scratch" * 5, "location": "door " * 20, "severity": "minor"}] * 40
    c = caption(Inspection.model_validate({**BASE, "issues": many}))
    assert len(c) <= CAPTION_LIMIT and "and more" in c and c.endswith(replies.DISCLAIMER)
