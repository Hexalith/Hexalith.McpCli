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
        self._known_owned: dict[int, str] = {}
        self._cancel_requested = None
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
        known: dict[int, str] = dict(self._known_owned)
        escalated = False
        empty_with_baseline = False
        while True:
            if not escalated and self._cancel_requested is not None and self._cancel_requested():
                escalated = True
                now = time.monotonic()
                term_deadline = min(term_deadline, now)
                cleanup_deadline = min(cleanup_deadline, now + 5)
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
                    self._known_owned.clear()
                    return
                # A known foreign child prevents ECHILD. Require a second fresh observation.
                empty_with_baseline = baseline_present
            known = owned.copy()
            self._known_owned = known.copy()
            if owned:
                empty_with_baseline = False
                for pid, identity in owned.items():
                    if self._descendant_alive(pid, identity):
                        current_signal = signal.SIGKILL if escalated or time.monotonic() >= term_deadline else signal.SIGTERM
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
                                self._known_owned.pop(pid, None)
            if not escalated and self._cancel_requested is not None and self._cancel_requested():
                continue
            time.sleep(min(.02, self._cleanup_remaining(cleanup_deadline)))

    def _safe_identity(self, pid: int) -> str | None:
        try:
            return self.identity(pid)
        except Exception:
            return None

    def _is_direct_child(self, pid: int) -> bool:
        try:
            os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            return True
        except (ChildProcessError, OSError):
            return False

    def _probe_direct_owned_children(self, child) -> dict[int, str | None]:
        options = os.WEXITED | os.WNOHANG | os.WNOWAIT
        candidates: set[int] = set()
        if child.poll() is None:
            candidates.add(child.pid)
        try:
            result = os.waitid(os.P_ALL, 0, options)
        except ChildProcessError:
            return {}
        except OSError:
            result = None
        else:
            if result is not None:
                candidates.add(result.si_pid)
        try:
            candidates.update(self._read_self_children(os.getpid(), phase='cleanup'))
        except Exception:
            pass
        try:
            with os.scandir(self.proc_root) as entries:
                for entry in entries:
                    if entry.name.isascii() and entry.name.isdigit():
                        candidates.add(int(entry.name))
        except OSError:
            pass
        candidates.discard(os.getpid())
        found: dict[int, str | None] = {}
        for pid in sorted(candidates):
            if pid == child.pid and child.returncode is None:
                found[pid] = self._safe_identity(pid)
                continue
            if not self._is_direct_child(pid):
                continue
            identity = self._safe_identity(pid)
            if identity is not None:
                if not self._is_direct_child(pid) or self._safe_identity(pid) != identity:
                    continue
                if self.baseline.get(pid) == identity:
                    continue
                found[pid] = identity
            elif pid not in self.baseline:
                found[pid] = None
        return found

    def _discover_fallback_owned(
        self,
        child,
        errors: list[BaseException],
        recorded_owned_errors: set[tuple[type[BaseException], str]],
    ) -> dict[int, str | None]:
        try:
            return self.owned(child)
        except Exception as exc:
            key = (type(exc), str(exc))
            if key not in recorded_owned_errors:
                recorded_owned_errors.add(key)
                errors.append(exc)
            return self._probe_direct_owned_children(child)

    def force_kill_owned(self, child) -> list[BaseException]:
        """Best-effort SIGKILL and reap of tracked/discoverable owned descendants without touching baseline."""
        errors: list[BaseException] = []
        recorded_owned_errors: set[tuple[type[BaseException], str]] = set()
        deadline = time.monotonic() + 5
        targets: dict[int, str | None] = dict(self._known_owned)
        for pid, identity in self._discover_fallback_owned(child, errors, recorded_owned_errors).items():
            targets.setdefault(pid, identity)
            if identity is not None:
                self._known_owned.setdefault(pid, identity)
        if child.poll() is None:
            targets.setdefault(child.pid, self._safe_identity(child.pid))
        if not targets:
            return errors
        while targets:
            for pid, identity in list(targets.items()):
                if pid == child.pid and child.poll() is not None:
                    targets.pop(pid, None)
                    self._known_owned.pop(pid, None)
                    continue
                current = self._safe_identity(pid)
                if identity is not None and current is not None:
                    same = (current == identity)
                elif pid == child.pid and child.returncode is None:
                    same = True
                elif identity is None:
                    same = pid not in self.baseline and self._is_direct_child(pid)
                else:
                    # /proc unreadable for this PID: only act if still our direct child
                    # (cannot be PID-recycled while unreaped, and already excluded from baseline).
                    same = self._is_direct_child(pid)
                if not same:
                    targets.pop(pid, None)
                    self._known_owned.pop(pid, None)
                    continue
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except BaseException as error:
                    errors.append(error)
                if pid == child.pid and child.returncode is None:
                    if child.poll() is not None:
                        targets.pop(pid, None)
                        self._known_owned.pop(pid, None)
                else:
                    try:
                        reaped, _ = os.waitpid(pid, os.WNOHANG)
                    except ChildProcessError:
                        if current is None and not self._process_exists(pid):
                            targets.pop(pid, None)
                            self._known_owned.pop(pid, None)
                    except BaseException as error:
                        errors.append(error)
                    else:
                        if reaped:
                            targets.pop(pid, None)
                            self._known_owned.pop(pid, None)
            for pid, identity in self._discover_fallback_owned(child, errors, recorded_owned_errors).items():
                if pid not in targets:
                    targets[pid] = identity
                    if identity is not None:
                        self._known_owned[pid] = identity
            if not targets:
                break
            if time.monotonic() >= deadline:
                errors.append(RuntimeError('Owned product descendants did not stop during fallback cleanup.'))
                break
            time.sleep(min(.02, max(0.0, deadline - time.monotonic())))
        return errors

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
    def __init__(self):
        self._cancel_requested = None

    def close(self, child, grace):
        try: os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError: pass
        deadline = time.monotonic() + grace
        while child.poll() is None and time.monotonic() < deadline:
            if self._cancel_requested is not None and self._cancel_requested():
                break
            try:
                child.wait(timeout=min(.05, max(0.0, deadline - time.monotonic())))
            except subprocess.TimeoutExpired:
                pass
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
            error = ctypes.get_last_error()
            self.restore()
            raise ctypes.WinError(error)

    def assign(self, child):
        handle = self.kernel.OpenProcess(0x0101, False, child.pid)  # SET_QUOTA | TERMINATE
        if not handle: raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally: self.kernel.CloseHandle(handle)

    def restore(self) -> None:
        if self.handle is None:
            return
        handle = self.handle
        self.handle = None
        self.kernel.CloseHandle(handle)

    def close(self, child, grace):
        if self.handle is None:
            raise RuntimeError('Windows job handle is already closed.')
        interrupted = False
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
        except (SystemExit, KeyboardInterrupt):
            interrupted = True
            raise
        finally:
            if not interrupted:
                self.restore()


_GATE = """import pathlib,subprocess,sys,time
ready=pathlib.Path(sys.argv[1]);deadline=time.monotonic()+30
while not ready.is_file():
 if time.monotonic()>deadline:sys.exit(125)
 time.sleep(.01)
sys.exit(subprocess.call(sys.argv[2:]))
"""


_CANCELLATION_SIGNALS = tuple(
    sig for sig in (getattr(signal, 'SIGTERM', None), getattr(signal, 'SIGINT', None))
    if sig is not None
)


class _CancellationGuard:
    """Shield cleanup from repeated cancellation while escalating grace waits to SIGKILL."""

    def __init__(self) -> None:
        self._has_sigmask = hasattr(signal, 'pthread_sigmask') and hasattr(signal, 'sigpending')
        self._is_main_thread = threading.current_thread() is threading.main_thread()
        self._armed = False
        self._watched: tuple[int, ...] = ()
        self._saved_handlers: dict[int, object] = {}
        self._old_mask: set[int] | None = None
        self._newly_blocked: set[int] = set()
        self._shielded = False
        self._deferred_signals: list[int] = []

    def _block_signals(self) -> None:
        if not self._has_sigmask or self._old_mask is not None or not self._watched:
            return
        self._old_mask = set(signal.pthread_sigmask(signal.SIG_BLOCK, self._watched))
        self._newly_blocked = set(self._watched) - self._old_mask

    def _unblock_only(self) -> None:
        if not self._has_sigmask or self._old_mask is None:
            return
        old_mask = self._old_mask
        self._old_mask = None
        self._newly_blocked.clear()
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)

    def _make_wrapper(self, original):
        def _handle(signum, frame):
            if self._shielded:
                self._deferred_signals.append(signum)
                return
            self._shielded = True
            self._block_signals()
            try:
                original(signum, frame)
            except BaseException:
                raise
            else:
                self._shielded = False
                self._unblock_only()
        return _handle

    def arm(self) -> None:
        """Install signal wrappers after Popen so children never inherit a blocked signal mask."""
        if self._armed:
            return
        self._armed = True
        if not self._is_main_thread:
            self._watched = _CANCELLATION_SIGNALS
            return
        watched = []
        for sig in _CANCELLATION_SIGNALS:
            handler = signal.getsignal(sig)
            if handler == signal.SIG_IGN:
                continue
            watched.append(sig)
            if callable(handler):
                self._saved_handlers[sig] = handler
                signal.signal(sig, self._make_wrapper(handler))
        self._watched = tuple(watched)

    def begin_cleanup(self) -> None:
        if not self._armed:
            self.arm()
        self._shielded = True
        self._block_signals()

    def cancelled(self) -> bool:
        if self._deferred_signals:
            return True
        if self._has_sigmask and self._newly_blocked:
            if set(signal.sigpending()) & self._newly_blocked:
                return True
        return False

    def close(self, *, suppress_delivery: bool = False) -> None:
        deferred = list(self._deferred_signals)
        self._deferred_signals.clear()
        saved = dict(self._saved_handlers)
        self._saved_handlers.clear()
        self._shielded = False
        old_mask = self._old_mask
        newly_blocked = set(self._newly_blocked)
        self._old_mask = None
        self._newly_blocked.clear()
        temp_ignored: dict[int, object] = {}
        try:
            if self._is_main_thread:
                for sig, handler in saved.items():
                    signal.signal(sig, handler)
            if self._has_sigmask and old_mask is not None:
                if suppress_delivery and newly_blocked:
                    if hasattr(signal, 'sigtimedwait'):
                        while True:
                            try:
                                if signal.sigtimedwait(newly_blocked, 0) is None:
                                    break
                            except InterruptedError:
                                continue
                    elif self._is_main_thread:
                        for sig in set(signal.sigpending()) & newly_blocked:
                            temp_ignored[sig] = signal.getsignal(sig)
                            signal.signal(sig, signal.SIG_IGN)
                if suppress_delivery:
                    try:
                        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
                    except (SystemExit, KeyboardInterrupt):
                        pass
                else:
                    signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
        finally:
            if self._is_main_thread:
                for sig, handler in temp_ignored.items():
                    signal.signal(sig, handler)
        if suppress_delivery:
            return
        for sig in deferred:
            handler = saved.get(sig, signal.getsignal(sig) if self._is_main_thread else None)
            if callable(handler):
                handler(sig, None)
            elif handler == signal.SIG_DFL:
                os.kill(os.getpid(), sig)


def _record_cleanup_errors(cleanup_errors: list[BaseException], new_errors: list[BaseException]) -> None:
    seen = {(type(err), str(err)) for err in cleanup_errors}
    for err in new_errors:
        key = (type(err), str(err))
        if key not in seen:
            seen.add(key)
            cleanup_errors.append(err)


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
    if isinstance(supervisor, LinuxTree):
        try:
            errors.extend(supervisor.force_kill_owned(child))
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
    guard = _CancellationGuard()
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
            guard.arm()
            if os.name == 'nt': supervisor.assign(child); gate.touch()
            try: child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                raise
        finally:
            guard.begin_cleanup()
            failure = sys.exc_info()[1]
            deferred_cancel: BaseException | None = None
            try:
                if child is not None:
                    if hasattr(supervisor, '_cancel_requested'):
                        supervisor._cancel_requested = guard.cancelled
                    try:
                        try:
                            supervisor.close(child, grace)
                        except (SystemExit, KeyboardInterrupt) as cancel_error:
                            deferred_cancel = cancel_error
                            try:
                                supervisor.close(child, 0)
                            except BaseException as error:
                                _record_cleanup_errors(cleanup_errors, [error])
                                _record_cleanup_errors(cleanup_errors, _fallback_cleanup(supervisor, child))
                        except BaseException as error:
                            _record_cleanup_errors(cleanup_errors, [error])
                            _record_cleanup_errors(cleanup_errors, _fallback_cleanup(supervisor, child))
                    finally:
                        if hasattr(supervisor, '_cancel_requested'):
                            supervisor._cancel_requested = None
                if isinstance(supervisor, (LinuxTree, WindowsJob)):
                    try: supervisor.restore()
                    except BaseException as error:
                        _record_cleanup_errors(cleanup_errors, [error])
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
            finally:
                guard.close(suppress_delivery=bool(cleanup_errors))
            if cleanup_errors:
                cause = (cleanup_errors[0] if len(cleanup_errors) == 1
                         else BaseExceptionGroup('Product process cleanup errors', cleanup_errors))
                raise RuntimeError('Product process cleanup failed; see ' + str(output)) from cause
            if deferred_cancel is not None and not isinstance(failure, (SystemExit, KeyboardInterrupt)):
                raise deferred_cancel
    if child.returncode:
        raise subprocess.CalledProcessError(child.returncode, command,
                                            output=captured['stdout'], stderr=captured['stderr'])
    if incomplete:
        raise ValueError(incomplete)
    return subprocess.CompletedProcess(command, child.returncode, **captured)
