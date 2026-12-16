"""
InvoiceAI web API: a thin adapter around the existing CLI pipeline.

It does NOT change or re-implement any extraction logic. Each uploaded PDF or
image is saved into its own job folder and processed by running the unchanged
``pipeline.py`` as a subprocess, exactly like the CLI:

    python pipeline.py <job_folder>/<file>.pdf      (or .jpg, .png, ...)

The pipeline writes its usual outputs next to that file (final Excel, raw
Excel, extracted text, response JSON, hardening report). This server only
reads those files back and serves them to the frontend.

Standard library only (plus openpyxl, already in requirements.txt).

Run:
    python webapp/api_server.py            # http://127.0.0.1:8765
    python webapp/api_server.py --port 9000
"""

import argparse
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import date, datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import configparser

import requests
from openpyxl import load_workbook

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

import image_preprocessing  # noqa: E402  (shared with pipeline.py)
import llm_client  # noqa: E402  (shared with pipeline.py)

PIPELINE = PROJECT_DIR / "pipeline.py"
CONFIG_PATH = PROJECT_DIR / "config.ini"
DATA_DIR = Path(os.environ.get("INVOICEAI_DATA_DIR", PROJECT_DIR / "webapp_data"))
JOBS_DIR = DATA_DIR / "jobs"
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
PIPELINE_TIMEOUT_SECONDS = int(os.environ.get("INVOICEAI_JOB_TIMEOUT", 3600))

# Same column groups as pipeline.py's fixed schema (read-only copy so this
# server never has to import / execute the pipeline module itself).
HEADER_COLUMNS = [
    "document_type", "document_number", "document_date", "seller_name",
    "seller_address", "seller_tax_id", "buyer_name", "buyer_address",
    "buyer_tax_id", "reference_number", "due_date", "currency",
    "subtotal_amount", "discount_amount", "tax_amount", "total_amount",
    "remarks",
]
LINE_ITEM_COLUMNS = [
    "item_code", "item_description", "quantity", "unit", "rate", "line_amount",
]

JOB_LOCK = threading.RLock()
WORK_QUEUE: "queue.Queue[str]" = queue.Queue()


# ------------------------------------------------------------------
# Config helpers (read-only)
# ------------------------------------------------------------------

def model_settings():
    """The same settings pipeline.py uses; raises RuntimeError if incomplete."""
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8-sig")
    return llm_client.load_settings(parser)


def pdftotext_setting():
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8-sig")
    return parser.get("pipeline", "pdftotext_path", fallback="bin/pdftotext.exe")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------
# Job storage: one folder per job with job.json + pipeline outputs
# ------------------------------------------------------------------

def job_dir(job_id):
    if not re.fullmatch(r"[a-f0-9]{12}", job_id or ""):
        return None
    path = JOBS_DIR / job_id
    return path if path.is_dir() else None


def retry_locked(action, seconds=3.0):
    """Run a file action, waiting while another program (OneDrive, antivirus) has
    the file open: Windows then refuses with "Access is denied"."""
    give_up = time.monotonic() + seconds
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() > give_up:
                raise
            time.sleep(0.05)


def read_job(job_id):
    folder = job_dir(job_id)
    if not folder:
        return None
    try:
        # The lock matters: on Windows job.json cannot be replaced while it is read.
        with JOB_LOCK:
            text = retry_locked(lambda: (folder / "job.json").read_text(encoding="utf-8"))
        return json.loads(text)
    except (OSError, ValueError):
        return None


def write_job(job):
    folder = JOBS_DIR / job["id"]
    tmp = folder / "job.json.tmp"
    text = json.dumps(job, indent=2, ensure_ascii=False)
    with JOB_LOCK:
        retry_locked(lambda: tmp.write_text(text, encoding="utf-8"))
        retry_locked(lambda: os.replace(tmp, folder / "job.json"))


def update_job(job_id, **changes):
    with JOB_LOCK:
        job = read_job(job_id)
        if job is None:
            return None
        job.update(changes)
        write_job(job)
        return job


def all_jobs():
    jobs = []
    if not JOBS_DIR.is_dir():
        return jobs
    for folder in JOBS_DIR.iterdir():
        job = read_job(folder.name)
        if job:
            jobs.append(job)
    jobs.sort(key=lambda j: j.get("uploaded_at", ""), reverse=True)
    return jobs


def safe_stem(filename):
    stem = Path(filename).stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "invoice"
    return stem[:80]


def output_paths(job):
    folder = JOBS_DIR / job["id"]
    stem = job["stored_stem"]
    return {
        # The uploaded PDF or image; jobs from before image upload are all PDFs.
        "original": folder / f"{stem}{job.get('extension', '.pdf')}",
        "excel": folder / f"{stem}.xlsx",
        "raw_excel": folder / f"{stem}_raw.xlsx",
        "extracted": folder / f"{stem}_extracted.txt",
        "response": folder / f"{stem}_response.json",
        "report": folder / f"{stem}_hardening_report.json",
        "performance": folder / f"{stem}_performance.json",
        "log": folder / "pipeline.log",
    }


# ------------------------------------------------------------------
# Reading pipeline outputs
# ------------------------------------------------------------------

def json_value(value):
    if isinstance(value, datetime):
        if value.time() == datetime.min.time():
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value == "":
        return None
    return value


def read_final_excel(path):
    """Turn the pipeline's final (normalised, type-converted) Excel into JSON."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        workbook.close()
    if not rows:
        return {"document": {}, "line_items": [], "extra_fields": {}, "row_count": 0}
    columns = [str(c) if c is not None else "" for c in rows[0]]
    records = [
        {col: json_value(val) for col, val in zip(columns, row) if col}
        for row in rows[1:]
    ]
    records = [r for r in records if any(v not in (None, "") for v in r.values())]

    document = {}
    for col in HEADER_COLUMNS:
        if col not in columns:
            continue
        for record in records:
            if record.get(col) not in (None, ""):
                document[col] = record[col]
                break

    line_items = []
    extra_fields = {}
    for record in records:
        item = {c: record.get(c) for c in LINE_ITEM_COLUMNS if record.get(c) not in (None, "")}
        extras = {
            k: v for k, v in record.items()
            if k.startswith("extra_") and v not in (None, "")
        }
        if item:
            if record.get("source_page") not in (None, ""):
                item["source_page"] = record["source_page"]
            if extras:
                item["extras"] = extras
            line_items.append(item)
        elif extras:
            for k, v in extras.items():
                extra_fields.setdefault(k, v)

    return {
        "document": document,
        "line_items": line_items,
        "extra_fields": extra_fields,
        "row_count": len(records),
    }


def read_json_file(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def tail_text(path, max_chars=6000):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-max_chars:]


def head_text(path, max_chars=200000):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read(max_chars)
    except OSError:
        return None


def classify_error(message):
    text = (message or "").lower()
    # Image and OCR problems first: their messages must not be taken for others.
    if "ocr engine" in text:
        return "The OCR engine could not run. Install the packages from requirements.txt, then retry."
    if "no readable text" in text:
        return "No readable text was found. Use a sharper, well-lit picture that shows the whole invoice."
    if "ocr failed" in text:
        return "The OCR engine could not read this page. Try another picture of the invoice."
    if "the image " in text or "the tiff " in text:
        return "The image could not be opened. Export or photograph it again as JPG or PNG."
    if "free_llm_api_key is not set" in text:
        return "FreeLLMAPI is selected but no key is set. Add FREE_LLM_API_KEY to the .env file, then retry."
    if "freellmapi" in text:
        if "cannot connect" in text:
            return "FreeLLMAPI is not reachable. Start FreeLLMAPI and check FREE_LLM_API_BASE_URL in .env, then retry."
        if "http 429" in text:
            return "The free providers' rate limit is reached. Wait a little, or add another provider in FreeLLMAPI."
        if "timed out" in text or "deadline" in text:
            return "The cloud model did not answer within the time limit. Retry, or choose a faster model in .env."
        if "rejected the api key" in text:
            return "FreeLLMAPI rejected the key in .env. Copy the unified key from its dashboard again."
        if "freellmapi http" in text:
            return "FreeLLMAPI returned an error for the request. See the error message below."
    if "failed to load model" in text or "unable to allocate" in text:
        return ("LM Studio could not load the model, usually because there is not enough free memory. "
                "Close other apps, or load the model in LM Studio with GPU offload off and a smaller "
                "context length (e.g. 4096), then retry.")
    if "cannot connect to lm studio" in text or "request failed" in text:
        return "LM Studio is not reachable. Start the LM Studio local server and load the model, then retry."
    if "context size" in text or "context length" in text:
        return ("The invoice plus the model's answer did not fit in the model's memory (context). "
                "Run load_model.bat (context 8192, one request at a time), then retry.")
    if "cut off" in text:
        return ("The model's answer was too long and got cut off. In LM Studio, reload the model "
                "with a larger context length (e.g. 8192), then retry.")
    if "timed out" in text:
        return "The local AI model took too long to respond (timeout)."
    if "encrypted" in text or "password" in text:
        return "The PDF is encrypted or password protected."
    if "no usable facts" in text:
        return "The model did not return usable invoice data, so no Excel file was written."
    if "extraction failed" in text:
        return "The model's output failed validation after all retry prompts."
    if "pdftotext" in text:
        return "Text could not be extracted from the PDF."
    if "pdftoppm" in text:
        return "A scanned page of the PDF could not be turned into a picture for OCR."
    if "no extractable text" in text:  # jobs that failed before OCR was added
        return "No text was found in the PDF. Retry: scanned PDFs are now read with OCR."
    if "http 401" in text:
        return "LM Studio rejected the token in config.ini."
    if "lm studio http" in text:
        return "LM Studio returned an error for the request. See the error message below."
    if "server restarted" in text:
        return "Processing was interrupted because the API server stopped."
    return "The pipeline reported an error. See the error message and log below."


# ------------------------------------------------------------------
# Worker: runs pipeline.py one job at a time (single local model)
# ------------------------------------------------------------------



def progress_from_log(log_text):
    stage = "Starting pipeline"
    for line in log_text.splitlines():
        line = line.strip()
        if line.startswith("Extracting text"):
            stage = "Extracting text"
        if line.startswith("Reading") and "OCR" in line:
            stage = "Reading the image with OCR"
        match = re.match(r"^\[(\d+)/(\d+)\] Batch", line)
        if match:
            stage = f"AI extraction: batch {match.group(1)} of {match.group(2)}"
        if line.startswith("Dropped columns") or line.startswith("PIPELINE COMPLETED"):
            stage = "Generating Excel"
    return stage


def run_job(job_id):
    job = update_job(
        job_id, status="processing", started_at=now_iso(), finished_at=None,
        error=None, failure_reason=None, stage="Starting pipeline",
    )
    if job is None:
        return
    paths = output_paths(job)
    # Remove outputs from a previous attempt so stale files are never served.
    for key in ("excel", "raw_excel", "extracted", "response", "report", "performance"):
        paths[key].unlink(missing_ok=True)

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    started = time.time()
    return_code = None
    error = None
    try:
        with open(paths["log"], "w", encoding="utf-8") as log_file:
            process = subprocess.Popen(
                [sys.executable, str(PIPELINE), str(paths["original"])],
                cwd=str(PROJECT_DIR),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                env=env,
            )
            while True:
                try:
                    return_code = process.wait(timeout=2)
                    break
                except subprocess.TimeoutExpired:
                    try:
                        update_job(job_id, stage=progress_from_log(tail_text(paths["log"], 20000)))
                    except OSError:
                        pass  # only the progress text; the next round tries again
                    if time.time() - started > PIPELINE_TIMEOUT_SECONDS:
                        process.kill()
                        process.wait()
                        error = f"Processing exceeded {PIPELINE_TIMEOUT_SECONDS} seconds and was stopped."
                        break
    except OSError as exc:
        error = f"Could not start the pipeline: {exc}"

    log_text = tail_text(paths["log"], 200000)
    if error is None and return_code == 0 and paths["excel"].is_file():
        report = read_json_file(paths["report"]) or {}
        summary = {}
        try:
            summary = read_final_excel(paths["excel"])["document"]
        except Exception as exc:  # Excel exists but unreadable: still report it
            summary = {}
            log_text += f"\n[api] Could not read final Excel: {exc}"
        update_job(
            job_id,
            status="success",
            stage="Completed",
            finished_at=now_iso(),
            elapsed_seconds=round(time.time() - started, 2),
            document_number=summary.get("document_number"),
            document_type=summary.get("document_type"),
            total_amount=summary.get("total_amount"),
            currency=summary.get("currency"),
            warning_count=len(report.get("type_warnings", []) or [])
            + len(report.get("invented_keys", []) or [])
            + len(report.get("dropped_columns", []) or [])
            + len(review_notes(report)),
        )
        return

    if error is None:
        # The pipeline prints "ERROR: <message>" last; the message can span
        # several lines (e.g. an LM Studio JSON error body), so keep all of it.
        starts = [m.start() for m in re.finditer(r"^ERROR:", log_text, flags=re.MULTILINE)]
        if starts:
            error = log_text[starts[-1] + len("ERROR:"):].strip()[:3000]
        elif return_code == 0:
            error = "Pipeline finished but the Excel file was not found."
        else:
            last_lines = [l for l in log_text.strip().splitlines() if l.strip()]
            error = last_lines[-1] if last_lines else f"Pipeline exited with code {return_code}."
    update_job(
        job_id,
        status="failed",
        stage="Failed",
        finished_at=now_iso(),
        elapsed_seconds=round(time.time() - started, 2),
        error=error,
        failure_reason=classify_error(error),
    )


def warm_up_model():
    """Pre-load the pipeline's fixed instructions into LM Studio's prompt cache.

    Runs once before the first job, so the first invoice does not pay the
    one-off cost (1-2 minutes on a laptop CPU) of reading the instructions.
    Failure is harmless: the first job then simply does the same work itself.
    """
    try:
        if not model_settings().is_local:
            return  # nothing to pre-load on a cloud model
    except RuntimeError:
        return
    print("Warming up the local model (one-off, can take a minute or two)...")
    try:
        result = subprocess.run(
            [sys.executable, str(PIPELINE), "--warmup"],
            cwd=str(PROJECT_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
            timeout=600,
        )
        output = (result.stdout + result.stderr).strip().splitlines()
        print(output[-1] if output else "Warm-up finished.")
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Warm-up skipped: {exc}")


def worker_loop():
    warm_up_model()
    while True:
        job_id = WORK_QUEUE.get()
        try:
            run_job(job_id)
        except Exception as exc:  # never let the worker die
            update_job(job_id, status="failed", stage="Failed", finished_at=now_iso(),
                       error=f"Internal API error: {exc}",
                       failure_reason="The API adapter hit an unexpected error.")
        finally:
            WORK_QUEUE.task_done()


def recover_jobs_on_start():
    """Jobs left 'processing' by a previous server run are marked failed;
    jobs still 'queued' are queued again."""
    for job in sorted(all_jobs(), key=lambda j: j.get("uploaded_at", "")):
        if job.get("status") == "processing":
            msg = "Server restarted during processing."
            update_job(job["id"], status="failed", stage="Failed", finished_at=now_iso(),
                       error=msg, failure_reason=classify_error(msg))
        elif job.get("status") == "queued":
            WORK_QUEUE.put(job["id"])


# ------------------------------------------------------------------
# Public views
# ------------------------------------------------------------------

def public_job(job):
    paths = output_paths(job)
    return {
        "id": job["id"],
        "filename": job["filename"],
        "kind": "pdf" if paths["original"].suffix == ".pdf" else "image",
        "size_bytes": job.get("size_bytes"),
        "status": job["status"],
        "stage": job.get("stage"),
        "uploaded_at": job.get("uploaded_at"),
        "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"),
        "elapsed_seconds": job.get("elapsed_seconds"),
        "attempts": job.get("attempts", 1),
        "document_number": job.get("document_number"),
        "document_type": job.get("document_type"),
        "total_amount": job.get("total_amount"),
        "currency": job.get("currency"),
        "warning_count": job.get("warning_count"),
        "error": job.get("error"),
        "failure_reason": job.get("failure_reason"),
        "has_excel": job["status"] == "success" and paths["excel"].is_file(),
    }


def review_notes(report):
    """Messages about values a person should check (see validate_document).

    Conversion problems are left out: type_warnings already lists them.
    """
    notes = [w["message"] for w in report.get("accuracy_warnings") or []
             if w["code"] not in ("INVALID_NUMBER", "MALFORMED_DATE")]
    return list(report.get("quality_issues") or []) + notes


def job_detail(job):
    paths = output_paths(job)
    detail = public_job(job)
    detail["data"] = None
    detail["data_error"] = None
    if detail["has_excel"]:
        try:
            detail["data"] = read_final_excel(paths["excel"])
        except Exception as exc:
            detail["data_error"] = f"Could not read the generated Excel file: {exc}"
    report = read_json_file(paths["report"])
    detail["report"] = (
        {
            "model": report.get("model"),
            "record_count": report.get("record_count"),
            "excel_row_count": report.get("excel_row_count"),
            "elapsed_seconds": report.get("elapsed_seconds"),
            "type_warnings": report.get("type_warnings", []),
            "invented_keys": report.get("invented_keys", []),
            "dropped_columns": report.get("dropped_columns", []),
            "review_notes": review_notes(report),
            "execution_status": report.get("execution_status"),
        }
        if isinstance(report, dict) else None
    )
    # What the model was given to read, and how OCR did where it was used.
    performance = read_json_file(paths["performance"]) or {}
    detail["ocr_pages"] = performance.get("ocr_pages") or []
    detail["stage_seconds"] = performance.get("stage_seconds") or {}
    detail["extracted_text"] = head_text(paths["extracted"]) if detail["ocr_pages"] else None
    detail["log_tail"] = tail_text(paths["log"], 4000)
    return detail


def stats():
    counts = {"total": 0, "success": 0, "failed": 0, "processing": 0, "queued": 0}
    for job in all_jobs():
        counts["total"] += 1
        status = job.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def health():
    pdftotext_path = Path(pdftotext_setting())
    if not pdftotext_path.is_absolute():
        pdftotext_path = PROJECT_DIR / pdftotext_path
    common = {
        "status": "ok",
        "api": True,
        "pdftotext_found": pdftotext_path.is_file(),
        "config_found": CONFIG_PATH.is_file(),
        "queue_length": WORK_QUEUE.qsize(),
    }
    try:
        settings = model_settings()
    except RuntimeError as exc:
        return {**common, "llm": {"label": "Model server", "local": False, "url": "", "model": "",
                                  "reachable": False, "model_loaded": None, "error": str(exc)}}
    base_url, model = settings.base_url, settings.model
    lm = {"label": settings.label, "local": settings.is_local, "url": base_url, "model": model,
          "reachable": False, "model_loaded": None, "error": None}
    headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
    try:
        response = requests.get(base_url + "/models", headers=headers, timeout=3)
        lm["reachable"] = response.ok
        if response.ok and settings.is_local:
            ids = [m.get("id") for m in response.json().get("data", []) if isinstance(m, dict)]
            lm["available_models"] = ids
            # /v1/models lists downloaded models. LM Studio's own /api/v0/models
            # also reports whether each one is actually loaded in memory.
            lm["model_loaded"] = (model in ids) if model else None
            lm["model_state"] = "available" if lm["model_loaded"] else "missing"
            try:
                native = base_url[:-3] if base_url.endswith("/v1") else base_url
                states = requests.get(native + "/api/v0/models", headers=headers, timeout=3).json()
                for m in states.get("data", []):
                    if isinstance(m, dict) and m.get("id") == model and m.get("state"):
                        lm["model_state"] = m["state"]
                        lm["model_loaded"] = m["state"] == "loaded"
            except (requests.RequestException, ValueError, AttributeError):
                pass  # older LM Studio: keep the /v1/models answer
        elif not response.ok:
            lm["error"] = f"HTTP {response.status_code}"
    except requests.RequestException:
        lm["error"] = f"Cannot connect to {settings.label}"
    except ValueError:
        lm["error"] = f"{settings.label} returned invalid JSON"
    return {**common, "llm": lm}


# ------------------------------------------------------------------
# HTTP handler
# ------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "InvoiceAI/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[api] %s - %s\n" % (self.address_string(), fmt % args))

    # -- helpers -----------------------------------------------------
    def cors(self):
        origin = self.headers.get("Origin", "")
        if re.match(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$", origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Filename")

    def send_json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8", "replace")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status, message):
        self.send_json({"error": message}, status)

    def send_file(self, path, download_name=None, content_type=None):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            ascii_name = re.sub(r'[^A-Za-z0-9._-]', "_", download_name)
            self.send_header("Content-Disposition", f'attachment; filename="{ascii_name}"')
            self.send_header("Access-Control-Expose-Headers", "Content-Disposition")
        self.cors()
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        parsed = urlparse(self.path)
        parts = [unquote(p) for p in parsed.path.strip("/").split("/") if p]
        return parsed, parts

    # -- verbs -------------------------------------------------------
    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        parsed, parts = self.route()
        if parts[:1] != ["api"]:
            return self.serve_frontend(parsed.path)
        if parts == ["api", "health"]:
            return self.send_json(health())
        if parts == ["api", "stats"]:
            return self.send_json(stats())
        if parts == ["api", "invoices"]:
            return self.send_json({"invoices": [public_job(j) for j in all_jobs()]})
        if len(parts) >= 3 and parts[1] == "invoices":
            job = read_job(parts[2])
            if job is None:
                return self.send_error_json(404, "Invoice not found.")
            paths = output_paths(job)
            base = Path(job["filename"]).stem
            if len(parts) == 3:
                return self.send_json(job_detail(job))
            if parts[3] == "excel":
                if job["status"] != "success" or not paths["excel"].is_file():
                    return self.send_error_json(404, "No Excel file is available for this invoice.")
                return self.send_file(
                    paths["excel"], f"{base}.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            if parts[3] == "json":
                if job["status"] != "success" or not paths["excel"].is_file():
                    return self.send_error_json(404, "No extracted data is available for this invoice.")
                data = read_final_excel(paths["excel"])
                payload = {"source_file": job["filename"], **data}
                body = json.dumps(payload, indent=2, ensure_ascii=False, default=str).encode("utf-8", "replace")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Disposition", f'attachment; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", base)}.json"')
                self.cors()
                self.end_headers()
                return self.wfile.write(body)
            if parts[3] in ("pdf", "original"):  # "pdf" is the older name
                if not paths["original"].is_file():
                    return self.send_error_json(404, "Original file not found.")
                return self.send_file(paths["original"])
        return self.send_error_json(404, "Not found.")

    def do_POST(self):
        parsed, parts = self.route()
        if parts == ["api", "invoices"]:
            return self.handle_upload(parsed)
        if len(parts) == 4 and parts[:2] == ["api", "invoices"] and parts[3] == "retry":
            job = read_job(parts[2])
            if job is None:
                return self.send_error_json(404, "Invoice not found.")
            if job["status"] in ("queued", "processing"):
                return self.send_error_json(409, "This invoice is already being processed.")
            job = update_job(job["id"], status="queued", stage="Waiting in queue",
                             error=None, failure_reason=None,
                             attempts=job.get("attempts", 1) + 1)
            WORK_QUEUE.put(job["id"])
            return self.send_json(public_job(job), 202)
        return self.send_error_json(404, "Not found.")

    def do_DELETE(self):
        _, parts = self.route()
        if len(parts) == 3 and parts[:2] == ["api", "invoices"]:
            job = read_job(parts[2])
            if job is None:
                return self.send_error_json(404, "Invoice not found.")
            if job["status"] in ("queued", "processing"):
                return self.send_error_json(409, "Cannot delete an invoice while it is being processed.")
            shutil.rmtree(JOBS_DIR / job["id"], ignore_errors=True)
            return self.send_json({"deleted": job["id"]})
        return self.send_error_json(404, "Not found.")

    # -- upload ------------------------------------------------------
    def handle_upload(self, parsed):
        query = parse_qs(parsed.query)
        filename = (query.get("filename") or [self.headers.get("X-Filename", "")])[0]
        filename = unquote(filename).strip() or "invoice.pdf"
        filename = Path(filename.replace("\\", "/")).name
        extension = Path(filename).suffix.lower()
        is_image = extension in image_preprocessing.IMAGE_EXTENSIONS
        if extension != ".pdf" and not is_image:
            return self.send_error_json(400, "Only PDF, JPG, PNG, WebP, BMP and TIFF files are supported.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return self.send_error_json(400, "The uploaded file is empty.")
        if length > MAX_UPLOAD_BYTES:
            return self.send_error_json(413, "File is larger than 25 MB.")
        data = self.rfile.read(length)
        if is_image:
            try:
                image_preprocessing.check_image(data)
            except image_preprocessing.ImageError as exc:
                return self.send_error_json(400, str(exc))
        elif not data.startswith(b"%PDF-"):
            return self.send_error_json(400, "This file is not a valid PDF (missing PDF header).")

        job_id = uuid.uuid4().hex[:12]
        folder = JOBS_DIR / job_id
        folder.mkdir(parents=True, exist_ok=False)
        stem = safe_stem(filename)
        (folder / f"{stem}{extension}").write_bytes(data)
        job = {
            "id": job_id,
            "filename": filename,
            "stored_stem": stem,
            "extension": extension,
            "size_bytes": len(data),
            "status": "queued",
            "stage": "Waiting in queue",
            "uploaded_at": now_iso(),
            "attempts": 1,
        }
        with JOB_LOCK:
            write_job(job)
        WORK_QUEUE.put(job_id)
        return self.send_json(public_job(job), 201)

    # -- static frontend ---------------------------------------------
    def serve_frontend(self, url_path):
        if not FRONTEND_DIST.is_dir():
            body = (
                "<h1>InvoiceAI API is running</h1><p>The frontend has not been built. "
                "Run <code>npm run build</code> in the <code>frontend</code> folder, "
                "or use <code>npm run dev</code> and open http://localhost:5173.</p>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        target = (FRONTEND_DIST / unquote(url_path).lstrip("/")).resolve()
        if not str(target).startswith(str(FRONTEND_DIST.resolve())) or not target.is_file():
            target = FRONTEND_DIST / "index.html"
        return self.send_file(target)


def main():
    parser = argparse.ArgumentParser(description="InvoiceAI web API")
    parser.add_argument("--host", default=os.environ.get("INVOICEAI_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("INVOICEAI_PORT", 8765)))
    args = parser.parse_args()

    # Refuse to start a second copy: on Windows two servers can share a port,
    # and each would run its own pipeline worker (double memory, split requests).
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        if probe.connect_ex((args.host, args.port)) == 0:
            print(f"InvoiceAI is already running on http://{args.host}:{args.port} - not starting a second copy.")
            print("Close the other window first if you want to restart it.")
            sys.exit(1)

    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    recover_jobs_on_start()
    threading.Thread(target=worker_loop, daemon=True).start()

    ThreadingHTTPServer.allow_reuse_address = False  # Windows: don't share the port
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"InvoiceAI API running at http://{args.host}:{args.port}")
    print(f"Jobs folder: {JOBS_DIR}")
    print(f"Pipeline:    {PIPELINE}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
        server.server_close()


if __name__ == "__main__":
    main()
