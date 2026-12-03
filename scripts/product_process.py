"""Bound product subprocesses, retain sanitized diagnostics and clean only owned descendants."""
from __future__ import annotations
import ctypes
import errno
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from evidence_redaction import known_credentials, require_evidence_credentials, sanitized
from retained_output import OUTPUT_LIMIT, read_capped


class LinuxTree:
    PROC_ROOT = Path('/proc')
    _PR_SET_CHILD_SUBREAPER = 36
    _PR_GET_CHILD_SUBREAPER = 37

    def __init__(self, proc_root: Path | None = None):
        self.proc_root = self.PROC_ROOT if proc_root is None else Path(proc_root)
        self.previous: int | None = None
        self.baseline: dict[int, str] = {}
        try:
            self.libc = ctypes.CDLL(None, use_errno=True)
            self._prctl = self.libc.prctl
        except (OSError, AttributeError) as exc:
            raise RuntimeError(
                f'Unsupported Linux process supervision: cannot load libc prctl ({exc}).'
            ) from exc
        if isinstance(self._prctl, ctypes._CFuncPtr):
            self._prctl.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
            self._prctl.restype = ctypes.c_int

    def prepare(self) -> None:
        self_pid = os.getpid()
        self_link = self.proc_root / 'self'
        if self_link.is_symlink():
            try:
                target = os.readlink(self_link)
            except OSError as exc:
                raise RuntimeError(
                    f'Unsupported Linux process supervision: cannot read {self_link} ({exc}).'
                ) from exc
            if target != str(self_pid):
                raise RuntimeError(
                    f'Unsupported Linux process supervision: {self_link} resolves to PID {target}, '
                    f'expected {self_pid}.'
                )
        if self.identity(self_pid, phase='pre-launch') is None:
            raise RuntimeError(
                f'Unsupported Linux process supervision: cannot observe supervisor identity at '
                f'{self.proc_root / str(self_pid) / "stat"}. '
                'Run in a Linux environment with readable procfs process metadata and child lists.'
            )
        self._read_self_children(self_pid, phase='pre-launch')
        prefix = 'Unsupported Linux process supervision'
        previous = self._get_subreaper(f'{prefix}: cannot query PR_GET_CHILD_SUBREAPER via prctl.')
        if previous != 1:
            self.previous = previous
        try:
            self._set_subreaper(1, f'{prefix}: cannot enable PR_SET_CHILD_SUBREAPER via prctl.')
        except OSError:
            self.previous = None
            raise
        if not self._get_subreaper(f'{prefix}: cannot confirm PR_GET_CHILD_SUBREAPER via prctl.'):
            raise RuntimeError(f'{prefix}: PR_SET_CHILD_SUBREAPER did not take effect.')
        self.baseline = {}
        for pid in self._read_self_children(self_pid, phase='pre-launch'):
            identity = self.identity(pid, phase='pre-launch')
            if identity is not None:
                self.baseline[pid] = identity
            elif self._process_exists(pid):
                raise RuntimeError(f'{prefix}: cannot observe pre-existing child identity for PID {pid}.')

    def _get_subreaper(self, message: str) -> int:
        state = ctypes.c_int(-1)
        ctypes.set_errno(0)
        if self._prctl(self._PR_GET_CHILD_SUBREAPER, ctypes.byref(state), 0, 0, 0):
            raise OSError(ctypes.get_errno(), message)
        if state.value not in (0, 1):
            raise RuntimeError(message)
        return state.value

    def _set_subreaper(self, state: int, message: str) -> None:
        ctypes.set_errno(0)
        if self._prctl(self._PR_SET_CHILD_SUBREAPER, state, 0, 0, 0):
            raise OSError(ctypes.get_errno(), message)

    def restore(self) -> None:
        if self.previous is None:
            return
        message = 'Cannot restore PR_SET_CHILD_SUBREAPER to its previous value.'
        self._set_subreaper(self.previous, message)
        if self._get_subreaper(message) != self.previous:
            raise RuntimeError(message)
        self.previous = None

    @staticmethod
    def _parse_children(raw: bytes, path: Path, prefix: str) -> set[int]:
        try:
            text = raw.decode('ascii')
        except UnicodeDecodeError as exc:
            raise RuntimeError(f'{prefix}: malformed child list at {path}.') from exc
        found: set[int] = set()
        for token in text.split():
            if not (token.isascii() and token.isdigit()):
                raise RuntimeError(f'{prefix}: malformed child list at {path}.')
            pid = int(token)
            if pid <= 0:
                raise RuntimeError(f'{prefix}: non-positive PID in child list at {path}.')
            found.add(pid)
        return found

    @staticmethod
    def _process_exists(pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    def _thread_exited(self, pid: int, entry: Path) -> bool:
        try:
            entry.stat()
        except (FileNotFoundError, ProcessLookupError):
            tid = int(entry.name)
            tgkill = getattr(self.libc, 'tgkill', None)
            if tgkill is None:
                # Older libc versions do not expose tgkill. Signal zero can still probe the TID.
                return not self._process_exists(tid)
            ctypes.set_errno(0)
            return tgkill(pid, tid, 0) != 0 and ctypes.get_errno() == errno.ESRCH
        except OSError:
            # An inaccessible task entry does not establish that the thread exited.
            return False
        return False

    def _visible_descendant_identity(self, pid: int) -> str | None:
        current = self.identity(pid)
        if current is None and self._process_exists(pid):
            raise RuntimeError(
                'Lost Linux process ownership visibility during cleanup: cannot observe live descendant '
                f'{pid} at {self.proc_root / str(pid) / "stat"}.'
            )
        return current

    def _descendant_alive(self, pid: int, expected_identity: str) -> bool:
        return self._visible_descendant_identity(pid) == expected_identity

    def _read_self_children(self, self_pid: int, *, phase: str) -> set[int]:
        prefix = (
            'Unsupported Linux process supervision'
            if phase == 'pre-launch'
            else 'Lost Linux process ownership visibility during cleanup'
        )
        task_dir = self.proc_root / str(self_pid) / 'task'
        try:
            entries = [entry for entry in task_dir.iterdir() if entry.name.isascii() and entry.name.isdigit()]
        except OSError as exc:
            raise RuntimeError(
                f'{prefix}: cannot list task directory {task_dir} ({exc}). '
                'Linux supervision requires kernel CONFIG_PROC_CHILDREN and readable /proc/<pid>/task/*/children.'
            ) from exc
        current_tid = str(threading.get_native_id())
        current_file = task_dir / current_tid / 'children'
        try:
            current_raw = current_file.read_bytes()
        except OSError as exc:
            raise RuntimeError(
                f'{prefix}: cannot read child list {current_file} ({exc}). '
                'Linux supervision requires kernel CONFIG_PROC_CHILDREN and readable /proc/<pid>/task/*/children.'
            ) from exc
        found = self._parse_children(current_raw, current_file, prefix)
        for entry in entries:
            if entry.name == current_tid:
                continue
            child_file = entry / 'children'
            try:
                found.update(self._parse_children(child_file.read_bytes(), child_file, prefix))
            except OSError as exc:
                if exc.errno in (errno.ENOENT, errno.ESRCH) and self._thread_exited(self_pid, entry):
                    continue
                raise RuntimeError(
                    f'{prefix}: cannot read child list {child_file} ({exc}). '
                    'Linux supervision requires kernel CONFIG_PROC_CHILDREN and readable /proc/<pid>/task/*/children.'
                ) from exc
        return found

    def children(self, pid: int, *, expected_identity: str) -> set[int]:
        prefix = 'Lost Linux process ownership visibility during cleanup'
        task_dir = self.proc_root / str(pid) / 'task'
        try:
            entries = [entry for entry in task_dir.iterdir() if entry.name.isascii() and entry.name.isdigit()]
        except OSError as exc:
            if exc.errno in (errno.ENOENT, errno.ESRCH):
                if self._descendant_alive(pid, expected_identity):
                    raise RuntimeError(
                        f'{prefix}: task directory {task_dir} unavailable for live descendant {pid}.'
                    ) from exc
                return set()
            raise RuntimeError(f'{prefix}: cannot list task directory {task_dir} ({exc}).') from exc
        found: set[int] = set()
        observed = False
        for entry in entries:
            child_file = entry / 'children'
            try:
                found.update(self._parse_children(child_file.read_bytes(), child_file, prefix))
                observed = True
            except OSError as exc:
                if exc.errno in (errno.ENOENT, errno.ESRCH):
                    if self._descendant_alive(pid, expected_identity) and not self._thread_exited(pid, entry):
                        raise RuntimeError(
                            f'{prefix}: child list {child_file} unavailable for live descendant {pid}.'
                        ) from exc
                    continue
                raise RuntimeError(f'{prefix}: cannot read child list {child_file} ({exc}).') from exc
        # A successful read can still belong to a replacement process at the same PID.
        if not self._descendant_alive(pid, expected_identity):
            return set()
        if not observed:
            raise RuntimeError(f'{prefix}: no readable child lists under {task_dir} for live descendant {pid}.')
        return found

    def identity(self, pid: int, *, phase: str = 'cleanup') -> str | None:
        prefix = (
            'Unsupported Linux process supervision'
            if phase == 'pre-launch'
            else 'Lost Linux process ownership visibility during cleanup'
        )
        stat_path = self.proc_root / str(pid) / 'stat'
        try:
            raw = stat_path.read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            return None
        except OSError as exc:
            if exc.errno in (errno.ENOENT, errno.ESRCH):
                return None
            raise RuntimeError(f'{prefix}: cannot read {stat_path} ({exc}).') from exc
        parts = raw.rsplit(b')', 1)
        if len(parts) != 2 or not parts[0].startswith(f'{pid} ('.encode('ascii')):
            raise RuntimeError(f'{prefix}: malformed process stat at {stat_path}.')
        try:
            fields = parts[1].decode('ascii').split()
        except UnicodeDecodeError as exc:
            raise RuntimeError(f'{prefix}: malformed process stat at {stat_path}.') from exc
        if len(fields) <= 19 or not (fields[19].isascii() and fields[19].isdigit()):
            raise RuntimeError(f'{prefix}: missing start time in {stat_path}.')
        return fields[19]

    def owned(self, child):
        self_pid = os.getpid()
        if self.identity(self_pid) is None:
            raise RuntimeError(
                f'Lost Linux process ownership visibility during cleanup: cannot observe supervisor identity at '
                f'{self.proc_root / str(self_pid) / "stat"}.'
            )
        root_pid = child.pid if child.returncode is None else None
        pending = self._read_self_children(self_pid, phase='cleanup')
        if root_pid is not None:
            pending.add(root_pid)
        result = {}
        while pending:
            pid = pending.pop()
            if pid in result or pid == self_pid:
                continue
            identity = self.identity(pid) if pid == root_pid else self._visible_descendant_identity(pid)
            if identity is None:
                if pid == root_pid and child.poll() is None:
                    raise RuntimeError(
                        f'Lost Linux process ownership visibility during cleanup: cannot observe live child '
                        f'{pid} at {self.proc_root / str(pid) / "stat"}.'
                    )
                continue
            if pid != root_pid and self.baseline.get(pid) == identity:
                continue
            result[pid] = identity
            pending.update(self.children(pid, expected_identity=identity))
        return result

    @staticmethod
    def _cleanup_remaining(deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError('Owned product descendants did not stop within cleanup grace.')
        return remaining

    def _cleanup_probe(self, deadline: float) -> tuple[bool, bool, dict[int, str]]:
        """Confirm no children, or identify baseline and omitted direct children without reaping."""
        options = os.WEXITED | os.WNOHANG | os.WNOWAIT
        try:
            result = os.waitid(os.P_ALL, 0, options)
        except ChildProcessError:
            return True, False, {}
        except OSError as exc:
            raise RuntimeError(f'Cannot confirm Linux process cleanup through waitid ({exc}).') from exc

        candidates = set(self.baseline)
        if result is not None:
            candidates.add(result.si_pid)
        if self.baseline:
            # A foreign child may mask another child in P_ALL. Check the visible PID set
            # independently of the task children lists before accepting a clean observation.
            try:
                with os.scandir(self.proc_root) as entries:
                    for entry in entries:
                        self._cleanup_remaining(deadline)
                        if entry.name.isascii() and entry.name.isdigit():
                            candidates.add(int(entry.name))
            except OSError as exc:
                raise RuntimeError(f'Cannot confirm Linux process cleanup through procfs ({exc}).') from exc

        baseline_present = False
        omitted = {}
        candidates.discard(os.getpid())
        for pid in sorted(candidates):
            self._cleanup_remaining(deadline)
            try:
                os.waitid(os.P_PID, pid, options)
                identity = self._visible_descendant_identity(pid)
                if identity is None:
                    continue
                # Bind the direct-child observation to the same process, not just its PID.
                os.waitid(os.P_PID, pid, options)
                if not self._descendant_alive(pid, identity):
                    continue
            except ChildProcessError:
                continue
            except OSError as exc:
                raise RuntimeError(f'Cannot confirm Linux process cleanup through waitid ({exc}).') from exc
            if self.baseline.get(pid) == identity:
                baseline_present = True
            else:
                omitted[pid] = identity
        return False, baseline_present, omitted

    def close(self, child, grace):
        term_deadline = time.monotonic() + grace
        cleanup_deadline = term_deadline + 5
        known: dict[int, str] = {}
        empty_with_baseline = False
        while True:
            self._cleanup_remaining(cleanup_deadline)
            child.poll()
            owned = self.owned(child)
            # A procfs child list can omit a running descendant during another child's exit.
            for pid, identity in known.items():
                if pid not in owned and self._descendant_alive(pid, identity):
                    owned[pid] = identity
            if not owned:
                childless, baseline_present, owned = self._cleanup_probe(cleanup_deadline)
                if childless or (not owned and baseline_present and empty_with_baseline):
                    child.wait(timeout=min(5, self._cleanup_remaining(cleanup_deadline)))
                    self._cleanup_remaining(cleanup_deadline)
                    return
                # A known foreign child prevents ECHILD. Require a second fresh observation.
                empty_with_baseline = baseline_present
            known = owned.copy()
            if owned:
                empty_with_baseline = False
                for pid, identity in owned.items():
                    if self._descendant_alive(pid, identity):
                        current_signal = signal.SIGTERM if time.monotonic() < term_deadline else signal.SIGKILL
                        self._cleanup_remaining(cleanup_deadline)
                        try:
                            os.kill(pid, current_signal)
                        except ProcessLookupError:
                            pass
                for pid, identity in owned.items():
                    if (pid != child.pid or child.returncode is not None) and self._descendant_alive(pid, identity):
                        self._cleanup_remaining(cleanup_deadline)
                        try:
                            reaped, _ = os.waitpid(pid, os.WNOHANG)
                        except ChildProcessError:
                            pass
                        else:
                            if reaped:
                                del known[pid]
            time.sleep(min(.02, self._cleanup_remaining(cleanup_deadline)))

    def kill_owned_group(self, child) -> bool:
        # A live session leader keeps its original group ID reserved through the signal.
        if child.poll() is not None:
            return False
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            return False
        return True

    def reap_owned_group(self, group: int) -> None:
        deadline = time.monotonic() + 5
        while True:
            try:
                reaped, _ = os.waitpid(-group, os.WNOHANG)
            except ChildProcessError:
                return
            if time.monotonic() >= deadline:
                raise RuntimeError('Owned product process group did not reap within cleanup grace.')
            if not reaped:
                time.sleep(.02)


class PosixGroup:
    def close(self, child, grace):
        try: os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError: pass
        try: child.wait(timeout=grace)
        except subprocess.TimeoutExpired: pass
        try: os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        child.wait(timeout=5)
        deadline = time.monotonic() + 5
        while True:
            try: os.killpg(child.pid, 0)
            except ProcessLookupError: break
            if time.monotonic() >= deadline:
                raise RuntimeError('Owned product process group remained after SIGKILL.')
            time.sleep(.02)


class WindowsJob:
    """The gated child cannot create descendants until assigned to this non-breakaway job."""
    def __init__(self):
        from ctypes import c_uint32 as DWORD, c_uint64 as QWORD, c_size_t as SIZE, c_int64 as LARGE
        class Basic(ctypes.Structure):
            _fields_ = [('process_time', LARGE), ('job_time', LARGE), ('flags', DWORD),
                        ('minimum', SIZE), ('maximum', SIZE), ('active_limit', DWORD),
                        ('affinity', SIZE), ('priority', DWORD), ('scheduling', DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name, QWORD) for name in ('read', 'write', 'other', 'read_bytes', 'write_bytes', 'other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', Basic), ('io', IO), ('process_memory', SIZE), ('job_memory', SIZE),
                        ('peak_process', SIZE), ('peak_job', SIZE)]
        class Accounting(ctypes.Structure):
            _fields_ = [(name, LARGE) for name in ('user', 'kernel', 'period_user', 'period_kernel')] + [
                (name, DWORD) for name in ('faults', 'total', 'active', 'terminated')]
        self.accounting = Accounting
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        for name, arguments, result in (
            ('CreateJobObjectW', [ctypes.c_void_p, ctypes.c_wchar_p], ctypes.c_void_p),
            ('SetInformationJobObject', [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, DWORD], ctypes.c_int),
            ('AssignProcessToJobObject', [ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int),
            ('OpenProcess', [DWORD, ctypes.c_int, DWORD], ctypes.c_void_p),
            ('TerminateJobObject', [ctypes.c_void_p, DWORD], ctypes.c_int),
            ('QueryInformationJobObject', [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, DWORD, ctypes.c_void_p], ctypes.c_int),
            ('CloseHandle', [ctypes.c_void_p], ctypes.c_int)):
            function = getattr(self.kernel, name); function.argtypes = arguments; function.restype = result
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle: raise ctypes.WinError(ctypes.get_last_error())
        limit = Extended(); limit.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limit), ctypes.sizeof(limit)):
            self.kernel.CloseHandle(self.handle)
            raise ctypes.WinError(ctypes.get_last_error())

    def assign(self, child):
        handle = self.kernel.OpenProcess(0x0101, False, child.pid)  # SET_QUOTA | TERMINATE
        if not handle: raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally: self.kernel.CloseHandle(handle)

    def close(self, child, grace):
        try:
            if not self.kernel.TerminateJobObject(self.handle, 1):
                raise ctypes.WinError(ctypes.get_last_error())
            deadline = time.monotonic() + grace
            while True:
                info = self.accounting()
                if not self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None):
                    raise ctypes.WinError(ctypes.get_last_error())
                if info.active == 0: break
                if time.monotonic() >= deadline: raise RuntimeError('Owned Windows product processes did not stop.')
                time.sleep(.02)
            child.wait(timeout=5)
        finally: self.kernel.CloseHandle(self.handle)


_GATE = """import pathlib,subprocess,sys,time
ready=pathlib.Path(sys.argv[1]);deadline=time.monotonic()+30
while not ready.is_file():
 if time.monotonic()>deadline:sys.exit(125)
 time.sleep(.01)
sys.exit(subprocess.call(sys.argv[2:]))
"""


def _fallback_cleanup(supervisor, child) -> list[BaseException]:
    errors: list[BaseException] = []
    killed_group = False
    if isinstance(supervisor, LinuxTree):
        try:
            killed_group = supervisor.kill_owned_group(child)
        except BaseException as error:
            errors.append(error)
    try:
        child.kill()
    except BaseException as error:
        errors.append(error)
    try:
        child.wait(timeout=5)
        if killed_group:
            supervisor.reap_owned_group(child.pid)
    except BaseException as error:
        errors.append(error)
    return errors


def run(command, *, cwd: Path, output: Path, timeout: float, environment=None, grace=20,
        redaction_environment=None, require_complete_output=False):
    """Execute once; nonzero, timeout and cleanup failures retain a failing command receipt."""
    environment = dict(os.environ if environment is None else environment)
    if redaction_environment is None:
        redaction_env = environment
    else:
        redaction_env = dict(redaction_environment)
        for index, secret in enumerate(sorted(known_credentials(environment))):
            key = f'__MCPCLI_CHILD_CREDENTIAL_SECRET_{index}'
            while key in redaction_env:
                key += '_'
            redaction_env[key] = secret
    require_evidence_credentials(environment)
    require_evidence_credentials(redaction_env)
    command = list(map(str, command)); output.parent.mkdir(parents=True, exist_ok=True)
    supervisor = None
    child = None; timed_out = False
    cleanup_errors: list[BaseException] = []
    with tempfile.TemporaryDirectory(prefix='mcpcli-process-', dir=os.environ.get('RUNNER_TEMP') or os.environ.get('TMPDIR')) as temporary, \
            tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        gate = Path(temporary) / 'assigned'
        actual = [sys.executable, '-c', _GATE, str(gate), *command] if os.name == 'nt' else command
        try:
            supervisor = WindowsJob() if os.name == 'nt' else LinuxTree() if sys.platform.startswith('linux') else PosixGroup()
            if isinstance(supervisor, LinuxTree):
                supervisor.prepare()
            child = subprocess.Popen(actual, cwd=cwd, env=environment, stdout=stdout, stderr=stderr,
                                     start_new_session=os.name != 'nt')
            if os.name == 'nt': supervisor.assign(child); gate.touch()
            try: child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                raise
        finally:
            failure = sys.exc_info()[1]
            if child is not None:
                try: supervisor.close(child, grace)
                except BaseException as error:
                    cleanup_errors.append(error)
                    cleanup_errors.extend(_fallback_cleanup(supervisor, child))
            if isinstance(supervisor, LinuxTree):
                try: supervisor.restore()
                except BaseException as error:
                    cleanup_errors.append(error)
            elif child is None and isinstance(supervisor, WindowsJob):
                supervisor.kernel.CloseHandle(supervisor.handle)
            captured, omitted = {}, {}
            for name, stream in (('stdout', stdout), ('stderr', stderr)):
                content, size = read_capped(stream, OUTPUT_LIMIT)
                if content is None:
                    # Full-channel redaction cannot safely retain a fragment of a credential.
                    retained = f'[Output omitted: {size} bytes exceed the {OUTPUT_LIMIT}-byte limit.]\n'
                    omitted[name] = size
                else:
                    retained = sanitized(content.decode(errors='replace'), environment=redaction_env)
                output.with_suffix(f'.{name}.txt').write_text(retained, encoding='utf-8', newline='\n')
                captured[name] = retained.replace('\r\n', '\n').replace('\r', '\n')
            incomplete = None
            if require_complete_output and omitted:
                incomplete = 'Product command output required by a caller exceeded the evidence capture limit: ' + ', '.join(omitted)
            receipt = {'command': command,
                'exitCode': child.returncode if child else None, 'timeoutSeconds': timeout, 'timedOut': timed_out,
                'error': str(failure) if failure else incomplete,
                'cleanup': 'failed' if cleanup_errors else 'complete',
                'cleanupError': '\n'.join(map(str, cleanup_errors)) if cleanup_errors else None}
            if omitted:
                receipt['omittedOutputBytes'] = omitted
            output.with_suffix('.command.json').write_text(sanitized(json.dumps(receipt), environment=redaction_env)+'\n',
                encoding='utf-8', newline='\n')
            if cleanup_errors:
                cause = (cleanup_errors[0] if len(cleanup_errors) == 1
                         else BaseExceptionGroup('Product process cleanup errors', cleanup_errors))
                raise RuntimeError('Product process cleanup failed; see ' + str(output)) from cause
    if child.returncode:
        raise subprocess.CalledProcessError(child.returncode, command,
                                            output=captured['stdout'], stderr=captured['stderr'])
    if incomplete:
        raise ValueError(incomplete)
    return subprocess.CompletedProcess(command, child.returncode, **captured)
