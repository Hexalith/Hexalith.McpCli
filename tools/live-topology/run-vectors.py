#!/usr/bin/env python3
"""Preflight full enrollment, then run each vector in a fresh isolated MTP process."""
from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import tempfile
from threading import Event, Lock
import time
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

from live_plans import preflight, require_phases, selection_binding
from evidence_redaction import ShortEvidenceCredentialError, require_evidence_credentials, sanitized
from retained_output import OUTPUT_LIMIT, read_capped
from validate import VectorError, _load_json

ROOT = Path(__file__).resolve().parents[2]
STOP_GROUP_GRACE_SECONDS = 17
KILL_GROUP_GRACE_SECONDS = 4


class ProcessGroupTeardownError(RuntimeError):
    """Raised when stopping a child's owned process group fails or times out."""

    def __init__(self, message: str, *, exit_code: int | None = None) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def path_argument(value: str) -> Path:
    """Convert a path option without passing the Path class itself to argparse."""
    return Path(value)


def expected_operations() -> list[str]:
    """Independently require every approved vector that has a companion plan, never a returned subset."""
    plans = ROOT / 'tools/live-topology/plans-current'
    operations = [operation for operation in (_load_json(path)['operation'] for path in
                  (ROOT / 'tools/conformance-vectors/v1/current/modules').rglob('*.vector.json'))
                  if (plans / (operation + '.json')).is_file()]
    if not operations or len(operations) != len(set(operations)):
        raise VectorError('Approved live vector coverage is empty or duplicated.')
    return sorted(operations)


def require_coverage(selections: list[dict], expected: list[str]) -> None:
    """Catch omitted or duplicate execution selections independently of preflight."""
    actual = [item['operation'] for item in selections]
    if sorted(actual) != sorted(expected):
        raise VectorError('Preflight execution selections differ from complete approved live vector coverage.')


def _read_regular_capped(path: Path, limit: int | None = None, *, label: str | None = None) -> bytes:
    max_bytes = OUTPUT_LIMIT if limit is None else limit
    name = path.name if label is None else label

    def open_regular(name_arg, flags):
        return os.open(name_arg, flags | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))

    with open(path, 'rb', opener=open_regular) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f'{name} must be a regular file.')
        content, size = read_capped(stream, max_bytes)
        if content is None:
            raise ValueError(f'{name} exceeded {max_bytes} bytes ({size} bytes observed)')
        return content


def require_case(path: Path, operation: str) -> None:
    """A zero exit is insufficient: require exactly one passing, unskipped selected row."""
    try:
        root = ET.fromstring(_read_regular_capped(path))
    except (OSError, ET.ParseError, LookupError, ValueError) as error:
        raise VectorError(f'{operation}: malformed or unreadable tests.xml: {error}') from error
    assemblies = root.findall('assembly')
    tests = root.findall('.//test')
    if len(assemblies) != 1 or len(tests) != 1:
        raise VectorError(f'{operation}: expected exactly one selected MTP case, found {len(tests)}')
    assembly, test = assemblies[0], tests[0]
    if any(assembly.get(key) != expected for key, expected in
           [('total', '1'), ('passed', '1'), ('failed', '0'), ('skipped', '0'), ('errors', '0')]):
        raise VectorError(f'{operation}: selected case failed, skipped or had runner errors: {assembly.attrib}')
    traits = {(item.get('name'), item.get('value')) for item in test.findall('./traits/trait')}
    if test.get('result') != 'Pass' or test.get('method') != 'ApprovedVectorHasPersistentSemantics' \
            or ('Operation', operation) not in traits:
        raise VectorError(f'{operation}: result does not identify the selected passing vector')


def verified_backup_reference(backup: dict, run_directory: Path) -> str:
    """Bind acceptance to the owned genesis RDB bytes, not just matching receipt fields."""
    try:
        path = Path(backup['backupFile']).resolve()
        if path.parent != run_directory.resolve():
            raise VectorError('Private genesis backup is outside its isolated run directory.')
        content = path.read_bytes()
    except (KeyError, OSError, TypeError) as error:
        raise VectorError(f'Private genesis backup cannot be read: {error}') from error
    actual = hashlib.sha256(content).hexdigest()
    if backup.get('databaseSize') != 0 or backup.get('createdBeforeApplications') is not True \
            or not content.startswith(b'REDIS') or backup.get('sha256') != actual:
        raise VectorError('Private genesis backup bytes or pre-application evidence do not match its receipt.')
    return f'sha256:{actual};file:{path}'


def default_workers() -> int:
    if sys.platform != 'linux':
        return 1
    cpu_count = getattr(os, 'process_cpu_count', os.cpu_count)()
    if hasattr(os, 'sched_getaffinity'):
        affinity = len(os.sched_getaffinity(0))
        cpu_count = min(cpu_count, affinity) if cpu_count is not None else affinity
    return 2 if (cpu_count or 1) >= 4 else 1


def group_has_live_members(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    if sys.platform != 'linux':
        return True
    # A launcher may exit before its supervisor. Also, killpg(0) reports
    # unreaped zombies, which cannot run or retain application resources.
    for process in Path('/proc').iterdir():
        if not process.name.isdecimal():
            continue
        try:
            _, status = (process / 'stat').read_bytes().rsplit(b') ', 1)
            fields = status.split()
            member_group = int(fields[2])
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (PermissionError, ValueError, IndexError):
            # An unrelated restricted entry must not abort shutdown. If the
            # kernel still reports an owned member, conservatively keep waiting.
            try:
                if os.getpgid(int(process.name)) == group:
                    return True
            except (ProcessLookupError, PermissionError):
                pass
            continue
        if member_group == group and fields[0] not in (b'Z', b'X'):
            return True
    return False


def stop_child_group(child: subprocess.Popen) -> None:
    def wait_for_group(deadline: float) -> bool:
        while True:
            child.poll()
            if not group_has_live_members(child.pid):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(.05)

    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    else:
        if not wait_for_group(time.monotonic() + STOP_GROUP_GRACE_SECONDS):
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if not wait_for_group(time.monotonic() + KILL_GROUP_GRACE_SECONDS):
                raise subprocess.TimeoutExpired(child.args, KILL_GROUP_GRACE_SECONDS)
    child.wait(timeout=KILL_GROUP_GRACE_SECONDS)


def bounded_child(command: list[str], environment: dict, output: Path, timeout: float, *, cancel: Event | None = None) -> int | None:
    with (output / 'child.stdout.txt').open('w') as stdout, (output / 'child.stderr.txt').open('w') as stderr:
        if cancel is not None and cancel.is_set():
            return None
        child = subprocess.Popen(command, cwd=ROOT, env=environment, stdout=stdout, stderr=stderr, start_new_session=True)
        deadline = time.monotonic() + timeout
        code: int | None = None
        non_exception = False
        try:
            while True:
                if (code := child.poll()) is not None:
                    break
                if cancel is not None and cancel.is_set():
                    code = 143
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    code = 124
                    break
                try:
                    code = child.wait(timeout=min(remaining, .1) if cancel is not None else remaining)
                    break
                except subprocess.TimeoutExpired:
                    continue
        except BaseException as error:
            non_exception = not isinstance(error, Exception)
            raise
        finally:
            try:
                stop_child_group(child)
            except Exception as error:
                if not non_exception:
                    raise ProcessGroupTeardownError(
                        f'process-group teardown failed ({type(error).__name__}: {error})',
                        exit_code=code,
                    ) from error
        return code


def _is_process_status(value: object) -> bool:
    """Accept only genuine process return codes, including negated signal numbers."""
    return type(value) is int and -signal.NSIG < value <= 255


def _has_owned_shutdown_evidence(value: object) -> bool:
    return (isinstance(value, dict) and set(value) == {'sentry', 'redis', 'placement', 'scheduler'}
            and all(_is_process_status(status) for status in value.values()))


def _read_unique_receipt(path: Path, *, kind: str) -> object:
    """Read bounded JSON receipt bytes without allowing ambiguous member values."""
    def unique_members(entries):
        value = {}
        for key, item in entries:
            if key in value:
                raise ValueError(f'Duplicate member in {kind} receipt.')
            value[key] = item
        return value

    return json.loads(_read_regular_capped(path).decode('utf-8'), object_pairs_hook=unique_members)


def _has_wrapper_failure(owned: dict) -> bool:
    # The wrapper omits both fields when preparation and cleanup succeed.
    return 'error' in owned or 'cleanupErrors' in owned


def classify_immediate_fail_fast(output: Path, exit_code: int | None) -> str | None:
    """Return an immediate fail-fast reason for timeouts or wrapper/fixture init failures."""
    if exit_code == 124:
        return 'child process timed out (exit 124)'
    stdout_path = output / 'child.stdout.txt'
    try:
        stdout = _read_regular_capped(stdout_path, label='isolated child stdout')
    except OSError:
        return 'wrapper initialization failed: missing isolated child stdout'
    except ValueError as error:
        return f'wrapper initialization failed: {error}'
    lines = stdout.decode('utf-8', errors='replace').splitlines()
    runs = [Path(line.removeprefix('Isolated run: ')) for line in lines if line.startswith('Isolated run: ')]
    if len(runs) != 1:
        return 'wrapper initialization failed: missing isolated runtime receipt'
    try:
        owned = _read_unique_receipt(runs[0] / 'result.json', kind='ownership')
    except (OSError, ValueError, RecursionError):
        return 'wrapper initialization failed: missing or unreadable runtime receipt'
    if not isinstance(owned, dict):
        return 'wrapper initialization failed: invalid runtime receipt'
    command_status = owned.get('commandExitCode')
    if not _is_process_status(command_status):
        return 'wrapper initialization failed: invalid commandExitCode'
    if command_status == 124:
        return 'child process timed out (exit 124)'
    if owned.get('prerequisitesReady') is not True:
        return 'wrapper initialization failed: prerequisitesReady is not true'
    if _has_wrapper_failure(owned):
        return 'wrapper initialization failed: runtime receipt reported error'
    if exit_code not in (0, None) and command_status == 0:
        return 'wrapper initialization failed: nonzero wrapper exit contradicts commandExitCode=0'
    if not _has_owned_shutdown_evidence(owned.get('ownedInfrastructureStopped')):
        return 'wrapper initialization failed: incomplete ownedInfrastructureStopped'
    tests_xml = output / 'tests.xml'
    try:
        root = ET.fromstring(_read_regular_capped(tests_xml))
    except FileNotFoundError:
        return 'fixture initialization failed: missing tests.xml'
    except OSError as error:
        # A refused symlink or directory is invalid evidence, not a read fault.
        if error.errno in (errno.ELOOP, errno.EISDIR):
            return 'fixture initialization failed: malformed tests.xml'
        return 'fixture initialization failed: unreadable tests.xml'
    except (ET.ParseError, LookupError, ValueError):
        return 'fixture initialization failed: malformed tests.xml'
    assemblies = root.findall('assembly')
    if len(assemblies) != 1:
        return 'fixture initialization failed: malformed tests.xml'
    errors = assemblies[0].get('errors')
    if errors != '0':
        return f'fixture initialization failed: tests.xml reported errors={errors}'
    skipped = assemblies[0].get('skipped')
    if skipped != '0':
        return f'fixture initialization failed: tests.xml reported skipped={skipped}'
    for failure in root.findall('.//failure'):
        exception_type = failure.get('exception-type') or ''
        message = failure.findtext('message') or ''
        if exception_type == 'Xunit.Sdk.TestPipelineException' or 'threw in InitializeAsync' in message:
            return f'fixture initialization failed: {exception_type or "InitializeAsync"}'
    if not root.findall('.//test'):
        return 'fixture initialization failed: tests.xml recorded no executed test cases'
    return None


def run_vector(item: dict, outcome: dict, environment: dict, output: Path, timeout: float, cancel: Event) -> dict:
    operation = item['operation']
    outcome = outcome.copy()
    try:
        try:
            code = bounded_child(outcome['command'], environment, output, timeout, cancel=cancel)
        except ProcessGroupTeardownError as error:
            if error.exit_code is not None:
                outcome['exitCode'] = error.exit_code
            outcome['_immediateFailFast'] = f'{type(error).__name__}: {error}'
            raise
        except Exception as error:
            outcome['_immediateFailFast'] = f'isolated child failed: {type(error).__name__}: {error}'
            raise
        if code is None:
            return dict(outcome, result='skipped-fail-fast')
        outcome['exitCode'] = code
        if code != 0:
            raise VectorError(f'{operation}: isolated child exited {code}; see {output}')
        require_case(output / 'tests.xml', operation)
        try:
            live = json.loads(_read_regular_capped(output / 'live-result.json').decode('utf-8'))
        except (OSError, ValueError, RecursionError) as error:
            raise VectorError(f'{operation}: unreadable semantic receipt: {error}') from error
        if not isinstance(live, dict) or live.get('operation') != operation or live.get('result') != 'passed' \
                or live.get('binding') != selection_binding(item):
            raise VectorError(f'{operation}: missing, stale or unsuccessful semantic receipt')
        require_phases(item, live.get('phases', []))
        # Verify the wrapper's ownership receipt, including successful private infrastructure cleanup.
        try:
            stdout = _read_regular_capped(output / 'child.stdout.txt', label='isolated child stdout')
        except (OSError, ValueError) as error:
            raise VectorError(f'{operation}: {error}') from error
        lines = stdout.decode('utf-8', errors='replace').splitlines()
        runs = [Path(line.removeprefix('Isolated run: ')) for line in lines if line.startswith('Isolated run: ')]
        if len(runs) != 1:
            raise VectorError(f'{operation}: missing isolated runtime receipt')
        try:
            owned = _read_unique_receipt(runs[0] / 'result.json', kind='ownership')
        except (OSError, ValueError, RecursionError) as error:
            raise VectorError(f'{operation}: unreadable isolated runtime receipt: {error}') from error
        if (not isinstance(owned, dict) or not _is_process_status(owned.get('commandExitCode'))
                or owned['commandExitCode'] != 0 or owned.get('prerequisitesReady') is not True
                or not _has_owned_shutdown_evidence(owned.get('ownedInfrastructureStopped'))
                or _has_wrapper_failure(owned)):
            raise VectorError(f'{operation}: private runtime did not prove successful cleanup')
        try:
            bootstrap = _read_unique_receipt(output / 'writer-bootstrap.json', kind='writer bootstrap')
        except (OSError, ValueError, RecursionError) as error:
            raise VectorError(f'{operation}: unreadable writer bootstrap receipt: {error}') from error
        backup = owned.get('initialRedisBackup', {})
        reference = verified_backup_reference(backup, runs[0])
        if not isinstance(bootstrap, dict) or bootstrap.get('result') != 'passed' \
                or type(bootstrap.get('activationCount')) is not int or bootstrap['activationCount'] != 1 \
                or bootstrap.get('readinessObserved') is not True or bootstrap.get('backupReference') != reference \
                or not isinstance(source_commit := bootstrap.get('sourceCommit'), str) \
                or re.fullmatch(r'[0-9a-f]{40}', source_commit) is None:
            raise VectorError(f'{operation}: private writer bootstrap is missing or not bound to its genesis backup')
        outcome.update(result='passed', isolatedReceipt=str(runs[0] / 'result.json'))
    except Exception as error:
        outcome.update(result='failed', error=f'{type(error).__name__}: {error}')
    return outcome


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=path_argument, required=True)
    parser.add_argument('--host', type=path_argument, default=ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll')
    parser.add_argument('--tests', type=path_argument, default=ROOT / 'tests/Hexalith.McpCli.Integration.Tests/bin/Release/net11.0/Hexalith.McpCli.Integration.Tests.dll')
    parser.add_argument('--child-timeout', type=float, default=960)
    parser.add_argument('--max-workers', type=int, default=default_workers(),
                        help='Maximum concurrent isolated vectors (default: 2 on Linux with at least 4 CPUs, else 1).')
    parser.add_argument('--max-failures', type=int, default=2,
                        help='Abort remaining vectors after this many failures (0 disables threshold and '
                             'artifact-classified fail-fast for ordinary child failures; infrastructure '
                             'and teardown faults still abort immediately).')
    parser.add_argument('--operation', help='Diagnostic subset; never grants full live acceptance.')
    parser.add_argument('--preflight-only', action='store_true')
    args = parser.parse_args(argv)
    try:
        require_evidence_credentials()
    except ShortEvidenceCredentialError as error:
        print(sanitized(f'Live vector lane refused: {error}'), file=sys.stderr)
        return 1
    report = {'runId': uuid.uuid4().hex, 'result': 'pending', 'fullLiveAccepted': False,
              'skipped': 0, 'failFastTriggered': False, 'failFastReason': None, 'vectors': [], 'reported': []}
    receipt = args.output / 'live-lane.json'
    receipt_lock = Lock()
    receipt_ready = False
    accepting_receipt = None

    def save():
        nonlocal accepting_receipt
        with receipt_lock, tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=receipt.parent, delete=False) as stream:
            staged = Path(stream.name)
            try:
                contents = sanitized(json.dumps(report, indent=2)) + '\n'
                stream.write(contents)
                stream.close()
                if report['fullLiveAccepted']:
                    # Remember the exact staged acceptance even if interrupted at the rename.
                    accepting_receipt = staged.lstat(), contents.replace('\n', os.linesep).encode('utf-8')
                staged.replace(receipt)
            finally:
                staged.unlink(missing_ok=True)

    def revoke_acceptance() -> None:
        if accepting_receipt is None:
            return
        identity, contents = accepting_receipt
        with receipt_lock:
            try:
                current = receipt.lstat()
                if not os.path.samestat(identity, current) or current.st_size != len(contents) \
                        or _read_regular_capped(receipt, len(contents)) != contents:
                    return
                latest = receipt.lstat()
                if os.path.samestat(current, latest) and current.st_mtime_ns == latest.st_mtime_ns:
                    receipt.unlink()
            except FileNotFoundError:
                pass

    previous_handler = signal.getsignal(signal.SIGTERM)
    terminating = False
    sealing = True
    cancel = None

    def terminate(*_):
        nonlocal terminating
        if not terminating:
            terminating = True
            if cancel is None and not sealing:
                raise SystemExit(143)

    signal.signal(signal.SIGTERM, terminate)

    try:
        args.output = args.output.resolve()
        receipt = args.output / 'live-lane.json'
        args.output.mkdir(parents=True, exist_ok=True)
        # Invalidate any prior receipt while the signal handler is active.
        save()
        receipt_ready = True
        sealing = False
        if terminating:
            raise SystemExit(143)
        generation = args.output / report['runId']
        generation.mkdir()
        if not 1 <= args.child_timeout <= 960:
            raise VectorError('--child-timeout must be between 1 and 960 seconds.')
        if args.max_workers < 1:
            raise VectorError('--max-workers must be at least 1.')
        if args.max_failures < 0:
            raise VectorError('--max-failures must be 0 or greater.')
        if not args.preflight_only and not os.environ.get('MCPCLI_ISOLATED_RUNTIME_DIR', '').strip():
            raise VectorError('MCPCLI_ISOLATED_RUNTIME_DIR must name a prepared private runtime.')
        try:
            selections = preflight(args.host.resolve(), generation / 'preflight', reports=report['reported'])
        finally:
            # Reports never change the exit code or acceptance.
            for item in report['reported']:
                print(f'reported: {item}', file=sys.stderr)
        report['coverage'] = expected_operations()
        require_coverage(selections, report['coverage'])
        if args.operation is not None:
            selections = [item for item in selections if item['operation'] == args.operation]
            if len(selections) != 1:
                raise VectorError('Selector must name exactly one approved vector Operation.')
        report['vectors'] = [{'operation': item['operation'], 'result': 'not-run'} for item in selections]
        save()
        if args.preflight_only:
            report['result'] = 'preflight-only'
        else:
            pending = iter(zip(selections, report['vectors']))
            active = {}
            cancel = Event()
            running = None
            exhausted = False
            failed_count = 0
            worker_control = None
            host = str(args.host.resolve())
            tests = str(args.tests.resolve())
            base_environment = {key: value for key, value in os.environ.items()
                                if not key.startswith(('MCPCLI_LIVE_', 'EVENTSTORE_'))}

            def cancel_remaining(reason: str) -> None:
                cancel.set()
                if not report['failFastTriggered']:
                    report.update(failFastTriggered=True, failFastReason=reason)
                for outcome in report['vectors']:
                    if outcome['result'] == 'not-run':
                        outcome['result'] = 'skipped-fail-fast'

            def finish_worker(future, outcome: dict) -> tuple[BaseException | None, str | None]:
                if future.cancelled():
                    outcome['result'] = 'skipped-fail-fast'
                    return None, None
                try:
                    result = future.result()
                except BaseException as error:
                    outcome.update(result='failed', error=f'{type(error).__name__}: {error}')
                    if terminating or isinstance(error, SystemExit) and error.code == 143:
                        outcome['exitCode'] = 143
                    return error, None
                result = dict(result)
                immediate_infra = result.pop('_immediateFailFast', None)
                outcome.update(result)
                return None, immediate_infra

            def collect_completed() -> bool:
                nonlocal failed_count, worker_control
                completed = [(future, active.pop(future)) for future in list(active) if future.done()]
                control = None
                for future, (outcome, output) in completed:
                    abnormal, immediate_infra = finish_worker(future, outcome)
                    if abnormal is not None and not isinstance(abnormal, Exception) and control is None:
                        control = abnormal
                    if outcome['result'] != 'failed':
                        continue
                    failed_count += 1
                    if not cancel.is_set() and (active or any(
                            other['result'] == 'not-run' for other in report['vectors'])):
                        operation = outcome['operation']
                        if abnormal:
                            cancel_remaining(f"{operation}: worker failed: {outcome['error']}")
                            continue
                        if immediate_infra is not None:
                            cancel_remaining(f'{operation}: {immediate_infra}')
                            continue
                        if args.max_failures == 0:
                            continue
                        immediate = classify_immediate_fail_fast(output, outcome.get('exitCode'))
                        if immediate is not None:
                            cancel_remaining(f'{operation}: {immediate}')
                        elif failed_count >= args.max_failures:
                            cancel_remaining(f'reached --max-failures {args.max_failures} after {operation}')
                if completed:
                    save()
                if control is not None:
                    worker_control = control
                    raise control
                return bool(completed)

            try:
                running = ThreadPoolExecutor(max_workers=args.max_workers)
                while True:
                    if terminating:
                        raise SystemExit(143)
                    if collect_completed():
                        continue
                    if not exhausted and not cancel.is_set() and len(active) < args.max_workers:
                        task = next(pending, None)
                        if task is None:
                            exhausted = True
                            continue
                        item, outcome = task
                        operation = item['operation']
                        output = generation / operation
                        output.mkdir()
                        environment = dict(base_environment, MCPCLI_LIVE_OPERATION=operation, MCPCLI_LIVE_OUTPUT=str(output),
                                           MCPCLI_LIVE_HOST=host, MCPCLI_LIVE_BINDING=json.dumps(selection_binding(item)))
                        command = [sys.executable, str(ROOT / 'tools/live-topology/run-isolated.py'), '--', 'dotnet', tests,
                                   '-class', 'Hexalith.McpCli.Integration.Tests.LiveVectorTests', '-trait', 'Operation=' + operation,
                                   '-preEnumerateTheories', '-failSkips', '-result-xml', str(output / 'tests.xml')]
                        outcome.update(output=str(output.relative_to(args.output)), command=command)
                        save()
                        # A worker can finish while the next command is being published.
                        while not terminating and collect_completed():
                            pass
                        if terminating or cancel.is_set():
                            outcome['result'] = 'skipped-fail-fast'
                            continue
                        outcome['result'] = 'running'
                        try:
                            future = running.submit(run_vector, item, outcome, environment, output, args.child_timeout, cancel)
                        except BaseException:
                            outcome['result'] = 'not-run'
                            raise
                        active[future] = (outcome, output)
                        save()
                        continue
                    if not active:
                        break
                    wait(active, timeout=.1, return_when=FIRST_COMPLETED)
            except BaseException as error:
                if error is not worker_control:
                    cancel_remaining('Live vector runner received SIGTERM.' if terminating else
                                     f'Live vector scheduler failed: {type(error).__name__}: {error}')
                raise
            finally:
                if running is not None:
                    running.shutdown(wait=True, cancel_futures=True)
                for future, (outcome, _) in active.items():
                    finish_worker(future, outcome)
                for outcome in report['vectors']:
                    if outcome['result'] == 'running':
                        message = 'Live vector execution was interrupted.' if terminating else 'Live vector worker returned no terminal outcome.'
                        outcome.update(result='failed', error=message)
                        if terminating:
                            outcome['exitCode'] = 143
            if terminating:
                raise SystemExit(143)

            all_passed = all(item['result'] == 'passed' for item in report['vectors'])
            report['fullLiveAccepted'] = (
                not args.operation and not report['failFastTriggered'] and all_passed
                and len(report['vectors']) == len(report['coverage'])
            )
            report['result'] = 'passed' if report['fullLiveAccepted'] else 'partial' if all_passed else 'failed'
    except BaseException as error:
        report.update(result='failed', fullLiveAccepted=False, error=f'{type(error).__name__}: {error}')
        if isinstance(error, SystemExit) and error.code == 143:
            terminating = True
        if not isinstance(error, Exception):
            raise
    finally:
        sealing = True
        issued_interruption = False

        def seal_interrupted() -> None:
            nonlocal issued_interruption
            issued_interruption = True
            for item in report['vectors']:
                if item['result'] == 'not-run':
                    item['result'] = 'skipped-fail-fast'
            if not report['failFastTriggered']:
                report.update(failFastTriggered=True, failFastReason='Live vector runner received SIGTERM.')
            report.update(result='failed', fullLiveAccepted=False, error='SystemExit: 143',
                          skipped=sum(item['result'] == 'skipped-fail-fast' for item in report['vectors']))
            if receipt_ready:
                try:
                    save()
                except Exception as error:
                    print(sanitized(f'Could not publish the interrupted live vector receipt: {error}'), file=sys.stderr)
                    try:
                        revoke_acceptance()
                    except (OSError, ValueError) as revocation_error:
                        print(sanitized(f'Could not revoke the accepted live vector receipt: {revocation_error}'), file=sys.stderr)

        try:
            report.update(passed=sum(item['result'] == 'passed' for item in report['vectors']),
                          failed=sum(item['result'] == 'failed' for item in report['vectors']),
                          skipped=sum(item['result'] == 'skipped-fail-fast' for item in report['vectors']))
            if receipt_ready and not terminating:
                save()
            if terminating:
                seal_interrupted()
                raise SystemExit(143)
        finally:
            signal.signal(signal.SIGTERM, previous_handler)
            # A TERM handled just before restoring the caller's handler is still ours.
            if terminating and not issued_interruption:
                signal.signal(signal.SIGTERM, terminate)
                try:
                    seal_interrupted()
                finally:
                    signal.signal(signal.SIGTERM, previous_handler)
                raise SystemExit(143)
    if not receipt_ready:
        print(sanitized(report['error']), file=sys.stderr)
        return 1
    print(f"{report['result'].upper()}: full live acceptance={report['fullLiveAccepted']}; receipt: {receipt}")
    return 0 if report['result'] in ('passed', 'partial', 'preflight-only') else 1


if __name__ == '__main__':
    raise SystemExit(main())
