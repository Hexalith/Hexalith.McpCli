#!/usr/bin/env python3
"""Execute each approved Command once and each Query through both heads on a private live topology."""
from __future__ import annotations

import argparse
import copy
from decimal import Decimal
from ipaddress import ip_address
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse, urlsplit

from live_plans import ROOT, preflight, require_phases, resolve, selection_binding, typed, validate_call
from evidence_redaction import ShortEvidenceCredentialError, known_credentials, require_evidence_credentials, sanitized, sanitized_values
from run_loopback import HeadProcess, _assert_result, _call_args, _pointer, _steps
from validate import VectorError, _encode_json, _load_json


def _retained_json(value, *, indent=None, sort_keys=False) -> str:
    credentials = known_credentials()

    def redact_numbers(item):
        if isinstance(item, dict):
            return {key: redact_numbers(child) for key, child in item.items()}
        if isinstance(item, list):
            return [redact_numbers(child) for child in item]
        # A known credential can be echoed as a JSON number rather than a string.
        return '<redacted>' if type(item) in (int, float, Decimal) and str(item) in credentials else item

    return _encode_json(sanitized_values(redact_numbers(value), marker='<redacted>'), indent=indent, sort_keys=sort_keys)


def _retained_observation(document):
    error = document.get('error') if isinstance(document, dict) else None
    if isinstance(error, dict) and error.get('code') == 'gateway_error' and 'detail' in error:
        # An upstream problem detail is opaque free text, not a trusted diagnostic format.
        return {**document, 'error': {**error, 'detail': '<redacted>'}}
    return document


def _require_retained_proof(report):
    proof = {key: report[key] for key in ('operation', 'binding', 'result')}
    proof['phases'] = [{**{key: phase[key] for key in ('phase', 'operation', 'kind', 'head', 'result')},
                       'attempts': [{key: value for key, value in attempt.items() if key in ('result', 'exitCode')}
                                    for attempt in phase['attempts']]} for phase in report['phases']]
    if sanitized_values(proof, marker='<redacted>') != proof:
        raise VectorError('Credential redaction would change required semantic receipt fields.')


def observe(head: HeadProcess, call: dict, url: str | None, action: dict, values: dict, plan: dict,
            record: dict, *, transport='cli', clock=time.monotonic, pause=time.sleep, checkpoint=lambda: None) -> dict:
    """Submit writes once. Only reads may converge, within an independent hard deadline."""
    if transport not in ('cli', 'mcp') or (transport == 'mcp' and call['kind'] != 'query'):
        raise VectorError('Live MCP execution is restricted to Query reads.')
    deadline = clock() + float(plan['deadlineSeconds'])
    last_failure = None
    assertion_paths = json.dumps([assertion['path'] for assertion in call['assertions']])
    location = f"{record['phase']} {call['operation']}"
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            raise VectorError(f"{record['phase']} {call['operation']}: read deadline: {last_failure}; declared assertion paths: {assertion_paths}")
        original_timeout = head.timeout
        head.timeout = min(original_timeout, remaining)
        attempt = {'result': 'running'}
        record['attempts'].append(attempt)
        checkpoint()
        document = None
        invalid_contract = False
        try:
            arguments, tool, mcp_arguments = _call_args(call)
            try:
                if transport == 'cli':
                    code, document = head.cli(arguments, url, call['envelope']['tenant'], call['envelope'].get('actor'))
                else:
                    is_error, document = head.mcp(tool, mcp_arguments, url, call['envelope']['tenant'], call['envelope'].get('actor'))
                    code = 2 if is_error else 0
            except VectorError:
                # The shared adapter can include opaque Python representations of invalid responses.
                raise VectorError(f'{location}: {transport.upper()} adapter did not return a valid response.') from None
            except subprocess.TimeoutExpired as error:
                raise subprocess.TimeoutExpired(f'{transport.upper()} adapter', error.timeout) from None
            if transport == 'mcp' and is_error != ('error' in document):
                invalid_contract = True
                raise VectorError(f'{location}: MCP isError disagrees with its document.')
            retained = _retained_observation(document)
            attempt.update(exitCode=code, document=retained)
            checkpoint()
            if code != 0 or 'error' in document:
                raise VectorError(f'{location}: {transport.upper()} exit {code}: {_retained_json(retained)}')
            if document.get('operation') != call['operation'] or document.get('tenant') != call['envelope']['tenant']:
                invalid_contract = True
                raise VectorError(f"{record['phase']} {call['operation']}: /operation or /tenant does not match the submitted call")
            if call['kind'] == 'query' and 'document' not in document:
                invalid_contract = True
                raise VectorError(f"{record['phase']} {call['operation']}: /document is missing")
            captured = values.copy()
            for capture in action.get('captures', []):
                present, value = _pointer(document, capture['path'])
                if not present:
                    raise VectorError(f"{record['phase']} {call['operation']}: capture missing at {capture['path']}")
                try:
                    captured[capture['name']] = typed(value, capture['type'])
                except ValueError as error:
                    raise type(error)(f"{location}: invalid {capture['type']} capture at {capture['path']}") from None
            assertions = copy.deepcopy(call['assertions'])
            for binding in action.get('assertionBindings', []):
                assertions[binding['index']]['value'] = captured[binding['capture']]
            for assertion in assertions:
                try:
                    _assert_result(document, assertion, location)
                except VectorError:
                    # Preserve the assertion and result without echoing unsanitized reprs of actual and expected values.
                    raise VectorError(f"{location}: assertion {assertion['operator']} at {assertion['path'] or '/'} "
                                      f"failed; result {_retained_json(document, sort_keys=True)}") from None
            if call['kind'] == 'command':
                from run_loopback import ULID
                if document.get('status') != 'accepted':
                    raise VectorError(f"{record['phase']} {call['operation']}: /status is not accepted")
                if document.get('aggregateId') != call['expectedGateway']['body']['aggregateId']:
                    raise VectorError(f"{record['phase']} {call['operation']}: /aggregateId differs from approved Gateway identity")
                if not ULID.fullmatch(document.get('messageId', '')) or not ULID.fullmatch(document.get('correlationId', '')):
                    raise VectorError(f"{record['phase']} {call['operation']}: invalid accepted identifiers")
                expected = call['envelope'].get('correlationId', document['messageId'])
                if document['correlationId'] != expected:
                    raise VectorError(f"{record['phase']} {call['operation']}: /correlationId differs from submitted/default identity")
            if clock() >= deadline:
                record['result'] = 'failed'
                raise VectorError(f"{record['phase']} {call['operation']}: response arrived after the observation deadline")
            values.update(captured)
            attempt['result'] = 'passed'
            record['result'] = 'passed'
            checkpoint()
            return document
        except (VectorError, subprocess.TimeoutExpired) as error:
            attempt['result'] = 'failed'
            if not isinstance(error, subprocess.TimeoutExpired) or last_failure is None:
                last_failure = str(error)
            else:
                record['lastTimeout'] = str(error)
            record['lastFailure'] = last_failure
            checkpoint()
            if call['kind'] == 'command' or invalid_contract or (document is None and isinstance(error, VectorError)):
                record['result'] = 'failed'
                checkpoint()
                raise
            # Authentication and Core refusals do not represent projection convergence.
            if document is not None and 'error' in document \
                    and (document['error'].get('code') != 'gateway_error'
                         or document['error'].get('status') in (400, 401, 403)):
                raise
            remaining = deadline - clock()
            if remaining <= 0:
                raise VectorError(f"{record['phase']} {call['operation']}: read deadline: {last_failure}; declared assertion paths: {assertion_paths}") from error
            pause(min(float(plan['pollSeconds']), remaining))
        finally:
            head.timeout = original_timeout


def execute(selection: dict, host: Path, url: str, token: str, report: dict, *, issuer: str, audience: str, checkpoint=lambda: None) -> None:
    vector = _load_json(selection['vector'])
    steps = dict(_steps(vector))
    values = {}
    message_ids = set()
    with tempfile.TemporaryDirectory(prefix='mcpcli-live-home-') as home:
        head = HeadProcess(host, home, 30)
        # Bind gateway, issuer, audience, tokenSource=bearer-env, and allowedExtensions atomically in the v2 profile,
        # while keeping the live bearer credential in the private inherited environment (never on disk or CLI args).
        head.env['EVENTSTORE_TOKEN'] = token
        head.allow_extensions(
            {key for step in steps.values() for key in step['envelope'].get('extensions', {})},
            gateway=url,
            issuer=issuer,
            audience=audience,
            token_source='bearer-env',
        )
        for index, action in enumerate(selection['plan']['actions']):
            phase = action.get('step', action.get('label'))
            call = steps[action['step']] if 'step' in action else action['query']
            call = resolve(call, action.get('bindings', []), values)
            record = {'head': 'cli', 'phase': phase, 'operation': call['operation'], 'kind': call['kind'],
                      'resolvedCall': {key: call[key] for key in ('operation', 'kind', 'payload', 'envelope')},
                      'result': 'running', 'attempts': []}
            report['phases'].append(record)
            checkpoint()
            active_record = record
            # Validate every resolved dynamic call again before it can reach the live Gateway.
            try:
                try:
                    validate_call(head, call)
                except Exception as error:
                    # Core adapter failures can embed raw child findings in Python repr form.
                    raise VectorError(f'{phase} {call["operation"]}: resolved Core compatibility failed '
                                      f'({type(error).__name__}).') from None
                document = observe(head, call, None, action, values, selection['plan'], record, checkpoint=checkpoint)
                if call['kind'] == 'query':
                    # Reuse the resolved call and already captured values; reads add no write submission.
                    mcp_record = {'head': 'mcp', 'phase': phase, 'operation': call['operation'], 'kind': 'query',
                                  'resolvedCall': record['resolvedCall'], 'result': 'running', 'attempts': []}
                    report['phases'].append(mcp_record)
                    checkpoint()
                    active_record = mcp_record
                    observe(head, call, None, action, values.copy(), selection['plan'], mcp_record,
                            transport='mcp', checkpoint=checkpoint)
                if call['kind'] == 'command':
                    if document['messageId'] in message_ids:
                        raise VectorError(f'{phase} {call["operation"]}: /messageId was reused across Command phases')
                    message_ids.add(document['messageId'])
            except Exception as error:
                active_record.update(result='failed', error=f'{type(error).__name__}: {error}')
                checkpoint()
                raise
            report['captures'] = values.copy()
            checkpoint()
    report['captures'] = values


def _fixture_issuer(value: str) -> str:
    def parse():
        if (not value or any(char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 for char in value)
                or any(delimiter in value for delimiter in ('?', '#', chr(92)))):
            return None
        try:
            parsed = urlsplit(value)
            if not parsed.hostname or '@' in parsed.netloc:
                return None
            port = parsed.port
            if parsed.scheme == 'https':
                return value
            if parsed.scheme == 'http':
                if parsed.hostname == 'localhost':
                    address = '127.0.0.1' if port is None else f'127.0.0.1:{port}'
                    return parsed._replace(netloc=address).geturl()
                address = ip_address(parsed.hostname)
                if (getattr(address, 'ipv4_mapped', None) or address).is_loopback:
                    return value
        except ValueError:
            pass
        return None

    issuer = parse()
    if issuer is None:
        raise VectorError('The native fixture issuer must be an absolute HTTPS or loopback HTTP URL without credentials, query, or fragment.')
    return issuer


def _fixture_audience(value: str) -> str:
    if not (1 <= len(value) <= 256 and value == value.strip()
            and all(' ' <= char <= '~' for char in value)):
        raise VectorError('The native fixture audience must contain 1–256 printable ASCII characters without surrounding whitespace.')
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--operation', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--host', type=Path, default=ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll')
    args = parser.parse_args(argv)
    try:
        require_evidence_credentials()
    except ShortEvidenceCredentialError as error:
        print(sanitized(str(error)), file=sys.stderr)
        return 1
    args.output.mkdir(parents=True, exist_ok=True)
    report = {'operation': args.operation, 'result': 'pending', 'phases': []}
    receipt = args.output / 'live-result.json'
    token = os.environ.get('MCPCLI_LIVE_TOKEN', '')
    def save():
        content = _retained_json(report, indent=2)
        temporary = receipt.with_suffix('.tmp')
        temporary.write_text(content + '\n', encoding='utf-8')
        temporary.replace(receipt)
    save()
    try:
        if os.environ.get('MCPCLI_ISOLATED_TOPOLOGY') != '1':
            raise VectorError('Live execution requires the isolated topology wrapper.')
        url = os.environ.get('MCPCLI_LIVE_URL', '')
        parsed = urlparse(url)
        if parsed.scheme != 'http' or parsed.hostname not in ('localhost', '127.0.0.1', '::1') \
                or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment or not token.strip():
            raise VectorError('Private discovered loopback endpoint and short-lived identity are required.')
        if parsed.hostname == 'localhost':
            # Aspire can advertise localhost for the private proxy. The CLI
            # requires a loopback IP literal before sending a bearer over HTTP.
            port = parsed.port
            address = f'127.0.0.1:{port}' if port is not None else '127.0.0.1'
            url = parsed._replace(netloc=address).geturl()
        issuer = _fixture_issuer(os.environ.get('MCPCLI_LIVE_ISSUER', ''))
        audience = _fixture_audience(os.environ.get('MCPCLI_LIVE_AUDIENCE', ''))
        try:
            selections = preflight(args.host.resolve(), args.output / 'preflight', operation=args.operation)
        except Exception as error:
            # Do not publish opaque child stdout/stderr representations from preflight.
            raise VectorError(f'Live case preflight failed ({type(error).__name__}).') from None
        selected = [item for item in selections if item['operation'] == args.operation]
        if len(selected) != 1:
            raise VectorError('Exactly one approved Operation must be selected.')
        report['binding'] = selection_binding(selected[0])
        expected = json.loads(os.environ.get('MCPCLI_LIVE_BINDING', 'null'))
        if expected != report['binding']:
            raise VectorError('Selected live inputs differ from the parent preflight binding.')
        report['result'] = 'running'
        save()
        execute(selected[0], args.host.resolve(), url, token, report, issuer=issuer, audience=audience, checkpoint=save)
        require_phases(selected[0], report['phases'])
        report['result'] = 'passed'
        _require_retained_proof(report)
    except Exception as error:
        report.update(result='failed', error=f'{type(error).__name__}: {error}')
    finally:
        # Defensive redaction covers adapter errors as well as ordinary result documents.
        save()
    print(sanitized(f"{report['result'].upper()} {args.operation}; receipt: {receipt}", marker='<redacted>'))
    if report['result'] == 'failed':
        print(sanitized(report['error'], marker='<redacted>'))
    return 0 if report['result'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
