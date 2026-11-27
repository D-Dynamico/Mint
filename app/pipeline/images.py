"""Image preparation before any model call (§4, §5, §11).

- Applies EXIF rotation, so sideways phone photos are upright.
- Downscales to MAX_SIDE: faster uploads (a 10 MB photo timed out on the
  free tier), and plenty of detail for spotting damage.
- Re-encodes as JPEG without metadata: GPS location and camera details
  never leave the server.
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1600
JPEG_QUALITY = 90


class UnreadableImage(Exception):
    """Not a decodable still image (§9 'couldn't read that photo')."""


def prepare(data: bytes) -> tuple[bytes, str]:
    """Return (jpeg_bytes, 'image/jpeg'), upright, at most MAX_SIDE px, no metadata."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            if getattr(img, "is_animated", False) and img.n_frames > 1:
                raise UnreadableImage("animated image")
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")  # drops alpha / palette; JPEG has neither
            img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)  # only ever shrinks
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)  # no exif= -> metadata dropped
            return out.getvalue(), "image/jpeg"
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise UnreadableImage(type(e).__name__) from None
