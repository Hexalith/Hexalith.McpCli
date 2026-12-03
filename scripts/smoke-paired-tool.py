#!/usr/bin/env python3
"""Install the staged tool privately and smoke-test both discovery modes."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from evidence_redaction import ShortEvidenceCredentialError, is_credential_variable, require_evidence_credentials, sanitized
from product_packages import check_prepared_with_digest, digest, failure_detail, packages, require_unchanged_preparation, write_new


def require(condition, message):
    if not condition:
        raise ValueError(message)


def json_document(raw):
    require(raw.endswith(b'\n') and not raw[:-1].rstrip(b' \t').endswith(b'\n')
            and b'\r' not in raw and not raw.startswith(b'\xef\xbb\xbf'),
            'JSON output must use UTF-8 with LF internally and exactly one LF at its terminator.')

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'JSON output contains a duplicate key.')
            result[key] = value
        return result

    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)


def table_cell(value):
    return value.replace('\\', '\\\\').replace('\t', '\\t').replace('\r', '\\r').replace('\n', '\\n')


def smoke(staging, prepared_path, output, *, expected_sha256=None):
    require_evidence_credentials()
    staging = Path(staging).absolute()
    prepared, preparation_hash = check_prepared_with_digest(staging, prepared_path, expected_sha256=expected_sha256)
    output = Path(output).absolute()
    require(not output.exists() and not output.is_symlink(), 'Smoke output already exists; prior evidence will not be overwritten.')
    output.mkdir(parents=True)
    captures = output / 'discovery'
    captures.mkdir()
    private = output / 'private'
    private.mkdir()
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('EVENTSTORE_', 'MCPCLI_', 'NUGET_')) and not is_credential_variable(key)}
    env.update({'MCPCLI_HOME': str(private / 'home'), 'DOTNET_CLI_HOME': str(private / 'dotnet-home'),
                'NUGET_PACKAGES': str(private / 'packages'), 'NUGET_HTTP_CACHE_PATH': str(private / 'http-cache'),
                'NUGET_PLUGINS_CACHE_PATH': str(private / 'plugin-cache'), 'DOTNET_SKIP_FIRST_TIME_EXPERIENCE': '1',
                'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1', 'DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE': 'true'})
    config = private / 'NuGet.Config'
    from xml.sax.saxutils import escape
    config.write_text('<configuration><packageSources><clear/><add key="staged" value="' + escape(str(staging), {'"': '&quot;'})
                      + '"/></packageSources><fallbackPackageFolders><clear/></fallbackPackageFolders></configuration>', encoding='utf-8')
    tools = private / 'tools'

    checks = []
    json_lf_checked = 0

    def record_check(label):
        if label not in checks:
            checks.append(label)

    def checked_json(raw):
        nonlocal json_lf_checked
        parsed = json_document(raw)
        json_lf_checked += 1
        return parsed

    def execute(name, argv, expected=0, override=None, *, stdin=None, capture_secrets=()):
        return execute_command(output, private, override or env, name, argv, expected, stdin=stdin,
                               capture_secrets=capture_secrets)

    execute('install', ['dotnet', 'tool', 'install', 'Hexalith.McpCli', '--tool-path', tools, '--version', prepared['version'],
                        '--configfile', config, '--no-cache'])
    tool = tools / ('hexalith.exe' if os.name == 'nt' else 'hexalith')
    result = execute('version', [tool, '--version'])
    require(result.stdout.decode('utf-8').strip() == prepared.get('tool_version', prepared['version']) and not result.stderr, 'Installed tool version/channel mismatch.')
    record_check('version')

    def discovery(name, *arguments):
        result = execute(name, [tool, *arguments])
        require(not result.stderr, f'{name} wrote unexpected diagnostics.')
        (captures / (name + '.json')).write_bytes(result.stdout)
        return checked_json(result.stdout)

    modules = discovery('modules', 'modules')
    require(modules.get('modules'), 'The installed tool catalog is empty.')
    operation_names = []
    for item in modules['modules']:
        operations = discovery('operations-' + item['name'], 'operations', item['name'])
        operation_names.extend(operation['name'] for operation in operations['operations'])
    require(operation_names, 'The installed tool has no operations.')
    for name in operation_names:
        discovery('describe-' + name, 'describe', name)
    record_check('offline-discovery')
    target = private / 'result.json'
    result = execute('output-file', [tool, 'modules', '--output', target])
    require(not result.stdout and not result.stderr and target.is_file()
            and target.read_bytes() == (captures / 'modules.json').read_bytes(), 'Output-file bytes/channels differ from discovery.')
    record_check('output-file')
    result = execute('table', [tool, 'modules', '--format', 'table'])
    rows = ['NAME\tOPERATIONS\tDESCRIPTION']
    rows.extend(f"{table_cell(item['name'])}\t{item['operationCount']}\t{table_cell(item['description'])}"
                for item in modules['modules'])
    expected_table = (os.linesep.join(rows) + os.linesep).encode('utf-8')
    require(result.stdout == expected_table and not result.stderr, 'Table output/channel mismatch.')
    record_check('table')
    result = execute('invalid-home', [tool, 'config', 'current'], 2, {**env, 'MCPCLI_HOME': 'relative-secret-home'})
    expected_error = {'error': {'code': 'configuration_invalid', 'message': 'Invalid mcpcli profile file: MCPCLI_HOME must be an absolute directory path.'}}
    require(not result.stderr and checked_json(result.stdout) == expected_error, 'Invalid home did not fail safely on the JSON stdout channel.')
    result = execute('mcp-invalid-home', [tool, 'mcp', '--transport', 'stdio'], 2, {**env, 'MCPCLI_HOME': 'relative-secret-home'})
    require(not result.stdout and checked_json(result.stderr) == expected_error, 'MCP startup error polluted the protocol channel.')
    record_check('errors')
    config_smoke(tool, execute, private / 'home/.eventstore/mcpcli.json', checked_json=checked_json)
    record_check('config')
    mcp_smoke(tool, env, private, output, captures, modules)
    record_check('mcp-protocol')
    # The v1 receipt's checks and discovery inventory are closed. Connected captures
    # are separate, and the receipt is not written unless these checks pass too.
    connected_smoke(tool, env, private, output, execute, checked_json)
    if json_lf_checked > 0:
        record_check('json-lf')
    require(packages(staging, prepared['version']) == prepared['packages'], 'Staged bytes changed during installation smoke.')
    receipt = {'schema': 'mcpcli-paired-smoke/v1', 'status': 'passed', 'os': platform.system(),
               'source_sha': prepared['source_sha'], 'version': prepared['version'], 'packages': prepared['packages'],
               'preparation_sha256': preparation_hash,
               'discovery': {path.name: digest(path) for path in sorted(captures.iterdir())},
               'checks': list(checks)}
    require_unchanged_preparation(prepared_path, preparation_hash,
                                  'The immutable preparation receipt changed during installation smoke.')
    write_new(output / 'smoke.json', receipt)


def sanitize_capture(value, environment):
    return sanitized(value.decode('utf-8', errors='surrogateescape'), environment=environment).encode(
        'utf-8', errors='surrogateescape')


def _fixture_environment(credentials):
    return {f'FIXTURE_{index}_TOKEN': token.decode('ascii') for index, token in enumerate(credentials)}


def guard_retained_capture(value, credentials):
    # If generic sanitization missed a reversible escape, discard the whole capture.
    return b'[REDACTED]' if exposes_fixture_credential(value, credentials) else value


def redact_capture(value, credentials):
    if not credentials:
        return value
    return guard_retained_capture(sanitize_capture(value, _fixture_environment(credentials)), credentials)


# Decode fixture credential spellings before generic redaction can hide them.
# A run of backslashes also covers JSON nested inside another JSON string.
_FIXTURE_JSON_ESCAPE = re.compile(rb'(?<!\\)\\+(?:u([0-9a-fA-F]{4})|/)')


def exposes_fixture_credential(value, credentials):
    if not credentials:
        return False

    def decode(match):
        if match[1] is None:
            return b'/'
        code = int(match[1], 16)
        return bytes((code,)) if code < 128 else match[0]

    decoded = value
    for _ in range(41):  # Same nesting budget as retained evidence sanitization.
        if any(token in decoded for token in credentials):
            return True
        next_value = _FIXTURE_JSON_ESCAPE.sub(decode, decoded)
        if next_value == decoded:
            break
        decoded = next_value
    return (any(token in decoded for token in credentials)
            or sanitize_capture(value, _fixture_environment(credentials)) != sanitize_capture(value, {}))


class ConnectedFixtureServer(ThreadingHTTPServer):
    # Bound accepted sockets without letting a peer stop the serving loop.
    request_timeout = 2

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(self.request_timeout)
        return connection, address


def require_metadata_requests(requests, before, discovery):
    if discovery:
        require(requests[before:] == (True,), 'Connected discovery did not make exactly one authenticated metadata request.')
    else:
        require(not requests[before:], 'Connected MCP setup unexpectedly requested metadata.')


def connected_smoke(tool, env, private, output, execute, checked_json):
    """Serve a valid synthetic v3 row without depending on an enrolled owner package."""
    credential = secrets.token_urlsafe(24)
    capture_secrets = (credential.encode('ascii'),)
    module = 'gateway-domain-paired-smoke'
    name = module + '.lookup-route-6fba466404180b13238f3fcd1aa034d3ae6b924f88a52b00f3a0682175672b92'
    request_schema = {'type': 'object'}
    catalog = json.dumps({
        'schemaVersion': 3,
        'generation': 1,
        'rootDigest': '0123456789abcdef' * 4,
        'operations': [{
            'routeId': 'paired-smoke-lookup', 'contractVersion': 'v1', 'eligibility': 'agent-eligible',
            # EventStore RouteCatalogCodec.ComputeOperationContractDigest for this public row.
            'digest': 'e0f6f5de9a2b889d26fe84430005fb3dc73868a58d4934b394b4d754cef5f436',
            'requestSchema': request_schema, 'resultSchema': {'type': 'object'},
            'kind': 'query', 'domain': 'paired-smoke', 'messageType': 'lookup',
        }],
    }).encode('utf-8')
    requests = []
    requests_lock = threading.Lock()

    def record_request(admitted):
        with requests_lock:
            requests.append(admitted)

    def metadata_requests():
        with requests_lock:
            return tuple(requests)

    class Gateway(BaseHTTPRequestHandler):
        def __getattr__(self, name):
            # BaseHTTPRequestHandler dispatches every recognized method via do_<verb>.
            if name.startswith('do_'):
                return self.reject_method
            raise AttributeError(name)

        def reject_method(self):
            record_request(False)
            self.send_error(405)

        def do_GET(self):
            admitted = (self.path == '/api/v1/routing/catalog'
                        and self.headers.get_all('Authorization') == ['Bearer ' + credential])
            record_request(admitted)
            if not admitted:
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(catalog)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(catalog)

        def log_message(self, _format, *args):
            pass

    connected = output / 'connected'
    connected.mkdir()
    with ConnectedFixtureServer(('127.0.0.1', 0), Gateway) as gateway:
        worker = threading.Thread(target=gateway.serve_forever, daemon=True)
        worker.start()
        try:
            gateway_url = f'http://127.0.0.1:{gateway.server_port}'
            environment = {
                **env, 'EVENTSTORE_GATEWAY': gateway_url, 'EVENTSTORE_ISSUER': gateway_url + '/realms/smoke',
                'EVENTSTORE_AUDIENCE': 'release-smoke-audience', 'EVENTSTORE_TOKEN_SOURCE': 'bearer-env',
                'EVENTSTORE_TOKEN': credential,
            }
            modules_description = 'Gateway routing domain for served operations without a matched local contract.'
            operation = {'name': name, 'kind': 'read', 'description': 'Gateway-served operation without a matched local contract.',
                         'executable': False, 'nonExecutableReason': 'unknown_operation',
                         'servedEligibility': 'agent-eligible', 'contractDigestMatch': False}
            modules = {'modules': [{'name': module, 'operationCount': 1, 'description': modules_description}]}
            for label, args, expected in (
                ('modules', ['modules'], modules),
                ('operations-' + module, ['operations', module], {'module': module, 'operations': [operation]}),
                ('describe-' + name, ['describe', name], {**operation, 'schema': request_schema, 'lintFindings': []}),
            ):
                before = len(metadata_requests())
                result = execute('connected-' + label, [tool, *args], override=environment, capture_secrets=capture_secrets)
                require(not any(exposes_fixture_credential(channel, capture_secrets) for channel in (result.stdout, result.stderr)),
                        'Connected discovery exposed a token.')
                require(checked_json(result.stdout) == expected, 'Connected discovery differs from the private v3 fixture.')
                require_metadata_requests(metadata_requests(), before, discovery=True)
                (connected / (label + '.json')).write_bytes(redact_capture(result.stdout, capture_secrets))

            mcp_smoke(tool, environment, private, connected, connected, modules, capture_secrets=capture_secrets,
                      metadata_requests=metadata_requests)
            require(metadata_requests() == (True,) * 7, 'Connected CLI and MCP discovery did not make seven authenticated metadata requests.')
        finally:
            gateway.shutdown()
            worker.join(timeout=10)
            require(not worker.is_alive(), 'Connected fixture did not stop in time.')


def execute_command(output, private, env, name, argv, expected=0, *, stdin=None, capture_secrets=()):
    argv = [str(item) for item in argv]

    def retained(value):
        return redact_capture(value, capture_secrets)
    try:
        completed = subprocess.run(argv, env=env, cwd=private, input=stdin, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired as error:
        (output / (name + '.stdout.txt')).write_bytes(retained(error.stdout or b''))
        (output / (name + '.stderr.txt')).write_bytes(retained(error.stderr or b''))
        write_new(output / (name + '.command.json'), {'argv': argv, 'exit_code': None, 'outcome': 'timeout', 'timeout_seconds': 120})
        raise
    (output / (name + '.stdout.txt')).write_bytes(retained(completed.stdout))
    (output / (name + '.stderr.txt')).write_bytes(retained(completed.stderr))
    write_new(output / (name + '.command.json'), {'argv': argv, 'exit_code': completed.returncode})
    require(completed.returncode == expected, f'{name} returned {completed.returncode}; inspect its retained stdout/stderr.')
    return completed


def config_smoke(tool, execute, profile_path, checked_json=json_document):
    profile = {
        'gateway': 'http://127.0.0.1:1',
        'issuer': 'http://127.0.0.1:18080/realms/hexalith',
        'audience': 'hexalith-eventstore',
        'tokenSource': 'loopback-token',
        'token': 'staged-private-token',
    }
    configured_profile = {**profile, 'tenant': 'release-smoke'}
    rotated_profile = {**configured_profile, 'token': 'rotated-private-token'}
    tokens = (profile['token'].encode('ascii'), rotated_profile['token'].encode('ascii'))
    empty = {'version': 2, 'profiles': {}}
    saved = {'version': 2, 'profiles': {'staged': profile}}
    selected = {**saved, 'activeProfile': 'staged'}
    selected_configured = {**selected, 'profiles': {'staged': configured_profile}}
    rotated = {**saved, 'profiles': {'staged': rotated_profile}}
    selected_rotated = {**rotated, 'activeProfile': 'staged'}
    sources = {key: 'default' for key in ('format', 'allowTenantOverride', 'readOnly', 'strict', 'output', 'allowedExtensions')}
    current = {
        'profile': 'staged', 'gateway': 'http://127.0.0.1:1/', 'issuer': profile['issuer'],
        'audience': profile['audience'], 'tokenSource': profile['tokenSource'], 'token': 'rota***',
        'tenant': configured_profile['tenant'], 'allowTenantOverride': False, 'allowedExtensions': [],
        'format': 'json', 'output': None, 'readOnly': False, 'strict': False,
        'sources': {**sources, 'profile': 'activeProfile', 'gateway': 'profile', 'issuer': 'profile',
                    'audience': 'profile', 'tokenSource': 'profile', 'token': 'profile', 'tenant': 'profile'},
    }
    for name, args, stdin, document, state in [
        ('config-add', ['profile', 'add', 'staged', '--gateway', profile['gateway'],
                        '--issuer', profile['issuer'], '--audience', profile['audience'],
                        '--token-source', profile['tokenSource'], '--token-input', 'stdin'],
         tokens[0] + b'\n', {'name': 'staged', 'activeProfile': None}, saved),
        ('config-use', ['use', 'staged'], None, {'activeProfile': 'staged'}, selected),
        ('config-set-tenant', ['set', 'staged', 'tenant', configured_profile['tenant']], None,
         {'profile': 'staged', 'field': 'tenant'}, selected_configured),
        ('config-rotate-token', ['profile', 'rotate-token', 'staged', '--token-input', 'stdin'],
         tokens[1], {'name': 'staged', 'activeProfile': 'staged'}, selected_rotated),
        ('config-current', ['current'], None, current, selected_rotated),
        ('config-clear', ['use', '--clear'], None, {'activeProfile': None}, rotated),
        ('config-remove', ['profile', 'remove', 'staged'], None, {'name': 'staged', 'activeProfile': None}, empty),
    ]:
        result = execute(name, [tool, 'config', *args], stdin=stdin, capture_secrets=tokens)
        require(not result.stderr and not exposes_fixture_credential(result.stdout, tokens),
                'Config output exposed a token or wrote diagnostics.')
        require(checked_json(result.stdout) == document, f'{name} output document differs from the command contract.')
        require(json.loads(profile_path.read_text(encoding='utf-8')) == state, f'{name} did not persist the expected isolated profile state.')


def protocol_document(line):
    document = json.loads(line)
    valid = isinstance(document, dict) and document.get('jsonrpc') == '2.0'
    if valid and 'id' in document:
        identity = document['id']
        valid = (identity is None or type(identity) in (int, str)) and (('result' in document) != ('error' in document))
        valid = valid and set(document) <= {'jsonrpc', 'id', 'result', 'error'}
        if valid and 'error' in document:
            error = document['error']
            valid = (isinstance(error, dict) and type(error.get('code')) is int
                     and isinstance(error.get('message'), str) and set(error) <= {'code', 'message', 'data'})
    elif valid:
        valid = (isinstance(document.get('method'), str) and bool(document['method'])
                 and set(document) <= {'jsonrpc', 'method', 'params'}
                 and ('params' not in document or isinstance(document['params'], (dict, list))))
    require(valid, 'Non-protocol data appeared on MCP stdout.')
    return document


def request_mcp(send, messages, identity, method, parameters):
    deadline = time.monotonic() + 60
    send({'jsonrpc': '2.0', 'id': identity, 'method': method, 'params': parameters})
    while True:
        remaining = deadline - time.monotonic()
        require(remaining > 0, f'MCP request {method} exceeded its 60 second deadline.')
        line = messages.get(timeout=remaining)
        require(line is not None, 'MCP exited before responding.')
        document = protocol_document(line)
        if document.get('id') == identity:
            require('result' in document and 'error' not in document, f'MCP request {method} failed.')
            return document['result'], line


def mcp_smoke(tool, env, private, output, captures, modules, *, capture_secrets=(), metadata_requests=None):
    require_evidence_credentials()
    child = subprocess.Popen([str(tool), 'mcp', '--transport', 'stdio'], cwd=private, env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    messages = queue.Queue()
    transcript = bytearray()
    errors = bytearray()

    def read_stdout():
        for line in child.stdout:
            transcript.extend(line)
            messages.put(line)
        messages.put(None)

    def read_stderr():
        errors.extend(child.stderr.read())

    readers = [threading.Thread(target=read_stdout), threading.Thread(target=read_stderr)]
    for reader in readers:
        reader.start()

    def send(document):
        child.stdin.write((json.dumps(document, separators=(',', ':')) + '\n').encode())
        child.stdin.flush()

    def request(identity, method, parameters):
        before = len(metadata_requests()) if metadata_requests is not None else 0
        result, raw = request_mcp(send, messages, identity, method, parameters)
        require(not exposes_fixture_credential(raw, capture_secrets), 'MCP output exposed a token.')
        if metadata_requests is not None:
            require_metadata_requests(metadata_requests(), before, discovery=method == 'tools/call')
        return result, redact_capture(raw, capture_secrets)

    try:
        initialized, _ = request(1, 'initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                                'clientInfo': {'name': 'paired-stage-smoke', 'version': '1.0.0'}})
        require(initialized['protocolVersion'] == '2025-06-18', 'MCP initialization version mismatch.')
        send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        tools, raw = request(2, 'tools/list', {})
        require([tool['name'] for tool in tools['tools']] == ['list_modules', 'list_operations', 'describe_operation', 'send_command', 'run_query'], 'MCP tool discovery differs from the fixed surface.')
        (captures / 'mcp-tools.json').write_bytes(raw)
        result, raw = request(3, 'tools/call', {'name': 'list_modules', 'arguments': {}})
        require(result.get('isError') is False and result['structuredContent'] == modules
                and json.loads(result['content'][0]['text']) == modules, 'MCP/CLI module discovery differs.')
        (captures / 'mcp-modules.json').write_bytes(raw)
        identity = 4
        for item in modules['modules']:
            name = item['name']
            operations = json.loads((captures / ('operations-' + name + '.json')).read_bytes())
            result, raw = request(identity, 'tools/call', {'name': 'list_operations', 'arguments': {'module': name}})
            require(result.get('isError') is False and result['structuredContent'] == operations
                    and json.loads(result['content'][0]['text']) == operations, 'MCP/CLI operation discovery differs.')
            (captures / ('mcp-operations-' + name + '.json')).write_bytes(raw)
            identity += 1
            for operation in operations['operations']:
                name = operation['name']
                expected = json.loads((captures / ('describe-' + name + '.json')).read_bytes())
                description, raw = request(identity, 'tools/call', {'name': 'describe_operation', 'arguments': {'operation': name}})
                require(description.get('isError') is False and description['structuredContent'] == expected
                        and json.loads(description['content'][0]['text']) == expected, 'MCP/CLI operation description differs.')
                (captures / ('mcp-describe-' + name + '.json')).write_bytes(raw)
                identity += 1
        failure, _ = request(identity, 'tools/call', {'name': 'describe_operation', 'arguments': {'operation': '__missing__'}})
        require(failure.get('isError') is True and failure['structuredContent']['error']['code'] == 'unknown_operation'
                and json.loads(failure['content'][0]['text']) == failure['structuredContent'], 'MCP error document/channel mismatch.')
        child.stdin.close()
        child.wait(timeout=30)
        require(child.returncode == 0, 'MCP did not exit cleanly after stdin closed.')
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=30)
        for reader in readers:
            reader.join(timeout=30)
        for stream in (child.stdin, child.stdout, child.stderr):
            stream.close()
        (output / 'mcp.stdout.jsonl').write_bytes(redact_capture(bytes(transcript), capture_secrets))
        require_evidence_credentials()
        safe_errors = sanitized(redact_capture(bytes(errors), capture_secrets).decode('utf-8', errors='surrogateescape'))
        (output / 'mcp.stderr.txt').write_bytes(
            guard_retained_capture(safe_errors.encode('utf-8', errors='surrogateescape'), capture_secrets))
    require(not any(exposes_fixture_credential(bytes(channel), capture_secrets) for channel in (transcript, errors)),
            'MCP output exposed a token.')
    for line in transcript.splitlines():
        protocol_document(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staging', type=Path, required=True)
    parser.add_argument('--prepared', type=Path, required=True)
    parser.add_argument('--preparation-sha256', help='Require this exact SHA-256 of the prepared receipt bytes.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        smoke(args.staging, args.prepared, args.output, expected_sha256=args.preparation_sha256)
        return 0
    except ShortEvidenceCredentialError as error:
        print(f'Paired tool smoke failed: {error}', file=sys.stderr)
        return 1
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, queue.Empty) as error:
        print(f'Paired tool smoke failed: {failure_detail(error)}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
