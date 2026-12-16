"""Open, check and prepare invoice images before OCR.

Used by ocr_engine.py (to prepare pages) and webapp/api_server.py (to reject bad
uploads). Needs only Pillow and numpy, so importing it is cheap.

The clean-up is deliberately light. RapidOCR reads tilted, sideways and slightly
blurred text by itself, and stronger filters (thresholding, denoising) can erase
faint digits. Rotation and tilt are handled in ocr_engine.py, where the position
of every text line is known.
"""

import io
import warnings

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

# Extension -> the format Pillow must report for it.
IMAGE_FORMATS = {
    ".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP",
    ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF",
}
IMAGE_EXTENSIONS = tuple(IMAGE_FORMATS)

MAX_PIXELS = 100_000_000   # a larger picture could exhaust the memory
MIN_SIDE = 50              # smaller than this cannot hold readable text
MAX_PAGES = 20             # pages read from one multi-page TIFF
WORK_SIDE = 2000           # longest side handed to the OCR engine
BLANK_CONTRAST = 12        # grey levels between paper and ink on an empty page


class ImageError(RuntimeError):
    """The image cannot be used; the message is written for the user."""


def open_image(source):
    """Open a path or bytes and check it, without decoding the whole picture."""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(source, formats=sorted(set(IMAGE_FORMATS.values())))
    except Image.DecompressionBombError:
        raise ImageError("The image has too many pixels (the limit is 100 megapixels).") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise ImageError("The image is corrupted or not a supported image (JPG, PNG, WebP, BMP or TIFF).") from None
    width, height = image.size
    if width * height > MAX_PIXELS:
        raise ImageError("The image has too many pixels (the limit is 100 megapixels).")
    if min(width, height) < MIN_SIDE:
        raise ImageError(f"The image is too small to read ({width} x {height} pixels).")
    return image


def check_image(data):
    """Raise ImageError unless `data` is a complete, readable image."""
    with open_image(data) as image:
        _decode(image)


def _decode(image):
    try:
        image.load()
    except Exception:  # Pillow raises many types for truncated or damaged data
        raise ImageError("The image is corrupted or incomplete and cannot be read.") from None


def load_pages(path):
    """Every page of an image file as an RGB array (only TIFF can hold several)."""
    pages = []
    with open_image(path) as image:
        count = getattr(image, "n_frames", 1) if image.format == "TIFF" else 1
        if count > MAX_PAGES:
            raise ImageError(f"The TIFF has {count} pages; the limit is {MAX_PAGES}.")
        for number in range(count):
            if count > 1:
                try:
                    image.seek(number)
                except (EOFError, OSError, ValueError):
                    raise ImageError("The image is corrupted or incomplete and cannot be read.") from None
            if image.width * image.height > MAX_PIXELS:
                raise ImageError("The image has too many pixels (the limit is 100 megapixels).")
            _decode(image)
            pages.append(prepare(image))
    return pages


def prepare(image):
    """Upright (EXIF), on white, at most WORK_SIDE pixels, with usable contrast."""
    image = ImageOps.exif_transpose(image)
    if image.mode.startswith("I;16"):
        # Pillow would cut 16-bit scans off at 255 instead of scaling them.
        image = Image.fromarray((np.asarray(image, dtype=np.uint32) >> 8).astype(np.uint8))
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        # Transparent areas would otherwise turn black and hide dark text.
        image = image.convert("RGBA")
        paper = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(paper, image)
    image = image.convert("RGB")
    if max(image.size) > WORK_SIDE:
        image.thumbnail((WORK_SIDE, WORK_SIDE), Image.Resampling.LANCZOS)
    return stretch_contrast(np.asarray(image))


def grey_range(pixels):
    sample = pixels[::3, ::3]  # enough for the statistics, and much faster
    grey = sample.mean(axis=2) if sample.ndim == 3 else sample
    return np.percentile(grey, (0.1, 99.9))


def is_blank(pixels):
    dark, light = grey_range(pixels)
    return light - dark < BLANK_CONTRAST


def stretch_contrast(pixels):
    """Spread the grey levels of a faded or dark picture; leave normal ones alone."""
    dark, light = grey_range(pixels)
    if not BLANK_CONTRAST <= light - dark < 140:
        return pixels
    return np.clip((pixels.astype(np.float32) - dark) * (255 / (light - dark)), 0, 255).astype(np.uint8)
