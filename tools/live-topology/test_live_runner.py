"""Exercise bounded reads and exactly-once write submission without a live service."""
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import run_live
from validate import VectorError, _decode_json, _encode_json


LIVE_IDENTITY = {'MCPCLI_LIVE_ISSUER': 'https://native-fixture.invalid/issuer', 'MCPCLI_LIVE_AUDIENCE': 'native-fixture-audience'}


class Head:
    def __init__(self, documents):
        self.timeout = 30
        self.calls = []
        self.documents = iter(documents)
        self.mcp_calls = []
        self.last_cli = None

    def cli(self, *arguments):
        self.calls.append((arguments, self.timeout))
        document = next(self.documents)
        if 'error' not in document:
            document = {'operation': 'fixture.operation', 'tenant': 'test', **document}
        self.last_cli = document
        return (2 if 'error' in document else 0), document

    def mcp(self, *arguments):
        self.mcp_calls.append((arguments, self.timeout))
        return 'error' in self.last_cli, self.last_cli


class RunnerTests(unittest.TestCase):
    def test_short_token_refuses_before_writing_a_live_receipt(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict('os.environ', {'MCPCLI_LIVE_TOKEN': 'abc1234'}), \
                redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            output = Path(directory) / 'live'
            self.assertEqual(1, run_live.main(['--operation', 'sample.get-item', '--output', str(output)]))
            self.assertEqual('', stdout.getvalue())
            self.assertIn('Structured evidence requires known environment credentials', stderr.getvalue())
            self.assertFalse(output.exists())

    def call(self, kind='query'):
        return {'operation': 'fixture.operation', 'kind': kind, 'payload': {}, 'envelope': {'tenant': 'test'},
                'expectedGateway': {'body': {'aggregateId': 'approved-id'}},
                'assertions': [{'path': '/document/value', 'operator': 'equals', 'value': 7}]}

    def observe(self, head, call, action=None, values=None, record=None):
        tick = [0]
        def clock(): return tick[0]
        def pause(seconds): tick[0] += seconds
        return run_live.observe(head, call, 'http://127.0.0.1/', action or {}, values if values is not None else {},
                                {'deadlineSeconds': 1, 'pollSeconds': .5},
                                record if record is not None else {'phase': '/invocation', 'attempts': []},
                                clock=clock, pause=pause)

    def test_only_queries_poll_for_persisted_convergence(self):
        head = Head([{'document': {'value': 0}}, {'document': {'value': 7}}])
        plan = _decode_json('{"deadlineSeconds":1.25,"pollSeconds":0.5}')
        tick = 0.0

        def pause(seconds):
            nonlocal tick
            self.assertIsInstance(seconds, float)
            tick += seconds

        observed = run_live.observe(head, self.call(), None, {}, {}, plan,
                                    {'phase': '/invocation', 'attempts': []}, clock=lambda: tick, pause=pause)
        self.assertEqual(7, observed['document']['value'])
        self.assertEqual(2, len(head.calls))
        self.assertEqual(.75, head.calls[-1][1])
        self.assertEqual(30, head.timeout)

    def test_mcp_query_uses_tool_arguments_and_cannot_submit_commands(self):
        from unittest.mock import Mock
        head = Head([])
        document = {'operation': 'fixture.operation', 'tenant': 'test', 'document': {'value': 7}}
        head.mcp = Mock(return_value=(False, document))
        record = {'phase': '/invocation', 'attempts': []}
        run_live.observe(head, self.call(), None, {}, {}, {'deadlineSeconds': 1, 'pollSeconds': .1},
                         record, transport='mcp')
        head.mcp.assert_called_once_with('run_query', {'operation': 'fixture.operation', 'payload': '{}'}, None, 'test', None)
        self.assertEqual([], head.calls)
        self.assertEqual('passed', record['result'])
        with self.assertRaisesRegex(VectorError, 'restricted to Query reads'):
            run_live.observe(head, self.call('command'), None, {}, {}, {'deadlineSeconds': 1, 'pollSeconds': .1},
                             {'phase': '/invocation', 'attempts': []}, transport='mcp')
        self.assertEqual(1, head.mcp.call_count)
        head.mcp.return_value = (True, document)
        with self.assertRaisesRegex(VectorError, 'isError disagrees'):
            run_live.observe(head, self.call(), None, {}, {}, {'deadlineSeconds': 1, 'pollSeconds': .1},
                             {'phase': '/invocation', 'attempts': []}, transport='mcp')

    def test_late_valid_cli_or_mcp_observation_cannot_pass_or_commit_captures(self):
        for transport in ('cli', 'mcp'):
            with self.subTest(transport=transport):
                tick = [0]
                head = Head([])
                document = {'operation': 'fixture.operation', 'tenant': 'test', 'document': {'value': 7, 'id': 'late'}}
                def invoke(*_):
                    tick[0] = 1.01
                    return (False if transport == 'mcp' else 0), document
                setattr(head, transport, invoke)
                record = {'phase': '/invocation', 'attempts': []}
                values = {}
                with self.assertRaisesRegex(VectorError, 'observation deadline'):
                    run_live.observe(head, self.call(), None,
                        {'captures': [{'name': 'id', 'path': '/document/id', 'type': 'string'}]}, values,
                        {'deadlineSeconds': 1, 'pollSeconds': .1}, record, transport=transport,
                        clock=lambda: tick[0], pause=lambda _: None)
                self.assertEqual('failed', record['result'])
                self.assertEqual('failed', record['attempts'][0]['result'])
                self.assertEqual({}, values)
                self.assertEqual(30, head.timeout)

    def test_cli_receives_private_endpoint_and_envelope_identity(self):
        head = Head([{'document': {'value': 7}}])
        call = self.call()
        call['envelope']['actor'] = 'fixture-actor'
        self.observe(head, call)
        self.assertEqual(('http://127.0.0.1/', 'test', 'fixture-actor'), head.calls[0][0][1:])

    def test_broken_business_effect_fails_with_phase_operation_and_path(self):
        head = Head([{'document': {'value': 0}}] * 3)
        with self.assertRaisesRegex(VectorError, r'/invocation fixture.operation: read deadline: .*?/document/value'):
            self.observe(head, self.call())
        self.assertEqual(2, len(head.calls))

    def test_missing_persisted_document_deadline_retains_declared_assertion_paths(self):
        head = Head([{'error': {'code': 'gateway_error', 'status': 404}}] * 3)
        call = self.call()
        call['assertions'].append({'path': '/document/id', 'operator': 'equals', 'value': 'missing-entity'})
        with self.assertRaisesRegex(VectorError, r'/invocation fixture.operation: read deadline: .*404') as failure:
            self.observe(head, call)
        self.assertIn('declared assertion paths: ["/document/value", "/document/id"]', str(failure.exception))
        self.assertEqual(2, len(head.calls))

    def test_final_process_timeout_retains_the_semantic_assertion_path(self):
        head = Head([])
        document = {'operation': 'fixture.operation', 'tenant': 'test', 'document': {'value': 0}}
        record = {'phase': '/invocation', 'attempts': []}
        timeout = subprocess.TimeoutExpired(['dotnet', {'SigningKey': 'fixture-private-argument'}], .5)
        with patch.object(head, 'cli', side_effect=[(0, document), timeout]):
            with self.assertRaisesRegex(VectorError, r'read deadline: .*?/document/value'):
                self.observe(head, self.call(), record=record)
        self.assertIn('/document/value', record['lastFailure'])
        self.assertIn('timed out', record['lastTimeout'])
        self.assertIn('CLI adapter', record['lastTimeout'])
        self.assertNotIn('fixture-private-argument', record['lastTimeout'])

    def test_write_failure_is_never_retried(self):
        head = Head([{'document': {'value': 0}}, {'document': {'value': 7}}])
        with self.assertRaisesRegex(VectorError, '/document/value'):
            self.observe(head, self.call('command'))
        self.assertEqual(1, len(head.calls))

    def test_write_acceptance_is_submitted_once(self):
        identifier = '01ARZ3NDEKTSV4RRFFQ69G5FAV'
        head = Head([{'status': 'accepted', 'messageId': identifier, 'correlationId': identifier, 'aggregateId': 'approved-id'}])
        call = self.call('command')
        call['assertions'] = [{'path': '/status', 'operator': 'equals', 'value': 'accepted'}]
        self.observe(head, call)
        self.assertEqual(1, len(head.calls))

    def test_command_requires_approved_aggregate_identity(self):
        for aggregate in [None, 'wrong-id']:
            with self.subTest(aggregate=aggregate):
                identifier = '01ARZ3NDEKTSV4RRFFQ69G5FAV'
                document = dict(status='accepted', messageId=identifier, correlationId=identifier)
                if aggregate is not None: document['aggregateId'] = aggregate
                call = self.call('command')
                call['assertions'] = [{'path': '/status', 'operator': 'equals', 'value': 'accepted'}]
                head = Head([document])
                with self.assertRaisesRegex(VectorError, '/aggregateId'):
                    self.observe(head, call)
                self.assertEqual(1, len(head.calls))

    def test_nonretryable_query_error_does_not_poll(self):
        errors = [{'code': 'gateway_error', 'status': status, 'detail': 'Gateway refused the query.'}
                  for status in (400, 401, 403)]
        errors.append({'code': 'validation_failed', 'operation': 'fixture.operation',
                       'violations': [{'path': '/id', 'message': 'Invalid identifier.'}]})
        for error in errors:
            with self.subTest(error=error):
                document = {'error': error}
                head = Head([document])
                record = {'phase': '/invocation', 'attempts': []}
                retained = {'error': {**error, 'detail': '<redacted>'}} if 'detail' in error else document
                diagnostic = f'/invocation fixture.operation: CLI exit 2: {_encode_json(retained)}'
                with self.assertRaises(VectorError) as failure:
                    self.observe(head, self.call(), record=record)
                self.assertEqual(diagnostic, str(failure.exception))
                self.assertEqual(diagnostic, record['lastFailure'])
                self.assertEqual([{'result': 'failed', 'exitCode': 2, 'document': retained}], record['attempts'])
                self.assertEqual(1, len(head.calls))

    def test_malformed_cli_output_fails_immediately_even_after_a_converging_poll(self):
        for previous in [None, {'error': {'code': 'gateway_error', 'status': 404}},
                         {'document': {'value': 0}}]:
            with self.subTest(previous=previous):
                head = Head([])
                responses = [] if previous is None else [(2 if 'error' in previous else 0,
                    {'operation': 'fixture.operation', 'tenant': 'test', **previous})]
                responses.append(VectorError('invalid JSON stdout; stderr adapter crashed'))
                record = {'phase': '/invocation', 'attempts': []}
                with patch.object(head, 'cli', side_effect=responses) as cli:
                    with self.assertRaisesRegex(VectorError,
                            '/invocation fixture.operation: CLI adapter did not return a valid response'):
                        self.observe(head, self.call(), record=record)
                self.assertEqual(len(responses), cli.call_count)
                self.assertEqual('failed', record['result'])
                self.assertEqual({'result': 'failed'}, record['attempts'][-1])
                self.assertEqual(30, head.timeout)

    def test_invalid_output_contract_cannot_converge_to_a_later_valid_response(self):
        identifier = '01ARZ3NDEKTSV4RRFFQ69G5FAV'
        for kind, defect, message in [('query', 'operation', '/operation or /tenant'),
                                      ('query', 'tenant', '/operation or /tenant'),
                                      ('command', 'operation', '/operation or /tenant'),
                                      ('command', 'tenant', '/operation or /tenant'),
                                      ('query', 'document', '/document is missing'),
                                      ('command', 'messageId', 'invalid accepted identifiers'),
                                      ('command', 'correlationId', '/correlationId differs')]:
            with self.subTest(kind=kind, defect=defect):
                call = self.call(kind)
                # These guards must protect calls even when vector assertions only check acceptance.
                call['assertions'] = []
                valid = dict(operation='fixture.operation', tenant='test', document={'value': 7},
                             status='accepted', aggregateId='approved-id', messageId=identifier,
                             correlationId=identifier)
                document = valid.copy()
                if defect == 'document':
                    del document['document']
                else:
                    document[defect] = ('01ARZ3NDEKTSV4RRFFQ69G5FAW' if defect == 'correlationId' else 'wrong')
                    if defect == 'messageId':
                        document['correlationId'] = document['messageId']
                head = Head([document, valid])
                record = {'phase': '/invocation', 'attempts': []}
                with self.assertRaisesRegex(VectorError, message) as failure:
                    self.observe(head, call, record=record)
                self.assertNotIn('read deadline', str(failure.exception))
                self.assertEqual(1, len(head.calls))
                self.assertEqual('failed', record['result'])
                self.assertEqual([{'result': 'failed', 'exitCode': 0, 'document': document}], record['attempts'])
                self.assertEqual(30, head.timeout)

    def test_actual_returned_cursor_is_captured_and_asserted(self):
        head = Head([{'document': {'value': 7}, 'paging': {'nextCursor': 'signed-real-cursor'}}])
        call = self.call()
        call['assertions'].append({'path': '/paging/nextCursor', 'operator': 'equals', 'value': 'scripted-cursor'})
        values = {}
        self.observe(head, call, {'captures': [{'name': 'cursor', 'path': '/paging/nextCursor', 'type': 'string'}],
                                  'assertionBindings': [{'index': 1, 'capture': 'cursor'}]}, values)
        self.assertEqual('signed-real-cursor', values['cursor'])

    def test_failed_capture_does_not_commit_partial_values(self):
        head = Head([{'document': {'value': 0}, 'paging': {'nextCursor': 'premature'}}] * 3)
        values = {}
        with self.assertRaises(VectorError):
            self.observe(head, self.call(), {'captures': [{'name': 'cursor', 'path': '/paging/nextCursor', 'type': 'string'}]}, values)
        self.assertEqual({}, values)

    def test_invalid_timestamp_capture_reports_the_path_without_the_value(self):
        capture = {'name': 'captured', 'path': '/document/timestamp', 'type': 'timestamp'}
        call = self.call()
        for value in ('fixture-private-capture', '2026-99-99T99:99:99+00:00'):
            with self.subTest(value=value):
                document = {'document': {'value': 7, 'timestamp': value}}
                head = Head([document] * 3)
                with self.assertRaisesRegex(VectorError, 'invalid timestamp capture at /document/timestamp') as failure:
                    self.observe(head, call, {'captures': [capture]})
                self.assertNotIn(value, str(failure.exception))
                self.assertEqual(2, len(head.calls))

    def test_failing_preflight_invalidates_receipt_and_redacts_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'private-token'
            output.mkdir()
            (output / 'live-result.json').write_text('{"result":"passed"}')
            with patch.dict('os.environ', {**LIVE_IDENTITY, 'MCPCLI_ISOLATED_TOPOLOGY': '1', 'MCPCLI_LIVE_TOKEN': 'private-token',
                                          'FIXTURE_PASSWORD': 'private-fixture-password',
                                          'MCPCLI_LIVE_URL': 'http://127.0.0.1:1234/'}), \
                    patch.object(run_live, 'preflight', side_effect=VectorError(
                        'inventory coverage failed; stdout: '
                        "{'SigningKey': {'value': 'private-fixture-signing'}}; "
                        'stderr: private-token, Bearer private-fixture-bearer, private-fixture-password')), \
                    redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(1, run_live.main(['--operation', 'fixture.operation', '--output', str(output)]))
            content = (output / 'live-result.json').read_text()
            self.assertEqual('failed', json.loads(content)['result'])
            for credential in ('private-token', 'private-fixture-bearer', 'private-fixture-password', 'private-fixture-signing'):
                self.assertNotIn(credential, content)
                self.assertNotIn(credential, stdout.getvalue())
            self.assertEqual('VectorError: Live case preflight failed (VectorError).', json.loads(content)['error'])
            self.assertIn('VectorError: Live case preflight failed (VectorError).', stdout.getvalue())

    def test_bad_endpoint_failure_is_redacted_on_stdout_and_in_receipt(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict('os.environ', {'MCPCLI_ISOLATED_TOPOLOGY': '1', 'MCPCLI_LIVE_TOKEN': 'private-token',
                                          'FIXTURE_PASSWORD': 'private-fixture-password',
                                          'MCPCLI_LIVE_URL': 'http://localhost:private-fixture-password/'}, clear=True), \
                patch.object(run_live, 'preflight') as preflight, \
                redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(1, run_live.main(['--operation', 'fixture.operation', '--output', directory]))
            preflight.assert_not_called()
            receipt = _decode_json((Path(directory) / 'live-result.json').read_bytes())
            self.assertEqual('failed', receipt['result'])
            self.assertEqual('', stderr.getvalue())
            self.assertIn('Port could not be cast to integer value', receipt['error'])
            self.assertIn('<redacted>', receipt['error'])
            self.assertNotIn('private-fixture-password', receipt['error'])
            self.assertIn(receipt['error'], stdout.getvalue())
            self.assertNotIn('private-fixture-password', stdout.getvalue())

    def test_successful_main_retains_bound_inputs_and_passing_phases(self):
        from live_plans import BINDING_KEYS
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            vector = output / 'vector.json'
            vector.write_text(json.dumps({'prerequisites': [], 'invocation': self.call('command'), 'postconditions': []}))
            binding = {key: 'bound-' + key for key in BINDING_KEYS}
            selection = {'operation': 'fixture.operation', 'vector': vector,
                         'plan': {'actions': [{'step': '/invocation'}]}, **binding}
            phases = [{'head': 'cli', 'phase': '/invocation', 'operation': 'fixture.operation', 'kind': 'command',
                       'result': 'passed', 'attempts': [{'result': 'passed', 'exitCode': 0}]}]
            def execute(selected, host, url, token, report, *, issuer, audience, checkpoint):
                self.assertEqual(selection, selected)
                self.assertEqual('http://127.0.0.1:1234/gateway/', url)
                self.assertEqual('private-token', token)
                self.assertEqual(LIVE_IDENTITY['MCPCLI_LIVE_ISSUER'], issuer)
                self.assertEqual(LIVE_IDENTITY['MCPCLI_LIVE_AUDIENCE'], audience)
                report['phases'].extend(phases)
                checkpoint()
            with patch.dict('os.environ', {**LIVE_IDENTITY, 'MCPCLI_ISOLATED_TOPOLOGY': '1', 'MCPCLI_LIVE_TOKEN': 'private-token',
                                          'MCPCLI_LIVE_URL': 'http://localhost:1234/gateway/',
                                          'MCPCLI_LIVE_BINDING': json.dumps(binding)}), \
                    patch.object(run_live, 'preflight', return_value=[selection]), \
                    patch.object(run_live, 'execute', side_effect=execute) as executed:
                self.assertEqual(0, run_live.main(['--operation', 'fixture.operation', '--output', directory]))
            executed.assert_called_once()
            report = json.loads((output / 'live-result.json').read_text())
            self.assertEqual('fixture.operation', report['operation'])
            self.assertEqual('passed', report['result'])
            self.assertEqual(binding, report['binding'])
            self.assertEqual(phases, report['phases'])

    def run_checkpoint_case(self, root, call, head, *, validation=None, extra_env=None):
        from live_plans import BINDING_KEYS
        vector = root / 'vector.json'
        vector.write_text(_encode_json({'prerequisites': [], 'invocation': call, 'postconditions': []}), encoding='utf-8')
        binding = {key: 'bound-' + key for key in BINDING_KEYS}
        selection = {'operation': 'fixture.operation', 'vector': vector,
                     'plan': {'actions': [{'step': '/invocation'}], 'deadlineSeconds': 1, 'pollSeconds': 1}, **binding}
        head.env = {}
        head.allow_extensions = lambda *_args, **_kwargs: None
        with patch.dict('os.environ', {**LIVE_IDENTITY, 'MCPCLI_ISOLATED_TOPOLOGY': '1', 'MCPCLI_LIVE_TOKEN': 'receipt-live-token',
                                      'MCPCLI_LIVE_URL': 'http://127.0.0.1:1234/',
                                      'MCPCLI_LIVE_BINDING': json.dumps(binding),
                                      'FIXTURE_API_KEY': 'receipt-api-"key"-\\-☃',
                                      'FIXTURE_OTHER_TOKEN': '5135790246', **(extra_env or {})}, clear=True), \
                patch.object(run_live, 'preflight', return_value=[selection]), \
                patch.object(run_live, 'HeadProcess', return_value=head), \
                patch.object(run_live, 'validate_call', side_effect=validation):
            code = run_live.main(['--operation', 'fixture.operation', '--output', str(root / 'result')])
        return code, selection, binding

    def test_receipt_is_sanitized_before_checkpoint_replacement_and_on_success(self):
        from live_plans import require_phases
        decimal = Decimal('7.001234567890123456789')
        api_key = 'receipt-api-"key"-\\-☃'
        raw_document = {'document': {'value': 7, 'precision': decimal, 'note': api_key,
                        'numeric': 5135790246,
                        'live': 'receipt-live-token', 'authorization': 'Bearer fixture-opaque-bearer',
                        'SigningKey': {'value': 'fixture-opaque-signing'}, 'safe': [True, 'unchanged']}}
        clean_document = {'value': 7, 'precision': decimal, 'note': '<redacted>', 'live': '<redacted>',
                          'numeric': '<redacted>',
                          'authorization': 'Bearer <redacted>', 'SigningKey': '<redacted>', 'safe': [True, 'unchanged']}
        for interrupted in (False, True):
            with self.subTest(interrupted=interrupted), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                output = root / 'result'
                head = Head([raw_document])
                call = self.call()
                # The real assertion engine must see the original, not the retained/redacted JSON.
                call['assertions'].append({'path': '/document/note', 'operator': 'equals', 'value': api_key})
                replace = Path.replace
                snapshots = []

                def check_before_replacement(temporary, receipt):
                    self.assertEqual(output / 'live-result.tmp', temporary)
                    self.assertEqual(output / 'live-result.json', receipt)
                    raw = temporary.read_bytes()
                    for canary in (b'receipt-live-token', b'receipt-api-', b'fixture-opaque-bearer', b'fixture-opaque-signing', b'5135790246'):
                        self.assertNotIn(canary, raw)
                    snapshot = _decode_json(raw)
                    observed = [attempt['document']['document'] for phase in snapshot['phases']
                                for attempt in phase['attempts'] if 'document' in attempt]
                    self.assertTrue(all(document == clean_document for document in observed))
                    if observed:
                        snapshots.append(snapshot)
                        if interrupted:
                            # Leave the checkpoint exactly as an interruption before rename would.
                            raise KeyboardInterrupt
                    return replace(temporary, receipt)

                with patch.object(Path, 'replace', check_before_replacement), \
                        redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                    if interrupted:
                        with self.assertRaises(KeyboardInterrupt):
                            self.run_checkpoint_case(root, call, head)
                    else:
                        code, selection, binding = self.run_checkpoint_case(root, call, head)
                        self.assertEqual(0, code)
                self.assertTrue(snapshots)
                self.assertEqual('', stderr.getvalue())
                self.assertEqual(api_key, head.last_cli['document']['note'])
                if interrupted:
                    self.assertEqual('', stdout.getvalue())
                    staged = _decode_json((output / 'live-result.tmp').read_bytes())
                    self.assertEqual(snapshots[-1], staged)
                    self.assertEqual('running', staged['result'])
                    self.assertEqual('running', _decode_json((output / 'live-result.json').read_bytes())['result'])
                else:
                    self.assertTrue(stdout.getvalue().startswith('PASSED fixture.operation; receipt: '))
                    self.assertFalse((output / 'live-result.tmp').exists())
                    result = _decode_json((output / 'live-result.json').read_bytes())
                    self.assertEqual(snapshots[-1], result)
                    self.assertEqual(binding, result['binding'])
                    require_phases(selection, result['phases'])
                    self.assertEqual(['cli', 'mcp'], [phase['head'] for phase in result['phases']])

    def test_live_failures_keep_diagnostics_without_unstructured_secret_representations(self):
        opaque = 'private-structured-fixture'
        data = {'SigningKey': {'value': opaque}, 'note': 'Bearer fixture-opaque-bearer', 'safe': 'unchanged'}
        for mode, detail in (('gateway', 'CLI exit 2'), ('assertion', 'assertion equals at /document/value'),
                             ('adapter', 'MCP adapter did not return a valid response.'),
                             ('validation', 'resolved Core compatibility failed (VectorError).')):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                call = self.call()
                if mode == 'gateway':
                    head = Head([{'error': {'code': 'gateway_error', 'status': 403, 'detail': f'Upstream: {data!r}'}}])
                else:
                    head = Head([{'document': {'value': data if mode == 'assertion' else 7}}])
                def malformed_reply(*_args):
                    raise VectorError(f'missing structuredContent: {data!r}')
                if mode == 'adapter':
                    head.mcp = malformed_reply
                validation = VectorError(f'resolved Core compatibility failed: {data!r}') if mode == 'validation' else None
                with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                    code, _, _ = self.run_checkpoint_case(root, call, head, validation=validation)
                receipt = root / 'result' / 'live-result.json'
                raw = receipt.read_text(encoding='utf-8')
                failure = _decode_json(raw)
                self.assertEqual(1, code)
                self.assertEqual('failed', failure['result'])
                self.assertEqual('', stderr.getvalue())
                if mode == 'validation':
                    self.assertEqual([], head.calls)
                    self.assertEqual([], failure['phases'][-1]['attempts'])
                else:
                    self.assertEqual('failed', failure['phases'][-1]['attempts'][-1]['result'])
                phase_diagnostic = failure['phases'][-1].get('lastFailure', failure['phases'][-1]['error'])
                for evidence in (raw, stdout.getvalue(), phase_diagnostic, failure['error']):
                    self.assertIn(detail, evidence)
                    self.assertNotIn(opaque, evidence)
                    self.assertNotIn('fixture-opaque-bearer', evidence)
                    if mode == 'gateway':
                        self.assertIn('gateway_error', evidence)
                        self.assertIn('403', evidence)
                        self.assertIn('<redacted>', evidence)
                    if mode == 'assertion':
                        self.assertIn('<redacted>', evidence)
                        self.assertIn('unchanged', evidence)

    def test_receipt_refuses_success_if_redaction_conflicts_with_required_proof(self):
        for credential in ('operation', 'bound-packageId'):
            with self.subTest(credential=credential), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                head = Head([{'document': {'value': 7}}])
                with redirect_stdout(io.StringIO()) as stdout:
                    code, _, _ = self.run_checkpoint_case(root, self.call(), head, extra_env={'FIXTURE_SECRET': credential})
                receipt = _decode_json((root / 'result' / 'live-result.json').read_bytes())
                self.assertEqual('failed', receipt['result'])
                self.assertIn('Credential redaction would change required semantic receipt fields.', receipt['error'])
                self.assertTrue(stdout.getvalue().startswith('FAILED '))
                self.assertEqual(1, code)
                self.assertEqual(1, len(head.calls))
                self.assertEqual(1, len(head.mcp_calls))

    def test_live_entry_guards_fail_before_preflight_or_execution(self):
        valid = {**LIVE_IDENTITY, 'MCPCLI_ISOLATED_TOPOLOGY': '1', 'MCPCLI_LIVE_TOKEN': 'private-token',
                 'MCPCLI_LIVE_URL': 'http://127.0.0.1:1234/'}
        refused = [('MCPCLI_ISOLATED_TOPOLOGY', None), ('MCPCLI_ISOLATED_TOPOLOGY', '0'),
                   ('MCPCLI_LIVE_TOKEN', ''), ('MCPCLI_LIVE_TOKEN', None), ('MCPCLI_LIVE_TOKEN', '   \t\n'),
                   ('MCPCLI_LIVE_ISSUER', None), ('MCPCLI_LIVE_ISSUER', 'http://example.invalid/issuer'),
                   ('MCPCLI_LIVE_ISSUER', 'ftp://owner.invalid/issuer'), ('MCPCLI_LIVE_ISSUER', '/issuer'),
                   ('MCPCLI_LIVE_ISSUER', ' https://owner.invalid/issuer'), ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/is suer'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/is\tsuer'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/issuer\x7f'),
                   ('MCPCLI_LIVE_ISSUER', 'https://user@owner.invalid/issuer'),
                   ('MCPCLI_LIVE_ISSUER', 'https://@owner.invalid/issuer'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/issuer?query=1'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/issuer?'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/issuer#fragment'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid/issuer#'),
                   ('MCPCLI_LIVE_ISSUER', 'https://owner.invalid:wrong/issuer'),
                   ('MCPCLI_LIVE_AUDIENCE', None), ('MCPCLI_LIVE_AUDIENCE', ' '),
                   ('MCPCLI_LIVE_AUDIENCE', ' leading'), ('MCPCLI_LIVE_AUDIENCE', 'trailing '),
                   ('MCPCLI_LIVE_AUDIENCE', 'non-ascii-é'), ('MCPCLI_LIVE_AUDIENCE', 'embedded\ttab'),
                   ('MCPCLI_LIVE_AUDIENCE', 'non-printable\x7f'), ('MCPCLI_LIVE_AUDIENCE', 'a' * 257),
                   ('MCPCLI_LIVE_URL', ''), ('MCPCLI_LIVE_URL', 'https://127.0.0.1/'),
                   ('MCPCLI_LIVE_URL', 'http://example.com/'), ('MCPCLI_LIVE_URL', 'http://127.0.0.2/'),
                   ('MCPCLI_LIVE_URL', 'http://user@127.0.0.1/'), ('MCPCLI_LIVE_URL', 'http://user:secret@localhost/'),
                   ('MCPCLI_LIVE_URL', 'http://:secret@localhost/'), ('MCPCLI_LIVE_URL', 'http://@127.0.0.1/'),
                   ('MCPCLI_LIVE_URL', 'http://localhost/?query=value'), ('MCPCLI_LIVE_URL', 'http://[::1]/#fragment')]
        for key, value in refused:
            with self.subTest(key=key, value=value), tempfile.TemporaryDirectory() as directory:
                environment = dict(valid)
                if value is None:
                    del environment[key]
                else:
                    environment[key] = value
                with patch.dict('os.environ', environment, clear=True), \
                        patch.object(run_live, 'preflight') as preflight, patch.object(run_live, 'execute') as execute:
                    self.assertEqual(1, run_live.main(['--operation', 'fixture.operation', '--output', directory]))
                preflight.assert_not_called()
                execute.assert_not_called()
                report = json.loads((Path(directory) / 'live-result.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertEqual([], report['phases'])
                if key in ('MCPCLI_LIVE_ISSUER', 'MCPCLI_LIVE_AUDIENCE'):
                    name = key.rsplit('_', 1)[-1].lower()
                    self.assertIn(f'The native fixture {name} must', report['error'])

    def test_native_identity_accepts_https_and_loopback_issuers_and_printable_ascii_audiences(self):
        for issuer, expected in (
            ('https://issuer.invalid/realms/native', 'https://issuer.invalid/realms/native'),
            ('http://localhost:1234/realms/native', 'http://127.0.0.1:1234/realms/native'),
            ('http://127.0.0.1/realms/native', 'http://127.0.0.1/realms/native'),
            ('http://[::1]:1234/realms/native', 'http://[::1]:1234/realms/native'),
        ):
            with self.subTest(issuer=issuer):
                self.assertEqual(expected, run_live._fixture_issuer(issuer))
        for audience in ('a', 'owner audience', 'z' * 256):
            with self.subTest(audience=audience):
                self.assertEqual(audience, run_live._fixture_audience(audience))


class ExecutionTests(unittest.TestCase):
    def selection(self, operation, *, historical=False):
        from live_plans import ROOT, load_plan
        vectors = ROOT / 'tools/conformance-vectors/v1'
        if not historical:
            vectors /= 'current'
        vector = next(path for path in (vectors / 'modules').rglob('*.vector.json')
                      if json.loads(path.read_text())['operation'] == operation)
        plan_path = ROOT / 'tools/live-topology' / ('plans' if historical else 'plans-current') / (operation + '.json')
        return {'operation': operation, 'vector': vector, 'plan': load_plan(plan_path, vector), 'plan_path': plan_path}

    @staticmethod
    def put(document, pointer, value):
        tokens = pointer[1:].split('/')
        parent = document
        for i, token in enumerate(tokens[:-1]):
            key = int(token) if isinstance(parent, list) else token
            container = [] if tokens[i + 1].isdigit() else {}
            if isinstance(parent, list):
                while len(parent) <= key: parent.append({})
            if key not in parent if isinstance(parent, dict) else parent[key] is None:
                parent[key] = container
            parent = parent[key]
        key = int(tokens[-1]) if isinstance(parent, list) else tokens[-1]
        if isinstance(parent, list):
            while len(parent) <= key: parent.append({})
        parent[key] = value

    def documents(self, selection):
        from live_plans import _load_json, _steps
        import copy
        steps = dict(_steps(_load_json(selection['vector'])))
        documents, calls = [], []
        command = 0
        for action in selection['plan']['actions']:
            call = steps[action['step']] if 'step' in action else action['query']
            calls.append(call)
            document = {'operation': call['operation'], 'tenant': call['envelope']['tenant']}
            if call['kind'] == 'command':
                command += 1
                identifier = str(command).zfill(26)
                document.update(status='accepted', aggregateId=call['expectedGateway']['body']['aggregateId'],
                                messageId=identifier, correlationId=call['envelope'].get('correlationId', identifier))
            else:
                document['document'] = {}
                response = call.get('scriptedResponse', {}).get('body', {})
                if 'payload' in response: document['document'] = copy.deepcopy(response['payload'])
                paging = response.get('metadata', {}).get('paging')
                if paging is not None: document['paging'] = copy.deepcopy(paging)
            for assertion in call['assertions']:
                if assertion['operator'] == 'exists' and assertion['value'] is False:
                    continue
                present, _ = run_live._pointer(document, assertion['path'])
                if present:
                    continue
                value = assertion['value']
                if assertion['operator'] == 'arrayLength': value = [{} for _ in range(value)]
                elif assertion['operator'] == 'contains': value = [value]
                elif assertion['operator'] == 'exists': value = 'present'
                self.put(document, assertion['path'], value)
            for capture in action.get('captures', []):
                self.put(document, capture['path'], '2026-01-01T00:00:00Z' if capture['type'] == 'timestamp' else 'real-cursor')
            documents.append(document)
        return calls, documents

    def execute(self, selection, documents, report=None, *, validation=None):
        head = Head(documents)
        head.env = {}
        allowed_calls = []
        head.allow_extensions = lambda keys, **kwargs: allowed_calls.append((keys, kwargs))
        report = report if report is not None else {'phases': []}
        original = run_live.observe
        tick = [0]
        def pause(seconds): tick[0] += seconds
        def observe(*args, **kwargs):
            return original(*args, **kwargs, clock=lambda: tick[0], pause=pause)
        with patch.object(run_live, 'HeadProcess', return_value=head), \
                patch.object(run_live, 'validate_call', side_effect=validation) as validate, \
                patch.object(run_live, 'observe', side_effect=observe):
            run_live.execute(selection, Path('/selected/host.dll'), 'http://127.0.0.1/', 'private-token', report,
                             issuer=LIVE_IDENTITY['MCPCLI_LIVE_ISSUER'], audience=LIVE_IDENTITY['MCPCLI_LIVE_AUDIENCE'])
        self.assertEqual(len(selection['plan']['actions']), validate.call_count)
        for checked, phase in zip(validate.call_args_list, [item for item in report['phases'] if item['head'] == 'cli']):
            self.assertIs(head, checked.args[0])
            self.assertEqual(phase['resolvedCall'], {key: checked.args[1][key] for key in phase['resolvedCall']})
        # Atomic v2 profile binds gateway + bearer-env + allowedExtensions while the live token stays in private env.
        self.assertEqual('private-token', head.env['EVENTSTORE_TOKEN'])
        self.assertNotIn('EVENTSTORE_URL', head.env)
        self.assertEqual(1, len(allowed_calls))
        self.assertEqual({'gateway': 'http://127.0.0.1/', 'token_source': 'bearer-env',
                          'issuer': LIVE_IDENTITY['MCPCLI_LIVE_ISSUER'], 'audience': LIVE_IDENTITY['MCPCLI_LIVE_AUDIENCE']},
                         allowed_calls[0][1])
        self.assertEqual([(None, phase['resolvedCall']['envelope']['tenant'], phase['resolvedCall']['envelope'].get('actor'))
                          for phase in report['phases'] if phase['head'] == 'cli' for _ in phase['attempts']],
                         [tuple(arguments[1:]) for arguments, _ in head.calls])
        self.assertNotIn('private-token', json.dumps([arguments for arguments, _ in head.calls]))
        self.assertNotIn('http://127.0.0.1/', json.dumps([arguments for arguments, _ in head.calls]))
        return head, report

    def test_dynamic_cursor_and_audit_windows_reach_cli_and_actual_core_validation(self):
        import copy
        from live_plans import HeadProcess, ROOT, validate_calls
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        first = '2026-10-20T12:34:56.123456+00:00'
        last = '2026-10-20T12:35:57.654321+00:00'
        collected = []
        for operation in ['tenants.list-tenants', 'tenants.get-tenant-audit']:
            with self.subTest(operation=operation):
                selection = self.selection(operation)
                _, documents = self.documents(selection)
                actions = selection['plan']['actions']
                for action, document in zip(actions, documents):
                    for capture in action.get('captures', []):
                        value = {'continuation': 'signed-cursor-from-live-result',
                                 'firstTime': first, 'lastTime': last}[capture['name']]
                        self.put(document, capture['path'], value)
                def collect(_, call):
                    collected.append(copy.deepcopy(call))
                head, report = self.execute(selection, documents, validation=collect)
                indices = {action.get('step', action.get('label')): index for index, action in enumerate(actions)}
                continuation = head.calls[indices['/postconditions/0']][0][0]
                self.assertIn('--cursor=signed-cursor-from-live-result', continuation)
                if operation == 'tenants.get-tenant-audit':
                    expected = {'time-upper-inclusive': ('To', first), 'time-lower-inclusive': ('From', last),
                                'time-before-first': ('To', '2026-10-20T12:34:56.122456+00:00'),
                                'time-after-last': ('From', '2026-10-20T12:35:57.655321+00:00')}
                    for phase, (field, value) in expected.items():
                        arguments = head.calls[indices[phase]][0][0]
                        payload = json.loads(arguments[arguments.index('--payload') + 1])
                        self.assertEqual(value, payload[field], phase)
        self.assertTrue(collected)
        with tempfile.TemporaryDirectory() as home:
            validate_calls(HeadProcess(host, home, 30), collected)

    def test_resolved_core_refusal_prevents_that_phase_from_reaching_cli(self):
        from live_plans import HeadProcess, ROOT, validate_call
        selection = self.selection('tenants.get-tenant-audit')
        _, documents = self.documents(selection)
        action = next(item for item in selection['plan']['actions'] if item.get('label') == 'time-upper-inclusive')
        action['query']['payload']['UnexpectedProperty'] = True
        rejected_index = selection['plan']['actions'].index(action)
        report = {'phases': []}
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        with tempfile.TemporaryDirectory() as home:
            core = HeadProcess(host, home, 30)
            def validate(_, call):
                validate_call(core, call)
            with self.assertRaisesRegex(VectorError, 'resolved Core compatibility failed'):
                self.execute(selection, documents, report, validation=validate)
        self.assertEqual(rejected_index + 1, len([phase for phase in report['phases'] if phase['head'] == 'cli']))
        self.assertEqual('failed', report['phases'][-1]['result'])
        self.assertEqual([], report['phases'][-1]['attempts'])

    def test_every_vector_submits_each_declared_command_once_at_executor_boundary(self):
        from live_plans import ROOT, require_phases
        for path in sorted((ROOT / 'tools/live-topology/plans-current').glob('*.json')):
            operation = json.loads(path.read_text())['operation']
            with self.subTest(operation=operation):
                selection = self.selection(operation)
                calls, documents = self.documents(selection)
                head, report = self.execute(selection, documents)
                self.assertEqual(len(calls), len(head.calls))
                require_phases(selection, report['phases'])
                commands = [call for call in calls if call['kind'] == 'command']
                actual = [phase for phase in report['phases'] if phase['kind'] == 'command']
                self.assertEqual([call['operation'] for call in commands], [phase['operation'] for phase in actual])
                self.assertTrue(all(len(phase['attempts']) == 1 for phase in actual))
                queries = [call for call in calls if call['kind'] == 'query']
                self.assertEqual(len(queries), len(head.mcp_calls))
                self.assertEqual([call['operation'] for call in queries],
                    [phase['operation'] for phase in report['phases'] if phase['head'] == 'mcp'])
                self.assertTrue(all(phase['kind'] == 'query' for phase in report['phases'] if phase['head'] == 'mcp'))

    def test_intentional_repeated_noop_is_submitted_and_only_delayed_reads_repeat(self):
        from live_plans import require_phases
        selection = self.selection('parties.deactivate-party', historical=True)
        calls, documents = self.documents(selection)
        delayed = dict(documents[1], document={})
        head, report = self.execute(selection, [documents[0], delayed, *documents[1:]])
        self.assertEqual(len(calls) + 1, len(head.calls))
        commands = [phase for phase in report['phases'] if phase['kind'] == 'command']
        self.assertEqual(['parties.create-party', 'parties.deactivate-party', 'parties.deactivate-party'],
                         [phase['operation'] for phase in commands])
        self.assertTrue(all(len(phase['attempts']) == 1 for phase in commands))
        self.assertEqual(2, len(report['phases'][1]['attempts']))
        require_phases(selection, report['phases'])

    def test_parties_offset_probes_reject_a_server_that_repeats_the_first_page(self):
        for operation, historical in [('parties.list-parties', False), ('parties.search-parties', True)]:
            with self.subTest(operation=operation):
                selection = self.selection(operation, historical=historical)
                calls, documents = self.documents(selection)
                invocation_index = next(i for i, action in enumerate(selection['plan']['actions'])
                                        if action.get('step') == '/invocation')
                probe_index = next(i for i, call in enumerate(calls) if call['envelope'].get('offset') == 2)
                probe, invocation = calls[probe_index], calls[invocation_index]
                self.assertEqual(invocation['payload'], probe['payload'])
                self.assertEqual({**invocation['envelope'], 'offset': 2, 'pageSize': 2}, probe['envelope'])
                repeated = {**documents[probe_index], 'document': documents[invocation_index]['document']}
                report = {'phases': []}
                with self.assertRaisesRegex(VectorError, 'offset-after-only-match .*?/document/items'):
                    self.execute(selection, documents[:probe_index] + [repeated] * 91, report)
                self.assertEqual('failed', report['phases'][-1]['result'])

    def test_reused_message_identity_fails_repeated_noop_phase(self):
        selection = self.selection('parties.deactivate-party', historical=True)
        calls, documents = self.documents(selection)
        indices = [i for i, call in enumerate(calls) if call['kind'] == 'command']
        documents[indices[-1]]['messageId'] = documents[indices[-2]]['messageId']
        report = {'phases': []}
        with self.assertRaisesRegex(VectorError, '/messageId was reused'):
            self.execute(selection, documents, report)
        self.assertEqual('failed', report['phases'][-1]['result'])

    def test_failed_mcp_read_retains_the_successful_cli_phase(self):
        selection = self.selection('parties.deactivate-party', historical=True)
        _, documents = self.documents(selection)
        report = {'phases': []}
        with patch.object(Head, 'mcp', return_value=(True, {'error': {'code': 'gateway_error', 'status': 403}})):
            with self.assertRaisesRegex(VectorError, 'MCP exit 2'):
                self.execute(selection, documents, report)
        self.assertEqual(['passed', 'passed', 'failed'], [phase['result'] for phase in report['phases']])
        self.assertEqual(['cli', 'cli', 'mcp'], [phase['head'] for phase in report['phases']])
        self.assertNotIn('error', report['phases'][1])

    def test_ordinary_failed_observation_marks_its_phase_failed(self):
        selection = self.selection('parties.deactivate-party', historical=True)
        _, documents = self.documents(selection)
        report = {'phases': []}
        with self.assertRaisesRegex(VectorError, 'CLI exit 2'):
            self.execute(selection, [documents[0], {'error': {'code': 'gateway_error', 'status': 403}}], report)
        self.assertEqual('passed', report['phases'][0]['result'])
        self.assertEqual('failed', report['phases'][1]['result'])
        self.assertEqual('failed', report['phases'][1]['attempts'][0]['result'])

    def test_parent_binding_mismatch_never_reaches_execute(self):
        from live_plans import BINDING_KEYS
        for changed in BINDING_KEYS:
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as directory:
                binding = {key: 'parent-' + key for key in BINDING_KEYS}
                selected = {'operation': 'fixture.operation', **binding, changed: 'valid-new-identity'}
                with patch.dict('os.environ', {**LIVE_IDENTITY, 'MCPCLI_ISOLATED_TOPOLOGY': '1', 'MCPCLI_LIVE_TOKEN': 'private-token',
                                              'MCPCLI_LIVE_URL': 'http://127.0.0.1:1234/', 'MCPCLI_LIVE_BINDING': json.dumps(binding)}), \
                        patch.object(run_live, 'preflight', return_value=[selected]), patch.object(run_live, 'execute') as execute:
                    self.assertEqual(1, run_live.main(['--operation', 'fixture.operation', '--output', directory]))
                execute.assert_not_called()
                self.assertIn('parent preflight binding', json.loads((Path(directory) / 'live-result.json').read_text())['error'])

    def test_hard_termination_retains_prior_phases_and_sanitized_inflight_attempt(self):
        import os
        import sys
        import time
        from live_plans import ROOT, BINDING_KEYS
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            binding = {key: key for key in BINDING_KEYS}
            script = '''
import json,os,pathlib,sys,time
sys.path.insert(0, sys.argv[1])
import run_live
from live_plans import _load_json,_steps
vector=pathlib.Path(sys.argv[2]); plan=json.loads(pathlib.Path(sys.argv[3]).read_text())
selection=dict(operation='parties.deactivate-party',vector=vector,plan=plan,**json.loads(os.environ['MCPCLI_LIVE_BINDING']))
run_live.preflight=lambda *a,**k:[selection]
run_live.validate_call=lambda *a:None
class Head:
 def __init__(self,*a): self.env={}; self.timeout=30; self.count=0
 def allow_extensions(self,*a,**kw): pass
 def cli(self,*a):
  self.count+=1
  if self.count>1:
   pathlib.Path(sys.argv[4],'blocked').touch()
   time.sleep(60)
  call=dict(_steps(_load_json(vector)))['/prerequisites/0']
  return 0,dict(operation=call['operation'],tenant=call['envelope']['tenant'],status='accepted',aggregateId=call['expectedGateway']['body']['aggregateId'],messageId='0'*25+'1',correlationId=call['envelope']['correlationId'],note=os.environ['MCPCLI_LIVE_TOKEN'])
run_live.HeadProcess=Head
sys.exit(run_live.main(['--operation','parties.deactivate-party','--output',sys.argv[4]]))
'''
            selection = self.selection('parties.deactivate-party', historical=True)
            environment = {**os.environ, **LIVE_IDENTITY}
            environment.update(MCPCLI_ISOLATED_TOPOLOGY='1', MCPCLI_LIVE_URL='http://127.0.0.1:1234/',
                               MCPCLI_LIVE_TOKEN='private-kill-token', MCPCLI_LIVE_BINDING=json.dumps(binding))
            process = subprocess.Popen([sys.executable, '-c', script, str(ROOT / 'tools/live-topology'),
                                        str(selection['vector']), str(selection['plan_path']), directory],
                                       env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 10
                while not (output / 'blocked').exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue((output / 'blocked').exists())
                process.kill(); process.communicate(timeout=5)
                raw = (output / 'live-result.json').read_text()
                self.assertNotIn('private-kill-token', raw)
                report = json.loads(raw)
                self.assertEqual('passed', report['phases'][0]['result'])
                self.assertEqual('running', report['phases'][1]['result'])
                self.assertEqual(1, len(report['phases'][1]['attempts']))
            finally:
                if process.poll() is None: process.kill()
                process.communicate(timeout=5)
