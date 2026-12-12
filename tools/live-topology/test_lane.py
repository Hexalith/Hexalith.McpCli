"""A skipped, empty, stale or failed isolated process cannot grant full acceptance."""
import errno
import importlib
import hashlib
import io
import json
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

from live_plans import VectorError, BINDING_KEYS, selection_binding

lane = importlib.import_module('run-vectors')
DEFAULT_WORKERS = lane.default_workers


class LaneTests(unittest.TestCase):
    def setUp(self):
        workers = patch.object(lane, 'default_workers', return_value=1)
        workers.start()
        self.addCleanup(workers.stop)

    def test_short_credentials_preserve_a_prior_receipt_and_refuse_a_new_generation(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict('os.environ', {'X_TOKEN_TTL': '12'}), \
                redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            receipt = Path(directory) / 'live-lane.json'
            previous = '{"result":"passed","fullLiveAccepted":true}\n'
            receipt.write_text(previous)
            self.assertEqual(1, lane.main(['--output', directory, '--preflight-only']))
            self.assertEqual('', stdout.getvalue())
            self.assertIn('Structured evidence requires known environment credentials', stderr.getvalue())
            self.assertEqual([receipt], list(receipt.parent.iterdir()))
            self.assertEqual(previous, receipt.read_text())

    def test_oversized_child_stdout_cannot_supply_an_isolation_receipt(self):
        operation = 'fixture.operation'
        selected = {'operation': operation, **{key: key for key in BINDING_KEYS}}

        def child(_command, _environment, output, _timeout, *, cancel):
            (output / 'tests.xml').write_text(self.xml())
            (output / 'live-result.json').write_text(json.dumps({
                'operation': operation, 'result': 'passed', 'binding': selection_binding(selected)}))
            (output / 'child.stdout.txt').write_bytes(b'x' * 513)
            return 0

        with tempfile.TemporaryDirectory() as directory, \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'expected_operations', return_value=[operation]), \
                patch.object(lane, 'preflight', return_value=[selected]), \
                patch.object(lane, 'require_phases'), \
                patch.object(lane, 'bounded_child', side_effect=child), \
                patch.object(lane, 'OUTPUT_LIMIT', 512):
            self.assertEqual(1, lane.main(['--output', directory]))
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertFalse(report['fullLiveAccepted'])
            self.assertIn('isolated child stdout exceeded 512 bytes (513 bytes observed)', report['vectors'][0]['error'])

    def test_full_coverage_cannot_be_inferred_from_returned_preflight_subset(self):
        expected = ['fixture.first', 'fixture.second']
        lane.require_coverage([{'operation': op} for op in expected], expected)
        for selections in [[], [{'operation': 'fixture.second'}],
                           [{'operation': op} for op in expected + ['fixture.first']]]:
            with self.subTest(selections=selections), self.assertRaisesRegex(
                    VectorError, '^Preflight execution selections differ from complete approved live vector coverage\\.$'):
                lane.require_coverage(selections, expected)
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'expected_operations', return_value=expected), \
                patch.object(lane, 'preflight', return_value=[{'operation': 'fixture.second'}]), \
                patch.object(lane, 'bounded_child') as child:
            self.assertEqual(1, lane.main(['--output', directory]))
            child.assert_not_called()
            self.assertFalse(json.loads((Path(directory) / 'live-lane.json').read_text())['fullLiveAccepted'])

    def test_expected_live_set_is_every_approved_vector_with_a_companion_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            modules = root / 'tools/conformance-vectors/v1/current/modules/Module.Contracts'
            plans = root / 'tools/live-topology/plans-current'
            modules.mkdir(parents=True)
            plans.mkdir(parents=True)
            for name in ['module.write', 'module.read', 'module.loopback-only']:
                (modules / (name + '.vector.json')).write_text(json.dumps({'operation': name}))
            for name in ['module.write', 'module.read']:
                (plans / (name + '.json')).write_text('{}')
            with patch.object(lane, 'ROOT', root):
                self.assertEqual(['module.read', 'module.write'], lane.expected_operations())
                (modules / 'copy.vector.json').write_text(json.dumps({'operation': 'module.read'}))
                with self.assertRaisesRegex(VectorError, '^Approved live vector coverage is empty or duplicated\\.$'):
                    lane.expected_operations()
                for path in plans.glob('*.json'):
                    path.unlink()
                with self.assertRaisesRegex(VectorError, '^Approved live vector coverage is empty or duplicated\\.$'):
                    lane.expected_operations()

    def test_preflight_reports_reach_live_lane_json_and_stderr_without_changing_the_exit_code(self):
        def report_then(result):
            def preflight(host, output, reports):
                reports.extend(['first report', 'second report'])
                if isinstance(result, Exception):
                    raise result
                return result
            return preflight
        for result, code, outcome in [([{'operation': 'fixture.operation'}], 0, 'preflight-only'),
                                      (VectorError('specific preflight failure'), 1, 'failed')]:
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as directory, \
                    patch.object(lane, 'preflight', side_effect=report_then(result)), \
                    patch.object(lane, 'expected_operations', return_value=['fixture.operation']), \
                    patch.object(lane, 'bounded_child') as child, \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(code, lane.main(['--output', directory, '--preflight-only']))
                child.assert_not_called()
                report = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual(outcome, report['result'])
                self.assertEqual(['first report', 'second report'], report['reported'])
                self.assertEqual('reported: first report\nreported: second report\n', stderr.getvalue())

    def xml(self, **changes):
        values = dict(total='1', passed='1', failed='0', skipped='0', errors='0', result='Pass', operation='fixture.operation')
        values.update(changes)
        return ('<assemblies><assembly total="{total}" passed="{passed}" failed="{failed}" skipped="{skipped}" errors="{errors}">'
                '<collection><test result="{result}" method="ApprovedVectorHasPersistentSemantics"><traits>'
                '<trait name="Operation" value="{operation}"/></traits></test></collection></assembly></assemblies>').format(**values)

    def test_exactly_one_passing_selected_case_is_required(self):
        for changes in [{}, {'skipped': '1', 'passed': '0', 'result': 'Skip'}, {'total': '0'},
                        {'failed': '1'}, {'errors': '1'}, {'operation': 'wrong'}]:
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'tests.xml'
                path.write_text(self.xml(**changes))
                if changes:
                    with self.assertRaises(VectorError): lane.require_case(path, 'fixture.operation')
                else: lane.require_case(path, 'fixture.operation')

    def test_extra_or_empty_results_are_rejected(self):
        for content in ['<assemblies/>', self.xml().replace('</collection>', '<test result="Pass"/></collection>')]:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'tests.xml'; path.write_text(content)
                with self.assertRaises(VectorError): lane.require_case(path, 'fixture.operation')

    def test_preflight_failure_invalidates_prior_lane_success(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / 'live-lane.json').write_text('{"result":"passed","fullLiveAccepted":true}')
            def refuse_preflight(*_):
                pending = json.loads((output / 'live-lane.json').read_text())
                self.assertEqual('pending', pending['result'])
                self.assertFalse(pending['fullLiveAccepted'])
                self.assertEqual([], pending['vectors'])
                raise VectorError('stale binding')
            with patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'preflight', side_effect=refuse_preflight) as preflight, \
                    patch.object(lane, 'bounded_child') as child:
                self.assertEqual(1, lane.main(['--output', directory]))
                preflight.assert_called_once()
            result = json.loads((output / 'live-lane.json').read_text())
            self.assertEqual('failed', result['result']); self.assertFalse(result['fullLiveAccepted'])
            child.assert_not_called()

    def test_hard_kill_during_preflight_cannot_leave_previous_success(self):
        import os
        import subprocess
        import sys
        import time
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / 'live-lane.json').write_text('{"result":"passed","fullLiveAccepted":true}')
            script = '''
import importlib.util,pathlib,sys,time
sys.path.insert(0,sys.argv[1])
spec=importlib.util.spec_from_file_location('lane',pathlib.Path(sys.argv[1])/'run-vectors.py')
lane=importlib.util.module_from_spec(spec); spec.loader.exec_module(lane)
def preflight(*args, **kwargs):
 pathlib.Path(sys.argv[2],'blocked').touch()
 time.sleep(60)
lane.preflight=preflight
lane.main(['--output',sys.argv[2],'--preflight-only'])
'''
            process = subprocess.Popen([sys.executable, '-c', script, str(Path(__file__).resolve().parent), directory],
                                       env=os.environ.copy(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 10
                while not (output / 'blocked').exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue((output / 'blocked').exists())
                process.kill()
                process.communicate(timeout=5)
                pending = json.loads((output / 'live-lane.json').read_text())
                self.assertEqual('pending', pending['result'])
                self.assertFalse(pending['fullLiveAccepted'])
                self.assertEqual([], pending['vectors'])
            finally:
                if process.poll() is None: process.kill()
                process.communicate(timeout=5)

    def test_failed_children_keep_all_operation_outcomes_and_exact_selectors(self):
        with tempfile.TemporaryDirectory() as directory:
            selections = [{'operation': f'fixture.operation-{i}', **{key: key for key in BINDING_KEYS}} for i in range(21)]
            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime',
                        'MCPCLI_LIVE_TOKEN': 'inherited-token', 'MCPCLI_LIVE_URL': 'http://user-topology/',
                        'MCPCLI_LIVE_UNEXPECTED': 'inherited-value', 'EVENTSTORE_TOKEN': 'user-token',
                        'EVENTSTORE_TENANT': 'user-tenant', 'EVENTSTORE_UNEXPECTED': 'inherited-value'}), \
                    patch.object(lane, 'bounded_child', return_value=1) as child:
                self.assertEqual(1, lane.main(['--output', directory, '--max-failures', '0']))
            self.assertEqual(21, child.call_count)
            for i, call in enumerate(child.call_args_list):
                self.assertIn('Operation=fixture.operation-' + str(i), call.args[0])
                self.assertEqual(1, call.args[0].count('-trait'))
                self.assertEqual('Hexalith.McpCli.Integration.Tests.LiveVectorTests',
                                 call.args[0][call.args[0].index('-class') + 1])
                self.assertEqual('fixture.operation-' + str(i), call.args[1]['MCPCLI_LIVE_OPERATION'])
                self.assertIn('run-isolated.py', call.args[0][1])
                self.assertEqual(str(lane.ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'), call.args[1]['MCPCLI_LIVE_HOST'])
                self.assertEqual(selection_binding(selections[i]), json.loads(call.args[1]['MCPCLI_LIVE_BINDING']))
                self.assertEqual({'MCPCLI_LIVE_OPERATION', 'MCPCLI_LIVE_OUTPUT', 'MCPCLI_LIVE_HOST', 'MCPCLI_LIVE_BINDING'},
                                 {key for key in call.args[1] if key.startswith(('MCPCLI_LIVE_', 'EVENTSTORE_'))})
                self.assertEqual('/private/test-runtime', call.args[1]['MCPCLI_ISOLATED_RUNTIME_DIR'])
            result = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual(21, result['failed']); self.assertEqual(0, result['passed'])
            self.assertFalse(result['fullLiveAccepted'])

    def test_out_of_range_child_timeout_starts_no_topology(self):
        for timeout in ['0', '961']:
            with self.subTest(timeout=timeout), tempfile.TemporaryDirectory() as directory, \
                    patch.object(lane, 'preflight') as preflight, patch.object(lane, 'bounded_child') as child:
                self.assertEqual(1, lane.main(['--output', directory, '--child-timeout', timeout]))
                preflight.assert_not_called()
                child.assert_not_called()
                report = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertIn('--child-timeout must be between 1 and 960 seconds.', report['error'])

    def test_worker_default_respects_linux_cpu_count_and_affinity(self):
        for platform, cpus, affinity, expected in [('linux', 4, 4, 2), ('linux', 8, 3, 1), ('darwin', 8, 8, 1)]:
            with self.subTest(platform=platform, cpus=cpus, affinity=affinity), \
                    patch.object(lane.sys, 'platform', platform), \
                    patch.object(lane.os, 'process_cpu_count', return_value=cpus, create=True), \
                    patch.object(lane.os, 'sched_getaffinity', return_value=range(affinity), create=True):
                self.assertEqual(expected, DEFAULT_WORKERS())

    def test_nonpositive_worker_limit_refuses_before_preflight(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(lane, 'preflight') as preflight:
            self.assertEqual(1, lane.main(['--output', directory, '--max-workers', '0', '--preflight-only']))
            preflight.assert_not_called()
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('VectorError: --max-workers must be at least 1.', report['error'])
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])

    def test_preflight_only_prints_summary_and_never_starts_children(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=[{'operation': 'fixture.operation'}]), \
                patch.object(lane, 'expected_operations', return_value=['fixture.operation']), \
                patch.object(lane, 'bounded_child') as child, redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(0, lane.main(['--output', directory, '--preflight-only']))
            child.assert_not_called()
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('preflight-only', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertEqual(f'PREFLIGHT-ONLY: full live acceptance=False; receipt: {Path(directory) / "live-lane.json"}\n', stdout.getvalue())

    def test_unknown_or_empty_selector_starts_no_topology(self):
        for selector in ['unknown', '']:
            with self.subTest(selector=selector), tempfile.TemporaryDirectory() as directory, \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'preflight', return_value=[{'operation': 'fixture.operation'}]), \
                    patch.object(lane, 'expected_operations', return_value=['fixture.operation']), \
                    patch.object(lane, 'bounded_child') as child:
                self.assertEqual(1, lane.main(['--output', directory, '--operation', selector]))
                child.assert_not_called()
                result = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertIn('Selector must name exactly one', result['error'])

    def test_missing_runtime_fails_before_preflight_or_child(self):
        for runtime in [None, '', '   ']:
            environment = {} if runtime is None else {'MCPCLI_ISOLATED_RUNTIME_DIR': runtime}
            with self.subTest(runtime=runtime), tempfile.TemporaryDirectory() as directory, \
                    patch.dict('os.environ', environment, clear=True), \
                    patch.object(lane, 'preflight') as preflight, patch.object(lane, 'bounded_child') as child:
                self.assertEqual(1, lane.main(['--output', directory]))
                preflight.assert_not_called()
                child.assert_not_called()
                result = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual('failed', result['result'])
                self.assertFalse(result['fullLiveAccepted'])
                self.assertIn('MCPCLI_ISOLATED_RUNTIME_DIR must name a prepared private runtime.', result['error'])

    def test_success_requires_fresh_binding_case_and_owned_cleanup(self):
        bootstrap_overrides = {
            'bootstrap': {'backupReference': 'bad'},
            'bootstrap-backup-path': {},  # The child emits a valid digest for a different file.
            'bootstrap-status': {'result': 'failed'},
            'bootstrap-count': {'activationCount': 2},
            'bootstrap-count-bool': {'activationCount': True},
            'bootstrap-count-float': {'activationCount': 1.0},
            'bootstrap-count-string': {'activationCount': '1'},
            'bootstrap-ready': {'readinessObserved': False},
            'bootstrap-ready-number': {'readinessObserved': 1},
            'bootstrap-ready-string': {'readinessObserved': 'true'},
            'bootstrap-source-short': {'sourceCommit': 'a' * 39},
            'bootstrap-source-long': {'sourceCommit': 'a' * 41},
            'bootstrap-source-uppercase': {'sourceCommit': 'A' * 40},
            'bootstrap-source-nonhex': {'sourceCommit': 'g' * 40},
            'bootstrap-source-unicode': {'sourceCommit': '\uff11' * 40},
            'bootstrap-source-newline': {'sourceCommit': 'a' * 39 + '\n'},
            'bootstrap-source-trailing-newline': {'sourceCommit': 'a' * 40 + '\n'},
            'bootstrap-source-array': {'sourceCommit': ['a'] * 40},
            'bootstrap-source-object': {'sourceCommit': {str(index): 'a' for index in range(40)}},
            'bootstrap-source-number': {'sourceCommit': 1},
        }
        duplicate_bootstrap_members = {
            'bootstrap-duplicate-count': '"activationCount": false, ',
            'bootstrap-duplicate-source': '"sourceCommit": "unknown", ',
        }
        services = ('sentry', 'redis', 'placement', 'scheduler')
        good_stopped = dict(zip(services, (0, -signal.SIGTERM, -signal.NSIG + 1, 255), strict=True))
        invalid_owned = {
            'ownership-command-bool': {'commandExitCode': False},
            'ownership-command-float': {'commandExitCode': 0.0},
            'ownership-command-string': {'commandExitCode': '0'},
            'ownership-readiness-number': {'prerequisitesReady': 1},
            'ownership-readiness-string': {'prerequisitesReady': 'true'},
            'ownership-readiness-array': {'prerequisitesReady': [True]},
            'ownership-stopped-list': {'ownedInfrastructureStopped': list(good_stopped)},
            'ownership-stopped-extra': {'ownedInfrastructureStopped': dict(good_stopped, other=0)},
            'ownership-error': {'error': {'type': 'RuntimeError'}},
            'ownership-null-error': {'error': None},
            'ownership-cleanup-errors': {'cleanupErrors': {'command': 'TimeoutExpired'}},
            'ownership-empty-cleanup-errors': {'cleanupErrors': {}},
        }
        for label, status in (('bool', False), ('float', 0.0), ('string', '0'),
                              ('below-range', -signal.NSIG), ('above-range', 256)):
            invalid_owned[f'ownership-stopped-{label}'] = {'ownedInfrastructureStopped': dict(good_stopped, redis=status)}
        duplicate_cases = ('ownership-duplicate-status', 'ownership-duplicate-service')
        for broken in [None, 'selected-subset', *invalid_owned, *duplicate_cases, 'binding', 'operation', 'semantic-result', 'cleanup', 'cleanup-missing',
                       'child-exit', 'prerequisite', *bootstrap_overrides, *duplicate_bootstrap_members,
                       'bootstrap-interrupted', 'phase-missing', 'phase-duplicated', 'command-repeated', 'command-omitted',
                       'phase-exit', 'backup-missing', 'backup-empty', 'backup-changed', 'backup-header', 'backup-outside',
                       'backup-not-empty', 'backup-not-genesis']:
            with self.subTest(broken=broken), tempfile.TemporaryDirectory() as directory:
                selection = {'operation': 'fixture.operation', **{key: 'bound-' + key for key in
                    BINDING_KEYS}}
                vector = Path(directory) / 'vector.json'
                vector.write_text(json.dumps({'prerequisites': [], 'invocation': {'operation': 'fixture.operation', 'kind': 'command'}, 'postconditions': []}))
                selection.update(vector=vector, plan={'actions': [{'step': '/invocation'}]})
                def child(command, environment, output, timeout, *, cancel):
                    (output / 'tests.xml').write_text(self.xml())
                    binding = selection_binding(selection)
                    if broken == 'binding': binding['planSha256'] = 'stale-plan'
                    phases = [{'head': 'cli', 'phase': '/invocation', 'operation': 'fixture.operation', 'kind': 'command', 'result': 'passed', 'attempts': [{'result': 'passed', 'exitCode': 0}]}]
                    if broken == 'phase-missing': phases = []
                    if broken == 'phase-duplicated': phases *= 2
                    if broken == 'command-repeated': phases[0]['attempts'] *= 2
                    if broken == 'command-omitted': phases[0]['attempts'] = []
                    if broken == 'phase-exit': phases[0]['attempts'][-1]['exitCode'] = 2
                    (output / 'live-result.json').write_text(json.dumps({
                        'operation': 'wrong' if broken == 'operation' else 'fixture.operation',
                        'result': 'failed' if broken == 'semantic-result' else 'passed', 'binding': binding, 'phases': phases}))
                    runtime = output / 'runtime'; runtime.mkdir()
                    backup_file = (output if broken == 'backup-outside' else runtime) / 'initial-empty.rdb'
                    backup_file.write_bytes(b'' if broken == 'backup-empty' else b'not an RDB' if broken == 'backup-header' else b'REDIS0011fixture')
                    backup_hash = hashlib.sha256(backup_file.read_bytes()).hexdigest()
                    if broken == 'backup-missing': backup_file.unlink()
                    if broken == 'backup-changed': backup_file.write_bytes(b'REDIS0011changed')
                    backup = {'sha256': backup_hash, 'backupFile': str(backup_file),
                              'databaseSize': 1 if broken == 'backup-not-empty' else 0,
                              'createdBeforeApplications': broken != 'backup-not-genesis'}
                    stopped = good_stopped.copy()
                    if broken == 'cleanup': stopped['redis'] = None
                    if broken == 'cleanup-missing': del stopped['sentry']
                    owned = {'commandExitCode': 1 if broken == 'child-exit' else 0,
                             'prerequisitesReady': broken != 'prerequisite',
                             'ownedInfrastructureStopped': stopped, 'initialRedisBackup': backup}
                    owned.update(invalid_owned.get(broken, {}))
                    receipt = json.dumps(owned)
                    if broken == 'ownership-duplicate-status':
                        receipt = '{"commandExitCode": false, ' + receipt[1:]
                    if broken == 'ownership-duplicate-service':
                        receipt = receipt.replace('"ownedInfrastructureStopped": {',
                                                  '"ownedInfrastructureStopped": {"redis": false, ', 1)
                    (runtime / 'result.json').write_text(receipt)
                    bootstrap_backup = backup_file
                    if broken == 'bootstrap-backup-path':
                        bootstrap_backup = runtime / 'different-empty.rdb'
                        bootstrap_backup.write_bytes(backup_file.read_bytes())
                    bootstrap_receipt = json.dumps({
                        'result': 'passed', 'sourceCommit': '0123456789abcdef0123456789abcdef01234567',
                        'activationCount': 1, 'readinessObserved': True,
                        'backupReference': 'sha256:' + backup_hash + ';file:' + str(bootstrap_backup),
                        **bootstrap_overrides.get(broken, {})})
                    if broken in duplicate_bootstrap_members:
                        bootstrap_receipt = '{' + duplicate_bootstrap_members[broken] + bootstrap_receipt[1:]
                    (output / 'writer-bootstrap.json').write_text(bootstrap_receipt)
                    (output / 'child.stdout.txt').write_text('Isolated run: ' + str(runtime) + '\n')
                    return 0
                read_regular = lane._read_regular_capped
                def read(path, *args, **kwargs):
                    if broken == 'bootstrap-interrupted' and path.name == 'writer-bootstrap.json':
                        raise SystemExit(143)
                    return read_regular(path, *args, **kwargs)
                selections = [selection]
                if broken == 'selected-subset':
                    selections = [{'operation': 'fixture.first'}, selection]
                elif broken in duplicate_cases:
                    selections.append(dict(selection, operation='fixture.later'))
                arguments = ['--output', directory]
                if broken == 'selected-subset': arguments.extend(['--operation', 'fixture.operation'])
                with patch.object(lane, 'preflight', return_value=selections), \
                        patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                        patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                        patch.object(lane, '_read_regular_capped', side_effect=read), \
                        patch.object(lane, 'bounded_child', side_effect=child) as process, \
                        redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                    if broken == 'bootstrap-interrupted':
                        with self.assertRaises(SystemExit):
                            lane.main(arguments)
                    else:
                        self.assertEqual(0 if broken in (None, 'selected-subset') else 1, lane.main(arguments))
                result = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual(broken is None, result['fullLiveAccepted'])
                if broken in bootstrap_overrides:
                    self.assertEqual('failed', result['vectors'][0]['result'])
                    self.assertEqual('VectorError: fixture.operation: private writer bootstrap is missing or not bound to its genesis backup',
                                     result['vectors'][0]['error'])
                if broken in duplicate_bootstrap_members:
                    self.assertEqual('failed', result['vectors'][0]['result'])
                    self.assertEqual(0, result['vectors'][0]['exitCode'])
                    self.assertEqual('VectorError: fixture.operation: unreadable writer bootstrap receipt: '
                                     'Duplicate member in writer bootstrap receipt.', result['vectors'][0]['error'])
                if broken in invalid_owned:
                    self.assertEqual('failed', result['vectors'][0]['result'])
                    self.assertEqual('VectorError: fixture.operation: private runtime did not prove successful cleanup',
                                     result['vectors'][0]['error'])
                if broken in duplicate_cases:
                    process.assert_called_once()
                    self.assertEqual(f'FAILED: full live acceptance=False; receipt: {Path(directory) / "live-lane.json"}\n',
                                     stdout.getvalue())
                    self.assertEqual('', stderr.getvalue())
                    self.assertEqual('failed', result['result'])
                    self.assertTrue(result['failFastTriggered'])
                    self.assertEqual('fixture.operation: wrapper initialization failed: missing or unreadable runtime receipt',
                                     result['failFastReason'])
                    self.assertEqual(0, result['vectors'][0]['exitCode'])
                    self.assertEqual('VectorError: fixture.operation: unreadable isolated runtime receipt: '
                                     'Duplicate member in ownership receipt.', result['vectors'][0]['error'])
                    self.assertEqual(['failed', 'skipped-fail-fast'], [item['result'] for item in result['vectors']])
                if broken == 'selected-subset':
                    process.assert_called_once()
                    command = process.call_args.args[0]
                    self.assertEqual(1, command.count('-trait'))
                    self.assertEqual('Operation=fixture.operation', command[command.index('-trait') + 1])
                    self.assertEqual('partial', result['result'])
                    self.assertEqual(['fixture.operation'], [item['operation'] for item in result['vectors']])
                if broken == 'bootstrap-interrupted':
                    self.assertEqual('failed', result['vectors'][0]['result'])
                    self.assertEqual(143, result['vectors'][0]['exitCode'])
                if broken and broken.startswith('backup-'):
                    self.assertIn('genesis backup', result['vectors'][0]['error'])

    def test_group_lookup_ignores_unrelated_unreadable_or_truncated_stat(self):
        with tempfile.TemporaryDirectory() as directory:
            proc = Path(directory)
            for name in ('10', '11', '12', '13', '14', 'nonpid'):
                (proc / name).mkdir()
            (proc / '11/stat').write_bytes(b'11 (truncated command)')
            (proc / '12/stat').write_bytes(b'12 (truncated group) S 1')
            (proc / '13/stat').write_bytes(b'13 (zombie) Z 1 800')
            (proc / '14/stat').write_bytes(b'14 (unparsable group) S 1 xxx')
            read_file = Path.read_bytes

            def read(path):
                if path.parent.name == '10':
                    raise PermissionError('unreadable stat')
                return read_file(path)

            with patch.object(lane, 'Path', return_value=proc), patch.object(lane.sys, 'platform', 'linux'), \
                    patch.object(Path, 'read_bytes', autospec=True, side_effect=read), \
                    patch.object(lane.os, 'killpg') as kill, \
                    patch.object(lane.os, 'getpgid', return_value=999) as get_group:
                self.assertFalse(lane.group_has_live_members(800))
                self.assertEqual({10, 11, 12, 14}, {call.args[0] for call in get_group.call_args_list})
                get_group.side_effect = lambda pid: 800 if pid == 10 else 999
                self.assertTrue(lane.group_has_live_members(800))
                self.assertEqual([(800, 0), (800, 0)], [call.args for call in kill.call_args_list])

    def test_group_stop_reports_owned_survivors_after_the_sigkill_deadline(self):
        from unittest.mock import Mock

        child = Mock(pid=800, args=['synthetic-child'])
        with patch.object(lane.os, 'killpg') as kill, \
                patch.object(lane, 'group_has_live_members', return_value=True) as group_alive, \
                patch.object(lane.time, 'monotonic', side_effect=[100, 121, 121, 127]):
            with self.assertRaises(subprocess.TimeoutExpired) as error:
                lane.stop_child_group(child)
        self.assertEqual(child.args, error.exception.cmd)
        self.assertEqual(lane.KILL_GROUP_GRACE_SECONDS, error.exception.timeout)
        self.assertEqual([(800, signal.SIGTERM), (800, signal.SIGKILL)], [call.args for call in kill.call_args_list])
        self.assertEqual([(800,), (800,)], [call.args for call in group_alive.call_args_list])
        self.assertEqual(2, child.poll.call_count)
        child.wait.assert_not_called()

    def test_real_child_deadline_stops_only_its_owned_process_group(self):
        import subprocess
        import os
        import sys
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            command = [sys.executable, '-c', 'import os,time; print(os.getpid(),flush=True); time.sleep(60)']
            self.assertEqual(124, lane.bounded_child(command, os.environ.copy(), output, .2))
            pid = int((output / 'child.stdout.txt').read_text())
            with self.assertRaises(ProcessLookupError): os.kill(pid, 0)

    def test_completed_child_status_wins_over_concurrent_cancellation_or_deadline(self):
        from threading import Event

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane.subprocess, 'Popen') as popen, \
                patch.object(lane, 'stop_child_group') as stop:
            cancel = Event()
            popen.side_effect = lambda *a, **k: (cancel.set() or popen.return_value)
            for timeout in (0, 60):
                with self.subTest(timeout=timeout):
                    cancel.clear()
                    popen.return_value.poll.return_value = 17
                    self.assertEqual(17, lane.bounded_child([], {}, Path(directory), timeout, cancel=cancel))
            self.assertEqual(2, stop.call_count)
            popen.return_value.wait.assert_not_called()

    def test_forced_group_kill_waits_for_the_last_live_member(self):
        with patch.object(lane, 'group_has_live_members', side_effect=[True, True, False]) as live, \
                patch.object(lane.os, 'killpg') as kill, \
                patch.object(lane.time, 'monotonic', side_effect=[0, 20, 20, 20]), \
                patch.object(lane.time, 'sleep') as sleep, \
                patch.object(lane.subprocess, 'Popen') as popen:
            child = popen.return_value
            child.pid = 42
            lane.stop_child_group(child)
            self.assertEqual([(42, signal.SIGTERM), (42, signal.SIGKILL)], [call.args for call in kill.call_args_list])
            self.assertEqual(3, live.call_count)
            sleep.assert_called_once_with(.05)
            child.wait.assert_called_once_with(timeout=lane.KILL_GROUP_GRACE_SECONDS)

    def test_exited_launcher_still_has_its_surviving_group_stopped(self):
        import os
        import sys

        script = """
import os, pathlib, signal, sys, time
marker = pathlib.Path(sys.argv[1])
if os.fork():
    while not marker.exists():
        time.sleep(.01)
    sys.exit(0)
def stop(*_):
    marker.with_suffix('.stopped').write_text(str(os.getpid()))
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
stage = marker.with_suffix('.writing')
stage.write_text(str(os.getpid()))
stage.replace(marker)
time.sleep(60)
"""
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            marker = output / 'ready'
            with patch.object(lane, 'STOP_GROUP_GRACE_SECONDS', .3):
                try:
                    self.assertEqual(0, lane.bounded_child([sys.executable, '-c', script, str(marker)],
                                                           os.environ.copy(), output, 5))
                    self.assertEqual(marker.read_text(), marker.with_suffix('.stopped').read_text())
                    status = Path('/proc') / marker.read_text() / 'stat'
                    if status.exists():
                        self.assertEqual('Z', status.read_text().split(') ', 1)[1].split()[0])
                finally:
                    if marker.exists() and not marker.with_suffix('.stopped').exists():
                        try:
                            os.kill(int(marker.read_text()), 9)
                        except ProcessLookupError:
                            pass

    def test_outer_termination_stops_the_running_session_child_and_never_accepts(self):
        import os
        import signal
        import subprocess
        import sys
        import time
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            script = '''
import importlib.util,pathlib,sys
sys.path.insert(0,sys.argv[1])
spec=importlib.util.spec_from_file_location('lane',pathlib.Path(sys.argv[1])/'run-vectors.py')
lane=importlib.util.module_from_spec(spec); spec.loader.exec_module(lane)
from live_plans import BINDING_KEYS
operations=['fixture.first', 'fixture.second', 'fixture.unstarted']
selections=[{'operation':operation,**{key:key for key in BINDING_KEYS}} for operation in operations]
lane.preflight=lambda *args, **kwargs:selections
lane.expected_operations=lambda:operations
bounded_child=lane.bounded_child
def launch(command,environment,output,timeout,*,cancel):
    pid=pathlib.Path(sys.argv[2]) / (environment['MCPCLI_LIVE_OPERATION'] + '.pid')
    sleeper=[sys.executable,'-c','import os,pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(60)',str(pid)]
    return bounded_child(sleeper,environment,output,timeout,cancel=cancel)
lane.bounded_child=launch
lane.main(['--output',sys.argv[2],'--max-workers','2'])
'''
            process = subprocess.Popen([sys.executable, '-c', script, str(Path(__file__).resolve().parent), directory],
                                       env={**os.environ, 'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'},
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            pids = []
            try:
                deadline = time.monotonic() + 10
                while len(list(output.glob('*.pid'))) < 2 and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                pids = [int(path.read_text()) for path in output.glob('*.pid')]
                self.assertEqual(2, len(pids))
                receipt = output / 'live-lane.json'
                deadline = time.monotonic() + 2
                while True:
                    rows = [row['result'] for row in json.loads(receipt.read_text())['vectors']]
                    if rows == ['running', 'running', 'not-run'] or time.monotonic() >= deadline:
                        break
                    time.sleep(.01)
                self.assertEqual(['running', 'running', 'not-run'], rows)
                process.send_signal(signal.SIGTERM)
                process.communicate(timeout=30)
                self.assertEqual(143, process.returncode)
                for pid in pids:
                    with self.assertRaises(ProcessLookupError): os.kill(pid, 0)
                result = json.loads((output / 'live-lane.json').read_text())
                self.assertEqual('failed', result['result'])
                self.assertFalse(result['fullLiveAccepted'])
                self.assertTrue(result['failFastTriggered'])
                self.assertEqual(['fixture.first', 'fixture.second', 'fixture.unstarted'],
                                 [item['operation'] for item in result['vectors']])
                self.assertEqual(['failed', 'failed', 'skipped-fail-fast'],
                                 [item['result'] for item in result['vectors']])
                self.assertEqual([143, 143, None], [item.get('exitCode') for item in result['vectors']])
            finally:
                if process.poll() is None: process.kill()
                process.communicate(timeout=5)
                for pid in pids:
                    try: os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError: pass

    def test_two_workers_stop_active_and_unstarted_cases_on_immediate_failure(self):
        from threading import Barrier

        with tempfile.TemporaryDirectory() as directory:
            operations = [f'fixture.operation-{index}' for index in range(5)]
            selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
            receipt = Path(directory) / 'live-lane.json'
            rendezvous = Barrier(2)

            def failing_worker(command, environment, output, timeout, *, cancel):
                running = json.loads(receipt.read_text())
                operation = environment['MCPCLI_LIVE_OPERATION']
                self.assertEqual(command, next(row['command'] for row in running['vectors'] if row['operation'] == operation))
                rendezvous.wait(timeout=5)
                if operation == operations[0]:
                    return 124
                self.assertTrue(cancel.wait(timeout=5))
                return 143

            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=operations), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'bounded_child', side_effect=failing_worker) as child:
                self.assertEqual(1, lane.main(['--output', directory, '--max-workers', '2']))
            self.assertEqual(2, child.call_count)
            report = json.loads(receipt.read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertEqual('fixture.operation-0: child process timed out (exit 124)', report['failFastReason'])
            self.assertEqual([124, 143, None, None, None], [row.get('exitCode') for row in report['vectors']])
            self.assertEqual(['failed', 'failed', *['skipped-fail-fast'] * 3], [row['result'] for row in report['vectors']])

    def test_worker_failure_completed_during_publication_stops_refill(self):
        from concurrent.futures import Future

        operations = ['fixture.first', 'fixture.second', 'fixture.unstarted']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        first, second = Future(), Future()
        replace = Path.replace

        def publish(staged, path):
            rows = json.loads(staged.read_text())['vectors']
            if rows and rows[0]['result'] == 'passed' and not second.done():
                second.set_result({'result': 'failed', 'exitCode': 124})
            return replace(staged, path)

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=selections), \
                patch.object(lane, 'expected_operations', return_value=operations), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'ThreadPoolExecutor') as executor, \
                patch.object(lane, 'wait', side_effect=lambda *args, **kwargs:
                             (first.set_result({'result': 'passed'}) or {first}, {second})), \
                patch.object(Path, 'replace', autospec=True, side_effect=publish):
            executor.return_value.submit.side_effect = [first, second]
            self.assertEqual(1, lane.main(['--output', directory, '--max-workers', '2']))
            self.assertEqual(2, executor.return_value.submit.call_count)
            receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual(['passed', 'failed', 'skipped-fail-fast'], [row['result'] for row in receipt['vectors']])
            self.assertEqual('fixture.second: child process timed out (exit 124)', receipt['failFastReason'])

    def test_scheduler_failure_seals_counts_from_its_outcomes(self):
        operations = ['fixture.first', 'fixture.second', 'fixture.third']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        for phase in ('construct', 'submit'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as directory, \
                    patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=operations), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'ThreadPoolExecutor') as executor:
                failing = executor if phase == 'construct' else executor.return_value.submit
                failing.side_effect = RuntimeError(phase + ' failed')
                self.assertEqual(1, lane.main(['--output', directory]))
                receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertFalse(receipt['fullLiveAccepted'])
                self.assertEqual(f'RuntimeError: {phase} failed', receipt['error'])
                self.assertEqual(f'Live vector scheduler failed: RuntimeError: {phase} failed', receipt['failFastReason'])
                self.assertEqual((0, 0, 3), (receipt['passed'], receipt['failed'], receipt['skipped']))
                self.assertEqual(['skipped-fail-fast'] * 3, [row['result'] for row in receipt['vectors']])

    def test_only_completed_final_workers_do_not_trigger_fail_fast(self):
        from concurrent.futures import Future

        operations = ['fixture.first', 'fixture.second']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        first, second = Future(), Future()

        def finish(*args, **kwargs):
            first.set_result({'result': 'failed', 'exitCode': 124})
            second.set_result({'result': 'passed'})

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=selections), \
                patch.object(lane, 'expected_operations', return_value=operations), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'ThreadPoolExecutor') as executor, \
                patch.object(lane, 'wait', side_effect=finish):
            executor.return_value.submit.side_effect = [first, second]
            self.assertEqual(1, lane.main(['--output', directory, '--max-workers', '2']))
            receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertFalse(receipt['failFastTriggered'])
            self.assertIsNone(receipt['failFastReason'])
            self.assertEqual(['failed', 'passed'], [row['result'] for row in receipt['vectors']])

    def test_abnormal_worker_failure_is_retained_and_stops_pending_work(self):
        from concurrent.futures import Future

        operations = ['fixture.first', 'fixture.second']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        crashed = Future()
        crashed.set_exception(SystemExit(97))
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=selections), \
                patch.object(lane, 'expected_operations', return_value=operations), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'ThreadPoolExecutor') as executor:
            executor.return_value.submit.return_value = crashed
            with self.assertRaises(SystemExit) as interruption:
                lane.main(['--output', directory, '--max-workers', '1'])
            self.assertEqual(97, interruption.exception.code)
            receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
            executor.return_value.submit.assert_called_once()
            self.assertEqual(['failed', 'skipped-fail-fast'], [row['result'] for row in receipt['vectors']])
            self.assertEqual('SystemExit: 97', receipt['vectors'][0]['error'])
            self.assertEqual('fixture.first: worker failed: SystemExit: 97', receipt['failFastReason'])

    def test_final_abnormal_worker_failure_is_not_a_scheduler_failure_or_fail_fast(self):
        from concurrent.futures import Future

        operation = 'fixture.final'
        selection = {'operation': operation, **{key: key for key in BINDING_KEYS}}
        crashed = Future()
        crashed.set_exception(SystemExit(97))
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=[selection]), \
                patch.object(lane, 'expected_operations', return_value=[operation]), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'ThreadPoolExecutor') as executor:
            executor.return_value.submit.return_value = crashed
            with self.assertRaises(SystemExit) as interruption:
                lane.main(['--output', directory])
            self.assertEqual(97, interruption.exception.code)
            receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual(('failed', False, 'SystemExit: 97'), (
                receipt['result'], receipt['fullLiveAccepted'], receipt['error']))
            self.assertEqual(('failed', 'SystemExit: 97'), (receipt['vectors'][0]['result'], receipt['vectors'][0]['error']))
            self.assertEqual((False, None, 0), (receipt['failFastTriggered'], receipt['failFastReason'], receipt['skipped']))

    def test_worker_failure_and_sigterm_seal_active_siblings_without_overwriting_the_first_reason(self):
        from concurrent.futures import Future

        operations = ['fixture.first', 'fixture.crashed-sibling', 'fixture.incomplete-sibling', 'fixture.unstarted']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        first, crashed, incomplete = Future(), Future(), Future()

        def finish_first(active, **_):
            self.assertEqual([first, crashed, incomplete], list(active))
            first.set_exception(SystemExit(97))

        def shutdown(*, wait, cancel_futures):
            self.assertTrue(wait)
            self.assertTrue(cancel_futures)
            self.assertTrue(all(call.args[-1].is_set() for call in executor.return_value.submit.call_args_list))
            signal.raise_signal(signal.SIGTERM)
            crashed.set_exception(KeyboardInterrupt('sibling interrupted'))
            incomplete.set_result({})

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=selections), \
                patch.object(lane, 'expected_operations', return_value=operations), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'ThreadPoolExecutor') as executor, \
                patch.object(lane, 'wait', side_effect=finish_first):
            executor.return_value.submit.side_effect = [first, crashed, incomplete]
            executor.return_value.shutdown.side_effect = shutdown
            with self.assertRaises(SystemExit) as interruption:
                lane.main(['--output', directory, '--max-workers', '3'])
            self.assertEqual(143, interruption.exception.code)
            receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('fixture.first: worker failed: SystemExit: 97', receipt['failFastReason'])
            self.assertEqual(('failed', False, 'SystemExit: 143', 0, 3, 1),
                             tuple(receipt[key] for key in ('result', 'fullLiveAccepted', 'error', 'passed', 'failed', 'skipped')))
            self.assertEqual([
                ('failed', 'SystemExit: 97', None),
                ('failed', 'KeyboardInterrupt: sibling interrupted', 143),
                ('failed', 'Live vector execution was interrupted.', 143),
                ('skipped-fail-fast', None, None),
            ], [(row['result'], row.get('error'), row.get('exitCode')) for row in receipt['vectors']])

    def test_initial_receipt_failure_is_reported_once_and_never_starts_preflight(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(io.StringIO()) as stderr, \
                redirect_stdout(io.StringIO()) as stdout, \
                patch.object(lane.tempfile, 'NamedTemporaryFile', side_effect=PermissionError('receipt is unwritable')) as stage, \
                patch.object(lane, 'preflight') as preflight:
            self.assertEqual(1, lane.main(['--output', directory, '--preflight-only']))
            self.assertEqual('PermissionError: receipt is unwritable\n', stderr.getvalue())
            self.assertEqual('', stdout.getvalue())
            self.assertEqual([], list(Path(directory).iterdir()))
            preflight.assert_not_called()
            stage.assert_called_once()

    def test_output_mkdir_failure_reports_original_error_without_attempting_publication(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(io.StringIO()) as stderr, \
                patch.object(lane.tempfile, 'NamedTemporaryFile') as stage, \
                patch.object(lane, 'preflight') as preflight:
            output = Path(directory) / 'already-a-file'
            output.write_text('leave me alone')
            self.assertEqual(1, lane.main(['--output', str(output), '--preflight-only']))
            self.assertIn('FileExistsError:', stderr.getvalue())
            self.assertEqual('leave me alone', output.read_text())
            preflight.assert_not_called()
            stage.assert_not_called()

    def test_term_during_initial_invalidation_seals_refusal_before_preflight(self):
        import signal

        previous_handler = signal.signal(signal.SIGTERM, lambda *_: None)
        self.addCleanup(signal.signal, signal.SIGTERM, previous_handler)
        replace = Path.replace
        initial = True

        def publish(staged, receipt):
            nonlocal initial
            if initial:
                initial = False
                signal.raise_signal(signal.SIGTERM)
            return replace(staged, receipt)

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight') as preflight, \
                patch.object(Path, 'replace', autospec=True, side_effect=publish):
            receipt = Path(directory) / 'live-lane.json'
            receipt.write_text('{"result":"passed","fullLiveAccepted":true}')
            with self.assertRaises(SystemExit) as error:
                lane.main(['--output', directory, '--preflight-only'])
            self.assertEqual(143, error.exception.code)
            preflight.assert_not_called()
            self.assertFalse(json.loads(receipt.read_text())['fullLiveAccepted'])

    def test_sigterm_during_final_receipt_publication_seals_refusal(self):
        import signal

        leaked_signals = []
        previous_handler = signal.signal(signal.SIGTERM, lambda *_: leaked_signals.append(signal.SIGTERM))
        self.addCleanup(signal.signal, signal.SIGTERM, previous_handler)
        operations = ['fixture.first', 'fixture.second']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        replace = Path.replace

        def interrupt_publication(staged, receipt):
            accepted = json.loads(staged.read_text())['fullLiveAccepted']
            published = replace(staged, receipt)
            signal_before_seal = accepted or json.loads(receipt.read_text()).get('error') == 'SystemExit: 143'
            if signal_before_seal:
                signal.raise_signal(signal.SIGTERM)
            return published

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=selections), \
                patch.object(lane, 'expected_operations', return_value=operations), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'run_vector', side_effect=lambda _, outcome, *args: dict(outcome, result='passed')), \
                patch.object(Path, 'replace', autospec=True, side_effect=interrupt_publication):
            with self.assertRaises(SystemExit) as error:
                lane.main(['--output', directory, '--max-workers', '2'])
            self.assertEqual(143, error.exception.code)
            receipt = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', receipt['result'])
            self.assertFalse(receipt['fullLiveAccepted'])
            self.assertEqual('Live vector runner received SIGTERM.', receipt['failFastReason'])
            self.assertEqual([], leaked_signals)
            self.assertEqual(['passed', 'passed'], [row['result'] for row in receipt['vectors']])

    def test_sigterm_just_before_restoring_handler_refuses_acceptance(self):
        original_handler = signal.getsignal(signal.SIGTERM)
        configure = signal.signal
        operations = ['fixture.first', 'fixture.second']
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory) / 'live-lane.json'
            def reconfigure(signum, handler):
                if handler == original_handler and json.loads(receipt.read_text())['fullLiveAccepted']:
                    signal.raise_signal(signal.SIGTERM)
                return configure(signum, handler)
            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=operations), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'run_vector', side_effect=lambda _, outcome, *args: dict(outcome, result='passed')), \
                    patch.object(lane.signal, 'signal', side_effect=reconfigure):
                with self.assertRaises(SystemExit) as error:
                    lane.main(['--output', directory, '--max-workers', '2'])
            self.assertEqual(143, error.exception.code)
            self.assertFalse(json.loads(receipt.read_text())['fullLiveAccepted'])
            self.assertEqual(original_handler, signal.getsignal(signal.SIGTERM))

    def test_interruption_publication_failure_is_not_retried_and_preserves_signal_exit(self):
        original_handler = signal.getsignal(signal.SIGTERM)
        replace = Path.replace

        def interrupt_publication(staged, receipt):
            if json.loads(staged.read_text())['result'] == 'pending':
                published = replace(staged, receipt)
                signal.raise_signal(signal.SIGTERM)
                return published
            raise OSError('refusal storage disappeared')

        with tempfile.TemporaryDirectory() as directory, redirect_stderr(io.StringIO()) as stderr, \
                patch.object(lane, 'preflight') as preflight, \
                patch.object(Path, 'replace', autospec=True, side_effect=interrupt_publication) as publish:
            receipt = Path(directory) / 'live-lane.json'
            receipt.write_text('{"result":"passed","fullLiveAccepted":true}')
            with self.assertRaises(SystemExit) as error:
                lane.main(['--output', directory, '--preflight-only'])
            self.assertEqual(143, error.exception.code)
            self.assertEqual('Could not publish the interrupted live vector receipt: refusal storage disappeared\n',
                             stderr.getvalue())
            self.assertEqual(2, publish.call_count)
            self.assertFalse(json.loads(receipt.read_text())['fullLiveAccepted'])
            self.assertEqual([receipt], list(Path(directory).iterdir()))
            self.assertEqual(original_handler, signal.getsignal(signal.SIGTERM))
            preflight.assert_not_called()

    def test_interruption_after_acceptance_revokes_only_this_runs_published_acceptance(self):
        original_handler = signal.getsignal(signal.SIGTERM)
        operation = 'fixture.final'
        selection = {'operation': operation, **{key: key for key in BINDING_KEYS}}
        replace = Path.replace

        for mode in ('before-refusal-replace', 'after-refusal-replace', 'unrelated-replace', 'unrelated-rewrite'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / 'live-lane.json'
                publications = []
                replacement = None

                def interrupt_publication(staged, receipt):
                    nonlocal replacement
                    document = json.loads(staged.read_text())
                    if document['fullLiveAccepted']:
                        publications.append(document)
                        published = replace(staged, receipt)
                        self.assertTrue(json.loads(receipt.read_text())['fullLiveAccepted'])
                        signal.raise_signal(signal.SIGTERM)
                        return published
                    if document.get('error') == 'SystemExit: 143':
                        publications.append(document)
                        if mode == 'after-refusal-replace':
                            replace(staged, receipt)
                        elif mode == 'unrelated-replace':
                            # Same bytes on a different file must not be revoked.
                            replacement = receipt.read_bytes()
                            other = receipt.with_name('another-run.json')
                            other.write_bytes(replacement)
                            replace(other, receipt)
                        elif mode == 'unrelated-rewrite':
                            # Different bytes of the same size, on the same file.
                            run_id = document['runId'].encode()
                            replacement = receipt.read_bytes().replace(run_id, b'Z' * len(run_id))
                            receipt.write_bytes(replacement)
                        raise OSError('refusal publication failed')
                    return replace(staged, receipt)

                with patch.object(lane, 'preflight', return_value=[selection]), \
                        patch.object(lane, 'expected_operations', return_value=[operation]), \
                        patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                        patch.object(lane, 'run_vector', side_effect=lambda _, outcome, *args: dict(outcome, result='passed')), \
                        patch.object(Path, 'replace', autospec=True, side_effect=interrupt_publication), \
                        redirect_stderr(io.StringIO()) as stderr:
                    with self.assertRaises(SystemExit) as error:
                        lane.main(['--output', directory])
                self.assertEqual(143, error.exception.code)
                self.assertEqual('Could not publish the interrupted live vector receipt: refusal publication failed\n',
                                 stderr.getvalue())
                self.assertEqual([True, False], [document['fullLiveAccepted'] for document in publications])
                self.assertEqual(original_handler, signal.getsignal(signal.SIGTERM))
                if mode == 'before-refusal-replace':
                    self.assertFalse(target.exists())
                elif mode == 'after-refusal-replace':
                    self.assertEqual(publications[1], json.loads(target.read_text()))
                else:
                    self.assertEqual(replacement, target.read_bytes())

    def test_child_selector_lists_exactly_its_operation_case_from_built_tests(self):
        from concurrent.futures import ThreadPoolExecutor
        import subprocess
        operations = lane.expected_operations()
        selections = [{'operation': operation, **{key: key for key in BINDING_KEYS}} for operation in operations]
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=selections), \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'bounded_child', return_value=1) as child:
            self.assertEqual(1, lane.main(['--output', directory, '--max-failures', '0']))
        self.assertEqual(len(operations), child.call_count)
        selectors = []
        for call in child.call_args_list:
            # Run the exact isolated selector against the built assembly, listing instead of writing results.
            selector = list(call.args[0][call.args[0].index('--') + 1:])
            index = selector.index('-result-xml')
            selector[index:index + 2] = ['-list', 'tests']
            selectors.append(selector)
        with ThreadPoolExecutor(max_workers=min(8, len(selectors))) as pool:
            results = list(pool.map(
                lambda selector: subprocess.run(selector, cwd=lane.ROOT, capture_output=True, text=True, timeout=60, check=True),
                selectors,
            ))
        for operation, listed in zip(operations, results):
            with self.subTest(operation=operation):
                self.assertEqual(['Hexalith.McpCli.Integration.Tests.LiveVectorTests.ApprovedVectorHasPersistentSemantics(operation: "' + operation + '")'],
                                 [line for line in listed.stdout.splitlines() if line.startswith('Hexalith.McpCli.Integration.Tests.')])

    def test_explicit_host_selection_is_forwarded_privately_to_child(self):
        with tempfile.TemporaryDirectory() as directory:
            selected_host = Path(directory) / 'custom host.dll'
            selection = {'operation': 'fixture.operation', **{key: key for key in BINDING_KEYS}}
            with patch.object(lane, 'preflight', return_value=[selection]) as preflight, \
                    patch.object(lane, 'expected_operations', return_value=['fixture.operation']), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/runtime'}), \
                    patch.object(lane, 'bounded_child', return_value=1) as child:
                self.assertEqual(1, lane.main(['--output', directory, '--host', str(selected_host)]))
            self.assertEqual(selected_host.resolve(), preflight.call_args.args[0])
            self.assertEqual(str(selected_host.resolve()), child.call_args.args[1]['MCPCLI_LIVE_HOST'])
            self.assertEqual(selection_binding(selection), json.loads(child.call_args.args[1]['MCPCLI_LIVE_BINDING']))

    def write_wrapper_receipt(self, output: Path, *, prerequisites_ready: bool = True,
                              error=None, command_exit_code: int = 1, omit_stdout_line: bool = False) -> Path:
        runtime = output / 'runtime'
        runtime.mkdir(exist_ok=True)
        receipt = {'commandExitCode': command_exit_code, 'prerequisitesReady': prerequisites_ready,
                   'ownedInfrastructureStopped': {name: 0 for name in ('sentry', 'redis', 'placement', 'scheduler')}}
        if error is not None:
            receipt['error'] = error
        (runtime / 'result.json').write_text(json.dumps(receipt))
        if not omit_stdout_line:
            (output / 'child.stdout.txt').write_text('Isolated run: ' + str(runtime) + '\n')
        else:
            (output / 'child.stdout.txt').write_text('unshare failed\n')
        return runtime

    def test_immediate_fail_fast_requires_typed_wrapper_process_statuses(self):
        invalid_exit = 'wrapper initialization failed: invalid commandExitCode'
        incomplete = 'wrapper initialization failed: incomplete ownedInfrastructureStopped'
        cases = (
            ({'commandExitCode': 124}, 'child process timed out (exit 124)'),
            ({'commandExitCode': 0}, 'wrapper initialization failed: nonzero wrapper exit contradicts commandExitCode=0'),
            ({'commandExitCode': -signal.SIGTERM}, None),
            *(({'commandExitCode': value}, invalid_exit) for value in (False, 1.0, '1', 124.0, None, -signal.NSIG, 256)),
            ({'prerequisitesReady': 1}, 'wrapper initialization failed: prerequisitesReady is not true'),
            ({'error': None}, 'wrapper initialization failed: runtime receipt reported error'),
            ({'cleanupErrors': {}}, 'wrapper initialization failed: runtime receipt reported error'),
            *(({'ownedInfrastructureStopped': {'sentry': 0, 'redis': value, 'placement': 0, 'scheduler': 0}}, incomplete)
              for value in (False, 0.0, '0', None, -signal.NSIG, 256)),
            ({'ownedInfrastructureStopped': ['sentry', 'redis', 'placement', 'scheduler']}, incomplete),
            ({'ownedInfrastructureStopped': {'sentry': 0, 'redis': -signal.SIGTERM,
                                             'placement': -signal.NSIG + 1, 'scheduler': 255}}, None),
        )
        for changes, expected in cases:
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as directory:
                output = Path(directory)
                runtime = self.write_wrapper_receipt(output)
                receipt_path = runtime / 'result.json'
                receipt = json.loads(receipt_path.read_text())
                receipt.update(changes)
                receipt_path.write_text(json.dumps(receipt))
                (output / 'tests.xml').write_text(self.xml(total='1', passed='0', failed='1', result='Fail'))
                self.assertEqual(expected, lane.classify_immediate_fail_fast(output, 1))

    def test_negative_max_failures_fails_before_preflight_with_vector_error(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                patch.object(lane, 'preflight') as preflight, \
                patch.object(lane, 'bounded_child') as child:
            self.assertEqual(1, lane.main(['--output', directory, '--max-failures', '-1']))
            preflight.assert_not_called()
            child.assert_not_called()
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertIn('VectorError: --max-failures must be 0 or greater.', report['error'])

    def test_threshold_fail_fast_aborts_after_two_normal_failures_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            selections = [{'operation': f'fixture.operation-{i}', **{key: key for key in BINDING_KEYS}} for i in range(5)]

            def normal_failure(_command, environment, output, _timeout, *, cancel):
                operation = environment['MCPCLI_LIVE_OPERATION']
                self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                (output / 'tests.xml').write_text(
                    self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail', operation=operation))
                return 1

            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'bounded_child', side_effect=normal_failure) as child:
                self.assertEqual(1, lane.main(['--output', directory]))
            self.assertEqual(2, child.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertTrue(report['failFastTriggered'])
            self.assertIn('--max-failures 2', report['failFastReason'])
            self.assertEqual(0, report['passed'])
            self.assertEqual(2, report['failed'])
            self.assertEqual(3, report['skipped'])
            self.assertEqual(['failed', 'failed', 'skipped-fail-fast', 'skipped-fail-fast', 'skipped-fail-fast'],
                             [item['result'] for item in report['vectors']])

    def test_immediate_fail_fast_aborts_on_timeout_wrapper_or_fixture_init_failure(self):
        modes = ('exit-124', 'wrapper-missing-receipt', 'wrapper-prerequisites-false', 'wrapper-error', 'wrapper-cleanup-error',
                 'fixture-missing-xml', 'fixture-unreadable-xml', 'fixture-malformed-xml', 'fixture-unknown-encoding',
                 'fixture-unsupported-encoding', 'fixture-xml-errors')
        encodings = {'fixture-unknown-encoding': 'unknown-encoding', 'fixture-unsupported-encoding': 'cp932'}
        for mode in modes:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                selections = [{'operation': f'fixture.operation-{i}', **{key: key for key in BINDING_KEYS}} for i in range(4)]

                def failing_child(_command, environment, output, _timeout, *, cancel):
                    operation = environment['MCPCLI_LIVE_OPERATION']
                    if mode == 'exit-124':
                        return 124
                    if mode == 'wrapper-missing-receipt':
                        self.write_wrapper_receipt(output, omit_stdout_line=True)
                        return 1
                    if mode == 'wrapper-prerequisites-false':
                        self.write_wrapper_receipt(output, prerequisites_ready=False)
                        return 1
                    if mode == 'wrapper-error':
                        self.write_wrapper_receipt(output, prerequisites_ready=True,
                                                   error={'type': 'RuntimeError', 'message': 'private sentry failed'})
                        return 1
                    runtime = self.write_wrapper_receipt(output, prerequisites_ready=True)
                    if mode == 'wrapper-cleanup-error':
                        receipt = runtime / 'result.json'
                        owned = json.loads(receipt.read_text())
                        owned['cleanupErrors'] = {'command': 'TimeoutExpired'}
                        receipt.write_text(json.dumps(owned))
                        (output / 'tests.xml').write_text(
                            self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail', operation=operation))
                        return 1
                    if mode == 'fixture-missing-xml':
                        return 1
                    if mode == 'fixture-unreadable-xml':
                        (output / 'tests.xml').write_text(self.xml(operation=operation))
                        return 1
                    if mode == 'fixture-malformed-xml':
                        (output / 'tests.xml').write_text('<assemblies><broken')
                        return 1
                    if mode in encodings:
                        (output / 'tests.xml').write_text(f'<?xml version="1.0" encoding="{encodings[mode]}"?><assemblies/>')
                        return 1
                    if mode == 'fixture-xml-errors':
                        (output / 'tests.xml').write_text(
                            self.xml(total='1', passed='0', failed='0', skipped='0', errors='1', result='Fail', operation=operation))
                        return 1
                    return 1

                read_regular = lane._read_regular_capped

                def read(path, *args, **kwargs):
                    if mode == 'fixture-unreadable-xml' and path.name == 'tests.xml':
                        raise PermissionError(errno.EACCES, 'synthetic read refusal')
                    return read_regular(path, *args, **kwargs)

                with patch.object(lane, 'preflight', return_value=selections), \
                        patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                        patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                        patch.object(lane, '_read_regular_capped', side_effect=read), \
                        patch.object(lane, 'bounded_child', side_effect=failing_child) as child:
                    self.assertEqual(1, lane.main(['--output', directory]))
                self.assertEqual(1, child.call_count)
                report = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertFalse(report['fullLiveAccepted'])
                self.assertTrue(report['failFastTriggered'])
                self.assertIsInstance(report['failFastReason'], str)
                self.assertTrue(report['failFastReason'])
                if mode in encodings:
                    self.assertEqual('fixture.operation-0: fixture initialization failed: malformed tests.xml', report['failFastReason'])
                elif mode == 'fixture-missing-xml':
                    self.assertEqual('fixture.operation-0: fixture initialization failed: missing tests.xml', report['failFastReason'])
                elif mode == 'fixture-unreadable-xml':
                    self.assertEqual('fixture.operation-0: fixture initialization failed: unreadable tests.xml', report['failFastReason'])
                self.assertEqual(1, report['failed'])
                self.assertEqual(3, report['skipped'])
                self.assertEqual(['failed', 'skipped-fail-fast', 'skipped-fail-fast', 'skipped-fail-fast'],
                                 [item['result'] for item in report['vectors']])

    def test_immediate_fail_fast_classifies_xml_through_the_guarded_read(self):
        cases = (
            ('present', 1, None),
            ('missing', 1, 'fixture initialization failed: missing tests.xml'),
            ('directory', 1, 'fixture initialization failed: malformed tests.xml'),
            ('permission-refusal', 1, 'fixture initialization failed: unreadable tests.xml'),
            ('io-error', 1, 'fixture initialization failed: unreadable tests.xml'),
            ('timeout', 124, 'child process timed out (exit 124)'),
        )
        for state, exit_code, expected in cases:
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                output = Path(directory)
                runtime = self.write_wrapper_receipt(output)
                xml = output / 'tests.xml'
                if state == 'directory':
                    xml.mkdir()
                elif state != 'missing':
                    xml.write_text(self.xml())
                read_regular = lane._read_regular_capped
                opened = []

                def read(path, *args, **kwargs):
                    opened.append(path)
                    if path == xml:
                        if state == 'permission-refusal':
                            raise PermissionError(errno.EACCES, 'synthetic read refusal')
                        if state == 'io-error':
                            raise OSError(errno.EIO, 'synthetic I/O failure')
                    return read_regular(path, *args, **kwargs)

                # Path predicates can throw on access errors and are not an authority for the read.
                with patch.object(Path, 'is_symlink', side_effect=PermissionError('synthetic metadata refusal')), \
                        patch.object(Path, 'exists', side_effect=PermissionError('synthetic metadata refusal')), \
                        patch.object(lane, '_read_regular_capped', side_effect=read):
                    self.assertEqual(expected, lane.classify_immediate_fail_fast(output, exit_code))
                self.assertEqual([] if state == 'timeout' else [output / 'child.stdout.txt', runtime / 'result.json', xml], opened)

    def test_max_failures_zero_disables_immediate_and_threshold_fail_fast(self):
        with tempfile.TemporaryDirectory() as directory:
            selections = [{'operation': f'fixture.operation-{i}', **{key: key for key in BINDING_KEYS}} for i in range(4)]

            def mixed_failures(_command, environment, output, _timeout, *, cancel):
                op = environment['MCPCLI_LIVE_OPERATION']
                if op.endswith('-0'):
                    return 124
                return 1

            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'bounded_child', side_effect=mixed_failures) as child:
                self.assertEqual(1, lane.main(['--output', directory, '--max-failures', '0']))
            self.assertEqual(4, child.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertFalse(report['failFastTriggered'])
            self.assertIsNone(report['failFastReason'])
            self.assertEqual(4, report['failed'])
            self.assertEqual(0, report['skipped'])

    def test_preflight_only_receipt_initializes_skipped_zero(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane, 'preflight', return_value=[{'operation': 'fixture.operation'}]), \
                patch.object(lane, 'expected_operations', return_value=['fixture.operation']), \
                patch.object(lane, 'bounded_child') as child, redirect_stdout(io.StringIO()):
            self.assertEqual(0, lane.main(['--output', directory, '--preflight-only']))
            child.assert_not_called()
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual(0, report['skipped'])
            self.assertFalse(report['failFastTriggered'])
            self.assertIsNone(report['failFastReason'])

    def test_immediate_fail_fast_catches_real_xunit_initialize_async_skip_and_incomplete_cleanup(self):
        import os
        import subprocess
        import sys
        for mode in ('real-xunit-initialize-async', 'fail-skips-xml', 'incomplete-cleanup', 'owned-exit-124'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                operations = lane.expected_operations()[:3]
                selections = [{'operation': op, **{key: key for key in BINDING_KEYS}} for op in operations]

                def failing_child(command, environment, output, _timeout, *, cancel):
                    op = environment['MCPCLI_LIVE_OPERATION']
                    if mode == 'real-xunit-initialize-async':
                        self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                        dotnet_cmd = command[command.index('--') + 1:]
                        child_env = {k: v for k, v in os.environ.items() if k != 'MCPCLI_ISOLATED_TOPOLOGY'}
                        result = subprocess.run(dotnet_cmd, cwd=lane.ROOT, env=child_env,
                                                capture_output=True, text=True, timeout=60)
                        self.assertNotEqual(0, result.returncode)
                        self.assertTrue((output / 'tests.xml').is_file())
                        return result.returncode
                    if mode == 'fail-skips-xml':
                        self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                        (output / 'tests.xml').write_text(
                            self.xml(total='1', passed='0', failed='1', skipped='1', errors='0', result='Skip', operation=op))
                        return 1
                    if mode == 'incomplete-cleanup':
                        runtime = self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                        owned = json.loads((runtime / 'result.json').read_text())
                        owned['ownedInfrastructureStopped']['redis'] = None
                        (runtime / 'result.json').write_text(json.dumps(owned))
                        (output / 'tests.xml').write_text(
                            self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail', operation=op))
                        return 1
                    if mode == 'owned-exit-124':
                        self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=124)
                        (output / 'tests.xml').write_text(
                            self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail', operation=op))
                        return 1
                    return 1

                with patch.object(lane, 'preflight', return_value=selections), \
                        patch.object(lane, 'expected_operations', return_value=operations), \
                        patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                        patch.object(lane, 'bounded_child', side_effect=failing_child) as child:
                    self.assertEqual(1, lane.main(['--output', directory]))
                self.assertEqual(1, child.call_count)
                report = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertFalse(report['fullLiveAccepted'])
                self.assertTrue(report['failFastTriggered'])
                self.assertEqual(2, report['skipped'])
                self.assertEqual(['failed', 'skipped-fail-fast', 'skipped-fail-fast'],
                                 [item['result'] for item in report['vectors']])
                if mode == 'real-xunit-initialize-async':
                    self.assertIn('fixture initialization failed', report['failFastReason'])
                elif mode == 'fail-skips-xml':
                    self.assertIn('skipped=1', report['failFastReason'])
                elif mode == 'incomplete-cleanup':
                    self.assertIn('incomplete ownedInfrastructureStopped', report['failFastReason'])
                elif mode == 'owned-exit-124':
                    self.assertIn('exit 124', report['failFastReason'])

    def test_max_failures_one_and_non_consecutive_failures_and_final_vector_boundary(self):
        # 1. --max-failures 1 aborts after first normal failure
        with tempfile.TemporaryDirectory() as directory:
            selections = [{'operation': f'fixture.operation-{i}', **{key: key for key in BINDING_KEYS}} for i in range(3)]
            def normal_fail(_command, environment, output, _timeout, *, cancel):
                self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                (output / 'tests.xml').write_text(
                    self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail',
                             operation=environment['MCPCLI_LIVE_OPERATION']))
                return 1
            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'bounded_child', side_effect=normal_fail) as child:
                self.assertEqual(1, lane.main(['--output', directory, '--max-failures', '1']))
            self.assertEqual(1, child.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertTrue(report['failFastTriggered'])
            self.assertEqual(2, report['skipped'])

        # 2. Non-consecutive failures (fail -> pass -> fail) abort remaining vectors under default --max-failures 2
        with tempfile.TemporaryDirectory() as directory:
            selections = []
            for i in range(4):
                vector = Path(directory) / f'v{i}.json'
                vector.write_text(json.dumps({'prerequisites': [], 'invocation': {'operation': f'fixture.op-{i}', 'kind': 'command'}, 'postconditions': []}))
                selections.append({'operation': f'fixture.op-{i}', 'vector': vector, 'plan': {'actions': [{'step': '/invocation'}]},
                                   **{key: f'bound-{key}' for key in BINDING_KEYS}})
            by_op = {item['operation']: item for item in selections}
            def fail_pass_fail(_command, environment, output, _timeout, *, cancel):
                op = environment['MCPCLI_LIVE_OPERATION']
                if op == 'fixture.op-1':
                    (output / 'tests.xml').write_text(self.xml(operation=op))
                    (output / 'live-result.json').write_text(json.dumps({
                        'operation': op, 'result': 'passed', 'binding': selection_binding(by_op[op]),
                        'phases': [{'head': 'cli', 'phase': '/invocation', 'operation': op, 'kind': 'command',
                                    'result': 'passed', 'attempts': [{'result': 'passed', 'exitCode': 0}]}]}))
                    runtime = self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=0)
                    backup_file = runtime / 'initial-empty.rdb'
                    backup_file.write_bytes(b'REDIS0011fixture')
                    backup_hash = hashlib.sha256(backup_file.read_bytes()).hexdigest()
                    owned = json.loads((runtime / 'result.json').read_text())
                    owned['initialRedisBackup'] = {'sha256': backup_hash, 'backupFile': str(backup_file),
                                                   'databaseSize': 0, 'createdBeforeApplications': True}
                    (runtime / 'result.json').write_text(json.dumps(owned))
                    (output / 'writer-bootstrap.json').write_text(json.dumps({
                        'result': 'passed', 'sourceCommit': 'a' * 40, 'activationCount': 1, 'readinessObserved': True,
                        'backupReference': f'sha256:{backup_hash};file:{backup_file}'}))
                    return 0
                self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                (output / 'tests.xml').write_text(
                    self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail', operation=op))
                return 1
            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'bounded_child', side_effect=fail_pass_fail) as child:
                self.assertEqual(1, lane.main(['--output', directory]))
            self.assertEqual(3, child.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertTrue(report['failFastTriggered'])
            self.assertEqual(1, report['passed'])
            self.assertEqual(2, report['failed'])
            self.assertEqual(1, report['skipped'])
            self.assertEqual(['failed', 'passed', 'failed', 'skipped-fail-fast'],
                             [item['result'] for item in report['vectors']])

        # 3. Failure on the final vector leaves failFastTriggered=False because zero vectors remain
        with tempfile.TemporaryDirectory() as directory:
            selection = {'operation': 'fixture.only', **{key: key for key in BINDING_KEYS}}
            with patch.object(lane, 'preflight', return_value=[selection]), \
                    patch.object(lane, 'expected_operations', return_value=['fixture.only']), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane, 'bounded_child', return_value=124) as child:
                self.assertEqual(1, lane.main(['--output', directory]))
            self.assertEqual(1, child.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertFalse(report['failFastTriggered'])
            self.assertIsNone(report['failFastReason'])
            self.assertEqual(0, report['skipped'])

    def run_bounded_fifo(self, action, description: str):
        import threading
        outcome: list[object] = []

        def run():
            try:
                outcome.append(('return', action()))
            except BaseException as exc:
                outcome.append(('raise', exc))

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive(), f'{description} blocked on a FIFO without O_NONBLOCK')
        self.assertEqual(1, len(outcome))
        return outcome[0]

    def test_classify_immediate_fail_fast_handles_nested_json_symlinks_fifos_and_oversized_artifacts(self):
        import os
        cases = (
            ('nested-receipt', 'wrapper initialization failed: missing or unreadable runtime receipt'),
            ('symlink-stdout', 'wrapper initialization failed: missing isolated child stdout'),
            ('fifo-stdout', 'wrapper initialization failed: isolated child stdout must be a regular file.'),
            ('oversized-stdout', 'wrapper initialization failed: isolated child stdout exceeded 256 bytes'),
            ('symlink-receipt', 'wrapper initialization failed: missing or unreadable runtime receipt'),
            ('fifo-receipt', 'wrapper initialization failed: missing or unreadable runtime receipt'),
            ('oversized-receipt', 'wrapper initialization failed: missing or unreadable runtime receipt'),
            ('symlink-tests-xml', 'fixture initialization failed: malformed tests.xml'),
            ('fifo-tests-xml', 'fixture initialization failed: malformed tests.xml'),
            ('oversized-tests-xml', 'fixture initialization failed: malformed tests.xml'),
        )
        for mode, expected_reason in cases:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                selections = [{'operation': f'fixture.operation-{i}', **{key: key for key in BINDING_KEYS}} for i in range(3)]

                def failing_child(_command, environment, output, _timeout, *, cancel):
                    op = environment['MCPCLI_LIVE_OPERATION']
                    runtime = self.write_wrapper_receipt(output, prerequisites_ready=True, command_exit_code=1)
                    stdout_path = output / 'child.stdout.txt'
                    receipt = runtime / 'result.json'
                    xml_path = output / 'tests.xml'
                    valid_xml = self.xml(total='1', passed='0', failed='1', skipped='0', errors='0', result='Fail', operation=op)
                    xml_path.write_text(valid_xml)
                    if mode == 'nested-receipt':
                        receipt.write_text('{"nested": true}')
                    elif mode == 'symlink-stdout':
                        backing = output / 'backing-stdout.txt'
                        stdout_path.rename(backing)
                        stdout_path.symlink_to(backing)
                    elif mode == 'fifo-stdout':
                        stdout_path.unlink()
                        os.mkfifo(stdout_path)
                    elif mode == 'oversized-stdout':
                        stdout_path.write_text('x' * 512)
                    elif mode == 'symlink-receipt':
                        backing = runtime / 'backing-result.json'
                        receipt.rename(backing)
                        receipt.symlink_to(backing)
                    elif mode == 'fifo-receipt':
                        receipt.unlink()
                        os.mkfifo(receipt)
                    elif mode == 'oversized-receipt':
                        receipt.write_text('{"pad":"' + 'x' * 512 + '"}')
                    elif mode == 'symlink-tests-xml':
                        backing = output / 'backing-tests.xml'
                        xml_path.rename(backing)
                        xml_path.symlink_to(backing)
                    elif mode == 'fifo-tests-xml':
                        xml_path.unlink()
                        os.mkfifo(xml_path)
                    elif mode == 'oversized-tests-xml':
                        xml_path.write_text('<!-- ' + 'x' * 512 + ' -->' + valid_xml)
                    return 1

                limit_patch = patch.object(lane, 'OUTPUT_LIMIT', 256) if mode.startswith('oversized-') else patch.object(lane, 'OUTPUT_LIMIT', lane.OUTPUT_LIMIT)
                real_loads = lane.json.loads

                def guarded_loads(raw, *args, **kwargs):
                    if mode == 'nested-receipt' and raw == '{"nested": true}':
                        raise RecursionError('maximum recursion depth exceeded')
                    return real_loads(raw, *args, **kwargs)

                with patch.object(lane, 'preflight', return_value=selections), \
                        patch.object(lane, 'expected_operations', return_value=[item['operation'] for item in selections]), \
                        patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                        patch.object(lane, 'bounded_child', side_effect=failing_child) as child, \
                        limit_patch, patch.object(lane.json, 'loads', side_effect=guarded_loads):
                    if mode.startswith('fifo-'):
                        with patch.object(lane.signal, 'signal'), patch.object(lane.signal, 'getsignal'):
                            kind, result_code = self.run_bounded_fifo(
                                lambda: lane.main(['--output', directory]), f'classify_immediate_fail_fast({mode})')
                        self.assertEqual('return', kind, result_code)
                        self.assertEqual(1, result_code)
                    else:
                        self.assertEqual(1, lane.main(['--output', directory]))
                self.assertEqual(1, child.call_count)
                report = json.loads((Path(directory) / 'live-lane.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertFalse(report['fullLiveAccepted'])
                self.assertTrue(report['failFastTriggered'])
                if mode == 'oversized-stdout':
                    self.assertIn(f'fixture.operation-0: {expected_reason}', report['failFastReason'])
                else:
                    self.assertEqual(f'fixture.operation-0: {expected_reason}', report['failFastReason'])
                self.assertEqual(2, report['skipped'])
                self.assertEqual(['failed', 'skipped-fail-fast', 'skipped-fail-fast'],
                                 [item['result'] for item in report['vectors']])

    def test_require_case_and_run_vector_refuse_symlinks_fifos_and_oversized_artifacts(self):
        import os
        from threading import Event

        # 1. Direct require_case coverage for symlink, FIFO (bounded thread), oversized, and unknown XML encoding.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            valid = root / 'valid.xml'
            valid.write_text(self.xml())
            lane.require_case(valid, 'fixture.operation')

            link = root / 'link.xml'
            link.symlink_to(valid)
            with self.assertRaisesRegex(VectorError, 'malformed or unreadable tests\\.xml'):
                lane.require_case(link, 'fixture.operation')

            fifo = root / 'tests.fifo'
            os.mkfifo(fifo)
            kind, exc = self.run_bounded_fifo(lambda: lane.require_case(fifo, 'fixture.operation'), 'require_case FIFO')
            self.assertEqual('raise', kind)
            self.assertIsInstance(exc, VectorError)
            self.assertIn('must be a regular file', str(exc))

            oversized = root / 'oversized.xml'
            oversized.write_text('<!-- ' + 'x' * 256 + ' -->' + self.xml())
            with patch.object(lane, 'OUTPUT_LIMIT', 64), \
                    self.assertRaisesRegex(VectorError, 'exceeded 64 bytes'):
                lane.require_case(oversized, 'fixture.operation')

            bad_encoding = root / 'bad-encoding.xml'
            bad_encoding.write_text('<?xml version="1.0" encoding="unknown-encoding"?><assemblies/>')
            with self.assertRaisesRegex(VectorError, 'malformed or unreadable tests\\.xml'):
                lane.require_case(bad_encoding, 'fixture.operation')

        # 2. run_vector coverage for symlink, FIFO, and oversized artifacts on every parsed output file.
        targets = ('tests.xml', 'live-result.json', 'child.stdout.txt', 'result.json', 'writer-bootstrap.json')
        for target_name in targets:
            for defect in ('symlink', 'fifo', 'oversized'):
                with self.subTest(target=target_name, defect=defect), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    output = root / 'out'
                    output.mkdir()
                    vector = root / 'vector.json'
                    vector.write_text(json.dumps({'prerequisites': [], 'invocation': {'operation': 'fixture.operation', 'kind': 'command'}, 'postconditions': []}))
                    item = {'operation': 'fixture.operation', 'vector': vector,
                            'plan': {'actions': [{'step': '/invocation'}]},
                            **{key: f'bound-{key}' for key in BINDING_KEYS}}
                    runtime = output / 'runtime'
                    runtime.mkdir()
                    backup_file = runtime / 'initial-empty.rdb'
                    backup_file.write_bytes(b'REDIS0011fixture')
                    backup_hash = hashlib.sha256(backup_file.read_bytes()).hexdigest()
                    phases = [{'head': 'cli', 'phase': '/invocation', 'operation': 'fixture.operation', 'kind': 'command',
                               'result': 'passed', 'attempts': [{'result': 'passed', 'exitCode': 0}]}]

                    def prepare_outputs(*_args, **_kwargs):
                        (output / 'tests.xml').write_text(self.xml())
                        (output / 'live-result.json').write_text(json.dumps({
                            'operation': 'fixture.operation', 'result': 'passed',
                            'binding': selection_binding(item), 'phases': phases}))
                        (output / 'child.stdout.txt').write_text('Isolated run: ' + str(runtime) + '\n')
                        (runtime / 'result.json').write_text(json.dumps({
                            'commandExitCode': 0, 'prerequisitesReady': True,
                            'ownedInfrastructureStopped': {name: 0 for name in ('sentry', 'redis', 'placement', 'scheduler')},
                            'initialRedisBackup': {'sha256': backup_hash, 'backupFile': str(backup_file),
                                                   'databaseSize': 0, 'createdBeforeApplications': True}}))
                        (output / 'writer-bootstrap.json').write_text(json.dumps({
                            'result': 'passed', 'sourceCommit': 'a' * 40, 'activationCount': 1,
                            'readinessObserved': True, 'backupReference': f'sha256:{backup_hash};file:{backup_file}'}))
                        target_path = (runtime / target_name) if target_name == 'result.json' else (output / target_name)
                        if defect == 'symlink':
                            backing = target_path.with_name('backing-' + target_name)
                            target_path.rename(backing)
                            target_path.symlink_to(backing)
                        elif defect == 'fifo':
                            target_path.unlink()
                            os.mkfifo(target_path)
                        else:
                            if target_name.endswith('.xml'):
                                target_path.write_text('<!-- ' + 'x' * 520 + ' -->' + self.xml())
                            elif target_name.endswith('.json'):
                                target_path.write_text('{"pad":"' + 'x' * 520 + '"}')
                            else:
                                target_path.write_text('x' * 520)
                        return 0

                    limit = 512 if defect == 'oversized' else lane.OUTPUT_LIMIT
                    outcome_in = {'operation': 'fixture.operation', 'command': ['stub']}
                    with patch.object(lane, 'bounded_child', side_effect=prepare_outputs), \
                            patch.object(lane, 'OUTPUT_LIMIT', limit):
                        if defect == 'fifo':
                            kind, result = self.run_bounded_fifo(
                                lambda: lane.run_vector(item, outcome_in, {}, output, 10, Event()),
                                f'run_vector({target_name}, fifo)')
                            self.assertEqual('return', kind)
                        else:
                            result = lane.run_vector(item, outcome_in, {}, output, 10, Event())
                    self.assertEqual('failed', result['result'])
                    if defect == 'fifo':
                        self.assertIn('must be a regular file', result['error'])
                    elif defect == 'oversized':
                        self.assertIn(f'exceeded {limit} bytes', result['error'])

    def _write_complete_passing_artifacts(self, output: Path, selection: dict, stdout_stream) -> Path:
        operation = selection['operation']
        (output / 'tests.xml').write_text(self.xml(operation=operation))
        phases = [{'head': 'cli', 'phase': '/invocation', 'operation': operation, 'kind': 'command',
                   'result': 'passed', 'attempts': [{'result': 'passed', 'exitCode': 0}]}]
        (output / 'live-result.json').write_text(json.dumps({
            'operation': operation, 'result': 'passed',
            'binding': selection_binding(selection), 'phases': phases}))
        runtime = output / 'runtime'
        runtime.mkdir()
        backup_file = runtime / 'initial-empty.rdb'
        backup_file.write_bytes(b'REDIS0011fixture')
        backup_hash = hashlib.sha256(backup_file.read_bytes()).hexdigest()
        (runtime / 'result.json').write_text(json.dumps({
            'commandExitCode': 0, 'prerequisitesReady': True,
            'ownedInfrastructureStopped': {name: 0 for name in ('sentry', 'redis', 'placement', 'scheduler')},
            'initialRedisBackup': {'sha256': backup_hash, 'backupFile': str(backup_file),
                                   'databaseSize': 0, 'createdBeforeApplications': True}}))
        (output / 'writer-bootstrap.json').write_text(json.dumps({
            'result': 'passed', 'sourceCommit': '0123456789abcdef0123456789abcdef01234567',
            'activationCount': 1, 'readinessObserved': True,
            'backupReference': f'sha256:{backup_hash};file:{backup_file}'}))
        stdout_stream.write(f'Isolated run: {runtime}\n')
        stdout_stream.flush()
        return runtime

    def test_teardown_fault_after_passing_artifacts_triggers_immediate_fail_fast_even_with_max_failures_zero(self):
        from unittest.mock import Mock

        teardown_errors = (
            ('timeout', subprocess.TimeoutExpired(['fake-child'], lane.KILL_GROUP_GRACE_SECONDS)),
            ('oserror', PermissionError(errno.EPERM, 'synthetic teardown refusal')),
        )
        for kind, teardown_error in teardown_errors:
            for max_failures in (2, 0):
                for child_exit in (0, 1):
                    with self.subTest(kind=kind, max_failures=max_failures, child_exit=child_exit), \
                            tempfile.TemporaryDirectory() as directory:
                        operations = [f'fixture.operation-{i}' for i in range(3)]
                        vector = Path(directory) / 'vector.json'
                        vector.write_text(json.dumps({
                            'prerequisites': [],
                            'invocation': {'operation': operations[0], 'kind': 'command'},
                            'postconditions': [],
                        }))
                        selections = [{
                            'operation': op, 'vector': vector,
                            'plan': {'actions': [{'step': '/invocation'}]},
                            **{key: 'bound-' + key for key in BINDING_KEYS},
                        } for op in operations]
                        by_operation = {item['operation']: item for item in selections}
                        captured_outputs = []

                        def fake_popen(command, *, cwd, env, stdout, stderr, start_new_session):
                            output = Path(env['MCPCLI_LIVE_OUTPUT'])
                            captured_outputs.append(output)
                            self._write_complete_passing_artifacts(output, by_operation[env['MCPCLI_LIVE_OPERATION']], stdout)
                            child = Mock(pid=800, args=command)
                            child.poll.return_value = child_exit
                            return child

                        with patch.object(lane, 'preflight', return_value=selections), \
                                patch.object(lane, 'expected_operations', return_value=operations), \
                                patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                                patch.object(lane.subprocess, 'Popen', side_effect=fake_popen) as popen, \
                                patch.object(lane, 'stop_child_group', side_effect=teardown_error):
                            args = ['--output', directory, '--max-failures', str(max_failures)]
                            self.assertEqual(1, lane.main(args))

                        self.assertEqual(1, popen.call_count)
                        if child_exit == 0:
                            # Confirm artifact inspection alone would not have classified this failure.
                            self.assertIsNone(lane.classify_immediate_fail_fast(captured_outputs[0], 0))
                        report = json.loads((Path(directory) / 'live-lane.json').read_text())
                        self.assertEqual('failed', report['result'])
                        self.assertFalse(report['fullLiveAccepted'])
                        self.assertTrue(report['failFastTriggered'])
                        self.assertIn(operations[0], report['failFastReason'])
                        self.assertIn('ProcessGroupTeardownError', report['failFastReason'])
                        self.assertEqual((0, 1, 2), (report['passed'], report['failed'], report['skipped']))
                        self.assertEqual(['failed', 'skipped-fail-fast', 'skipped-fail-fast'],
                                         [row['result'] for row in report['vectors']])
                        first = report['vectors'][0]
                        self.assertEqual(child_exit, first.get('exitCode'))
                        self.assertIn('ProcessGroupTeardownError', first['error'])
                        for row in report['vectors']:
                            self.assertNotIn('_immediateFailFast', row)

    def test_final_vector_teardown_fault_fails_without_triggering_fail_fast(self):
        from unittest.mock import Mock

        with tempfile.TemporaryDirectory() as directory:
            operations = ['fixture.only']
            vector = Path(directory) / 'vector.json'
            vector.write_text(json.dumps({
                'prerequisites': [],
                'invocation': {'operation': operations[0], 'kind': 'command'},
                'postconditions': [],
            }))
            selection = {
                'operation': operations[0], 'vector': vector,
                'plan': {'actions': [{'step': '/invocation'}]},
                **{key: 'bound-' + key for key in BINDING_KEYS},
            }

            def fake_popen(command, *, cwd, env, stdout, stderr, start_new_session):
                self._write_complete_passing_artifacts(Path(env['MCPCLI_LIVE_OUTPUT']), selection, stdout)
                child = Mock(pid=801, args=command)
                child.poll.return_value = 0
                return child

            with patch.object(lane, 'preflight', return_value=[selection]), \
                    patch.object(lane, 'expected_operations', return_value=operations), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane.subprocess, 'Popen', side_effect=fake_popen) as popen, \
                    patch.object(lane, 'stop_child_group',
                                 side_effect=subprocess.TimeoutExpired(['fake-child'], lane.KILL_GROUP_GRACE_SECONDS)):
                self.assertEqual(1, lane.main(['--output', directory]))

            self.assertEqual(1, popen.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertFalse(report['failFastTriggered'])
            self.assertIsNone(report['failFastReason'])
            self.assertEqual((0, 1, 0), (report['passed'], report['failed'], report['skipped']))
            only = report['vectors'][0]
            self.assertEqual(('failed', 0), (only['result'], only.get('exitCode')))
            self.assertIn('ProcessGroupTeardownError', only['error'])
            self.assertNotIn('_immediateFailFast', only)

    def test_direct_bounded_child_exception_triggers_immediate_fail_fast_even_with_max_failures_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            operations = [f'fixture.operation-{i}' for i in range(3)]
            selections = [{'operation': op, **{key: key for key in BINDING_KEYS}} for op in operations]
            with patch.object(lane, 'preflight', return_value=selections), \
                    patch.object(lane, 'expected_operations', return_value=operations), \
                    patch.dict('os.environ', {'MCPCLI_ISOLATED_RUNTIME_DIR': '/private/test-runtime'}), \
                    patch.object(lane.subprocess, 'Popen', side_effect=OSError(errno.ENOMEM, 'spawn failed')) as popen:
                self.assertEqual(1, lane.main(['--output', directory, '--max-failures', '0']))

            self.assertEqual(1, popen.call_count)
            report = json.loads((Path(directory) / 'live-lane.json').read_text())
            self.assertEqual('failed', report['result'])
            self.assertFalse(report['fullLiveAccepted'])
            self.assertTrue(report['failFastTriggered'])
            self.assertIn('fixture.operation-0', report['failFastReason'])
            self.assertIn('OSError', report['failFastReason'])
            self.assertEqual(['failed', 'skipped-fail-fast', 'skipped-fail-fast'],
                             [row['result'] for row in report['vectors']])
            for row in report['vectors']:
                self.assertNotIn('_immediateFailFast', row)

    def test_bounded_child_preserves_system_exit_when_teardown_also_fails(self):
        from unittest.mock import Mock

        child = Mock(pid=802, args=['fake-child'])
        child.poll.return_value = None
        child.wait.side_effect = SystemExit(143)
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(lane.subprocess, 'Popen', return_value=child), \
                patch.object(lane, 'stop_child_group',
                             side_effect=subprocess.TimeoutExpired(['fake-child'], lane.KILL_GROUP_GRACE_SECONDS)) as stop:
            with self.assertRaises(SystemExit) as raised:
                lane.bounded_child(['fake-child'], {}, Path(directory), 10)
        self.assertEqual(143, raised.exception.code)
        stop.assert_called_once_with(child)
