"""
Tests for llm_client.py and for the pipeline running against FreeLLMAPI.

A small HTTP server on this computer plays the role of FreeLLMAPI, including
its failures, so no model, key or internet connection is needed.
"""

import configparser
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["LLM_PROVIDER"] = "lm_studio"

import openpyxl

import llm_client
import pipeline
from llm_client import LLMClient, LLMError, Settings, load_settings

KEY = "freellmapi-0123456789abcdef0123456789"


def completion(content, finish="stop"):
    if not isinstance(content, str):
        content = json.dumps(content)
    return {
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20},
    }


class FakeRouter:
    """Answers each POST with reply(request_number, payload) -> (status, headers, body, delay)."""

    def __init__(self, reply):
        self.requests = []
        outer, lock = self, threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with lock:
                    outer.requests.append((payload, dict(self.headers), self.client_address))
                    number = len(outer.requests)
                status, headers, body, delay = reply(number, payload)
                time.sleep(delay)
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                try:
                    self.send_response(status)
                    for name, value in headers.items():
                        self.send_header(name, value)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # the client gave up, as intended in the timeout tests

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None  # clients that gave up
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class RouterTestCase(unittest.TestCase):
    def router(self, reply):
        router = FakeRouter(reply)
        self.addCleanup(router.close)
        return router

    def client(self, router, **changes):
        values = dict(provider="freellmapi", base_url=router.url, model="auto", api_key=KEY,
                      timeout=5, deadline=0, max_retries=2, json_mode=True)
        values.update(changes)
        client = LLMClient(Settings(**values))
        self.addCleanup(client.session.close)
        return client


class TestSettings(unittest.TestCase):
    def load(self, env, ini=""):
        config = configparser.ConfigParser()
        config.read_string(ini)
        return load_settings(config, env=env, env_file=None)

    def test_old_config_file_still_selects_lm_studio(self):
        s = self.load({}, "[lm_studio]\nbase_url=http://localhost:1234/v1/\nmodel=qwen\ntimeout_seconds=300\n"
                          "[pipeline]\nbatch_size=1\n")
        self.assertEqual((s.provider, s.base_url, s.model, s.timeout), ("lm_studio", "http://localhost:1234/v1", "qwen", 300))
        self.assertEqual((s.deadline, s.max_retries, s.json_mode, s.prompt, s.concurrency), (0, 0, False, "full", 1))

    def test_freellmapi_from_environment(self):
        s = self.load({"LLM_PROVIDER": "freellmapi", "FREE_LLM_API_KEY": KEY,
                       "FREE_LLM_API_BASE_URL": "http://127.0.0.1:31415/v1", "FREE_LLM_MODEL": "auto:fast"})
        self.assertEqual((s.base_url, s.model, s.deadline), ("http://127.0.0.1:31415/v1", "auto:fast", 20))

    def test_environment_beats_env_file_beats_config(self):
        config = configparser.ConfigParser()
        config.read_string("[llm]\nprovider=freellmapi\n[freellmapi]\nmodel=from-ini\ntimeout_seconds=7\n")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text(f'FREE_LLM_API_KEY="{KEY}"\nFREE_LLM_MODEL=from-file  # note\nLLM_MAX_RETRIES=1\n', encoding="utf-8")
            s = load_settings(config, env={"LLM_MAX_RETRIES": "0"}, env_file=path)
        self.assertEqual((s.api_key, s.model, s.max_retries, s.timeout), (KEY, "from-file", 0, 7))

    def test_missing_or_placeholder_key_is_explained(self):
        for key in ("", "your_unified_key"):
            with self.assertRaisesRegex(RuntimeError, "FREE_LLM_API_KEY is not set"):
                self.load({"LLM_PROVIDER": "freellmapi", "FREE_LLM_API_KEY": key})

    def test_key_in_config_ini_is_not_used(self):
        with self.assertRaisesRegex(RuntimeError, "FREE_LLM_API_KEY"):
            self.load({"LLM_PROVIDER": "freellmapi"}, f"[freellmapi]\napi_key={KEY}\n")

    def test_bad_values_are_rejected(self):
        base = {"LLM_PROVIDER": "freellmapi", "FREE_LLM_API_KEY": KEY}
        for extra in ({"LLM_TIMEOUT_SECONDS": "soon"}, {"LLM_TIMEOUT_SECONDS": "0"}, {"LLM_PROMPT": "long"}):
            with self.assertRaises(RuntimeError):
                self.load({**base, **extra})
        with self.assertRaises(RuntimeError):
            self.load({"LLM_PROVIDER": "openai"})

    def test_key_is_not_printed(self):
        s = self.load({"LLM_PROVIDER": "freellmapi", "FREE_LLM_API_KEY": KEY})
        self.assertNotIn(KEY, repr(s))


class TestClient(RouterTestCase):
    def test_request_and_routing_headers(self):
        router = self.router(lambda n, p: (200, {
            "X-Routed-Via": "groq/llama-3.3-70b", "X-Fallback-Attempts": "1",
            "X-Fallback-Trail": "google/gemini key1=rate_limited"}, completion("{}"), 0))
        answer = self.client(router).chat([{"role": "user", "content": "hi"}])
        self.assertEqual(answer["_routing"]["provider"], "groq")
        self.assertEqual(answer["_routing"]["model"], "llama-3.3-70b")
        self.assertEqual(answer["_routing"]["router_fallbacks"], 1)
        payload, headers, _ = router.requests[0]
        self.assertEqual(headers["Authorization"], f"Bearer {KEY}")
        self.assertEqual(headers["X-FreeLLM-Cache"], "off")
        self.assertEqual(payload["response_format"], {"type": "json_object"})

    def test_lm_studio_request_is_unchanged(self):
        router = self.router(lambda n, p: (200, {}, completion("{}"), 0))
        client = self.client(router, provider="lm_studio", api_key="", json_mode=False, model="qwen")
        client.chat([{"role": "user", "content": "hi"}])
        payload, headers, _ = router.requests[0]
        self.assertEqual(set(payload), {"model", "messages", "temperature", "max_tokens"})
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("X-FreeLLM-Cache", headers)

    def test_connection_is_reused(self):
        router = self.router(lambda n, p: (200, {}, completion("{}"), 0))
        client = self.client(router)
        for _ in range(3):
            client.chat([])
        self.assertEqual(len({address for _, _, address in router.requests}), 1)

    def test_rate_limit_waits_for_retry_after(self):
        router = self.router(lambda n, p: (429, {"Retry-After": "1"}, {"error": {"message": "slow down"}}, 0)
                             if n == 1 else (200, {}, completion("{}"), 0))
        started = time.monotonic()
        answer = self.client(router, deadline=10).chat([])
        self.assertGreaterEqual(time.monotonic() - started, 1)
        self.assertEqual(answer["_routing"]["client_retries"], 1)

    def test_rate_limit_longer_than_the_deadline_fails_at_once(self):
        router = self.router(lambda n, p: (429, {"Retry-After": "60"}, {"error": {"message": "slow down"}}, 0))
        client = self.client(router, deadline=5)
        client.start_deadline()
        started = time.monotonic()
        with self.assertRaises(LLMError) as caught:
            client.chat([])
        self.assertEqual(caught.exception.status, llm_client.RATE_LIMITED)
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(len(router.requests), 1)

    def test_server_errors_are_retried_a_bounded_number_of_times(self):
        router = self.router(lambda n, p: (503, {}, {"error": {"message": "busy"}}, 0))
        with self.assertRaises(LLMError) as caught:
            self.client(router, max_retries=1).chat([])
        self.assertEqual(caught.exception.status, llm_client.FAILED)
        self.assertEqual(len(router.requests), 2)

    def test_fallback_model_is_used_only_after_a_failure(self):
        router = self.router(lambda n, p: (502, {}, {"error": {"message": "x"}}, 0)
                             if n == 1 else (200, {}, completion("{}"), 0))
        client = self.client(router, model="fast", fallback_model="auto")
        client.chat([])
        client.chat([])
        self.assertEqual([p["model"] for p, _, _ in router.requests], ["fast", "auto", "fast"])

    def test_fallback_model_takes_over_when_the_daily_quota_is_used_up(self):
        router = self.router(lambda n, p: (429, {"Retry-After": "86400"}, {"error": {"message": "quota"}}, 0)
                             if p["model"] == "fast" else (200, {}, completion("{}"), 0))
        client = self.client(router, model="fast", fallback_model="other", deadline=5)
        client.start_deadline()
        self.assertEqual(client.chat([])["_routing"]["requested_model"], "other")

    def test_wrong_key_is_not_retried_and_key_is_not_shown(self):
        router = self.router(lambda n, p: (401, {}, {"error": {"message": f"bad key {KEY}"}}, 0))
        with self.assertRaises(LLMError) as caught:
            self.client(router).chat([])
        self.assertEqual(len(router.requests), 1)
        self.assertNotIn(KEY, str(caught.exception))

    def test_json_mode_is_dropped_when_not_supported(self):
        router = self.router(lambda n, p: (400, {}, {"error": {"message": "response_format is not supported"}}, 0)
                             if "response_format" in p else (200, {}, completion("{}"), 0))
        client = self.client(router)
        client.chat([])
        client.chat([])
        self.assertEqual(["response_format" in p for p, _, _ in router.requests], [True, False, False])

    def test_slow_answer_stops_at_the_deadline(self):
        router = self.router(lambda n, p: (200, {}, completion("{}"), 5))
        client = self.client(router, deadline=1)
        client.start_deadline()
        started = time.monotonic()
        with self.assertRaises(LLMError) as caught:
            client.chat([])
        self.assertEqual(caught.exception.status, llm_client.TIMEOUT)
        self.assertLess(time.monotonic() - started, 3)

    def test_invalid_http_body(self):
        router = self.router(lambda n, p: (200, {}, b"<html>", 0))
        with self.assertRaises(LLMError) as caught:
            self.client(router, max_retries=0).chat([])
        self.assertEqual(caught.exception.status, llm_client.INVALID_RESPONSE)

    def test_server_not_running(self):
        client = LLMClient(Settings(provider="freellmapi", base_url="http://127.0.0.1:9/v1", model="auto",
                                    api_key=KEY, timeout=3, max_retries=0))
        with self.assertRaisesRegex(LLMError, "Cannot connect to FreeLLMAPI|timed out"):
            client.chat([])


def record(page, number="N-1", items=None, **header):
    return {"page": page, "header": {"document_number": number, **header}, "line_items": items or []}


class TestPipelineHelpers(unittest.TestCase):
    def setUp(self):
        self.original = pipeline.LLM

    def tearDown(self):
        pipeline.LLM = self.original

    def use(self, **changes):
        pipeline.LLM = Settings(**{**dict(provider="freellmapi", base_url="", model="auto",
                                          batch_pages=4, batch_chars=100), **changes})

    def pages(self, *sizes):
        return [{"page": i, "text": "x" * size} for i, size in enumerate(sizes, start=1)]

    def plan(self, *sizes):
        return [[p["page"] for p in b] for b in pipeline.plan_batches(self.pages(*sizes))]

    def test_small_document_is_one_request(self):
        self.use()
        self.assertEqual(self.plan(30, 30, 30), [[1, 2, 3]])

    def test_long_document_is_split_and_no_page_is_lost(self):
        self.use()
        self.assertEqual(self.plan(60, 60, 30, 500, 10), [[1], [2, 3], [4], [5]])
        self.assertEqual(self.plan(1, 1, 1, 1, 1), [[1, 2, 3, 4], [5]])

    def test_lm_studio_keeps_one_page_per_request(self):
        self.use(provider="lm_studio", batch_pages=1, batch_chars=0)
        self.assertEqual(self.plan(5, 5), [[1], [2]])

    def test_omitted_fields_come_back_blank(self):
        parsed = {"records": [{"page": "7", "header": {"document_number": "A"}, "line_items": [{"quantity": 1}]}]}
        pipeline.normalize_records(parsed, self.pages(5))
        only = parsed["records"][0]
        self.assertEqual(list(only["header"]), pipeline.HEADER_COLUMNS)
        self.assertEqual(set(only["line_items"][0]), set(pipeline.LINE_ITEM_COLUMNS))
        self.assertEqual(only["page"], 1)  # page 7 does not exist in this batch

    def test_only_unused_zero_rows_are_left_out(self):
        rows = [{"quantity": "5", "line_amount": "33040"}, {"line_amount": "0", "extra_1": "0.00"},
                {"item_description": "Free sample", "line_amount": "0"}, {"quantity": 10, "line_amount": 0}]
        parsed = {"records": [record(1, items=rows)]}
        pipeline.normalize_records(parsed, self.pages(5))
        self.assertEqual([i["line_amount"] for i in parsed["records"][0]["line_items"]], ["33040", "0", 0])

    def test_documents_in_one_batch_are_checked_against_their_own_pages(self):
        pages = [{"page": 1, "text": "Pen $5.00\nInk $6.00\nTotal $11.00"}, {"page": 2, "text": "Cup $7.00\nTotal $7.00"}]
        parsed = {"records": [
            record(1, items=[{"item_code": "Pen", "line_amount": "5.00"}, {"item_code": "Ink", "line_amount": "6.00"}], total_amount="11.00"),
            record(2, items=[{"item_code": "Cup", "line_amount": "7.00"}], total_amount="11.00")]}
        issues = pipeline.batch_quality_issues(parsed, pages)
        self.assertEqual(len(issues), 1)
        self.assertIn("page 2: total_amount", issues[0])

    def codes(self, text, **changes):
        rec = record(1, seller_name="Acme Ltd", buyer_name="Bob Inc", subtotal_amount="100.00", tax_amount="10.00",
                     total_amount="110.00", items=[{"quantity": "2", "rate": "50.00", "line_amount": "100.00"}])
        rec["header"].update(changes.pop("header", {}))
        rec.update(changes)
        pipeline.normalize_records({"records": [rec]}, [{"page": 1}])
        return {w["code"] for w in pipeline.validate_document([rec], [{"page": 1, "text": text}])}

    def test_accuracy_warnings(self):
        text = "Acme Ltd  Bob Inc  100.00 10.00 110.00 shipping 15.00"
        self.assertEqual(self.codes(text), set())
        self.assertEqual(self.codes(text, header={"document_number": ""}), {"MISSING_DOCUMENT_NUMBER"})
        self.assertEqual(self.codes(text, header={"total_amount": "999"}), {"TOTAL_MISMATCH"})
        self.assertEqual(self.codes(text, header={"total_amount": "125.00"}), set())  # printed shipping explains it
        self.assertEqual(self.codes(text, header={"buyer_name": "Carol"}), {"BUYER_NOT_IN_SOURCE"})
        self.assertEqual(self.codes(text, header={"buyer_name": "Acme Ltd"}), {"SAME_SELLER_AND_BUYER"})
        self.assertEqual(self.codes(text, line_items=[]), {"MISSING_LINE_ITEMS"})
        self.assertEqual(self.codes(text, line_items=[{"quantity": "3", "rate": "50", "line_amount": "100"}]), {"LINE_AMOUNT_MISMATCH"})
        self.assertEqual(self.codes(text, line_items=[{"line_amount": "40"}]), {"ITEMS_DO_NOT_ADD_UP"})

    def test_overlapping_requests_are_not_counted_twice(self):
        saved = dict(pipeline.STAGE_INTERVALS)
        try:
            pipeline.STAGE_INTERVALS.clear()
            pipeline.STAGE_INTERVALS["llm"] = [(0, 4), (1, 3), (3, 6), (10, 11)]
            self.assertEqual(pipeline.stage_seconds(), {"llm": 7})
        finally:
            pipeline.STAGE_INTERVALS.clear()
            pipeline.STAGE_INTERVALS.update(saved)


class TestEndToEnd(RouterTestCase):
    """pipeline.py as a real command, talking to the fake router."""

    TEXT = "".join(f"--- Page {n} ---\nDocument No. D-{n}\nSeller Acme\nBuyer Bob\nWidget {n}    qty 2\n\n" for n in (1, 2, 3))

    def run_pipeline(self, router, **env):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "doc.txt").write_text(self.TEXT, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "pipeline.py"), str(self.folder / "doc.txt")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            env={**os.environ, "LLM_PROVIDER": "freellmapi", "FREE_LLM_API_BASE_URL": router.url,
                 "FREE_LLM_API_KEY": KEY, "FREE_LLM_MODEL": "auto", "FREE_LLM_FALLBACK_MODEL": "",
                 "LLM_DEADLINE_SECONDS": "20", "LLM_MAX_RETRIES": "1", "LLM_PROMPT": "concise",
                 "LLM_BATCH_PAGES": "4", "LLM_BATCH_CHARS": "6000", **env})
        performance = json.loads((self.folder / "doc_performance.json").read_text("utf-8"))
        for path in self.folder.iterdir():
            self.assertNotIn(KEY.encode(), path.read_bytes(), path.name)
        self.assertNotIn(KEY, result.stdout + result.stderr)
        return result, performance

    @staticmethod
    def answer(payload):
        pages = [n for n in (1, 2, 3) if f"Document No. D-{n}" in payload["messages"][1]["content"]]
        return completion({"records": [
            record(n, f"D-{n}", [{"item_description": f"Widget {n}", "quantity": "2"}], seller_name="Acme", buyer_name="Bob")
            for n in pages]})

    def numbers(self):
        sheet = openpyxl.load_workbook(self.folder / "doc.xlsx").active
        head = [c.value for c in sheet[1]]
        self.assertEqual(head, pipeline.FINAL_COLUMNS)
        return [(row[head.index("document_number")], row[head.index("source_page")])
                for row in sheet.iter_rows(min_row=2, values_only=True)]

    def test_small_document_in_one_request(self):
        router = self.router(lambda n, p: (200, {"X-Routed-Via": "groq/fast"}, self.answer(p), 0))
        result, performance = self.run_pipeline(router)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(router.requests), 1)
        self.assertEqual(self.numbers(), [("D-1", 1), ("D-2", 2), ("D-3", 3)])
        self.assertEqual(performance["execution_status"], "SUCCESS")
        self.assertEqual(performance["routed_via"], ["groq/fast"])
        self.assertTrue(performance["under_target"])
        self.assertTrue((self.folder / "doc_normalized.json").exists())

    def test_parallel_batches_are_merged_in_page_order(self):
        # Page 1 is answered last.
        router = self.router(lambda n, p: (200, {}, self.answer(p), 1.5 if "D-1" in p["messages"][1]["content"] else 0))
        result, performance = self.run_pipeline(router, LLM_BATCH_PAGES="1")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(router.requests), 3)
        self.assertEqual(self.numbers(), [("D-1", 1), ("D-2", 2), ("D-3", 3)])

    def test_timeout_is_reported_as_timeout_and_writes_no_excel(self):
        router = self.router(lambda n, p: (200, {}, self.answer(p), 15))
        result, performance = self.run_pipeline(router, LLM_DEADLINE_SECONDS="10")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(performance["execution_status"], "TIMEOUT")
        self.assertEqual(performance["slowest_stage"], "llm")
        self.assertFalse(performance["under_target"])
        self.assertFalse((self.folder / "doc.xlsx").exists())

    def test_rate_limit_status(self):
        router = self.router(lambda n, p: (429, {"Retry-After": "90"}, {"error": {"message": "limit"}}, 0))
        result, performance = self.run_pipeline(router)
        self.assertEqual((result.returncode, performance["execution_status"]), (1, "RATE_LIMITED"))

    def test_malformed_json_is_retried_then_accepted(self):
        router = self.router(lambda n, p: (200, {}, completion("sorry") if n == 1 else self.answer(p), 0))
        result, performance = self.run_pipeline(router)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(performance["llm_calls"]), 2)

    def test_only_malformed_json(self):
        router = self.router(lambda n, p: (200, {}, completion("sorry"), 0))
        result, performance = self.run_pipeline(router)
        self.assertEqual((result.returncode, performance["execution_status"]), (1, "INVALID_RESPONSE"))
        self.assertEqual(len(router.requests), 3)

    def test_remaining_issues_give_partial_success(self):
        bad = completion({"records": [record(1, "D-1", [{"item_description": "Widget 1", "line_amount": "77.77"}])]})
        router = self.router(lambda n, p: (200, {}, bad, 0))
        result, performance = self.run_pipeline(router)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(performance["execution_status"], "PARTIAL_SUCCESS")
        self.assertEqual(performance["accuracy_status"], "NEEDS_REVIEW")
        self.assertEqual(len(router.requests), 2)  # same answer twice: no third request


if __name__ == "__main__":
    unittest.main()
