# InvoiceAI web app (frontend + API adapter)

A landing site and a dashboard for the existing Document-to-Excel pipeline.
The pipeline itself (`pipeline.py`) is **unchanged**: the web app runs it as a
subprocess, exactly like `python pipeline.py <file>.pdf`, and reads its outputs.

```
frontend/  (React + TypeScript + Vite + Tailwind + Framer Motion)
   │  /api/*
   ▼
webapp/api_server.py  (Python standard library + openpyxl)
   │  subprocess, one job at a time
   ▼
pipeline.py  →  FreeLLMAPI or LM Studio  →  .xlsx + reports in webapp_data/jobs/<id>/
```

## Run it (one command)

1. Start the model server chosen in `.env` (see "Model server setup" in the README).
2. From the project folder:

```powershell
.\run_invoiceai.bat
```

   This installs/builds the frontend on first run and opens http://127.0.0.1:8765.

Manual equivalent:

```powershell
cd frontend; npm install; npm run build; cd ..
python webapp\api_server.py          # http://127.0.0.1:8765
```

## Development (hot reload)

```powershell
python webapp\api_server.py          # terminal 1
cd frontend; npm run dev             # terminal 2 -> http://localhost:5173 (proxies /api)
```

Environment variables (copy `frontend/.env.example` to `frontend/.env`):

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | empty (same origin) | API base URL used by the browser |
| `VITE_API_PROXY_TARGET` | `http://127.0.0.1:8765` | Where `npm run dev` proxies `/api` |

API server variables: `INVOICEAI_PORT` (8765), `INVOICEAI_HOST` (127.0.0.1),
`INVOICEAI_DATA_DIR` (`webapp_data`), `INVOICEAI_JOB_TIMEOUT` (3600 s).

## API endpoints (`webapp/api_server.py`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | API, model server (`llm`: label, local or cloud, reachable), pdftotext present |
| GET | `/api/stats` | total / success / failed / processing / queued counts |
| GET | `/api/invoices` | invoice history |
| POST | `/api/invoices?filename=x.pdf` | upload one PDF or image (raw body, up to 25 MB), queued for processing |
| GET | `/api/invoices/{id}` | details, normalized data, quality report, OCR text and page results, stage times, log tail |
| GET | `/api/invoices/{id}/excel` | the final Excel written by the pipeline |
| GET | `/api/invoices/{id}/json` | normalized JSON (read from that final Excel) |
| GET | `/api/invoices/{id}/original` | uploaded PDF or image (`/pdf` still works) |
| POST | `/api/invoices/{id}/retry` | re-run the pipeline on the stored file |
| DELETE | `/api/invoices/{id}` | delete the job folder and its outputs |

## Notes and limitations

- Jobs are processed **one at a time** (a single local model); extra uploads wait in a queue.
- "Normalized JSON" is the final Excel's content (fixed schema, typed values) turned
  into JSON. The pipeline itself does not write a separate normalized JSON file.
- Progress stages come from the pipeline's console output (extracting text, batch N of M, generating Excel).
- If the API server stops mid-job, that job is marked failed on restart and can be retried.
- Results from earlier CLI runs in `test_files/` are not imported into the dashboard history.
- Image upload and the camera use the same queue as PDFs. Every image is one invoice.
- Browsers allow the camera only on `localhost`/`127.0.0.1` or https.
- No authentication: the server listens on 127.0.0.1 only.
