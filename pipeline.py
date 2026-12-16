

import time

PROCESS_START = time.monotonic()  # before the slow imports, so they are counted

import sys
import image_preprocessing
import ocr_engine

if __name__ == "__main__" and any(a.lower().endswith(image_preprocessing.IMAGE_EXTENSIONS) for a in sys.argv[1:]):
    ocr_engine.preload()  # runs beside the imports below; saves a few seconds

import argparse

import configparser

import json

import re

import subprocess
import tempfile

from concurrent.futures import ThreadPoolExecutor

from datetime import date, datetime

from pathlib import Path

import llm_client
from llm_client import LLMError

from openpyxl import Workbook

from pypdf import PdfReader

# ============================================================

# PATHS AND CONFIGURATION

# ============================================================

BASE_DIR = Path(__file__).resolve().parent

CONFIG_PATH = BASE_DIR / "config.ini"

if hasattr(sys.stdout, "reconfigure"):

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if hasattr(sys.stderr, "reconfigure"):

    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

config = configparser.ConfigParser()

try:

    with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:

        config.read_file(f)

except (OSError, configparser.Error) as exc:

    raise SystemExit(f"ERROR loading config.ini: {exc}")

def setting(section, key, default=None):

    if section not in config or key not in config[section]:

        if default is not None:

            return default

        raise RuntimeError(f"Missing [{section}] {key} in config.ini")

    value = config[section][key].strip()

    if not value and default is None:

        raise RuntimeError(f"Empty setting [{section}] {key}")

    return value if value else default

def integer_setting(section, key, default):

    try:

        return int(setting(section, key, str(default)))

    except ValueError:

        raise RuntimeError(f"[{section}] {key} must be an integer")

# Which model server to use, and how: see llm_client.py and .env.example.
try:

    LLM = llm_client.load_settings(config)

except RuntimeError as exc:

    raise SystemExit(f"ERROR: {exc}")

CLIENT = llm_client.LLMClient(LLM)

# Every document should be finished within this time. It is only reported:
# the limit that stops a slow request is LLM_DEADLINE_SECONDS.
TARGET_SECONDS = 20.0

# Kept free at the end of the deadline for validation and writing Excel.
FINISH_RESERVE_SECONDS = 1.0

# A correction request is pointless with less time than this left.
MIN_RETRY_SECONDS = 3.0

SPARSE_THRESHOLD = integer_setting(

    "pipeline", "sparse_page_threshold", 20

)

EXTRA_COUNT = integer_setting("pipeline", "extra_slot_count", 10)

PDFTOTEXT = Path(

    setting("pipeline", "pdftotext_path", "bin/pdftotext.exe")

)

if not PDFTOTEXT.is_absolute():

    PDFTOTEXT = BASE_DIR / PDFTOTEXT

if EXTRA_COUNT < 0:

    raise RuntimeError("extra_slot_count cannot be negative.")

# ============================================================

# FIXED SCHEMA

# ============================================================

# Poppler's page renderer sits next to pdftotext; used only for scanned pages.
PDFTOPPM = PDFTOTEXT.with_name("pdftoppm" + PDFTOTEXT.suffix)

HEADER_COLUMNS = [

    "document_type",

    "document_number",

    "document_date",

    "seller_name",

    "seller_address",

    "seller_tax_id",

    "buyer_name",

    "buyer_address",

    "buyer_tax_id",

    "reference_number",

    "due_date",

    "currency",

    "subtotal_amount",

    "discount_amount",

    "tax_amount",

    "total_amount",

    "remarks",

]

LINE_ITEM_COLUMNS = [

    "item_code",

    "item_description",

    "quantity",

    "unit",

    "rate",

    "line_amount",

]

EXTRA_COLUMNS = [

    f"extra_{i}" for i in range(1, EXTRA_COUNT + 1)

]

FIXED_COLUMNS = HEADER_COLUMNS + LINE_ITEM_COLUMNS + EXTRA_COLUMNS

ALLOWED_COLUMNS = set(FIXED_COLUMNS)

FINAL_COLUMNS = FIXED_COLUMNS + ["source_page"]

FIXED_TYPES = {

    "document_date": "date",

    "due_date": "date",

    "subtotal_amount": "numeric",

    "discount_amount": "numeric",

    "tax_amount": "numeric",

    "total_amount": "numeric",

    "quantity": "numeric",

    "rate": "numeric",

    "line_amount": "numeric",

}

# ============================================================

# RUN REPORTS

# ============================================================

INVENTED_KEYS = []

TYPE_WARNINGS = []

DROPPED_COLUMNS = []

QUALITY_ISSUES = []

LLM_CALLS = []
OCR_PAGES = []

STAGE_INTERVALS = {}


class stage:
    """`with stage("llm"):` records when a stage ran.

    Intervals are kept instead of a running sum because requests for several
    page batches can overlap; overlapping time must not be counted twice.
    """

    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.start = time.monotonic()

    def __exit__(self, *exc):
        STAGE_INTERVALS.setdefault(self.name, []).append((self.start, time.monotonic()))


def stage_seconds():
    totals = {}
    for name, intervals in STAGE_INTERVALS.items():
        total, covered_to = 0.0, float("-inf")
        for start, end in sorted(intervals):
            total += max(0.0, end - max(start, covered_to))
            covered_to = max(covered_to, end)
        totals[name] = round(total, 3)
    return totals


def log(message=""):

    print(message, flush=True)

# ============================================================

# TEXT EXTRACTION

# ============================================================

def extract_pdf(pdf_path):

    if not PDFTOTEXT.exists():

        raise RuntimeError(f"pdftotext executable not found: {PDFTOTEXT}")

    reader = PdfReader(str(pdf_path))

    if reader.is_encrypted:

        raise RuntimeError("PDF is encrypted or password protected.")

    page_count = len(reader.pages)

    result = subprocess.run(

        [

            str(PDFTOTEXT),

            "-layout",

            "-enc", "UTF-8",

            str(pdf_path),

            "-"

        ],

        capture_output=True,

        text=True,

        encoding="utf-8",

        errors="replace",

        check=False,

    )

    if result.returncode != 0:

        raise RuntimeError(f"pdftotext failed: {result.stderr}")

    page_texts = result.stdout.split("\f")

    if page_texts and not page_texts[-1].strip():

        page_texts.pop()

    if len(page_texts) != page_count:

        raise RuntimeError(

            f"PDF page count mismatch: expected {page_count}, "

            f"received {len(page_texts)}."

        )

    parts = []

    for number, text in enumerate(page_texts, start=1):

        count = len("".join(text.split()))

        if count < SPARSE_THRESHOLD:

            log(f"WARNING: Page {number} has only {count} non-whitespace characters.")

        parts.append(f"--- Page {number} ---\n{text.strip()}")

    return "\n\n".join(parts), page_count

def visible_chars(text):
    return len("".join(text.split()))


def ocr_page(pixels, number):
    """OCR one page; returns (text, facts about the reading without its contents)."""
    with stage("ocr"):
        result = ocr_engine.read_page(pixels)
    text = result.pop("text")
    OCR_PAGES.append({"page": number, **result})
    log(f"OCR page {number}: {result['lines']} text lines, confidence {result['confidence'] or 0:.0%}")
    return text


def extract_image(image_path):
    """Read an image (or a multi-page TIFF) with OCR, in the format of extract_pdf."""
    log("Reading the image with OCR...")
    with stage("image_preprocessing"):
        images = image_preprocessing.load_pages(image_path)
    parts = [
        f"--- Page {number} ---\n{ocr_page(pixels, number)}"
        for number, pixels in enumerate(images, start=1)
    ]
    return "\n\n".join(parts), len(images)


def ocr_scanned_pages(pdf_path, pages):
    """Fill in the PDF pages that have no usable text layer; others stay untouched."""
    scanned = [p for p in pages if visible_chars(p["text"]) < SPARSE_THRESHOLD]
    if not scanned:
        return False
    log(f"Reading {len(scanned)} scanned page(s) with OCR...")
    # The page pictures are deleted together with the folder, also after an error.
    with tempfile.TemporaryDirectory(prefix="invoice_ocr_") as folder:
        for page in scanned:
            with stage("image_preprocessing"):
                target = Path(folder) / f"page{page['page']}"
                result = subprocess.run(
                    [str(PDFTOPPM), "-f", str(page["page"]), "-l", str(page["page"]),
                     "-scale-to", str(image_preprocessing.WORK_SIDE), "-jpeg", "-singlefile",
                     str(pdf_path), str(target)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                )
                picture = target.with_suffix(".jpg")
                if result.returncode != 0 or not picture.is_file():
                    raise RuntimeError(f"pdftoppm could not turn page {page['page']} into a picture.")
                images = image_preprocessing.load_pages(picture)
            text = ocr_page(images[0], page["page"])
            if visible_chars(text) > visible_chars(page["text"]):
                page["text"] = text
    return True


def ocr_warnings():
    """Tell a person which pages the OCR engine was unsure about."""
    return [
        {"code": "LOW_OCR_CONFIDENCE", "page": p["page"],
         "message": f"Page {p['page']}: {p['low_confidence_lines'] + p['unreadable_lines']} line(s) were hard to read "
                    f"({p['unreadable_lines']} left out). Compare the OCR text with the original."}
        for p in OCR_PAGES if p["low_confidence_lines"] or p["unreadable_lines"]
    ]


def extract_txt(txt_path):

    text = txt_path.read_text(encoding="utf-8-sig", errors="replace")

    if len("".join(text.split())) < SPARSE_THRESHOLD:

        log("WARNING: TXT file contains very little text.")

    return text, None

def split_pages(text, expected_count=None):

    # PDF extraction includes explicit page markers.

    if expected_count is not None:

        matches = list(

            re.finditer(r"(?m)^--- Page (\d+) ---\s*$", text)

        )

        if len(matches) != expected_count:

            raise RuntimeError(

                f"Could not identify all page markers: expected "

                f"{expected_count}, found {len(matches)}."

            )

        pages = []

        for i, match in enumerate(matches):

            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)

            pages.append({

                "page": int(match.group(1)),

                "text": text[match.end():end].strip()

            })

        return pages

    # A TXT file is treated as one page unless it has PDF-style markers.

    matches = list(

        re.finditer(r"(?m)^--- Page (\d+) ---\s*$", text)

    )

    if matches:

        pages = []

        for i, match in enumerate(matches):

            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)

            pages.append({

                "page": int(match.group(1)),

                "text": text[match.end():end].strip()

            })

        return pages

    return [{"page": 1, "text": text.strip()}]

# ============================================================

# EXTRACTION PROMPT

# ============================================================

def compact_for_model(text):
    """Shrink pdftotext -layout output before it is sent to the model.

    Long runs of alignment spaces cost prompt tokens (slow on CPU) but carry
    no information beyond "next column", so they become three spaces. The
    original text is still used for validation and saved to *_extracted.txt.
    """
    lines = [re.sub(r"[ \t]{3,}", "   ", line.rstrip()) for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def keep_layout(text):
    """Text for a fast cloud model: columns stay where they are on the page.

    Which box a name is printed in (consignor or consignee?) is often visible
    only from its horizontal position, and here the extra spaces cost next to
    nothing. Only trailing spaces and runs of empty lines are removed.
    """
    lines = "\n".join(line.rstrip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", lines).strip("\n")


def document_block(batch):
    clean = compact_for_model if LLM.is_local else keep_layout
    return "\n\n".join(
        f"--- Page {p['page']} ---\n{clean(p['text'])}"
        for p in batch
    )


# The instructions are identical for every request, every page and every
# invoice, and they come FIRST. LM Studio (llama.cpp) keeps the work it did on
# the start of the previous prompt, so after the first request only the
# document text and any retry note at the end have to be read again.
STATIC_INSTRUCTIONS = """
You are a precise document information extraction system.
Extract only facts supported by the supplied document.
Use ONLY these fixed column names:
{columns}
GENERAL RULES
1. Never invent, guess, calculate, or fill missing values.
2. Represent absent or blank source values as "".
3. Preserve the distinction between source columns.
4. Do not combine values from different table rows.
5. Do not combine prices from different items.
6. Do not create additional column names.
7. Do not put a currency symbol alone into a monetary field.
8. Preserve printed values and their meaning.
9. Do not treat subtotal, tax, shipping, or grand-total rows
   as individual items.
LINE-ITEM TABLE RULES — CRITICAL
1. Every distinct source-table item row must become exactly
   one object in "line_items".
2. If the source has four items, return four line-item objects.
   Every distinct printed unit price or rate in the table represents a separate line item.
   Never skip a row or merge consecutive product rows.
3. Read each table row horizontally. Keep its values together.
4. Never merge two or more source rows into one item.
5. Do not put several prices into one field.
6. In tables with an "Item" or "Item Name" or "Product" column, map that name to "item_code",
   and map the "Description" column to "item_description".
7. Map explanatory or service text to "item_description".
8. Map quantity only if the source explicitly supplies it.
   A blank quantity must remain blank, not 1.
9. Map units such as hour, hours, kg, or pieces to "unit".
10. Map a printed unit price to "rate".
11. Map a printed item total to "line_amount".
12. Do not copy a rate into line_amount if the line total is blank.
13. Do not calculate a missing line total.
14. If a total cell contains only "$" or another currency symbol,
    return "" for line_amount.
15. If a cell is unclear, do not guess its value.
RATES, UNITS AND CURRENCY
- For a value such as "$50.00/hour", extract the numeric rate
  as 50.00 and the unit as "hour" when the source supports it.
- Do not place "$" alone into rate or line_amount.
- Use currency for the currency code/name if identifiable.
- Keep meaningful units and descriptions.
DISCOUNTS
- discount_amount is only for a printed monetary discount.
- Do not put a percentage such as 20% into discount_amount.
- There is no dedicated discount percentage column in this schema.
  Do not invent one or misrepresent the percentage.
HEADER RULES — LABELS MUST MATCH
- document_number is the primary identifier of the document, printed beside labels
  such as "Invoice #", "Invoice No.", "Document Number", "Document No:", "Challan No.",
  "Packing List No.", "Receipt No.", "Debit Note No.", "Credit Note No.", "PO Number",
  "Order #", or simply "No." / "No.:" / "#".
- reference_number is ONLY a separate PO/reference/order number printed beside
  a reference label. Never copy document_number into reference_number. If no
  separate reference value is printed, use "".
- document_date is the value beside "Invoice Date" or "Document Date".
- due_date is ONLY a value beside "Due Date" / "Payment Due". Never copy
  document_date into due_date. If no due date is printed, use "".
- subtotal_amount must match the amount printed beside "Subtotal" or "Total Amount before Tax".
- total_amount should match the final printed total (e.g. beside "Total", "Total Amount",
  "Total Amount after Tax", "Balance Due", "Grand Total"). Do not substitute "Amount Due"
  or a remittance amount if a separate balance/grand total is printed.
- For all monetary and numeric fields (total_amount, subtotal_amount, tax_amount, discount_amount,
  line_amount, rate, quantity), always extract the printed NUMERIC/DIGIT value (e.g. "2,90,000.00"
  or "290000.00" or "7,000"), NEVER word-form text like "Two lakh ninety thousand rupees only"
  or "Seven Thousand Only". If an amount is printed only in words and no numeric total exists,
  leave total_amount empty.
- Never calculate, sum up, or add tax to an already tax-inclusive total. Extract only the exact
  printed numeric amount that appears in the text. If a total line has only "$" with no digits, return "".
- Never calculate or derive an amount from quantity, rate, discount, or other
  values. Use the amount printed in that item's own Total column.
- Keep seller and buyer details separate where identifiable.
EXTRA SLOTS
- Use extra_1 through extra_{extra_count} only for facts not
  covered by named columns.
- Reuse a slot only for the same concept.
- Do not use extra slots instead of a suitable named field.
RECORD RULES
- Keep unrelated documents separate.
- A page that continues a table should not be treated as a new
  unrelated document.
- The "page" value must be a supplied page number.
Return ONLY valid JSON in this exact structure, compact on a single line
(no indentation, no Markdown fences, no explanations):
{{"records":[{{"page":1,"header":{{"document_type":"","document_number":"","document_date":"","seller_name":"","seller_address":"","seller_tax_id":"","buyer_name":"","buyer_address":"","buyer_tax_id":"","reference_number":"","due_date":"","currency":"","subtotal_amount":"","discount_amount":"","tax_amount":"","total_amount":"","remarks":""}},"line_items":[{{"item_code":"","item_description":"","quantity":"","unit":"","rate":"","line_amount":""}}]}}],"column_types":{{}}}}

DOCUMENT:

""".lstrip().format(columns="\n".join(FIXED_COLUMNS), extra_count=EXTRA_COUNT)


# Shorter instructions for the larger cloud models (LLM_PROMPT=concise). They
# also ask the model to leave blank fields out: the time a fast model needs is
# almost entirely the length of its answer. normalize_records() puts the
# missing fields back as "", so the JSON structure stays the same.
CONCISE_INSTRUCTIONS = """
Extract the document below into JSON. Copy printed values only: never guess, calculate or complete a value.

Output one compact JSON object, nothing else:
{{"records":[{{"page":1,"header":{{...}},"line_items":[{{...}}]}}]}}

Omit every field whose value is not printed. Use only these field names.

header:
- document_type: e.g. Invoice, Purchase Order, Delivery Note, Packing List, Receipt, Credit Note, Debit Note
- document_number: this document's own number (Invoice No., PO Number, Challan No., Receipt No., Packing List No., No.)
- document_date: date of issue, dispatch or delivery, as printed
- seller_name, seller_address, seller_tax_id: who issues, sells or ships (seller, supplier, shipper, consignor, letterhead). On a purchase order this is the supplier
- buyer_name, buyer_address, buyer_tax_id: who is billed or receives (bill to, consignee, customer, received from)
- reference_number: another document's number printed with its own label (order, PO, proforma, challan, payment reference). Never a copy of document_number
- due_date: only if printed with a due-date label
- currency: code or name if identifiable
- subtotal_amount: printed total before tax
- discount_amount: printed money amount, never a percentage
- tax_amount: printed total tax, also when labelled as a sum such as "CGST + SGST"; if only separate tax totals are printed, omit
- total_amount: printed final total in digits (grand total, balance due, total after tax). If the document prints only one overall total, whatever its label, use it here. Never an amount in words, never a part payment
- remarks: short notes or terms worth keeping

line_items, one object per product, service or cost row, in printed order:
- item_code: SKU, item code, or the short name in an "Item" column that stands next to a separate "Description" column
- item_description: full description, including text continued on the next lines
- quantity: the Qty column (hours for services; shipped quantity if ordered and shipped differ). Numbers inside a description are not the quantity
- unit: e.g. hour, pack, kg, Nos; also when printed only in the price ("/hour")
- rate: unit price, digits only ("$50.00/hour" gives rate 50.00, unit hour)
- line_amount: the amount printed in that row's own last total column, digits only

Rules:
- Text keeps its page position. Assign a value to the box or column it is printed under.
- Return every row; never merge or skip rows. Unused rows (empty, or only zeros), and subtotal, tax, shipping and total lines, are not items.
- A lone currency sign such as "$" means the value is blank: omit it.
- One record per separate document, with the number of the page it starts on. Pages continuing the same document belong to the same record. Skip pages that hold only an unfilled form.
- extra_1 to extra_{extra_count} (in header or item): other important printed facts with no field above, such as HSN code or vehicle number, written as "label: value".

DOCUMENT:

""".lstrip().format(extra_count=EXTRA_COUNT)

INSTRUCTIONS = CONCISE_INSTRUCTIONS if LLM.prompt == "concise" else STATIC_INSTRUCTIONS


def build_prompt(batch, used_keys):
    prompt = INSTRUCTIONS + document_block(batch) + "\n"
    if used_keys:
        # Varies between pages, so it goes AFTER the document to keep the
        # cached start of the prompt identical.
        prompt += (
            "\nPreviously observed approved keys: "
            + ", ".join(sorted(used_keys))
            + "\nReuse existing keys for the same concepts.\n"
        )
    return prompt

# ============================================================

# MODEL REQUESTS AND JSON PARSING

# ============================================================

def request_model(prompt, max_tokens=None):
    """Send one prompt to the configured model server and record the call."""

    messages = [
        {"role": "system", "content": "Extract document facts and return valid JSON only."},
        {"role": "user", "content": prompt},
    ]
    call = {"seconds": None, "status": llm_client.SUCCESS}
    LLM_CALLS.append(call)
    started = time.monotonic()
    try:
        with stage("llm"):
            answer = CLIENT.chat(messages, max_tokens, log=log)
    except LLMError as exc:
        call["status"] = exc.status
        raise
    finally:
        call["seconds"] = round(time.monotonic() - started, 3)
    usage = answer.get("usage") or {}
    call.update(
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        **answer["_routing"],
    )
    return answer

def _repair_json_tail(content):
    """Rescue an answer whose data is fine but whose ending is malformed.

    Small models sometimes garble the last few characters, e.g. they write
    '"column_types:{}}' (missing quote) after a perfect "records" list.
    column_types is optional, so cut it off and close the object again.
    Also tries simply closing brackets when the answer stops just short.
    Returns the parsed dict, or None if the data itself is broken.
    """
    candidates = []
    cut = content.rfind('"column_types')
    if cut > 0:
        head = content[:cut].rstrip().rstrip(",")
        candidates.append(head + "}")
    stripped = content.rstrip()
    for closing in ("}", "]}", "}]}", "}]}}", "]}]}"):
        candidates.append(stripped + closing)
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
            log("  Note: repaired a malformed ending in the model's JSON (data kept).")
            return parsed
    return None


def parse_response(raw):

    choices = raw.get("choices", [])

    if not choices:

        raise ValueError("Response has no choices.")

    choice = choices[0]

    message = choice.get("message", {})

    content = message.get("content", "")

    if not isinstance(content, str) or not content.strip():

        raise ValueError(

            f"Empty model content; finish_reason={choice.get('finish_reason')}"

        )

    content = re.sub(

        r"<think>.*?</think>",

        "",

        content,

        flags=re.DOTALL | re.IGNORECASE

    ).strip()

    content = re.sub(

        r"^\s*```(?:json)?\s*|\s*```\s*$",

        "",

        content,

        flags=re.IGNORECASE

    ).strip()

    try:

        parsed = json.loads(content)

    except json.JSONDecodeError:

        start, end = content.find("{"), content.rfind("}")

        if start < 0 or end <= start:

            raise ValueError("No JSON object found in model content.")

        try:
            parsed = json.loads(content[start:end + 1])
        except json.JSONDecodeError:
            parsed = _repair_json_tail(content[start:])
            if parsed is None:
                raise

    if not isinstance(parsed, dict):

        raise ValueError("Model output must be a JSON object.")

    if not isinstance(parsed.get("records"), list):

        raise ValueError("Model JSON must contain a records list.")

    for record in parsed["records"]:

        if not isinstance(record, dict):

            raise ValueError("Each record must be an object.")

        if not isinstance(record.get("header", {}), dict):

            raise ValueError("Record header must be an object.")

        if not isinstance(record.get("line_items", []), list):

            raise ValueError("line_items must be a list.")

    column_types = parsed.get("column_types", {})
    if isinstance(column_types, dict):
        for record in parsed.get("records", []):
            if isinstance(record, dict) and isinstance(record.get("header"), dict):
                header = record["header"]
                for col in HEADER_COLUMNS:
                    if not header.get(col) and column_types.get(col):
                        val = str(column_types[col]).strip()
                        if val.lower() not in ("text", "numeric", "date", "null", "none", "string", ""):
                            header[col] = val

    return parsed

def has_usable_extraction(parsed):

    """Return True only when at least one non-empty extracted fact exists."""

    records = parsed.get("records", [])

    if not isinstance(records, list) or not records:

        return False

    for record in records:

        if not isinstance(record, dict):

            continue

        header = record.get("header", {})

        items = record.get("line_items", [])

        if isinstance(header, dict):

            for value in header.values():

                if value not in ("", None, [], {}):

                    return True

        if isinstance(items, list):

            for item in items:

                if isinstance(item, dict):

                    for value in item.values():

                        if value not in ("", None, [], {}):

                            return True

    return False

def build_recovery_prompt(batch, used_keys, problem):
    """Retry after invalid/empty JSON: attempt-1 prompt plus a short note.

    Starting with the exact attempt-1 prompt lets LM Studio reuse its cache,
    so a retry costs only this note plus the answer.
    """
    return build_prompt(batch, used_keys) + f"""
RETRY — the previous answer was rejected: {problem}.
Inspect the visible text above and extract the facts that are actually present.
Do not return an empty record if facts are visible. Leave unknown fields as "".
Return ONLY the compact JSON object in the required structure.
"""

def _normalized_numeric(value):
    """Return the first numeric token in a value, normalized as text."""
    if value is None or value == "":
        return None
    match = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", str(value))
    if not match:
        return None
    return match.group(0).replace(",", "")


def _numeric_value(value):
    """Number behind a value, so '1,100', '1100' and '1,100.00' compare equal."""
    token = _normalized_numeric(value)
    if token is None:
        return None
    try:
        return round(float(token), 2)
    except ValueError:
        return None


def arithmetic_mismatches(parsed):
    """Items where quantity x rate is far from the printed line_amount.

    A typical cause is quantity and rate read from the wrong columns (e.g. a
    pack size like "10 gm" in the description taken as the quantity).
    Returns (record_no, item_no, quantity, rate, line_amount) tuples, and the
    number of items that had all three numbers.
    """
    mismatches, checked = [], 0
    for record_index, record in enumerate(parsed.get("records", []), start=1):
        items = record.get("line_items", []) if isinstance(record, dict) else []
        for item_index, item in enumerate(items if isinstance(items, list) else [], start=1):
            if not isinstance(item, dict):
                continue
            quantity = _numeric_value(item.get("quantity", ""))
            rate = _numeric_value(item.get("rate", ""))
            amount = _numeric_value(item.get("line_amount", ""))
            if quantity is None or rate is None or not amount:
                continue
            checked += 1
            if abs(quantity * rate - amount) > max(0.05, 0.01 * abs(amount)):
                mismatches.append((record_index, item_index, quantity, rate, amount))
    return mismatches, checked

def extraction_quality_issues(parsed, batch):
    """Detect merged rows and obvious values that contradict printed evidence."""
    issues = []
    document_text = "\n".join(page.get("text", "") for page in batch)
    normalized_text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", document_text)
    text_numbers = {
        token.replace(",", "")
        for token in re.findall(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?", normalized_text)
    }
    text_values = {v for v in map(_numeric_value, text_numbers) if v is not None}

    total_label_pattern = re.compile(
        r"\b(subtotal|grand total|total due|balance due|amount due|amount enclosed|"
        r"total fees|total costs|total amount before tax|total amount after tax|"
        r"tax|shipping|miscellaneous|discount total|"
        # Summary, banner and footer lines (e.g. "Total ₹2,399", "GST - India ...",
        # "₹2,399.00 due November 13") are not product rows.
        r"total|due|gst|igst|cgst|sgst|vat|cess)\b",
        re.IGNORECASE,
    )
    price_rows = []
    for line in document_text.splitlines():
        line_clean = line.strip()
        if not line_clean or total_label_pattern.search(line_clean):
            continue
        if re.fullmatch(r"(?:[$€£₹]|Rs\.?|INR)?\s*[\d,]+(?:\.\d+)?\s*", line_clean, re.IGNORECASE):
            continue
        if re.search(r"(?:[$€£₹]|Rs\.?|INR)\s*[\d,]+(?:\.\d+)?", line_clean, re.IGNORECASE) and re.search(r"[A-Za-z]{2,}", line_clean):
            price_rows.append(line_clean)

    for record_index, record in enumerate(parsed.get("records", []), start=1):
        items = record.get("line_items", [])
        if not isinstance(items, list):
            items = []

        for item_index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            for field in ("quantity", "rate", "line_amount"):
                value = item.get(field, "")
                if isinstance(value, str) and value.strip():
                    cleaned = re.sub(r"(?<=\d),(?=\d{2,3}(?:[.,]|\b))", "", value.strip())
                    numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", cleaned)
                    if len(numbers) > 1 and ("," in cleaned or "+" in cleaned):
                        issues.append(
                            f"record {record_index}, item {item_index}: {field} contains multiple comma-separated values ({value!r})"
                        )

            amount = _numeric_value(item.get("line_amount", ""))
            if amount is not None and amount not in text_values:
                issues.append(
                    f"record {record_index}, item {item_index}: line_amount {item.get('line_amount')!r} has no matching numeric value in source text"
                )

        if len(price_rows) >= 2 and len(items) < len(price_rows):
            single_item = items[0] if len(items) == 1 and isinstance(items[0], dict) else {}
            has_merged_content = any(
                ("+" in str(single_item.get(f, ""))) or ("\n" in str(single_item.get(f, "")))
                for f in ("item_description", "rate", "line_amount")
            ) if single_item else False
            if has_merged_content or len(items) == 1 or (len(price_rows) <= 4 and len(items) < len(price_rows)):
                issues.append(
                    f"document text has {len(price_rows)} price-bearing lines but the model returned only {len(items)} line item{'s' if len(items) != 1 else ''}"
                )

        header = record.get("header", {})
        if isinstance(header, dict):
            doc_num = str(header.get("document_number", "")).strip()
            ref_num = str(header.get("reference_number", "")).strip()
            if doc_num and ref_num and doc_num == ref_num:
                has_reference_label = re.search(
                    r"\b(?:PO\s*(?:#|No.?)?|purchase order|reference(?:\s*(?:#|no.?))?|your order #|our order #)\b",
                    document_text,
                    re.IGNORECASE,
                )
                if not has_reference_label:
                    issues.append(
                        "reference_number duplicates document_number without a clearly labeled reference field"
                    )

            doc_date = str(header.get("document_date", "")).strip()
            due_date = str(header.get("due_date", "")).strip()
            if doc_date and due_date and doc_date == due_date and not re.search(
                r"\b(?:due date|date due|payment due)\b", document_text, re.IGNORECASE
            ):
                # Demoted to a semantic warning — not a hard failure.
                # Some invoices have only one date field; the model copies it into
                # due_date, which is redundant but not structurally wrong.
                log(
                    "WARNING: due_date duplicates document_date but the source has no "
                    "explicit due-date label — value kept, flagged as semantic warning."
                )

            total_raw = str(header.get("total_amount", "")).strip()
            if total_raw and not re.search(r"\d", total_raw) and re.search(r"\b(?:only|rupees|dollars|thousand|hundred|lakh|crore)\b", total_raw, re.IGNORECASE):
                issues.append(
                    f"total_amount {total_raw!r} was extracted as words; extract the printed numeric amount from the document instead"
                )

            total_value = _numeric_value(header.get("total_amount", ""))
            if total_value is not None and total_value not in text_values:
                issues.append(
                    f"total_amount {header.get('total_amount')!r} has no matching numeric value in source text; extract only the printed total"
                )

            balance_match = re.search(
                r"\b(?:balance due|grand total|invoice total|total due|total amount after tax|total after tax)\b[^\r\n\d$€£₹]{0,40}[$€£₹]?\s*([\d,]+(?:\.\d{2})?)",
                document_text,
                re.IGNORECASE,
            )
            if balance_match and total_value is not None:
                printed_total = balance_match.group(1).replace(",", "")
                if total_value != _numeric_value(printed_total):
                    issues.append(
                        f"total_amount {header.get('total_amount')!r} does not match the printed Balance Due/Grand Total {printed_total}"
                    )

    # Quantity/rate taken from the wrong columns: retry with a specific hint.
    confusions = column_confusions(parsed, batch)
    if confusions:
        details = "; ".join(
            f"item {item_no}: you returned {q:g} x {r:g} = {q * r:g}, but that row prints "
            f"{x:g} and {y:g}, which give its line amount {a:g}"
            for item_no, q, r, a, x, y in confusions[:4]
        )
        issues.append(
            "quantity and rate were taken from the wrong columns (" + details + "). "
            "Re-read the Qty and Unit Price columns of every row; numbers inside the "
            "description (pack sizes such as '10 gm') are not the quantity"
        )

    return list(dict.fromkeys(issues))


def column_confusions(parsed, batch):
    """Items whose quantity x rate is wrong AND whose source row proves it.

    Only reported when the printed line containing the item's line_amount also
    holds two other numbers whose product is that amount (e.g. "30  13.00
    390.00") while the model used different ones. Tax-inclusive totals and
    discounts have no such pair, so they are not flagged.
    Returns (item_no, quantity, rate, amount, x, y) tuples.
    """
    mismatches, _ = arithmetic_mismatches(parsed)
    if not mismatches:
        return []
    document_text = "\n".join(page.get("text", "") for page in batch)
    normalized = re.sub(r"(?<=\d),(?=\d{3}\b)", "", document_text)
    line_values = []
    for line in normalized.splitlines():
        values = [
            v for v in (
                _numeric_value(tok)
                for tok in re.findall(r"(?<![A-Za-z\d.])\d+(?:\.\d+)?", line)
            ) if v
        ]
        if len(values) >= 3:
            line_values.append(values)

    found = []
    for _, item_no, quantity, rate, amount in mismatches:
        tolerance = max(0.05, 0.005 * amount)
        for values in line_values:
            if amount not in values:
                continue
            others = [v for v in values if v != amount]
            pair = next(
                (
                    (others[i], others[j])
                    for i in range(len(others))
                    for j in range(i + 1, len(others))
                    if abs(others[i] * others[j] - amount) <= tolerance
                    and {others[i], others[j]} != {quantity, rate}
                ),
                None,
            )
            if pair:
                found.append((item_no, quantity, rate, amount) + pair)
                break
    return found

def build_table_recovery_prompt(batch, used_keys, prior_issues):
    """Retry after failed validation: attempt-1 prompt plus the listed issues."""
    issue_text = "\n".join(f"- {issue}" for issue in prior_issues)
    return build_prompt(batch, used_keys) + f"""
RETRY — the previous answer failed validation:
{issue_text}

Correct each listed issue by re-reading the exact source labels and table rows.
- One line_items object per physical product/service row; never merge rows or
  put several quantities, rates, names or amounts into one field.
- Subtotal, tax, total, amount-due and payment lines are header facts, not items.
- A continuation line belongs to the item above it, not to a new item.
- Use printed amounts only; never calculate a line amount from rate x quantity.
- Do not copy document_number into reference_number or document_date into
  due_date unless they are separately printed with their own labels.
- If you cannot confidently identify a field, return "".
Return ONLY the compact JSON object in the required structure.
"""

def is_unused_row(item):
    """A pre-printed but unused table row: no name, and only zeros or blanks."""
    values = [v for v in item.values() if v not in ("", None)]
    named = any(item.get(k) for k in ("item_code", "item_description"))
    return bool(values) and not named and all(re.fullmatch(r"[0.,\s]+", str(v)) for v in values)


def normalize_records(parsed, batch):
    """Give every record the full fixed structure and a valid page number.

    Models may leave blank fields out; the JSON and Excel structure must not
    depend on that, so missing fields are added back as "".
    """
    pages = [p["page"] for p in batch]
    for record in parsed["records"]:
        record["header"] = {**dict.fromkeys(HEADER_COLUMNS, ""), **(record.get("header") or {})}
        record["line_items"] = [
            {**dict.fromkeys(LINE_ITEM_COLUMNS, ""), **item} if isinstance(item, dict) else item
            for item in record.get("line_items") or []
        ]
        used = [i for i in record["line_items"] if not (isinstance(i, dict) and is_unused_row(i))]
        if len(used) < len(record["line_items"]):
            log(f"  Note: left out {len(record['line_items']) - len(used)} unused table rows (no name, only zeros).")
            record["line_items"] = used
        try:
            page = int(record.get("page"))
        except (TypeError, ValueError):
            page = None
        record["page"] = page if page in pages else pages[0]


def batch_quality_issues(parsed, batch):
    """extraction_quality_issues(), also for several documents in one request.

    Each record is compared with its own pages only (its first page up to the
    page before the next record), not with another document's text.
    """
    starts = sorted({r["page"] for r in parsed["records"]})
    if len(starts) < 2:
        return extraction_quality_issues(parsed, batch)
    issues = []
    for start, following in zip(starts, starts[1:] + [float("inf")]):
        issues += [
            f"page {start}: {issue}"
            for issue in extraction_quality_issues(
                {"records": [r for r in parsed["records"] if r["page"] == start]},
                [p for p in batch if start <= p["page"] < following],
            )
        ]
    return issues


def plan_batches(pages):
    """Group pages into requests: one for a small document, more only if long."""
    batches, used = [], 0
    for page in pages:
        size = len(compact_for_model(page["text"]))
        if batches and len(batches[-1]) < LLM.batch_pages and (
            not LLM.batch_chars or used + size <= LLM.batch_chars
        ):
            batches[-1].append(page)
            used += size
        else:
            batches.append([page])
            used = size
    return batches


def process_batch(batch, batch_number, used_keys, has_prior_usable=False, empty_ok=False):
    """Extract one batch; returns (raw answer, parsed, prompt, remaining issues).

    empty_ok: other batches of this document run at the same time, so an answer
    without facts is returned instead of retried; main() judges the whole.
    """
    with stage("preprocessing"):
        first_prompt = build_prompt(batch, used_keys)
    last_error = None
    prior_issues = []
    validation_failed = False

    batch_text = "\n".join(page.get("text", "") for page in batch)
    has_source_numbers = bool(re.search(r"\d", batch_text))
    best_usable = None  # answer with the fewest issues among earlier attempts

    for attempt in range(1, 4):
        if attempt > 1 and CLIENT.remaining() < MIN_RETRY_SECONDS:
            log(f"  No time left for another attempt (deadline {LLM.deadline:g}s).")
            if best_usable is not None:
                return best_usable
            raise LLMError(
                f"Batch {batch_number}: extraction failed and the {LLM.deadline:g} second "
                f"deadline left no time to retry: {last_error}.",
                llm_client.INVALID_RESPONSE,
            )
        if attempt == 1:
            prompt = first_prompt
        elif validation_failed:
            prompt = build_table_recovery_prompt(batch, used_keys, prior_issues)
        else:
            prompt = build_recovery_prompt(batch, used_keys, last_error)

        log(f"  {LLM.label} attempt {attempt}/3...")
        attempt_start = time.time()
        try:
            raw = request_model(prompt)
            usage = raw.get("usage") or {}
            via = raw.get("_routing", {}).get("routed_via")
            log(
                f"  Model answered in {time.time() - attempt_start:.1f}s "
                f"(prompt {usage.get('prompt_tokens', '?')} tokens, "
                f"answer {usage.get('completion_tokens', '?')} tokens"
                f"{', via ' + via if via else ''})"
            )
            choices = raw.get("choices") or [{}]
            if choices[0].get("finish_reason") == "length":
                # Retrying cannot help: the same answer will be cut off again.
                raise LLMError(
                    "The model's answer was cut off before it finished (output limit "
                    "reached). " + (
                        "Increase the context length of the model in LM Studio "
                        "(e.g. 8192) and max_output_tokens in config.ini, then retry."
                        if LLM.is_local else
                        "Increase LLM_MAX_OUTPUT_TOKENS or lower LLM_BATCH_PAGES in .env, then retry."
                    ),
                    llm_client.INVALID_RESPONSE,
                )
        except RuntimeError as exc:
            # A retry that times out must not throw away an earlier usable answer.
            if best_usable is not None:
                log(
                    f"  WARNING: attempt {attempt} failed ({exc}). "
                    "Keeping the usable extraction from an earlier attempt."
                )
                return best_usable
            raise
        try:
            with stage("json_parsing"):
                parsed = parse_response(raw)
                normalize_records(parsed, batch)
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = f"invalid model JSON: {exc}"
            validation_failed = False
            log(f"  {last_error}")
            if attempt < 3:
                log("  Retrying with a stronger recovery prompt...")
            continue

        if not has_usable_extraction(parsed):
            if empty_ok:
                issues = [f"no facts extracted from pages {[p['page'] for p in batch]}"] if has_source_numbers else []
                return raw, parsed, prompt, issues
            if not has_source_numbers and has_prior_usable:
                log(f"  Note: Batch {batch_number} source text contains no numbers or data fields; empty extraction accepted.")
                return raw, parsed, prompt, []

            last_error = "model returned valid JSON but extracted no non-empty facts"
            prior_issues = [last_error]
            validation_failed = False
            log(f"  WARNING: {last_error}.")
            if attempt < 3:
                log("  Retrying with a stronger recovery prompt...")
            continue

        with stage("validation"):
            issues = batch_quality_issues(parsed, batch)
        if not issues:
            return raw, parsed, prompt, []

        if not LLM.is_local and issues == prior_issues:
            # The same answer after being told what looks wrong: the model
            # stands by it. Asking again only costs time and quota.
            log("  Same result after the correction request; keeping it with a warning.")
            return raw, parsed, prompt, issues

        if best_usable is None or len(issues) < len(best_usable[3]):
            best_usable = (raw, parsed, prompt, issues)
        prior_issues = issues
        validation_failed = True
        last_error = "extraction failed structural validation: " + "; ".join(issues)
        log("  WARNING: " + last_error)
        if attempt < 3:
            log("  Retrying because the table structure appears incorrect...")

    if best_usable is not None:
        log(
            f"  WARNING: Batch {batch_number}: validation warnings remain after 3 attempts "
            f"({'; '.join(best_usable[3])}). Keeping the attempt with the fewest."
        )
        return best_usable

    if has_prior_usable:
        issue = (
            f"Batch {batch_number} produced no usable facts after 3 attempts, "
            "but earlier batches succeeded. Preserving partial document results."
        )
        log(f"  WARNING: {issue}")
        return raw, {"records": []}, prompt, [issue]

    raise LLMError(
        f"Batch {batch_number}: extraction failed after 3 attempts: {last_error}. "
        "No Excel file was written for this run. Inspect the extracted text and "
        "response JSON, then try a different model or revise the prompt.",
        llm_client.INVALID_RESPONSE,
    )

# ============================================================
# ACCURACY WARNINGS
# ============================================================

def validate_document(records, pages):
    """Facts that look wrong or missing in a technically successful extraction.

    These never fail the document and never change a value: they tell a person
    what to check. Returns [{"code", "page", "message"}].
    """
    warnings = []
    source = re.sub(r"[\W_]+", "", " ".join(p["text"] for p in pages)).lower()
    source_values = {
        _numeric_value(token)
        for token in re.findall(r"\d[\d,]*(?:\.\d+)?", " ".join(p["text"] for p in pages))
    }

    for record in records:
        if not has_usable_extraction({"records": [record]}):
            continue
        header, items, page = record["header"], record["line_items"], record["page"]
        items = [i for i in items if isinstance(i, dict)]
        text = {k: str(header.get(k) or "").strip() for k in HEADER_COLUMNS}

        def warn(code, message):
            warnings.append({"code": code, "page": page, "message": message})

        if not text["document_number"]:
            warn("MISSING_DOCUMENT_NUMBER", "No document number was extracted.")
        if not items:
            warn("MISSING_LINE_ITEMS", "No line items were extracted.")
        for side in ("seller", "buyer"):
            name = text[f"{side}_name"]
            if not name:
                warn(f"MISSING_{side.upper()}", f"No {side} name was extracted.")
            elif re.sub(r"[\W_]+", "", name).lower() not in source:
                warn(f"{side.upper()}_NOT_IN_SOURCE", f"{side}_name {name!r} is not printed like this in the document.")
        if text["seller_name"] and text["seller_name"].lower() == text["buyer_name"].lower():
            warn("SAME_SELLER_AND_BUYER", "Seller and buyer have the same name.")

        for _, number, quantity, rate, amount in arithmetic_mismatches({"records": [record]})[0]:
            warn("LINE_AMOUNT_MISMATCH",
                 f"Item {number}: {quantity:g} x {rate:g} is not {amount:g} (tax or a discount can explain this).")

        amounts = {k: _numeric_value(text[f"{k}_amount"]) for k in ("subtotal", "discount", "tax", "total")}
        close = lambda a, b: abs(a - b) <= max(0.05, 0.001 * abs(b))
        if amounts["subtotal"] is not None and amounts["total"] is not None:
            base = amounts["subtotal"] + (amounts["tax"] or 0)
            discount = amounts["discount"] or 0
            gap = amounts["total"] - base
            # Shipping and similar charges have no own field; a gap that is
            # itself a printed number is one of those, not an error.
            if not (close(gap, 0) or close(gap, -discount) or round(gap, 2) in source_values):
                warn("TOTAL_MISMATCH",
                     f"subtotal {amounts['subtotal']:g} + tax {amounts['tax'] or 0:g} does not give total {amounts['total']:g}.")
        lines = [_numeric_value(i.get("line_amount")) for i in items]
        targets = [v for v in (amounts["subtotal"], amounts["total"]) if v is not None]
        if lines and None not in lines and targets and not any(
            close(sum(lines) - d, v) for v in targets for d in (0, amounts["discount"] or 0)
        ):
            warn("ITEMS_DO_NOT_ADD_UP", f"Line amounts add up to {sum(lines):g}, not to the subtotal or total.")
    return warnings

# ============================================================
# VALIDATE KEYS AND PRESERVE VALUES
# ============================================================

STRUCTURAL_KEYS = {
    "records", "page", "header", "line_items", "column_types"
}

def inspect_fields(obj, batch_number, location="root"):

    if isinstance(obj, dict):

        for key, value in obj.items():

            if key not in ALLOWED_COLUMNS and key not in STRUCTURAL_KEYS:

                INVENTED_KEYS.append({

                    "batch": batch_number,

                    "key": key,

                    "location": location,

                })

                log(f"WARNING: Unexpected key '{key}' at {location}.")

            inspect_fields(value, batch_number, f"{location}.{key}")

    elif isinstance(obj, list):

        for index, item in enumerate(obj):

            inspect_fields(item, batch_number, f"{location}[{index}]")

def collect_used_keys(records):

    keys = set()

    for record in records:

        header = record.get("header", {})

        items = record.get("line_items", [])

        if isinstance(header, dict):

            keys.update(k for k in header if k in ALLOWED_COLUMNS)

        if isinstance(items, list):

            for item in items:

                if isinstance(item, dict):

                    keys.update(k for k in item if k in ALLOWED_COLUMNS)

    return keys

def first_nonempty_values(records):

    examples = {}

    for record in records:

        for section in (

            record.get("header", {}),

            *(record.get("line_items", []) or [])

        ):

            if not isinstance(section, dict):

                continue

            for key, value in section.items():

                if key in ALLOWED_COLUMNS and value not in ("", None):

                    examples.setdefault(key, str(value)[:100])

    return examples

# ============================================================

# FLATTEN RECORDS

# ============================================================

def merge_row(header, item, page):

    row = {}

    for key in FIXED_COLUMNS:

        value = ""

        if isinstance(header, dict):

            value = header.get(key, "")

        if isinstance(item, dict) and key in item:

            item_value = item.get(key, "")

            if item_value not in ("", None):

                value = item_value

        row[key] = value if value is not None else ""

    row["source_page"] = page

    return row

def flatten_fixed(records):

    rows = []

    for record in records:

        header = record.get("header", {})

        items = record.get("line_items", [])

        page = record.get("page", "")

        if not isinstance(header, dict):

            header = {}

        if not isinstance(items, list):

            items = []

        if items:

            for item in items:

                rows.append(merge_row(header, item, page))

        else:

            rows.append(merge_row(header, {}, page))

    return rows

def flatten_raw(records):

    rows = []

    discovered_columns = []

    def add_column(key):

        if key not in discovered_columns:

            discovered_columns.append(key)

    for record in records:

        header = record.get("header", {})

        items = record.get("line_items", [])

        page = record.get("page", "")

        if not isinstance(header, dict):

            header = {}

        if not isinstance(items, list):

            items = []

        item_list = items if items else [{}]

        for item in item_list:

            if not isinstance(item, dict):

                item = {}

            row = {}

            for section in (header, item):

                for key, value in section.items():

                    add_column(key)

                    if key not in row or row[key] in ("", None):

                        row[key] = value

            add_column("source_page")

            row["source_page"] = page

            rows.append(row)

    return rows, discovered_columns

# ============================================================

# TYPE CONVERSION FOR FINAL EXCEL ONLY

# ============================================================

def convert_number(value, column, excel_row):
    """Convert one printed numeric value, preserving unsupported originals."""
    if value is None or value == "":
        return ""

    if isinstance(value, bool):
        return value

    if isinstance(value, (int, float)):
        return value

    text = str(value).strip()

    # Unit prices may include a unit suffix, e.g. "$50.00/hour".
    # The unit itself is handled by the extraction model in the unit column.
    if column == "rate":
        text = re.sub(
            r"\s*/\s*(?:hours?|hrs?|kilograms?|kg|pieces?|units?)\s*$",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip()

    match = re.fullmatch(
        r"(?:INR|Rs.?|₹|\$|€|£)?\s*"
        r"([-+]?\d[\d,]*(?:.\d+)?)\s*(%)?",
        text,
        flags=re.IGNORECASE,
    )

    # If fullmatch fails, the model may have included a label prefix like
    # "Balance Due: $495.00".  Strip up to the last colon-space and retry.
    if not match:
        stripped = re.sub(r"^.*:\s*", "", text).strip()
        if stripped != text:
            match = re.fullmatch(
                r"(?:INR|Rs.?|₹|\$|€|£)?\s*"
                r"([-+]?\d[\d,]*(?:.\d+)?)\s*(%)?",
                stripped,
                flags=re.IGNORECASE,
            )

    if not match:
        TYPE_WARNINGS.append({
            "column": column,
            "row": excel_row,
            "value": value,
            "expected": "numeric",
        })
        log(f"WARNING: Cannot convert {value!r} in {column}, Excel row {excel_row}.")
        return value

    number_text = match.group(1).replace(",", "")
    try:
        number = float(number_text)
        if match.group(2) == "%":
            number /= 100
        return int(number) if number.is_integer() else number
    except ValueError:
        TYPE_WARNINGS.append({
            "column": column,
            "row": excel_row,
            "value": value,
            "expected": "numeric",
        })
        log(f"WARNING: Cannot convert {value!r} in {column}, Excel row {excel_row}.")
        return value

def convert_date(value, column, excel_row):

    if value is None or value == "":

        return ""

    if isinstance(value, (date, datetime)):

        return value.date() if isinstance(value, datetime) else value

    text = str(value).strip()

    # Normalize ordinal suffixes (e.g. 22th -> 22, 1st -> 1, 2nd -> 2, 3rd -> 3)
    clean_text = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", text, flags=re.IGNORECASE)
    # Ensure comma has a space (e.g. "May,2024" -> "May, 2024")
    clean_text = re.sub(r",\s*", ", ", clean_text).strip()

    formats = [
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%B %d, %Y",
        "%b %d, %Y",
        "%d %B %Y",
        "%d %b %Y",
        "%d %B, %Y",
        "%d %b, %Y",
        "%B %d %Y",
        "%b %d %Y",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%m/%d/%y",
        "%d/%m/%y",
        "%d-%m-%y",
        # Month names with dashes/slashes, e.g. 13-JUN-2022, 11-Jun-22, 05/Dec/2026
        "%d-%b-%Y",
        "%d-%b-%y",
        "%d-%B-%Y",
        "%d-%B-%y",
        "%d/%b/%Y",
        "%d %b %y",
        "%b-%d-%Y",
        "%Y/%m/%d",
        "%d.%m.%y",
    ]

    for fmt in formats:
        for candidate in (clean_text, text):
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:
                pass

    TYPE_WARNINGS.append({

        "column": column,

        "row": excel_row,

        "value": value,

        "expected": "date",

    })

    log(f"WARNING: Cannot convert {value!r} in {column}, Excel row {excel_row}.")

    return value

def convert_final_value(column, value, excel_row, model_types):

    expected = FIXED_TYPES.get(column, model_types.get(column, "text"))

    if expected == "numeric":

        return convert_number(value, column, excel_row)

    if expected == "date":

        return convert_date(value, column, excel_row)

    return value

# ============================================================

# EXCEL WRITERS

# ============================================================

def save_workbook(rows, columns, output_path, convert=False, model_types=None):

    workbook = Workbook()

    sheet = workbook.active

    sheet.title = "Extracted Data"

    for col_number, column in enumerate(columns, start=1):

        sheet.cell(row=1, column=col_number, value=column)

    for row_number, row in enumerate(rows, start=2):

        for col_number, column in enumerate(columns, start=1):

            value = row.get(column, "")

            if convert:

                value = convert_final_value(

                    column, value, row_number, model_types or {}

                )

            cell = sheet.cell(

                row=row_number,

                column=col_number,

                value=value if value is not None else ""

            )

            if column in ("document_date", "due_date") and isinstance(

                value, (date, datetime)

            ):

                cell.number_format = "yyyy-mm-dd"

    sheet.freeze_panes = "A2"

    sheet.auto_filter.ref = sheet.dimensions

    workbook.save(output_path)

# ============================================================

# DEBUG OUTPUTS

# ============================================================

def write_json(path, value):

    path.write_text(

        json.dumps(value, indent=2, ensure_ascii=False, default=str),

        encoding="utf-8"

    )

# ============================================================

# MAIN

# ============================================================

def warmup():
    """Send the fixed instructions once so LM Studio caches them.

    The first request after LM Studio loads the model has to read the whole
    instruction block (about 1,500 tokens, roughly 1-2 minutes on a laptop CPU).
    Doing that ahead of time makes the first real invoice as fast as later ones.
    """
    if not LLM.is_local:
        log(f"Warm-up is not needed with {LLM.label}.")
        return
    started = time.time()
    request_model(STATIC_INSTRUCTIONS, max_tokens=1)
    log(f"Warm-up finished in {time.time() - started:.1f}s (instructions cached in LM Studio).")


def main():

    main_start = time.monotonic()

    parser = argparse.ArgumentParser(

        description="Extract facts from a PDF, an invoice image or a TXT file into Excel."

    )

    parser.add_argument("input_file", nargs="?", help="Input PDF, image (JPG, PNG, WebP, BMP, TIFF) or TXT file")

    parser.add_argument(

        "--output",

        help="Optional final Excel path (default: next to input, same base name)"

    )

    parser.add_argument(
        "--warmup",
        action="store_true",
        help="Only pre-load the fixed instructions into LM Studio's cache, then exit",
    )

    args = parser.parse_args()

    if args.warmup:
        warmup()
        return

    if not args.input_file:
        parser.error("input_file is required (or use --warmup)")

    input_path = Path(args.input_file).resolve()

    if not input_path.is_file():

        raise RuntimeError(f"Input file not found: {input_path}")

    extension = input_path.suffix.lower()

    is_image = extension in image_preprocessing.IMAGE_EXTENSIONS
    if extension not in (".pdf", ".txt") and not is_image:
        raise RuntimeError("Only PDF, image (JPG, PNG, WebP, BMP, TIFF) and TXT inputs are supported.")

    final_path = (

        Path(args.output).resolve()

        if args.output

        else input_path.with_suffix(".xlsx")

    )

    raw_path = final_path.with_name(final_path.stem + "_raw.xlsx")

    extracted_path = input_path.with_name(input_path.stem + "_extracted.txt")

    response_path = input_path.with_name(input_path.stem + "_response.json")

    started = time.time()

    started_at = datetime.now().isoformat(timespec="seconds")

    # A file from an earlier run must never look like the result of this one.
    performance_path = input_path.with_name(input_path.stem + "_performance.json")

    normalized_path = input_path.with_name(input_path.stem + "_normalized.json")

    for old_output in (performance_path, normalized_path):
        old_output.unlink(missing_ok=True)

    CLIENT.start_deadline(PROCESS_START - FINISH_RESERVE_SECONDS)

    accuracy_warnings = []

    def write_performance(status, error=None):
        """Timing and outcome of this run. Contains no document contents."""
        elapsed = round(time.monotonic() - PROCESS_START, 3)
        stages = stage_seconds()
        stages["startup"] = round(main_start - PROCESS_START, 3)
        routes = [c for c in LLM_CALLS if c["status"] == llm_client.SUCCESS]
        write_json(performance_path, {
            "file": input_path.name,
            "started_at": started_at,
            "finished_at": datetime.now().isoformat(timespec="seconds"),
            "elapsed_seconds": elapsed,
            "target_seconds": TARGET_SECONDS,
            "under_target": status in (llm_client.SUCCESS, llm_client.PARTIAL_SUCCESS) and elapsed < TARGET_SECONDS,
            "slowest_stage": max(stages, key=stages.get),
            "stage_seconds": stages,
            "execution_status": status,
            "accuracy_status": (
                "NOT_EVALUATED" if error else "NEEDS_REVIEW" if accuracy_warnings or QUALITY_ISSUES else "NO_WARNINGS"
            ),
            "accuracy_warning_codes": sorted({w["code"] for w in accuracy_warnings}),
            "quality_issue_count": len(QUALITY_ISSUES),
            "ocr_pages": OCR_PAGES,
            "client": LLM.provider,
            "requested_model": LLM.model,
            "routed_via": sorted({c.get("routed_via") or LLM.model for c in routes}),
            "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in routes),
            "completion_tokens": sum(c.get("completion_tokens") or 0 for c in routes),
            "llm_calls": LLM_CALLS,
            "error_type": error,
        })
        return elapsed, stages

    log("=" * 64)

    log("DOCUMENT-TO-EXCEL PIPELINE")

    log("=" * 64)

    log(f"Start time: {datetime.now():%Y-%m-%d %H:%M:%S}")

    log(f"Input: {input_path}")

    log(f"Model: {LLM.model} ({LLM.label})")

    if not LLM.is_local:
        log("NOTE: the document text is sent to a cloud provider through FreeLLMAPI.")

    log(f"Batch size: {LLM.batch_pages}")

    log(f"Temperature: {LLM.temperature}")

    log(f"Max output tokens: {LLM.max_tokens}")

    log()

    batch_responses = []

    pending = []

    all_records = []

    used_keys = set()

    model_types = {}

    try:

        log("Extracting text...")

        ocr_start = time.monotonic()
        if is_image:
            text, page_count = extract_image(input_path)
        else:
            with stage("pdf_extraction"):
                if extension == ".pdf":
                    text, page_count = extract_pdf(input_path)
                else:
                    text, page_count = extract_txt(input_path)
            ocr_start = time.monotonic()
        pages = split_pages(text, page_count)
        if extension == ".pdf" and ocr_scanned_pages(input_path, pages):
            text = "\n\n".join(f"--- Page {p['page']} ---\n{p['text']}" for p in pages)
        if OCR_PAGES:
            # The deadline is there to give up on a slow model server. Time spent
            # on OCR must not be taken from it; the total is still reported.
            CLIENT.start_deadline(PROCESS_START - FINISH_RESERVE_SECONDS + time.monotonic() - ocr_start)
        extracted_path.write_text(text, encoding="utf-8")
        log(f"Extracted text saved to: {extracted_path}")
        total_chars = sum(visible_chars(p["text"]) for p in pages)
        if total_chars < SPARSE_THRESHOLD:
            # Asking the model would only waste three slow attempts.
            raise RuntimeError(
                f"No readable text was found in this file ({total_chars} characters"
                + (" after OCR). Use a sharper, well-lit picture of the whole page." if OCR_PAGES else ").")
            )

        batches = plan_batches(pages)

        log(f"Total pages: {len(pages)}")

        log(f"Total batches: {len(batches)}")

        log()

        # A long document on a fast server: send its batches at the same time.
        # Results are still read in page order below, so the merged output does
        # not depend on which request finishes first.
        parallel = LLM.concurrency > 1 and len(batches) > 1
        if parallel:
            log(f"Sending {len(batches)} batches, up to {LLM.concurrency} at a time...")
            pool = ThreadPoolExecutor(max_workers=LLM.concurrency)
            pending = [
                pool.submit(process_batch, batch, number, set(), empty_ok=True)
                for number, batch in enumerate(batches, start=1)
            ]
            pool.shutdown(wait=False)

        for batch_number, batch in enumerate(batches, start=1):

            page_numbers = [p["page"] for p in batch]

            log(f"[{batch_number}/{len(batches)}] Batch {batch_number}: pages {page_numbers}")

            batch_start = time.time()

            has_prior_usable = any(
                has_usable_extraction({"records": [r]})
                for r in all_records
            )
            if parallel:
                raw, parsed, prompt, issues = pending[batch_number - 1].result()
            else:
                raw, parsed, prompt, issues = process_batch(
                    batch, batch_number, used_keys, has_prior_usable=has_prior_usable
                )
            QUALITY_ISSUES.extend(issues)

            inspect_fields(parsed, batch_number)

            # Show remaining column mix-ups in the web app's quality report.
            for item_no, quantity, rate, amount, x, y in column_confusions(parsed, batch):
                TYPE_WARNINGS.append({
                    "column": "quantity / rate",
                    "batch": batch_number,
                    "item": item_no,
                    "value": f"{quantity:g} x {rate:g} = {quantity * rate:g}",
                    "expected": f"the row prints {x:g} and {y:g} (= line_amount {amount:g}); check Qty and Unit Price",
                })
                log(f"WARNING: batch {batch_number}, item {item_no}: {quantity:g} x {rate:g} "
                    f"!= line_amount {amount:g}; the row prints {x:g} and {y:g}.")

            records = parsed["records"]

            new_keys = collect_used_keys(records) - used_keys

            if new_keys:

                log("New approved keys: " + ", ".join(sorted(new_keys)))

            used_keys.update(collect_used_keys(records))

            batch_types = parsed.get("column_types", {})

            if isinstance(batch_types, dict):

                model_types.update(batch_types)

            all_records.extend(records)

            batch_responses.append({

                "batch_number": batch_number,

                "page_numbers": page_numbers,

                "prompt_kind": (

                    "recovery"

                    if "\nRETRY — " in prompt

                    else ("discovery" if batch_number == 1 else "continuation")

                ),

                "prompt": prompt,

                "raw_response": raw,

                "parsed_response": parsed,

            })

            # Save progress after each successful batch.

            write_json(response_path, {

                "input_file": str(input_path),

                "batches": batch_responses,

            })

            log(f"Batch duration: {time.time() - batch_start:.2f} seconds")

            log(f"Records from batch: {len(records)}")

            log(f"Total records so far: {len(all_records)}")

            log()

        # Final safety check: never report success or write a blank workbook

        # when the model produced no usable facts across all batches.

        if not any(

            has_usable_extraction({"records": [record]})

            for record in all_records

        ):

            raise RuntimeError(

                "No usable facts were extracted from any batch. "

                "The Excel files were not written."

            )

        with stage("validation"):
            accuracy_warnings.extend(ocr_warnings())
            accuracy_warnings.extend(validate_document(all_records, pages))

        excel_start = time.monotonic()

        # Preserve the original model values and all model keys in raw Excel.

        raw_rows, raw_columns = flatten_raw(all_records)

        save_workbook(raw_rows, raw_columns, raw_path, convert=False)

        # Apply the fixed schema and type conversion only to final Excel.

        fixed_rows = flatten_fixed(all_records)

        for row_number, row in enumerate(fixed_rows, start=2):

            for key in row:

                if key not in FINAL_COLUMNS:

                    DROPPED_COLUMNS.append({

                        "row": row_number,

                        "column": key,

                    })

        dropped_names = sorted({

            item["column"] for item in DROPPED_COLUMNS

        })

        if dropped_names:

            log("Dropped columns from final Excel: " + ", ".join(dropped_names))

        save_workbook(

            fixed_rows,

            FINAL_COLUMNS,

            final_path,

            convert=True,

            model_types=model_types,

        )

        write_json(normalized_path, {"records": [
            {
                "page": record["page"],
                "header": {k: record["header"].get(k, "") for k in HEADER_COLUMNS + EXTRA_COLUMNS
                           if k in HEADER_COLUMNS or record["header"].get(k)},
                "line_items": [
                    {k: item.get(k, "") for k in LINE_ITEM_COLUMNS + EXTRA_COLUMNS
                     if k in LINE_ITEM_COLUMNS or item.get(k)}
                    for item in record["line_items"] if isinstance(item, dict)
                ],
            }
            for record in all_records
        ]})

        STAGE_INTERVALS.setdefault("excel_generation", []).append((excel_start, time.monotonic()))

        # Values that could not be converted were found while writing Excel.
        for item in TYPE_WARNINGS:
            if item["expected"] in ("numeric", "date"):
                accuracy_warnings.append({
                    "code": "INVALID_NUMBER" if item["expected"] == "numeric" else "MALFORMED_DATE",
                    "page": fixed_rows[item["row"] - 2]["source_page"],
                    "message": f"{item['column']} {item['value']!r} in Excel row {item['row']} could not be converted.",
                })

        status = llm_client.PARTIAL_SUCCESS if QUALITY_ISSUES else llm_client.SUCCESS

        report_path = input_path.with_name(

            input_path.stem + "_hardening_report.json"

        )

        write_json(report_path, {

            "input_file": str(input_path),

            "model": LLM.model,

            "execution_status": status,

            "quality_issues": QUALITY_ISSUES,

            "accuracy_warnings": accuracy_warnings,
            "ocr_pages": OCR_PAGES,

            "invented_keys": INVENTED_KEYS,

            "type_warnings": TYPE_WARNINGS,

            "dropped_columns": DROPPED_COLUMNS,

            "record_count": len(all_records),

            "excel_row_count": len(fixed_rows),

            "elapsed_seconds": round(time.time() - started, 2),

        })

        elapsed, stages = write_performance(status)

        log()

        log("=" * 64)

        log("PIPELINE COMPLETED")

        log("=" * 64)

        log(f"End time: {datetime.now():%Y-%m-%d %H:%M:%S}")

        log(f"Total pages: {len(pages)}")

        log(f"Total batches: {len(batches)}")

        log(f"Total records: {len(all_records)}")

        log(f"Rows saved: {len(fixed_rows)}")

        log(f"Total duration: {elapsed:.2f} seconds")

        log()

        log(f"Extracted text: {extracted_path}")

        log(f"Response JSON: {response_path}")

        log(f"Raw Excel: {raw_path}")

        log(f"Final Excel: {final_path}")

        log(f"Hardening report: {report_path}")

        log(f"Normalized JSON: {normalized_path}")

        log(f"Performance report: {performance_path}")

        log()

        log("Stage times: " + ", ".join(f"{name} {seconds:.2f}s" for name, seconds in stages.items()))

        if elapsed >= TARGET_SECONDS:
            slowest = max(stages, key=stages.get)
            log(f"TARGET MISSED: {elapsed:.1f}s is over {TARGET_SECONDS:g}s; slowest stage: {slowest} ({stages[slowest]:.1f}s).")

        for item in accuracy_warnings:
            log(f"CHECK page {item['page']}: {item['message']}")

        log(f"Accuracy warnings: {len(accuracy_warnings)}")

        log()

        log(f"Unexpected key occurrences: {len(INVENTED_KEYS)}")

        log(f"Type conversion warnings: {len(TYPE_WARNINGS)}")

        log(f"Dropped columns: {len(DROPPED_COLUMNS)}")

        log(status)

    except Exception as exc:

        for future in pending:
            future.cancel()

        status = getattr(exc, "status", llm_client.FAILED)

        write_performance(status, type(exc).__name__)

        # Keep successful batch responses for debugging if a later step fails.

        if batch_responses:

            write_json(response_path, {

                "input_file": str(input_path),

                "batches": batch_responses,

                "error": str(exc),

            })

        log()

        log("=" * 64)

        log(f"PIPELINE FAILED ({status})" if status != llm_client.FAILED else "PIPELINE FAILED")

        log("=" * 64)

        log(f"ERROR: {exc}")

        raise

if __name__ == "__main__":

    try:

        main()

    except Exception:

        sys.exit(1)
