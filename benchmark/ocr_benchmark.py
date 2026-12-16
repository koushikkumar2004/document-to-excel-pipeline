"""Time and score invoice images and scanned PDFs through the whole pipeline.

    python benchmark/ocr_benchmark.py             # needs the model server
    python benchmark/ocr_benchmark.py --ocr-only  # OCR text quality only

The pictures are made from the first page of the sample PDFs, so the correct
answers are known. "Photo" is a simulation (shadow, noise, tilt, blur), not a
real camera picture. Results: benchmark/runs/<label>/results.json (git-ignored).
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path[:0] = [str(PROJECT), str(HERE)]

import compare
import image_preprocessing
import ocr_engine
from run_benchmark import sample_file

# name, samples (one output page each), picture treatment, file type
CASES = [
    ("clear", [9], "clear", "png"),
    ("clear, other layout", [1], "clear", "jpg"),
    ("low resolution (80 dpi)", [3], "lowres", "png"),
    ("blurry", [8], "blur", "jpg"),
    ("rotated 90 degrees", [7], "rot90", "png"),
    ("tilted 4 degrees", [4], "skew", "jpg"),
    ("simulated phone photo", [9], "photo", "jpg"),
    ("large table", [14], "clear", "png"),
    ("missing fields", [2], "clear", "webp"),
    ("scanned PDF", [8], "clear", "pdf"),
    ("two-page TIFF", [1, 9], "clear", "tiff"),
]


def poppler(tool, *args):
    return subprocess.run([str(PROJECT / "bin" / f"{tool}.exe"), *map(str, args)], capture_output=True, check=True)


def picture(sample, treatment, folder):
    pdf = PROJECT / "test_files" / sample_file(sample)
    target = folder / "_render"
    poppler("pdftoppm", "-r", 80 if treatment == "lowres" else 200, "-png", "-f", 1, "-l", 1, "-singlefile", pdf, target)
    with Image.open(f"{target}.png") as opened:
        image = opened.convert("RGB")
    Path(f"{target}.png").unlink()
    if treatment == "blur":
        return image.filter(ImageFilter.GaussianBlur(2.2))
    if treatment == "rot90":
        return image.rotate(90, expand=True)
    if treatment == "skew":
        return image.rotate(4, expand=True, fillcolor=(235, 232, 225))
    if treatment == "photo":
        pixels = np.asarray(image).astype(float)
        height, width = pixels.shape[:2]
        pixels *= np.linspace(0.5, 1, width)[None, :, None] * np.linspace(1, 0.8, height)[:, None, None]
        pixels += np.random.default_rng(1).normal(0, 9, pixels.shape)
        image = Image.fromarray(pixels.clip(0, 255).astype(np.uint8))
        return image.rotate(2, expand=True, fillcolor=(60, 50, 45)).filter(ImageFilter.GaussianBlur(0.9))
    return image


def numbers(text):
    return Counter(re.findall(r"\d[\d,.]*\d|\d", text))


def numbers_found(samples, text):
    """Share of the numbers in the PDFs' own text that OCR read exactly."""
    expected = Counter()
    for sample in samples:
        pdf = PROJECT / "test_files" / sample_file(sample)
        expected += numbers(poppler("pdftotext", "-f", 1, "-l", 1, "-layout", "-enc", "UTF-8", pdf, "-").stdout.decode("utf-8"))
    found = numbers(text)
    return sum(min(n, found[value]) for value, n in expected.items()) / max(1, sum(expected.values()))


def truth(samples):
    records = []
    for page, sample in enumerate(samples, start=1):
        records += [{**r, "page": page} for r in compare.TRUTH[str(sample)] if r["page"] == 1]
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", default="ocr")
    ap.add_argument("--ocr-only", action="store_true")
    ap.add_argument("--pause", type=float, default=3, help="seconds between documents (rate limits)")
    args = ap.parse_args()
    folder = HERE / "runs" / args.label
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    print("| Case | Sample | Total s | OCR s | AI s | Numbers read | Header | Items | Item fields | Total amount | Status |")
    print("|:--|:--|--:|--:|--:|--:|--:|--:|--:|:--|:--|")
    for number, (name, samples, treatment, kind) in enumerate(CASES, start=1):
        path = folder / f"case{number}.{kind}"
        for old in folder.glob(f"case{number}[._]*"):
            old.unlink()
        images = [picture(s, treatment, folder) for s in samples]
        options = {"pdf": {"resolution": 200}, "jpg": {"quality": 85}}.get(kind, {})
        images[0].save(path, **options, **({"save_all": True, "append_images": images[1:]} if len(images) > 1 else {}))
        row = {"case": name, "samples": samples, "file": path.name}
        start = time.perf_counter()
        if args.ocr_only:
            pages = [image_preprocessing.prepare(i) for i in images]
            text = "\n".join(ocr_engine.read_page(p)["text"] for p in pages)
            row.update(total_seconds=round(time.perf_counter() - start, 2), status="OCR only", score=None, stages={})
        else:
            subprocess.run([sys.executable, str(PROJECT / "pipeline.py"), str(path)], cwd=PROJECT, capture_output=True)
            row["total_seconds"] = round(time.perf_counter() - start, 2)
            performance = json.loads((folder / f"case{number}_performance.json").read_text("utf-8"))
            extracted = folder / f"case{number}_extracted.txt"
            text = extracted.read_text("utf-8") if extracted.exists() else ""
            excel = path.with_suffix(".xlsx")
            row.update(status=performance["execution_status"], stages=performance["stage_seconds"],
                       routed_via=performance["routed_via"], ocr_pages=performance["ocr_pages"],
                       score=compare.score_document(truth(samples), compare.read_rows(excel)) if excel.exists() else None)
            time.sleep(args.pause)
        row["numbers_read"] = round(numbers_found(samples, text), 3)
        results.append(row)
        s, stages = row["score"], row["stages"]
        ratio = lambda a, b: f"{s[a]}/{s[b]}" if s else "-"
        print(f"| {name} | {'+'.join(map(str, samples))} | {row['total_seconds']:.1f} | {stages.get('ocr', 0):.1f} | {stages.get('llm', 0):.1f} "
              f"| {row['numbers_read']:.0%} | {ratio('header_ok', 'header_total')} | {ratio('items_found', 'items_total')} "
              f"| {ratio('item_fields_ok', 'item_fields_total')} | {s['total_ok'] if s else '-'} | {row['status']} |", flush=True)
        (folder / "results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    times = [r["total_seconds"] for r in results]
    print(f"\nMedian {statistics.median(times):.1f} s, slowest {max(times):.1f} s, "
          f"under 20 s: {sum(t < 20 for t in times)}/{len(times)}")


if __name__ == "__main__":
    main()
