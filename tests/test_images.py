"""Image preparation: rotation, downscale, metadata stripping, unreadable input."""

import io

import pytest
from PIL import Image

from app.pipeline.images import MAX_SIDE, UnreadableImage, prepare
from tests.conftest import FIXTURES


def make_jpeg(w, h, exif=None, colour=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, format="JPEG", exif=exif or b"")
    return buf.getvalue()


def open_(data):
    return Image.open(io.BytesIO(data))


def test_s4_large_photo_downscaled_keeping_aspect():
    out, mime = prepare(make_jpeg(4000, 3000))
    img = open_(out)
    assert mime == "image/jpeg" and img.size == (MAX_SIDE, 1200)


def test_s4_small_photo_not_upscaled():
    assert open_(prepare(make_jpeg(800, 600))[0]).size == (800, 600)


def test_s4_exif_rotation_applied():
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90 CW
    out, _ = prepare(make_jpeg(400, 300, exif=exif.tobytes()))
    assert open_(out).size == (300, 400)


def test_s11_metadata_stripped():
    exif = Image.Exif()
    exif[0x010F] = "SecretPhoneMaker"  # Make
    exif[0x8825] = {1: "N"}  # GPS IFD pointer
    out, _ = prepare(make_jpeg(400, 300, exif=exif.tobytes()))
    assert b"SecretPhoneMaker" not in out
    assert len(open_(out).getexif()) == 0


def test_s4_png_with_alpha_becomes_jpeg():
    buf = io.BytesIO()
    Image.new("RGBA", (300, 200), (0, 0, 0, 0)).save(buf, format="PNG")
    out, mime = prepare(buf.getvalue())
    assert mime == "image/jpeg" and open_(out).mode == "RGB"


@pytest.mark.parametrize("data", [b"", b"not an image", b"\xff\xd8\xff\xe0truncated"])
def test_s9_unreadable_raises(data):
    with pytest.raises(UnreadableImage):
        prepare(data)


def test_s9_animated_gif_rejected():
    frames = [Image.new("RGB", (50, 50), c) for c in [(255, 0, 0), (0, 255, 0)]]
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:])
    with pytest.raises(UnreadableImage):
        prepare(buf.getvalue())


def test_s4_real_fixture_10mb_shrinks_a_lot():
    big = (FIXTURES / "cars" / "crushed.jpg").read_bytes()
    out, _ = prepare(big)
    assert max(open_(out).size) <= MAX_SIDE
    assert len(out) < len(big) / 5
