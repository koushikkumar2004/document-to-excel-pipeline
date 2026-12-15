"""Run the 15 sample documents through one pipeline file and save timings.

    python benchmark/run_benchmark.py --label A_lm_studio --pipeline old/pipeline.py
    python benchmark/run_benchmark.py --label B_freellmapi

The PDFs are copied to benchmark/runs/<label>/ first, so the outputs already
stored in test_files/ are never touched. Score a run with compare.py.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent


def sample_ids(text):
    ids = []
    for part in text.split(","):
        start, _, end = part.partition("-")
        ids.extend(range(int(start), int(end or start) + 1))
    return ids


def sample_file(sample_id):
    return f"sample_invoice{'' if sample_id == 1 else sample_id}.pdf"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--pipeline", default=str(PROJECT / "pipeline.py"))
    ap.add_argument("--samples", default="1-15")
    ap.add_argument("--timeout", type=int, default=900, help="hard stop per document (s)")
    ap.add_argument("--pause", type=float, default=0, help="seconds between documents (rate limits)")
    args = ap.parse_args()

    run_dir = HERE / "runs" / args.label
    run_dir.mkdir(parents=True, exist_ok=True)
    results_path = run_dir / "timings.json"
    results = json.loads(results_path.read_text("utf-8")) if results_path.exists() else {}

    for order, sid in enumerate(sample_ids(args.samples), start=1):
        source = PROJECT / "test_files" / sample_file(sid)
        for old in run_dir.glob(f"{source.stem}[._]*"):
            old.unlink()
        document = run_dir / source.name
        shutil.copyfile(source, document)
        stage_file = run_dir / f"{source.stem}_stages.json"
        started_at = datetime.now().isoformat(timespec="seconds")
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, str(HERE / "stage_timer.py"), args.pipeline, str(document), str(stage_file)],
                cwd=PROJECT, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=args.timeout,
            )
            exit_code, output = proc.returncode, proc.stdout + proc.stderr
        except subprocess.TimeoutExpired as exc:
            exit_code = "KILLED"
            output = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        wall = round(time.perf_counter() - start, 2)
        (run_dir / f"{source.stem}_console.log").write_text(output, encoding="utf-8")
        excel = document.with_suffix(".xlsx").exists()
        error = next((l for l in output.splitlines() if l.startswith("ERROR")), "")
        results[str(sid)] = {
            "sample": sid, "order": order, "started_at": started_at,
            "wall_seconds": wall, "exit_code": exit_code, "excel_written": excel,
            "error": error[:300],
            **(json.loads(stage_file.read_text("utf-8")) if stage_file.exists() else {}),
        }
        results_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"sample {sid:>2}: {wall:>7.2f}s exit={exit_code} excel={excel} {error[:120]}", flush=True)
        if args.pause:
            time.sleep(args.pause)


if __name__ == "__main__":
    main()
