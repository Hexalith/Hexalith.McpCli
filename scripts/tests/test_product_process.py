"""Actual timeout/exit cleanup, including Linux grandchildren that detach from the session."""
import ctypes
import errno
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import call, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_redaction import is_credential_variable
import product_process


def _linux_subreaper_state() -> int:
    value = ctypes.c_int()
    result = product_process.ctypes.CDLL(None, use_errno=True).prctl(37, ctypes.byref(value), 0, 0, 0)
    if result != 0:
        raise OSError(ctypes.get_errno(), 'prctl(PR_GET_CHILD_SUBREAPER) failed')
    return value.value


def _make_fake_proc(root: Path, *, include_stat: bool = True, stat_text: str | None = None,
                    include_task: bool = True, include_children: bool = True, children_text: str = '') -> Path:
    pid = os.getpid()
    tid = threading.get_native_id()
    proc_root = root / 'fake-proc'
    pid_dir = proc_root / str(pid)
    pid_dir.mkdir(parents=True, exist_ok=True)
    if include_stat:
        real_stat = Path(f'/proc/{pid}/stat').read_text(encoding='utf-8') if stat_text is None else stat_text
        (pid_dir / 'stat').write_text(real_stat, encoding='utf-8')
    if include_task:
        tid_dir = pid_dir / 'task' / str(tid)
        tid_dir.mkdir(parents=True, exist_ok=True)
        if include_children:
            (tid_dir / 'children').write_text(children_text, encoding='utf-8')
    return proc_root


def _prepared_linux_tree(proc_root: Path | None = None) -> product_process.LinuxTree:
    supervisor = product_process.LinuxTree(proc_root=proc_root)
    supervisor.prepare()
    return supervisor


def _clean_fixture_pid(marker: Path) -> None:
    if marker.is_file():
        pid = int(marker.read_text(encoding='utf-8'))
        try:
            os.kill(pid, product_process.signal.SIGKILL)
        except ProcessLookupError:
            return
        try:
            os.waitpid(pid, 0)
        except ChildProcessError:
            pass


class _RejectingRestorePrctl:
    def __init__(self, *, ignore_restore=False):
        self.state = 0
        self.restore_attempts = 0
        self.ignore_restore = ignore_restore

    def prctl(self, option, argument, *unused):
        if option == 37:
            argument._obj.value = self.state
            return 0
        if option != 36:
            raise AssertionError(f'Unexpected prctl option {option}')
        if argument == 1:
            self.state = 1
            return 0
        self.restore_attempts += 1
        if self.ignore_restore:
            return 0
        ctypes.set_errno(errno.EPERM)
        return -1


class ProductProcessTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if not is_credential_variable(k)}, clear=True)
        )
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_short_child_credential_refuses_before_launch_or_output(self):
        marker = self.root / 'launched'
        output = self.root / 'evidence' / 'run'
        command = [sys.executable, '-c', 'from pathlib import Path; import sys; Path(sys.argv[1]).touch()', str(marker)]
        with self.assertRaisesRegex(ValueError, 'Structured evidence requires known environment credentials'):
            product_process.run(command, cwd=self.root, output=output, timeout=5,
                                environment={**os.environ, 'PRODUCT_SECRET': 'abc1234'})
        self.assertFalse(marker.exists())
        self.assertFalse(output.parent.exists())

    def test_redaction_environment_redacts_ambient_credentials_without_exposing_them_to_child(self):
        secret = 'ambient-only-secret-value'
        child_env = {key: value for key, value in os.environ.items() if 'SECRET' not in key.upper()}
        redaction_env = {**os.environ, 'PRODUCT_SECRET': secret}
        output = self.root / 'scrubbed'
        code = (
            'import os, sys\n'
            'if "PRODUCT_SECRET" in os.environ: sys.exit(9)\n'
            f'print({secret!r})\n'
            f'print({secret!r}, file=sys.stderr)\n'
        )
        completed = product_process.run(
            [sys.executable, '-c', code], cwd=self.root, output=output, timeout=5,
            environment=child_env, redaction_environment=redaction_env,
        )
        self.assertEqual(0, completed.returncode)
        for suffix in ('.stdout.txt', '.stderr.txt', '.command.json'):
            retained = output.with_suffix(suffix).read_text(encoding='utf-8')
            self.assertIn('[REDACTED]', retained)
            self.assertNotIn(secret, retained)

        marker = self.root / 'short-redaction-launched'
        short_out = self.root / 'short-redaction' / 'run'
        with self.assertRaisesRegex(ValueError, 'Structured evidence requires known environment credentials'):
            product_process.run(
                [sys.executable, '-c', 'from pathlib import Path; import sys; Path(sys.argv[1]).touch()', str(marker)],
                cwd=self.root, output=short_out, timeout=5,
                environment=child_env, redaction_environment={**os.environ, 'PRODUCT_SECRET': 'abc1234'},
            )
        self.assertFalse(marker.exists())
        self.assertFalse(short_out.parent.exists())

    def test_redaction_environment_preserves_child_only_and_same_key_differing_credentials(self):
        ambient_secret = 'ambient-shared-key-secret'
        child_same_key_secret = 'child-shared-key-different-secret'
        child_only_secret = 'child-only-unique-secret'
        base_env = {key: value for key, value in os.environ.items() if 'SECRET' not in key.upper()}
        child_env = {**base_env, 'PRODUCT_SECRET': child_same_key_secret, 'CHILD_ONLY_SECRET': child_only_secret}
        redaction_env = {**base_env, 'PRODUCT_SECRET': ambient_secret}
        output = self.root / 'both-envs'
        code = (
            'import sys\n'
            f'for s in ({ambient_secret!r}, {child_same_key_secret!r}, {child_only_secret!r}):\n'
            '    print(s)\n'
            '    print(s, file=sys.stderr)\n'
        )
        completed = product_process.run(
            [sys.executable, '-c', code, ambient_secret, child_same_key_secret, child_only_secret],
            cwd=self.root, output=output, timeout=5,
            environment=child_env, redaction_environment=redaction_env,
        )
        self.assertEqual(0, completed.returncode)
        for suffix in ('.stdout.txt', '.stderr.txt', '.command.json'):
            retained = output.with_suffix(suffix).read_text(encoding='utf-8')
            self.assertIn('[REDACTED]', retained)
            for secret in (ambient_secret, child_same_key_secret, child_only_secret):
                with self.subTest(suffix=suffix, secret=secret):
                    self.assertNotIn(secret, retained)

    def test_command_json_writes_utf8_lf_bytes_including_non_ascii_path(self):
        non_ascii_path = self.root / 'café-données' / 'arg.txt'
        output = self.root / 'utf8-lf'
        write_calls = []
        original_write_text = Path.write_text

        def record_write_text(path_self, data, *args, **kwargs):
            write_calls.append((path_self, kwargs))
            return original_write_text(path_self, data, *args, **kwargs)

        with patch.object(Path, 'write_text', new=record_write_text):
            completed = product_process.run(
                [sys.executable, '-c', 'print("ok")', str(non_ascii_path)],
                cwd=self.root, output=output, timeout=5,
            )
        self.assertEqual(0, completed.returncode)
        cmd_path = output.with_suffix('.command.json')
        raw = cmd_path.read_bytes()
        self.assertNotIn(b'\r', raw)
        self.assertTrue(raw.endswith(b'\n'))
        receipt = json.loads(raw.decode('utf-8'))
        self.assertEqual(receipt['command'][-1], str(non_ascii_path))
        cmd_writes = [kwargs for path_self, kwargs in write_calls if path_self == cmd_path]
        self.assertEqual(cmd_writes, [{'encoding': 'utf-8', 'newline': '\n'}])

    def test_failure_is_propagated_with_both_sanitized_channels_and_outcome(self):
        output = self.root / 'failure'
        environment = {**os.environ, 'PRODUCT_SECRET': 'owned-process-secret'}
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            product_process.run([sys.executable, '-c', 'import os,sys; print(os.environ["PRODUCT_SECRET"]); print("retained stderr",file=sys.stderr);sys.exit(7)'],
                                cwd=self.root, output=output, timeout=5, environment=environment)
        self.assertEqual(7, caught.exception.returncode)
        self.assertEqual('[REDACTED]\n', output.with_suffix('.stdout.txt').read_text())
        self.assertIn('retained stderr', output.with_suffix('.stderr.txt').read_text())
        receipt = json.loads(output.with_suffix('.command.json').read_text())
        self.assertEqual('complete', receipt['cleanup'])
        self.assertFalse(receipt['timedOut'])
        self.assertEqual(7, receipt['exitCode'])

    def _assert_prelaunch_refusal_receipt(self, output: Path, expected_substring: str) -> None:
        self.assertEqual('', output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
        self.assertEqual('', output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
        receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
        self.assertIsNone(receipt['exitCode'])
        self.assertFalse(receipt['timedOut'])
        self.assertEqual('complete', receipt['cleanup'])
        self.assertIsNone(receipt['cleanupError'])
        self.assertIn(expected_substring, receipt['error'])

    def _wait_after_fixture_ready(self, marker: Path):
        original_wait = subprocess.Popen.wait
        awaiting_fixture = True

        def wait(child, timeout=None):
            nonlocal awaiting_fixture
            if awaiting_fixture:
                awaiting_fixture = False
                deadline = time.monotonic() + 10
                while not marker.is_file() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(marker.is_file(), f'Product subprocess fixture did not publish {marker.name}')
            return original_wait(child, timeout=timeout)

        return patch.object(subprocess.Popen, 'wait', wait)

    def test_oversized_diagnostics_are_omitted_without_rereading_retained_files(self):
        output = self.root / 'bounded'
        environment = {**os.environ, 'PRODUCT_SECRET': 'credential-crosses-cap'}
        code = ('import os, sys; sys.stdout.write("x" * 120 + os.environ["PRODUCT_SECRET"]); '
                'sys.stderr.write("y" * 128)')
        read_text = Path.read_text
        temporary_file = tempfile.TemporaryFile

        class CheckedSpool:
            def __init__(self):
                self.stream = temporary_file()

            def __enter__(self):
                self.stream.__enter__()
                return self

            def __exit__(self, *exc):
                return self.stream.__exit__(*exc)

            def __getattr__(self, name):
                return getattr(self.stream, name)

            def read(self, size=-1):
                if not 0 <= size <= 129:
                    raise AssertionError(f'Raw spool read exceeded the capture bound: {size}')
                return self.stream.read(size)

        def guarded_read(path, *args, **kwargs):
            self.assertNotEqual(output.parent, path.parent, 'retained evidence was reread')
            return read_text(path, *args, **kwargs)

        with patch.object(product_process, 'OUTPUT_LIMIT', 128), \
                patch.object(product_process.tempfile, 'TemporaryFile', side_effect=CheckedSpool), \
                patch.object(Path, 'read_text', new=guarded_read):
            result = product_process.run([sys.executable, '-c', code], cwd=self.root, output=output, timeout=5,
                                         environment=environment)
        size = 120 + len(environment['PRODUCT_SECRET'])
        self.assertEqual(f'[Output omitted: {size} bytes exceed the 128-byte limit.]\n', result.stdout)
        self.assertEqual('y' * 128, result.stderr)
        self.assertEqual(result.stdout, output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
        self.assertEqual(result.stderr, output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
        receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
        self.assertEqual({'stdout': size}, receipt['omittedOutputBytes'])
        self.assertIsNone(receipt['error'])

    def test_oversized_machine_output_refuses_success_with_a_retained_receipt(self):
        for channel in ('stdout', 'stderr'):
            with self.subTest(channel=channel):
                output = self.root / channel
                message = 'Product command output required by a caller exceeded the evidence capture limit: ' + channel
                code = f'import sys; sys.{channel}.write("x" * 129)'
                with patch.object(product_process, 'OUTPUT_LIMIT', 128), self.assertRaisesRegex(ValueError, message):
                    product_process.run([sys.executable, '-c', code], cwd=self.root, output=output, timeout=5,
                                        require_complete_output=True)
                receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                self.assertEqual({'omittedOutputBytes': {channel: 129}, 'error': message, 'exitCode': 0},
                                 {key: receipt[key] for key in ('omittedOutputBytes', 'error', 'exitCode')})
                self.assertEqual('[Output omitted: 129 bytes exceed the 128-byte limit.]\n',
                                 output.with_suffix(f'.{channel}.txt').read_text(encoding='utf-8'))
                other = 'stderr' if channel == 'stdout' else 'stdout'
                self.assertEqual('', output.with_suffix(f'.{other}.txt').read_text(encoding='utf-8'))

    def test_timeout_stops_and_reaps_detached_grandchild_while_preserving_foreign_process(self):
        self.assertTrue(sys.platform.startswith('linux'), 'This retained suite runs in the Linux product hook.')
        marker = self.root / 'child.pid'
        ready = self.root / 'parent-ready'
        child_code = (
            'import os,signal,time;from pathlib import Path;'
            'signal.signal(signal.SIGTERM,signal.SIG_IGN);'
            'marker=Path('+repr(str(marker))+');tmp=marker.with_suffix(".tmp");'
            'tmp.write_text(str(os.getpid()),encoding="utf-8");os.replace(tmp,marker);time.sleep(60)'
        )
        parent_code = (
            'import subprocess,sys,time;from pathlib import Path;'
            'subprocess.Popen([sys.executable,"-c",'+repr(child_code)+'],start_new_session=True);'
            'marker=Path('+repr(str(marker))+');'
            'deadline=time.monotonic()+10\n'
            'while not marker.is_file() and time.monotonic()<deadline: time.sleep(.01)\n'
            'if not marker.is_file(): sys.exit(1)\n'
            'print("parent ready",flush=True);Path('+repr(str(ready))+').touch();time.sleep(60)'
        )
        foreign = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'])
        try:
            output = self.root / 'timeout'
            with self._wait_after_fixture_ready(ready), self.assertRaises(subprocess.TimeoutExpired):
                product_process.run([sys.executable, '-c', parent_code], cwd=self.root, output=output, timeout=.2, grace=.2)
            self.assertTrue(marker.is_file())
            with self.assertRaises(ProcessLookupError): os.kill(int(marker.read_text()), 0)
            self.assertIsNone(foreign.poll())
            receipt = json.loads(output.with_suffix('.command.json').read_text())
            self.assertTrue(receipt['timedOut'])
            self.assertEqual('complete', receipt['cleanup'])
            self.assertIsNone(receipt['cleanupError'])
            self.assertIn('parent ready', output.with_suffix('.stdout.txt').read_text())
        finally:
            _clean_fixture_pid(marker)
            foreign.kill(); foreign.wait(timeout=5)

    def test_cleanup_rescans_if_the_kernel_still_has_children(self):
        supervisor = product_process.LinuxTree()
        supervisor.baseline = {}
        child = Mock(pid=31001, returncode=0)
        descendant = 31002
        flags = os.WEXITED | os.WNOHANG | os.WNOWAIT
        with patch.object(supervisor, 'owned', side_effect=[{}, {descendant: '431'}, {}]) as scans, \
                patch.object(supervisor, '_descendant_alive', return_value=True), \
                patch.object(os, 'waitid', side_effect=[None, ChildProcessError()]) as probe, \
                patch.object(os, 'kill') as send, \
                patch.object(os, 'waitpid', return_value=(descendant, 0)) as reap, \
                patch.object(time, 'sleep'):
            supervisor.close(child, grace=1)
        self.assertEqual(3, scans.call_count)
        self.assertEqual([call(os.P_ALL, 0, flags)] * 2, probe.call_args_list)
        send.assert_called_once_with(descendant, product_process.signal.SIGTERM)
        reap.assert_called_once_with(descendant, os.WNOHANG)
        child.wait.assert_called_once_with(timeout=5)

    def test_cleanup_remembers_owned_identity_through_a_scan_omission(self):
        child = Mock(pid=31001, returncode=0)
        descendant = 31002
        for unchanged in (True, False):
            with self.subTest(unchanged=unchanged):
                supervisor = product_process.LinuxTree()
                supervisor.baseline = {}
                previous = {descendant: '431'}
                probes = [ChildProcessError()] if unchanged else [None, ChildProcessError()]
                checks = [True, True, unchanged]
                if unchanged:
                    checks.extend((True, True))
                with patch.object(supervisor, 'owned', side_effect=[previous, {}, {}]), \
                        patch.object(supervisor, '_descendant_alive', side_effect=checks) as same_process, \
                        patch.object(os, 'waitid', side_effect=probes) as probe, \
                        patch.object(os, 'kill') as send, \
                        patch.object(os, 'waitpid', side_effect=[(0, 0), (descendant, 0)]) as reap, \
                        patch.object(time, 'sleep'):
                    supervisor.close(child, grace=1)
                self.assertEqual([call(descendant, '431')] * len(checks), same_process.call_args_list)
                expected_actions = 2 if unchanged else 1
                self.assertEqual([call(descendant, product_process.signal.SIGTERM)] * expected_actions,
                                 send.call_args_list)
                self.assertEqual([call(descendant, os.WNOHANG)] * expected_actions, reap.call_args_list)
                self.assertEqual(len(probes), probe.call_count)

    def test_cleanup_confirms_two_fresh_empty_scans_with_a_live_baseline_child(self):
        supervisor = product_process.LinuxTree(proc_root=_make_fake_proc(self.root))
        baseline_pid = 31002
        supervisor.baseline = {baseline_pid: '431'}
        child = Mock(pid=31001, returncode=0)
        flags = os.WEXITED | os.WNOHANG | os.WNOWAIT
        with patch.object(supervisor, 'owned', return_value={}) as scans, \
                patch.object(supervisor, '_visible_descendant_identity', return_value='431'), \
                patch.object(os, 'waitid', return_value=None) as probe, patch.object(os, 'kill') as send, \
                patch.object(os, 'waitpid') as reap, patch.object(time, 'sleep'):
            supervisor.close(child, grace=1)
        self.assertEqual(2, scans.call_count)
        all_children = call(os.P_ALL, 0, flags)
        one_baseline_child = call(os.P_PID, baseline_pid, flags)
        self.assertEqual([all_children, one_baseline_child, one_baseline_child] * 2, probe.call_args_list)
        send.assert_not_called()
        reap.assert_not_called()
        child.wait.assert_called_once_with(timeout=5)

    def test_cleanup_recovers_an_owned_child_whose_pid_was_on_the_baseline(self):
        supervisor = product_process.LinuxTree(proc_root=_make_fake_proc(self.root))
        baseline_pid = 31002
        supervisor.baseline = {baseline_pid: '431'}
        child = Mock(pid=31001, returncode=0)
        flags = os.WEXITED | os.WNOHANG | os.WNOWAIT
        probes = [None, None, None, ChildProcessError()]
        with patch.object(supervisor, 'owned', return_value={}) as scans, \
                patch.object(supervisor, '_visible_descendant_identity', return_value='432'), \
                patch.object(os, 'waitid', side_effect=probes) as probe, patch.object(os, 'kill') as send, \
                patch.object(os, 'waitpid', return_value=(baseline_pid, 0)) as reap, patch.object(time, 'sleep'):
            supervisor.close(child, grace=1)
        self.assertEqual(2, scans.call_count)
        all_children = call(os.P_ALL, 0, flags)
        previous_pid = call(os.P_PID, baseline_pid, flags)
        self.assertEqual([all_children, previous_pid, previous_pid, all_children], probe.call_args_list)
        send.assert_called_once_with(baseline_pid, product_process.signal.SIGTERM)
        reap.assert_called_once_with(baseline_pid, os.WNOHANG)

    def test_cleanup_finds_an_omitted_direct_child_without_reaping_the_baseline(self):
        marker = self.root / 'adopted.pid'
        spawn_detached = (
            'import subprocess,sys\nfrom pathlib import Path\n'
            'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"], start_new_session=True)\n'
            'Path(sys.argv[1]).write_text(str(child.pid),encoding="utf-8")\n'
        )
        foreign = subprocess.Popen([sys.executable, '-c', 'raise SystemExit(37)'])
        try:
            flags = os.WEXITED | os.WNOHANG | os.WNOWAIT
            ready_by = time.monotonic() + 5
            while (unreaped := os.waitid(os.P_PID, foreign.pid, flags)) is None and time.monotonic() < ready_by:
                time.sleep(.01)
            self.assertIsNotNone(unreaped)
            self.assertEqual(37, unreaped.si_status)
            supervisor = _prepared_linux_tree()
            tracked = None
            leader = None
            try:
                self.assertIn(foreign.pid, supervisor.baseline)
                leader = subprocess.Popen([sys.executable, '-c', spawn_detached, str(marker)])
                self.assertEqual(0, leader.wait(timeout=5))
                adopted = int(marker.read_text(encoding='utf-8'))
                identity = supervisor._visible_descendant_identity(adopted)
                self.assertIsNotNone(identity)
                tracked = adopted, identity
                with patch.object(supervisor, '_read_self_children', return_value=set()):
                    supervisor.close(leader, grace=.5)
                self.assertFalse(supervisor._process_exists(adopted))
                self.assertEqual(unreaped, os.waitid(os.P_PID, foreign.pid, flags))
                self.assertEqual(37, foreign.wait(timeout=5))
            finally:
                try:
                    if leader is not None:
                        if leader.poll() is None:
                            leader.kill()
                        leader.wait(timeout=5)
                    if tracked is not None and supervisor._descendant_alive(*tracked):
                        pid, identity = tracked
                        os.waitid(os.P_PID, pid, flags)
                        if supervisor._descendant_alive(pid, identity):
                            os.kill(pid, product_process.signal.SIGKILL)
                        reap_by = time.monotonic() + 5
                        while os.waitpid(pid, os.WNOHANG)[0] == 0:
                            self.assertLess(time.monotonic(), reap_by)
                            time.sleep(.01)
                finally:
                    supervisor.restore()
        finally:
            if foreign.poll() is None:
                foreign.kill()
            foreign.wait(timeout=5)

    def test_cleanup_enforces_deadline_before_accepting_or_acting_on_a_probe(self):
        for result in ((True, False, {}), (False, False, {31002: '431'})):
            with self.subTest(result=result):
                supervisor = product_process.LinuxTree()
                child = Mock(pid=31001, returncode=0)
                with patch.object(supervisor, 'owned', return_value={}), \
                        patch.object(supervisor, '_cleanup_probe', return_value=result) as probe, \
                        patch.object(supervisor, '_descendant_alive', return_value=True), \
                        patch.object(os, 'kill') as send, patch.object(os, 'waitpid') as reap, \
                        patch.object(time, 'sleep') as sleep, patch.object(time, 'monotonic', side_effect=[0, 0, 6, 6]):
                    with self.assertRaisesRegex(RuntimeError, 'Owned product descendants did not stop within cleanup grace'):
                        supervisor.close(child, grace=0)
                probe.assert_called_once_with(5)
                send.assert_not_called()
                reap.assert_not_called()
                sleep.assert_not_called()
                child.wait.assert_not_called()

    def test_cleanup_probe_error_retains_a_failed_command_receipt(self):
        output = self.root / 'probe-failure'
        with patch.object(os, 'waitid', side_effect=PermissionError(errno.EPERM, 'waitid unavailable')), \
                self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed') as caught:
            product_process.run([sys.executable, '-c', 'print("completed")'], cwd=self.root, output=output, timeout=5)
        self.assertIn('Cannot confirm Linux process cleanup through waitid', str(caught.exception.__cause__))
        receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
        self.assertEqual('failed', receipt['cleanup'])
        self.assertEqual(0, receipt['exitCode'])
        self.assertEqual('completed\n', output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
        self.assertIn('waitid unavailable', receipt['cleanupError'])

    def test_unavailable_linux_child_list_refuses_before_launch_without_orphans(self):
        self.assertTrue(sys.platform.startswith('linux'))
        fake_proc = _make_fake_proc(self.root / 'no-children', include_children=False)
        marker = self.root / 'must-not-run'
        output = self.root / 'unsupported' / 'check'
        command = [
            sys.executable, '-c',
            'from pathlib import Path; import sys; Path(sys.argv[1]).write_text("launched")',
            str(marker),
        ]
        before = _linux_subreaper_state()
        with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
            with self.assertRaises(RuntimeError) as caught:
                product_process.run(command, cwd=self.root, output=output, timeout=5)
        self.assertIn('Unsupported Linux process supervision', str(caught.exception))
        self.assertIn('CONFIG_PROC_CHILDREN', str(caught.exception))
        self.assertIn('children', str(caught.exception))
        popen_spy.assert_not_called()
        self.assertFalse(marker.exists())
        self.assertEqual(before, _linux_subreaper_state())
        self._assert_prelaunch_refusal_receipt(output, 'Unsupported Linux process supervision')

    def test_unavailable_linux_stat_or_subreaper_refuses_before_launch_and_restores_state(self):
        self.assertTrue(sys.platform.startswith('linux'))
        before = _linux_subreaper_state()
        command = [sys.executable, '-c', 'print("must not launch")']

        with self.subTest('missing stat'):
            fake_proc = _make_fake_proc(self.root / 'no-stat', include_stat=False)
            output = self.root / 'no-stat-out'
            with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*stat'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'Unsupported Linux process supervision')

        with self.subTest('missing task directory'):
            fake_proc = _make_fake_proc(self.root / 'no-task', include_task=False)
            output = self.root / 'no-task-out'
            with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*task directory'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'task directory')

        with self.subTest('mismatched /proc/self symlink'):
            fake_proc = _make_fake_proc(self.root / 'bad-self-link')
            (fake_proc / 'self').symlink_to('999999')
            output = self.root / 'bad-self-out'
            with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*resolves to PID 999999'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'resolves to PID 999999')

        with self.subTest('malformed stat, wrong pid prefix, truncated or non-numeric starttime'):
            pid = os.getpid()
            for label, stat_text, pattern in (
                ('missing paren', f'{pid} (broken', r'malformed process stat'),
                ('wrong pid prefix', '999999 (python3) S ' + '0 ' * 20, r'malformed process stat'),
                ('truncated fields', f'{pid} (python3) S 1 2 3\n', r'missing start time'),
                ('non-numeric starttime', f'{pid} (python3) S ' + '0 ' * 18 + 'abc\n', r'missing start time'),
            ):
                fake_proc = _make_fake_proc(self.root / f'bad-stat-{label.replace(" ", "-")}', stat_text=stat_text)
                output = self.root / f'bad-stat-{label.replace(" ", "-")}-out'
                with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                        patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                    with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*' + pattern):
                        product_process.run(command, cwd=self.root, output=output, timeout=5)
                popen_spy.assert_not_called()
                self.assertEqual(before, _linux_subreaper_state())
                self._assert_prelaunch_refusal_receipt(output, 'Unsupported Linux process supervision')

        with self.subTest('non-UTF-8 comm bytes in stat are parsed safely'):
            pid = os.getpid()
            fake_proc = _make_fake_proc(self.root / 'non-utf8-comm')
            raw_stat = f'{pid} ('.encode('ascii') + b'\xff\xfeproc' + b') S ' + b'0 ' * 18 + b'7654321 0\n'
            (fake_proc / str(pid) / 'stat').write_bytes(raw_stat)
            supervisor = _prepared_linux_tree(fake_proc)
            try:
                self.assertEqual('7654321', supervisor.identity(pid))
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('malformed or non-positive children tokens are refused before launch'):
            for label, payload in (
                ('zero', b'0\n'),
                ('negative', b'-1\n'),
                ('non-ascii-digits', '١٢٣\n'.encode('utf-8')),
                ('non-utf8', b'\xff\xfe\n'),
                ('non-numeric', b'notapid\n'),
            ):
                fake_proc = _make_fake_proc(self.root / f'bad-children-{label}')
                tid = threading.get_native_id()
                (fake_proc / str(os.getpid()) / 'task' / str(tid) / 'children').write_bytes(payload)
                output = self.root / f'bad-children-{label}-out'
                with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                        patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                    with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*child list'):
                        product_process.run(command, cwd=self.root, output=output, timeout=5)
                popen_spy.assert_not_called()
                self.assertEqual(before, _linux_subreaper_state())
                self._assert_prelaunch_refusal_receipt(output, 'child list')

        with self.subTest('live sibling thread missing children refuses before launch'):
            fake_proc = _make_fake_proc(self.root / 'prelaunch-sibling-missing')
            (fake_proc / str(os.getpid()) / 'task' / '777771').mkdir(parents=True)
            output = self.root / 'prelaunch-sibling-out'
            with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*777771/children'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, '777771/children')

        with self.subTest('libc without prctl symbol refuses before launch'):
            output = self.root / 'no-prctl-out'
            with patch.object(product_process.ctypes, 'CDLL', return_value=object()), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*prctl'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'prctl')

        with self.subTest('prctl initial get fails'):
            class FailingGetPrctl:
                def prctl(self, option, arg2, arg3, arg4, arg5):
                    ctypes.set_errno(1)
                    return -1

            output = self.root / 'prctl-get-fail-out'
            with patch.object(product_process.ctypes, 'CDLL', return_value=FailingGetPrctl()), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(OSError, r'Unsupported Linux process supervision.*PR_GET_CHILD_SUBREAPER'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'PR_GET_CHILD_SUBREAPER')

        with self.subTest('prctl initial get succeeds without exposing the previous state'):
            class UndisclosedStatePrctl:
                def prctl(self, option, argument, *unused):
                    if option != 37:
                        raise AssertionError('Subreaper state must be known before changing it.')
                    return 0

            output = self.root / 'prctl-no-previous-state'
            with patch.object(product_process.ctypes, 'CDLL', return_value=UndisclosedStatePrctl()), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*query PR_GET_CHILD_SUBREAPER'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'query PR_GET_CHILD_SUBREAPER')

        with self.subTest('prctl set fails'):
            class FailingPrctl:
                def prctl(self, option, arg2, arg3, arg4, arg5):
                    if option == 37:
                        arg2._obj.value = 0
                        return 0
                    ctypes.set_errno(1)
                    return -1

            output = self.root / 'prctl-fail-out'
            with patch.object(product_process.ctypes, 'CDLL', return_value=FailingPrctl()), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(OSError, r'Unsupported Linux process supervision.*PR_SET_CHILD_SUBREAPER'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'PR_SET_CHILD_SUBREAPER')

        with self.subTest('prctl confirmation get fails and restores prior state'):
            class FailingConfirmPrctl:
                def __init__(self):
                    self.calls = []
                    self.get_count = 0
                def prctl(self, option, arg2, arg3, arg4, arg5):
                    self.calls.append(option)
                    if option == 37:
                        self.get_count += 1
                        if self.get_count == 2:
                            ctypes.set_errno(1)
                            return -1
                        arg2._obj.value = 0
                    return 0

            stub = FailingConfirmPrctl()
            output = self.root / 'prctl-confirm-fail-out'
            with patch.object(product_process.ctypes, 'CDLL', return_value=stub), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(OSError, r'Unsupported Linux process supervision.*confirm PR_GET_CHILD_SUBREAPER'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual([37, 36, 37, 36, 37], stub.calls)
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'confirm PR_GET_CHILD_SUBREAPER')

        with self.subTest('prctl set appears ignored by kernel'):
            class IgnoredSubreaperPrctl:
                def __init__(self):
                    self.calls = []
                def prctl(self, option, arg2, arg3, arg4, arg5):
                    self.calls.append(option)
                    if option == 37:
                        arg2._obj.value = 0
                    return 0

            stub = IgnoredSubreaperPrctl()
            output = self.root / 'prctl-ignored-out'
            with patch.object(product_process.ctypes, 'CDLL', return_value=stub), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*did not take effect'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual([37, 36, 37, 36, 37], stub.calls)
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'did not take effect')

        with self.subTest('baseline failure after enabling subreaper restores prior prctl state'):
            original_read = product_process.LinuxTree._read_self_children
            calls = {'count': 0}

            def fail_on_baseline(tree_self, self_pid, *, phase):
                calls['count'] += 1
                if calls['count'] == 2:
                    raise RuntimeError('Unsupported Linux process supervision: child list vanished during baseline.')
                return original_read(tree_self, self_pid, phase=phase)

            output = self.root / 'baseline-fail-out'
            with patch.object(product_process.LinuxTree, '_read_self_children', new=fail_on_baseline), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'vanished during baseline'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, 'vanished during baseline')

    def test_lost_supervisor_child_list_during_cleanup_reports_failure(self):
        self.assertTrue(sys.platform.startswith('linux'))
        before = _linux_subreaper_state()
        broken_proc = _make_fake_proc(self.root / 'broken-cleanup', include_children=False)
        original_close = product_process.LinuxTree.close

        def lose_visibility_in_close(tree_self, child, grace):
            tree_self.proc_root = broken_proc
            return original_close(tree_self, child, grace)

        with self.subTest('timed-out check kills direct child and process group and retains receipt'):
            marker = self.root / 'timed-out.pid'
            member_marker = self.root / 'pg-member.pid'
            output = self.root / 'lost-cleanup-timeout'
            member_code = (
                'import os,time;from pathlib import Path;'
                'm=Path('+repr(str(member_marker))+');t=m.with_suffix(".tmp");'
                't.write_text(str(os.getpid()),encoding="utf-8");os.replace(t,m);time.sleep(60)'
            )
            parent_code = (
                'import os,subprocess,sys,time;from pathlib import Path;'
                'subprocess.Popen([sys.executable,"-c",'+repr(member_code)+']);'
                'mm=Path('+repr(str(member_marker))+');deadline=time.monotonic()+10\n'
                'while not mm.is_file() and time.monotonic()<deadline: time.sleep(.01)\n'
                'if not mm.is_file(): sys.exit(1)\n'
                'm=Path('+repr(str(marker))+');t=m.with_suffix(".tmp");'
                't.write_text(str(os.getpid()),encoding="utf-8");os.replace(t,m);time.sleep(60)'
            )
            try:
                with patch.object(product_process.LinuxTree, 'close', new=lose_visibility_in_close), \
                        self._wait_after_fixture_ready(marker):
                    with self.assertRaises(RuntimeError) as caught:
                        product_process.run(
                            [sys.executable, '-c', parent_code],
                            cwd=self.root, output=output, timeout=.2, grace=0.1,
                        )
                self.assertIn('Product process cleanup failed', str(caught.exception))
                self.assertIsInstance(caught.exception.__cause__, RuntimeError)
                self.assertIn('Lost Linux process ownership visibility during cleanup', str(caught.exception.__cause__))
                self.assertIn('children', str(caught.exception.__cause__))
                self.assertTrue(marker.is_file())
                self.assertTrue(member_marker.is_file())
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(marker.read_text(encoding='utf-8')), 0)
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(member_marker.read_text(encoding='utf-8')), 0)
                receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                self.assertIsNotNone(receipt['exitCode'])
                self.assertTrue(receipt['timedOut'])
                self.assertIn('timed out', receipt['error'])
                self.assertEqual('failed', receipt['cleanup'])
                self.assertIn('Lost Linux process ownership visibility during cleanup', receipt['cleanupError'])
                self.assertEqual(before, _linux_subreaper_state())
            finally:
                for path in (marker, member_marker):
                    _clean_fixture_pid(path)

        with self.subTest('normal exit still checks cleanup visibility'):
            output = self.root / 'lost-cleanup-normal'
            with patch.object(product_process.LinuxTree, 'close', new=lose_visibility_in_close), \
                    patch.object(product_process.os, 'killpg') as killpg:
                with self.assertRaises(RuntimeError) as caught:
                    product_process.run([sys.executable, '-c', 'print("done")'], cwd=self.root, output=output, timeout=5)
            killpg.assert_not_called()
            self.assertIn('Product process cleanup failed', str(caught.exception))
            receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
            self.assertEqual(0, receipt['exitCode'])
            self.assertFalse(receipt['timedOut'])
            self.assertEqual('failed', receipt['cleanup'])
            self.assertIn('Lost Linux process ownership visibility during cleanup', receipt['cleanupError'])
            self.assertEqual(before, _linux_subreaper_state())

    def test_group_signal_failure_still_terminates_and_reaps_direct_child(self):
        broken_proc = _make_fake_proc(self.root / 'group-signal-denied', include_children=False)
        original_close = product_process.LinuxTree.close
        command = [sys.executable, '-c', 'import time; time.sleep(60)']
        output = self.root / 'group-signal'
        before = _linux_subreaper_state()
        children = []

        def lose_supervisor_visibility(supervisor, child, grace):
            children.append(child)
            supervisor.proc_root = broken_proc
            return original_close(supervisor, child, grace)

        try:
            with patch.object(product_process.LinuxTree, 'close', lose_supervisor_visibility), \
                    patch.object(product_process.os, 'killpg', side_effect=PermissionError(errno.EPERM, 'group signal denied')):
                with self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed'):
                    product_process.run(command, cwd=self.root, output=output, timeout=.1)
            self.assertEqual(1, len(children))
            self.assertEqual(-product_process.signal.SIGKILL, children[0].returncode)
            with self.assertRaises(ProcessLookupError):
                os.kill(children[0].pid, 0)
            receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
            self.assertEqual(command, receipt['command'])
            self.assertEqual(-product_process.signal.SIGKILL, receipt['exitCode'])
            self.assertEqual(.1, receipt['timeoutSeconds'])
            self.assertTrue(receipt['timedOut'])
            self.assertIn('timed out', receipt['error'])
            self.assertEqual('failed', receipt['cleanup'])
            self.assertIn('cannot read child list', receipt['cleanupError'])
            self.assertIn('group signal denied', receipt['cleanupError'])
            self.assertEqual('', output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
            self.assertEqual('', output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
            self.assertEqual(before, _linux_subreaper_state())
        finally:
            for child in children:
                child.kill()
                child.wait(timeout=5)

    def test_cleanup_detects_disappearing_task_and_stat_for_live_child(self):
        command = [sys.executable, '-c', 'import time; time.sleep(60)']
        output = self.root / 'temporarily-hidden-child'
        original_list = Path.iterdir
        original_read = Path.read_bytes
        original_popen = subprocess.Popen
        before = _linux_subreaper_state()
        children = []
        lost_tasks = False
        lost_stat = False

        def spawn(*args, **kwargs):
            child = original_popen(*args, **kwargs)
            children.append(child)
            return child

        def list_tasks(path):
            nonlocal lost_tasks
            if children and not lost_tasks and path == Path('/proc', str(children[0].pid), 'task'):
                lost_tasks = True
                raise FileNotFoundError(errno.ENOENT, 'temporarily hidden task directory')
            return original_list(path)

        def read_stat(path):
            nonlocal lost_stat
            if lost_tasks and not lost_stat and path == Path('/proc', str(children[0].pid), 'stat'):
                self.assertIsNone(children[0].poll())
                lost_stat = True
                raise FileNotFoundError(errno.ENOENT, 'temporarily hidden stat')
            return original_read(path)

        try:
            with patch.object(product_process.subprocess, 'Popen', side_effect=spawn), \
                    patch.object(Path, 'iterdir', list_tasks), patch.object(Path, 'read_bytes', read_stat):
                with self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed'):
                    product_process.run(command, cwd=self.root, output=output, timeout=.1)
            self.assertTrue(lost_stat)
            self.assertEqual(-product_process.signal.SIGKILL, children[0].returncode)
            receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
            self.assertEqual(command, receipt['command'])
            self.assertEqual(-product_process.signal.SIGKILL, receipt['exitCode'])
            self.assertEqual(.1, receipt['timeoutSeconds'])
            self.assertTrue(receipt['timedOut'])
            self.assertIn('timed out', receipt['error'])
            self.assertEqual('failed', receipt['cleanup'])
            self.assertIn(f'cannot observe live descendant {children[0].pid}', receipt['cleanupError'])
            self.assertEqual('', output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
            self.assertEqual('', output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
            self.assertEqual(before, _linux_subreaper_state())
        finally:
            for child in children:
                child.kill()
                child.wait(timeout=5)

    def test_hidden_live_sibling_thread_refuses_before_launch(self):
        stop = threading.Event()
        sibling = threading.Thread(target=stop.wait)
        sibling.start()
        try:
            fake_proc = _make_fake_proc(self.root / 'hidden-live-sibling')
            hidden = fake_proc / str(os.getpid()) / 'task' / str(sibling.native_id)
            hidden.mkdir()
            original_read = Path.read_bytes
            command = [sys.executable, '-c', 'print("must not launch")']
            output = self.root / 'sibling'
            before = _linux_subreaper_state()

            def read_child_list(path):
                if path == hidden / 'children':
                    hidden.rmdir()
                    raise FileNotFoundError(errno.ENOENT, 'temporarily hidden thread directory')
                return original_read(path)

            with patch.object(product_process.LinuxTree, 'PROC_ROOT', fake_proc), \
                    patch.object(Path, 'read_bytes', read_child_list), \
                    patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                with self.assertRaisesRegex(RuntimeError, r'Unsupported Linux process supervision.*child list'):
                    product_process.run(command, cwd=self.root, output=output, timeout=5)
            popen_spy.assert_not_called()
            self.assertTrue(sibling.is_alive())
            self.assertEqual(before, _linux_subreaper_state())
            self._assert_prelaunch_refusal_receipt(output, f'{sibling.native_id}/children')
        finally:
            stop.set()
            sibling.join()

    def test_cleanup_rejects_a_hidden_thread_of_a_live_descendant(self):
        marker = self.root / 'descendant-ready'
        output = self.root / 'hidden-descendant-thread'
        fake_proc = _make_fake_proc(self.root / 'hidden-descendant')
        code = (
            'import os,threading,time;from pathlib import Path;'
            'worker=threading.Thread(target=time.sleep,args=(60,),daemon=True);worker.start();'
            f'marker=Path({str(marker)!r});temporary=marker.with_suffix(".tmp");'
            'temporary.write_text(f"{os.getpid()} {worker.native_id}");os.replace(temporary,marker);time.sleep(60)'
        )
        command = [sys.executable, '-c', code]
        original_read = Path.read_bytes
        original_close = product_process.LinuxTree.close
        hidden_thread = None
        before = _linux_subreaper_state()

        def lose_descendant_visibility(supervisor, child, grace):
            nonlocal hidden_thread
            pid, tid = marker.read_text(encoding='utf-8').split()
            task = fake_proc / pid / 'task'
            leader = task / pid
            leader.mkdir(parents=True)
            (leader / 'children').write_bytes(b'')
            (fake_proc / pid / 'stat').write_bytes(original_read(Path('/proc', pid, 'stat')))
            hidden_thread = task / tid
            hidden_thread.mkdir()
            supervisor.proc_root = fake_proc
            return original_close(supervisor, child, grace)

        def read_child_list(path):
            if hidden_thread is not None and path == hidden_thread / 'children':
                hidden_thread.rmdir()
                raise FileNotFoundError(errno.ENOENT, 'temporarily hidden thread child list')
            return original_read(path)

        with patch.object(Path, 'read_bytes', read_child_list), \
                patch.object(product_process.LinuxTree, 'close', lose_descendant_visibility), \
                self._wait_after_fixture_ready(marker):
            with self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed'):
                product_process.run(command, cwd=self.root, output=output, timeout=.1)
        self.assertIsNotNone(hidden_thread)
        receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
        self.assertEqual(command, receipt['command'])
        self.assertEqual(-product_process.signal.SIGKILL, receipt['exitCode'])
        self.assertEqual(.1, receipt['timeoutSeconds'])
        self.assertTrue(receipt['timedOut'])
        self.assertIn('timed out', receipt['error'])
        self.assertEqual('failed', receipt['cleanup'])
        self.assertIn(f'{hidden_thread}/children unavailable for live descendant', receipt['cleanupError'])
        self.assertEqual('', output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
        self.assertEqual('', output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))
        self.assertEqual(before, _linux_subreaper_state())

    def test_failed_subreaper_restoration_is_recorded_at_each_exit(self):
        before = _linux_subreaper_state()
        original_scan = product_process.LinuxTree._read_self_children
        normal = [sys.executable, '-c', 'print("done")']
        missing = [str(self.root / 'missing-command')]
        for stage, command, exit_code, error_part, additional_cleanup_error, stdout in (
            ('pre-launch', normal, None, 'simulated baseline failure', None, ''),
            ('failed-launch', missing, None, 'missing-command', None, ''),
            ('normal-exit', normal, 0, None, None, 'done\n'),
            ('cleanup-failure', normal, 0, None, 'simulated cleanup visibility loss', 'done\n'),
            ('ignored-restore', normal, 0, None, None, 'done\n'),
        ):
            with self.subTest(stage=stage):
                prctl = _RejectingRestorePrctl(ignore_restore=stage == 'ignored-restore')
                output = self.root / stage

                def scan(supervisor, pid, *, phase):
                    if stage == 'pre-launch' and prctl.state == 1:
                        raise RuntimeError('simulated baseline failure')
                    if stage == 'cleanup-failure' and phase == 'cleanup':
                        raise RuntimeError(additional_cleanup_error)
                    return original_scan(supervisor, pid, phase=phase)

                with patch.object(product_process.ctypes, 'CDLL', return_value=prctl), \
                        patch.object(product_process.LinuxTree, '_read_self_children', scan), \
                        patch.object(product_process.subprocess, 'Popen', wraps=subprocess.Popen) as popen_spy:
                    with self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed'):
                        product_process.run(command, cwd=self.root, output=output, timeout=5)
                self.assertEqual(0 if stage == 'pre-launch' else 1, popen_spy.call_count)
                self.assertEqual(1, prctl.restore_attempts)
                self.assertEqual(1, prctl.state)
                self.assertEqual(before, _linux_subreaper_state())
                receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                self.assertEqual(command, receipt['command'])
                self.assertEqual(exit_code, receipt['exitCode'])
                self.assertEqual(5, receipt['timeoutSeconds'])
                self.assertFalse(receipt['timedOut'])
                if error_part is None:
                    self.assertIsNone(receipt['error'])
                else:
                    self.assertIn(error_part, receipt['error'])
                self.assertEqual('failed', receipt['cleanup'])
                self.assertIn('Cannot restore PR_SET_CHILD_SUBREAPER', receipt['cleanupError'])
                if additional_cleanup_error:
                    self.assertIn(additional_cleanup_error, receipt['cleanupError'])
                self.assertEqual(stdout, output.with_suffix('.stdout.txt').read_text(encoding='utf-8'))
                self.assertEqual('', output.with_suffix('.stderr.txt').read_text(encoding='utf-8'))

    def test_lost_descendant_visibility_during_cleanup_and_vanished_process_tolerance(self):
        self.assertTrue(sys.platform.startswith('linux'))
        before = _linux_subreaper_state()
        descendant_pid = 999991
        fake_stat = f'{descendant_pid} (worker) S ' + '0 ' * 18 + '123456 0 0\n'

        class FakeLiveChild:
            pid = descendant_pid
            returncode = None
            def poll(self): return None

        with self.subTest('supervisor stat missing during cleanup raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'self-no-stat-cleanup', children_text='')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                (proc_root / str(os.getpid()) / 'stat').unlink()
                with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*supervisor identity'):
                    supervisor.owned(FakeLiveChild())
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('live sibling thread missing children raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'sibling-no-children', children_text='')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                (proc_root / str(os.getpid()) / 'task' / '777777').mkdir(parents=True)
                with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*777777/children'):
                    supervisor._read_self_children(os.getpid(), phase='cleanup')
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('live descendant empty task dir raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'desc-empty-task', children_text=str(descendant_pid))
            desc_dir = proc_root / str(descendant_pid)
            (desc_dir / 'task').mkdir(parents=True)
            (desc_dir / 'stat').write_text(fake_stat, encoding='utf-8')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*no readable child lists'):
                    supervisor.owned(FakeLiveChild())
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('permission denied reading descendant stat, task dir, or children raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'desc-perm', children_text=str(descendant_pid))
            desc_dir = proc_root / str(descendant_pid)
            (desc_dir / 'task' / str(descendant_pid)).mkdir(parents=True)
            (desc_dir / 'stat').write_text(fake_stat, encoding='utf-8')
            (desc_dir / 'task' / str(descendant_pid) / 'children').write_text('', encoding='utf-8')
            supervisor = _prepared_linux_tree(proc_root)
            original_read_bytes = Path.read_bytes
            original_iterdir = Path.iterdir
            try:
                def deny_descendant_children(path_self, *args, **kwargs):
                    if path_self == desc_dir / 'task' / str(descendant_pid) / 'children':
                        raise PermissionError(13, 'Permission denied', str(path_self))
                    return original_read_bytes(path_self, *args, **kwargs)

                with patch.object(Path, 'read_bytes', new=deny_descendant_children):
                    with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*cannot read'):
                        supervisor.owned(FakeLiveChild())

                def deny_descendant_stat(path_self, *args, **kwargs):
                    if path_self == desc_dir / 'stat':
                        raise PermissionError(13, 'Permission denied', str(path_self))
                    return original_read_bytes(path_self, *args, **kwargs)

                with patch.object(Path, 'read_bytes', new=deny_descendant_stat):
                    with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*cannot read'):
                        supervisor.owned(FakeLiveChild())

                def deny_descendant_task_dir(path_self, *args, **kwargs):
                    if path_self == desc_dir / 'task':
                        raise PermissionError(13, 'Permission denied', str(path_self))
                    return original_iterdir(path_self, *args, **kwargs)

                with patch.object(Path, 'iterdir', new=deny_descendant_task_dir):
                    with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*cannot list task directory'):
                        supervisor.owned(FakeLiveChild())
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('live descendant missing children file raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'desc-missing-list', children_text=str(descendant_pid))
            desc_dir = proc_root / str(descendant_pid)
            (desc_dir / 'task' / str(descendant_pid)).mkdir(parents=True)
            (desc_dir / 'task' / str(descendant_pid) / 'children').write_text('', encoding='utf-8')
            (desc_dir / 'task' / str(descendant_pid + 1)).mkdir(parents=True)
            (desc_dir / 'stat').write_text(fake_stat, encoding='utf-8')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                with self.assertRaisesRegex(
                    RuntimeError,
                    r'Lost Linux process ownership visibility during cleanup: child list .* unavailable',
                ):
                    supervisor.owned(FakeLiveChild())
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('live descendant missing task dir raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'desc-no-task', children_text=str(descendant_pid))
            desc_dir = proc_root / str(descendant_pid)
            desc_dir.mkdir(parents=True)
            (desc_dir / 'stat').write_text(fake_stat, encoding='utf-8')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*task directory'):
                    supervisor.owned(FakeLiveChild())
                with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*task directory'):
                    supervisor.children(descendant_pid, expected_identity='123456')
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('live direct child missing stat raises visibility loss'):
            proc_root = _make_fake_proc(self.root / 'child-no-stat', children_text='')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                with self.assertRaisesRegex(RuntimeError, r'Lost Linux process ownership visibility during cleanup.*cannot observe live child'):
                    supervisor.owned(FakeLiveChild())
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('live non-direct descendant missing stat raises visibility loss'):
            live_other = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'])
            try:
                proc_root = _make_fake_proc(self.root / 'live-desc-no-stat', children_text='')
                supervisor = _prepared_linux_tree(proc_root)
                try:
                    (proc_root / str(os.getpid()) / 'task' / str(threading.get_native_id()) / 'children').write_text(
                        str(live_other.pid), encoding='utf-8'
                    )
                    class ExitedRoot:
                        pid = descendant_pid
                        returncode = 0
                        def poll(self): return 0
                    with self.assertRaisesRegex(
                        RuntimeError,
                        rf'Lost Linux process ownership visibility during cleanup: cannot observe live descendant {live_other.pid}',
                    ):
                        supervisor.owned(ExitedRoot())
                    with patch.object(product_process.os, 'kill', side_effect=PermissionError(1, 'Operation not permitted')):
                        with self.assertRaisesRegex(
                            RuntimeError,
                            rf'Lost Linux process ownership visibility during cleanup: cannot observe live descendant {live_other.pid}',
                        ):
                            supervisor.owned(ExitedRoot())
                finally:
                    supervisor.restore()
            finally:
                live_other.kill(); live_other.wait(timeout=5)
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('descendant exiting mid-children scan is tolerated without false failure'):
            proc_root = _make_fake_proc(self.root / 'desc-vanished-mid-scan', children_text='')
            desc_dir = proc_root / str(descendant_pid)
            (desc_dir / 'task' / str(descendant_pid)).mkdir(parents=True)
            (desc_dir / 'stat').write_text(fake_stat, encoding='utf-8')
            supervisor = _prepared_linux_tree(proc_root)
            original_iterdir = Path.iterdir
            original_read_bytes = Path.read_bytes
            try:
                (proc_root / str(os.getpid()) / 'task' / str(threading.get_native_id()) / 'children').write_text(
                    str(descendant_pid), encoding='utf-8'
                )
                class FakeExitedChild:
                    pid = descendant_pid
                    returncode = 0
                    def poll(self): return 0

                # Branch 1: descendant exits right as task_dir is listed.
                def vanish_on_iterdir(path_self, *args, **kwargs):
                    if path_self == desc_dir / 'task':
                        (desc_dir / 'stat').unlink()
                        raise FileNotFoundError(2, 'No such file or directory', str(path_self))
                    return original_iterdir(path_self, *args, **kwargs)

                with patch.object(Path, 'iterdir', new=vanish_on_iterdir):
                    self.assertEqual({descendant_pid: '123456'}, supervisor.owned(FakeExitedChild()))
                self.assertEqual(set(), supervisor.children(descendant_pid, expected_identity='123456'))

                # Branch 2: descendant exits right as its thread's children file is read.
                (desc_dir / 'stat').write_text(fake_stat, encoding='utf-8')
                def vanish_on_children_read(path_self, *args, **kwargs):
                    if path_self == desc_dir / 'task' / str(descendant_pid) / 'children':
                        (desc_dir / 'stat').unlink()
                        raise FileNotFoundError(2, 'No such file or directory', str(path_self))
                    return original_read_bytes(path_self, *args, **kwargs)

                with patch.object(Path, 'read_bytes', new=vanish_on_children_read):
                    self.assertEqual(set(), supervisor.children(descendant_pid, expected_identity='123456'))
                self.assertEqual({}, supervisor.owned(FakeExitedChild()))
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('concurrently exited sibling thread is tolerated without false failure'):
            proc_root = _make_fake_proc(self.root / 'vanished-thread', children_text='')
            supervisor = _prepared_linux_tree(proc_root)
            try:
                exited_tid_dir = proc_root / str(os.getpid()) / 'task' / '888888'
                exited_tid_dir.mkdir(parents=True)
                original_read_bytes = Path.read_bytes

                def disappear_on_read(path_self, *args, **kwargs):
                    if path_self == exited_tid_dir / 'children':
                        exited_tid_dir.rmdir()
                        raise FileNotFoundError(2, 'No such file or directory', str(path_self))
                    return original_read_bytes(path_self, *args, **kwargs)

                with patch.object(Path, 'read_bytes', new=disappear_on_read):
                    self.assertEqual(set(), supervisor._read_self_children(os.getpid(), phase='cleanup'))
            finally:
                supervisor.restore()
            self.assertEqual(before, _linux_subreaper_state())

    def test_owned_rechecks_descendant_identity_after_successful_child_list_read(self):
        descendant_pid, nested_pid = 999991, 999992

        class ExitedRoot:
            pid = 999990
            returncode = 0

        def stat_record(pid, identity):
            return f'{pid} (worker) S ' + '0 ' * 18 + f'{identity} 0 0\n'

        def write_process(root, pid, identity, children):
            process_dir = root / str(pid)
            thread_dir = process_dir / 'task' / str(pid)
            thread_dir.mkdir(parents=True)
            stat = process_dir / 'stat'
            stat.write_text(stat_record(pid, identity), encoding='utf-8')
            child_list = thread_dir / 'children'
            child_list.write_text(children, encoding='utf-8')
            return child_list, stat

        for state in ('stable', 'empty', 'replaced', 'vanished', 'hidden', 'hidden-empty',
                      'stable-multi', 'late-replacement'):
            with self.subTest(state=state):
                proc_root = _make_fake_proc(self.root / state, children_text=str(descendant_pid))
                empty = state in ('empty', 'hidden-empty')
                observed_list, observed_stat = write_process(proc_root, descendant_pid, '101', '' if empty else str(nested_pid))
                write_process(proc_root, nested_pid, '202', '')
                task_lists = [observed_list]
                second_nested_pid = 999993
                if state in ('stable-multi', 'late-replacement'):
                    second_task = observed_list.parent.parent / '999989'
                    second_task.mkdir()
                    second_list = second_task / 'children'
                    second_list.write_text(str(second_nested_pid), encoding='utf-8')
                    task_lists.append(second_list)
                    write_process(proc_root, second_nested_pid, '404', '')

                supervisor = product_process.LinuxTree(proc_root=proc_root)
                supervisor.baseline = {}
                original_read = Path.read_bytes
                read_lists = []

                def read_child_list(path):
                    if path in task_lists:
                        read_lists.append(path)
                        if state == 'replaced' or (state == 'late-replacement' and len(read_lists) == len(task_lists)):
                            observed_stat.write_text(stat_record(descendant_pid, '303'), encoding='utf-8')
                    data = original_read(path)
                    if path == observed_list and state in ('vanished', 'hidden', 'hidden-empty'):
                        observed_stat.unlink()
                    return data

                hidden = state in ('hidden', 'hidden-empty')
                with patch.object(Path, 'read_bytes', read_child_list), \
                        patch.object(supervisor, '_process_exists', return_value=hidden):
                    if hidden:
                        with self.assertRaisesRegex(RuntimeError, f'cannot observe live descendant {descendant_pid}'):
                            supervisor.owned(ExitedRoot())
                    else:
                        expected = {descendant_pid: '101'}
                        if state in ('stable', 'stable-multi'):
                            expected[nested_pid] = '202'
                        if state == 'stable-multi':
                            expected[second_nested_pid] = '404'
                        self.assertEqual(expected, supervisor.owned(ExitedRoot()))
                self.assertCountEqual(task_lists, read_lists)

    def test_reaped_root_identity_is_not_treated_as_a_live_owned_process(self):
        self.assertTrue(sys.platform.startswith('linux'))
        foreign = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'])
        supervisor = _prepared_linux_tree()
        class Reaped:
            pid = foreign.pid
            returncode = 0
            def poll(self): return 0
            def wait(self, timeout): return 0
        try:
            self.assertNotIn(foreign.pid, supervisor.owned(Reaped()))
            supervisor.close(Reaped(), .1)
            self.assertIsNone(foreign.poll())
        finally:
            supervisor.restore()
            foreign.kill(); foreign.wait(timeout=5)

    def test_repeated_sigterm_during_cleanup_kills_and_reaps_detached_descendant_while_preserving_foreign(self):
        self.assertTrue(sys.platform.startswith('linux'), 'This retained suite runs in the Linux product hook.')
        scripts_dir = str(Path(__file__).resolve().parents[1])
        for child_exits_on_term in (False, True):
            with self.subTest(child_exits_on_term=child_exits_on_term):
                case_dir = self.root / ('child-exits' if child_exits_on_term else 'child-traps')
                case_dir.mkdir(parents=True, exist_ok=True)
                grandchild_marker = case_dir / 'grandchild.pid'
                ready_marker = case_dir / 'ready'
                in_close_marker = case_dir / 'in-close'
                status_file = case_dir / 'runner-status.json'
                output = case_dir / 'repeated-sigterm'

                grandchild_code = (
                    'import os,signal,time;from pathlib import Path;'
                    'signal.signal(signal.SIGTERM,signal.SIG_IGN);'
                    f'm=Path({str(grandchild_marker)!r});t=m.with_suffix(".tmp");'
                    't.write_text(str(os.getpid()),encoding="utf-8");os.replace(t,m);'
                    'time.sleep(60)'
                )
                on_term_action = 'sys.exit(0)' if child_exits_on_term else 'pass'
                parent_code = (
                    'import os,signal,subprocess,sys,time;from pathlib import Path\n'
                    f'in_close = Path({str(in_close_marker)!r})\n'
                    'def _on_term(_signum, _frame):\n'
                    '    tmp = in_close.with_suffix(".tmp")\n'
                    '    tmp.write_text("closing", encoding="utf-8")\n'
                    '    os.replace(tmp, in_close)\n'
                    f'    {on_term_action}\n'
                    'signal.signal(signal.SIGTERM, _on_term)\n'
                    f'subprocess.Popen([sys.executable, "-c", {grandchild_code!r}], start_new_session=True)\n'
                    f'gm = Path({str(grandchild_marker)!r})\n'
                    'deadline = time.monotonic() + 10\n'
                    'while not gm.is_file() and time.monotonic() < deadline:\n'
                    '    time.sleep(0.01)\n'
                    'if not gm.is_file():\n'
                    '    sys.exit(2)\n'
                    f'ready = Path({str(ready_marker)!r})\n'
                    'tmp = ready.with_suffix(".tmp")\n'
                    'tmp.write_text("ready", encoding="utf-8")\n'
                    'os.replace(tmp, ready)\n'
                    'while True:\n'
                    '    time.sleep(1)\n'
                )
                runner_code = (
                    'import ctypes,json,os,signal,subprocess,sys;from pathlib import Path\n'
                    f'sys.path.insert(0, {scripts_dir!r})\n'
                    'import product_process\n'
                    'def _subreaper():\n'
                    '    v = ctypes.c_int()\n'
                    '    if ctypes.CDLL(None, use_errno=True).prctl(37, ctypes.byref(v), 0, 0, 0) != 0:\n'
                    '        raise OSError(ctypes.get_errno(), "prctl failed")\n'
                    '    return v.value\n'
                    'signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))\n'
                    'before = _subreaper()\n'
                    'baseline_foreign = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])\n'
                    f'gm = Path({str(grandchild_marker)!r})\n'
                    f'status_path = Path({str(status_file)!r})\n'
                    'try:\n'
                    '    try:\n'
                    f'        product_process.run([sys.executable, "-c", {parent_code!r}], '
                    f'cwd=Path({str(case_dir)!r}), output=Path({str(output)!r}), timeout=60, grace=20)\n'
                    '    except BaseException as exc:\n'
                    '        gpid = int(gm.read_text(encoding="utf-8")) if gm.is_file() else None\n'
                    '        g_exists = None\n'
                    '        g_reaped = None\n'
                    '        if gpid is not None:\n'
                    '            try:\n'
                    '                os.kill(gpid, 0)\n'
                    '                g_exists = True\n'
                    '            except ProcessLookupError:\n'
                    '                g_exists = False\n'
                    '            try:\n'
                    '                os.waitpid(gpid, os.WNOHANG)\n'
                    '                g_reaped = False\n'
                    '            except ChildProcessError:\n'
                    '                g_reaped = True\n'
                    '        payload = {\n'
                    '            "exc_type": type(exc).__name__,\n'
                    '            "exit_code": exc.code if isinstance(exc, SystemExit) else None,\n'
                    '            "grandchild_exists": g_exists,\n'
                    '            "grandchild_reaped": g_reaped,\n'
                    '            "baseline_foreign_alive": baseline_foreign.poll() is None,\n'
                    '            "subreaper_restored": _subreaper() == before,\n'
                    '        }\n'
                    '        tmp = status_path.with_suffix(".tmp")\n'
                    '        tmp.write_text(json.dumps(payload), encoding="utf-8")\n'
                    '        os.replace(tmp, status_path)\n'
                    '        raise\n'
                    'finally:\n'
                    '    if baseline_foreign.poll() is None:\n'
                    '        baseline_foreign.kill()\n'
                    '    baseline_foreign.wait(timeout=5)\n'
                )

                outer_foreign = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
                runner = None
                try:
                    runner = subprocess.Popen(
                        [sys.executable, '-c', runner_code],
                        cwd=case_dir,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    deadline = time.monotonic() + 10
                    while not ready_marker.is_file() and runner.poll() is None and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertTrue(ready_marker.is_file(), f'Fixture did not become ready (rc={runner.poll()})')
                    self.assertTrue(grandchild_marker.is_file())
                    grandchild_pid = int(grandchild_marker.read_text(encoding='utf-8'))
                    os.kill(grandchild_pid, 0)
                    self.assertEqual(grandchild_pid, os.getsid(grandchild_pid))
                    self.assertNotEqual(os.getsid(runner.pid), os.getsid(grandchild_pid))

                    # 1st SIGTERM triggers product_process.run finally -> supervisor.close(child, grace=20).
                    os.kill(runner.pid, signal.SIGTERM)
                    close_deadline = time.monotonic() + 10
                    while not in_close_marker.is_file() and runner.poll() is None and time.monotonic() < close_deadline:
                        time.sleep(.01)
                    self.assertTrue(
                        in_close_marker.is_file(),
                        f'supervisor.close did not deliver SIGTERM to child (rc={runner.poll()})',
                    )

                    # 2nd and 3rd SIGTERM while supervisor.close is inside its 20s grace wait.
                    escalation_start = time.monotonic()
                    os.kill(runner.pid, signal.SIGTERM)
                    os.kill(runner.pid, signal.SIGTERM)

                    stdout_text, stderr_text = runner.communicate(timeout=10)
                    escalation_elapsed = time.monotonic() - escalation_start

                    self.assertEqual(143, runner.returncode, f'stderr={stderr_text!r} stdout={stdout_text!r}')
                    self.assertLess(escalation_elapsed, 5.0, 'Repeated SIGTERM did not escalate promptly to SIGKILL')
                    self.assertTrue(status_file.is_file(), 'Runner did not record post-cleanup status')
                    status = json.loads(status_file.read_text(encoding='utf-8'))
                    self.assertEqual('SystemExit', status['exc_type'])
                    self.assertEqual(143, status['exit_code'])
                    self.assertIs(False, status['grandchild_exists'])
                    self.assertIs(True, status['grandchild_reaped'])
                    self.assertIs(True, status['baseline_foreign_alive'])
                    self.assertIs(True, status['subreaper_restored'])

                    with self.assertRaises(ProcessLookupError):
                        os.kill(grandchild_pid, 0)
                    self.assertIsNone(outer_foreign.poll())

                    receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                    self.assertEqual('complete', receipt['cleanup'])
                    self.assertIsNone(receipt['cleanupError'])
                    self.assertFalse(receipt['timedOut'])
                    self.assertIsNotNone(receipt['exitCode'])
                finally:
                    if runner is not None and runner.poll() is None:
                        runner.kill()
                        runner.wait(timeout=5)
                    _clean_fixture_pid(grandchild_marker)
                    if outer_foreign.poll() is None:
                        outer_foreign.kill()
                    outer_foreign.wait(timeout=5)

    def test_interrupted_close_and_fallback_cleanup_reap_detached_descendant_and_preserve_foreign(self):
        self.assertTrue(sys.platform.startswith('linux'))
        before = _linux_subreaper_state()
        for mode in ('direct-system-exit', 'mid-cleanup-fallback'):
            with self.subTest(mode=mode):
                case_dir = self.root / mode
                case_dir.mkdir(parents=True, exist_ok=True)
                grandchild_marker = case_dir / 'grandchild.pid'
                ready_marker = case_dir / 'ready'
                output = case_dir / 'out'
                grandchild_code = (
                    'import os,signal,time;from pathlib import Path;'
                    'signal.signal(signal.SIGTERM,signal.SIG_IGN);'
                    f'm=Path({str(grandchild_marker)!r});t=m.with_suffix(".tmp");'
                    't.write_text(str(os.getpid()),encoding="utf-8");os.replace(t,m);time.sleep(60)'
                )
                parent_code = (
                    'import subprocess,sys,time;from pathlib import Path;'
                    f'subprocess.Popen([sys.executable,"-c",{grandchild_code!r}],start_new_session=True);'
                    f'gm=Path({str(grandchild_marker)!r});deadline=time.monotonic()+10\n'
                    'while not gm.is_file() and time.monotonic()<deadline: time.sleep(.01)\n'
                    'if not gm.is_file(): sys.exit(1)\n'
                    f'Path({str(ready_marker)!r}).touch();time.sleep(60)'
                )
                foreign = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
                try:
                    if mode == 'direct-system-exit':
                        original_close = product_process.LinuxTree.close
                        calls = {'count': 0}

                        def interrupt_first_close(tree_self, child, grace):
                            calls['count'] += 1
                            if calls['count'] == 1:
                                raise SystemExit(143)
                            return original_close(tree_self, child, grace)

                        with patch.object(product_process.LinuxTree, 'close', new=interrupt_first_close), \
                                self._wait_after_fixture_ready(ready_marker), \
                                self.assertRaises(SystemExit) as caught:
                            product_process.run(
                                [sys.executable, '-c', parent_code],
                                cwd=case_dir, output=output, timeout=.2, grace=20,
                            )
                        self.assertEqual(143, caught.exception.code)
                        self.assertEqual(2, calls['count'])
                        receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                        self.assertEqual('complete', receipt['cleanup'])
                        self.assertIsNone(receipt['cleanupError'])
                    else:
                        original_owned = product_process.LinuxTree.owned
                        owned_calls = {'count': 0}

                        def fail_second_owned_scan(tree_self, child):
                            owned_calls['count'] += 1
                            if owned_calls['count'] == 2:
                                raise RuntimeError('simulated mid-cleanup visibility loss')
                            return original_owned(tree_self, child)

                        with patch.object(product_process.LinuxTree, 'owned', new=fail_second_owned_scan), \
                                self._wait_after_fixture_ready(ready_marker), \
                                self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed'):
                            product_process.run(
                                [sys.executable, '-c', parent_code],
                                cwd=case_dir, output=output, timeout=.2, grace=20,
                            )
                        self.assertGreaterEqual(owned_calls['count'], 2)
                        receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                        self.assertEqual('failed', receipt['cleanup'])
                        self.assertIn('simulated mid-cleanup visibility loss', receipt['cleanupError'])

                    self.assertTrue(grandchild_marker.is_file())
                    grandchild_pid = int(grandchild_marker.read_text(encoding='utf-8'))
                    with self.assertRaises(ProcessLookupError):
                        os.kill(grandchild_pid, 0)
                    with self.assertRaises(ChildProcessError):
                        os.waitpid(grandchild_pid, os.WNOHANG)
                    self.assertIsNone(foreign.poll())
                    self.assertEqual(before, _linux_subreaper_state())
                finally:
                    _clean_fixture_pid(grandchild_marker)
                    if foreign.poll() is None:
                        foreign.kill()
                    foreign.wait(timeout=5)

    def test_pending_and_deferred_sigterm_during_failed_cleanup_do_not_mask_cleanup_error(self):
        self.assertTrue(sys.platform.startswith('linux'))
        before_subreaper = _linux_subreaper_state()
        prev_handler = signal.getsignal(signal.SIGTERM)
        prev_mask = set(signal.pthread_sigmask(signal.SIG_BLOCK, set()))
        try:
            def _term_handler(_signum, _frame):
                sys.exit(143)

            with self.subTest('pending kernel SIGTERM during failed cleanup'):
                signal.signal(signal.SIGTERM, _term_handler)
                output = self.root / 'pending-sigterm-cleanup-fail'
                original_close = product_process.LinuxTree.close

                def fail_with_pending_sigterm(tree_self, child, grace):
                    os.kill(os.getpid(), signal.SIGTERM)
                    self.assertIn(signal.SIGTERM, signal.sigpending())
                    try:
                        original_close(tree_self, child, grace)
                    finally:
                        raise RuntimeError('simulated cleanup failure with pending SIGTERM')

                with patch.object(product_process.LinuxTree, 'close', new=fail_with_pending_sigterm), \
                        self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed') as caught:
                    product_process.run(
                        [sys.executable, '-c', 'print("ok")'],
                        cwd=self.root, output=output, timeout=5,
                    )
                self.assertIn('simulated cleanup failure with pending SIGTERM', str(caught.exception.__cause__))
                self.assertIs(_term_handler, signal.getsignal(signal.SIGTERM))
                self.assertEqual(prev_mask, set(signal.pthread_sigmask(signal.SIG_BLOCK, set())))
                self.assertNotIn(signal.SIGTERM, signal.sigpending())
                receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                self.assertEqual('failed', receipt['cleanup'])
                self.assertIn('simulated cleanup failure with pending SIGTERM', receipt['cleanupError'])
                self.assertEqual(before_subreaper, _linux_subreaper_state())

            with self.subTest('deferred Python handler SIGTERM during failed cleanup'):
                signal.signal(signal.SIGTERM, _term_handler)
                output = self.root / 'deferred-sigterm-cleanup-fail'
                original_close = product_process.LinuxTree.close
                original_init = product_process._CancellationGuard.__init__
                guards = []

                def track_guard(guard_self):
                    original_init(guard_self)
                    guard_self._has_sigmask = False
                    guards.append(guard_self)

                def fail_with_deferred_sigterm(tree_self, child, grace):
                    os.kill(os.getpid(), signal.SIGTERM)
                    try:
                        original_close(tree_self, child, grace)
                    finally:
                        raise RuntimeError('simulated cleanup failure with deferred SIGTERM')

                with patch.object(product_process._CancellationGuard, '__init__', new=track_guard), \
                        patch.object(product_process.LinuxTree, 'close', new=fail_with_deferred_sigterm), \
                        self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed') as caught:
                    product_process.run(
                        [sys.executable, '-c', 'print("ok")'],
                        cwd=self.root, output=output, timeout=5,
                    )
                self.assertEqual(1, len(guards))
                self.assertIn('simulated cleanup failure with deferred SIGTERM', str(caught.exception.__cause__))
                self.assertIs(_term_handler, signal.getsignal(signal.SIGTERM))
                self.assertEqual(prev_mask, set(signal.pthread_sigmask(signal.SIG_BLOCK, set())))
                self.assertEqual(before_subreaper, _linux_subreaper_state())

            with self.subTest('pending kernel SIGTERM with SIG_DFL is drained when suppressed'):
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                guard = product_process._CancellationGuard()
                guard.arm()
                guard.begin_cleanup()
                os.kill(os.getpid(), signal.SIGTERM)
                self.assertIn(signal.SIGTERM, signal.sigpending())
                guard.close(suppress_delivery=True)
                self.assertEqual(signal.SIG_DFL, signal.getsignal(signal.SIGTERM))
                self.assertEqual(prev_mask, set(signal.pthread_sigmask(signal.SIG_BLOCK, set())))
                self.assertNotIn(signal.SIGTERM, signal.sigpending())
        finally:
            signal.signal(signal.SIGTERM, prev_handler)
            signal.pthread_sigmask(signal.SIG_SETMASK, prev_mask)

    def test_fallback_cleanup_and_force_kill_owned_reap_reparented_grandchild_and_handle_first_call_owned_failure(self):
        self.assertTrue(sys.platform.startswith('linux'))
        before = _linux_subreaper_state()

        def _spawn_parent_with_detached_grandchild(case_dir: Path):
            grandchild_marker = case_dir / 'grandchild.pid'
            ready_marker = case_dir / 'ready'
            grandchild_code = (
                'import os,signal,time;from pathlib import Path;'
                'signal.signal(signal.SIGTERM,signal.SIG_IGN);'
                f'm=Path({str(grandchild_marker)!r});t=m.with_suffix(".tmp");'
                't.write_text(str(os.getpid()),encoding="utf-8");os.replace(t,m);time.sleep(60)'
            )
            parent_code = (
                'import subprocess,sys,time;from pathlib import Path;'
                f'subprocess.Popen([sys.executable,"-c",{grandchild_code!r}],start_new_session=True);'
                f'gm=Path({str(grandchild_marker)!r});deadline=time.monotonic()+10\n'
                'while not gm.is_file() and time.monotonic()<deadline: time.sleep(.01)\n'
                'if not gm.is_file(): sys.exit(1)\n'
                f'Path({str(ready_marker)!r}).touch();time.sleep(60)'
            )
            return grandchild_marker, ready_marker, [sys.executable, '-c', parent_code]

        with self.subTest('force_kill_owned does not break early before child exits and reparented grandchild is reaped'):
            case_dir = self.root / 'force-kill-reparented'
            case_dir.mkdir(parents=True, exist_ok=True)
            grandchild_marker, ready_marker, command = _spawn_parent_with_detached_grandchild(case_dir)
            foreign = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
            supervisor = _prepared_linux_tree()
            child = None
            try:
                child = subprocess.Popen(command, cwd=case_dir, start_new_session=True)
                deadline = time.monotonic() + 10
                while not ready_marker.is_file() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(ready_marker.is_file())
                grandchild_pid = int(grandchild_marker.read_text(encoding='utf-8'))
                original_owned = supervisor.owned
                scan_calls = {'count': 0}

                def owned_only_child_before_exit(target_child):
                    scan_calls['count'] += 1
                    if target_child.returncode is None:
                        ident = supervisor.identity(target_child.pid)
                        return {target_child.pid: ident} if ident is not None else {}
                    return original_owned(target_child)

                with patch.object(supervisor, 'owned', side_effect=owned_only_child_before_exit):
                    errors = supervisor.force_kill_owned(child)
                self.assertEqual([], errors)
                self.assertIsNotNone(child.returncode)
                with self.assertRaises(ProcessLookupError):
                    os.kill(grandchild_pid, 0)
                with self.assertRaises(ChildProcessError):
                    os.waitpid(grandchild_pid, os.WNOHANG)
                self.assertIsNone(foreign.poll())
            finally:
                if child is not None:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=5)
                _clean_fixture_pid(grandchild_marker)
                supervisor.restore()
                if foreign.poll() is None:
                    foreign.kill()
                foreign.wait(timeout=5)
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('owned failing on call 1 surfaces error and still terminates/reaps owned descendants while preserving baseline'):
            case_dir = self.root / 'owned-call-1-failure'
            case_dir.mkdir(parents=True, exist_ok=True)
            grandchild_marker, ready_marker, command = _spawn_parent_with_detached_grandchild(case_dir)
            foreign = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
            supervisor = _prepared_linux_tree()
            child = None
            try:
                child = subprocess.Popen(command, cwd=case_dir, start_new_session=True)
                deadline = time.monotonic() + 10
                while not ready_marker.is_file() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(ready_marker.is_file())
                grandchild_pid = int(grandchild_marker.read_text(encoding='utf-8'))
                self.assertEqual({}, supervisor._known_owned)

                with patch.object(supervisor, 'owned', side_effect=RuntimeError('first-call owned failure')):
                    errors = supervisor.force_kill_owned(child)
                self.assertEqual(1, len(errors))
                self.assertIn('first-call owned failure', str(errors[0]))
                self.assertIsNotNone(child.returncode)
                with self.assertRaises(ProcessLookupError):
                    os.kill(grandchild_pid, 0)
                with self.assertRaises(ChildProcessError):
                    os.waitpid(grandchild_pid, os.WNOHANG)
                self.assertIsNone(foreign.poll())
            finally:
                if child is not None:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=5)
                _clean_fixture_pid(grandchild_marker)
                supervisor.restore()
                if foreign.poll() is None:
                    foreign.kill()
                foreign.wait(timeout=5)
            self.assertEqual(before, _linux_subreaper_state())

        with self.subTest('run fallback cleanup with owned failing on call 1 kills and reaps reparented grandchild and preserves baseline'):
            case_dir = self.root / 'run-owned-call-1-failure'
            case_dir.mkdir(parents=True, exist_ok=True)
            grandchild_marker, ready_marker, command = _spawn_parent_with_detached_grandchild(case_dir)
            output = case_dir / 'out'
            foreign = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
            try:
                with patch.object(
                    product_process.LinuxTree,
                    'owned',
                    side_effect=RuntimeError('first-call owned visibility failure'),
                ), self._wait_after_fixture_ready(ready_marker), \
                        self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed') as caught:
                    product_process.run(command, cwd=case_dir, output=output, timeout=.2, grace=20)
                self.assertIn('first-call owned visibility failure', str(caught.exception.__cause__))
                grandchild_pid = int(grandchild_marker.read_text(encoding='utf-8'))
                with self.assertRaises(ProcessLookupError):
                    os.kill(grandchild_pid, 0)
                with self.assertRaises(ChildProcessError):
                    os.waitpid(grandchild_pid, os.WNOHANG)
                self.assertIsNone(foreign.poll())
                receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
                self.assertEqual('failed', receipt['cleanup'])
                self.assertIn('first-call owned visibility failure', receipt['cleanupError'])
                self.assertEqual(before, _linux_subreaper_state())
            finally:
                _clean_fixture_pid(grandchild_marker)
                if foreign.poll() is None:
                    foreign.kill()
                foreign.wait(timeout=5)

    def test_windows_job_close_preserves_handle_on_interrupt_and_closes_once(self):
        class FakeAccounting(ctypes.Structure):
            _fields_ = [('active', ctypes.c_uint32)]

        def _make_fake_windows_job(interrupt_on_query_calls):
            job = product_process.WindowsJob.__new__(product_process.WindowsJob)
            job.accounting = FakeAccounting
            job.handle = 0x1234
            state = {'open_handles': {0x1234}, 'terminate_calls': 0, 'query_calls': 0, 'close_calls': 0}

            class FakeKernel:
                def TerminateJobObject(self, handle, exit_code):
                    assert handle in state['open_handles'], f'TerminateJobObject called on closed handle {handle!r}'
                    state['terminate_calls'] += 1
                    return 1

                def QueryInformationJobObject(self, handle, info_class, info_ptr, size, return_length):
                    assert handle in state['open_handles'], f'QueryInformationJobObject called on closed handle {handle!r}'
                    state['query_calls'] += 1
                    exc = interrupt_on_query_calls.get(state['query_calls'])
                    if exc is not None:
                        raise exc
                    info_ptr._obj.active = 0
                    return 1

                def CloseHandle(self, handle):
                    assert handle in state['open_handles'], f'CloseHandle called on already-closed handle {handle!r}'
                    state['open_handles'].remove(handle)
                    state['close_calls'] += 1
                    return 1

            job.kernel = FakeKernel()
            return job, state

        with self.subTest('first close interrupted by SystemExit retries on live handle and closes once'):
            job, state = _make_fake_windows_job({1: SystemExit(143)})
            output = self.root / 'winjob-retry-ok'
            with patch.object(product_process.sys, 'platform', 'darwin'), \
                    patch.object(product_process, 'PosixGroup', return_value=job), \
                    self.assertRaises(SystemExit) as caught:
                product_process.run([sys.executable, '-c', 'print("ok")'], cwd=self.root, output=output, timeout=5)
            self.assertEqual(143, caught.exception.code)
            self.assertEqual(2, state['terminate_calls'])
            self.assertEqual(2, state['query_calls'])
            self.assertEqual(1, state['close_calls'])
            self.assertEqual(set(), state['open_handles'])
            self.assertIsNone(job.handle)
            receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
            self.assertEqual('complete', receipt['cleanup'])
            self.assertIsNone(receipt['cleanupError'])

        with self.subTest('double KeyboardInterrupt still closes handle once via restore without leak or double-close'):
            job, state = _make_fake_windows_job({1: KeyboardInterrupt('first'), 2: KeyboardInterrupt('second')})
            output = self.root / 'winjob-double-interrupt'
            with patch.object(product_process.sys, 'platform', 'darwin'), \
                    patch.object(product_process, 'PosixGroup', return_value=job), \
                    self.assertRaisesRegex(RuntimeError, 'Product process cleanup failed'):
                product_process.run([sys.executable, '-c', 'print("ok")'], cwd=self.root, output=output, timeout=5)
            self.assertEqual(2, state['terminate_calls'])
            self.assertEqual(2, state['query_calls'])
            self.assertEqual(1, state['close_calls'])
            self.assertEqual(set(), state['open_handles'])
            self.assertIsNone(job.handle)
            receipt = json.loads(output.with_suffix('.command.json').read_text(encoding='utf-8'))
            self.assertEqual('failed', receipt['cleanup'])

    def test_missing_executable_records_failure_and_restores_supervision_state(self):
        before = None
        if sys.platform.startswith('linux'):
            import ctypes
            before = ctypes.c_int(); product_process.ctypes.CDLL(None).prctl(37, ctypes.byref(before), 0, 0, 0)
        with self.assertRaises(FileNotFoundError):
            product_process.run([str(self.root / 'missing-command')], cwd=self.root, output=self.root / 'missing', timeout=1)
        receipt = json.loads((self.root / 'missing.command.json').read_text())
        self.assertIsNone(receipt['exitCode'])
        self.assertIn('missing-command', receipt['error'])
        if before is not None:
            import ctypes
            after = ctypes.c_int(); product_process.ctypes.CDLL(None).prctl(37, ctypes.byref(after), 0, 0, 0)
            self.assertEqual(before.value, after.value)


if __name__ == '__main__': unittest.main()
