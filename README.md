# Document-to-Excel Pipeline

Converts text-based PDF invoices into structured Excel spreadsheets using a
language model: free cloud models through
[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi), or a local Qwen 2.5
in [LM Studio](https://lmstudio.ai/).

---

## Overview

```
PDF / TXT  →  pdftotext  →  LLM (FreeLLMAPI or LM Studio)  →  JSON  →  Excel (.xlsx)
```

The pipeline:
1. Extracts text from the PDF using the bundled `pdftotext` (Poppler).
2. Groups the pages into as few requests as possible (LM Studio: one page each).
3. Validates the JSON answer; up to 3 attempts per batch, within the deadline.
4. Maps all fields to a fixed Excel schema (17 header + 6 line-item columns).
5. Writes the Excel file and a diagnostic JSON report alongside it.

---

## Prerequisites

| Requirement | Version tested |
|-------------|---------------|
| Python | 3.13.2 |
| FreeLLMAPI **or** LM Studio with `qwen2.5-3b-instruct` | see below |
| Windows | 10 / 11 (Poppler binaries bundled in `bin/`) |

---

## Installation

```powershell
# 1. Clone / copy the project folder
cd document_excel_pipeline

# 2. Install Python dependencies
pip install -r requirements.txt
```

> [!NOTE]
> `pdftotext.exe` (Poppler for Windows) is already bundled in the `bin/`
> directory — no separate Poppler installation is required.

---

## Model server setup

The pipeline talks to one of two servers, chosen with `LLM_PROVIDER` in `.env`.
Without a `.env` file it uses LM Studio, as before.

| | FreeLLMAPI | LM Studio |
|---|---|---|
| Where the model runs | Cloud providers, through a router on this computer | This computer |
| Invoice text | **Is sent to outside providers** | Stays on this computer |
| Needs | Internet and at least one free provider key | About 4 GB of free RAM |

> [!WARNING]
> With FreeLLMAPI the text of every document goes to whichever provider answers.
> Use synthetic or approved invoices only, and enable only providers whose data
> retention and training terms you accept. Free tiers have rate limits and no
> guarantees; FreeLLMAPI describes itself as meant for personal experimentation,
> not production.

### FreeLLMAPI

1. Install [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi). On Windows
   the simplest way is the desktop app from the Microsoft Store.
   (Running it from source needs Node 20 to 24.)
2. Open its dashboard, go to **Keys** and add a key from at least one provider.
   **Switch off the keyless providers (Kilo, AI Horde, OVH and others): they are
   on by default**, and Kilo logs prompts for training. If only some models of
   your provider work, choose **Model scope > Clear scope** on its key.
3. Copy the **unified key** (starts with `freellmapi-`).
4. In the project folder:

   ```powershell
   copy .env.example .env
   notepad .env
   ```

   Paste the key after `FREE_LLM_API_KEY=` and check `FREE_LLM_API_BASE_URL`:
   `http://127.0.0.1:31415/v1` for the desktop app, `http://localhost:3001/v1`
   for Docker or source.
5. See which models are available and compare a few on real samples:

   ```powershell
   python benchmark\evaluate_models.py --list
   python benchmark\evaluate_models.py auto:fast MODEL_ID
   ```

   Put the best one in `FREE_LLM_MODEL`.

### Going back to LM Studio

Set `LLM_PROVIDER=lm_studio` in `.env` (or delete `.env`), start LM Studio's
local server and run `.\load_model.bat`. Prompt, page batching and request
format are then the original ones.

---

## Configuration

First match wins: environment variable, `.env`, `config.ini`, built-in default.
The FreeLLMAPI key is read only from the environment or `.env`.
[`.env.example`](.env.example) explains every FreeLLMAPI setting;
[`config.example.ini`](config.example.ini) holds the LM Studio and PDF settings.

| Setting | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `lm_studio` | `freellmapi` or `lm_studio` |
| `FREE_LLM_API_BASE_URL` | `http://localhost:3001/v1` | Router address |
| `FREE_LLM_API_KEY` | none | Unified key |
| `FREE_LLM_MODEL` | `auto` | Model id or routing profile |
| `FREE_LLM_FALLBACK_MODEL` | empty | Used only to retry a failed request |
| `LLM_TIMEOUT_SECONDS` | 20 | One request |
| `LLM_DEADLINE_SECONDS` | 20 | Whole document; 0 = no limit |
| `LLM_MAX_RETRIES` | 2 | After 429, 5xx, connection errors and timeouts |
| `LLM_MAX_OUTPUT_TOKENS` | 4096 | Answer length limit |
| `LLM_PROMPT` | `concise` | `concise` or `full` |
| `LLM_BATCH_PAGES`, `LLM_BATCH_CHARS` | 4, 6000 | Largest single request |
| `LLM_CONCURRENCY` | 3 | Requests at once for a long document |

---

## Usage

### Process a single PDF

```powershell
python pipeline.py path\to\invoice.pdf
```

#### Outputs

For each processed file `sample.pdf`, the pipeline produces up to 7 files in the same directory:

| File | Description |
|------|-------------|
| `<name>.xlsx` | Final structured Excel spreadsheet conforming to the fixed schema |
| `<name>_raw.xlsx` | Unconverted Excel preserving raw model values and extra discovered keys |
| `<name>_hardening_report.json` | Diagnostic report with type warnings, invented keys, and execution metrics |
| `<name>_response.json` | Full prompt and raw model answer |
| `<name>_normalized.json` | Extracted records with every schema field present |
| `<name>_performance.json` | Status, stage times, tokens and routed model (no document contents) |
| `<name>_extracted.txt` | Clean text extracted from the document via pdftotext |

### Process a plain-text file

```powershell
python pipeline.py path\to\invoice.txt
```

### Status

`execution_status` in `<name>_performance.json` says whether processing worked:
`SUCCESS`, `PARTIAL_SUCCESS` (Excel written, but extraction checks still failed),
`FAILED`, `TIMEOUT`, `RATE_LIMITED` or `INVALID_RESPONSE`. The last four write no
Excel and exit with code 1.

Accuracy is separate: `accuracy_status` is `NEEDS_REVIEW` when something looks
wrong, such as a missing number or party, totals that do not add up, or an
invalid number or date. The console prints each one as `CHECK`.
`NO_WARNINGS` does not prove that the values are right.

20 seconds per document is a target, not a guarantee. `under_target` and
`slowest_stage` show what happened in each run.

---

## Web app (InvoiceAI)

A landing page and dashboard (upload, history, JSON/Excel downloads, failed
invoices) that run this pipeline. Start the model server, then run
`.\run_invoiceai.bat` and open http://127.0.0.1:8765. See [FRONTEND.md](FRONTEND.md).

---

## Testing

### Unit tests (fast, no LLM required)

```powershell
python -m unittest discover -s tests
```

They cover parsing, validation, type conversion and the Excel schema, plus the
model client and the whole command against a fake server that times out, rate
limits and returns broken answers.

### Benchmark (time and accuracy)

```powershell
python benchmark\run_benchmark.py --label B_freellmapi --pause 3
python benchmark\compare.py A_lm_studio B_freellmapi --report benchmark\BENCHMARK_REPORT.md
```

Every document is scored against `benchmark/ground_truth.json` (header fields and
line items labelled by hand from the 15 samples).

### Full integration test runner (requires a model server)

```powershell
# Run all 15 sample invoices
python test_runner.py

# Run a specific subset
python test_runner.py --samples 1,3,5,8

# Set a per-sample timeout (default 300 s)
python test_runner.py --timeout 300
```

Results are written to:

- `test_files/milestone7_test_summary.csv`
- `TEST_REPORT.md`

### PowerShell batch runner

```powershell
.\test_all_15_samples.ps1
```

---

## Project Structure

```
document_excel_pipeline/
├── pipeline.py                 # Main pipeline
├── llm_client.py               # Model server settings, requests, retries, deadline
├── .env                        # Provider and key (git-ignored; copy .env.example)
├── config.ini                  # LM Studio and PDF settings (git-ignored)
├── benchmark/                  # Ground truth, timing and accuracy comparison
├── config.example.ini          # Config template with comments
├── requirements.txt            # Python dependencies
├── README.md                   # This file
├── HANDOVER.md                 # Internship handover guide
├── TEST_REPORT.md              # Full test results (15 samples)
├── test_runner.py              # Reproducible integration test runner
├── test_all_15_samples.ps1     # PowerShell batch runner for all samples
├── bin/
│   └── pdftotext.exe           # Poppler text extractor (Windows)
├── test_files/
│   ├── sample_invoice.pdf      # Sample 1
│   ├── sample_invoice2.pdf     # Samples 2–15
│   └── …
└── tests/
    ├── test_pipeline.py        # Parsing, validation, conversion
    └── test_llm_client.py      # Client and end-to-end with a fake server
```

---

## Output Excel Schema

### Header row (one row per document)

| Column | Description |
|--------|-------------|
| `document_type` | Invoice / Quote / Delivery Note / etc. |
| `document_number` | Invoice / PO number |
| `document_date` | Issue date (ISO 8601 where possible) |
| `due_date` | Payment due date |
| `seller_name` | Vendor / supplier name |
| `seller_address` | Vendor address |
| `seller_contact` | Vendor phone / email |
| `seller_tax_id` | GST / VAT / ABN / EIN |
| `buyer_name` | Customer name |
| `buyer_address` | Customer address |
| `buyer_contact` | Customer phone / email |
| `buyer_tax_id` | Customer tax ID |
| `currency` | Currency code (USD, INR, AUD, …) |
| `total_amount` | Grand total / invoice total |
| `tax_amount` | GST / VAT / tax total |
| `reference_number` | PO number / reference |
| `notes` | Terms, payment instructions, free-text |

### Line items (one row per line item)

| Column | Description |
|--------|-------------|
| `item_description` | Product / service name |
| `quantity` | Units |
| `unit` | Unit of measure |
| `rate` | Unit price |
| `line_amount` | Extended price |
| `item_tax` | Line-level tax |

### Extra columns

`extra_1` … `extra_10` — overflow fields for any data the LLM finds that
does not fit the fixed schema.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| `Cannot connect to FreeLLMAPI` | Router not running or wrong port | Start it; check `FREE_LLM_API_BASE_URL` |
| `RATE_LIMITED` | Free quota used up | Wait, or add another provider key |
| `TIMEOUT` | Provider too slow | Choose a faster model with `evaluate_models.py` |
| `Cannot connect to LM Studio` | LM Studio not running | Start LM Studio and load the model |
| Excel not generated | Validation failed after 3 LLM retries | Check `_hardening_report.json` for the error detail |
| All fields blank | PDF is scanned (image-only) | OCR is out of scope — use a text-based PDF |
| Date appears as text | Unusual date format | Check `convert_date()` in `pipeline.py`; add the format string |
| `RuntimeError: Batch N: extraction failed` | Model hallucinated badly 3× | Try a larger model in LM Studio (`qwen2.5-7b-instruct`) |

---

## Known Limitations

- **Scanned / image PDFs**: `pdftotext` extracts no text from image-only pages. OCR integration is out of scope for this version.
- **Word-form amounts**: Values like *"Seven Thousand Five Hundred"* are kept as-is (not converted to numbers).
- **Calculated amounts**: If a document shows a unit price but the extended amount is calculated (e.g., after a discount), the LLM may compute the pre-discount figure. The pipeline logs a warning but still writes the extracted value.
- **Model non-determinism**: At `temperature=0.1`, output is mostly stable but can vary between runs.
- **Windows only**: Poppler binaries in `bin/` are Windows x64 executables.

---

## License

Internal project — not for public distribution.
