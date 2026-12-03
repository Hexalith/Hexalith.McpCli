"""Exercise private token input against a real Linux terminal and the built CLI."""

import errno
import fcntl
import json
import os
import pty
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


PROMPT = b"Token: "
TIMEOUT = 10
INVALID_TOKEN = "Token input must contain one nonempty line of visible ASCII characters."


def result(document):
    return (json.dumps(document, indent=2) + "\n").encode()


def failure(message):
    return result({"error": {"code": "configuration_invalid", "message": message}})


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def read_prompt(stream):
    deadline = time.monotonic() + TIMEOUT
    prefix = bytearray()
    while len(prefix) < len(PROMPT):
        remaining = max(0, deadline - time.monotonic())
        check(select.select([stream], [], [], remaining)[0], "Timed out waiting for the token prompt")
        chunk = os.read(stream.fileno(), len(PROMPT) - len(prefix))
        check(chunk, "CLI closed stderr before writing the token prompt")
        prefix.extend(chunk)
    check(prefix == PROMPT, "Unexpected stderr before token entry")
    return bytes(prefix)


def run_terminal(command, env, keys=None, *, disconnect=False, close_stderr=False,
                 stderr=subprocess.PIPE):
    master, terminal = pty.openpty()
    try:
        if close_stderr:
            command = ["sh", "-c", 'exec 2>&-; exec "$@"', "mcpcli-terminal", *command]
        with subprocess.Popen(command, env=env, stdin=terminal, stdout=subprocess.PIPE,
                              stderr=stderr) as process:
            prefix = b""
            try:
                if keys is not None or disconnect:
                    prefix = read_prompt(process.stderr)
                if disconnect:
                    os.close(master)
                    master = None
                elif keys is not None:
                    os.write(master, keys)
                output, error = process.communicate(timeout=TIMEOUT)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()

        # DOTNET may send keypad-mode sequences to the terminal even with stderr redirected.
        transcript = bytearray()
        while master is not None and select.select([master], [], [], 0)[0]:
            try:
                chunk = os.read(master, 4096)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
            if not chunk:
                break
            transcript.extend(chunk)
        check(not transcript.replace(b"\x1b[?1h\x1b=", b"").replace(b"\x1b[?1l\x1b>", b""),
              "Unexpected output in the pseudoterminal transcript")
        return process.returncode, output, prefix + (error or b"")
    finally:
        os.close(terminal)
        if master is not None:
            os.close(master)


def run_with_unavailable_stderr_pipe(command, env, *, full):
    read_end, write_end = os.pipe()
    with os.fdopen(read_end, "rb") as reader, os.fdopen(write_end, "wb") as writer:
        if full:
            filler = b"." * fcntl.fcntl(write_end, fcntl.F_GETPIPE_SZ)
            os.set_blocking(write_end, False)
            check(os.write(write_end, filler) == len(filler), "Could not fill the standard error pipe")
            os.set_blocking(write_end, True)
        else:
            reader.close()

        outcome = run_terminal(command, env, stderr=writer)
        writer.close()
        if full:
            check(reader.read() == filler, "The CLI wrote to the unavailable standard error pipe")
        return outcome


def verify(tool, home):
    env = {name: value for name, value in os.environ.items() if not name.startswith("EVENTSTORE_")}
    env.update(MCPCLI_HOME=str(home), TERM="dumb")
    xterm_env = env | {"TERM": "xterm-256color"}
    profile = home / ".eventstore" / "mcpcli.json"
    command = [os.environ.get("DOTNET_HOST_PATH") or "dotnet", str(tool), "config", "profile"]
    add = [*command, "add", "dev", "--gateway", "http://127.0.0.1:18170/",
           "--issuer", "http://127.0.0.1:18080/realms/hexalith",
           "--audience", "hexalith-eventstore",
           "--token-source", "loopback-token", "--token-input"]
    rotate = [*command, "rotate-token", "dev", "--token-input"]
    success = (0, result({"name": "dev", "activeProfile": None}), PROMPT + b"\n")
    unavailable_stderr = (2, failure("The token prompt could not use the terminal or standard error."), b"")

    check(run_terminal([*add, "prompt"], env, close_stderr=True) == unavailable_stderr,
          "Unexpected result when adding a profile without standard error")
    check(not profile.exists(), "A prompt with closed standard error created a profile")
    check(run_terminal([*add, "prompt"], env, b"synthetic-x\x7fcredential\r") == success,
          "Unexpected result from adding a profile at the prompt")
    check(json.loads(profile.read_bytes())["profiles"]["dev"]["token"] == "synthetic-credential",
          "Add did not save the edited token")
    modified_keys = b"\x1b[1;2D\x1b[Z"  # Shift+Left and Shift+Tab in xterm.
    check(run_terminal([*rotate, "prompt"], xterm_env,
                       b"synthetic-x\x08" + modified_keys + b"rotation\r") == success,
          "Unexpected result from rotating a token at the prompt")
    check(json.loads(profile.read_bytes())["profiles"]["dev"]["token"] == "synthetic-rotation",
          "Rotation did not save the edited token")
    original = profile.read_bytes(), profile.stat().st_mode

    def check_profile():
        check((profile.read_bytes(), profile.stat().st_mode) == original,
              "Rejected input changed the profile contents or file mode")

    for verb, keys in ((add, (b"\x03",)), (rotate, (b"\x03", b"\x04", b"\x1b"))):
        for key in keys:
            check(run_terminal([*verb, "prompt"], env, b"synthetic-unused" + key) == (
                2, failure("Token input was cancelled."), PROMPT + b"\n"),
                f"Unexpected result from {verb[4]} with prompt cancel key {key.hex()}")
            check_profile()

    for key in (b"\x00", b"\t"):
        check(run_terminal([*rotate, "prompt"], xterm_env, b"synthetic" + key + b"token\r") == (
            2, failure(INVALID_TOKEN), PROMPT + b"\n"), f"The prompt did not reject input {key.hex()}")
        check_profile()

    for verb in (add, rotate):
        check(run_terminal([*verb, "prompt"], env, close_stderr=True) == unavailable_stderr,
              f"Unexpected result from {verb[4]} without standard error")
        check_profile()
        for full in (False, True):
            check(run_with_unavailable_stderr_pipe([*verb, "prompt"], env, full=full) == unavailable_stderr,
                  f"Unexpected result from {verb[4]} with a {'full' if full else 'disconnected'} stderr pipe")
            check_profile()
        check(run_terminal([*verb, "prompt"], env, disconnect=True) == (
            2, failure("The token prompt could not use the terminal or standard error."), PROMPT + b"\n"),
            f"Unexpected result from {verb[4]} after terminal disconnect")
        check_profile()
        check(run_terminal([*verb, "stdin"], env) == (
            2, failure("Stdin token input requires redirected standard input."), b""),
            f"Unexpected result from {verb[4]} with terminal stdin")
        check_profile()

    discover = [*command[:2], "modules", "--gateway", "http://127.0.0.1:18170/",
                "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                "--audience", "hexalith-eventstore", "--token-source", "bearer-stdin"]
    exit_code, output, error = run_terminal(discover, env)
    check((exit_code, output) == (2, result({"error": {
        "code": "unauthorized",
        "message": "Token source bearer-stdin requires redirected standard input.",
    }})), "Discovery with unredirected bearer-stdin did not fail closed")
    check(PROMPT not in error and b"Sending HTTP request" not in error,
          "Discovery prompted or sent an HTTP request with unredirected bearer-stdin")
    check_profile()

    with subprocess.Popen([*rotate, "stdin"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as process:
        try:
            process.stdin.write(b"synthetic\x00token")
            process.stdin.flush()
            # Wait before closing the pipe to prove the known-invalid token is rejected promptly.
            check(process.wait(timeout=TIMEOUT) == 2, "Invalid redirected input did not exit with code 2")
            check(process.communicate() == (failure(INVALID_TOKEN), b""),
                  "Unexpected output for invalid redirected input")
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    check_profile()


def verify_redirected_descriptors(tool, home):
    token = b"synthetic-inherited-stdin-credential"
    catalog = json.dumps({"schemaVersion": 3, "generation": 1, "rootDigest": "0" * 64, "operations": []}).encode()
    admitted = []

    class Gateway(BaseHTTPRequestHandler):
        def do_GET(self):
            allowed = (self.path == "/api/v1/routing/catalog"
                       and self.headers.get("Authorization") == "Bearer " + token.decode())
            admitted.append(allowed)
            self.send_response(200 if allowed else 403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(catalog)))
            self.end_headers()
            self.wfile.write(catalog)

        def log_message(self, _format, *args):
            pass

    env = {name: value for name, value in os.environ.items() if not name.startswith("EVENTSTORE_")}
    env["MCPCLI_HOME"] = str(home)
    with HTTPServer(("127.0.0.1", 0), Gateway) as gateway:
        worker = threading.Thread(target=gateway.serve_forever)
        worker.start()
        try:
            url = f"http://127.0.0.1:{gateway.server_port}/"
            command = [os.environ.get("DOTNET_HOST_PATH") or "dotnet", str(tool), "modules", "--gateway", url,
                       "--issuer", url + "realms/synthetic", "--audience", "hexalith-eventstore",
                       "--token-source", "bearer-stdin"]

            def invoke(stdin, timeout, *, expect_no_request=False):
                flags = fcntl.fcntl(stdin, fcntl.F_GETFL)
                with subprocess.Popen(command, env=env, stdin=stdin, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) as process:
                    try:
                        stdout, stderr = process.communicate(timeout=timeout)
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.communicate()
                    check(token not in stdout and token not in stderr, "Discovery exposed the inherited credential")
                    check(fcntl.fcntl(stdin, fcntl.F_GETFL) == flags, "Discovery changed inherited descriptor flags")
                    if expect_no_request:
                        check(b"Sending HTTP request" not in stderr, "Discovery logged an HTTP request while waiting for EOF")
                    try:
                        return process.returncode, json.loads(stdout)
                    except (json.JSONDecodeError, UnicodeDecodeError) as error:
                        raise AssertionError(
                            f"Discovery did not return JSON (returncode={process.returncode}, stderr={stderr!r})"
                        ) from error

            fifo = home / "redirected-stdin"
            os.mkfifo(fifo, 0o600)
            read_fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
            try:
                write_fd = os.open(fifo, os.O_WRONLY)
                try:
                    os.set_blocking(read_fd, True)
                    fifo.chmod(0)
                    # Inherit the already-open descriptor. Reopening its path now fails for the owner.
                    check(os.write(write_fd, token + b"\n") == len(token) + 1, "Could not write FIFO token")
                finally:
                    os.close(write_fd)
                check(invoke(read_fd, TIMEOUT) == (0, {"modules": []}), "Discovery refused the inherited read-only FIFO")
                check(admitted == [True], "The FIFO did not produce exactly one authenticated request")
            finally:
                os.close(read_fd)

            child, peer = socket.socketpair()
            with child, peer:
                peer.sendall(token + b"\n")
                peer.shutdown(socket.SHUT_WR)
                check(invoke(child.fileno(), TIMEOUT) == (0, {"modules": []}), "Discovery refused stream socket EOF")
                check(admitted == [True, True], "Socket EOF did not produce exactly one authenticated request")

            child, peer = socket.socketpair()
            with child, peer:
                peer.sendall(token + b"\n")
                # Keep the sending side open through child exit to prove EOF is required.
                check(invoke(child.fileno(), 42, expect_no_request=True) == (2, {"error": {
                    "code": "gateway_unavailable",
                    "message": "The gateway routing catalog metadata endpoint could not be reached.",
                }}), "Discovery did not honor the request deadline while waiting for socket EOF")
                check(admitted == [True, True], "Discovery dispatched a request before socket EOF")
        finally:
            gateway.shutdown()
            worker.join()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mcpcli-terminal-") as home:
        tool = Path(sys.argv[1]).resolve(strict=True)
        if sys.argv[2:] == ["--redirected-descriptors"]:
            verify_redirected_descriptors(tool, Path(home))
        elif not sys.argv[2:]:
            verify(tool, Path(home))
        else:
            raise SystemExit("Unrecognized arguments. Expected only --redirected-descriptors or no extra arguments.")
    print("Private token terminal and stdin checks passed.")
