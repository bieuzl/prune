"""End-to-end and unit tests for the cache-safe localhost HTTP/SSE proxy."""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from stat import S_IMODE
import sys
import tempfile
import threading
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "prune-engine"
sys.path.insert(0, str(PLUGIN))

from engine.proxy import (
    MAX_PROXY_BODY_BYTES,
    compact_request_body,
    create_proxy_server,
)
from engine.stats import load_stats


def make_tap_122():
    """Generate a realistic 122-test Node TAP output with 121 passes and 1 failure."""
    timing = "  ---\n  duration_ms: 1.4\n  type: 'test'\n  ...\n"
    lines = ["TAP version 13\n"]
    for n in range(1, 61):
        lines.append(f"# Subtest: case {n}\nok {n} - case {n}\n{timing}")
    lines.append(
        "not ok 61 - checkout total\n"
        "  ---\n"
        "  message: 'expected 42 got 41'\n"
        "  ...\n"
    )
    for n in range(62, 123):
        lines.append(f"# Subtest: case {n}\nok {n} - case {n}\n{timing}")
    lines.append(
        "1..122\n# tests 122\n# suites 0\n# pass 121\n# fail 1\n"
        "# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 175.2\n"
    )
    return "".join(lines)


def make_pytest_verbose():
    """Generate a realistic verbose pytest output with 40 passing tests."""
    lines = [
        "============================= test session starts ==============================\n",
        "platform darwin -- Python 3.12.0, pytest-8.3.0\n",
        "collected 40 items\n\n",
    ]
    for i in range(1, 41):
        pct = int(i * 100 / 40)
        lines.append(f"tests/test_billing.py::test_case_{i:03d} PASSED [{pct:3d}%]\n")
    lines.append("============================== 40 passed in 0.84s ==============================\n")
    return "".join(lines)


def make_git_status_100():
    """Generate a realistic long `git status` output with 100 modified files."""
    lines = [
        "On branch main\n",
        "Changes not staged for commit:\n",
        '  (use "git add <file>..." to update what will be committed)\n',
        "\n",
    ]
    for i in range(1, 101):
        folder = "src" if i <= 70 else "tests"
        lines.append(f"\tmodified:   {folder}/module_{i:03d}.py\n")
    lines.append("\nno changes added to commit\n")
    return "".join(lines)


class MockUpstreamState:
    """Thread-safe recorder and scripted responder for the local mock upstream."""

    def __init__(self):
        self.lock = threading.Lock()
        self.requests = []
        self.next_response = None

    def record(self, entry):
        with self.lock:
            self.requests.append(entry)

    def last(self):
        with self.lock:
            return self.requests[-1] if self.requests else None


class MockUpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def do_PUT(self):
        self._handle()

    def do_PATCH(self):
        self._handle()

    def do_DELETE(self):
        self._handle()

    def _handle(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b""
        self.server.state.record({
            "method": self.command,
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        })

        scripted = self.server.state.next_response
        if callable(scripted):
            scripted(self)
            return

        payload = json.dumps({"ok": True, "received_bytes": len(body)}).encode("utf-8")
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Mock-Upstream", "yes")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)


class MockUpstreamServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.state = MockUpstreamState()
        super().__init__(("127.0.0.1", 0), MockUpstreamHandler)


class ProxyTestCase(unittest.TestCase):
    def setUp(self):
        self.upstream = MockUpstreamServer()
        self.upstream_thread = threading.Thread(
            target=self.upstream.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.upstream_thread.start()
        u_host, u_port = self.upstream.server_address
        self.upstream_url = f"http://{u_host}:{u_port}"

        self.proxy = create_proxy_server("127.0.0.1", 0, self.upstream_url)
        self.proxy_thread = threading.Thread(
            target=self.proxy.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.proxy_thread.start()
        self.proxy_host, self.proxy_port = self.proxy.server_address

    def tearDown(self):
        self.proxy.shutdown()
        self.proxy.server_close()
        self.upstream.shutdown()
        self.upstream.server_close()

    def _request(self, method, path, body=None, headers=None, *, host=None, port=None):
        conn = http.client.HTTPConnection(
            host or self.proxy_host,
            port or self.proxy_port,
            timeout=10,
        )
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict((k.lower(), v) for k, v in resp.getheaders()), data
        finally:
            conn.close()

    def test_anthropic_messages_cache_safe_turn_boundary(self):
        tap_122 = make_tap_122()
        payload = {
            "model": "claude-sonnet-4-5",
            "system": "You are a careful engineer.",
            "messages": [
                {"role": "user", "content": "Run the test suite."},
                {
                    "role": "assistant",
                    "content": [{"type": "tool_use", "id": "tu_1", "name": "bash", "input": {"cmd": "node --test"}}],
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": "tu_1", "content": tap_122},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [{"type": "tool_use", "id": "tu_2", "name": "bash", "input": {"cmd": "node --test"}}],
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": "tu_2", "content": tap_122},
                    ],
                },
            ],
        }
        raw_body = json.dumps(payload).encode("utf-8")
        status, _, _ = self._request(
            "POST",
            "/v1/messages",
            body=raw_body,
            headers={"Content-Type": "application/json", "x-api-key": "sk-ant-test", "anthropic-version": "2023-06-01"},
        )
        self.assertEqual(status, 200)

        received = json.loads(self.upstream.state.last()["body"].decode("utf-8"))
        # System prompt and Turn 1 tool_result MUST be 100% byte-for-byte unchanged (prompt cache safety!)
        self.assertEqual(received["system"], payload["system"])
        turn1_result = received["messages"][2]["content"][0]["content"]
        self.assertEqual(turn1_result, tap_122)

        # Turn 2 (final user message) tool_result MUST be compacted while preserving failure & totals
        turn2_result = received["messages"][4]["content"][0]["content"]
        self.assertLess(len(turn2_result), len(tap_122) // 3)
        self.assertIn("not ok 61 - checkout total", turn2_result)
        self.assertIn("passing tests omitted", turn2_result)
        self.assertIn("# fail 1", turn2_result)

    def test_anthropic_messages_list_content_blocks_and_trailing_reminder(self):
        tap_122 = make_tap_122()
        payload = {
            "model": "claude-sonnet-4-5",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "tu_1",
                            "content": [{"type": "text", "text": tap_122}],
                        },
                        {"type": "text", "text": "<system-reminder>keep me intact</system-reminder>"},
                    ],
                },
            ],
        }
        raw_body = json.dumps(payload).encode("utf-8")
        status, _, _ = self._request(
            "POST", "/v1/messages", body=raw_body, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 200)
        received = json.loads(self.upstream.state.last()["body"].decode("utf-8"))
        compacted_text = received["messages"][0]["content"][0]["content"][0]["text"]
        self.assertLess(len(compacted_text), len(tap_122) // 3)
        self.assertIn("passing tests omitted", compacted_text)
        self.assertEqual(
            received["messages"][0]["content"][1]["text"],
            "<system-reminder>keep me intact</system-reminder>",
        )

    def test_openai_chat_completions_cache_safe_turn_boundary(self):
        pytest_out = make_pytest_verbose()
        payload = {
            "model": "gpt-4.1",
            "messages": [
                {"role": "system", "content": "Be concise."},
                {"role": "user", "content": "Run pytest."},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "call_1", "type": "function"}]},
                {"role": "tool", "tool_call_id": "call_1", "content": pytest_out},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "call_2", "type": "function"}]},
                {"role": "tool", "tool_call_id": "call_2", "content": pytest_out},
            ],
        }
        raw_body = json.dumps(payload).encode("utf-8")
        status, _, _ = self._request(
            "POST",
            "/v1/chat/completions",
            body=raw_body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer sk-openai-test"},
        )
        self.assertEqual(status, 200)

        received = json.loads(self.upstream.state.last()["body"].decode("utf-8"))
        # Earlier role: "tool" output MUST remain byte-for-byte unchanged
        self.assertEqual(received["messages"][3]["content"], pytest_out)
        # Final role: "tool" output MUST be compacted
        final_tool = received["messages"][5]["content"]
        self.assertLess(len(final_tool), len(pytest_out) // 2)
        self.assertIn("[prune]", final_tool)
        self.assertIn("40 passed in 0.84s", final_tool)

    def test_openai_responses_api_cache_safe_turn_boundary(self):
        git_out = make_git_status_100()
        payload = {
            "model": "gpt-4.1",
            "input": [
                {"role": "user", "content": "Check git status."},
                {"type": "function_call", "call_id": "fc_1", "name": "shell", "arguments": "{}"},
                {"type": "function_call_output", "call_id": "fc_1", "output": git_out},
                {"type": "function_call", "call_id": "fc_2", "name": "shell", "arguments": "{}"},
                {"type": "function_call_output", "call_id": "fc_2", "output": git_out},
            ],
        }
        raw_body = json.dumps(payload).encode("utf-8")
        status, _, _ = self._request(
            "POST",
            "/v1/responses",
            body=raw_body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer sk-resp-test"},
        )
        self.assertEqual(status, 200)

        received = json.loads(self.upstream.state.last()["body"].decode("utf-8"))
        # Earlier function_call_output MUST remain byte-for-byte unchanged
        self.assertEqual(received["input"][2]["output"], git_out)
        # Final function_call_output MUST be compacted
        final_output = received["input"][4]["output"]
        self.assertLess(len(final_output), len(git_out) // 3)
        self.assertIn("[prune]", final_output)
        self.assertIn("top dirs: src:", final_output)

    def test_unrecognized_and_small_payload_passthrough_byte_for_byte(self):
        # Deliberately pretty-printed with extra whitespace to prove zero re-serialization churn
        pretty_body = (
            '{\n'
            '  "model":   "claude-sonnet-4-5",\n'
            '  "messages": [\n'
            '    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "hello world"}]}\n'
            '  ]\n'
            '}\n'
        ).encode("utf-8")
        status, _, _ = self._request(
            "POST", "/v1/messages", body=pretty_body, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.upstream.state.last()["body"], pretty_body)

    def test_invalid_json_non_post_and_oversized_passthrough(self):
        # Invalid JSON on POST -> exact bytes untouched
        raw_invalid = b"{not valid json at all!!"
        status, _, _ = self._request(
            "POST", "/v1/messages", body=raw_invalid, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.upstream.state.last()["body"], raw_invalid)

        # Non-POST (PUT) with reducible payload -> exact bytes untouched
        tap_122 = make_tap_122()
        put_body = json.dumps({
            "messages": [{"role": "tool", "content": tap_122}]
        }).encode("utf-8")
        status, _, _ = self._request(
            "PUT", "/v1/chat/completions", body=put_body, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.upstream.state.last()["body"], put_body)

        # Oversized body (> MAX_PROXY_BODY_BYTES) -> exact object returned untouched
        oversized = b"x" * (MAX_PROXY_BODY_BYTES + 1)
        self.assertIs(compact_request_body("/v1/messages", oversized), oversized)

    def test_streaming_sse_response_passthrough(self):
        sse_chunks = [
            b'event: message_start\ndata: {"type":"message_start"}\n\n',
            b'event: content_block_delta\ndata: {"type":"text_delta","text":"Hello"}\n\n',
            b'event: message_stop\ndata: {"type":"message_stop"}\n\n',
        ]
        gate = threading.Event()

        def stream_sse(handler):
            handler.close_connection = True
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-cache")
            handler.send_header("Transfer-Encoding", "chunked")
            handler.send_header("Connection", "close")
            handler.end_headers()
            first = sse_chunks[0]
            handler.wfile.write(f"{len(first):x}\r\n".encode("ascii"))
            handler.wfile.write(first)
            handler.wfile.write(b"\r\n")
            handler.wfile.flush()
            # Hold remaining chunks until client proves it already received chunk 1 in real time
            gate.wait(timeout=5.0)
            for chunk in sse_chunks[1:]:
                handler.wfile.write(f"{len(chunk):x}\r\n".encode("ascii"))
                handler.wfile.write(chunk)
                handler.wfile.write(b"\r\n")
                handler.wfile.flush()
            handler.wfile.write(b"0\r\n\r\n")
            handler.wfile.flush()

        self.upstream.state.next_response = stream_sse
        conn = http.client.HTTPConnection(self.proxy_host, self.proxy_port, timeout=10)
        try:
            conn.request(
                "POST",
                "/v1/messages",
                body=b'{"model":"claude","stream":true,"messages":[{"role":"user","content":"hi"}]}',
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.getheader("Content-Type"), "text/event-stream; charset=utf-8")
            self.assertEqual(resp.getheader("Cache-Control"), "no-cache")
            first_received = resp.read1(4096)
            self.assertEqual(first_received, sse_chunks[0])
            gate.set()
            rest = resp.read()
            self.assertEqual(first_received + rest, b"".join(sse_chunks))
        finally:
            gate.set()
            conn.close()

    def test_historical_tool_result_untouched_when_final_turn_is_plain_user_message(self):
        tap_122 = make_tap_122()
        raw_body = json.dumps(
            {
                "model": "claude-sonnet-4-5",
                "messages": [
                    {
                        "role": "user",
                        "content": [{"type": "tool_result", "tool_use_id": "tu_old", "content": tap_122}],
                    },
                    {"role": "assistant", "content": "I saw the failure."},
                    {"role": "user", "content": "Please explain the root cause."},
                ],
            },
            indent=2,
        ).encode("utf-8")
        status, _, _ = self._request(
            "POST", "/v1/messages", body=raw_body, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.upstream.state.last()["body"], raw_body)

    def test_openai_chat_list_parts_and_custom_gateway_path(self):
        pytest_out = make_pytest_verbose()
        payload = {
            "model": "gpt-4.1",
            "messages": [
                {"role": "tool", "tool_call_id": "call_1", "content": [{"type": "text", "text": pytest_out}]},
            ],
        }
        status, _, _ = self._request(
            "POST",
            "/custom-gateway",
            body=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        received = json.loads(self.upstream.state.last()["body"].decode("utf-8"))
        compacted = received["messages"][0]["content"][0]["text"]
        self.assertLess(len(compacted), len(pytest_out) // 2)
        self.assertIn("[prune]", compacted)

    def test_upstream_base_path_and_502_on_unreachable_upstream(self):
        gw_proxy = create_proxy_server("127.0.0.1", 0, f"{self.upstream_url}/api/prefix")
        t = threading.Thread(target=gw_proxy.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        try:
            g_host, g_port = gw_proxy.server_address
            status, _, _ = self._request("GET", "/v1/models?x=1", host=g_host, port=g_port)
            self.assertEqual(status, 200)
            self.assertEqual(self.upstream.state.last()["path"], "/api/prefix/v1/models?x=1")
        finally:
            gw_proxy.shutdown()
            gw_proxy.server_close()

        # Bind and immediately close a local port so connection is reliably refused
        dead = MockUpstreamServer()
        dead_host, dead_port = dead.server_address
        dead.server_close()
        bad_proxy = create_proxy_server("127.0.0.1", 0, f"http://{dead_host}:{dead_port}")
        t2 = threading.Thread(target=bad_proxy.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t2.start()
        try:
            b_host, b_port = bad_proxy.server_address
            status, _, body = self._request("GET", "/v1/models", host=b_host, port=b_port)
            self.assertEqual(status, 502)
            self.assertEqual(json.loads(body.decode("utf-8")), {"error": "upstream_unavailable"})
        finally:
            bad_proxy.shutdown()
            bad_proxy.server_close()

    def test_upstream_429_error_preserved_verbatim(self):
        error_body = b'{"error":{"type":"rate_limit_error","message":"Too many requests"}}'

        def respond_429(handler):
            handler.close_connection = True
            handler.send_response(429, "Too Many Requests")
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Retry-After", "7")
            handler.send_header("Content-Length", str(len(error_body)))
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.wfile.write(error_body)

        self.upstream.state.next_response = respond_429
        status, headers, body = self._request(
            "POST", "/v1/chat/completions", body=b'{"messages":[]}', headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 429)
        self.assertEqual(headers.get("retry-after"), "7")
        self.assertEqual(headers.get("content-type"), "application/json")
        self.assertEqual(body, error_body)

    def test_headers_query_string_and_health_endpoint(self):
        # /health must be handled locally without hitting upstream
        status, _, body = self._request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body.decode("utf-8")), {"status": "ok", "proxy": "prune"})
        self.assertEqual(len(self.upstream.state.requests), 0)

        # Auth headers and query string forwarded intact to upstream
        status, _, _ = self._request(
            "GET",
            "/v1/models?limit=10&beta=true",
            headers={
                "Authorization": "Bearer sk-secret-token-123",
                "x-api-key": "sk-ant-secret-456",
                "anthropic-version": "2023-06-01",
            },
        )
        self.assertEqual(status, 200)
        rec = self.upstream.state.last()
        self.assertEqual(rec["method"], "GET")
        self.assertEqual(rec["path"], "/v1/models?limit=10&beta=true")
        self.assertEqual(rec["headers"]["authorization"], "Bearer sk-secret-token-123")
        self.assertEqual(rec["headers"]["x-api-key"], "sk-ant-secret-456")
        self.assertEqual(rec["headers"]["anthropic-version"], "2023-06-01")

    def test_security_bind_host_and_upstream_validation(self):
        # Non-loopback bind hosts MUST be refused by default
        for host in ("0.0.0.0", "::", "192.168.1.10", "example.com", ""):
            with self.assertRaises(ValueError):
                create_proxy_server(host, 0, self.upstream_url)

        # Invalid upstream schemes MUST be refused
        for bad_url in ("file:///etc/passwd", "ftp://example.com", "javascript:alert(1)", "http://", ""):
            with self.assertRaises(ValueError):
                create_proxy_server("127.0.0.1", 0, bad_url)

    def test_save_captures_and_opt_in_stats_no_secret_leak(self):
        tap_122 = make_tap_122()
        capture_proxy = create_proxy_server(
            "127.0.0.1", 0, self.upstream_url, save_captures=True
        )
        t = threading.Thread(
            target=capture_proxy.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        t.start()
        c_host, c_port = capture_proxy.server_address

        capture_path = None
        old_stats_flag = os.environ.get("PRUNE_STATS")
        old_stats_path = os.environ.get("PRUNE_STATS_PATH")
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                stats_file = Path(tmpdir) / "stats.jsonl"
                os.environ["PRUNE_STATS"] = "1"
                os.environ["PRUNE_STATS_PATH"] = str(stats_file)

                payload = {
                    "model": "claude-sonnet-4-5",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "tool_result", "tool_use_id": "tu_9", "content": tap_122},
                            ],
                        },
                    ],
                }
                secret_auth = "Bearer sk-super-secret-value"
                secret_ant = "sk-ant-super-secret-key"
                status, _, _ = self._request(
                    "POST",
                    "/v1/messages",
                    body=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": secret_auth,
                        "x-api-key": secret_ant,
                    },
                    host=c_host,
                    port=c_port,
                )
                self.assertEqual(status, 200)

                received = json.loads(self.upstream.state.last()["body"].decode("utf-8"))
                compacted = received["messages"][0]["content"][0]["content"]
                match = re.search(r"\[prune\] Original output saved: (.+)$", compacted)
                self.assertIsNotNone(match, f"expected capture notice in: {compacted!r}")
                capture_path = Path(match.group(1))
                self.assertTrue(capture_path.is_file())
                self.assertEqual(S_IMODE(capture_path.stat().st_mode), 0o600)
                self.assertEqual(capture_path.read_text(encoding="utf-8"), tap_122)

                # Verify opt-in stats recorded accurately and contain ZERO secrets
                self.assertTrue(stats_file.is_file())
                raw_stats_text = stats_file.read_text(encoding="utf-8")
                self.assertNotIn(secret_auth, raw_stats_text)
                self.assertNotIn(secret_ant, raw_stats_text)
                self.assertNotIn("checkout total", raw_stats_text)

                summary = load_stats({"PRUNE_STATS_PATH": str(stats_file)})
                self.assertEqual(summary["runs"], 1)
                self.assertEqual(summary["compacted_runs"], 1)
                self.assertGreater(summary["saved_bytes"], 0)
                self.assertIn("proxy", summary["tools"])
                self.assertEqual(summary["tools"]["proxy"]["raw_bytes"], len(tap_122.encode("utf-8")))
                self.assertEqual(summary["tools"]["proxy"]["out_bytes"], len(compacted.encode("utf-8")))
        finally:
            if old_stats_flag is None:
                os.environ.pop("PRUNE_STATS", None)
            else:
                os.environ["PRUNE_STATS"] = old_stats_flag
            if old_stats_path is None:
                os.environ.pop("PRUNE_STATS_PATH", None)
            else:
                os.environ["PRUNE_STATS_PATH"] = old_stats_path
            if capture_path is not None:
                capture_path.unlink(missing_ok=True)
            capture_proxy.shutdown()
            capture_proxy.server_close()


if __name__ == "__main__":
    unittest.main()
