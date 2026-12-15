"""Score benchmark runs against ground_truth.json and write the comparison.

    python benchmark/compare.py A_lm_studio
    python benchmark/compare.py A_lm_studio B_freellmapi --report benchmark/BENCHMARK_REPORT.md

Reads the final .xlsx of every document (what a user actually gets), not the
model's raw answer. Documents without an Excel file count as 0 correct.
"""
import argparse
import json
import math
import re
import statistics
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path

import openpyxl

HERE = Path(__file__).resolve().parent
TARGET = 20.0
TRUTH = json.loads((HERE / "ground_truth.json").read_text("utf-8"))["samples"]


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def blank(value):
    return value is None or str(value).strip() == ""


def matches(expected, actual):
    if isinstance(expected, dict):
        return any(matches(e, actual) for e in expected["any"])
    if expected is None:
        return blank(actual)
    if blank(actual):
        return False
    if isinstance(expected, (int, float)):
        try:
            return abs(float(str(actual).replace(",", "")) - expected) < 0.005
        except ValueError:
            return False
    if isinstance(actual, (date, datetime)):
        return actual.strftime("%Y-%m-%d") == expected
    e, a = norm(expected), norm(actual)
    if not a:
        return False
    if re.search(r"\d", e) and " " not in expected.strip():
        return e == a  # identifiers must be exact
    return e == a or e in a or (len(a) >= 5 and a in e) or SequenceMatcher(None, e, a).ratio() >= 0.85


def name_score(expected, row):
    """How well an Excel row matches an expected item (0 = not this item)."""
    text = norm(f"{row.get('item_code') or ''} {row.get('item_description') or ''}")
    numbers = sum(
        matches(expected[k], row.get(k)) for k in ("quantity", "rate", "line_amount")
        if expected[k] is not None
    )
    if expected["name"] is None:
        return numbers
    name = norm(expected["name"])
    if not text:
        return 0
    exact = name in text
    close = SequenceMatcher(None, name, text[:len(name) + 10]).ratio()
    # Same name on several rows (e.g. "Mobile Coach" / "... for Windows"):
    # the numbers and the closer text decide.
    return (2 + close + numbers) if exact or close >= 0.7 else 0


def read_rows(path):
    sheet = openpyxl.load_workbook(path, data_only=True).active
    head = [c.value for c in sheet[1]]
    return [dict(zip(head, [c.value for c in r])) for r in sheet.iter_rows(min_row=2)]


ITEM_KEYS = ("item_code", "item_description", "quantity", "unit", "rate", "line_amount")


def score_document(records, rows):
    s = {"header_ok": 0, "header_total": 0, "items_found": 0, "items_total": 0,
         "item_fields_ok": 0, "item_fields_total": 0, "extra_items": 0,
         "filled_ok": 0, "filled_total": 0, "total_ok": None, "errors": []}
    for record in records:
        page_rows = [r for r in rows if str(r.get("source_page")) == str(record["page"])]
        if not page_rows and len(records) == 1:
            page_rows = rows
        first = page_rows[0] if page_rows else {}
        for field, expected in record["header"].items():
            ok = bool(page_rows) and matches(expected, first.get(field))
            s["header_total"] += 1
            s["header_ok"] += ok
            if expected is not None and not isinstance(expected, dict):
                s["filled_total"] += 1
                s["filled_ok"] += not blank(first.get(field))
            if field == "total_amount":
                s["total_ok"] = ok if s["total_ok"] is None else (s["total_ok"] and ok)
            if not ok:
                s["errors"].append(f"p{record['page']} {field}: expected {expected!r}, got {first.get(field)!r}")
        free = [r for r in page_rows if any(not blank(r.get(k)) for k in ITEM_KEYS)]
        pairs = sorted(
            ((name_score(item, row), i, j) for i, item in enumerate(record["items"]) for j, row in enumerate(free)),
            key=lambda t: -t[0])
        found, used = {}, set()
        for score, i, j in pairs:
            if score > 0 and i not in found and j not in used:
                found[i] = free[j]
                used.add(j)
        for i, item in enumerate(record["items"]):
            row = found.get(i)
            s["items_total"] += 1
            s["items_found"] += row is not None
            if row is None:
                s["errors"].append(f"p{record['page']} item missing: {item['name']}")
            for key, expected in item.items():
                if key == "name":
                    continue
                s["item_fields_total"] += 1
                ok = row is not None and matches(expected, row.get(key))
                s["item_fields_ok"] += ok
                if row is not None and not ok:
                    s["errors"].append(f"p{record['page']} {item['name']} / {key}: expected {expected!r}, got {row.get(key)!r}")
        s["extra_items"] += len(free) - len(used)
    checks = s["header_total"] + s["item_fields_total"]
    good = s["header_ok"] + s["item_fields_ok"]
    s["overall"] = good / checks
    complete = s["items_found"] == s["items_total"] and not s["extra_items"]
    s["status"] = "FAIL" if not rows else "PASS" if good == checks and complete else "PARTIAL"
    return s


def load_run(label):
    run = HERE / "runs" / label
    timings = json.loads((run / "timings.json").read_text("utf-8"))
    out = []
    for sid, records in TRUTH.items():
        t = timings.get(sid)
        if t is None:
            continue
        stem = "sample_invoice" + ("" if sid == "1" else sid)
        excel = run / f"{stem}.xlsx"
        # An Excel file only counts when the pipeline itself reported success.
        ok = t["exit_code"] == 0 and excel.exists()
        perf_file = run / f"{stem}_performance.json"
        perf = json.loads(perf_file.read_text("utf-8")) if perf_file.exists() else {}
        status = perf.get("execution_status") or ("SUCCESS" if ok else "TIMEOUT" if t["exit_code"] == "KILLED" else "FAILED")
        out.append({**t, "status": status, "ok": ok, "score": score_document(records, read_rows(excel) if ok else [])})
    return out


def percentile(values, p):
    values = sorted(values)
    return values[max(0, math.ceil(p / 100 * len(values)) - 1)]


def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "n/a"


def summary(run):
    total = lambda key: sum(d["score"][key] for d in run)
    n = len(run)
    walls = [d["wall_seconds"] for d in run]
    done = [d["wall_seconds"] for d in run if d["ok"]]
    calls = [c for d in run for c in d.get("llm_calls", [])]
    answered = [c for c in calls if not c["error"]]
    bad_json = sum(d.get("json_errors", 0) for d in run)
    with_total = [d for d in run if d["score"]["total_ok"] is not None]
    rows = [
        ("Documents", str(n)),
        ("Excel delivered", pct(len(done), n)),
        ("**Delivered in under 20 s**", pct(sum(w < TARGET for w in done), n)),
        ("Mean time", f"{statistics.mean(walls):.2f} s"),
        ("Median time", f"{statistics.median(walls):.2f} s"),
        ("P95 time", f"{percentile(walls, 95):.2f} s"),
        ("Fastest / slowest", f"{min(walls):.2f} s / {max(walls):.2f} s"),
        ("Median time, delivered only", f"{statistics.median(done):.2f} s" if done else "n/a"),
        ("LLM calls per document", f"{len(calls) / n:.2f}"),
        ("Valid JSON answers", pct(len(answered) - bad_json, len(answered))),
        ("Completeness (expected header fields filled)", pct(total("filled_ok"), total("filled_total"))),
        ("Header field accuracy", pct(total("header_ok"), total("header_total"))),
        ("Line items found", pct(total("items_found"), total("items_total"))),
        ("Line-item field accuracy", pct(total("item_fields_ok"), total("item_fields_total"))),
        ("Extra (invented) line items", str(total("extra_items"))),
        ("Document total correct", pct(sum(d["score"]["total_ok"] for d in with_total), len(with_total))),
        ("Accuracy Pass / Partial / Fail", " / ".join(str(sum(d["score"]["status"] == s for d in run)) for s in ("PASS", "PARTIAL", "FAIL"))),
    ]
    return rows


def stage_rows(run):
    names = ["python_imports", "pdf_extraction", "preprocessing", "llm", "json_parsing", "validation", "excel_generation"]
    grand = sum(d["wall_seconds"] for d in run)
    for name in names:
        values = [d["stages"][name] for d in run if name in d.get("stages", {})]
        if values:
            yield name, statistics.median(values), max(values), 100 * sum(values) / grand


def detail_table(run):
    lines = ["| # | Time (s) | LLM (s) | Calls | Tokens in/out | Routed via | Status | Accuracy | Header | Items | Item fields |",
             "|--:|--:|--:|--:|:--|:--|:--|:--|:--|:--|:--|"]
    for d in run:
        s = d["score"]
        calls = d.get("llm_calls", [])
        tin = sum((c["usage"].get("prompt_tokens") or 0) for c in calls)
        tout = sum((c["usage"].get("completion_tokens") or 0) for c in calls)
        via = ", ".join(dict.fromkeys(c["routing"].get("routed_via") or c["model"] or "-" for c in calls)) or "-"
        lines.append(
            f"| {d['sample']} | {d['wall_seconds']:.2f} | {d.get('stages', {}).get('llm', 0):.2f} | {len(calls)} | {tin}/{tout} | {via} "
            f"| {d['status']} | {s['status']} | {s['header_ok']}/{s['header_total']} | {s['items_found']}/{s['items_total']} "
            f"| {s['item_fields_ok']}/{s['item_fields_total']} |")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labels", nargs="+")
    ap.add_argument("--report")
    args = ap.parse_args()
    runs = {label: load_run(label) for label in args.labels}
    lines = [f"_Generated by `benchmark/compare.py` on {datetime.now():%Y-%m-%d %H:%M}. Time is wall-clock for the whole command, including Python start-up._", ""]
    tables = {label: dict(summary(run)) for label, run in runs.items()}
    lines += ["| Metric | " + " | ".join(runs) + " |", "|:--|" + "--:|" * len(runs)]
    for metric in next(iter(tables.values())):
        lines.append(f"| {metric} | " + " | ".join(t[metric] for t in tables.values()) + " |")
    for label, run in runs.items():
        lines += ["", f"## {label}: where the time goes", "", "| Stage | Median (s) | Max (s) | Share of total |", "|:--|--:|--:|--:|"]
        lines += [f"| {n} | {m:.3f} | {x:.3f} | {p:.1f}% |" for n, m, x, p in stage_rows(run)]
        lines += ["", f"## {label}: per document", ""] + detail_table(run)
        lines += ["", f"## {label}: accuracy differences", ""]
        for d in run:
            if not d["ok"]:
                lines.append(f"- Sample {d['sample']}: no Excel. {d['error']}")
            elif d["score"]["errors"] or d["score"]["extra_items"]:
                extra = f" (+{d['score']['extra_items']} extra rows)" if d["score"]["extra_items"] else ""
                lines.append(f"- Sample {d['sample']}{extra}: " + "; ".join(d["score"]["errors"]))
    text = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
