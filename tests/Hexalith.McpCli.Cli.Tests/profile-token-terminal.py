"""Exercise private token input against a real Linux terminal and the built CLI."""

import errno
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
from pathlib import Path


PROMPT = b"Token: "
TIMEOUT = 10
INVALID_TOKEN = "Token input must contain one nonempty line of visible ASCII characters."


def result(document):
    return (json.dumps(document, indent=2) + "\n").encode()


def failure(message):
    return result({"error": {"code": "configuration_invalid", "message": message}})


def run_terminal(command, env, keys=None):
    master, terminal = pty.openpty()
    try:
        with subprocess.Popen(command, env=env, stdin=terminal, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            prefix = b""
            try:
                if keys is not None:
                    assert select.select([process.stderr], [], [], TIMEOUT)[0], "Missing token prompt"
                    prefix = os.read(process.stderr.fileno(), len(PROMPT))
                    assert prefix == PROMPT, prefix
                    os.write(master, keys)
                output, error = process.communicate(timeout=TIMEOUT)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()

        # DOTNET may send keypad-mode sequences to the terminal even with stderr redirected.
        transcript = bytearray()
        while select.select([master], [], [], 0)[0]:
            try:
                chunk = os.read(master, 4096)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
            if not chunk:
                break
            transcript.extend(chunk)
        assert transcript.replace(b"\x1b[?1h\x1b=", b"").replace(b"\x1b[?1l\x1b>", b"") == b"", transcript
        return process.returncode, output, prefix + error
    finally:
        os.close(terminal)
        os.close(master)


def verify(tool, home):
    env = {name: value for name, value in os.environ.items() if not name.startswith("EVENTSTORE_")}
    env.update(MCPCLI_HOME=str(home), TERM="dumb")
    profile = home / ".eventstore" / "mcpcli.json"
    command = ["dotnet", str(tool), "config", "profile"]
    add = [*command, "add", "dev", "--url", "https://gateway.example/", "--token-input"]
    rotate = [*command, "rotate-token", "dev", "--token-input"]
    success = (0, result({"name": "dev", "activeProfile": None}), PROMPT + b"\n")

    assert run_terminal([*add, "prompt"], env, b"synthetic-x\x7fcredential\r") == success
    assert json.loads(profile.read_bytes())["profiles"]["dev"]["token"] == "synthetic-credential"
    assert run_terminal([*rotate, "prompt"], env, b"synthetic-x\x08rotation\r") == success
    assert json.loads(profile.read_bytes())["profiles"]["dev"]["token"] == "synthetic-rotation"
    original = profile.read_bytes(), profile.stat().st_mode

    for key in (b"\x03", b"\x04", b"\x1b"):
        assert run_terminal([*rotate, "prompt"], env, b"synthetic-unused" + key) == (
            2, failure("Token input was cancelled."), PROMPT + b"\n")
        assert (profile.read_bytes(), profile.stat().st_mode) == original
    assert run_terminal([*rotate, "prompt"], env, b"synthetic\x00token\r") == (
        2, failure(INVALID_TOKEN), PROMPT + b"\n")
    assert (profile.read_bytes(), profile.stat().st_mode) == original

    for verb in (add, rotate):
        assert run_terminal([*verb, "stdin"], env) == (
            2, failure("Stdin token input requires redirected standard input."), b"")
        assert (profile.read_bytes(), profile.stat().st_mode) == original

    with subprocess.Popen([*rotate, "stdin"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as process:
        try:
            process.stdin.write(b"synthetic\x00token")
            process.stdin.flush()
            # Wait before closing the pipe to prove the known-invalid token is rejected promptly.
            assert process.wait(timeout=TIMEOUT) == 2
            assert process.communicate() == (failure(INVALID_TOKEN), b"")
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    assert (profile.read_bytes(), profile.stat().st_mode) == original


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mcpcli-terminal-") as home:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(home))
    print("Private token terminal and stdin checks passed.")
