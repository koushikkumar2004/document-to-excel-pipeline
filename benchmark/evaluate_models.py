"""Compare FreeLLMAPI models on real samples before choosing FREE_LLM_MODEL.

    python benchmark/evaluate_models.py --list
    python benchmark/evaluate_models.py auto:fast MODEL_ID_1 MODEL_ID_2
    python benchmark/evaluate_models.py auto:fast --samples 1-15 --prompt full

The default samples are the ones that were hardest so far: blank price cells
(2), a discount row (8), boxes told apart only by position (6), several pages
with 20 items (12) and a long service invoice (7).
Documents are sent to outside providers: the bundled samples only.
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import configparser

import compare
import llm_client

METRICS = [
    "**Delivered in under 20 s**", "Median time", "P95 time", "Valid JSON answers",
    "Completeness (expected header fields filled)", "Header field accuracy", "Line items found",
    "Line-item field accuracy", "Extra (invented) line items", "Document total correct",
    "Accuracy Pass / Partial / Fail",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="*")
    ap.add_argument("--list", action="store_true", help="show the models that can answer now")
    ap.add_argument("--samples", default="2,6,7,8,12")
    ap.add_argument("--prompt", choices=["concise", "full"], default="concise")
    ap.add_argument("--pause", type=float, default=3, help="seconds between documents (free rate limits)")
    args = ap.parse_args()

    os.environ["LLM_PROVIDER"] = "freellmapi"
    settings = llm_client.load_settings(configparser.ConfigParser())
    if args.list or not args.models:
        response = requests.get(settings.base_url + "/models", params={"available": "true"},
                                headers={"Authorization": f"Bearer {settings.api_key}"}, timeout=15)
        response.raise_for_status()
        for model in response.json()["data"]:
            print(model["id"])
        return

    os.environ["LLM_PROMPT"] = args.prompt
    runs = {}
    for model in args.models:
        label = "model_" + re.sub(r"[^A-Za-z0-9.]+", "-", model) + f"_{args.prompt}"
        print(f"\n== {model} ==", flush=True)
        (HERE / "runs" / label / "timings.json").unlink(missing_ok=True)
        subprocess.run(
            [sys.executable, str(HERE / "run_benchmark.py"), "--label", label,
             "--samples", args.samples, "--pause", str(args.pause)],
            env={**os.environ, "FREE_LLM_MODEL": model, "FREE_LLM_FALLBACK_MODEL": ""}, check=True)
        runs[model] = compare.load_run(label)

    print("\n| Metric | " + " | ".join(runs) + " |\n|:--|" + "--:|" * len(runs))
    tables = [dict(compare.summary(run)) for run in runs.values()]
    for metric in METRICS:
        print(f"| {metric} | " + " | ".join(t[metric] for t in tables) + " |")
    for model, run in runs.items():
        served = {c["routing"].get("routed_via") for d in run for c in d.get("llm_calls", [])}
        print(f"\n{model} was served by: {', '.join(sorted(filter(None, served))) or 'nothing'}")


if __name__ == "__main__":
    main()
