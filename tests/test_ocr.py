"""Image upload and OCR: image checks, page layout, the real OCR engine, scanned
PDFs and the upload endpoint. No model server and no network are needed."""

import http.client
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))
sys.path.insert(0, str(PROJECT_DIR / "webapp"))
sys.path.insert(0, str(PROJECT_DIR / "tests"))

import api_server
import image_preprocessing
import ocr_engine
import pipeline
from test_llm_client import KEY, FakeRouter, completion

ROWS = [
    (60, [(60, "Seller: Northwind Traders"), (700, "Invoice No: INV-2041")]),
    (120, [(60, "Buyer: Blue Lake Cafe"), (700, "Date: 2026-03-14")]),
    (240, [(60, "Description"), (560, "Qty"), (700, "Rate"), (900, "Amount")]),
    (300, [(60, "Green tea"), (560, "12"), (700, "45.50"), (900, "546.00")]),
    (360, [(60, "Paper cups"), (560, "300"), (700, "1.25"), (900, "375.00")]),
    (460, [(700, "Total"), (900, "921.00")]),
]


def draw_invoice():
    image = Image.new("RGB", (1150, 560), "white")
    font = ImageFont.load_default(size=30)
    draw = ImageDraw.Draw(image)
    for y, cells in ROWS:
        for x, text in cells:
            draw.text((x, y), text, fill="black", font=font)
    return image


def encode(image, kind="PNG", **options):
    buffer = io.BytesIO()
    image.save(buffer, kind, **options)
    return buffer.getvalue()


def line(text, x, y, width=None, height=20):
    width = width or 10 * len(text)
    return {"text": text, "score": 0.99, "flipped": False,
            "box": [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]}


def turn_lines(lines, degrees):
    """The boxes the engine returns when the page is turned clockwise."""
    a = math.radians(degrees)
    result = []
    for entry in lines:
        points = [(x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)) for x, y in entry["box"]]
        by_x = sorted(points)
        left, right = sorted(by_x[:2], key=lambda p: p[1]), sorted(by_x[2:], key=lambda p: p[1])
        tall = abs(degrees) == 90
        # A tall box is read turned a quarter counter-clockwise: right for text
        # that runs upwards-down (-90), upside down for the other direction.
        result.append({**entry, "box": [left[0], right[0], right[1], left[1]],
                       "flipped": degrees in (180, -90) if tall or degrees == 180 else False})
    return result


class TestImageChecks(unittest.TestCase):
    def test_supported_formats_are_accepted(self):
        for kind in ("JPEG", "PNG", "WEBP", "BMP", "TIFF"):
            with self.subTest(kind):
                image_preprocessing.check_image(encode(draw_invoice(), kind))

    def test_bad_files_are_rejected_with_a_clear_message(self):
        noise = Image.fromarray(np.random.default_rng(0).integers(0, 255, (300, 300, 3), dtype=np.uint8))
        bad = {
            "text": b"this is not an image",
            "empty": b"",
            "truncated jpeg": encode(noise, "JPEG")[:5000],
            "truncated png": encode(noise)[:5000],
            "gif": encode(Image.new("P", (100, 100)), "GIF"),
            "tiny": encode(Image.new("RGB", (20, 20))),
        }
        for name, data in bad.items():
            with self.subTest(name), self.assertRaises(image_preprocessing.ImageError):
                image_preprocessing.check_image(data)

    def test_too_many_pixels_is_rejected(self):
        with mock.patch.object(image_preprocessing, "MAX_PIXELS", 1000), \
                self.assertRaisesRegex(image_preprocessing.ImageError, "too many pixels"):
            image_preprocessing.check_image(encode(draw_invoice()))

    def test_transparent_background_becomes_white(self):
        image = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
        ImageDraw.Draw(image).rectangle((50, 40, 150, 60), fill=(0, 0, 0, 255))
        pixels = image_preprocessing.prepare(image)
        self.assertEqual(pixels[5, 5].tolist(), [255, 255, 255])
        self.assertEqual(pixels[50, 100].tolist(), [0, 0, 0])

    def test_camera_orientation_flag_is_applied(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # the camera was held sideways
        with Image.open(io.BytesIO(encode(Image.new("RGB", (400, 200)), "JPEG", exif=exif))) as image:
            self.assertEqual(image_preprocessing.prepare(image).shape[:2], (400, 200))

    def test_large_picture_is_reduced_and_faded_one_is_stretched(self):
        large = Image.new("RGB", (4000, 3000), "white")
        self.assertEqual(image_preprocessing.prepare(large).shape[:2], (1500, 2000))
        faded = Image.fromarray((np.asarray(draw_invoice()) * 0.2 + 150).astype(np.uint8))
        pixels = image_preprocessing.prepare(faded)
        self.assertGreater(int(pixels.max()) - int(pixels.min()), 240)

    def test_sixteen_bit_scan_keeps_its_grey_levels(self):
        grey = np.full((100, 100), 60000, dtype=np.uint16)
        grey[40:60] = 1000
        pixels = image_preprocessing.prepare(Image.fromarray(grey))
        self.assertGreater(int(pixels[5, 5, 0]), 200)
        self.assertLess(int(pixels[50, 5, 0]), 20)


class TestLayout(unittest.TestCase):
    LINES = [
        line("Seller Name Ltd", 0, 0), line("Buyer Name Ltd", 400, 1),
        line("Item", 0, 60), line("Quantity", 300, 60), line("Amount", 500, 61),
        line("Green tea", 0, 90), line("12", 300, 91), line("546.00", 500, 90),
    ]

    def test_columns_and_rows_are_kept(self):
        rows = [r for r in ocr_engine.layout_text(self.LINES).split("\n") if r]
        self.assertEqual([r.split() for r in rows],
                         [["Seller", "Name", "Ltd", "Buyer", "Name", "Ltd"], ["Item", "Quantity", "Amount"],
                          ["Green", "tea", "12", "546.00"]])
        self.assertEqual(rows[1].index("Quantity"), rows[2].index("12"))
        self.assertEqual(rows[1].index("Amount"), rows[2].index("546.00"))

    def test_turned_and_tilted_pages_give_the_same_text(self):
        upright = ocr_engine.layout_text(self.LINES)
        for degrees in (-8, -3, 3, 8, 90, -90, 180):
            with self.subTest(degrees):
                turned = turn_lines(self.LINES, degrees)
                rotation = ocr_engine.page_rotation(turned)
                self.assertAlmostEqual((rotation - degrees + 180) % 360 - 180, 0, delta=0.5)
                self.assertEqual(ocr_engine.layout_text(turned, rotation), upright)

    def test_touching_cells_stay_separate(self):
        text = ocr_engine.layout_text([line("A very long description", 0, 0, width=100), line("7", 105, 0)])
        self.assertEqual(text, "A very long description  7")

    def test_text_is_cleaned(self):
        self.assertEqual(ocr_engine.clean_text("１２​ 　ＡＢ\t：5"), "12 AB :5")
        self.assertEqual(ocr_engine.layout_text([]), "")


class TestRealEngine(unittest.TestCase):
    """Runs the installed OCR engine (a few seconds per picture)."""

    def assert_invoice_read(self, text):
        for value in ("INV-2041", "2026-03-14", "45.50", "546.00", "375.00", "921.00"):
            self.assertIn(value, text)
        row = next(r for r in text.splitlines() if "Green" in r)
        self.assertEqual(row.split()[-3:], ["12", "45.50", "546.00"])

    def test_image_in_every_quarter_turn(self):
        for degrees in (0, 90, 180, 270):
            with self.subTest(degrees):
                page = image_preprocessing.prepare(draw_invoice().rotate(degrees, expand=True))
                self.assert_invoice_read(ocr_engine.read_page(page)["text"])

    def test_blank_page_gives_no_text(self):
        page = image_preprocessing.prepare(Image.new("RGB", (800, 600), "white"))
        self.assertEqual(ocr_engine.read_page(page)["text"], "")

    def test_multi_page_tiff_keeps_page_numbers(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(pipeline, "OCR_PAGES", []):
            path = Path(folder) / "scan.tiff"
            draw_invoice().save(path, save_all=True, append_images=[draw_invoice()])
            text, count = pipeline.extract_image(path)
            pages = pipeline.split_pages(text, count)
        self.assertEqual([p["page"] for p in pages], [1, 2])
        self.assert_invoice_read(pages[1]["text"])

    def test_scanned_pdf_is_read_and_leaves_no_files(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(pipeline, "OCR_PAGES", []), \
                mock.patch.object(tempfile, "tempdir", folder):
            path = Path(folder) / "scan.pdf"
            draw_invoice().save(path, resolution=100)
            text, count = pipeline.extract_pdf(path)
            pages = pipeline.split_pages(text, count)
            self.assertTrue(pipeline.ocr_scanned_pages(path, pages))
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["scan.pdf"])
        self.assert_invoice_read(pages[0]["text"])

    def test_pdf_with_text_never_uses_ocr(self):
        pages = [{"page": 1, "text": "Invoice INV-1 with a normal text layer"}]
        with mock.patch.object(ocr_engine, "read_page", side_effect=AssertionError):
            self.assertFalse(pipeline.ocr_scanned_pages(Path("unused.pdf"), pages))


class TestWholePipeline(unittest.TestCase):
    """pipeline.py as the web app runs it, with a stand-in model server."""

    ANSWER = {"records": [{"page": 1, "header": {
        "document_number": "INV-2041", "seller_name": "Northwind Traders", "buyer_name": "Blue Lake Cafe",
        "total_amount": "921.00"}, "line_items": [
        {"item_description": "Green tea", "quantity": "12", "rate": "45.50", "line_amount": "546.00"},
        {"item_description": "Paper cups", "quantity": "300", "rate": "1.25", "line_amount": "375.00"}]}],
        "column_types": {}}

    def run_file(self, name, data, **env):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / name
        self.path.write_bytes(data)
        router = FakeRouter(lambda n, payload: (200, {}, completion(self.ANSWER), 0))
        self.addCleanup(router.server.server_close)
        self.addCleanup(router.server.shutdown)
        result = subprocess.run(
            [sys.executable, str(PROJECT_DIR / "pipeline.py"), str(self.path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
            env={**os.environ, "LLM_PROVIDER": "freellmapi", "FREE_LLM_API_BASE_URL": router.url,
                 "FREE_LLM_API_KEY": KEY, "FREE_LLM_MODEL": "auto", "FREE_LLM_FALLBACK_MODEL": "",
                 "LLM_MAX_RETRIES": "1", "LLM_PROMPT": "concise", "LLM_DEADLINE_SECONDS": "20", **env})
        self.performance = json.loads(self.path.with_name(self.path.stem + "_performance.json").read_text("utf-8"))
        self.requests = router.requests
        return result

    def test_image_and_scanned_pdf_give_the_normal_excel(self):
        for name, data in (("photo.jpg", encode(draw_invoice(), "JPEG")),
                           ("scan.pdf", encode(draw_invoice(), "PDF", resolution=100))):
            with self.subTest(name):
                result = self.run_file(name, data)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                sent = self.requests[0][0]["messages"]
                self.assertIn("INV-2041", str(sent))
                self.assertNotIn("image_url", str(sent))  # only text leaves the computer
                data_read = api_server.read_final_excel(self.path.with_suffix(".xlsx"))
                self.assertEqual(data_read["document"]["total_amount"], 921)
                self.assertEqual(len(data_read["line_items"]), 2)
                self.assertEqual(len(self.performance["ocr_pages"]), 1)
                self.assertGreater(self.performance["stage_seconds"]["ocr"], 0)

    def test_ocr_time_does_not_use_up_the_model_deadline(self):
        # Start-up plus OCR normally take longer than these 9 seconds.
        result = self.run_file("photo.png", encode(draw_invoice()), LLM_DEADLINE_SECONDS="9")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unreadable_files_fail_clearly_without_asking_the_model(self):
        cases = {
            "blank.png": (encode(Image.new("RGB", (900, 600), "white")), "No readable text"),
            "broken.jpg": (b"\xff\xd8\xff broken", "corrupted"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                result = self.run_file(name, data)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stdout)
                self.assertEqual(self.requests, [])
                self.assertFalse(self.path.with_suffix(".xlsx").exists())
                self.assertNotIn("See the error message", api_server.classify_error(result.stdout.split("ERROR:")[-1]))


class TestUploadEndpoint(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for name, value in (("JOBS_DIR", Path(self.folder.name)), ("WORK_QUEUE", mock.Mock())):
            patcher = mock.patch.object(api_server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(api_server.Handler, "log_message", lambda *a: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), api_server.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=20)
        try:
            connection.request(method, path, body)
            response = connection.getresponse()
            return response.status, response.read(), response.getheader("Content-Type")
        finally:
            connection.close()

    def upload(self, name, data):
        status, body, _ = self.call("POST", f"/api/invoices?filename={quote(name)}", data)
        return status, json.loads(body)

    def test_image_is_stored_and_served_back(self):
        data = encode(draw_invoice(), "JPEG")
        status, job = self.upload("My Scan.JPG", data)
        self.assertEqual((status, job["kind"]), (201, "image"))
        self.assertEqual(self.call("GET", f"/api/invoices/{job['id']}/original"), (200, data, "image/jpeg"))

    def test_pdf_upload_still_works(self):
        data = b"%PDF-1.4 test"
        status, job = self.upload("invoice.pdf", data)
        self.assertEqual((status, job["kind"]), (201, "pdf"))
        for name in ("pdf", "original"):
            self.assertEqual(self.call("GET", f"/api/invoices/{job['id']}/{name}"), (200, data, "application/pdf"))

    def test_job_from_before_image_upload_is_a_pdf(self):
        job = {"id": "a" * 12, "filename": "old.pdf", "stored_stem": "old", "status": "success"}
        self.assertEqual(api_server.output_paths(job)["original"].name, "old.pdf")

    def test_status_can_be_read_while_it_is_written(self):
        _, job = self.upload("invoice.pdf", b"%PDF-1.4 test")
        stop, missing = threading.Event(), []

        def poll():
            while not stop.is_set():
                if api_server.read_job(job["id"]) is None:
                    missing.append(1)

        readers = [threading.Thread(target=poll) for _ in range(3)]
        for reader in readers:
            reader.start()
        try:
            for number in range(200):
                self.assertEqual(api_server.update_job(job["id"], stage=str(number))["stage"], str(number))
        finally:
            stop.set()
            for reader in readers:
                reader.join()
        self.assertEqual(missing, [])

    def test_status_is_saved_after_another_program_lets_go_of_the_file(self):
        _, job = self.upload("invoice.pdf", b"%PDF-1.4 test")
        held = open(api_server.JOBS_DIR / job["id"] / "job.json", encoding="utf-8")
        timer = threading.Timer(0.5, held.close)
        timer.start()
        self.addCleanup(timer.join)
        self.assertEqual(api_server.update_job(job["id"], stage="saved")["stage"], "saved")

    def test_bad_uploads_are_refused_and_not_stored(self):
        for name, data in (("a.png", b"not an image"), ("a.jpg", encode(draw_invoice(), "JPEG")[:3000]),
                           ("a.docx", b"PK"), ("a.pdf", encode(draw_invoice()))):
            with self.subTest(name):
                status, body = self.upload(name, data)
                self.assertEqual(status, 400)
                self.assertTrue(body["error"])
        self.assertEqual(list(Path(self.folder.name).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
