"""Run one pipeline file on one document and record how long each stage took.

Used by run_benchmark.py. It wraps functions from the outside, so the old
(LM Studio) and new pipeline are measured in exactly the same way and neither
needs to contain any benchmark code.

    python stage_timer.py <pipeline.py> <document> <timings.json>
"""
import functools
import importlib.util
import json
import sys
import time
from pathlib import Path

# pipeline function -> stage name
STAGES = {
    "extract_pdf": "pdf_extraction",
    "split_pages": "preprocessing",
    "build_prompt": "preprocessing",
    "build_recovery_prompt": "preprocessing",
    "build_table_recovery_prompt": "preprocessing",
    "request_model": "llm",
    "parse_response": "json_parsing",
    "extraction_quality_issues": "validation",
    "validate_document": "validation",
    "inspect_fields": "validation",
    "flatten_raw": "excel_generation",
    "flatten_fixed": "excel_generation",
    "save_workbook": "excel_generation",
}


def union_seconds(spans):
    """Total time covered; nested and parallel calls are not counted twice."""
    total, covered_to = 0.0, float("-inf")
    for start, end in sorted(spans):
        total += max(0.0, end - max(start, covered_to))
        covered_to = max(covered_to, end)
    return total


def main():
    pipeline_path, document, out_path = map(Path, sys.argv[1:4])
    process_start = time.perf_counter()
    sys.path.insert(0, str(pipeline_path.parent))
    spec = importlib.util.spec_from_file_location("pipeline", pipeline_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["pipeline"] = module
    spec.loader.exec_module(module)

    intervals = {"python_imports": [(process_start, time.perf_counter())]}
    llm_calls = []

    def wrap(name, stage):
        original = getattr(module, name)

        @functools.wraps(original)
        def timed(*args, **kwargs):
            start = time.perf_counter()
            result, error = None, None
            try:
                result = original(*args, **kwargs)
                return result
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                elapsed = time.perf_counter() - start
                intervals.setdefault(stage, []).append((start, start + elapsed))
                if name == "request_model":
                    result = result if isinstance(result, dict) else {}
                    llm_calls.append({
                        "seconds": round(elapsed, 3),
                        "usage": result.get("usage") or {},
                        "model": result.get("model"),
                        "routing": result.get("_routing") or {},
                        "finish_reason": (result.get("choices") or [{}])[0].get("finish_reason"),
                        "error": error,
                    })

        setattr(module, name, timed)

    for name, stage in STAGES.items():
        if hasattr(module, name):
            wrap(name, stage)

    json_errors = []
    parse = module.parse_response

    def counted_parse(raw):
        try:
            return parse(raw)
        except Exception as exc:
            json_errors.append(type(exc).__name__)
            raise

    module.parse_response = counted_parse

    exit_code = 0
    sys.argv = [str(pipeline_path), str(document)]
    try:
        module.main()
    except SystemExit as exc:
        exit_code = exc.code if isinstance(exc.code, int) else 1
    except Exception:
        exit_code = 1
    finally:
        out_path.write_text(json.dumps({
            "stages": {k: round(union_seconds(v), 4) for k, v in intervals.items()},
            "llm_calls": llm_calls,
            "json_errors": len(json_errors),
            "process_seconds": round(time.perf_counter() - process_start, 3),
        }, indent=2), encoding="utf-8")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
