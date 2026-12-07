#!/usr/bin/env python3
"""Run approved vectors through separate CLI and MCP stdio processes against a reset HTTP Gateway."""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import copy
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import select
import subprocess
import sys
import tempfile
import threading
from threading import Lock
import time
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import islice
from pathlib import Path
from typing import Any, Callable, Iterator

from validate import VectorError, _decode_json, _encode_json, _json_equal, _load_json, validate_vectors
from verify_artifact import restored_package

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from evidence_redaction import sanitized_xml


ULID = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
STDERR_LIMIT = 64 * 1024
REPLAY_WORKERS = min(12, max(6, (os.cpu_count() or 4) * 2))


def _replay_all(vectors: list[Path], replay_vector: Callable[[Path], str]) -> None:
    """Refill a bounded worker window only after inspecting its completed probes."""
    remaining = iter(enumerate(vectors))
    completed = {}
    next_result = 0
    with ThreadPoolExecutor(max_workers=REPLAY_WORKERS) as workers:
        active = {workers.submit(replay_vector, vector): index
                  for index, vector in islice(remaining, REPLAY_WORKERS)}
        while active:
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in sorted(finished, key=active.__getitem__):
                completed[active.pop(future)] = future.result()
            while next_result in completed:
                print(completed.pop(next_result))
                next_result += 1
            for index, vector in islice(remaining, len(finished)):
                active[workers.submit(replay_vector, vector)] = index


def _fail(message: str) -> None:
    raise VectorError(message)


def _canonical(value: Any) -> str:
    return _encode_json(value, sort_keys=True, ensure_ascii=False)


def _stderr_diagnostic(value: str | bytes) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    if len(raw) > STDERR_LIMIT:
        return "[stderr omitted: exceeds 64 KiB]"
    return sanitized_xml(raw.decode("utf-8", errors="replace")) if raw else ""


@contextmanager
def _probe_stderr(directory: Path | None, name: str, probe: str) -> Iterator[dict[str, list[str]]]:
    if directory is None:
        yield {}
        return
    diagnostics: list[str] = []
    try:
        yield {"diagnostics": diagnostics}
    finally:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.json").write_text(json.dumps({"probe": probe, "stderr": diagnostics}, indent=2) + "\n")


def _escape_pointer_token(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _pointer(document: Any, path: str) -> tuple[bool, Any]:
    if path == "":
        return True, document
    current = document
    for token in path[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and token.isdecimal() and int(token) < len(current):
            current = current[int(token)]
        else:
            return False, None
    return True, current


def _assert_result(result: Any, assertion: dict[str, Any], location: str) -> None:
    present, actual = _pointer(result, assertion["path"])
    operator = assertion["operator"]
    expected = assertion["value"]
    if operator == "exists":
        passed = present is expected
    elif not present:
        passed = False
    elif operator == "equals":
        passed = _json_equal(actual, expected)
    elif operator == "arrayLength":
        passed = isinstance(actual, list) and len(actual) == expected
    else:
        passed = (isinstance(actual, list) and any(_json_equal(item, expected) for item in actual)
                  or isinstance(actual, str) and isinstance(expected, str) and expected in actual
                  or isinstance(actual, dict) and isinstance(expected, dict)
                  and all(key in actual and _json_equal(actual[key], value) for key, value in expected.items()))
    if not passed:
        _fail(f"{location}: assertion {operator} at {assertion['path'] or '/'} expected {expected!r}; got {actual!r}; result {_canonical(result)}")


def _mask(document: dict[str, Any], step: dict[str, Any], location: str) -> dict[str, Any]:
    normalized = copy.deepcopy(document)
    if step["kind"] == "command" and "correlationId" not in step["envelope"] \
            and normalized.get("correlationId") != normalized.get("messageId"):
        _fail(f"{location}/correlationId: default correlation must equal the generated messageId")
    for pointer in step["expectedGateway"]["maskGenerated"]:
        field = pointer[1:]
        value = normalized.get(field)
        if not isinstance(value, str) or ULID.fullmatch(value) is None:
            _fail(f"{location}/{field}: generated identifier is not a ULID: {value!r}")
        normalized[field] = "<generated>"
    return normalized


def _assert_fresh_message(request: dict, step: dict, seen: set[str], location: str) -> None:
    if step["kind"] != "command":
        return
    message = request["body"].get("messageId")
    if not isinstance(message, str) or ULID.fullmatch(message) is None:
        _fail(f"{location}/messageId: generated identifier is not a ULID: {message!r}")
    if message in seen:
        _fail(f"{location}/messageId: generated request messageId was reused across distinct calls")
    seen.add(message)


def _mask_result(document: dict[str, Any], step: dict[str, Any], location: str) -> dict[str, Any]:
    normalized = copy.deepcopy(document)
    if step["kind"] == "command" and "error" in normalized:
        expected = _expected_gateway_error(step, document)
        if expected is not None and "correlationId" in expected \
                and "correlationId" not in step["envelope"] \
                and _error_uses_submitted_correlation(step):
            value = normalized["error"].get("correlationId")
            if not isinstance(value, str) or ULID.fullmatch(value) is None:
                _fail(f"{location}/error/correlationId: generated identifier is not a ULID: {value!r}")
            normalized["error"]["correlationId"] = "<generated>"
    if step["kind"] == "command" and "error" not in normalized:
        for field in ("messageId", "correlationId"):
            response = _sdk_response(step)
            generated = (response["messageId"] is None or "messageId" in step["scriptedResponse"]["echoRequestFields"]) \
                if field == "messageId" else "correlationId" not in step["envelope"]
            if generated:
                value = normalized.get(field)
                if not isinstance(value, str) or ULID.fullmatch(value) is None:
                    _fail(f"{location}/{field}: generated identifier is not a ULID: {value!r}")
                normalized[field] = "<generated>"
    return normalized


def _expect_fields(actual: Any, expected: Any, location: str) -> None:
    if _json_equal(actual, expected):
        return
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(actual.keys() - expected.keys()):
            _fail(f"{location}/{_escape_pointer_token(key)}: unexpected Gateway field")
        for key, value in expected.items():
            if key not in actual:
                _fail(f"{location}/{_escape_pointer_token(key)}: expected Gateway field is missing")
            if not _json_equal(actual[key], value):
                _expect_fields(actual[key], value, f"{location}/{_escape_pointer_token(key)}")
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(actual) != len(expected):
            _fail(f"{location}: expected {_canonical(expected)}, got {_canonical(actual)}")
        for index, (actual_item, expected_item) in enumerate(zip(actual, expected)):
            if not _json_equal(actual_item, expected_item):
                _expect_fields(actual_item, expected_item, f"{location}/{index}")
    else:
        _fail(f"{location}: expected {_canonical(expected)}, got {_canonical(actual)}")


def _assert_discovery_parity(
    exit_code: int, mcp_error: bool, cli_document: Any, mcp_document: Any, location: str,
) -> None:
    if exit_code != 0 or mcp_error or not _json_equal(cli_document, mcp_document):
        _fail(f"{location}: CLI/MCP discovery differs: exit={exit_code}, isError={mcp_error}; "
              f"CLI={_canonical(cli_document)}; MCP={_canonical(mcp_document)}")


def _assert_document_parity(cli_document: Any, mcp_document: Any, location: str) -> None:
    if not _json_equal(cli_document, mcp_document):
        _fail(f"{location}: canonical CLI/MCP documents differ: "
              f"{_canonical(cli_document)} != {_canonical(mcp_document)}")


def _assert_error_parity(cli_document: Any, mcp_document: Any, location: str) -> None:
    if not _json_equal(cli_document, mcp_document):
        _fail(f"{location}: CLI/MCP error documents differ: "
              f"{_canonical(cli_document)} != {_canonical(mcp_document)}")


def _assert_request_parity(cli_request: Any, mcp_request: Any, location: str) -> None:
    if not _json_equal(cli_request, mcp_request):
        _fail(f"{location}: captured Gateway requests differ: "
              f"{_canonical(cli_request)} != {_canonical(mcp_request)}")


class ReplayGateway:
    default_catalog_bytes: bytes | None = None

    def __init__(self, steps: list[dict[str, Any]], *, catalog_bytes: bytes | None = None) -> None:
        self.steps = steps
        self.catalog_bytes = catalog_bytes
        self.captured: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                payload = gateway.catalog_bytes if gateway.catalog_bytes is not None else ReplayGateway.default_catalog_bytes
                if self.path == "/api/v1/routing/catalog" and payload is not None:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_error(404, "Not Found")

            def do_POST(self) -> None:
                try:
                    if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                        chunks = bytearray()
                        while True:
                            size = int(self.rfile.readline().split(b";", 1)[0].strip(), 16)
                            if size == 0:
                                while self.rfile.readline().strip():
                                    pass
                                break
                            chunks.extend(self.rfile.read(size))
                            self.rfile.read(2)
                        raw = bytes(chunks)
                    else:
                        length = int(self.headers.get("Content-Length", "0"))
                        raw = self.rfile.read(length)
                    body = _decode_json(raw)
                    with gateway.lock:
                        index = len(gateway.captured)
                        gateway.captured.append({"method": "POST", "path": self.path, "body": body})
                    if index >= len(gateway.steps):
                        status, response = 500, {"error": "unexpected Gateway request"}
                    else:
                        script = gateway.steps[index]["scriptedResponse"]
                        status, response = script["statusCode"], copy.deepcopy(script["body"])
                        for field in script["echoRequestFields"]:
                            response[field] = body[field]
                    encoded = _encode_json(response).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(encoded)))
                    self.end_headers()
                    self.wfile.write(encoded)
                except (ValueError, KeyError) as exc:
                    gateway.failure = str(exc)
                    self.send_error(500, str(exc))

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.failure: str | None = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        # Every probe owns its server. Keep shutdown from waiting out the default 500 ms poll.
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)

    def __enter__(self) -> ReplayGateway:
        self.thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/"

    def assert_consumed(self, location: str) -> None:
        if self.failure is not None or len(self.captured) != len(self.steps):
            _fail(f"{location}: Gateway replay consumed {len(self.captured)}/{len(self.steps)} requests; {self.failure or ''}")


_REPLAY_GATEWAY_CLASS = ReplayGateway


class _BoundedStderr:
    """Drain the child pipe even after reaching the diagnostic retention limit."""

    def __init__(self, diagnostics: list[str] | None) -> None:
        self.diagnostics = diagnostics
        self.retained = bytearray()
        self.stop = threading.Event()

    def __enter__(self) -> _BoundedStderr:
        reader, writer = os.pipe()
        self.writer = os.fdopen(writer, "wb", buffering=0)
        self.thread = threading.Thread(target=self._drain, args=(reader,))
        self.thread.start()
        return self

    def _drain(self, reader: int) -> None:
        try:
            poller = select.poll()
            poller.register(reader, select.POLLIN)
            while not self.stop.is_set():
                if not poller.poll(100):
                    continue
                chunk = os.read(reader, 8192)
                if not chunk:
                    return
                remaining = STDERR_LIMIT + 1 - len(self.retained)
                self.retained.extend(chunk[:remaining])
        finally:
            os.close(reader)

    def __exit__(self, *_: Any) -> None:
        self.writer.close()
        self.thread.join(timeout=1)
        if self.thread.is_alive():
            # A descendant may have inherited the pipe. Do not retain a partial secret.
            self.stop.set()
            self.thread.join()
        if self.diagnostics is not None:
            self.diagnostics.append(self.diagnostic())

    def diagnostic(self) -> str:
        if self.stop.is_set():
            return "[stderr omitted: stream did not close]"
        return _stderr_diagnostic(bytes(self.retained))


LOOPBACK_ISSUER = "http://127.0.0.1:18080/realms/hexalith"
DEFAULT_AUDIENCE = "hexalith-eventstore"
LOOPBACK_TOKEN = "conformance-loopback-token"


def _create_loopback_jwt(subject: str) -> str:
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": subject}, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    return f"{header}.{payload}.conformance-loopback-sig"


class HeadProcess:
    def __init__(self, host: Path, home: str, timeout: float) -> None:
        self.host = host
        self.home = Path(home)
        self.timeout = timeout
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("MCPCLI_", "EVENTSTORE_"))}
        self.profile = self.home / "mcpcli.json"
        self.env["MCPCLI_CONFORMANCE_PROFILE_PATH"] = str(self.profile)
        self._connection: dict[str, Any] = {
            "issuer": LOOPBACK_ISSUER,
            "audience": DEFAULT_AUDIENCE,
            "tokenSource": "loopback-token",
            "token": LOOPBACK_TOKEN,
        }
        self._allowed_extensions: list[str] = []
        self._profile_counter = 0
        self._profile_lock = threading.Lock()
        self._manifest_catalog_cache: list[dict[str, Any]] | None = None
        self._manifest_lock = threading.Lock()

    def _manifest_catalog(self) -> list[dict[str, Any]]:
        with self._manifest_lock:
            if self._manifest_catalog_cache is None:
                process, diagnostic = _run_adapter(self, ["--manifest-catalog"])
                if process.returncode != 0:
                    _fail(f"test host manifest inspection failed: {diagnostic!r}")
                self._manifest_catalog_cache = json.loads(process.stdout)
            return self._manifest_catalog_cache

    def allow_extensions(
        self,
        keys: set[str],
        *,
        gateway: str | None = None,
        issuer: str = LOOPBACK_ISSUER,
        audience: str = DEFAULT_AUDIENCE,
        token_source: str | None = None,
        token: str | None = None,
    ) -> None:
        # Profile allowlists compare valid ASCII keys without regard to case.
        allowed_extensions = sorted({key.lower() for key in keys})
        if gateway is None:
            if token_source is not None or token is not None:
                _fail("A token source or token requires a connected profile.")
            selected_gateway = "http://127.0.0.1:18170/"
            selected_source, selected_token = "loopback-token", LOOPBACK_TOKEN
        else:
            selected_gateway = gateway
            selected_source = token_source if token_source is not None else (
                "bearer-env" if token is None else "loopback-token")
            selected_token = token
            if selected_source == "loopback-token":
                if selected_token is None or not selected_token.strip():
                    _fail("A loopback-token profile requires a token.")
            elif selected_token is not None:
                _fail("Only a loopback-token profile can store a token.")

        connection: dict[str, Any] = {"issuer": issuer, "audience": audience, "tokenSource": selected_source}
        if selected_token is not None:
            connection["token"] = selected_token
        document: dict[str, Any] = {
            "version": 2,
            "profiles": {"conformance": {
                "gateway": selected_gateway,
                **connection,
                "allowedExtensions": allowed_extensions,
            }},
        }
        # Offline discovery (url=None) must not use a gateway when none was supplied.
        if gateway is not None:
            document["activeProfile"] = "conformance"
        self.profile.write_text(json.dumps(document), encoding="utf-8")
        self._connection = connection
        self._allowed_extensions = allowed_extensions

    def _invocation_env(self, url: str | None, actor: str | None = None) -> tuple[dict[str, str], Path | None]:
        if url is None:
            return self.env, None
        with self._profile_lock:
            self._profile_counter += 1
            call_profile = self.home / f"mcpcli-call-{self._profile_counter}.json"
        entry = {"gateway": url, **self._connection}
        if actor is not None and entry["tokenSource"] == "loopback-token":
            entry["token"] = _create_loopback_jwt(actor)
        if self._allowed_extensions:
            entry["allowedExtensions"] = self._allowed_extensions
        call_profile.write_text(json.dumps({
            "version": 2,
            "activeProfile": "conformance",
            "profiles": {"conformance": entry},
        }), encoding="utf-8")
        return self.env | {"MCPCLI_CONFORMANCE_PROFILE_PATH": str(call_profile)}, call_profile

    def _base(self) -> list[str]:
        return ["dotnet", str(self.host)]

    def cli(self, args: list[str], url: str | None = None, tenant: str | None = None,
            actor: str | None = None, *, diagnostics: list[str] | None = None) -> tuple[int, dict[str, Any]]:
        command = self._base() + args + ["--format", "json"]
        if tenant is not None:
            command += ["--tenant", tenant]
        env, call_profile = self._invocation_env(url, actor=actor)
        try:
            with _BoundedStderr(diagnostics) as stderr:
                result = subprocess.run(command, stdout=subprocess.PIPE, stderr=stderr.writer,
                                        timeout=self.timeout, env=env, check=False)
        finally:
            if call_profile is not None:
                call_profile.unlink(missing_ok=True)
        try:
            document = _decode_json(result.stdout.decode("utf-8"))
        except ValueError as exc:
            diagnostic = diagnostics[-1] if diagnostics is not None else stderr.diagnostic()
            _fail(f"CLI {args}: exit {result.returncode}; invalid JSON stdout {result.stdout!r}; stderr {diagnostic!r}: {exc}")
        return result.returncode, document

    def mcp(self, tool: str, arguments: dict[str, Any], url: str | None = None,
            tenant: str | None = None, actor: str | None = None, *,
            diagnostics: list[str] | None = None) -> tuple[bool, dict[str, Any]]:
        command = self._base() + ["mcp", "--transport", "stdio", "--strict"]
        if tenant is not None:
            command += ["--tenant", tenant]
        deadline = time.monotonic() + self.timeout
        stderr = _BoundedStderr(diagnostics)
        env, call_profile = self._invocation_env(url, actor=actor)
        try:
            with stderr:
                process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=stderr.writer, env=env, bufsize=0)
                try:
                    return self._mcp_call(process, deadline, tool, arguments)
                finally:
                    _stop_mcp_process(process)
        except (KeyError, ValueError, OSError) as exc:
            _fail(f"MCP {tool}: {exc}; stderr {stderr.diagnostic()!r}")
        finally:
            if call_profile is not None:
                call_profile.unlink(missing_ok=True)

    def _mcp_call(self, process: subprocess.Popen[bytes], deadline: float, tool: str,
                  arguments: dict[str, Any], client: _JsonRpcClient | None = None) -> tuple[bool, dict[str, Any]]:
        if client is None:
            client = _JsonRpcClient(process, self.timeout, deadline=deadline)
            client.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                          "clientInfo": {"name": "mcpcli-conformance", "version": "1"}})
            client.notify("notifications/initialized", {})
        else:
            client.deadline = deadline
        reply = client.request("tools/call", {"name": tool, "arguments": arguments})
        # Cleanup has its own bounded waits after the response deadline.
        if time.monotonic() >= deadline:
            _fail("MCP stdio response timed out")
        result = reply["result"]
        structured = result.get("structuredContent")
        if not isinstance(structured, dict):
            _fail(f"missing structuredContent: {reply!r}")
        content = result.get("content", [])
        if len(content) != 1 or not _json_equal(_decode_json(content[0]["text"]), structured):
            _fail("text and structuredContent differ")
        return bool(result.get("isError", False)), structured

    @contextmanager
    def _mcp_session(self, url: str | None = None, tenant: str | None = None,
                     actor: str | None = None) -> Iterator[Any]:
        command = self._base() + ["mcp", "--transport", "stdio", "--strict"]
        if tenant is not None:
            command += ["--tenant", tenant]
        stderr = _BoundedStderr(None)
        env, call_profile = self._invocation_env(url, actor=actor)
        session_error: BaseException | None = None
        try:
            with stderr:
                try:
                    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                               stderr=stderr.writer, env=env, bufsize=0)
                except (KeyError, ValueError, OSError) as exc:
                    session_error = exc
                    raise
                try:
                    try:
                        client = _JsonRpcClient(process, self.timeout)
                        client.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                      "clientInfo": {"name": "mcpcli-conformance", "version": "1"}})
                        client.notify("notifications/initialized", {})
                    except (KeyError, ValueError, OSError) as exc:
                        session_error = exc
                        raise

                    def invoke(tool: str, arguments: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
                        nonlocal session_error
                        try:
                            return self._mcp_call(process, time.monotonic() + self.timeout, tool, arguments, client=client)
                        except (KeyError, ValueError, OSError) as exc:
                            session_error = exc
                            raise

                    yield invoke
                finally:
                    try:
                        _stop_mcp_process(process)
                    except (KeyError, ValueError, OSError) as exc:
                        session_error = exc
                        raise
        except (KeyError, ValueError, OSError) as exc:
            if exc is session_error:
                _fail(f"MCP stdio session: {exc}; stderr {stderr.diagnostic()!r}")
            raise
        finally:
            if call_profile is not None:
                call_profile.unlink(missing_ok=True)


def _stop_mcp_process(process: subprocess.Popen[bytes]) -> None:
    if process.stdin is not None:
        process.stdin.close()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
    finally:
        if process.stdout is not None:
            process.stdout.close()


class _JsonRpcClient:
    def __init__(self, process: subprocess.Popen[bytes], timeout: float, *, deadline: float | None = None) -> None:
        self.process = process
        self.deadline = time.monotonic() + timeout if deadline is None else deadline
        self.next_id = 1
        self.pending = b""

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        request_id = self.next_id
        self.next_id += 1
        self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        while True:
            reply = self._read(self.deadline)
            if not _json_equal(reply.get("id"), request_id):
                continue
            if "error" in reply:
                _fail(f"JSON-RPC {method}: {reply['error']!r}")
            return reply

    def _write(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        if time.monotonic() >= self.deadline:
            _fail("MCP stdio response timed out")
        self.process.stdin.write((json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def _read(self, deadline: float) -> dict[str, Any]:
        assert self.process.stdout is not None
        if time.monotonic() >= deadline:
            _fail("MCP stdio response timed out")
        while b"\n" not in self.pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _fail("MCP stdio response timed out")
            ready, _, _ = select.select([self.process.stdout], [], [], remaining)
            if not ready:
                _fail("MCP stdio response timed out")
            chunk = os.read(self.process.stdout.fileno(), 4096)
            if not chunk:
                _fail(f"MCP stdio closed before response; process exit {self.process.poll()}")
            self.pending += chunk
        line, self.pending = self.pending.split(b"\n", 1)
        reply = _decode_json(line)
        if time.monotonic() >= deadline:
            _fail("MCP stdio response timed out")
        return reply


def _call_args(step: dict[str, Any], payload_override: str | None = None) -> tuple[list[str], str, dict[str, Any]]:
    envelope = step["envelope"]
    payload = payload_override if payload_override is not None else _canonical(step["payload"])
    cli = ["send" if step["kind"] == "command" else "query", step["operation"], "--payload", payload]
    mcp: dict[str, Any] = {"operation": step["operation"], "payload": payload}
    options = ("aggregateId", "correlationId", "idempotencyKey", "extensions") if step["kind"] == "command" else (
        "aggregateId", "entityId", "pageSize", "offset", "cursor")
    for option in options:
        if option not in envelope:
            continue
        mcp[option] = envelope[option]
        if option == "extensions":
            for key, value in envelope[option].items():
                cli += ["--extension", f"{key}={value}"]
        elif option == "cursor":
            cli.append(f"--cursor={envelope[option]}")
        else:
            cli += ["--" + re.sub(r"[A-Z]", lambda match: "-" + match.group().lower(), option), str(envelope[option])]
    return cli, "send_command" if step["kind"] == "command" else "run_query", mcp


def _run_step(head: HeadProcess, step: dict[str, Any], url: str, label: str,
              verify_assertions: bool = True, evidence: list | None = None,
              diagnostics: list[str] | None = None, mcp_caller: Any | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    cli_args, tool, mcp_args = _call_args(step)
    envelope = step["envelope"]
    capture = {} if diagnostics is None else {"diagnostics": diagnostics}
    if label == "CLI":
        exit_code, document = head.cli(cli_args, url, envelope["tenant"], envelope.get("actor"), **capture)
        if evidence is not None:
            evidence.append(document)
        if exit_code not in (0, 2) or (exit_code == 0) == ("error" in document):
            _fail(f"{label} {step['operation']}: inconsistent exit {exit_code} and result {document!r}")
    else:
        if mcp_caller is not None:
            is_error, document = mcp_caller(tool, mcp_args)
        else:
            is_error, document = head.mcp(tool, mcp_args, url, envelope["tenant"], envelope.get("actor"), **capture)
        if evidence is not None:
            evidence.append(document)
        if is_error != ("error" in document):
            _fail(f"{label} {step['operation']}: inconsistent isError and result {document!r}")
    _assert_result_contract(document, step, f"{label} {step['operation']}", head=label)
    if verify_assertions:
        for index, assertion in enumerate(step["assertions"]):
            _assert_result(document, assertion, f"{label} {step['operation']}/assertions/{index}")
    return document, {}


def _nonblank(*values: Any) -> str | None:
    return next((value for value in values if isinstance(value, str) and value.strip()), None)


def _response_body(step: dict) -> dict:
    body = copy.deepcopy(step["scriptedResponse"]["body"])
    for field in step["scriptedResponse"]["echoRequestFields"]:
        body[field] = step["envelope"].get(field, "01J9MZHXT3RKM0VWXRXGSJDATN")
    return body


def _response_depth(value: Any) -> int:
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else None
    return 0 if children is None else 1 + max((_response_depth(child) for child in children), default=0)


def _sdk_response(step: dict) -> dict | None:
    """Read the pinned SDK's typed envelope, leaving JsonElement payloads opaque.

    Web JSON names are case-insensitive; unknown members are skipped, but still
    count toward the serializer's depth limit. Invalid typed values fail the
    entire response before correlation or semantic-success handling.
    """
    body = _response_body(step)
    if _response_depth(body) > 64:
        return None

    def properties(value, converters, defaults=None):
        if not isinstance(value, dict):
            raise ValueError("typed object required")
        result = dict(defaults or {})
        # SDK property matching does not fold non-ASCII lookalikes into its ASCII names.
        # Validate each occurrence before a later case variant can overwrite it.
        for key, item in value.items():
            name = key.lower() if key.isascii() else key
            if name in converters:
                result[name] = converters[name](item)
        return result

    def string(value):
        if value is not None and not isinstance(value, str):
            raise ValueError("typed string required")
        return value

    def boolean(value, nullable=True):
        if not (nullable and value is None) and type(value) is not bool:
            raise ValueError("typed boolean required")
        return value

    def integer(value, bits, nullable=True):
        if nullable and value is None:
            return None
        # JsonSerializerDefaults.Web permits quoted numbers, not bools/floats.
        if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+", value):
            sign = value[0] if value[0] in "+-" else ""
            value = int(sign + (value[len(sign):].lstrip("0") or "0"))
        if type(value) is not int or not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
            raise ValueError("typed integer required")
        return value

    def timestamp(value):
        if value is None:
            return None
        value = string(value)
        # System.Text.Json's extended ISO profile requires calendar dates, T,
        # decimal-point fractions (zero to 16 digits), and colon-delimited offsets.
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9]{2}:[0-9]{2}"
                        r"(?::[0-9]{2}(?:\.[0-9]{0,16})?)?(?:Z|[+-][0-9]{2}:[0-9]{2})?)?", value) is None:
            raise ValueError("typed timestamp required")
        offset = re.search(r"([+-])([0-9]{2}):([0-9]{2})\Z", value)
        if offset is not None and (int(offset[3]) > 59 or int(offset[2]) > 14
                                   or int(offset[2]) == 14 and int(offset[3]) != 0):
            raise ValueError("typed timestamp offset required")
        datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        return value

    def warnings(value):
        if value is not None:
            if not isinstance(value, list):
                raise ValueError("typed warning list required")
            for warning in value:
                string(warning)
        return value

    def paging(value):
        if value is None:
            return None
        fields = properties(value, {
            "pagesize": lambda item: integer(item, 32, False),
            "offset": lambda item: integer(item, 32),
            "nextcursor": string, "totalcount": lambda item: integer(item, 64), "hasmore": boolean,
        }, {"pagesize": 0})
        return {target: fields[source] for source, target in {
            "pagesize": "pageSize", "offset": "offset", "nextcursor": "nextCursor",
            "totalcount": "totalCount", "hasmore": "hasMore",
        }.items() if fields.get(source) is not None}

    def metadata(value):
        return None if value is None else properties(value, {
            "etag": string, "projectionversion": string, "servedat": timestamp,
            "isnotmodified": boolean, "isstale": boolean, "isdegraded": boolean,
            "warningcodes": warnings, "paging": paging,
        })

    try:
        if step["kind"] == "command":
            typed = properties(body, {"correlationid": string, "messageid": string, "resultpayload": lambda item: item})
            return {"correlationId": typed.get("correlationid"), "messageId": typed.get("messageid"),
                    "resultPayload": typed.get("resultpayload")}
        typed = properties(body, {"correlationid": string, "payload": lambda item: item,
            "success": lambda item: boolean(item, False), "errormessage": string, "metadata": metadata}, {"success": True})
        return {"correlationId": typed.get("correlationid"), "payload": typed.get("payload"),
                "payloadPresent": "payload" in typed, "success": typed["success"],
                "errorMessage": typed.get("errormessage"), "paging": (typed.get("metadata") or {}).get("paging")}
    except (ValueError, TypeError, OverflowError):
        return None


def _error_uses_submitted_correlation(step: dict) -> bool:
    script = step["scriptedResponse"]
    return "correlationId" in script["echoRequestFields"] or (
        step["kind"] == "command" and 200 <= script["statusCode"] < 300)


def _expected_gateway_error(step: dict, document: dict, head: str = "CLI") -> dict | None:
    """Model pinned SDK errors and the validation of a successfully decoded reply."""
    script = step["scriptedResponse"]
    status, body = script["statusCode"], _response_body(step)
    special_detail = None
    problem = not 200 <= status < 300
    response = None if problem else _sdk_response(step)
    if step["kind"] == "query" and status == 304:
        status, special_detail = 502, "Not-modified query response requires projection-backed provenance and a strong ETag."
    elif not problem and (status == 204 or response is None):
        special_detail = ("Query" if step["kind"] == "query" else "Command") + " response body could not be parsed."
    elif response is not None and not _nonblank(response["correlationId"]):
        special_detail = ("Query" if step["kind"] == "query" else "Command") + " response did not contain a valid correlationId."
    elif response is not None and step["kind"] == "command":
        message_id = response["messageId"]
        if message_id is None or ULID.fullmatch(message_id) is not None:
            return None
        correlation = step["envelope"].get("correlationId")
        if correlation is None:
            error = document.get("error")
            correlation = error.get("correlationId") if isinstance(error, dict) else None
            if not isinstance(correlation, str) or ULID.fullmatch(correlation) is None:
                _fail("invalid acknowledgment must preserve the generated command correlationId")
        return {"code": "gateway_error", "status": status,
                "detail": "The Gateway returned an invalid command message ID. The command may have succeeded.",
                "correlationId": correlation}
    elif response is not None and not response["success"]:
        status, special_detail = 200, _nonblank(response["errorMessage"], "Query semantic failure")
        error = {"code": "gateway_error", "status": status, "detail": special_detail}
        correlation = response["correlationId"]
        if isinstance(correlation, str) and ULID.fullmatch(correlation) is not None:
            error["correlationId"] = correlation
        return error
    elif response is not None:
        paging = response["paging"]
        if paging is not None and (paging["pageSize"] <= 0 or paging.get("offset", 0) < 0
                                   or paging.get("totalCount", 0) < 0 or paging.get("nextCursor") == ""):
            return {"code": "gateway_error", "status": status, "detail": "The Gateway returned invalid query paging metadata."}
        if not response["payloadPresent"]:
            return {"code": "internal_error", "message": "The CLI action failed." if head == "CLI" else "MCP tool invocation failed."}
        return None
    if special_detail is not None:
        return {"code": "gateway_error", "status": status, "detail": special_detail}
    if _response_depth(body) > 64:
        body = {}  # Problem JSON parse errors fall back to HTTP metadata.
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = None
    declared_status = body.get("status")
    if "status" in body and type(declared_status) not in (int, float):
        return {"code": "internal_error", "message": "Operation execution failed."}
    if type(declared_status) is int and -(2 ** 31) <= declared_status < 2 ** 31:
        status = declared_status
    # The SDK uses HTTP reason only when title is null, then Core drops blank values.
    problem_title = body.get("title") if isinstance(body.get("title"), str) else title
    error = {"code": "gateway_error", "status": status,
             "detail": _nonblank(body.get("detail"), problem_title, "Gateway request failed.")}
    for target, value in {
        "reason": _nonblank(body.get("reasonCode"), body.get("code"), body.get("reason")),
        "clientAction": _nonblank(body.get("clientAction")),
        "retryAfter": _nonblank(body.get("retryAfter")),
    }.items():
        if value is not None:
            error[target] = value
    if type(body.get("retryable")) is bool:
        error["retryable"] = body["retryable"]
    correlation = body.get("correlationId")
    if isinstance(correlation, str) and ULID.fullmatch(correlation) is not None:
        if "correlationId" in script["echoRequestFields"] and "correlationId" not in step["envelope"]:
            actual = document.get("error", {}).get("correlationId")
            if not isinstance(actual, str) or ULID.fullmatch(actual) is None:
                _fail("required echoed Gateway correlationId is missing or invalid")
            correlation = actual
        error["correlationId"] = correlation
    return error


def _assert_result_contract(document: Any, step: dict[str, Any], location: str, head: str = "CLI") -> None:
    if not isinstance(document, dict):
        _fail(f"{location}: result must be an object")
    expected_error = _expected_gateway_error(step, document, head)
    if expected_error is not None:
        if not _json_equal(document, {"error": expected_error}):
            _fail(f"{location}: required Gateway error document differs: expected {_canonical({'error': expected_error})}; got {_canonical(document)}")
        return
    envelope = step["envelope"]
    expected = {"operation": step["operation"], "tenant": envelope["tenant"]}
    if step["kind"] == "command":
        expected.update(aggregateId=step["expectedGateway"]["body"]["aggregateId"], status="accepted")
        for key in ("messageId", "correlationId"):
            if not isinstance(document.get(key), str) or ULID.fullmatch(document[key]) is None:
                _fail(f"{location}/{key}: required canonical ULID result is missing")
        expected["messageId"] = document["messageId"]
        expected["correlationId"] = envelope.get("correlationId", document["correlationId"])
        if "idempotencyKey" in envelope:
            expected["idempotencyKey"] = envelope["idempotencyKey"]
        elif "idempotencyKey" in document:
            _fail(f"{location}/idempotencyKey: unsupplied key must remain absent")
        response = _sdk_response(step)
        if response.get("resultPayload") is not None:
            expected["result"] = response["resultPayload"]
    else:
        response = _sdk_response(step)
        expected["document"] = response["payload"]
        if response["paging"] is not None:
            expected["paging"] = response["paging"]
    for field, value in expected.items():
        if field not in document or not _json_equal(document[field], value):
            _fail(f"{location}/{field}: required result must equal {_canonical(value)}")
    if document.keys() != expected.keys():
        _fail(f"{location}: unexpected result field(s): {sorted(document.keys() - expected.keys())}")


def _assert_result_request_binding(document: dict, request: dict, step: dict, location: str) -> None:
    if "error" in document:
        expected = _expected_gateway_error(step, document)
        if expected is not None and "correlationId" in expected \
                and _error_uses_submitted_correlation(step) \
                and document["error"].get("correlationId") != request.get("correlationId"):
            _fail(f"{location}/error/correlationId: result does not preserve the submitted identifier")
        return
    if step["kind"] != "command":
        return
    response = _sdk_response(step)
    expected_message = request["messageId"] if "messageId" in step["scriptedResponse"]["echoRequestFields"] \
        else response["messageId"] if response["messageId"] is not None else request["messageId"]
    for field, expected in (("messageId", expected_message), ("correlationId", request["correlationId"])):
        if document.get(field) != expected:
            _fail(f"{location}/{field}: result does not preserve the submitted/returned identifier")


def _steps(vector: dict[str, Any]):
    for group in ("prerequisites", "invocation", "postconditions"):
        if group == "invocation":
            yield "/invocation", vector[group]
        else:
            for index, step in enumerate(vector[group]):
                yield f"/{group}/{index}", step


def _run_adapter(head: HeadProcess, args: list[str]) -> tuple[subprocess.CompletedProcess[str], str]:
    with _BoundedStderr(None) as stderr:
        result = subprocess.run(head._base() + args, stdout=subprocess.PIPE, stderr=stderr.writer,
                                text=True, timeout=head.timeout, env=head.env, check=False)
    return result, stderr.diagnostic()


def _preflight_vectors(head: HeadProcess, vectors: list[Path], catalog: dict[str, str], evidence_file: Path | None = None,
                       *, snapshots: dict[Path, bytes] | None = None) -> None:
    documents = {str(source): _load_json(source) if snapshots is None else _load_json(source, data=snapshots[source])
                 for source in vectors}
    for source, vector in documents.items():
        for pointer, step in _steps(vector):
            expected_kind = "write" if step["kind"] == "command" else "read"
            if catalog.get(step["operation"]) != expected_kind:
                _fail(f"{source}:{pointer}/operation: step kind/operation differs from the complete Catalog")
    with (tempfile.TemporaryDirectory(prefix="core-vectors-", dir=head.home)
          if snapshots is not None else nullcontext()) as directory:
        sources = {}
        if directory is not None:
            for index, source in enumerate(vectors):
                copy_path = Path(directory) / str(index) / source.name
                copy_path.parent.mkdir()
                copy_path.write_bytes(snapshots[source])
                sources[str(copy_path)] = str(source)
        result, diagnostic = _run_adapter(head, ["--validate-vectors", *(sources if sources else map(str, vectors))])
        try:
            compatibility = _decode_json(result.stdout)
        except ValueError as exc:
            _fail(f"Core vector compatibility adapter failed: {exc}; {result.stdout!r}; {diagnostic!r}")
        if sources:
            for request in compatibility["requests"]:
                request["source"] = sources.get(request["source"], request["source"])
            compatibility["findings"] = [
                next((source + finding[len(staged):] for staged, source in sources.items()
                      if finding.startswith(staged + ":")), finding)
                for finding in compatibility["findings"]
            ]
    if evidence_file is not None:
        evidence_file.parent.mkdir(parents=True, exist_ok=True)
        evidence_file.write_text(_encode_json(compatibility, indent=2) + "\n")
    if result.returncode != 0 or compatibility["findings"]:
        _fail("\n".join(compatibility["findings"]) or f"Core vector compatibility failed: {diagnostic}")
    expected_steps = {(source, pointer): step for source, vector in documents.items() for pointer, step in _steps(vector)}
    captured = set()
    for request in compatibility["requests"]:
        key = (request["source"], request["pointer"])
        if key not in expected_steps or key in captured:
            _fail(f"Core vector compatibility returned an unexpected/duplicate step: {key!r}")
        captured.add(key)
        step = expected_steps[key]
        normalized = _mask(request["body"], step, f"{key[0]}:{key[1]}/expectedGateway/body")
        _expect_fields(normalized, step["expectedGateway"]["body"], f"{key[0]}:{key[1]}/expectedGateway/body")
    if captured != expected_steps.keys():
        _fail("Core vector compatibility omitted validated steps")
    head.allow_extensions({key for vector in documents.values() for _, step in _steps(vector)
                           for key in step["envelope"].get("extensions", {})})


def _verify_artifact_in_host(host: Path, artifact: Path, package: tuple[str, str],
                             assets_path: Path | None = None) -> None:
    deps = host.with_suffix(".deps.json")
    data = json.loads(deps.read_text(encoding="utf-8"))
    package_id, version = package
    matches = [(name, metadata) for name, metadata in data["libraries"].items()
               if name.rsplit("/", 1)[0].casefold() == package_id.casefold() and metadata.get("type") == "package"]
    if len(matches) != 1 or matches[0][0].rsplit("/", 1)[1] != version:
        _fail(f"{deps}: restored flagged package does not match {package_id}@{version}: {[name for name, _ in matches]}")
    if assets_path is None:
        if len(host.parents) < 4:
            _fail(f"{host}: restore assets are required; supply --assets")
        assets_path = host.parents[3] / "obj/project.assets.json"
    if not assets_path.is_file():
        _fail(f"{assets_path}: restore assets are unavailable; supply --assets")
    assets = json.loads(assets_path.read_text(encoding="utf-8"))
    identity = matches[0][0]
    library = assets.get("libraries", {}).get(identity)
    if not isinstance(library, dict) or library.get("type") != "package":
        _fail(f"{assets_path}: restored package does not match {identity}")
    try:
        _, restored = restored_package(assets, identity, library)
    except RuntimeError as error:
        _fail(str(error))
    actual_hash = "sha512-" + base64.b64encode(hashlib.sha512(artifact.read_bytes()).digest()).decode("ascii")
    if restored["artifactHash"] != actual_hash:
        _fail(f"{deps}: restored package hash differs from immutable artifact {artifact}")
    if matches[0][1].get("sha512") != restored["assetsHash"]:
        _fail(f"{deps}: package restore content hash differs from {assets_path}")
    target = data.get("targets", {}).get(data.get("runtimeTarget", {}).get("name"), {})
    runtime = target.get(identity, {}).get("runtime", {})
    runtime_dlls = [name for name in runtime if name.endswith(".dll")]
    restored_runtime = {name for target in assets.get("targets", {}).values()
                        for name in target.get(identity, {}).get("runtime", {})}
    if not runtime_dlls or not set(runtime_dlls) <= restored_runtime:
        _fail(f"{deps}: selected package runtime DLL assets differ from {assets_path}")
    with zipfile.ZipFile(artifact) as archive:
        for asset in runtime_dlls:
            output = host.parent / Path(asset).name
            if asset not in archive.namelist() or not output.is_file() \
                    or output.read_bytes() != archive.read(asset):
                _fail(f"{output}: host runtime DLL bytes differ from immutable artifact entry {asset}")


def _manifest_entry(head: HeadProcess, package_id: str) -> list[dict[str, Any]]:
    if isinstance(head, HeadProcess):
        packages = head._manifest_catalog()
    else:
        process, diagnostic = _run_adapter(head, ["--manifest-catalog"])
        if process.returncode != 0:
            _fail(f"test host manifest inspection failed: {diagnostic!r}")
        packages = json.loads(process.stdout)
    matching = [item for item in packages if item["packageId"].casefold() == package_id.casefold()]
    if len(matching) != 1:
        _fail(f"test host flagged manifest must contain exactly one {package_id} entry; found {len(matching)}")
    operations = matching[0]["operations"]
    names = [item["name"] for item in operations]
    if len(names) != len(set(names)) or not names:
        _fail(f"test host flagged manifest has duplicate or no Operations for {package_id}")
    return operations


def _manifest_operations(head: HeadProcess, package_id: str) -> dict[str, str]:
    return {item["name"]: item["kind"] for item in _manifest_entry(head, package_id)}


def _manifest_shapes(head: HeadProcess, package_id: str) -> dict[str, str]:
    """Each flagged operation's opaque Operation Shape key, derived by the C# host from Catalog descriptors."""
    operations = _manifest_entry(head, package_id)
    if any(not isinstance(item.get("shape"), str) or not item["shape"] for item in operations):
        _fail(f"test host flagged manifest omits an Operation Shape for {package_id}")
    return {item["name"]: item["shape"] for item in operations}


def _routing_catalog_bytes(head: HeadProcess) -> bytes | None:
    """Export the schema v3 routing catalog for the host's manifest assemblies when supported."""
    process, _ = _run_adapter(head, ["--routing-catalog"])
    if process.returncode != 0 or not process.stdout.strip():
        return None
    try:
        document = json.loads(process.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict) or document.get("schemaVersion") != 3:
        return None
    return process.stdout.encode("utf-8")


def run(host: Path, artifact: Path, package: tuple[str, str], vectors: list[Path], timeout: float = 15,
        assets_path: Path | None = None, *, evidence_dir: Path | None = None,
        expected_vector_hashes: dict[Path, str] | None = None) -> None:
    if evidence_dir is not None:
        evidence_dir.mkdir(parents=True, exist_ok=True)
        if any(evidence_dir.iterdir()):
            _fail("Standalone replay requires an empty evidence directory.")
    run_catalog(host, [(artifact, package, vectors)], timeout, assets_path, complete=False,
                evidence_dir=evidence_dir, expected_vector_hashes=expected_vector_hashes)


def run_catalog(host: Path, selections: list[tuple[Path, tuple[str, str], list[Path]]], timeout: float = 15,
                assets_path: Path | None = None, complete: bool = True, evidence_dir: Path | None = None,
                expected_modules: dict[str, str] | None = None,
                expected_vector_hashes: dict[Path, str] | None = None) -> dict:
    vectors = [source for _, _, sources in selections for source in sources]
    snapshots = None
    snapshot_option = {}
    if expected_vector_hashes is not None:
        snapshots = {}
        for source in vectors:
            data = source.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected_vector_hashes.get(source):
                _fail(f"{source}: retained vector bytes differ from the recorded verification hash before validation")
            snapshots[source] = data
        snapshot_option["snapshots"] = snapshots
    reports: list[str] = []
    for artifact, package, sources in selections:
        _verify_artifact_in_host(host, artifact, package, assets_path)
        findings = validate_vectors(sources, artifact, package, reports=reports, **snapshot_option)
        if findings:
            _fail("\n".join(findings))
    # A version difference is reported, never failed; the vector still runs.
    for report in reports:
        print(f"reported: {report}", file=sys.stderr)
    with tempfile.TemporaryDirectory(prefix="mcpcli-conformance-home-") as home:
        head = HeadProcess(host, home, timeout)
        malformed, diagnostic = _run_adapter(head, ["modules", "--bogus-secret"])
        try:
            malformed_document = json.loads(malformed.stdout)
        except json.JSONDecodeError as exc:
            _fail(f"test host malformed-command stdout is not JSON: {exc}")
        if malformed.returncode != 2 or diagnostic or malformed_document.get("error", {}).get("code") != "invalid_arguments":
            _fail(f"test host bypasses checked CLI parsing: exit {malformed.returncode}, "
                  f"stdout {malformed.stdout!r}, stderr {diagnostic!r}")
        with _probe_stderr(evidence_dir, "discovery.modules.CLI", "list_modules") as options:
            exit_code, modules = head.cli(["modules", "--strict"], **options)
        with _probe_stderr(evidence_dir, "discovery.modules.MCP", "list_modules") as options:
            mcp_error, mcp_modules = head.mcp("list_modules", {}, **options)
        _assert_discovery_parity(exit_code, mcp_error, modules, mcp_modules, "list_modules")
        catalog: dict[str, str] = {}
        for index, module in enumerate(modules["modules"]):
            name = module["name"]
            with _probe_stderr(evidence_dir, f"discovery.operations.{index}.CLI", f"list_operations {name}") as options:
                exit_code, listed = head.cli(["operations", name, "--strict"], **options)
            with _probe_stderr(evidence_dir, f"discovery.operations.{index}.MCP", f"list_operations {name}") as options:
                mcp_error, mcp_listed = head.mcp("list_operations", {"module": name}, **options)
            _assert_discovery_parity(exit_code, mcp_error, listed, mcp_listed, f"list_operations {name}")
            for operation in listed["operations"]:
                if operation["name"] in catalog:
                    _fail(f"duplicate operation in complete Catalog: {operation['name']}")
                catalog[operation["name"]] = operation["kind"]
        owned = {}
        package_modules = {}
        discovered_modules = {module["name"] for module in modules["modules"]}
        for artifact, package, sources in selections:
            operations = _manifest_operations(head, package[0])
            actual_modules = {name.split(".", 1)[0] for name in operations}
            if not actual_modules <= discovered_modules:
                _fail(f"{package[0]}: owning module is absent from the combined Catalog")
            if expected_modules is not None and actual_modules != {expected_modules[package[0]]}:
                _fail(f"{package[0]}: receipt module {expected_modules[package[0]]!r} differs from discovered module(s) {sorted(actual_modules)!r}")
            package_modules[package[0]] = sorted(actual_modules)
            for operation, kind in operations.items():
                if operation in owned or catalog.get(operation) != ("write" if kind == "command" else "read"):
                    _fail(f"flagged package {package[0]} operation {operation} differs from built combined Catalog")
                owned[operation] = kind
            findings = validate_vectors(sources, artifact, package, _manifest_shapes(head, package[0]), **snapshot_option)
            if findings:
                _fail("\n".join(findings))
        if complete and set(owned) != set(catalog):
            _fail(f"complete production Catalog contains uncovered operations: {sorted(set(catalog) - set(owned))}")
        _preflight_vectors(head, vectors, catalog, evidence_dir / "preflight.json" if evidence_dir is not None else None,
                           **snapshot_option)
        if snapshots is not None:
            for source, data in snapshots.items():
                if source.read_bytes() != data:
                    _fail(f"{source}: retained vector bytes differ from the recorded verification hash at replay")
        seen_messages: set[str] = set()
        message_lock = Lock()

        def check_message(request: dict, step: dict, location: str) -> None:
            with message_lock:
                _assert_fresh_message(request, step, seen_messages, location)

        def replay_vector(source: Path) -> str:
            vector = _load_json(source) if snapshots is None else _load_json(source, data=snapshots[source])
            operation = vector["operation"]
            if owned[operation] != vector["kind"]:
                _fail(f"{source}:/kind: differs from owning flagged package kind {owned[operation]}")
            with _probe_stderr(evidence_dir, f"{operation}.CLI.describe", "describe_operation") as options:
                exit_code, described = head.cli(["describe", operation, "--strict"], **options)
            with _probe_stderr(evidence_dir, f"{operation}.MCP.describe", "describe_operation") as options:
                mcp_error, mcp_described = head.mcp("describe_operation", {"operation": operation}, **options)
            _assert_discovery_parity(
                exit_code, mcp_error, described, mcp_described, f"{source}: describe_operation")
            steps = vector["prerequisites"] + [vector["invocation"]] + vector["postconditions"]
            observations: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
            for label in ("CLI", "MCP"):
                with ReplayGateway(steps) as gateway:
                    documents = []
                    diagnostics = [] if evidence_dir is not None else None
                    mcp_sessions: dict[tuple[str | None, str | None], Any] = {}
                    use_session = label == "MCP" and diagnostics is None and type(head) is HeadProcess
                    try:
                        with ExitStack() as mcp_stack:
                            for index, step in enumerate(steps):
                                mcp_caller = None
                                if use_session:
                                    env_obj = step["envelope"]
                                    session_key = (env_obj["tenant"], env_obj.get("actor"))
                                    if session_key not in mcp_sessions:
                                        mcp_sessions[session_key] = mcp_stack.enter_context(
                                            head._mcp_session(gateway.url, *session_key))
                                    mcp_caller = mcp_sessions[session_key]
                                step_kwargs: dict[str, Any] = {'evidence': documents, 'diagnostics': diagnostics}
                                if mcp_caller is not None:
                                    step_kwargs['mcp_caller'] = mcp_caller
                                _run_step(head, step, gateway.url, label, **step_kwargs)
                                if len(gateway.captured) != index + 1:
                                    _fail(f"{source}:{label}/steps/{index}: expected exactly one Gateway request")
                                check_message(gateway.captured[index], step, f"{source}:{label}/steps/{index}")
                            gateway.assert_consumed(f"{source}:{label}")
                    finally:
                        if evidence_dir is not None:
                            evidence_dir.mkdir(parents=True, exist_ok=True)
                            (evidence_dir / f"{operation}.{label}.json").write_text(_encode_json(
                                {"source": str(source), "documents": documents, "requests": gateway.captured,
                                 "stderr": diagnostics}, indent=2) + "\n")
                    observations[label] = (documents, gateway.captured)
            cli_docs, cli_requests = observations["CLI"]
            mcp_docs, mcp_requests = observations["MCP"]
            for index, step in enumerate(steps):
                for label, document, captured in (("CLI", cli_docs[index], cli_requests[index]),
                                                  ("MCP", mcp_docs[index], mcp_requests[index])):
                    _assert_result_request_binding(document, captured["body"], step, f"{source}:{label}/steps/{index}")
                cli_doc = _mask_result(cli_docs[index], step, f"{source}:CLI/steps/{index}")
                mcp_doc = _mask_result(mcp_docs[index], step, f"{source}:MCP/steps/{index}")
                _assert_document_parity(cli_doc, mcp_doc, f"{source}:/steps/{index}")
                expected = step["expectedGateway"]
                requests = []
                for label, captured in (("CLI", cli_requests[index]), ("MCP", mcp_requests[index])):
                    request = copy.deepcopy(captured)
                    request["body"] = _mask(request["body"], step, f"{source}:{label}/steps/{index}/gateway/body")
                    _expect_fields(request, {"method": expected["method"], "path": expected["path"],
                                             "body": expected["body"]}, f"{source}:{label}/steps/{index}/gateway")
                    if "idempotencyKey" not in step["envelope"] and "idempotencyKey" in request["body"]:
                        _fail(f"{source}:{label}/steps/{index}: unsupplied idempotency key appeared")
                    requests.append(request)
                _assert_request_parity(requests[0], requests[1], f"{source}:/steps/{index}")
            # Malformed Payload is a generic validation error and must never reach the Gateway.
            invalid = copy.deepcopy(vector["invocation"])
            cli_args, tool, mcp_args = _call_args(invalid, "{invalid")
            envelope = invalid["envelope"]
            with ReplayGateway([]) as gateway:
                with _probe_stderr(evidence_dir, f"{operation}.CLI.malformed-payload", "malformed Payload") as options:
                    cli_exit, cli_error = head.cli(cli_args, gateway.url, envelope["tenant"], envelope.get("actor"), **options)
                with _probe_stderr(evidence_dir, f"{operation}.MCP.malformed-payload", "malformed Payload") as options:
                    mcp_error, mcp_document = head.mcp(tool, mcp_args, gateway.url,
                                                       envelope["tenant"], envelope.get("actor"), **options)
                gateway.assert_consumed(f"{source}:malformed-Payload")
            expected_validation = {"error": {"code": "validation_failed", "operation": invalid["operation"], "violations": [
                {"path": "/", "message": "The payload must be valid JSON without duplicate properties."}]}}
            for label, document in (("CLI", cli_error), ("MCP", mcp_document)):
                if not _json_equal(document, expected_validation):
                    _fail(f"{source}:{label}: required malformed-Payload error document differs: {_canonical(document)}")
            _assert_error_parity(cli_error, mcp_document, f"{source}: malformed-Payload")
            if cli_exit != 2 or not mcp_error or cli_error.get("error", {}).get("code") != "validation_failed":
                _fail(f"{source}: malformed-Payload CLI/MCP error parity failed: {cli_error!r}, {mcp_document!r}")
            # Exercise the Gateway error mapping with a separate reset script for each Head.
            failure = copy.deepcopy(vector["invocation"])
            failure["scriptedResponse"] = {
                "statusCode": 503,
                "body": {"title": "Service Unavailable", "status": 503, "detail": "scripted Gateway failure"},
                "echoRequestFields": [],
            }
            failed: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
            for label in ("CLI", "MCP"):
                with ReplayGateway([failure]) as gateway:
                    documents = []
                    diagnostics = [] if evidence_dir is not None else None
                    try:
                        document, _ = _run_step(head, failure, gateway.url, label, verify_assertions=False,
                                                evidence=documents, diagnostics=diagnostics)
                        gateway.assert_consumed(f"{source}:{label}/gateway-error")
                        check_message(gateway.captured[0], failure, f"{source}:{label}/gateway-error")
                        failed[label] = (document, gateway.captured[0])
                    finally:
                        if evidence_dir is not None:
                            (evidence_dir / f"{operation}.{label}.gateway-error.json").write_text(_encode_json(
                                {"source": str(source), "documents": documents, "requests": gateway.captured,
                                 "stderr": diagnostics}, indent=2) + "\n")
            cli_error_document, cli_error_request = failed["CLI"]
            mcp_error_document, mcp_error_request = failed["MCP"]
            _assert_error_parity(cli_error_document, mcp_error_document, f"{source}: Gateway error")
            if cli_error_document.get("error", {}).get("code") != "gateway_error" \
                    or cli_error_document["error"].get("status") != 503:
                _fail(f"{source}: Gateway error document lost code or status: {cli_error_document!r}")
            expected = failure["expectedGateway"]
            normalized_error_requests = []
            for label, request in (("CLI", cli_error_request), ("MCP", mcp_error_request)):
                normalized = copy.deepcopy(request)
                normalized["body"] = _mask(normalized["body"], failure, f"{source}:{label}/gateway-error/body")
                _expect_fields(normalized, {"method": expected["method"], "path": expected["path"],
                                            "body": expected["body"]}, f"{source}:{label}/gateway-error")
                normalized_error_requests.append(normalized)
            _assert_request_parity(
                normalized_error_requests[0], normalized_error_requests[1], f"{source}: Gateway error")
            return f"PASS {operation}: discovery, {len(steps)} reset Gateway step(s), documents, requests, validation/Gateway error parity"

        # Preflight has fixed the profile. Export the host's schema v3 routing catalog for ReplayGateway GETs.
        # Finish the active batch before releasing the profile or reporting a failure.
        previous_catalog = _REPLAY_GATEWAY_CLASS.default_catalog_bytes
        catalog_bytes = _routing_catalog_bytes(head)
        if catalog_bytes is not None:
            _REPLAY_GATEWAY_CLASS.default_catalog_bytes = catalog_bytes
        try:
            _replay_all(vectors, replay_vector)
        finally:
            _REPLAY_GATEWAY_CLASS.default_catalog_bytes = previous_catalog
        return {"modules": sorted(discovered_modules), "packageModules": package_modules, "reported": reports}



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=Path, required=True, help="built test-only ConformanceHost DLL")
    parser.add_argument("--artifact", type=Path, required=True, help="immutable Contracts .nupkg used by the host")
    parser.add_argument("--assets", type=Path, help="host restore assets; defaults to obj/project.assets.json under the host project")
    parser.add_argument("--expected-package-id", required=True)
    parser.add_argument("--expected-package-version", required=True)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--evidence-dir", type=Path, help="directory for per-head replay observations")
    parser.add_argument("--expected-vector-sha256", action="append", metavar="DIGEST",
                        help="bind a vector to its lowercase SHA-256 digest; repeat in vector order")
    parser.add_argument("vectors", nargs="+", type=Path)
    args = parser.parse_args(argv)
    expected_vector_hashes = None
    if args.expected_vector_sha256 is not None:
        if (len(args.expected_vector_sha256) != len(args.vectors)
                or len(set(args.vectors)) != len(args.vectors)
                or any(re.fullmatch(r"[0-9a-f]{64}", digest) is None for digest in args.expected_vector_sha256)):
            parser.error("--expected-vector-sha256 requires one lowercase SHA-256 digest per distinct vector path")
        expected_vector_hashes = dict(zip(args.vectors, args.expected_vector_sha256, strict=True))
    try:
        run(args.host.resolve(), args.artifact.resolve(),
            (args.expected_package_id, args.expected_package_version), args.vectors, args.timeout, args.assets,
            evidence_dir=args.evidence_dir, expected_vector_hashes=expected_vector_hashes)
    except (VectorError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
