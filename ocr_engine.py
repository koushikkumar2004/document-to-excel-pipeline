"""Local OCR: a picture of a page in, plain text with the page layout out.

Engine: RapidOCR (the PP-OCR models on ONNX Runtime, CPU). Its models come with
the package, so pictures never leave this computer and nothing is downloaded.

The result looks like `pdftotext -layout` output: text that is side by side on the
page is side by side in the text. The existing extraction step relies on that to
tell seller from buyer and quantity from rate, so it needs no OCR-specific code.
"""

import math
import re
import threading
import unicodedata

import image_preprocessing

# Text is located on a copy with this longest side, then read at full size. It is
# about 40 % faster than the engine's default without a measured loss of accuracy.
DETECTION_SIDE = 1280
MIN_SCORE = 0.5    # below this the engine is guessing: the line is left out
LOW_SCORE = 0.8    # below this a person should check the line

_engine = None
_engine_lock = threading.Lock()


class OCRError(RuntimeError):
    """OCR could not run; the message is written for the user."""


def get_engine():
    """Load the OCR models once per process (a few seconds)."""
    global _engine
    with _engine_lock:
        if _engine is None:
            try:
                from rapidocr import RapidOCR
                engine = RapidOCR(params={
                    "Global.log_level": "error",
                    "Det.limit_type": "max",
                    "Det.limit_side_len": DETECTION_SIDE,
                })
                # The engine would otherwise load each model at its first use.
                engine._load_det_model()
                engine._load_cls_model()
                engine._load_rec_model()
            except ImportError as exc:
                raise OCRError(
                    f"The OCR engine is not installed ({exc}). Run: python -m pip install -r requirements.txt"
                ) from None
            except Exception as exc:
                raise OCRError(f"The OCR engine could not start: {exc}") from exc
            _engine = engine
    return _engine


def preload():
    """Start loading the models in the background while the program does other work."""
    def load():
        try:
            get_engine()
        except OCRError:
            pass  # read_page tries again and reports the problem

    threading.Thread(target=load, daemon=True).start()


def read_page(pixels):
    """OCR one prepared RGB page.

    Returns {"text", "lines", "confidence", "low_confidence_lines",
    "unreadable_lines", "rotation"}.
    """
    empty = {"text": "", "lines": 0, "confidence": None,
             "low_confidence_lines": 0, "unreadable_lines": 0, "rotation": 0}
    if image_preprocessing.is_blank(pixels):
        return empty
    engine = get_engine()
    try:
        # The steps behind engine(image), called directly because the public call
        # drops the per-line "upside down" answers needed to turn the page.
        image, record = engine.preprocess_img(pixels[:, :, ::-1].copy())
        found, turned, read, _ = engine.run_ocr_steps(image, record)
    except Exception as exc:
        raise OCRError(f"OCR failed on this page: {type(exc).__name__}: {exc}") from exc
    if found.boxes is None or not read.txts:
        return empty
    flipped = [label == "180" and score > 0.9 for label, score in turned.cls_res]
    lines, unreadable = [], 0
    for box, text, score, upside_down in zip(found.boxes, read.txts, read.scores, flipped):
        text = clean_text(text)
        if not text:
            continue
        if score < MIN_SCORE:
            unreadable += 1
            continue
        lines.append({"box": [(float(x), float(y)) for x, y in box],
                      "text": text, "score": float(score), "flipped": upside_down})
    if not lines:
        return {**empty, "unreadable_lines": unreadable}
    rotation = page_rotation(lines)
    return {
        "text": layout_text(lines, rotation),
        "lines": len(lines),
        "confidence": round(sum(line["score"] for line in lines) / len(lines), 3),
        "low_confidence_lines": sum(line["score"] < LOW_SCORE for line in lines),
        "unreadable_lines": unreadable,
        "rotation": round(rotation, 1),
    }


def clean_text(text):
    """Full-width characters to normal ones, no control characters, single spaces."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in text)
    return re.sub(r"\s+", " ", text).strip()


def _distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def page_rotation(lines):
    """Degrees (clockwise) the text runs away from horizontal, -180 to 180.

    Box corners come as top-left, top-right, bottom-right, bottom-left of the
    picture. The engine reads a tall box turned a quarter counter-clockwise, and
    `flipped` says it had to be turned by another half.
    """
    votes = []
    for line in lines:
        tl, tr, br, bl = line["box"]
        width, height = _distance(tl, tr), _distance(tl, bl)
        if max(width, height) < 3 * min(width, height):
            continue  # too short to show a reliable direction
        tall = height >= 1.5 * width
        start, end = (tl, bl) if tall else (tl, tr)
        angle = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))
        if line["flipped"]:
            angle += 180
        votes.append(((angle + 180) % 360 - 180, max(width, height)))
    if not votes:
        return 0.0
    # The quarter turn most of the text agrees on, then the median tilt within it.
    quarters = {}
    for angle, weight in votes:
        quarter = round(angle / 90) % 4
        quarters[quarter] = quarters.get(quarter, 0) + weight
    best = max(quarters, key=quarters.get)
    tilts = sorted((angle - 90 * best + 180) % 360 - 180
                   for angle, _ in votes if round(angle / 90) % 4 == best)
    return (90 * best + tilts[len(tilts) // 2] + 180) % 360 - 180


def layout_text(lines, rotation=0.0):
    """Place every text line at its row and column, as `pdftotext -layout` does."""
    turn = math.radians(-rotation)
    cos, sin = math.cos(turn), math.sin(turn)
    cells = []
    for line in lines:
        points = [(x * cos - y * sin, x * sin + y * cos) for x, y in line["box"]]
        xs, ys = sorted(p[0] for p in points), sorted(p[1] for p in points)
        # The middle of the two outer corners: exact also for a tilted box.
        left, right = (xs[0] + xs[1]) / 2, (xs[2] + xs[3]) / 2
        top, bottom = (ys[0] + ys[1]) / 2, (ys[2] + ys[3]) / 2
        cells.append({"left": left, "width": max(right - left, 1.0), "middle": (top + bottom) / 2,
                      "height": max(bottom - top, 1.0), "text": line["text"]})
    if not cells:
        return ""

    cells.sort(key=lambda c: c["middle"])
    rows = []
    for cell in cells:
        row = rows[-1] if rows else None
        # Same row: the middles are closer than half of the smaller text height,
        # and no cell of that row already takes this place.
        if row and abs(cell["middle"] - row["middle"]) < 0.5 * min(cell["height"], row["height"]) and not any(
            min(cell["left"] + cell["width"], c["left"] + c["width"]) - max(cell["left"], c["left"])
            > 0.3 * min(cell["width"], c["width"]) for c in row["cells"]
        ):
            row["cells"].append(cell)
            count = len(row["cells"])
            row["middle"] += (cell["middle"] - row["middle"]) / count
            row["height"] += (cell["height"] - row["height"]) / count
        else:
            rows.append({"middle": cell["middle"], "height": cell["height"], "cells": [cell]})

    widths = sorted(c["width"] / len(c["text"]) for c in cells if len(c["text"]) > 2) or [10.0]
    char_width = max(widths[len(widths) // 2], 1.0)
    heights = sorted(c["height"] for c in cells)
    line_height = heights[len(heights) // 2]
    margin = min(c["left"] for c in cells)

    output, previous = [], None
    for row in rows:
        if previous is not None and row["middle"] - previous > 2.2 * line_height:
            output.append("")  # a visible gap on the page separates blocks
        text = ""
        for cell in sorted(row["cells"], key=lambda c: c["left"]):
            column = round((cell["left"] - margin) / char_width)
            text = text.ljust(max(column, len(text) + 2) if text else column) + cell["text"]
        output.append(text)
        previous = row["middle"]
    return "\n".join(output)
