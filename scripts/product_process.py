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


class LinuxTree:
    PROC_ROOT = Path('/proc')
    _PR_SET_CHILD_SUBREAPER = 36
    _PR_GET_CHILD_SUBREAPER = 37

    def __init__(self, proc_root: Path | None = None):
        self.proc_root = self.PROC_ROOT if proc_root is None else Path(proc_root)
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
        previous = ctypes.c_int()
        ctypes.set_errno(0)
        if self._prctl(self._PR_GET_CHILD_SUBREAPER, ctypes.byref(previous), 0, 0, 0):
            raise OSError(
                ctypes.get_errno(),
                'Unsupported Linux process supervision: cannot query PR_GET_CHILD_SUBREAPER via prctl.',
            )
        ctypes.set_errno(0)
        if self._prctl(self._PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
            raise OSError(
                ctypes.get_errno(),
                'Unsupported Linux process supervision: cannot enable PR_SET_CHILD_SUBREAPER via prctl.',
            )
        self.previous = previous.value
        try:
            active = ctypes.c_int()
            ctypes.set_errno(0)
            if self._prctl(self._PR_GET_CHILD_SUBREAPER, ctypes.byref(active), 0, 0, 0):
                raise OSError(
                    ctypes.get_errno(),
                    'Unsupported Linux process supervision: cannot confirm PR_GET_CHILD_SUBREAPER via prctl.',
                )
            if not active.value:
                raise RuntimeError(
                    'Unsupported Linux process supervision: PR_SET_CHILD_SUBREAPER did not take effect.'
                )
            self.baseline = self._read_self_children(self_pid, phase='pre-launch')
        except BaseException:
            ctypes.set_errno(0)
            self._prctl(self._PR_SET_CHILD_SUBREAPER, self.previous, 0, 0, 0)
            raise

    def restore(self) -> None:
        ctypes.set_errno(0)
        if self._prctl(self._PR_SET_CHILD_SUBREAPER, self.previous, 0, 0, 0):
            raise OSError(
                ctypes.get_errno(),
                'Lost Linux process ownership visibility during cleanup: cannot restore PR_SET_CHILD_SUBREAPER.',
            )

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

    def _descendant_alive(self, pid: int, expected_identity: str | None) -> bool:
        current = self.identity(pid)
        if expected_identity is not None:
            return current == expected_identity
        return current is not None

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
                if exc.errno in (errno.ENOENT, errno.ESRCH) and not entry.exists():
                    continue
                raise RuntimeError(
                    f'{prefix}: cannot read child list {child_file} ({exc}). '
                    'Linux supervision requires kernel CONFIG_PROC_CHILDREN and readable /proc/<pid>/task/*/children.'
                ) from exc
        return found

    def children(self, pid: int, *, expected_identity: str | None = None) -> set[int]:
        if pid == os.getpid():
            return self._read_self_children(pid, phase='cleanup')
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
                    if entry.exists() and self._descendant_alive(pid, expected_identity):
                        raise RuntimeError(
                            f'{prefix}: child list {child_file} unavailable for live descendant {pid}.'
                        ) from exc
                    continue
                raise RuntimeError(f'{prefix}: cannot read child list {child_file} ({exc}).') from exc
        if not observed and self._descendant_alive(pid, expected_identity):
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
        pending = ({child.pid} if child.returncode is None else set()) | (
            self._read_self_children(self_pid, phase='cleanup') - self.baseline
        )
        result = {}
        while pending:
            pid = pending.pop()
            if pid in result or pid == self_pid:
                continue
            identity = self.identity(pid)
            if identity is None:
                if pid == child.pid and child.returncode is None and child.poll() is None:
                    raise RuntimeError(
                        f'Lost Linux process ownership visibility during cleanup: cannot observe live child '
                        f'{pid} at {self.proc_root / str(pid) / "stat"}.'
                    )
                if pid != child.pid:
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        continue
                    except PermissionError as exc:
                        raise RuntimeError(
                            f'Lost Linux process ownership visibility during cleanup: cannot observe live descendant '
                            f'{pid} at {self.proc_root / str(pid) / "stat"}.'
                        ) from exc
                    raise RuntimeError(
                        f'Lost Linux process ownership visibility during cleanup: cannot observe live descendant '
                        f'{pid} at {self.proc_root / str(pid) / "stat"}.'
                    )
                continue
            result[pid] = identity
            pending.update(self.children(pid, expected_identity=identity))
        return result

    def close(self, child, grace):
        primary_error = False
        try:
            deadline = time.monotonic() + grace
            while True:
                child.poll()
                owned = self.owned(child)
                if not owned: break
                current_signal = signal.SIGTERM if time.monotonic() < deadline else signal.SIGKILL
                for pid, identity in owned.items():
                    if self.identity(pid) == identity:
                        try: os.kill(pid, current_signal)
                        except ProcessLookupError: pass
                for pid in owned:
                    if pid != child.pid:
                        try: os.waitpid(pid, os.WNOHANG)
                        except ChildProcessError: pass
                if time.monotonic() > deadline + 5:
                    raise RuntimeError('Owned product descendants did not stop within cleanup grace.')
                time.sleep(.02)
            child.wait(timeout=5)
        except BaseException:
            primary_error = True
            raise
        finally:
            try:
                self.restore()
            except BaseException:
                if not primary_error:
                    raise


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


def run(command, *, cwd: Path, output: Path, timeout: float, environment=None, grace=20, redaction_environment=None):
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
    child = None; timed_out = False; cleanup_error = None
    with tempfile.TemporaryDirectory(prefix='mcpcli-process-', dir=os.environ.get('RUNNER_TEMP') or os.environ.get('TMPDIR')) as temporary, \
            tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        gate = Path(temporary) / 'assigned'
        actual = [sys.executable, '-c', _GATE, str(gate), *command] if os.name == 'nt' else command
        try:
            supervisor = WindowsJob() if os.name == 'nt' else LinuxTree() if sys.platform.startswith('linux') else PosixGroup()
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
                    cleanup_error = error
                    try:
                        if os.name != 'nt':
                            try: os.killpg(child.pid, signal.SIGKILL)
                            except ProcessLookupError: pass
                        if child.poll() is None: child.kill()
                        if child.poll() is None: child.wait(timeout=5)
                    except BaseException:
                        pass
            elif isinstance(supervisor, LinuxTree):
                try: supervisor.restore()
                except BaseException as error:
                    cleanup_error = error
            elif isinstance(supervisor, WindowsJob):
                supervisor.kernel.CloseHandle(supervisor.handle)
            stdout.seek(0); stderr.seek(0)
            output.with_suffix('.stdout.txt').write_text(sanitized(stdout.read().decode(errors='replace'), environment=redaction_env), encoding='utf-8', newline='\n')
            output.with_suffix('.stderr.txt').write_text(sanitized(stderr.read().decode(errors='replace'), environment=redaction_env), encoding='utf-8', newline='\n')
            output.with_suffix('.command.json').write_text(sanitized(json.dumps({'command': command,
                'exitCode': child.returncode if child else None, 'timeoutSeconds': timeout, 'timedOut': timed_out,
                'error': str(failure) if failure else None,
                'cleanup': 'failed' if cleanup_error else 'complete', 'cleanupError': str(cleanup_error) if cleanup_error else None}), environment=redaction_env)+'\n', encoding='utf-8', newline='\n')
            if cleanup_error: raise RuntimeError('Product process cleanup failed; see ' + str(output)) from cleanup_error
    if child.returncode:
        raise subprocess.CalledProcessError(child.returncode, command,
            output=output.with_suffix('.stdout.txt').read_text(encoding='utf-8'),
            stderr=output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
    return subprocess.CompletedProcess(command, child.returncode,
        stdout=output.with_suffix('.stdout.txt').read_text(encoding='utf-8'),
        stderr=output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
