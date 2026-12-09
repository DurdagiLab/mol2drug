"""Image intake: sniff real format, bound decode cost, flatten alpha onto white, normalise."""
import io
from typing import Literal

from PIL import Image, ImageOps

try:  # iOS camera default is HEIC; Pillow cannot decode it without this plugin
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "HEIF"}


class ImageRejected(ValueError):
    pass


def preprocess_image(
    data: bytes, mode: Literal["paper", "hand_drawn"], max_pixels: int, min_side: int, max_side: int = 1600
) -> bytes:
    Image.MAX_IMAGE_PIXELS = max_pixels  # hard ceiling (decompression-bomb guard)
    try:
        img = Image.open(io.BytesIO(data))
    except Exception as exc:
        raise ImageRejected("File is not a decodable image.") from exc
    if img.format not in ALLOWED_FORMATS:  # trust the bytes, not the client MIME header
        raise ImageRejected(f"Unsupported image format: {img.format}.")
    w, h = img.size
    if w * h > max_pixels:
        raise ImageRejected("Image resolution too large.")
    if min(w, h) < min_side:
        raise ImageRejected("Image too small to contain a structure.")

    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        # Transparent chemistry drawings (ChemDraw/PNG exports) are black-on-transparent;
        # a plain convert("RGB") discards alpha and yields an all-black image.
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        img = canvas.convert("RGB")
    else:
        img = img.convert("RGB")

    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    if mode == "hand_drawn":
        img = ImageOps.autocontrast(img, cutoff=2)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
