# Internship Handover Guide — Document-to-Excel Pipeline

**Project**: `document_excel_pipeline`  
**Handover date**: October 2026  
**Status**: Functional. In December 2026 all 15 samples produced Excel through FreeLLMAPI; 13 passed every accuracy check (`benchmark/BENCHMARK_REPORT.md`).

---

## 1. What This Project Does

This tool automates the conversion of invoices (PDFs, scanned PDFs, images and
camera scans) into structured Excel spreadsheets. You point it at a file; an AI model reads the invoice and fills in
a fixed spreadsheet schema.

The model is reached through `llm_client.py`, which supports two servers:

- **FreeLLMAPI** (`LLM_PROVIDER=freellmapi`): free cloud models. Invoice text is
  sent to outside providers, so use synthetic or approved invoices only.
- **LM Studio** (`LLM_PROVIDER=lm_studio`, also the default without a `.env`):
  Qwen 2.5 3B on this computer. Slower, but the text stays here.

Setup and switching back are described under "Model server setup" in the README.

---

## 2. Quick-Start Checklist

Complete these steps in order before running anything:

- [ ] Install **Python 3.10+** (tested with 3.13.2)
- [ ] Run `python -m pip install -r requirements.txt` (includes the OCR packages, about 300 MB)
- [ ] Set up **FreeLLMAPI or LM Studio** (README, "Model server setup")
- [ ] Run a quick test: `python pipeline.py test_files/sample_invoice.pdf`
- [ ] Check the output: `test_files/sample_invoice.xlsx` should appear

---

## 3. How to Run

### Single invoice
```powershell
python pipeline.py path\to\invoice.pdf
python pipeline.py path\to\photo.jpg
```

The Excel file and a JSON diagnostic report are written next to the input file.

### Batch test all 15 samples
```powershell
python test_runner.py
```

Results appear in `TEST_REPORT.md` and `test_files/milestone7_test_summary.csv`.

---

## 4. Folder Structure (what matters)

```
document_excel_pipeline/
├── pipeline.py          ← Extraction, prompts, validation, Excel
├── llm_client.py        ← Model server settings, requests, retries, deadline
├── image_preprocessing.py ← Opens, checks and prepares images
├── ocr_engine.py        ← Local OCR, page layout as text
├── .env                 ← Provider and key (never commit)
├── config.ini           ← LM Studio and PDF settings
├── benchmark/           ← Ground truth, timing and accuracy comparison
├── requirements.txt     ← pip dependencies
├── README.md            ← Full documentation
├── test_runner.py       ← Integration test runner
├── tests/
│   └── test_*.py        ← Unit tests (need no model server)
├── bin/
│   ├── pdftotext.exe    ← PDF text extractor — do NOT delete
│   └── pdftoppm.exe     ← Page renderer for scanned PDFs — do NOT delete
└── test_files/          ← 15 sample invoices + their Excel outputs
```

---

## 5. Configuration Reference

FreeLLMAPI settings are in `.env`, LM Studio settings in `config.ini`. The README's
configuration table lists them with their defaults.

---

## 6. Running the Tests

### Unit tests (no model server needed)
```powershell
python -m unittest discover -s tests
```

### Benchmark
`benchmark/run_benchmark.py` times each stage; `benchmark/compare.py` scores the Excel
files against `benchmark/ground_truth.json`. Choose a model with
`benchmark/evaluate_models.py`. `benchmark/ocr_benchmark.py` does the same for images
and scanned PDFs.

### Integration tests (need a model server)
```powershell
python test_runner.py --samples 1,3,5,8 --timeout 300
```

---

## 7. Understanding the Code

| Function | What it does |
|-------|-------------|
| `extract_pdf()` | Runs `pdftotext.exe`, one text block per page |
| `extract_image()` | Reads an image or multi-page TIFF with OCR, one text block per page |
| `ocr_scanned_pages()` | Reads only the PDF pages without usable text with OCR |
| `load_pages()` (`image_preprocessing.py`) | Checks and prepares the pictures |
| `read_page()` (`ocr_engine.py`) | OCR for one page; `page_rotation()` and `layout_text()` rebuild the layout |
| `plan_batches()` | Groups pages into requests; small documents use one |
| `build_prompt()` | `CONCISE_INSTRUCTIONS` or `STATIC_INSTRUCTIONS` plus the document |
| `LLMClient.chat()` (`llm_client.py`) | HTTP request, retries, `Retry-After`, deadline, routed model |
| `parse_response()`, `normalize_records()` | Reads the JSON and adds blank fields back |
| `batch_quality_issues()` | Problems that cause a correction request |
| `validate_document()` | Accuracy warnings for a person; never changes a value |
| `save_workbook()`, `convert_number()`, `convert_date()` | Excel and types |
| `main()` | Runs the stages and writes `_performance.json` |

### From the upload button to the Excel file
1. **Upload Image / Scan Invoice** (`frontend/src/components/UploadPanel.tsx`) adds
   chosen files or a photo from `CameraCapture.tsx` to the list.
2. **Process Invoice** sends each file to `POST /api/invoices?filename=...`, the same
   endpoint PDFs use.
3. `handle_upload()` (`webapp/api_server.py`) checks type, size and that the image
   opens, saves it in its own job folder and queues it.
4. `run_job()` starts `pipeline.py` on the file. OCR turns it into the same
   `--- Page N ---` text `extract_pdf()` produces; everything after that is shared.
5. The detail panel shows the OCR text, JSON, warnings, times and the Excel download.

`ocr_engine.py` calls RapidOCR's single steps, so its version is pinned in
`requirements.txt`. Run `tests/test_ocr.py` before raising it.

### Retry logic
For each batch of pages, the pipeline tries up to 3 prompts:
1. **Normal prompt** — full schema template
2. **Recovery prompt** — stricter instructions, includes the previous bad output
3. **Table-recovery prompt** — lists the failed checks

With FreeLLMAPI this also stops at the deadline, or when a correction returns the
same result. If no attempt gives usable facts, **no Excel is written**.

### Free limits
Each Gemini model allowed about 20 requests a day on the free tier. When one is
used up, the pipeline switches to `FREE_LLM_FALLBACK_MODEL`. When both are, the
status is `RATE_LIMITED`.

---

## 8. Known Issue — Sample 8

`sample_invoice8.pdf` is a multi-section invoice with a 20% discount row.
The LLM calculates the pre-discount line amount (\$400) instead of reading the
printed post-discount total (\$320). This is a model reasoning limitation, not
a code bug.

**Current behaviour**: The pipeline succeeds, but `line_amount` for the
WebDev row will show `$400` instead of `$320`. A semantic warning is logged.

**If you want to fix it properly**: Either switch to a larger model
(`qwen2.5-7b-instruct`) or post-process the line amount by checking the
`line_amount` against numbers literally present in the PDF text.

---

## 9. Adding a New Invoice Type

The pipeline is general-purpose. For a new invoice:
1. Place the PDF in `test_files/` (or any path).
2. Run `python pipeline.py path\to\invoice.pdf`.
3. Inspect `_hardening_report.json` if the output looks wrong.
4. If a field is being missed, check whether the field name is in
   `HEADER_COLUMNS` (line ~90 of `pipeline.py`). If not, use an `extra_N` column.

---

## 10. Common Errors and Fixes

| Error | Fix |
|-------|-----|
| `Cannot connect to LM Studio` / `FreeLLMAPI` | That server is not running, or the address is wrong |
| `FREE_LLM_API_KEY is not set` | Copy `.env.example` to `.env` and paste the unified key |
| `RuntimeError: Batch N: extraction failed after 3 attempts` | Try a larger Qwen model in LM Studio, or simplify the invoice |
| `No readable text was found` | The page is blank, or the picture is too blurry or small |
| `The OCR engine is not installed` | Run `python -m pip install -r requirements.txt` |
| Date shows as `"January 25, 2016"` (text, not date) | This is handled — but check `convert_date()` if a new format appears |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` |

---

## 11. Git History

The repo tracks all changes from the baseline:

```powershell
git log --oneline
```

The baseline commit is tagged **"Baseline: restored working version"** so you
can always diff against it:

```powershell
git diff HEAD~1 pipeline.py
```

---

## 12. Next Steps / Suggestions for Future Developers

- **OCR speed**: Every image loads the OCR models again (a few seconds). A process that stays open would avoid this, but keeps about 650 MB of memory in use.
- **OCR of real photos**: Build a small labelled set of real phone photos; only simulated ones were tested.
- **Larger model**: `qwen2.5-7b-instruct` gives more accurate extraction but is slower.
- **Web UI**: Wrap `pipeline.py` in a simple Flask endpoint for drag-and-drop uploads.
- **Batch input folder**: Add a CLI flag `--folder` to process an entire directory of PDFs.
- **Confidence scores**: Ask the LLM to return a confidence field per extraction and flag low-confidence cells in the Excel.

---

*For technical questions about the code, start with the README and the inline
comments in `pipeline.py`. The unit tests in `tests/test_pipeline.py` are also
a good reference for how each function behaves.*
