"""Exercise installed-smoke assertions and retained failure diagnostics without hosted services."""

import contextlib
import hashlib
from concurrent.futures import ThreadPoolExecutor
import importlib
import io
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_redaction import ShortEvidenceCredentialError, is_credential_variable
MCP_DIAGNOSTIC_CREDENTIAL = 'synthetic-opaque-mcp-credential'
CONNECTED_CREDENTIAL = 'synthetic-escaped-connected-credential'


class PairedSmokeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if not is_credential_variable(k)}, clear=True)
        )
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.smoke = importlib.import_module('smoke-paired-tool')

    def test_protocol_requires_response_or_notification_envelopes(self):
        valid = [
            {'jsonrpc': '2.0', 'id': 1, 'result': {}},
            {'jsonrpc': '2.0', 'id': 'one', 'error': {'code': -32601, 'message': 'missing'}},
            {'jsonrpc': '2.0', 'method': 'notifications/message', 'params': {'level': 'info'}},
        ]
        for document in valid:
            self.assertEqual(self.smoke.protocol_document(json.dumps(document)), document)
        invalid = [[], {'jsonrpc': '2.0', 'debug': 'not protocol'},
                   {'jsonrpc': '2.0', 'id': 1}, {'jsonrpc': '2.0', 'id': True, 'result': {}},
                   {'jsonrpc': '2.0', 'id': 1, 'result': {}, 'debug': 'extra'},
                   {'jsonrpc': '2.0', 'id': 1, 'result': {}, 'error': {}},
                   {'jsonrpc': '2.0', 'id': 1, 'error': {'code': 'bad', 'message': 'missing'}},
                   {'jsonrpc': '2.0', 'method': 'notifications/message', 'params': 'debug'},
                   {'jsonrpc': '2.0', 'id': 2, 'method': 'server/request'}]
        for document in invalid:
            with self.subTest(document=document), self.assertRaises(ValueError):
                self.smoke.protocol_document(json.dumps(document))

    def test_unrelated_messages_share_one_monotonic_request_deadline(self):
        class Messages:
            def __init__(self): self.timeouts = []
            def get(self, timeout):
                self.timeouts.append(timeout)
                if len(self.timeouts) > 2:
                    raise AssertionError('The request restarted its deadline after unrelated output.')
                return b'{"jsonrpc":"2.0","method":"notifications/message","params":{}}\n'
        messages = Messages()
        sent = []
        with patch.object(self.smoke.time, 'monotonic', side_effect=[100, 100, 130, 160]):
            with self.assertRaisesRegex(ValueError, '60 second deadline'):
                self.smoke.request_mcp(sent.append, messages, 1, 'initialize', {})
        self.assertEqual(messages.timeouts, [60, 30])
        self.assertEqual(len(sent), 1)

    def test_connected_fixture_teardown_bounds_a_stalled_peer(self):
        accepted = threading.Event()
        peer = None
        original = self.smoke.ConnectedFixtureServer.get_request

        def observe(server):
            connection = original(server)
            accepted.set()
            return connection

        def stall(_name, argv, **kwargs):
            nonlocal peer
            from urllib.parse import urlparse
            url = urlparse(kwargs['override']['EVENTSTORE_GATEWAY'])
            peer = socket.create_connection((url.hostname, url.port), timeout=1)
            peer.sendall(b'GET /api/v1/routing/catalog HTTP/1.1\r\n')
            if not accepted.wait(timeout=2):
                raise AssertionError('The fixture did not accept the stalled connection.')
            return subprocess.CompletedProcess(argv, 0, stdout=b'{"modules":[]}\n', stderr=b'')

        with patch.object(self.smoke.ConnectedFixtureServer, 'get_request', observe), \
                patch.object(self.smoke.ConnectedFixtureServer, 'request_timeout', 0.1), ThreadPoolExecutor(1) as work:
            pending = work.submit(self.smoke.connected_smoke, 'fake-tool', {}, self.root, self.root,
                                  stall, self.smoke.json_document)
            try:
                with self.assertRaisesRegex(ValueError, 'Connected discovery differs from the private v3 fixture'):
                    pending.result(timeout=3)
                self.assertEqual(peer.recv(1), b'')
            finally:
                if peer is not None:
                    peer.close()

    def test_json_escaped_credentials_are_detected_before_generic_redaction(self):
        for before, after in (
            (b'{"error":"Authorization: Bearer ', b'"}'),
            (b'{"error":"eyJheader.', b'.synthetic-signature"}'),
            (b'{"error":"-----BEGIN PRIVATE KEY-----\n', b'\n-----END PRIVATE KEY-----"}'),
            (b'{"privateKey":"', b'"}'),
        ):
            token = CONNECTED_CREDENTIAL.encode()
            escaped = rb'\u0073' + token[1:]
            value = before + escaped + after
            with self.subTest(value=value):
                self.assertNotIn(token, value)
                self.assertTrue(self.smoke.exposes_fixture_credential(value, (token,)))
                self.assertNotIn(escaped, self.smoke.redact_capture(value, (token,)))
                self.assertFalse(self.smoke.exposes_fixture_credential(value, (b'unrelated-fixture-credential',)))

    def test_completed_command_redacts_both_retained_channels(self):
        credential = b'synthetic-completed-credential'
        argv = ['tool', 'modules']
        completed = subprocess.CompletedProcess(argv, 0,
                                               stdout=b'out ' + credential + b'\n',
                                               stderr=b'err ' + credential + b'\n')
        with patch.object(self.smoke.subprocess, 'run', return_value=completed):
            self.smoke.execute_command(self.root, self.root, {}, 'modules', argv, capture_secrets=(credential,))
        self.assertEqual((self.root / 'modules.stdout.txt').read_bytes(), b'out [REDACTED]\n')
        self.assertEqual((self.root / 'modules.stderr.txt').read_bytes(), b'err [REDACTED]\n')
        self.assertNotIn(credential, (self.root / 'modules.command.json').read_bytes())

    def test_timeout_retains_partial_channels_and_command_outcome(self):
        credential = b'synthetic-timeout-credential'
        error = subprocess.TimeoutExpired(['tool', 'modules'], 120, output=b'partial stdout ' + credential,
                                          stderr=b'partial stderr ' + credential)
        with patch.object(self.smoke.subprocess, 'run', side_effect=error) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                self.smoke.execute_command(self.root, self.root, {}, 'modules', ['tool', 'modules'], capture_secrets=(credential,))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.kwargs['timeout'], 120)
        self.assertEqual((self.root / 'modules.stdout.txt').read_bytes(), b'partial stdout [REDACTED]')
        self.assertEqual((self.root / 'modules.stderr.txt').read_bytes(), b'partial stderr [REDACTED]')
        self.assertNotIn(credential, (self.root / 'modules.command.json').read_bytes())
        self.assertEqual(json.loads((self.root / 'modules.command.json').read_text()),
                         {'argv': ['tool', 'modules'], 'exit_code': None, 'outcome': 'timeout', 'timeout_seconds': 120})
        self.assertFalse((self.root / 'smoke.json').exists())

    def config_fixture(self, no_op=None, wrong_document=False):
        path = self.root / 'mcpcli.json'
        stored = {'version': 2, 'profiles': {}}
        path.write_text(json.dumps(stored))
        calls = []
        def execute(name, argv, *, stdin, capture_secrets):
            self.assertEqual(capture_secrets, (b'staged-private-token', b'rotated-private-token'))
            calls.append(name)
            state = json.loads(json.dumps(stored))
            if name == 'config-add':
                self.assertEqual(argv, ['tool', 'config', 'profile', 'add', 'staged', '--gateway', 'http://127.0.0.1:1',
                                        '--issuer', 'http://127.0.0.1:18080/realms/hexalith', '--audience', 'hexalith-eventstore',
                                        '--token-source', 'loopback-token', '--token-input', 'stdin'])
                self.assertEqual(stdin, b'staged-private-token\n')
                state['profiles']['staged'] = {
                    'gateway': argv[6], 'issuer': argv[8], 'audience': argv[10], 'tokenSource': argv[12],
                    'token': stdin.rstrip(b'\n').decode('ascii'),
                }
                document = {'name': 'staged', 'activeProfile': None}
            elif name == 'config-use':
                state['activeProfile'] = 'staged'
                document = {'activeProfile': 'staged'}
            elif name == 'config-set-tenant':
                self.assertEqual(argv, ['tool', 'config', 'set', 'staged', 'tenant', 'release-smoke'])
                state['profiles']['staged']['tenant'] = argv[-1]
                document = {'profile': 'staged', 'field': 'tenant'}
            elif name == 'config-rotate-token':
                self.assertEqual(argv, ['tool', 'config', 'profile', 'rotate-token', 'staged', '--token-input', 'stdin'])
                self.assertEqual(stdin, b'rotated-private-token')
                state['profiles']['staged']['token'] = stdin.decode('ascii')
                document = {'name': 'staged', 'activeProfile': 'staged'}
            elif name == 'config-current':
                document = {
                    'profile': 'staged', 'gateway': 'http://127.0.0.1:1/',
                    'issuer': 'http://127.0.0.1:18080/realms/hexalith', 'audience': 'hexalith-eventstore',
                    'tokenSource': 'loopback-token', 'token': 'rota***',
                    'tenant': state['profiles']['staged']['tenant'], 'allowTenantOverride': False, 'allowedExtensions': [],
                    'format': 'json', 'output': None, 'readOnly': False, 'strict': False,
                    'sources': {key: 'default' for key in ('format', 'allowTenantOverride',
                                'readOnly', 'strict', 'output', 'allowedExtensions')}}
                document['sources'].update(profile='activeProfile', gateway='profile', issuer='profile',
                                           audience='profile', tokenSource='profile', token='profile', tenant='profile')
                if no_op == name: document['profile'] = None
            elif name == 'config-clear':
                state.pop('activeProfile')
                document = {'activeProfile': None}
            else:
                state['profiles'].pop('staged')
                document = {'name': 'staged', 'activeProfile': None}
            if name != no_op:
                stored.clear()
                stored.update(state)
                path.write_text(json.dumps(stored))
            return subprocess.CompletedProcess(argv, 0, stdout=(json.dumps({} if wrong_document else document) + '\n').encode(), stderr=b'')
        return path, execute, calls

    def test_config_requires_exact_documents_and_every_persisted_transition(self):
        path, execute, calls = self.config_fixture()
        self.smoke.config_smoke('tool', execute, path)
        self.assertEqual(calls, ['config-add', 'config-use', 'config-set-tenant', 'config-rotate-token',
                                 'config-current', 'config-clear', 'config-remove'])
        self.assertEqual(json.loads(path.read_text()), {'version': 2, 'profiles': {}})
        for name in calls:
            path, execute, _ = self.config_fixture(no_op=name)
            with self.subTest(no_op=name), self.assertRaises(ValueError):
                self.smoke.config_smoke('tool', execute, path)
        path, execute, _ = self.config_fixture(wrong_document=True)
        with self.assertRaisesRegex(ValueError, 'output document'):
            self.smoke.config_smoke('tool', execute, path)

    def mcp_fixture(self, mode):
        captures = self.root / ('captures-' + mode)
        captures.mkdir()
        output = self.root / ('output-' + mode)
        output.mkdir()
        modules = {'modules': [{'name': 'alpha'}, {'name': 'beta'}]}
        documents = {'alpha': {'operations': [{'name': 'alpha.one'}, {'name': 'alpha.two'}]},
                     'beta': {'operations': [{'name': 'beta.one'}]}}
        for name, document in documents.items():
            (captures / ('operations-' + name + '.json')).write_text(json.dumps(document))
            for operation in document['operations']:
                (captures / ('describe-' + operation['name'] + '.json')).write_text(json.dumps(operation))
        script = self.root / ('tool-' + mode)
        script.write_text('#!' + sys.executable + '\n' + '''import json, sys
mode = ''' + repr(mode) + '''
modules = ''' + repr(modules) + '''
operations = ''' + repr(documents) + '''
for line in sys.stdin:
    request = json.loads(line)
    if 'id' not in request: continue
    if mode == 'malformed':
        print('{"jsonrpc":"2.0","debug":"not a notification"}', flush=True)
    method = request['method']
    if method == 'initialize': result = {'protocolVersion': '2025-06-18'}
    elif method == 'tools/list':
        result = {'tools': [{'name': name} for name in ['list_modules', 'list_operations', 'describe_operation', 'send_command', 'run_query']]}
    else:
        parameters = request['params']
        name = parameters['name']
        arguments = parameters['arguments']
        error = False
        if name == 'list_modules': document = modules
        elif name == 'list_operations':
            document = operations[arguments['module']]
            if mode == 'wrong-list' and arguments['module'] == 'beta': document = {'operations': []}
        elif arguments['operation'] == '__missing__':
            document = {'error': {'code': 'unknown_operation'}}
            error = True
        else:
            document = {'name': arguments['operation']}
            if mode == 'wrong-description' and arguments['operation'] == 'alpha.two': document = {'name': 'wrong'}
        result = {'isError': error, 'structuredContent': document, 'content': [{'type': 'text', 'text': json.dumps(document)}]}
    print(json.dumps({'jsonrpc': '2.0', 'id': request['id'], 'result': result}), flush=True)
''')
        script.chmod(0o700)
        return script, output, captures, modules

    def test_mcp_checks_every_operation_list_and_description_and_retains_captures(self):
        tool, output, captures, modules = self.mcp_fixture('passed')
        self.smoke.mcp_smoke(tool, os.environ.copy(), self.root, output, captures, modules)
        expected = {'mcp-tools.json', 'mcp-modules.json', 'mcp-operations-alpha.json', 'mcp-operations-beta.json',
                    'mcp-describe-alpha.one.json', 'mcp-describe-alpha.two.json', 'mcp-describe-beta.one.json'}
        self.assertEqual({path.name for path in captures.glob('mcp-*.json')}, expected)
        self.assertTrue((output / 'mcp.stdout.jsonl').read_bytes())
        self.assertEqual((output / 'mcp.stderr.txt').read_bytes(), b'')
        for mode in ('wrong-list', 'wrong-description', 'malformed'):
            tool, output, captures, modules = self.mcp_fixture(mode)
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.smoke.mcp_smoke(tool, os.environ.copy(), self.root, output, captures, modules)
            transcript = (output / 'mcp.stdout.jsonl').read_bytes()
            self.assertTrue(transcript)
            self.assertTrue((output / 'mcp.stderr.txt').is_file())
            self.assertFalse((output / 'smoke.json').exists())
            if mode == 'malformed': self.assertIn(b'not a notification', transcript)

    def test_json_document_requires_utf8_lf_without_cr_or_bom(self):
        self.assertEqual(self.smoke.json_document(b'{"ok":true}\n'), {'ok': True})
        for bad in (b'{"ok":true}', b'{"ok":true}\r\n', b'{"ok":\rtrue}\n', b'\xef\xbb\xbf{"ok":true}\n',
                    b'{"ok":true}\n\n', b'{"ok":true}\n \t\n'):
            with self.subTest(raw=bad), self.assertRaisesRegex(ValueError, 'LF internally'):
                self.smoke.json_document(bad)
        with self.assertRaisesRegex(ValueError, 'duplicate key'):
            self.smoke.json_document(b'{"outer":[{"ok":false,"ok":true}]}\n')
        with self.assertRaises(UnicodeDecodeError):
            self.smoke.json_document(b'{"ok":"\xff"}\n')

    def _smoke_fixture(self, mode):
        case_root = self.root / ('smoke-' + mode)
        staging = case_root / 'packages'
        staging.mkdir(parents=True)
        version = '3.0.1'
        sha = 'a' * 40
        for name in (f'Hexalith.McpCli.Abstractions.{version}.nupkg', f'Hexalith.McpCli.{version}.nupkg'):
            (staging / name).write_bytes(b'fake-nupkg-' + name.encode('utf-8'))
        from product_packages import packages as package_digests
        digests = package_digests(staging, version)
        if mode == 'unbound-preparation':
            digests[f'Hexalith.McpCli.{version}.nupkg'] = '0' * 64
        prepared_path = case_root / 'prepared.json'
        prepared_path.write_text(json.dumps({
            'schema': 'mcpcli-product-packages/v1',
            'source_sha': sha,
            'version': version,
            'tool_version': version,
            'packages': digests,
        }), encoding='utf-8')
        bin_dir = case_root / 'bin'
        bin_dir.mkdir()
        fake_tool = case_root / 'fake_hexalith.py'
        description = 'Sample\tdescription\r\nwith a \\ separator'
        table_description = r'Sample\tdescription\r\nwith a \\ separator'
        fake_tool.write_text(f'''#!{sys.executable}
import json, os, pathlib, sys
mode = {mode!r}
version = {version!r}
staging = pathlib.Path({str(staging)!r})
args = sys.argv[1:]
modules = {{'modules': [{{'name': 'alpha', 'operationCount': 1, 'description': {description!r}}}]}}
ops = {{'operations': [{{'name': 'alpha.one'}}]}}
desc = {{'name': 'alpha.one', 'kind': 'query'}}
expected_err = {{'error': {{'code': 'configuration_invalid', 'message': 'Invalid mcpcli profile file: MCPCLI_HOME must be an absolute directory path.'}}}}

def emit(doc, stream=sys.stdout.buffer, crlf=False, bom=False, no_lf=False):
    raw = json.dumps(doc).encode('utf-8')
    if crlf:
        raw = raw + b'\\r\\n'
    elif not no_lf:
        raw = raw + b'\\n'
    if bom:
        raw = b'\\xef\\xbb\\xbf' + raw
    stream.write(raw)
    stream.flush()

def escaped_bearer(token):
    escaped = chr(92) + 'u%04x' % ord(token[0]) + token[1:]
    return (json.dumps({{'error': 'Authorization: Bearer LEAK_SENTINEL'}})
            .replace('LEAK_SENTINEL', escaped) + chr(10)).encode()

connected = 'EVENTSTORE_GATEWAY' in os.environ
if connected:
    import hashlib
    import urllib.error
    import urllib.request
    gateway = os.environ['EVENTSTORE_GATEWAY']
    token = os.environ['EVENTSTORE_TOKEN']
    assert os.environ['EVENTSTORE_ISSUER'] == gateway + '/realms/smoke'
    assert os.environ['EVENTSTORE_TOKEN_SOURCE'] == 'bearer-env'
    assert os.environ['EVENTSTORE_AUDIENCE'] == 'release-smoke-audience'
    group = 'gateway-domain-paired-smoke'

    def fetch():
        request = urllib.request.Request(gateway + '/api/v1/routing/catalog')
        if mode != 'connected-no-auth':
            request.add_header('Authorization', 'Bearer ' + token)
        with urllib.request.build_opener(urllib.request.ProxyHandler({{}})).open(request, timeout=5) as response:
            metadata = json.load(response)
        assert metadata['schemaVersion'] == 3 and metadata['generation'] == 1
        return metadata['operations'][0]

    def project(tool, params):
        unbalanced = mode == ('connected-mcp-unbalanced' if args[0] == 'mcp' else 'connected-cli-unbalanced')
        if unbalanced and tool == 'list_operations':
            row = {{'routeId': 'paired-smoke-lookup', 'kind': 'query', 'domain': 'paired-smoke',
                   'messageType': 'lookup', 'eligibility': 'agent-eligible'}}
        else:
            row = fetch()
        if tool == 'list_modules':
            if unbalanced:
                fetch()
            return {{'modules': [{{'name': group, 'operationCount': 1,
                                 'description': 'Gateway routing domain for served operations without a matched local contract.'}}]}}
        identity = '\\n'.join(row[field] for field in ('routeId', 'kind', 'domain', 'messageType'))
        name = group + '.' + row['messageType'] + '-route-' + hashlib.sha256(identity.encode()).hexdigest()
        operation = {{'name': name, 'kind': 'read', 'description': 'Gateway-served operation without a matched local contract.',
                      'executable': False, 'nonExecutableReason': 'unknown_operation',
                      'servedEligibility': row['eligibility'], 'contractDigestMatch': False}}
        if tool == 'list_operations':
            assert params['module'] == group
            return {{'module': group, 'operations': [operation]}}
        if params['operation'] == '__missing__':
            return {{'error': {{'code': 'unknown_operation'}}}}
        assert params['operation'] == name
        return {{**operation, 'schema': row['requestSchema'], 'lintFindings': []}}

    if args[0] != 'mcp':
        if mode == 'connected-channel-leaks':
            os.write(2, token.encode())
            emit({{'leaked': token}})
            raise SystemExit(0)
        if args == ['modules']:
            if mode == 'connected-offline-result':
                emit(modules)
                raise SystemExit(0)
            info = project('list_modules', {{}})
            if mode.startswith('connected-extra-method-'):
                verb = mode.removeprefix('connected-extra-method-').upper()
                request = urllib.request.Request(gateway + '/api/v1/routing/catalog', method=verb)
                request.add_header('Authorization', 'Bearer ' + token)
                try:
                    urllib.request.build_opener(urllib.request.ProxyHandler({{}})).open(request, timeout=5).close()
                except urllib.error.HTTPError as error:
                    error.close()
            if mode == 'connected-cli-stderr-only':
                escaped = chr(92) + 'u0073' + token[1:]
                os.write(2, ('plain diagnostic ' + escaped + chr(10)).encode())
            emit(info)
        elif args[0] == 'operations':
            emit(project('list_operations', {{'module': args[1]}}))
        elif args[0] == 'describe':
            emit(project('describe_operation', {{'operation': args[1]}}))
        else:
            raise SystemExit(1)
        raise SystemExit(0)

if args == ['--version']:
    if mode == 'credential-environment':
        if 'GH_TOKEN' in os.environ or 'AZURE_CLIENT_SECRET' in os.environ or os.environ.get('SMOKE_OFFLINE_CONTEXT') != 'kept':
            sys.exit(5)
    if mode == 'bad-version':
        sys.stdout.write('9.9.9\\n')
    else:
        sys.stdout.write(version + '\\n')
    if mode == 'version-stderr':
        sys.stderr.write('unexpected warning\\n')
    raise SystemExit(0)

if args == ['modules']:
    if mode == 'discovery-stderr':
        sys.stderr.write('diag\\n')
    if mode == 'empty-modules':
        emit({{'modules': []}})
    else:
        emit(modules, crlf=(mode == 'discovery-crlf'), bom=(mode == 'discovery-bom'), no_lf=(mode == 'discovery-no-lf'))
    raise SystemExit(0)

if args[:2] == ['operations', 'alpha']:
    if mode == 'operations-stderr':
        sys.stderr.write('operations diag\\n')
    emit({{'operations': []}} if mode == 'empty-operations' else ops)
    if mode == 'discovery-extra-lf':
        sys.stdout.buffer.write(b'\\n')
    raise SystemExit(0)

if args[:2] == ['describe', 'alpha.one']:
    if mode == 'describe-stderr':
        sys.stderr.write('describe diag\\n')
    if mode == 'discovery-duplicate-key':
        sys.stdout.buffer.write(b'{{"name":"different","name":"alpha.one","kind":"query"}}\\n')
    else:
        emit(desc)
    raise SystemExit(0)

if args[:2] == ['modules', '--output']:
    target = pathlib.Path(args[2])
    body = json.dumps(modules).encode('utf-8') + b'\\n'
    if mode == 'output-file-mismatch':
        body = b'{{"modules":[]}}\\n'
    if mode != 'output-file-missing':
        target.write_bytes(body)
    if mode == 'output-file-stdout':
        sys.stdout.write('leaked\\n')
    if mode == 'output-file-stderr':
        sys.stderr.write('leaked\\n')
    raise SystemExit(0)

if args == ['modules', '--format', 'table']:
    if mode == 'table-header-mismatch':
        sys.stdout.write('WRONG\\tHEADER\\n')
    else:
        sys.stdout.write('NAME\\tOPERATIONS\\tDESCRIPTION\\n')
        if mode != 'table-header-only':
            count = 2 if mode == 'table-wrong-count' else 1
            sys.stdout.write(f'alpha\\t{{count}}\\t' + {table_description!r} + '\\n')
    if mode == 'table-stderr':
        sys.stderr.write('table diag\\n')
    raise SystemExit(0)

if args == ['config', 'current'] and os.environ.get('MCPCLI_HOME') == 'relative-secret-home':
    if mode == 'invalid-home-stderr':
        sys.stderr.write('leaked\\n')
    body = {{'error': {{'code': 'wrong'}}}} if mode == 'invalid-home-body' else expected_err
    emit(body, crlf=(mode == 'invalid-home-crlf'))
    raise SystemExit(0 if mode == 'invalid-home-exit' else 2)

if args == ['mcp', '--transport', 'stdio'] and os.environ.get('MCPCLI_HOME') == 'relative-secret-home':
    if mode == 'mcp-invalid-home-stdout':
        sys.stdout.write('polluted\\n')
    body = {{'error': {{'code': 'wrong'}}}} if mode == 'mcp-invalid-home-body' else expected_err
    emit(body, stream=sys.stderr.buffer, crlf=(mode == 'mcp-invalid-home-crlf'))
    raise SystemExit(0 if mode == 'mcp-invalid-home-exit' else 2)

if args and args[0] == 'config':
    home = pathlib.Path(os.environ['MCPCLI_HOME']) / '.eventstore'
    home.mkdir(parents=True, exist_ok=True)
    store = home / 'mcpcli.json'
    state = json.loads(store.read_text()) if store.exists() else {{'version': 2, 'profiles': {{}}}}
    if mode == 'config-stderr':
        sys.stderr.write('config diag\\n')
    if args[1:3] == ['profile', 'add']:
        if args[4::2] != ['--gateway', '--issuer', '--audience', '--token-source', '--token-input'] or args[11:] != ['loopback-token', '--token-input', 'stdin'] or sys.stdin.isatty():
            raise SystemExit(2)
        token = sys.stdin.buffer.read().removesuffix(b'\\n').decode('ascii')
        state['profiles'][args[3]] = {{'gateway': args[5], 'issuer': args[7], 'audience': args[9],
                                      'tokenSource': args[11], 'token': token}}
        if mode == 'config-wrong-persisted-issuer':
            state['profiles'][args[3]]['issuer'] = 'https://other.invalid'
        store.write_text(json.dumps(state))
        doc = {{'name': args[3], 'activeProfile': state.get('activeProfile')}}
        if mode == 'config-token-leak':
            doc['leaked'] = token
        if mode == 'config-escaped-token-leak':
            sys.stdout.buffer.write(escaped_bearer(token))
        else:
            emit(doc, crlf=(mode == 'config-crlf'))
    elif args[1:3] == ['profile', 'rotate-token']:
        if args[4:] != ['--token-input', 'stdin'] or sys.stdin.isatty():
            raise SystemExit(2)
        token = sys.stdin.buffer.read().decode('ascii')
        if mode != 'config-rotate-not-persisted':
            state['profiles'][args[3]]['token'] = token
            if mode == 'config-rotate-drops-tenant':
                state['profiles'][args[3]].pop('tenant')
            if mode == 'config-rotate-drops-issuer':
                state['profiles'][args[3]].pop('issuer')
            store.write_text(json.dumps(state))
        doc = {{'name': args[3], 'activeProfile': state.get('activeProfile')}}
        if mode == 'config-rotated-token-leak':
            doc['leaked'] = token
        emit(doc)
    elif args[1:3] == ['use', '--clear']:
        state.pop('activeProfile', None)
        store.write_text(json.dumps(state))
        emit({{'activeProfile': None}})
    elif args[1] == 'use':
        state['activeProfile'] = args[2]
        if mode != 'config-not-persisted':
            store.write_text(json.dumps(state))
        emit({{'activeProfile': args[2]}})
    elif args[1:4] == ['set', 'staged', 'tenant']:
        state['profiles']['staged']['tenant'] = args[4]
        store.write_text(json.dumps(state))
        emit({{'profile': 'staged', 'field': 'tenant'}})
    elif args[1] == 'current':
        sources = {{k: 'default' for k in ('format', 'allowTenantOverride', 'readOnly', 'strict', 'output', 'allowedExtensions')}}
        sources.update(profile='activeProfile', gateway='profile', issuer='profile', audience='profile',
                       tokenSource='profile', token='profile', tenant='profile')
        if mode == 'config-current-wrong-tenant-source':
            sources['tenant'] = 'default'
        profile = state['profiles']['staged']
        emit({{'profile': 'staged', 'gateway': profile['gateway'] + '/', 'issuer': profile['issuer'],
              'audience': 'wrong' if mode == 'config-current-wrong-audience' else profile['audience'],
              'tokenSource': profile['tokenSource'], 'token': 'rota***', 'tenant': profile['tenant'],
              'allowTenantOverride': False, 'allowedExtensions': [], 'format': 'json',
              'output': None, 'readOnly': False, 'strict': False, 'sources': sources}})
    elif args[1:3] == ['profile', 'remove']:
        state['profiles'].pop(args[3], None)
        store.write_text(json.dumps(state))
        emit({{'name': args[3], 'activeProfile': state.get('activeProfile')}})
    raise SystemExit(0)

if args == ['mcp', '--transport', 'stdio']:
    if mode in ('clean-mcp-stderr', 'credential-mcp-stderr'):
        os.write(2, b'clean diagnostic\\r\\nnon-UTF-8 \\xff\\n')
        if mode == 'credential-mcp-stderr':
            os.write(2, b'known ' + {MCP_DIAGNOSTIC_CREDENTIAL.encode()!r} + b'; Bearer synthetic-bearer-diagnostic\\n')
    if mode == 'post-smoke-mutation':
        target_pkg = staging / f'Hexalith.McpCli.{{version}}.nupkg'
        target_pkg.write_bytes(target_pkg.read_bytes() + b'tampered')
    for line in sys.stdin:
        req = json.loads(line)
        if 'id' not in req:
            continue
        method = req['method']
        if method == 'initialize':
            res = {{'protocolVersion': '2024-11-05' if mode == 'mcp-wrong-version' else '2025-06-18'}}
        elif method == 'tools/list':
            names = ['list_modules', 'list_operations', 'describe_operation', 'send_command', 'run_query']
            if mode == 'mcp-wrong-tools':
                names[-1] = 'other_tool'
            res = {{'tools': [{{'name': n}} for n in names]}}
        else:
            pname = req['params']['name']
            pargs = req['params']['arguments']
            err = False
            if connected:
                doc = project(pname, pargs)
                err = 'error' in doc
            elif pname == 'list_modules':
                doc = {{'modules': []}} if mode == 'mcp-wrong-modules' else modules
            elif pname == 'list_operations':
                doc = ops
            elif pargs['operation'] == '__missing__':
                doc = {{'error': {{'code': 'unknown_operation'}}}}
                err = mode != 'mcp-missing-not-error'
            else:
                doc = desc
            res = {{'isError': err, 'structuredContent': doc, 'content': [{{'type': 'text', 'text': json.dumps(doc)}}]}}
        reply = json.dumps({{'jsonrpc': '2.0', 'id': req['id'], 'result': res}})
        if connected and mode == 'connected-mcp-stderr-only' and method == 'tools/call':
            escaped = chr(92) + 'u0073' + token[1:]
            nested = json.dumps({{'message': json.dumps('nested diagnostic ' + escaped)}})
            os.write(2, (nested + chr(10)).encode())
        if connected and mode == 'connected-escaped-mcp-leak' and method == 'tools/call':
            escaped = chr(92) + 'u%04x' % ord(token[0]) + token[1:]
            os.write(2, (json.dumps({{'leaked': 'LEAK_SENTINEL'}}).replace('LEAK_SENTINEL', escaped) + chr(10)).encode())
            reply = reply[:-2] + ', "leaked": "' + escaped + '"}}}}'
        print(reply, flush=True)
    raise SystemExit(3 if mode == 'mcp-unclean-exit' else 0)
raise SystemExit(1)
''', encoding='utf-8')
        fake_tool.chmod(0o700)
        fake_dotnet_py = case_root / 'fake_dotnet.py'
        fake_dotnet_py.write_text(f'''#!{sys.executable}
import os, pathlib, shutil, sys
args = sys.argv[1:]
if args[:3] == ['tool', 'install', 'Hexalith.McpCli']:
    if {mode!r} == 'credential-environment':
        if 'GH_TOKEN' in os.environ or 'AZURE_CLIENT_SECRET' in os.environ or os.environ.get('SMOKE_OFFLINE_CONTEXT') != 'kept':
            sys.exit(5)
    if {mode!r} == 'install-failure':
        print('Install refused.', file=sys.stderr)
        raise SystemExit(4)
    tool_dir = pathlib.Path(args[args.index('--tool-path') + 1])
    tool_dir.mkdir(parents=True, exist_ok=True)
    dest = tool_dir / 'hexalith'
    shutil.copyfile({str(fake_tool)!r}, dest)
    dest.chmod(0o700)
    raise SystemExit(0)
raise SystemExit(1)
''', encoding='utf-8')
        fake_dotnet_py.chmod(0o700)
        fake_dotnet = bin_dir / 'dotnet'
        shutil.copyfile(fake_dotnet_py, fake_dotnet)
        fake_dotnet.chmod(0o700)
        output = case_root / 'smoke-out'
        return staging, prepared_path, output, str(bin_dir) + os.pathsep + os.environ.get('PATH', '')

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_smoke_succeeds_and_derives_checks_dynamically(self):
        staging, prepared_path, output, path_env = self._smoke_fixture('passed')
        with patch.dict(os.environ, {'PATH': path_env}):
            self.smoke.smoke(staging, prepared_path, output)
        receipt = json.loads((output / 'smoke.json').read_text(encoding='utf-8'))
        self.assertEqual(receipt['schema'], 'mcpcli-paired-smoke/v1')
        self.assertEqual(receipt['status'], 'passed')
        self.assertEqual(hashlib.sha256(prepared_path.read_bytes()).hexdigest(), receipt['preparation_sha256'])
        self.assertEqual(
            set(receipt['checks']),
            {'version', 'offline-discovery', 'output-file', 'table', 'errors', 'config', 'mcp-protocol', 'json-lf'},
        )
        self.assertEqual(len(receipt['checks']), len(set(receipt['checks'])))
        self.assertEqual(set(receipt['discovery']), {
            'modules.json', 'operations-alpha.json', 'describe-alpha.one.json', 'mcp-tools.json',
            'mcp-modules.json', 'mcp-operations-alpha.json', 'mcp-describe-alpha.one.json',
        })
        connected = output / 'connected'
        self.assertEqual(json.loads((connected / 'modules.json').read_bytes())['modules'][0]['name'],
                         'gateway-domain-paired-smoke')
        self.assertTrue((connected / 'mcp-modules.json').is_file())
        for name, token in (('config-add', 'staged-private-token'), ('config-rotate-token', 'rotated-private-token')):
            command_path = output / (name + '.command.json')
            command = json.loads(command_path.read_text(encoding='utf-8'))
            self.assertEqual(command['argv'][-2:], ['--token-input', 'stdin'])
            self.assertEqual(set(command), {'argv', 'exit_code'})
            for suffix in ('.command.json', '.stdout.txt', '.stderr.txt'):
                self.assertNotIn(token.encode('ascii'), (output / (name + suffix)).read_bytes())
        with patch.dict(os.environ, {'PATH': path_env}):
            with self.assertRaisesRegex(ValueError, 'already exists'):
                self.smoke.smoke(staging, prepared_path, output)

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_smoke_refuses_preparation_byte_drift_before_install_or_receipt_seal(self):
        staging, prepared_path, output, path_env = self._smoke_fixture('passed')
        original = prepared_path.read_bytes()
        expected = hashlib.sha256(original).hexdigest()

        def reformat_receipt():
            prepared_path.write_bytes(original + b' ')

        reformat_receipt()
        with patch.object(self.smoke, 'execute_command') as execute:
            with self.assertRaisesRegex(ValueError, 'The immutable preparation receipt changed'):
                self.smoke.smoke(staging, prepared_path, output, expected_sha256=expected)
            execute.assert_not_called()
        self.assertFalse(output.exists())
        prepared_path.write_bytes(original)
        digest = self.smoke.digest

        def reformat_after_capture_hash(path):
            capture_hash = digest(path)
            self.assertEqual(output / 'discovery', path.parent)
            reformat_receipt()
            return capture_hash

        with patch.dict(os.environ, {'PATH': path_env}), \
                patch.object(self.smoke, 'digest', side_effect=reformat_after_capture_hash):
            with self.assertRaisesRegex(ValueError, 'The immutable preparation receipt changed during installation smoke'):
                self.smoke.smoke(staging, prepared_path, output, expected_sha256=expected)
        self.assertTrue((output / 'mcp.stdout.jsonl').is_file())
        self.assertFalse((output / 'smoke.json').exists())

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_smoke_refuses_mcp_protocol_and_fixed_tool_list_mismatches(self):
        for mode, message in (
            ('mcp-wrong-version', 'MCP initialization version mismatch.'),
            ('mcp-wrong-tools', 'MCP tool discovery differs from the fixed surface.'),
        ):
            staging, prepared_path, output, path_env = self._smoke_fixture(mode)
            with self.subTest(mode=mode), patch.dict(os.environ, {'PATH': path_env}):
                with self.assertRaises(ValueError) as refused:
                    self.smoke.smoke(staging, prepared_path, output)
                self.assertEqual(str(refused.exception), message)
                self.assertFalse((output / 'smoke.json').exists())

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_smoke_filters_ambient_credentials_from_offline_children(self):
        staging, prepared_path, output, path_env = self._smoke_fixture('credential-environment')
        with patch.dict(os.environ, {'PATH': path_env, 'GH_TOKEN': 'synthetic-gh-credential',
                                     'AZURE_CLIENT_SECRET': 'synthetic-azure-credential', 'SMOKE_OFFLINE_CONTEXT': 'kept'}):
            self.smoke.smoke(staging, prepared_path, output)
        self.assertTrue((output / 'smoke.json').is_file())

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_smoke_redacts_mcp_stderr_and_preserves_clean_diagnostic_bytes(self):
        clean = b'clean diagnostic\r\nnon-UTF-8 \xff\n'
        for mode, expected in (
            ('clean-mcp-stderr', clean),
            ('credential-mcp-stderr', clean + b'known [REDACTED]; Bearer [REDACTED]\n'),
        ):
            staging, prepared_path, output, path_env = self._smoke_fixture(mode)
            with self.subTest(mode=mode), patch.dict(
                os.environ, {'PATH': path_env, 'SMOKE_AMBIENT_TOKEN': MCP_DIAGNOSTIC_CREDENTIAL},
            ):
                self.smoke.smoke(staging, prepared_path, output)
                self.assertEqual((output / 'mcp.stderr.txt').read_bytes(), expected)
                self.assertTrue((output / 'smoke.json').is_file())

    def test_smoke_and_main_refuse_short_ambient_credentials_without_redacting_error(self):
        staging, prepared_path, output, path_env = self._smoke_fixture('passed')
        with patch.dict(os.environ, {'PATH': path_env, 'SMOKE_AMBIENT_TOKEN': 'eight'}):
            with self.assertRaises(ShortEvidenceCredentialError):
                self.smoke.smoke(staging, prepared_path, output)
        self.assertFalse(output.exists())
        self.assertFalse((output / 'mcp.stderr.txt').exists())
        self.assertFalse((output / 'smoke.json').exists())

        expected_stderr = (
            'Paired tool smoke failed: '
            'Structured evidence requires known environment credentials of at least eight characters.\n'
        )
        for short_value in ('abc1234', 'eight'):
            case_out = self.root / f'short-main-{short_value}'
            argv = [
                'smoke-paired-tool.py', '--staging', str(staging),
                '--prepared', str(prepared_path), '--output', str(case_out),
            ]
            with self.subTest(short_value=short_value), patch.object(sys, 'argv', argv), \
                    patch.dict(os.environ, {'PATH': path_env, 'SMOKE_AMBIENT_TOKEN': short_value}), \
                    contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.smoke.main(), 1)
            self.assertEqual(err.getvalue(), expected_stderr)
            self.assertEqual(out.getvalue(), '')
            self.assertNotIn('[REDACTED]', err.getvalue())
            if short_value == 'abc1234':
                self.assertNotIn(short_value, err.getvalue())
            self.assertFalse(case_out.exists())

        if os.name != 'nt':
            tool, mcp_out, captures, modules = self.mcp_fixture('passed')
            with patch.dict(os.environ, {'SMOKE_AMBIENT_TOKEN': 'eight'}), \
                    patch.object(self.smoke.subprocess, 'Popen', wraps=self.smoke.subprocess.Popen) as popen:
                with self.assertRaises(ShortEvidenceCredentialError):
                    self.smoke.mcp_smoke(tool, os.environ.copy(), self.root, mcp_out, captures, modules)
                popen.assert_not_called()
            self.assertFalse((mcp_out / 'mcp.stdout.jsonl').exists())
            self.assertFalse((mcp_out / 'mcp.stderr.txt').exists())

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_connected_mcp_redacts_escaped_credentials_before_retaining_either_channel(self):
        staging, prepared_path, output, path_env = self._smoke_fixture('connected-escaped-mcp-leak')
        with patch.dict(os.environ, {'PATH': path_env}), \
                patch.object(self.smoke.secrets, 'token_urlsafe', return_value=CONNECTED_CREDENTIAL):
            with self.assertRaisesRegex(ValueError, 'MCP output exposed a token'):
                self.smoke.smoke(staging, prepared_path, output)
        connected = output / 'connected'
        escaped = (chr(92) + 'u%04x' % ord(CONNECTED_CREDENTIAL[0]) + CONNECTED_CREDENTIAL[1:]).encode()
        for name in ('mcp.stdout.jsonl', 'mcp.stderr.txt'):
            channel = (connected / name).read_bytes()
            self.assertIn(b'[REDACTED]', channel)
            self.assertNotIn(escaped, channel)
            self.assertNotIn(CONNECTED_CREDENTIAL.encode(), channel)
        self.assertFalse((connected / 'mcp-modules.json').exists())
        self.assertFalse((output / 'smoke.json').exists())

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_connected_stderr_only_credential_leaks_refuse_receipt_with_redacted_captures(self):
        for head, message, stdout, stderr in (
            ('cli', 'Connected discovery exposed a token', 'connected-modules.stdout.txt', 'connected-modules.stderr.txt'),
            ('mcp', 'MCP output exposed a token', 'connected/mcp.stdout.jsonl', 'connected/mcp.stderr.txt'),
        ):
            with self.subTest(head=head):
                staging, prepared_path, output, path_env = self._smoke_fixture(f'connected-{head}-stderr-only')
                with patch.dict(os.environ, {'PATH': path_env}), \
                        patch.object(self.smoke.secrets, 'token_urlsafe', return_value=CONNECTED_CREDENTIAL):
                    with self.assertRaisesRegex(ValueError, message):
                        self.smoke.smoke(staging, prepared_path, output)
                escaped = (chr(92) + 'u0073' + CONNECTED_CREDENTIAL[1:]).encode()
                capture = (output / stderr).read_bytes()
                self.assertEqual(b'[REDACTED]', capture)
                self.assertNotIn(escaped, capture)
                self.assertNotIn(CONNECTED_CREDENTIAL.encode(), capture)
                replies = [json.loads(line) for line in (output / stdout).read_bytes().splitlines()]
                projected = (replies[0] if head == 'cli' else replies[2]['result']['structuredContent'])
                self.assertEqual('gateway-domain-paired-smoke', projected['modules'][0]['name'])
                self.assertNotIn(b'[REDACTED]', (output / stdout).read_bytes())
                self.assertFalse((output / 'smoke.json').exists())

    @unittest.skipIf(os.name == 'nt', 'Fake tool executables use POSIX shebangs.')
    def test_smoke_refuses_every_contract_violation_without_writing_receipt(self):
        cases = [
            ('unbound-preparation', 'Preparation receipt does not bind these package bytes and source'),
            ('install-failure', 'install returned 4'),
            ('bad-version', 'version/channel mismatch'),
            ('version-stderr', 'version/channel mismatch'),
            ('discovery-stderr', 'wrote unexpected diagnostics'),
            ('operations-stderr', 'wrote unexpected diagnostics'),
            ('describe-stderr', 'wrote unexpected diagnostics'),
            ('discovery-crlf', 'LF internally'),
            ('discovery-bom', 'LF internally'),
            ('discovery-no-lf', 'LF internally'),
            ('discovery-extra-lf', 'exactly one LF'),
            ('discovery-duplicate-key', 'duplicate key'),
            ('empty-modules', 'catalog is empty'),
            ('empty-operations', 'has no operations'),
            ('output-file-stdout', 'Output-file bytes/channels'),
            ('output-file-stderr', 'Output-file bytes/channels'),
            ('output-file-missing', 'Output-file bytes/channels'),
            ('output-file-mismatch', 'Output-file bytes/channels'),
            ('table-header-mismatch', 'Table output/channel mismatch'),
            ('table-header-only', 'Table output/channel mismatch'),
            ('table-wrong-count', 'Table output/channel mismatch'),
            ('table-stderr', 'Table output/channel mismatch'),
            ('invalid-home-exit', 'invalid-home returned 0'),
            ('invalid-home-stderr', 'Invalid home did not fail safely'),
            ('invalid-home-body', 'Invalid home did not fail safely'),
            ('invalid-home-crlf', 'LF internally'),
            ('mcp-invalid-home-exit', 'mcp-invalid-home returned 0'),
            ('mcp-invalid-home-stdout', 'polluted the protocol channel'),
            ('mcp-invalid-home-body', 'polluted the protocol channel'),
            ('mcp-invalid-home-crlf', 'LF internally'),
            ('config-token-leak', 'Config output exposed a token'),
            ('config-escaped-token-leak', 'Config output exposed a token'),
            ('config-stderr', 'Config output exposed a token'),
            ('config-crlf', 'LF internally'),
            ('config-wrong-persisted-issuer', 'config-add did not persist the expected isolated profile state'),
            ('config-current-wrong-audience', 'config-current output document differs from the command contract'),
            ('config-not-persisted', 'config-use did not persist the expected isolated profile state'),
            ('config-rotate-not-persisted', 'config-rotate-token did not persist the expected isolated profile state'),
            ('config-rotate-drops-tenant', 'config-rotate-token did not persist the expected isolated profile state'),
            ('config-rotate-drops-issuer', 'config-rotate-token did not persist the expected isolated profile state'),
            ('config-rotated-token-leak', 'Config output exposed a token'),
            ('config-current-wrong-tenant-source', 'config-current output document differs from the command contract'),
            ('mcp-wrong-modules', 'MCP/CLI module discovery differs'),
            ('mcp-missing-not-error', r'MCP error document/channel mismatch\.'),
            ('mcp-unclean-exit', r'MCP did not exit cleanly after stdin closed\.'),
            ('post-smoke-mutation', 'Staged bytes changed'),
            ('connected-no-auth', 'connected-modules returned'),
            ('connected-offline-result', 'Connected discovery differs from the private v3 fixture'),
            ('connected-channel-leaks', 'Connected discovery exposed a token'),
            ('connected-cli-unbalanced', 'exactly one authenticated metadata request'),
            ('connected-mcp-unbalanced', 'exactly one authenticated metadata request'),
            ('connected-extra-method-post', 'exactly one authenticated metadata request'),
            ('connected-extra-method-head', 'exactly one authenticated metadata request'),
            ('connected-extra-method-put', 'exactly one authenticated metadata request'),
        ]
        for mode, pattern in cases:
            staging, prepared_path, output, path_env = self._smoke_fixture(mode)
            with self.subTest(mode=mode):
                with patch.dict(os.environ, {'PATH': path_env}):
                    with self.assertRaisesRegex(ValueError, pattern):
                        self.smoke.smoke(staging, prepared_path, output)
                self.assertFalse((output / 'smoke.json').exists())
                if mode in ('config-token-leak', 'config-escaped-token-leak', 'config-rotated-token-leak'):
                    command = 'config-rotate-token' if mode == 'config-rotated-token-leak' else 'config-add'
                    capture = (output / (command + '.stdout.txt')).read_bytes()
                    self.assertIn(b'[REDACTED]', capture)
                    self.assertNotIn(b'staged-private-token', capture)
                    self.assertNotIn(b'rotated-private-token', capture)
                if mode == 'connected-channel-leaks':
                    self.assertEqual((output / 'connected-modules.stderr.txt').read_bytes(), b'[REDACTED]')
                    self.assertEqual(json.loads((output / 'connected-modules.stdout.txt').read_bytes()), {'leaked': '[REDACTED]'})
                if mode == 'unbound-preparation':
                    self.assertFalse(output.exists())
                if mode == 'install-failure':
                    self.assertEqual((output / 'install.stdout.txt').read_bytes(), b'')
                    self.assertEqual((output / 'install.stderr.txt').read_bytes(), b'Install refused.\n')
                    self.assertFalse((output / 'version.command.json').exists())


if __name__ == '__main__':
    unittest.main()
