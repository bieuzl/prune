"""Cache-safe localhost HTTP/SSE proxy that compacts only turn-boundary tool outputs."""

from dataclasses import dataclass
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
import re
import socket
import ssl
import stat
import tempfile
import threading
import time
import urllib.parse

from .reduce import compact_auto
from .stats import record_run

MAX_PROXY_BODY_BYTES = 16 * 1024 * 1024
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_UPSTREAM_TIMEOUT = 300.0
CLIENT_READ_TIMEOUT = 30.0
STREAM_CHUNK_SIZE = 8192
MAX_CHUNKED_TRAILERS = 64
MAX_CONCURRENT_REQUESTS = 64
_CAPTURE_CLEANUP_INTERVAL_SECONDS = 3600.0

_CHUNK_SIZE_RE = re.compile(rb"[0-9A-Fa-f]{1,16}")
_CONTENT_LENGTH_RE = re.compile(r"^[0-9]+$")
_CLEANUP_LOCK = threading.Lock()
_LAST_CAPTURE_CLEANUP = 0.0

HOP_BY_HOP_HEADERS = frozenset({
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "trailers",
    "transfer-encoding",
    "upgrade",
})


class _PayloadTooLarge(Exception):
    """Raised when a streaming/chunked request body exceeds MAX_PROXY_BODY_BYTES."""


class _InvalidRequestTarget(Exception):
    """Raised when a client request target contains control chars, whitespace, or traversal."""


@dataclass(frozen=True)
class UpstreamConfig:
    """Validated upstream endpoint configuration."""

    scheme: str
    hostname: str
    port: int
    host_header: str
    base_path: str


def _validate_bind_host(host, *, allow_non_loopback=False):
    """Validate proxy bind host, enforcing strict loopback unless explicitly overridden."""
    if not isinstance(host, str) or not host or any(c.isspace() or ord(c) < 32 for c in host):
        raise ValueError(f"invalid bind host: {host!r}")
    normalized = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    if not normalized:
        raise ValueError(f"invalid bind host: {host!r}")
    if allow_non_loopback:
        return normalized
    if normalized.lower() == "localhost":
        return normalized
    try:
        is_loopback = ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise ValueError(
            f"refusing to bind proxy to non-loopback host {host!r}; "
            "pass allow_non_loopback=True to override"
        )
    return normalized


def _validate_port(port):
    if isinstance(port, bool) or not isinstance(port, int) or not (0 <= port <= 65535):
        raise ValueError(f"invalid port: {port!r}")
    return port


def _validate_upstream(upstream):
    """Validate and parse an http:// or https:// upstream base URL."""
    if not isinstance(upstream, str) or not upstream or any(c.isspace() or ord(c) < 32 or ord(c) == 0x7F for c in upstream):
        raise ValueError(f"invalid upstream URL: {upstream!r}")
    parts = urllib.parse.urlsplit(upstream)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"upstream URL must use http:// or https://, got {parts.scheme!r}")
    if parts.username is not None or parts.password is not None:
        raise ValueError("upstream URL must not include userinfo credentials")
    if parts.query:
        raise ValueError("upstream URL must not include a query string")
    if parts.fragment:
        raise ValueError("upstream URL must not include a fragment")
    hostname = parts.hostname
    if not hostname:
        raise ValueError("upstream URL must include a hostname")
    try:
        explicit_port = parts.port
    except ValueError as error:
        raise ValueError("upstream URL has an invalid port") from error
    if explicit_port is not None and explicit_port == 0:
        raise ValueError("upstream URL port must be between 1 and 65535")
    default_port = 443 if scheme == "https" else 80
    port = explicit_port if explicit_port is not None else default_port
    host_part = f"[{hostname}]" if ":" in hostname else hostname
    host_header = f"{host_part}:{port}" if port != default_port else host_part
    base_path = parts.path.rstrip("/")
    return UpstreamConfig(
        scheme=scheme,
        hostname=hostname,
        port=port,
        host_header=host_header,
        base_path=base_path,
    )


def _cleanup_stale_proxy_captures(max_age_seconds=86400):
    """Throttled (at most 1/hour) silent cleanup of old private prune-proxy-*.log files."""
    global _LAST_CAPTURE_CLEANUP
    now = time.monotonic()
    with _CLEANUP_LOCK:
        if _LAST_CAPTURE_CLEANUP and (now - _LAST_CAPTURE_CLEANUP) < _CAPTURE_CLEANUP_INTERVAL_SECONDS:
            return
        _LAST_CAPTURE_CLEANUP = now
    try:
        cutoff = time.time() - max_age_seconds
        uid = os.getuid() if hasattr(os, "getuid") else None
        temp_dir = tempfile.gettempdir()
        with os.scandir(temp_dir) as entries:
            for entry in entries:
                name = entry.name
                if not (name.startswith("prune-proxy-") and name.endswith(".log")):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    if uid is not None and info.st_uid != uid:
                        continue
                    if info.st_mtime < cutoff:
                        os.unlink(entry.path)
                except OSError:
                    continue
    except OSError:
        return


def _save_private_capture(raw_bytes):
    """Write raw tool output to a private 0o600 temp file and return its path, or None."""
    _cleanup_stale_proxy_captures()
    fd = None
    path = None
    try:
        fd, path = tempfile.mkstemp(prefix="prune-proxy-", suffix=".log")
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        view = memoryview(raw_bytes)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.close(fd)
        fd = None
        return path
    except OSError:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if path is not None:
            try:
                os.unlink(path)
            except OSError:
                pass
        return None


def _compact_text(text, *, save_captures=False):
    """Compact one tool-output string via compact_auto; return (new_text, changed, raw_len, out_len)."""
    raw_bytes = text.encode("utf-8")
    reduced_bytes = compact_auto(raw_bytes)
    if reduced_bytes == raw_bytes or len(reduced_bytes) >= len(raw_bytes):
        return text, False, len(raw_bytes), len(raw_bytes)
    try:
        reduced_text = reduced_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return text, False, len(raw_bytes), len(raw_bytes)

    final_text = reduced_text
    if save_captures:
        capture_path = _save_private_capture(raw_bytes)
        if capture_path is not None:
            candidate = f"{reduced_text}\n[prune] Original output saved: {capture_path}"
            if len(candidate.encode("utf-8")) < len(raw_bytes):
                final_text = candidate
            else:
                try:
                    os.unlink(capture_path)
                except OSError:
                    pass

    return final_text, True, len(raw_bytes), len(final_text.encode("utf-8"))


def _compact_text_parts(parts, *, save_captures=False):
    """Compact text entries inside a list of content parts in place."""
    changed = False
    raw_total = 0
    out_total = 0
    for part in parts:
        if not isinstance(part, dict) or part.get("type") != "text":
            continue
        text = part.get("text")
        if not isinstance(text, str):
            continue
        new_text, part_changed, raw_len, out_len = _compact_text(text, save_captures=save_captures)
        if part_changed:
            part["text"] = new_text
            changed = True
            raw_total += raw_len
            out_total += out_len
    return changed, raw_total, out_total


def _compact_content_field(container, key, *, save_captures=False):
    """Compact a string or text-parts list stored at container[key] in place."""
    value = container.get(key)
    if isinstance(value, str):
        new_text, changed, raw_len, out_len = _compact_text(value, save_captures=save_captures)
        if changed:
            container[key] = new_text
            return True, raw_len, out_len
        return False, 0, 0
    if isinstance(value, list):
        return _compact_text_parts(value, save_captures=save_captures)
    return False, 0, 0


def _compact_anthropic_messages(payload, *, save_captures=False):
    """Compact ONLY the last tool_result block in the final user message."""
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        return False, 0, 0
    last_msg = messages[-1]
    if not isinstance(last_msg, dict) or last_msg.get("role") != "user":
        return False, 0, 0
    content = last_msg.get("content")
    if not isinstance(content, list) or not content:
        return False, 0, 0

    last_tool_result = None
    for block in reversed(content):
        if isinstance(block, dict) and block.get("type") == "tool_result":
            last_tool_result = block
            break
    if last_tool_result is None:
        return False, 0, 0

    return _compact_content_field(last_tool_result, "content", save_captures=save_captures)


def _compact_openai_chat(payload, *, save_captures=False):
    """Compact ONLY the final message when it has role == 'tool'."""
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        return False, 0, 0
    last_msg = messages[-1]
    if not isinstance(last_msg, dict) or last_msg.get("role") != "tool":
        return False, 0, 0
    return _compact_content_field(last_msg, "content", save_captures=save_captures)


def _compact_openai_responses(payload, *, save_captures=False):
    """Compact ONLY the final item in input when type == 'function_call_output'."""
    items = payload.get("input")
    if not isinstance(items, list) or not items:
        return False, 0, 0
    last_item = items[-1]
    if not isinstance(last_item, dict) or last_item.get("type") != "function_call_output":
        return False, 0, 0
    output = last_item.get("output")
    if not isinstance(output, str):
        return False, 0, 0
    new_text, changed, raw_len, out_len = _compact_text(output, save_captures=save_captures)
    if changed:
        last_item["output"] = new_text
        return True, raw_len, out_len
    return False, 0, 0


def compact_request_body(path, body, *, save_captures=False):
    """Cache-safely compact ONLY the newest turn-boundary tool output in an LLM JSON request.

    Returns the exact original `body` bytes untouched whenever the payload is
    oversized, invalid JSON, unrecognized, or unreduced.
    """
    if not isinstance(body, (bytes, bytearray)) or not body or len(body) > MAX_PROXY_BODY_BYTES:
        return body
    raw_body = bytes(body) if isinstance(body, bytearray) else body
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        return body
    if not isinstance(payload, dict):
        return body

    clean_path = urllib.parse.urlsplit(path or "").path.rstrip("/")
    if clean_path.endswith("/messages"):
        compactors = (_compact_anthropic_messages,)
    elif clean_path.endswith("/chat/completions"):
        compactors = (_compact_openai_chat,)
    elif clean_path.endswith("/responses"):
        compactors = (_compact_openai_responses,)
    else:
        compactors = (
            _compact_anthropic_messages,
            _compact_openai_chat,
            _compact_openai_responses,
        )

    changed = False
    raw_len = 0
    out_len = 0
    for compactor in compactors:
        changed, raw_len, out_len = compactor(payload, save_captures=save_captures)
        if changed:
            break

    if not changed:
        return body

    record_run(
        command=["proxy"],
        raw_bytes=raw_len,
        out_bytes=out_len,
        shortened=True,
        status=0,
    )
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _connection_hop_headers(headers):
    """Return lowercased hop-by-hop header names declared via Connection headers."""
    extra = set()
    for key, value in headers.items():
        if key.lower() == "connection":
            for token in value.split(","):
                name = token.strip().lower()
                if name:
                    extra.add(name)
    return extra


def _filter_headers(headers, *, strip_extra=()):
    """Filter hop-by-hop headers while preserving duplicate safe headers."""
    blocked = HOP_BY_HOP_HEADERS | _connection_hop_headers(headers) | set(strip_extra)
    return [(k, v) for k, v in headers.items() if k.lower() not in blocked]


def _is_safe_header_text(value):
    """Return True when a header name, value, or status reason has no CR, LF, or NUL."""
    return isinstance(value, str) and not any(ch in value for ch in ("\r", "\n", "\x00"))


def _read_exact(stream, length):
    chunks = []
    remaining = length
    while remaining > 0:
        chunk = stream.read(min(remaining, 65536))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_chunked_body(stream, limit):
    """Read an HTTP/1.1 chunked request body up to `limit` bytes.

    Raises _PayloadTooLarge immediately when a chunk or cumulative size exceeds `limit`,
    and ValueError on malformed framing or excessive trailers.
    """
    chunks = []
    total = 0
    while True:
        line = stream.readline(65536)
        if not line:
            raise ValueError("unexpected EOF in chunked body")
        if not line.endswith(b"\r\n"):
            raise ValueError("malformed chunk size line")
        size_token = line[:-2].split(b";", 1)[0].strip(b" \t")
        if not _CHUNK_SIZE_RE.fullmatch(size_token):
            raise ValueError("invalid chunk size")
        chunk_size = int(size_token, 16)
        if chunk_size == 0:
            for _ in range(MAX_CHUNKED_TRAILERS + 1):
                trailer = stream.readline(65536)
                if not trailer or not trailer.endswith(b"\r\n"):
                    raise ValueError("malformed chunk trailer")
                if trailer == b"\r\n":
                    break
            else:
                raise ValueError("too many trailers")
            break
        if chunk_size > limit or total + chunk_size > limit:
            raise _PayloadTooLarge("chunked body exceeds limit")
        data = _read_exact(stream, chunk_size)
        if len(data) != chunk_size:
            raise ValueError("truncated chunk in chunked body")
        crlf = _read_exact(stream, 2)
        if crlf != b"\r\n":
            raise ValueError("malformed chunk terminator")
        total += chunk_size
        chunks.append(data)
    return b"".join(chunks)


class PruneProxyHandler(BaseHTTPRequestHandler):
    """HTTP/1.1 streaming reverse-proxy handler with turn-boundary tool compaction."""

    protocol_version = "HTTP/1.1"
    timeout = CLIENT_READ_TIMEOUT

    def log_message(self, format, *args):
        """Silence request logging so secrets, tokens, or payloads are never emitted."""
        return

    def _send_local_json(self, status, payload):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.close_connection = True
        self.send_response_only(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
            self.wfile.flush()

    def _parse_request_target(self):
        raw_path = self.path
        if not raw_path or any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in raw_path):
            raise _InvalidRequestTarget("control character or whitespace in request target")
        lower_path = raw_path.lower()
        if lower_path.startswith("http://") or lower_path.startswith("https://"):
            req_parts = urllib.parse.urlsplit(raw_path)
            req_path = req_parts.path or "/"
            req_query = req_parts.query
        else:
            if "?" in raw_path:
                req_path, req_query = raw_path.split("?", 1)
            else:
                req_path, req_query = raw_path, ""
            if not req_path:
                req_path = "/"
        if not req_path.startswith("/"):
            req_path = "/" + req_path
        return req_path, req_query

    def _build_target_path(self, req_path=None, req_query=None):
        upstream = self.server.upstream
        if req_path is None:
            req_path, req_query = self._parse_request_target()
        if upstream.base_path:
            for seg in req_path.split("/"):
                decoded = urllib.parse.unquote(seg)
                if seg == ".." or decoded == ".." or ".." in decoded.split("\\"):
                    raise _InvalidRequestTarget("path traversal in request target")
        target = f"{upstream.base_path}{req_path}" if upstream.base_path else req_path
        if req_query:
            target = f"{target}?{req_query}"
        return target

    def _open_upstream_connection(self):
        upstream = self.server.upstream
        if upstream.scheme == "https":
            return http.client.HTTPSConnection(
                upstream.hostname,
                upstream.port,
                timeout=self.server.timeout,
                context=self.server.ssl_context,
            )
        return http.client.HTTPConnection(
            upstream.hostname,
            upstream.port,
            timeout=self.server.timeout,
        )

    def _handle_request(self):
        self.close_connection = True
        acquired = self.server._request_semaphore.acquire(blocking=False)
        if not acquired:
            try:
                self._send_local_json(503, {"error": "proxy_busy"})
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            return
        try:
            self._handle_request_inner()
        finally:
            self.server._request_semaphore.release()

    def _handle_request_inner(self):
        try:
            req_path, req_query = self._parse_request_target()
        except _InvalidRequestTarget:
            self._send_local_json(400, {"error": "invalid_request_target"})
            return

        if self.command == "GET" and req_path == "/health":
            self._send_local_json(200, {"status": "ok", "proxy": "prune"})
            return

        try:
            target_path = self._build_target_path(req_path, req_query)
        except _InvalidRequestTarget:
            self._send_local_json(400, {"error": "invalid_request_target"})
            return

        te_headers = self.headers.get_all("Transfer-Encoding") or []
        cl_headers = self.headers.get_all("Content-Length") or []
        if te_headers and cl_headers:
            self._send_local_json(400, {"error": "conflicting_body_framing"})
            return

        is_chunked = False
        if te_headers:
            codings = []
            for header_val in te_headers:
                for token in header_val.split(","):
                    coding = token.strip().lower()
                    if coding:
                        codings.append(coding)
            if not codings or codings[-1] != "chunked":
                self._send_local_json(400, {"error": "invalid_transfer_encoding"})
                return
            if any(coding != "chunked" for coding in codings):
                self._send_local_json(501, {"error": "unsupported_transfer_encoding"})
                return
            if len(codings) > 1:
                self._send_local_json(400, {"error": "invalid_transfer_encoding"})
                return
            is_chunked = True

        content_length = None
        if cl_headers:
            parsed_lengths = set()
            for header_val in cl_headers:
                for part in header_val.split(","):
                    token = part.strip()
                    if not _CONTENT_LENGTH_RE.fullmatch(token):
                        self._send_local_json(400, {"error": "invalid_content_length"})
                        return
                    parsed_lengths.add(int(token))
            if len(parsed_lengths) != 1:
                self._send_local_json(400, {"error": "conflicting_content_length"})
                return
            content_length = next(iter(parsed_lengths))

        stream_passthrough_len = None
        body = b""
        if is_chunked:
            try:
                body = _read_chunked_body(self.rfile, MAX_PROXY_BODY_BYTES)
            except _PayloadTooLarge:
                self._send_local_json(413, {"error": "payload_too_large"})
                return
            except ValueError:
                self._send_local_json(400, {"error": "invalid_chunked_body"})
                return
            except (TimeoutError, socket.timeout, BrokenPipeError, ConnectionResetError):
                return
            if self.command == "POST" and not self.headers.get("Content-Encoding"):
                body = compact_request_body(self.path, body, save_captures=self.server.save_captures)
        elif content_length is not None:
            if content_length > MAX_PROXY_BODY_BYTES:
                stream_passthrough_len = content_length
            elif content_length > 0:
                try:
                    body = _read_exact(self.rfile, content_length)
                except (TimeoutError, socket.timeout, BrokenPipeError, ConnectionResetError):
                    return
                if len(body) != content_length:
                    self._send_local_json(400, {"error": "incomplete_body"})
                    return
                if self.command == "POST" and not self.headers.get("Content-Encoding"):
                    body = compact_request_body(self.path, body, save_captures=self.server.save_captures)

        forward_headers = _filter_headers(
            self.headers,
            strip_extra=("host", "content-length", "expect"),
        )
        for key, value in forward_headers:
            if not _is_safe_header_text(key) or not _is_safe_header_text(value):
                self._send_local_json(400, {"error": "invalid_request_header"})
                return

        send_length = None
        if stream_passthrough_len is not None:
            send_length = stream_passthrough_len
        elif body or content_length is not None or is_chunked or self.command in ("POST", "PUT", "PATCH"):
            send_length = len(body)

        try:
            self.connection.settimeout(self.server.timeout)
        except OSError:
            pass

        conn = None
        try:
            conn = self._open_upstream_connection()
            conn.putrequest(
                self.command,
                target_path,
                skip_host=True,
                skip_accept_encoding=True,
            )
            conn.putheader("Host", self.server.upstream.host_header)
            for key, value in forward_headers:
                conn.putheader(key, value)
            if send_length is not None:
                conn.putheader("Content-Length", str(send_length))
            conn.endheaders()

            if stream_passthrough_len is not None:
                remaining = stream_passthrough_len
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, 65536))
                    if not chunk:
                        conn.close()
                        conn = None
                        try:
                            self._send_local_json(400, {"error": "incomplete_body"})
                        except (BrokenPipeError, ConnectionResetError, OSError):
                            pass
                        return
                    conn.send(chunk)
                    remaining -= len(chunk)
            elif body:
                conn.send(body)

            resp = conn.getresponse()
            self._relay_response(resp)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (OSError, http.client.HTTPException, ValueError):
            try:
                self._send_local_json(502, {"error": "upstream_unavailable"})
            except (BrokenPipeError, ConnectionResetError, OSError):
                self.close_connection = True
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass

    def _relay_response(self, resp):
        self.close_connection = True
        reason = resp.reason if resp.reason is not None else ""
        if not _is_safe_header_text(reason):
            self._send_local_json(502, {"error": "malformed_upstream_response"})
            return

        no_body = (
            self.command == "HEAD"
            or resp.status in (204, 304)
            or (100 <= resp.status < 200)
        )
        response_headers = _filter_headers(
            resp.headers,
            strip_extra=("content-length",) if resp.chunked else (),
        )
        has_content_length = any(k.lower() == "content-length" for k, _ in response_headers)
        use_chunked = (not no_body) and (resp.chunked or not has_content_length)
        if use_chunked:
            response_headers = [(k, v) for k, v in response_headers if k.lower() != "content-length"]

        for key, value in response_headers:
            if not _is_safe_header_text(key) or not _is_safe_header_text(value):
                self._send_local_json(502, {"error": "malformed_upstream_response"})
                return

        self.send_response_only(resp.status, reason)
        for key, value in response_headers:
            self.send_header(key, value)
        if use_chunked:
            self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()

        if no_body:
            self.wfile.flush()
            return

        if use_chunked:
            while True:
                chunk = resp.read1(STREAM_CHUNK_SIZE)
                if not chunk:
                    break
                self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii"))
                self.wfile.write(chunk)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        else:
            while True:
                chunk = resp.read1(STREAM_CHUNK_SIZE)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _handle_request


class PruneProxyServer(ThreadingHTTPServer):
    """Loopback-first multithreaded HTTP/SSE proxy server."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        host,
        port,
        upstream,
        *,
        save_captures=False,
        allow_non_loopback=False,
        timeout=DEFAULT_UPSTREAM_TIMEOUT,
    ):
        bind_host = _validate_bind_host(host, allow_non_loopback=allow_non_loopback)
        bind_port = _validate_port(port)
        self.upstream = _validate_upstream(upstream)
        self.save_captures = bool(save_captures)
        self.timeout = float(timeout)
        self.ssl_context = ssl.create_default_context() if self.upstream.scheme == "https" else None
        self._request_semaphore = threading.BoundedSemaphore(MAX_CONCURRENT_REQUESTS)

        try:
            if ipaddress.ip_address(bind_host).version == 6:
                self.address_family = socket.AF_INET6
            else:
                self.address_family = socket.AF_INET
        except ValueError:
            self.address_family = socket.AF_INET

        super().__init__((bind_host, bind_port), PruneProxyHandler)

    def handle_error(self, request, client_address):
        """Suppress raw tracebacks so client headers, tokens, or payloads are never leaked."""
        return


def create_proxy_server(
    host=DEFAULT_HOST,
    port=DEFAULT_PORT,
    upstream="",
    *,
    save_captures=False,
    allow_non_loopback=False,
    timeout=DEFAULT_UPSTREAM_TIMEOUT,
):
    """Create and bind a PruneProxyServer without starting serve_forever()."""
    return PruneProxyServer(
        host,
        port,
        upstream,
        save_captures=save_captures,
        allow_non_loopback=allow_non_loopback,
        timeout=timeout,
    )
