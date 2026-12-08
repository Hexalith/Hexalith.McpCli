"""Focused checks for the process runner's request and document comparison rules."""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import sys
import tempfile
import threading
import unittest
import zipfile
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from run_loopback import (
    _assert_discovery_parity,
    _assert_document_parity,
    _assert_error_parity,
    _assert_request_parity,
    _assert_result,
    _call_args,
    _expect_fields,
    _json_equal,
    _mask,
    _mask_result,
    _verify_artifact_in_host,
)
from validate import VectorError


HERE = Path(__file__).parent


def runtime_package(artifact, host):
    asset = 'lib/net11.0/Fixture.Contracts.dll'
    with zipfile.ZipFile(artifact, 'w') as archive:
        archive.writestr(asset, b'exact selected runtime DLL bytes')
    (host.parent / Path(asset).name).write_bytes(b'exact selected runtime DLL bytes')
    return {asset: {}}


class LoopbackRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.command = json.loads((HERE / "sample-command.json").read_text(encoding="utf-8"))["invocation"]
        self.rename = json.loads((HERE / "sample-rename.json").read_text(encoding="utf-8"))["invocation"]

    def test_cursor_values_that_look_like_options_are_bound_as_values(self) -> None:
        step = json.loads((HERE / "sample-query.json").read_text(encoding="utf-8"))["invocation"]
        for cursor in ("--help", "-h", "--"):
            with self.subTest(cursor=cursor):
                step["envelope"]["cursor"] = cursor
                cli, tool, mcp = _call_args(step)
                self.assertIn(f"--cursor={cursor}", cli)
                self.assertNotIn(cursor, cli)
                self.assertEqual("run_query", tool)
                self.assertEqual(cursor, mcp["cursor"])

    def test_generated_ids_are_masked_but_supplied_correlation_and_key_remain_exact(self) -> None:
        body = {"messageId": "01J9MZHXT3RKM0VWXRXGSJDATP", "correlationId": "01J9MZHXT3RKM0VWXRXGSJDATK",
                "idempotencyKey": "01J9MZHXT3RKM0VWXRXGSJDATM"}
        self.assertEqual({"messageId": "<generated>", "correlationId": body["correlationId"],
                          "idempotencyKey": body["idempotencyKey"]}, _mask(body, self.command, "request"))
        self.assertEqual({"messageId": "<generated>", "correlationId": "<generated>"},
                         _mask({"messageId": body["messageId"], "correlationId": body["messageId"]},
                               self.rename, "request"))

    def test_generated_id_must_be_a_ulid(self) -> None:
        with self.assertRaisesRegex(VectorError, "not a ULID"):
            _mask({"messageId": "not-a-ulid"}, self.command, "request")

    def test_command_result_masks_only_generated_identifiers(self) -> None:
        result = {"messageId": "01J9MZHXT3RKM0VWXRXGSJDATP",
                  "correlationId": "01J9MZHXT3RKM0VWXRXGSJDATK",
                  "idempotencyKey": "01J9MZHXT3RKM0VWXRXGSJDATM"}
        self.assertEqual("<generated>", _mask_result(result, self.command, "result")["messageId"])
        self.assertEqual(result["correlationId"], _mask_result(result, self.command, "result")["correlationId"])
        self.assertEqual(result["idempotencyKey"], _mask_result(result, self.command, "result")["idempotencyKey"])

    def test_expected_gateway_payload_and_paging_are_exact(self) -> None:
        _expect_fields({"body": {"payload": {"id": "A"}, "tenant": "t"}},
                       {"body": {"payload": {"id": "A"}, "tenant": "t"}}, "request")
        with self.assertRaisesRegex(VectorError, "/unused"):
            _expect_fields({"body": {"payload": {"id": "A"}, "tenant": "t", "unused": None}},
                           {"body": {"payload": {"id": "A"}, "tenant": "t"}}, "request")
        with self.assertRaisesRegex(VectorError, "/payload"):
            _expect_fields({"body": {"payload": {"id": "A", "unexpected": True}}},
                           {"body": {"payload": {"id": "A"}}}, "request")

    def test_json_equality_preserves_types_recursively_but_unifies_number_encodings(self) -> None:
        self.assertTrue(_json_equal({"items": [1, 2.0, {"value": 3}]},
                                    {"items": [1.0, 2, {"value": 3.0}]}))
        self.assertFalse(_json_equal({"items": [True]}, {"items": [1]}))
        self.assertFalse(_json_equal({"value": False}, {"value": 0.0}))
        self.assertFalse(_json_equal([1], {"0": 1}))

    def test_gateway_rejects_duplicate_wire_fields_before_consuming_a_step(self):
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen
        from run_loopback import ReplayGateway

        payloads = (br'{"tenant":"sample","tenant":"other"}',
                    br'{"payload":{"value":0,"\u0076alue":1}}')
        for payload in payloads:
            with self.subTest(payload=payload), ReplayGateway([self.command]) as gateway:
                request = Request(gateway.url + 'api/v1/commands', data=payload, method='POST')
                with self.assertRaises(HTTPError) as response:
                    urlopen(request, timeout=5)
                self.assertEqual(500, response.exception.code)
                response.exception.close()
                self.assertEqual([], gateway.captured)
                with self.assertRaisesRegex(VectorError, 'consumed 0/1 requests; /: duplicate JSON field'):
                    gateway.assert_consumed('request')

    def test_replay_keeps_exact_numbers_in_payloads_requests_responses_and_assertions(self):
        from urllib.request import Request, urlopen
        from run_loopback import ReplayGateway
        from validate import _decode_json

        raw = '[1e-400,1.0000000000000000001]'
        step = copy.deepcopy(self.command)
        step['payload']['numbers'] = _decode_json(raw)
        step['scriptedResponse'] = {'statusCode': 202, 'body': {'numbers': _decode_json(raw)}, 'echoRequestFields': []}
        cli, _, mcp = _call_args(step)
        cli_payload = cli[cli.index('--payload') + 1]
        self.assertEqual(cli_payload, mcp['payload'])
        self.assertIn('[1E-400,1.0000000000000000001]', cli_payload)
        with ReplayGateway([step]) as gateway:
            request = Request(gateway.url + 'api/v1/commands', data=cli_payload.encode(), method='POST')
            with urlopen(request, timeout=5) as response:
                self.assertIn(b'[1E-400,1.0000000000000000001]', response.read())
            gateway.assert_consumed('request')
            captured = gateway.captured[0]['body']
        _assert_result(captured, {'operator': 'equals', 'path': '/numbers', 'value': _decode_json(raw)}, 'result')
        with self.assertRaisesRegex(VectorError, 'assertion equals at /numbers'):
            _assert_result(captured, {'operator': 'equals', 'path': '/numbers',
                                      'value': _decode_json('[1e-400,1.0000000000000000002]')}, 'result')

    def test_gateway_expectations_use_recursive_json_equality(self) -> None:
        _expect_fields({"body": {"payload": {"items": [1, 2.0]}}},
                       {"body": {"payload": {"items": [1.0, 2]}}}, "request")
        with self.assertRaisesRegex(VectorError, "/payload/items/0"):
            _expect_fields({"body": {"payload": {"items": [True]}}},
                           {"body": {"payload": {"items": [1]}}}, "request")

    def test_gateway_mismatch_locations_escape_json_pointer_tokens(self) -> None:
        with self.assertRaises(VectorError) as caught:
            _expect_fields({"body": {"odd~/field": True}}, {"body": {"odd~/field": 1}}, "request")
        self.assertIn("request/body/odd~0~1field:", str(caught.exception))
        with self.assertRaises(VectorError) as caught:
            _expect_fields({"body": {"unexpected~/field": True}}, {"body": {}}, "request")
        self.assertIn("request/body/unexpected~0~1field:", str(caught.exception))

    def test_all_cross_head_parity_layers_use_json_semantics(self) -> None:
        layers = (
            ("discovery", lambda actual, expected: _assert_discovery_parity(
                0, False, actual, expected, "discovery")),
            ("document", lambda actual, expected: _assert_document_parity(
                actual, expected, "document")),
            ("error", lambda actual, expected: _assert_error_parity(
                actual, expected, "error")),
            ("captured-request", lambda actual, expected: _assert_request_parity(
                actual, expected, "request")),
        )
        numerically_equal = ({"nested": [1, {"value": 2.0}]}, {"nested": [1.0, {"value": 2}]})
        type_mismatch = ({"nested": [{"value": True}]}, {"nested": [{"value": 1}]})
        for layer, compare in layers:
            with self.subTest(layer=layer, case="numbers"):
                compare(*numerically_equal)
            with self.subTest(layer=layer, case="boolean-number"), self.assertRaises(VectorError):
                compare(*type_mismatch)

    def test_semantic_assertion_vocabulary(self) -> None:
        result = {"document": {"items": [{"id": "A"}, {"id": "B"}], "title": "Hello world"}}
        for assertion in (
            {"path": "/document/items", "operator": "arrayLength", "value": 2},
            {"path": "/document/items", "operator": "contains", "value": {"id": "B"}},
            {"path": "/document/title", "operator": "contains", "value": "world"},
            {"path": "/document/missing", "operator": "exists", "value": False},
        ):
            _assert_result(result, assertion, "result")
        with self.assertRaisesRegex(VectorError, "assertion equals"):
            _assert_result(result, {"path": "/document/title", "operator": "equals", "value": "Wrong"}, "result")

    def test_equals_and_contains_assertions_use_recursive_json_equality(self) -> None:
        result = {"document": {"value": {"items": [1.0]}, "items": [{"count": 1.0}]}}
        _assert_result(result, {"path": "/document/value", "operator": "equals",
                                "value": {"items": [1]}}, "result")
        _assert_result(result, {"path": "/document/items", "operator": "contains",
                                "value": {"count": 1}}, "result")
        _assert_result(result, {"path": "/document/value", "operator": "contains",
                                "value": {"items": [1]}}, "result")
        for path, operator, value in (
            ("/document/value", "equals", {"items": [True]}),
            ("/document/items", "contains", {"count": True}),
            ("/document/value", "contains", {"items": [True]}),
        ):
            with self.subTest(operator=operator, value=value), self.assertRaises(VectorError):
                _assert_result(result, {"path": path, "operator": operator, "value": value}, "result")

    def test_host_signed_archive_matches_restore_content_hash_independently(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = root / "host/bin/Release/net11.0/Host.dll"
            host.parent.mkdir(parents=True)
            artifact = root / "immutable.nupkg"
            runtime = runtime_package(artifact, host)
            cached = root / "packages/sample.contracts/1.0.0/sample.contracts.1.0.0.nupkg"
            cached.parent.mkdir(parents=True)
            cached.write_bytes(artifact.read_bytes())
            raw_hash = base64.b64encode(hashlib.sha512(artifact.read_bytes()).digest()).decode()
            content_hash = base64.b64encode(hashlib.sha512(b"NuGet restore content").digest()).decode()
            (cached.parent / ".nupkg.metadata").write_text(json.dumps({"contentHash": content_hash}))
            cached.with_suffix(".nupkg.sha512").write_text(raw_hash)
            assets = root / "host/obj/project.assets.json"
            assets.parent.mkdir(parents=True)
            assets.write_text(json.dumps({
                "libraries": {"Sample.Contracts/1.0.0": {
                    "type": "package", "path": "sample.contracts/1.0.0", "sha512": content_hash}},
                "packageFolders": {str(root / "packages"): {}},
                "targets": {"net11.0": {"Sample.Contracts/1.0.0": {"runtime": runtime}}}}))
            host.with_suffix(".deps.json").write_text(json.dumps({
                "runtimeTarget": {"name": "net11.0"},
                "targets": {"net11.0": {"Sample.Contracts/1.0.0": {"runtime": runtime}}},
                "libraries": {"Sample.Contracts/1.0.0": {"type": "package", "sha512": "sha512-" + content_hash}}}))
            _verify_artifact_in_host(host, artifact, ("Sample.Contracts", "1.0.0"))
            for changed in (artifact, cached, cached.with_suffix(".nupkg.sha512"), cached.parent / ".nupkg.metadata", assets, host.with_suffix(".deps.json")):
                original = changed.read_bytes()
                with self.subTest(changed=changed.name):
                    if changed == cached.parent / ".nupkg.metadata":
                        changed.write_text(json.dumps({"contentHash": raw_hash}))
                    elif changed == assets:
                        doc = json.loads(original)
                        doc["libraries"]["Sample.Contracts/1.0.0"]["sha512"] = raw_hash
                        changed.write_text(json.dumps(doc))
                    elif changed == host.with_suffix(".deps.json"):
                        doc = json.loads(original)
                        doc["libraries"]["Sample.Contracts/1.0.0"]["sha512"] = "sha512-" + raw_hash
                        changed.write_text(json.dumps(doc))
                    else:
                        changed.write_bytes(b"changed archive or sidecar")
                    with self.assertRaises(VectorError):
                        _verify_artifact_in_host(host, artifact, ("Sample.Contracts", "1.0.0"))
                changed.write_bytes(original)
            deps = host.with_suffix('.deps.json')
            original = deps.read_bytes()
            for mutation in ['empty-runtime', 'unknown-runtime-target', 'unrestored-dll']:
                with self.subTest(runtime_selection=mutation):
                    doc = json.loads(original)
                    if mutation == 'empty-runtime':
                        doc['targets']['net11.0']['Sample.Contracts/1.0.0']['runtime'] = {}
                    elif mutation == 'unknown-runtime-target':
                        doc['runtimeTarget']['name'] = 'unrestored-target'
                    else:
                        doc['targets']['net11.0']['Sample.Contracts/1.0.0']['runtime'] = {
                            'lib/net11.0/Unrestored.Contracts.dll': {}}
                    try:
                        deps.write_text(json.dumps(doc))
                        with self.assertRaisesRegex(VectorError, 'selected package runtime DLL assets differ'):
                            _verify_artifact_in_host(host, artifact, ('Sample.Contracts', '1.0.0'))
                    finally:
                        deps.write_bytes(original)
            dll = host.parent / 'Fixture.Contracts.dll'
            dll.write_bytes(b'changed output DLL; archive, deps and assets unchanged')
            with self.assertRaisesRegex(VectorError, 'host runtime DLL bytes differ from immutable artifact entry'):
                _verify_artifact_in_host(host, artifact, ('Sample.Contracts', '1.0.0'))

    def test_host_restored_artifact_hash_must_match(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = root / "host/bin/Release/net11.0/Host.dll"
            host.parent.mkdir(parents=True)
            artifact = root / "sample.nupkg"
            runtime = runtime_package(artifact, host)
            identity = "Hexalith.McpCli.Sample.Contracts/1.0.0"
            digest = "sha512-" + base64.b64encode(hashlib.sha512(artifact.read_bytes()).digest()).decode()
            cached = root / "packages/hexalith.mcpcli.sample.contracts/1.0.0/hexalith.mcpcli.sample.contracts.1.0.0.nupkg"
            cached.parent.mkdir(parents=True)
            cached.write_bytes(artifact.read_bytes())
            assets = root / "host/obj/project.assets.json"
            assets.parent.mkdir(parents=True)
            assets.write_text(json.dumps({"libraries": {identity: {
                "type": "package", "path": "hexalith.mcpcli.sample.contracts/1.0.0", "sha512": digest}},
                "packageFolders": {str(root / "packages"): {}},
                "targets": {"net11.0": {identity: {"runtime": runtime}}}}))
            deps = host.with_suffix(".deps.json")
            deps.write_text(json.dumps({"runtimeTarget": {"name": "net11.0"},
                                       "targets": {"net11.0": {identity: {"runtime": runtime}}},
                                       "libraries": {identity: {"type": "package", "sha512": digest}}}), encoding="utf-8")
            _verify_artifact_in_host(host, artifact, ("Hexalith.McpCli.Sample.Contracts", "1.0.0"))
            artifact.write_bytes(b"changed artifact")
            with self.assertRaisesRegex(VectorError, "hash differs"):
                _verify_artifact_in_host(host, artifact, ("Hexalith.McpCli.Sample.Contracts", "1.0.0"))

    def test_host_requires_explicit_assets_when_project_path_cannot_be_inferred(self) -> None:
        host = Path("Host.dll")
        deps = {"libraries": {"Sample.Contracts/1.0.0": {"type": "package"}}}
        with patch.object(Path, "read_text", return_value=json.dumps(deps)):
            with self.assertRaises(VectorError) as caught:
                _verify_artifact_in_host(host, Path("immutable.nupkg"), ("Sample.Contracts", "1.0.0"))
        self.assertEqual("Host.dll: restore assets are required; supply --assets", str(caught.exception))

    def test_host_reports_unavailable_restore_assets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = root / "Host.dll"
            host.with_suffix(".deps.json").write_text(json.dumps({"libraries": {
                "Sample.Contracts/1.0.0": {"type": "package"}}}))
            assets = root / "missing/project.assets.json"
            with self.assertRaises(VectorError) as caught:
                _verify_artifact_in_host(host, root / "immutable.nupkg", ("Sample.Contracts", "1.0.0"), assets)
            self.assertEqual(f"{assets}: restore assets are unavailable; supply --assets", str(caught.exception))

    def test_host_requires_matching_package_library_in_restore_assets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = root / "Host.dll"
            identity = "Sample.Contracts/1.0.0"
            host.with_suffix(".deps.json").write_text(json.dumps({"libraries": {identity: {"type": "package"}}}))
            assets = root / "project.assets.json"
            for libraries in [{}, {identity: None}, {identity: []}, {identity: {"type": "project"}}]:
                with self.subTest(libraries=libraries):
                    assets.write_text(json.dumps({"libraries": libraries}))
                    with self.assertRaises(VectorError) as caught:
                        _verify_artifact_in_host(host, root / "immutable.nupkg", ("Sample.Contracts", "1.0.0"), assets)
                    self.assertEqual(f"{assets}: restored package does not match {identity}", str(caught.exception))

class Story411CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.command = json.loads((HERE / 'sample-command.json').read_text())['invocation']
        self.query = json.loads((HERE / 'sample-query.json').read_text())['invocation']

    def test_equal_documents_cannot_hide_required_result_fields(self):
        from run_loopback import _assert_result_contract
        command = {'operation': self.command['operation'], 'tenant': 'sample-tenant',
                   'aggregateId': '01ARZ3NDEKTSV4RRFFQ69G5FAV', 'status': 'accepted',
                   'messageId': '01J9MZHXT3RKM0VWXRXGSJDATP',
                   'correlationId': self.command['envelope']['correlationId'],
                   'idempotencyKey': self.command['envelope']['idempotencyKey'],
                   'result': {'accepted': True}}
        query = {'operation': self.query['operation'], 'tenant': 'sample-tenant',
                 'document': {'title': 'Conformance item'}}
        for step, document in [(self.command, command), (self.query, query)]:
            _assert_result_contract(document, step, 'result')
            for field in document:
                with self.subTest(kind=step['kind'], field=field):
                    missing = dict(document)
                    missing.pop(field)
                    _assert_document_parity(missing, missing, 'equal heads')
                    with self.assertRaises(VectorError):
                        _assert_result_contract(missing, step, 'result')

    def test_supplied_ids_and_key_omission_are_independent_of_head_equality(self):
        from run_loopback import _assert_result_contract
        import copy
        step = copy.deepcopy(self.command)
        step['envelope'].pop('idempotencyKey')
        document = {'operation': step['operation'], 'tenant': 'sample-tenant',
                    'aggregateId': '01ARZ3NDEKTSV4RRFFQ69G5FAV', 'status': 'accepted',
                    'messageId': '01J9MZHXT3RKM0VWXRXGSJDATP',
                    'correlationId': step['envelope']['correlationId'], 'result': {'accepted': True}}
        _assert_result_contract(document, step, 'result')
        for field, value in [('correlationId', '01J9MZHXT3RKM0VWXRXGSJDATP'),
                             ('idempotencyKey', '01J9MZHXT3RKM0VWXRXGSJDATM')]:
            with self.subTest(field=field), self.assertRaises(VectorError):
                _assert_result_contract(dict(document, **{field: value}), step, 'result')

    def test_every_step_kind_is_checked_before_core_preflight(self):
        from run_loopback import _preflight_vectors
        from unittest.mock import Mock
        import copy
        for group in ['prerequisites', 'postconditions']:
            with tempfile.TemporaryDirectory() as directory:
                vector = json.loads((HERE / 'sample-command.json').read_text())
                bad = copy.deepcopy(vector['invocation'])
                bad['operation'] = 'sample.get-item'
                vector[group] = [bad]
                source = Path(directory) / 'case.json'
                source.write_text(json.dumps(vector))
                with patch('run_loopback.subprocess.run') as process, self.assertRaisesRegex(VectorError, group + '/0/operation'):
                    _preflight_vectors(Mock(), [source], {'sample.create-item': 'write', 'sample.get-item': 'read'})
                process.assert_not_called()

    def test_core_failure_blocks_replay_with_source_and_step_location(self):
        from run_loopback import _preflight_vectors
        from unittest.mock import Mock
        import subprocess
        source = HERE / 'sample-query.json'
        diagnostic = f'{source}:/invocation: Core compatibility failed: invalid payload'
        with patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 1,
                   json.dumps({'findings': [diagnostic], 'requests': []}), '')):
            with self.assertRaisesRegex(VectorError, '/invocation: Core compatibility failed'):
                _preflight_vectors(Mock(_base=Mock(return_value=[])), [source], {'sample.get-item': 'read'})

    def test_preflight_compares_complete_request_and_rejects_missing_steps(self):
        from run_loopback import _preflight_vectors
        from unittest.mock import Mock
        import subprocess
        import copy
        source = HERE / 'sample-query.json'
        body = self.query['expectedGateway']['body']
        for mutation in ['extra-field', 'wrong-paging', 'missing-step']:
            requests = [{'source': str(source), 'pointer': '/invocation', 'body': copy.deepcopy(body)}]
            if mutation == 'extra-field':
                requests[0]['body']['unexpected'] = True
            elif mutation == 'wrong-paging':
                requests[0]['body']['paging']['pageSize'] = 24
            else:
                requests = []
            head = Mock(_base=Mock(return_value=[]))
            with self.subTest(mutation=mutation), patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 0,
                    json.dumps({'findings': [], 'requests': requests}), '')), self.assertRaises(VectorError):
                _preflight_vectors(head, [source], {'sample.get-item': 'read'})
            head.allow_extensions.assert_not_called()

    def test_extension_allowlist_is_isolated_and_exact(self):
        from run_loopback import DEFAULT_AUDIENCE, HeadProcess, LOOPBACK_ISSUER, LOOPBACK_TOKEN
        import os
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'EVENTSTORE_TENANT': 'outside'}):
            head = HeadProcess(Path('Host.dll'), directory, 15)
            head.allow_extensions({'Trace-Id', 'trace-id', 'task-id'})
            self.assertNotIn('EVENTSTORE_TENANT', head.env)
            profile = json.loads((Path(directory) / 'mcpcli.json').read_text())
            self.assertEqual(2, profile['version'])
            self.assertNotIn('activeProfile', profile)
            conformance = profile['profiles']['conformance']
            self.assertEqual(['task-id', 'trace-id'], conformance['allowedExtensions'])
            self.assertEqual(LOOPBACK_ISSUER, conformance['issuer'])
            self.assertEqual(DEFAULT_AUDIENCE, conformance['audience'])
            self.assertEqual('loopback-token', conformance['tokenSource'])
            self.assertEqual(LOOPBACK_TOKEN, conformance['token'])
            self.assertEqual(str(Path(directory) / 'mcpcli.json'), head.env['MCPCLI_CONFORMANCE_PROFILE_PATH'])

            # Connected call binds an isolated atomic v2 profile preserving allowedExtensions.
            env, call_profile = head._invocation_env('http://127.0.0.1:18999/')
            try:
                self.assertIsNotNone(call_profile)
                call_doc = json.loads(call_profile.read_text())
                self.assertEqual(2, call_doc['version'])
                self.assertEqual('conformance', call_doc['activeProfile'])
                self.assertEqual('http://127.0.0.1:18999/', call_doc['profiles']['conformance']['gateway'])
                self.assertEqual(['task-id', 'trace-id'], call_doc['profiles']['conformance']['allowedExtensions'])
                self.assertEqual(str(call_profile), env['MCPCLI_CONFORMANCE_PROFILE_PATH'])
            finally:
                if call_profile is not None:
                    call_profile.unlink(missing_ok=True)

    def test_connected_profile_binds_custom_identity_on_each_invocation(self):
        from run_loopback import HeadProcess

        with tempfile.TemporaryDirectory() as directory:
            head = HeadProcess(Path('Host.dll'), directory, 15)
            gateway = 'https://owner-gateway.invalid'
            issuer = 'https://owner-identity.invalid/issuer'
            audience = 'owner audience'
            for token_source, token in [('bearer-env', None), ('loopback-token', 'synthetic-loopback-token')]:
                if token is not None:
                    gateway = 'http://127.0.0.1:19000/'
                with self.subTest(token_source=token_source):
                    head.allow_extensions({'Trace-Id', 'trace-id', 'Task-ID'}, gateway=gateway,
                                          issuer=issuer, audience=audience, token_source=token_source, token=token)
                    session = json.loads(head.profile.read_text(encoding="utf-8"))
                    expected = {"gateway": gateway, "issuer": issuer, "audience": audience,
                                "tokenSource": token_source, "allowedExtensions": ["task-id", "trace-id"]}
                    if token is not None:
                        expected["token"] = token
                    self.assertEqual({"version": 2, "activeProfile": "conformance",
                                      "profiles": {"conformance": expected}}, session)
                    self.assertEqual((head.env, None), head._invocation_env(None))
                    self.assertEqual(str(head.profile), head.env["MCPCLI_CONFORMANCE_PROFILE_PATH"])

                    url = 'http://127.0.0.1:19001/'
                    expected["gateway"] = url
                    env, profile = head._invocation_env(url)
                    try:
                        self.assertEqual({"version": 2, "activeProfile": "conformance",
                                          "profiles": {"conformance": expected}},
                                         json.loads(profile.read_text(encoding="utf-8")))
                        self.assertEqual(str(profile), env["MCPCLI_CONFORMANCE_PROFILE_PATH"])
                    finally:
                        profile.unlink(missing_ok=True)

    def test_extension_profile_rejects_inconsistent_token_arguments_before_writing(self):
        from run_loopback import HeadProcess

        with tempfile.TemporaryDirectory() as directory:
            head = HeadProcess(Path('Host.dll'), directory, 15)
            for gateway, source, token, message in (
                ('http://127.0.0.1:19000/', 'loopback-token', None, 'requires a token'),
                ('http://127.0.0.1:19000/', 'loopback-token', '  ', 'requires a token'),
                ('https://owner-gateway.invalid', 'bearer-env', 'synthetic-loopback-token', 'can store a token'),
                (None, 'bearer-env', None, 'requires a connected profile'),
                (None, None, 'synthetic-loopback-token', 'requires a connected profile'),
            ):
                with self.subTest(gateway=gateway, source=source, has_token=token is not None), \
                        self.assertRaisesRegex(VectorError, message):
                    head.allow_extensions({'TRACE-ID'}, gateway=gateway, token_source=source, token=token)
                self.assertFalse(head.profile.exists())

    def test_heads_remove_per_call_profiles_on_success_and_failure(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import HeadProcess

        with tempfile.TemporaryDirectory() as directory:
            head = HeadProcess(Path('Host.dll'), directory, 15)
            head.allow_extensions({'Trace-Id'}, gateway='https://owner-gateway.invalid',
                                  issuer='https://owner-identity.invalid/issuer', audience='owner audience',
                                  token_source='bearer-env')
            original_profile = head.profile.read_bytes()
            url = 'https://call-gateway.invalid'
            for transport, fails in [('cli', False), ('cli', True), ('mcp', False), ('mcp', True)]:
                with self.subTest(transport=transport, fails=fails):
                    seen = []
                    process = Mock()

                    def inspect(_command, *, env, **_):
                        profile = Path(env["MCPCLI_CONFORMANCE_PROFILE_PATH"])
                        self.assertTrue(profile.name.startswith('mcpcli-call-'))
                        entry = json.loads(profile.read_text(encoding="utf-8"))["profiles"]["conformance"]
                        self.assertEqual(url, entry["gateway"])
                        self.assertEqual('bearer-env', entry["tokenSource"])
                        self.assertNotIn("token", entry)
                        seen.append(profile)
                        if transport == 'mcp':
                            return process
                        if fails:
                            raise subprocess.TimeoutExpired(['dotnet'], 15)
                        return subprocess.CompletedProcess(['dotnet'], 0, b'{"ok":true}', b'')

                    if transport == 'cli':
                        with patch('run_loopback.subprocess.run', side_effect=inspect):
                            if fails:
                                with self.assertRaises(subprocess.TimeoutExpired):
                                    head.cli(['modules'], url=url)
                            else:
                                self.assertEqual((0, {"ok": True}), head.cli(['modules'], url=url))
                    else:
                        with patch('run_loopback.subprocess.Popen', side_effect=inspect), \
                                patch.object(head, '_mcp_call', return_value=(False, {"ok": True}),
                                             side_effect=ValueError('invalid reply') if fails else None), \
                                patch('run_loopback._stop_mcp_process') as stop:
                            if fails:
                                with self.assertRaisesRegex(VectorError, 'invalid reply'):
                                    head.mcp('list_modules', {}, url=url)
                            else:
                                self.assertEqual((False, {"ok": True}), head.mcp('list_modules', {}, url=url))
                            stop.assert_called_once_with(process)

                    self.assertEqual(1, len(seen))
                    self.assertFalse(seen[0].exists())
                    self.assertEqual(original_profile, head.profile.read_bytes())


class ProductionReplayOrderingTests(unittest.TestCase):
    def test_standalone_cli_validates_the_bytes_for_each_ordered_digest(self):
        from run_loopback import main

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / 'first.json', root / 'second.json'
            first.write_bytes(b'{}')
            second.write_bytes(b'[]')
            options = ['--host', 'Host.dll', '--artifact', 'module.nupkg',
                       '--expected-package-id', 'Sample.Contracts', '--expected-package-version', '1.0.0',
                       '--expected-vector-sha256', hashlib.sha256(first.read_bytes()).hexdigest(),
                       '--expected-vector-sha256', hashlib.sha256(second.read_bytes()).hexdigest()]
            with patch('run_loopback._verify_artifact_in_host'), \
                    patch('run_loopback.validate_vectors', return_value=['reached validation']) as validate, \
                    redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(1, main([*options, str(first), str(second)]))
            self.assertEqual('reached validation\n', stderr.getvalue())
            self.assertEqual({first: b'{}', second: b'[]'}, validate.call_args.kwargs['snapshots'])

            second.write_bytes(b'[]\n')
            with patch('run_loopback._verify_artifact_in_host') as package_check, redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(1, main([*options, str(first), str(second)]))
            package_check.assert_not_called()
            self.assertEqual(f'{second}: retained vector bytes differ from the recorded verification hash before validation\n',
                             stderr.getvalue())

    def test_standalone_cli_requires_exact_digest_coverage_when_binding_is_requested(self):
        from run_loopback import main

        options = ['--host', 'Host.dll', '--artifact', 'module.nupkg',
                   '--expected-package-id', 'Sample.Contracts', '--expected-package-version', '1.0.0']
        digest = ['--expected-vector-sha256', 'a' * 64]
        for digests, vectors in [(digest, ['one.json', 'two.json']),
                                 ([*digest, *digest], ['one.json']),
                                 ([*digest, *digest], ['one.json', 'one.json']),
                                 (['--expected-vector-sha256', 'b' * 63], ['one.json']),
                                 (['--expected-vector-sha256', 'g' * 64], ['one.json']),
                                 (['--expected-vector-sha256', 'A' * 64], ['one.json'])]:
            with self.subTest(digests=digests, vectors=vectors), patch('run_loopback.run') as run, \
                    redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as failure:
                main([*options, *digests, *vectors])
            self.assertEqual(2, failure.exception.code)
            self.assertIn('--expected-vector-sha256 requires one lowercase SHA-256 digest per distinct vector path',
                          stderr.getvalue())
            run.assert_not_called()

    def test_standalone_cli_without_digests_still_runs(self):
        from run_loopback import main

        with patch('run_loopback.run') as run:
            self.assertEqual(0, main(['--host', 'Host.dll', '--artifact', 'module.nupkg',
                                      '--expected-package-id', 'Sample.Contracts', '--expected-package-version', '1.0.0',
                                      'one.json']))
        self.assertIsNone(run.call_args.kwargs['expected_vector_hashes'])

    def test_digest_bound_replay_preflights_vectors_from_every_selected_package(self):
        import hashlib
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog

        sources = [HERE / 'sample-query.json', HERE / 'sample-command.json']
        kinds = {'sample.get-item': 'query', 'sample.create-item': 'command'}
        selections = [(Path(f'{index}.nupkg'), (f'Package{index}', '1.0.0'), [source])
                      for index, source in enumerate(sources)]
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        listings = [{'modules': [{'name': 'sample'}]}, {'operations': [
            {'name': name, 'kind': 'read' if kind == 'query' else 'write'} for name, kind in kinds.items()]}]
        head.cli.side_effect = [(0, listing) for listing in listings]
        head.mcp.side_effect = [(False, listing) for listing in listings]
        malformed = subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')

        def preflight(_head, vectors, _catalog, _evidence, *, snapshots):
            self.assertEqual(sources, vectors)
            self.assertEqual({source: source.read_bytes() for source in sources}, snapshots)
            raise RuntimeError('Stop after testing complete preflight selection.')

        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', side_effect=({name: kind} for name, kind in kinds.items())), \
                patch('run_loopback._manifest_shapes'), patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._preflight_vectors', side_effect=preflight) as checked, \
                patch('run_loopback.subprocess.run', return_value=malformed), \
                self.assertRaisesRegex(RuntimeError, 'Stop after testing complete preflight selection'):
            run_catalog(Path('Host.dll'), selections,
                        expected_vector_hashes={source: hashlib.sha256(source.read_bytes()).hexdigest() for source in sources})
        checked.assert_called_once()

    def test_core_preflight_uses_the_bound_bytes_and_reports_the_retained_source(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import _preflight_vectors

        approved = (HERE / 'sample-query.json').read_bytes()
        document = json.loads(approved)
        operation = document['operation']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vector = root / 'retained.vector.json'
            vector.write_bytes(b'changed retained file')
            evidence = root / 'preflight.json'
            head = Mock(home=root)

            def execute(_, args):
                self.assertEqual('--validate-vectors', args[0])
                staged = Path(args[1])
                self.assertNotEqual(vector, staged)
                self.assertEqual(approved, staged.read_bytes())
                reply = {'findings': [], 'requests': [{'source': str(staged), 'pointer': '/invocation',
                    'body': document['invocation']['expectedGateway']['body']}]}
                return subprocess.CompletedProcess(args, 0, json.dumps(reply), ''), ''

            with patch('run_loopback._run_adapter', side_effect=execute) as adapter:
                _preflight_vectors(head, [vector], {operation: 'read'}, evidence, snapshots={vector: approved})
            adapter.assert_called_once()
            self.assertEqual(str(vector), json.loads(evidence.read_text())['requests'][0]['source'])

    def test_retained_vector_changed_after_core_preflight_cannot_start_a_gateway(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog

        operation = 'sample.get-item'
        catalog_operation = {'name': operation, 'kind': 'read'}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        listings = [{'modules': [{'name': 'sample'}]}, {'operations': [catalog_operation]}, {'name': operation}]
        head.cli.side_effect = [(0, item) for item in listings]
        head.mcp.side_effect = [(False, item) for item in listings]
        malformed = subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')

        with tempfile.TemporaryDirectory() as directory:
            vector = Path(directory) / 'approved.vector.json'
            approved = (HERE / 'sample-query.json').read_bytes()
            vector.write_bytes(approved)

            def change_retained_vector(*_, **_options):
                vector.write_bytes(approved + b'\n')

            with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                    patch('run_loopback._manifest_operations', return_value={operation: 'query'}), \
                    patch('run_loopback._manifest_shapes', return_value={operation: 'opaque-shape'}), \
                    patch('run_loopback.HeadProcess', return_value=head), \
                    patch('run_loopback.ReplayGateway', side_effect=AssertionError('Unapproved vector reached the Gateway.')) as gateway, \
                    patch('run_loopback._preflight_vectors', side_effect=change_retained_vector), \
                    patch('run_loopback.subprocess.run', return_value=malformed), \
                    self.assertRaisesRegex(VectorError, 'retained vector bytes differ from the recorded verification hash at replay'):
                run_catalog(Path('Host.dll'), [(Path('module.nupkg'), ('Sample.Contracts', '1.0.0'), [vector])],
                            expected_vector_hashes={vector: hashlib.sha256(approved).hexdigest()})
            gateway.assert_not_called()

    def test_unselected_exposed_operation_fails_before_core_preflight_or_gateway(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': 'sample.get-item', 'kind': 'read'},
                                 {'name': 'sample.unselected', 'kind': 'read'}]}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, listed)]
        head.mcp.side_effect = [(False, modules), (False, listed)]
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', return_value={'sample.get-item': 'query'}), \
                patch('run_loopback._manifest_shapes', return_value={'sample.get-item': 'opaque-shape'}), \
                patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._preflight_vectors', side_effect=AssertionError('Core preflight must not run')) as preflight, \
                patch('run_loopback.ReplayGateway') as gateway, \
                patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
            with self.assertRaisesRegex(VectorError, r"complete production Catalog contains uncovered operations: \['sample.unselected'\]"):
                run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [HERE / 'sample-query.json'])])
        self.assertEqual([(['modules', '--strict'],), (['operations', 'sample', '--strict'],)],
                         [call.args for call in head.cli.call_args_list])
        preflight.assert_not_called()
        gateway.assert_not_called()

    def test_duplicate_listed_operation_fails_before_core_preflight_or_gateway(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': 'sample.get-item', 'kind': 'read'},
                                 {'name': 'sample.get-item', 'kind': 'read'}]}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, listed)]
        head.mcp.side_effect = [(False, modules), (False, listed)]
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', return_value={'sample.get-item': 'query'}), \
                patch('run_loopback._manifest_shapes', return_value={'sample.get-item': 'opaque-shape'}), \
                patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._preflight_vectors', side_effect=AssertionError('Core preflight must not run')) as preflight, \
                patch('run_loopback.ReplayGateway') as gateway, \
                patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
            with self.assertRaisesRegex(VectorError, r"\Aduplicate operation in complete Catalog: sample\.get-item\Z"):
                run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [HERE / 'sample-query.json'])])
        self.assertEqual([(['modules', '--strict'],), (['operations', 'sample', '--strict'],)],
                         [call.args for call in head.cli.call_args_list])
        preflight.assert_not_called()
        gateway.assert_not_called()

    def test_mcp_process_starts_with_strict_catalog_validation(self):
        from unittest.mock import Mock
        from run_loopback import HeadProcess
        document = {'modules': []}
        client = Mock()
        client.request.return_value = {'result': {'structuredContent': document,
                                                 'content': [{'text': json.dumps(document)}]}}
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback.subprocess.Popen') as process, \
                patch('run_loopback._JsonRpcClient', return_value=client):
            head = HeadProcess(Path('Host.dll'), directory, 15)
            self.assertEqual((False, document), head.mcp('list_modules', {}))
        self.assertEqual(['dotnet', 'Host.dll', 'mcp', '--transport', 'stdio', '--strict'],
                         process.call_args.args[0])

    def test_identical_malformed_payload_errors_cannot_change_the_required_message(self):
        import subprocess
        from unittest.mock import Mock, MagicMock
        from run_loopback import run_catalog
        source = HERE / 'sample-query.json'
        step = json.loads(source.read_text())['invocation']
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': step['operation'], 'kind': 'read'}]}
        success = {'operation': step['operation'], 'tenant': 'sample-tenant',
                   'document': {'title': 'Conformance item'}}
        malformed = {'error': {'code': 'validation_failed', 'operation': step['operation'],
                               'violations': [{'path': '/', 'message': 'Changed validation message'}]}}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, listed), (0, {'name': step['operation']}), (2, malformed)]
        head.mcp.side_effect = [(False, modules), (False, listed), (False, {'name': step['operation']}), (True, malformed)]
        gateway = MagicMock()
        gateway.__enter__.return_value = gateway
        gateway.assert_consumed = Mock()
        gateway.captured = [{key: copy.deepcopy(step['expectedGateway'][key])
                             for key in ['method', 'path', 'body']}]

        def run_step(*args, evidence, **kwargs):
            evidence.append(copy.deepcopy(success))
            return success, False

        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', return_value={step['operation']: 'query'}), \
                patch('run_loopback._manifest_shapes', return_value={step['operation']: 'opaque-shape'}), \
                patch('run_loopback._preflight_vectors'), patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._run_step', side_effect=run_step), \
                patch('run_loopback.ReplayGateway', return_value=gateway), \
                patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
            with self.assertRaisesRegex(VectorError, 'required malformed-Payload error document differs'):
                run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [source])])
        self.assertEqual(['describe', step['operation'], '--strict'], head.cli.call_args_list[2].args[0])

    def test_incompatible_last_vector_stops_every_gateway_before_replay(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        first = HERE / 'sample-command.json'
        last = HERE / 'sample-query.json'
        operations = {'sample.create-item': 'command', 'sample.get-item': 'query'}
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': name, 'kind': 'write' if kind == 'command' else 'read'}
                                  for name, kind in operations.items()]}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, listed)]
        head.mcp.side_effect = [(False, modules), (False, listed)]
        malformed = subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')
        incompatible = subprocess.CompletedProcess([], 1, json.dumps({
            'findings': [f'{last}:/postconditions/0: Core compatibility failed: schema mismatch'], 'requests': []}), '')
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
             patch('run_loopback._manifest_operations', return_value=operations), \
             patch('run_loopback._manifest_shapes', return_value=dict.fromkeys(operations, 'opaque-shape')), \
             patch('run_loopback.HeadProcess', return_value=head), \
             patch('run_loopback.subprocess.run', side_effect=[malformed, incompatible]), \
             patch('run_loopback.ReplayGateway') as gateway:
            with self.assertRaisesRegex(VectorError, 'sample-query.json:/postconditions/0: Core compatibility failed'):
                run_catalog(Path('Host.dll'), [(Path('module.nupkg'), ('Sample.Contracts', '1.0.0'), [first, last])])
        gateway.assert_not_called()

    def test_fixed_response_message_id_stays_unmasked_and_binds_to_result(self):
        from run_loopback import _assert_result_request_binding
        step = json.loads((HERE / 'sample-command.json').read_text())['invocation']
        supplied = '01J9MZHXT3RKM0VWXRXGSJDATK'
        step['scriptedResponse']['body']['messageId'] = supplied
        step['scriptedResponse']['echoRequestFields'].remove('messageId')
        document = {'messageId': supplied, 'correlationId': supplied}
        request = {'messageId': '01J9MZHXT3RKM0VWXRXGSJDATP', 'correlationId': supplied}
        self.assertEqual(supplied, _mask_result(document, step, 'result')['messageId'])
        _assert_result_request_binding(document, request, step, 'result')
        with self.assertRaisesRegex(VectorError, 'submitted/returned identifier'):
            _assert_result_request_binding(dict(document, correlationId=request['messageId']), request, step, 'result')

    def test_generated_correlation_is_bound_to_its_message_before_masking(self):
        step = json.loads((HERE / 'sample-rename.json').read_text())['invocation']
        with self.assertRaisesRegex(VectorError, 'default correlation must equal'):
            _mask({'messageId': '01J9MZHXT3RKM0VWXRXGSJDATP',
                   'correlationId': '01J9MZHXT3RKM0VWXRXGSJDATK'}, step, 'request')

class RequiredResultExecutionTests(unittest.TestCase):
    def test_both_heads_missing_the_same_required_field_fail_before_semantic_assertions(self):
        from run_loopback import _run_step
        from unittest.mock import Mock
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        step['assertions'] = [{'path': '/document/title', 'operator': 'equals', 'value': 'Conformance item'}]
        document = {'tenant': 'sample-tenant', 'document': {'title': 'Conformance item'}}
        head = Mock()
        head.cli.return_value = (0, document)
        head.mcp.return_value = (False, document)
        for label in ['CLI', 'MCP']:
            with self.subTest(head=label), self.assertRaisesRegex(VectorError, '/operation: required result'):
                _run_step(head, step, 'http://127.0.0.1/', label)

class RequiredErrorExecutionTests(unittest.TestCase):
    def test_scripted_gateway_errors_require_status_code_and_preserved_detail_on_both_heads(self):
        from run_loopback import _run_step
        from unittest.mock import Mock
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        step['scriptedResponse'] = {'statusCode': 503, 'body': {'detail': 'scripted failure'}, 'echoRequestFields': []}
        full = {'code': 'gateway_error', 'status': 503, 'detail': 'scripted failure'}
        for field in full:
            missing = dict(full)
            missing.pop(field)
            head = Mock()
            head.cli.return_value = (2, {'error': missing})
            head.mcp.return_value = (True, {'error': missing})
            for label in ['CLI', 'MCP']:
                with self.subTest(field=field, head=label), self.assertRaises(VectorError):
                    _run_step(head, step, 'http://127.0.0.1/', label, verify_assertions=False)

class OptionalResultContractTests(unittest.TestCase):
    def test_null_optional_paging_fields_are_omitted_and_extra_results_are_rejected(self):
        from run_loopback import _assert_result_contract
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        step['scriptedResponse']['body']['metadata'] = {'paging': {'pageSize': 25, 'offset': None, 'hasMore': False}}
        document = {'operation': step['operation'], 'tenant': 'sample-tenant',
                    'document': {'title': 'Conformance item'}, 'paging': {'pageSize': 25, 'hasMore': False}}
        _assert_result_contract(document, step, 'result')
        with self.assertRaisesRegex(VectorError, 'unexpected result field'):
            _assert_result_contract(dict(document, unexpected=True), step, 'result')

    def test_invalid_returned_paging_requires_the_actual_http_status(self):
        from run_loopback import _assert_result_contract
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        script = step['scriptedResponse']
        script['statusCode'] = 202
        expected = {'code': 'gateway_error', 'status': 202, 'detail': 'The Gateway returned invalid query paging metadata.'}
        for paging in ({}, {'pageSize': -1}, {'pageSize': 1, 'offset': -1},
                       {'pageSize': 1, 'totalCount': -1}, {'pageSize': 1, 'nextCursor': ''}):
            script['body']['metadata'] = {'paging': paging}
            with self.subTest(paging=paging):
                _assert_result_contract({'error': expected}, step, 'result')
                with self.assertRaisesRegex(VectorError, 'required Gateway error document differs'):
                    _assert_result_contract({'error': dict(expected, status=200)}, step, 'result')


class SdkErrorOutcomeTests(unittest.TestCase):
    def test_invalid_command_acknowledgment_binds_and_masks_the_submitted_correlation(self):
        from run_loopback import _assert_result_contract, _assert_result_request_binding
        step = json.loads((HERE / 'sample-rename.json').read_text())['invocation']
        submitted = '01J9MZHXT3RKM0VWXRXGSJDATP'
        returned = '01J9MZHXT3RKM0VWXRXGSJDATK'
        step['scriptedResponse'] = {'statusCode': 202, 'echoRequestFields': [], 'body': {
            'messageId': returned.lower(), 'correlationId': returned}}
        expected = {'code': 'gateway_error', 'status': 202, 'correlationId': submitted,
                    'detail': 'The Gateway returned an invalid command message ID. The command may have succeeded.'}
        document = {'error': expected}
        _assert_result_contract(document, step, 'result')
        _assert_result_request_binding(document, {'correlationId': submitted}, step, 'result')
        self.assertEqual('<generated>', _mask_result(document, step, 'result')['error']['correlationId'])
        wrong = {'error': dict(expected, correlationId=returned)}
        with self.assertRaisesRegex(VectorError, 'does not preserve the submitted identifier'):
            _assert_result_request_binding(wrong, {'correlationId': submitted}, step, 'result')
        without_correlation = {key: value for key, value in expected.items() if key != 'correlationId'}
        with self.assertRaisesRegex(VectorError, 'must preserve the generated command correlationId'):
            _assert_result_contract({'error': without_correlation}, step, 'result')
        step['envelope']['correlationId'] = submitted
        _assert_result_contract(document, step, 'result')
        with self.assertRaisesRegex(VectorError, 'required Gateway error document differs'):
            _assert_result_contract(wrong, step, 'result')
        self.assertEqual(submitted, _mask_result(document, step, 'result')['error']['correlationId'])

    def test_supported_sdk_errors_are_exact_and_cannot_lose_or_invent_metadata(self):
        from run_loopback import _run_step
        from unittest.mock import Mock
        import copy
        correlation = '01J9MZHXT3RKM0VWXRXGSJDATK'
        cases = [
            (409, {}, {'code': 'gateway_error', 'status': 409, 'detail': 'Conflict'}),
            (409, {'title': ' ', 'detail': ' '}, {'code': 'gateway_error', 'status': 409, 'detail': 'Gateway request failed.'}),
            (304, {}, {'code': 'gateway_error', 'status': 502,
                       'detail': 'Not-modified query response requires projection-backed provenance and a strong ETag.'}),
            (409, {'status': 422, 'title': 'Conflict', 'detail': 'safe conflict', 'reasonCode': 'duplicate',
                   'retryable': False, 'clientAction': 'inspect', 'retryAfter': '25', 'correlationId': correlation},
                  {'code': 'gateway_error', 'status': 422, 'detail': 'safe conflict', 'reason': 'duplicate',
                   'retryable': False, 'clientAction': 'inspect', 'retryAfter': '25', 'correlationId': correlation}),
            (200, {'success': False, 'errorMessage': 'Access denied.', 'correlationId': correlation},
                  {'code': 'gateway_error', 'status': 200, 'detail': 'Access denied.', 'correlationId': correlation}),
            (204, {}, {'code': 'gateway_error', 'status': 204, 'detail': 'Query response body could not be parsed.'}),
        ]
        for status, body, expected in cases:
            step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
            step['scriptedResponse'] = {'statusCode': status, 'body': body, 'echoRequestFields': []}
            step['assertions'] = [{'path': '/error', 'operator': 'equals', 'value': expected}]
            for label in ['CLI', 'MCP']:
                def execute(error):
                    head = Mock()
                    head.cli.return_value = (2, {'error': error})
                    head.mcp.return_value = (True, {'error': error})
                    return _run_step(head, step, 'http://127.0.0.1/', label, verify_assertions=False)[0]
                with self.subTest(status=status, head=label):
                    self.assertEqual({'error': expected}, execute(expected))
                for field in expected:
                    broken = copy.deepcopy(expected)
                    broken.pop(field)
                    with self.subTest(status=status, head=label, missing=field), self.assertRaises(VectorError):
                        execute(broken)
                for field, value in [('reason', 'invented'), ('correlationId', correlation),
                                     ('retryable', False), ('clientAction', 'invented'), ('retryAfter', '25')]:
                    if field not in expected:
                        with self.subTest(status=status, head=label, extra=field), self.assertRaises(VectorError):
                            execute(dict(expected, **{field: value}))

    def test_problem_metadata_precedence_and_blank_or_invalid_values_are_omitted(self):
        from run_loopback import _assert_result_contract
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        step['scriptedResponse'] = {'statusCode': 409, 'echoRequestFields': [], 'body': {
            'detail': 'safe conflict', 'reasonCode': ' ', 'code': 'preferred-code', 'reason': 'fallback',
            'clientAction': ' ', 'retryAfter': '', 'retryable': None, 'correlationId': 'invalid'}}
        expected = {'error': {'code': 'gateway_error', 'status': 409, 'detail': 'safe conflict', 'reason': 'preferred-code'}}
        _assert_result_contract(expected, step, 'result')
        for field, value in [('reason', 'fallback'), ('clientAction', ' '), ('retryAfter', ''),
                             ('retryable', None), ('correlationId', 'invalid')]:
            broken = {'error': dict(expected['error'], **{field: value})}
            with self.subTest(field=field), self.assertRaises(VectorError):
                _assert_result_contract(broken, step, 'result')


class RetainedFailureEvidenceTests(unittest.TestCase):
    def test_discovery_retains_diagnostics_before_a_head_fails(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog

        def cli(args, *, diagnostics):
            self.assertEqual(['modules', '--strict'], args)
            diagnostics.append('CLI discovery diagnostic')
            return 0, {'modules': []}

        def mcp(tool, arguments, *, diagnostics):
            self.assertEqual(('list_modules', {}), (tool, arguments))
            diagnostics.append('MCP discovery diagnostic')
            raise VectorError('MCP discovery failed')

        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15, cli=cli, mcp=mcp)
        malformed = subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}')
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback.subprocess.run', return_value=malformed):
            output = Path(directory)
            with self.assertRaisesRegex(VectorError, 'MCP discovery failed'):
                run_catalog(Path('Host.dll'), [], evidence_dir=output)
            for label in ('CLI', 'MCP'):
                receipt = json.loads((output / f'discovery.modules.{label}.json').read_text())
                self.assertEqual({'probe': 'list_modules', 'stderr': [f'{label} discovery diagnostic']}, receipt)

    def test_failing_head_retains_full_document_and_captured_request(self):
        import copy
        import subprocess
        from unittest.mock import Mock, MagicMock
        from run_loopback import run_catalog
        source = HERE / 'sample-query.json'
        step = json.loads(source.read_text())['invocation']
        request = {'method': 'POST', 'path': '/api/v1/queries', 'body': copy.deepcopy(step['expectedGateway']['body'])}
        healthy = {'operation': step['operation'], 'tenant': 'sample-tenant', 'document': {'title': 'Conformance item'}}
        broken = {'operation': step['operation'], 'tenant': 'sample-tenant', 'document': {'title': 'broken', 'all': [False, None, 3]}}
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': step['operation'], 'kind': 'read'}]}
        described = {'name': step['operation']}
        for failing, inconsistent in [('CLI', False), ('MCP', False), ('CLI', True), ('MCP', True)]:
            head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)

            def replies(label, values):
                remaining = iter(values)

                def reply(*args, diagnostics=None):
                    if diagnostics is not None:
                        diagnostics.append(f'{label} diagnostic\n')
                    return next(remaining)

                return reply

            head.cli.side_effect = replies('CLI', [(0, modules), (0, listed), (0, described),
                (2 if failing == 'CLI' and inconsistent else 0, broken if failing == 'CLI' else healthy)])
            head.mcp.side_effect = replies('MCP', [(False, modules), (False, listed), (False, described), (inconsistent, broken)])
            gateway = MagicMock()
            gateway.__enter__.return_value = gateway
            gateway.captured = [request]
            gateway.assert_consumed = Mock()
            with tempfile.TemporaryDirectory() as directory, \
                    patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                    patch('run_loopback._manifest_operations', return_value={step['operation']: 'query'}), \
                    patch('run_loopback._manifest_shapes', return_value={step['operation']: 'opaque-shape'}), \
                    patch('run_loopback._preflight_vectors'), patch('run_loopback.HeadProcess', return_value=head), \
                    patch('run_loopback.ReplayGateway', return_value=gateway), \
                    patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
                output = Path(directory)
                with self.subTest(head=failing, inconsistent=inconsistent), self.assertRaisesRegex(VectorError, 'inconsistent' if inconsistent else '/document: required result'):
                    run_catalog(Path('Host.dll'), [(Path('module.nupkg'), ('Sample.Contracts', '1.0.0'), [source])], evidence_dir=output)
                retained = json.loads((output / f"{step['operation']}.{failing}.json").read_text())
                self.assertEqual({'source': str(source), 'documents': [broken], 'requests': [request],
                                  'stderr': [f'{failing} diagnostic\n']}, retained)

    def test_process_diagnostics_are_redacted_and_large_stderr_is_drained_and_bounded(self):
        from run_loopback import HeadProcess, STDERR_LIMIT, _stderr_diagnostic

        program = '''
import json
import sys

diagnostic = 'startup\\nAuthorization: Bearer synthetic-replay-value\\n'
if '--large' in sys.argv:
    diagnostic += 'x' * (128 * 1024)
sys.stderr.write(diagnostic)
sys.stderr.flush()
if sys.argv[1] != 'mcp':
    print(json.dumps({'ok': True}))
else:
    for line in sys.stdin:
        request = json.loads(line)
        if 'id' not in request:
            continue
        result = {'structuredContent': {'ok': True}, 'content': [{'text': '{"ok":true}'}]}
        print(json.dumps({'jsonrpc': '2.0', 'id': request['id'], 'result': result}), flush=True)
'''
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'head.py'
            source.write_text(program)
            head = HeadProcess(Path('unused.dll'), directory, 5)
            with patch.object(head, '_base', return_value=[sys.executable, str(source)]):
                cli_diagnostics, mcp_diagnostics = [], []
                self.assertEqual((0, {'ok': True}), head.cli(['query'], diagnostics=cli_diagnostics))
                self.assertEqual((False, {'ok': True}), head.mcp('run_query', {}, diagnostics=mcp_diagnostics))
            with patch('run_loopback._stderr_diagnostic', wraps=_stderr_diagnostic) as retained:
                with patch.object(head, '_base', return_value=[sys.executable, str(source), 'query', '--large']):
                    self.assertEqual((0, {'ok': True}), head.cli(['query'], diagnostics=cli_diagnostics))
                with patch.object(head, '_base', return_value=[sys.executable, str(source), 'mcp', '--large']):
                    self.assertEqual((False, {'ok': True}), head.mcp('run_query', {}, diagnostics=mcp_diagnostics))
            self.assertEqual([STDERR_LIMIT + 1, STDERR_LIMIT + 1], [len(call.args[0]) for call in retained.call_args_list])

        expected = 'startup\nAuthorization: Bearer [REDACTED]\n'
        self.assertEqual([expected, '[stderr omitted: exceeds 64 KiB]'], cli_diagnostics)
        self.assertEqual(cli_diagnostics, mcp_diagnostics)

    def test_cli_retains_invalid_stderr_bytes_and_partial_timeout_diagnostics(self):
        import subprocess
        from run_loopback import HeadProcess

        with tempfile.TemporaryDirectory() as directory:
            diagnostics = []
            head = HeadProcess(Path('unused.dll'), directory, 5)
            def output(command, *, stderr, **_):
                stderr.write(b'capture \xff\n')
                return subprocess.CompletedProcess(command, 0, b'{"ok":true}')

            def expires(command, *, stderr, **_):
                stderr.write(b'Authorization: Bearer timeout-value\n')
                raise subprocess.TimeoutExpired(command, 5)

            with patch('run_loopback.subprocess.run', side_effect=output):
                self.assertEqual((0, {'ok': True}), head.cli(['query'], diagnostics=diagnostics))
            with patch('run_loopback.subprocess.run', side_effect=expires), self.assertRaises(subprocess.TimeoutExpired):
                head.cli(['query'], diagnostics=diagnostics)
        self.assertEqual(['capture \ufffd\n', 'Authorization: Bearer [REDACTED]\n'], diagnostics)

    def test_standalone_replay_refuses_an_evidence_directory_with_existing_observations(self):
        from run_loopback import run

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            existing = output / 'sample.get-item.CLI.json'
            existing.write_text('prior observation')
            with patch('run_loopback.run_catalog') as catalog, self.assertRaisesRegex(VectorError, 'empty evidence directory'):
                run(Path('Host.dll'), Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [], evidence_dir=output)
            catalog.assert_not_called()
            self.assertEqual('prior observation', existing.read_text())

    def test_reused_generated_request_ids_fail_before_masking_can_hide_them(self):
        from run_loopback import _assert_fresh_message
        step = json.loads((HERE / 'sample-command.json').read_text())['invocation']
        request = {'body': {'messageId': '01J9MZHXT3RKM0VWXRXGSJDATP'}}
        seen = set()
        _assert_fresh_message(request, step, seen, 'CLI first')
        with self.assertRaisesRegex(VectorError, 'reused across distinct calls'):
            _assert_fresh_message(request, step, seen, 'MCP second')


class ReplaySchedulingTests(unittest.TestCase):
    def test_later_worker_failure_stops_refill_even_when_the_first_is_pending(self):
        from concurrent.futures import Future
        from unittest.mock import MagicMock, Mock, call
        from run_loopback import _replay_all

        first, second, third = map(Path, ('first.json', 'second.json', 'third.json'))
        pending, failed = Future(), Future()
        failed.set_exception(VectorError('second host stopped'))
        pool = MagicMock()
        worker = pool.return_value.__enter__.return_value
        worker.submit.side_effect = [pending, failed]
        replay = Mock()
        with patch('run_loopback.ThreadPoolExecutor', pool), patch('run_loopback.REPLAY_WORKERS', 2):
            with self.assertRaisesRegex(VectorError, 'second host stopped'):
                _replay_all([first, second, third], replay)
        self.assertEqual([call(replay, first), call(replay, second)], worker.submit.call_args_list)
        self.assertFalse(pending.done())
        pool.return_value.__exit__.assert_called_once()


class GeneratedMessageReuseExecutionTests(unittest.TestCase):
    def test_matching_heads_cannot_return_an_identifier_different_from_the_captured_request(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        vector = json.loads((HERE / 'sample-command.json').read_text())
        vector['prerequisites'], vector['postconditions'] = [], []
        step = vector['invocation']
        state = {'gateway': None, 'counter': 0}
        observed = []

        class Gateway:
            url = 'http://unused.invalid/'
            def __init__(self, steps):
                self.steps, self.captured = steps, []
            def __enter__(self):
                state['gateway'] = self
                return self
            def __exit__(self, *_):
                pass
            def assert_consumed(self, location):
                if len(self.captured) != len(self.steps):
                    raise AssertionError(location)

        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': step['operation'], 'kind': 'write'}]}
        def execute(payload):
            if payload == '{invalid':
                return 2, {'error': {'code': 'validation_failed', 'operation': step['operation'],
                    'violations': [{'path': '/', 'message': 'The payload must be valid JSON without duplicate properties.'}]}}
            gateway = state['gateway']
            script = gateway.steps[len(gateway.captured)]
            state['counter'] += 1
            body = dict(step['expectedGateway']['body'], messageId=f"{state['counter']:026d}")
            gateway.captured.append({'method': 'POST', 'path': '/api/v1/commands', 'body': body})
            if script['scriptedResponse']['statusCode'] == 503:
                return 2, {'error': {'code': 'gateway_error', 'status': 503, 'detail': 'scripted Gateway failure'}}
            document = {'operation': step['operation'], 'tenant': step['envelope']['tenant'],
                'aggregateId': body['aggregateId'], 'status': 'accepted',
                'messageId': '01J9MZHXT3RKM0VWXRXGSJDATP', 'correlationId': body['correlationId'],
                'idempotencyKey': body['idempotencyKey'], 'result': {'accepted': True}}
            observed.append(document)
            return 0, document
        def cli(args, *unused):
            if args[0] == 'modules': return 0, modules
            if args[0] == 'operations': return 0, listed
            if args[0] == 'describe': return 0, {'name': step['operation']}
            return execute(args[args.index('--payload') + 1])
        def mcp(tool, args, *unused):
            if tool == 'list_modules': return False, modules
            if tool == 'list_operations': return False, listed
            if tool == 'describe_operation': return False, {'name': step['operation']}
            code, document = execute(args['payload'])
            return code == 2, document
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect, head.mcp.side_effect = cli, mcp
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'wrong-identifier.vector.json'
            source.write_text(json.dumps(vector))
            with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                    patch('run_loopback._manifest_operations', return_value={step['operation']: 'command'}), \
                    patch('run_loopback._manifest_shapes', return_value={step['operation']: 'opaque-shape'}), \
                    patch('run_loopback._preflight_vectors'), patch('run_loopback.HeadProcess', return_value=head), \
                    patch('run_loopback.ReplayGateway', Gateway), \
                    patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
                with self.assertRaisesRegex(VectorError, 'result does not preserve the submitted/returned identifier'):
                    run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [source])])
        self.assertEqual(2, len(observed))
        self.assertEqual(observed[0], observed[1])

    def test_two_real_runner_calls_cannot_reuse_a_generated_request_message(self):
        import copy
        import subprocess
        from unittest.mock import Mock, MagicMock
        from run_loopback import run_catalog
        vector = json.loads((HERE / 'sample-rename.json').read_text())
        step = vector['invocation']
        vector['prerequisites'] = [copy.deepcopy(step)]
        message = '01J9MZHXT3RKM0VWXRXGSJDATP'
        body = copy.deepcopy(step['expectedGateway']['body'])
        body.update(messageId=message, correlationId=message)
        request = {'method': 'POST', 'path': '/api/v1/commands', 'body': body}
        document = {'operation': step['operation'], 'tenant': step['envelope']['tenant'],
                    'aggregateId': body['aggregateId'], 'status': 'accepted',
                    'messageId': message, 'correlationId': message}
        if step['scriptedResponse']['body'].get('resultPayload') is not None:
            document['result'] = step['scriptedResponse']['body']['resultPayload']
        gateway = MagicMock()
        gateway.__enter__.return_value = gateway
        gateway.captured = []
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': step['operation'], 'kind': 'write'}]}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        def cli(args, *unused):
            if args[0] == 'modules':
                return 0, modules
            if args[0] == 'operations':
                return 0, listed
            if args[0] == 'describe':
                return 0, {'name': step['operation']}
            gateway.captured.append(copy.deepcopy(request))
            return 0, copy.deepcopy(document)
        head.cli.side_effect = cli
        head.mcp.side_effect = [(False, modules), (False, listed), (False, {'name': step['operation']})]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'rename.vector.json'
            source.write_text(json.dumps(vector))
            with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                    patch('run_loopback._manifest_operations', return_value={step['operation']: 'command'}), \
                    patch('run_loopback._manifest_shapes', return_value={step['operation']: 'opaque-shape'}), \
                    patch('run_loopback._preflight_vectors'), patch('run_loopback.HeadProcess', return_value=head), \
                    patch('run_loopback.ReplayGateway', return_value=gateway), \
                    patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
                with self.assertRaisesRegex(VectorError, 'reused across distinct calls'):
                    run_catalog(Path('Host.dll'), [(Path('module.nupkg'), ('Sample.Contracts', '1.0.0'), [source])])
            self.assertEqual([request, request], gateway.captured)

    def test_two_concurrent_vectors_cannot_reuse_a_generated_request_message(self):
        from concurrent.futures import wait
        import subprocess
        from unittest.mock import Mock
        from run_loopback import _assert_fresh_message, run_catalog

        first, second = 'sample.rename-item', 'sample.create-item'
        operations = {first: 'command', second: 'command'}
        listings = {'modules': {'modules': [{'name': 'sample'}]},
                    'operations': {'operations': [{'name': name, 'kind': 'write'} for name in operations]}}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)

        def cli(args, **_):
            if args[0] == 'describe':
                return 0, {'name': args[1]}
            return 0, listings[args[0]]

        def mcp(tool, args, **_):
            if tool == 'describe_operation':
                return False, {'name': args['operation']}
            return False, listings[tool.removeprefix('list_')]

        head.cli.side_effect = cli
        head.mcp.side_effect = mcp
        first_inside = threading.Event()
        second_waiting = threading.Event()
        observed_failure = threading.Event()
        lock = threading.Lock()
        message = '01J9MZHXT3RKM0VWXRXGSJDATP'

        class ObservedLock:
            def __enter__(self):
                if not lock.acquire(blocking=False):
                    second_waiting.set()
                    lock.acquire()

            def __exit__(self, *_):
                lock.release()

        class Gateway:
            def __init__(self, _):
                self.captured = []
                self.url = self

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def assert_consumed(self, _):
                stop_after_registration()

        def stop_after_registration():
            # The successful registration worker may advance while the other
            # still raises. Let the scheduler observe that worker's failure
            # before ending the successful worker's fixture early.
            self.assertTrue(observed_failure.wait(10), 'The scheduler must observe the colliding worker.')
            raise AssertionError('Fixture stops after the first command in each vector.')

        def run_step(_head, step, gateway, _label, **_):
            if step['kind'] != 'command':
                stop_after_registration()
            if step['operation'] == first:
                self.assertTrue(first_inside.wait(10), 'The other vector must enter message registration first.')
            gateway.captured.append({'body': {'messageId': message}})

        def check_message(request, step, seen, location):
            if step['operation'] == second:
                first_inside.set()
                self.assertTrue(second_waiting.wait(10), 'Both workers must contend for the registration lock.')
            elif not second_waiting.is_set():
                second_waiting.set()
                self.fail('Two workers entered message registration at the same time.')
            _assert_fresh_message(request, step, seen, location)

        def wait_for_failed_worker(*args, **kwargs):
            completed = wait(*args, **kwargs)
            observed_failure.set()
            return completed

        malformed = subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', return_value=operations), \
                patch('run_loopback._manifest_shapes', return_value=dict.fromkeys(operations, 'opaque-shape')), \
                patch('run_loopback._preflight_vectors'), patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback.ReplayGateway', Gateway), patch('run_loopback._run_step', side_effect=run_step), \
                patch('run_loopback._assert_fresh_message', side_effect=check_message), patch('run_loopback.Lock', ObservedLock), \
                patch('run_loopback.wait', side_effect=wait_for_failed_worker), \
                patch('run_loopback.subprocess.run', return_value=malformed), \
                self.assertRaisesRegex(VectorError, r'sample-rename\.json:CLI/steps/0/messageId: .*reused'):
            run_catalog(Path('Host.dll'), [(Path('module.nupkg'), ('Sample.Contracts', '1.0.0'),
                                          [HERE / 'sample-rename.json', HERE / 'sample-command.json'])])


class ReceiptModuleBindingTests(unittest.TestCase):
    def test_a_receipt_label_cannot_replace_the_package_discovered_module(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        modules = {'modules': [{'name': 'sample'}]}
        operations = {'operations': [{'name': 'sample.get-item', 'kind': 'read'}]}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, operations)]
        head.mcp.side_effect = [(False, modules), (False, operations)]
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', return_value={'sample.get-item': 'query'}), \
                patch('run_loopback._manifest_shapes', return_value={'sample.get-item': 'opaque-shape'}), \
                patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._preflight_vectors') as preflight, patch('run_loopback.ReplayGateway') as gateway, \
                patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
            with self.assertRaisesRegex(VectorError, "receipt module 'tenants' differs from discovered module"):
                run_catalog(Path('Host.dll'), [(Path('module.nupkg'), ('Sample.Contracts', '1.0.0'), [HERE / 'sample-query.json'])],
                            expected_modules={'Sample.Contracts': 'tenants'})
        preflight.assert_not_called()
        gateway.assert_not_called()


class ShapeCoverageReplayTests(unittest.TestCase):
    def test_manifest_shapes_reach_the_validator_and_an_uncovered_shape_stops_replay(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        modules = {'modules': [{'name': 'sample'}]}
        operations = {'operations': [{'name': 'sample.get-item', 'kind': 'read'}, {'name': 'sample.other', 'kind': 'write'}]}
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, operations)]
        head.mcp.side_effect = [(False, modules), (False, operations)]
        shapes = {'sample.get-item': 'covered', 'sample.other': 'uncovered'}
        finding = "sample: Operation Shape 'uncovered' has no approved vector (operations: sample.other)."
        calls = []

        def validate(paths, artifact, package, expected_shapes=None, reports=None):
            calls.append(expected_shapes)
            if expected_shapes is None:
                reports.append('vector version report')
                return []
            return [finding]
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', side_effect=validate), \
                patch('run_loopback._manifest_operations', return_value={'sample.get-item': 'query', 'sample.other': 'command'}), \
                patch('run_loopback._manifest_shapes', return_value=shapes), \
                patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._preflight_vectors') as preflight, patch('run_loopback.ReplayGateway') as gateway, \
                patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')), \
                redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(VectorError) as failure:
                run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [HERE / 'sample-query.json'])])
        self.assertEqual(finding, str(failure.exception))
        self.assertEqual([None, shapes], calls)
        self.assertEqual('reported: vector version report\n', stderr.getvalue())
        preflight.assert_not_called()
        gateway.assert_not_called()

    def test_manifest_shapes_require_a_shape_for_every_flagged_operation(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import _manifest_shapes
        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        operation = {'name': 'sample.get-item', 'kind': 'query', 'shape': 'opaque-key'}
        def manifest(operations):
            return subprocess.CompletedProcess([], 0, json.dumps([{'packageId': 'Sample.Contracts', 'operations': operations}]), '')
        with patch('run_loopback.subprocess.run', return_value=manifest([operation])):
            self.assertEqual({'sample.get-item': 'opaque-key'}, _manifest_shapes(head, 'sample.CONTRACTS'))
        for broken in [{'name': 'sample.get-item', 'kind': 'query'}, dict(operation, shape=''), dict(operation, shape=None)]:
            with self.subTest(operation=broken), patch('run_loopback.subprocess.run', return_value=manifest([broken])):
                with self.assertRaises(VectorError) as failure:
                    _manifest_shapes(head, 'Sample.Contracts')
                self.assertEqual('test host flagged manifest omits an Operation Shape for Sample.Contracts', str(failure.exception))


class GeneratedErrorCorrelationTests(unittest.TestCase):
    def test_valid_command_204_completes_runner_without_inventing_error_correlation(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import run_catalog
        for supplied, reuse_503 in [(False, False), (True, False), (False, True), (True, True)]:
            vector = json.loads((HERE / 'sample-rename.json').read_text())
            vector['prerequisites'], vector['postconditions'] = [], []
            step = vector['invocation']
            if supplied:
                step['envelope']['correlationId'] = '01J9MZHXT3RKM0VWXRXGSJDATK'
                step['expectedGateway']['body']['correlationId'] = step['envelope']['correlationId']
                step['expectedGateway']['maskGenerated'].remove('/correlationId')
            step['scriptedResponse']['statusCode'] = 204
            step['assertions'] = [{'path': '/error/detail', 'operator': 'equals',
                                   'value': 'Command response body could not be parsed.'}]
            modules = {'modules': [{'name': 'sample'}]}
            listed = {'operations': [{'name': step['operation'], 'kind': 'write'}]}
            state = {'gateway': None, 'counter': 0, 'normal_message': None}

            class Gateway:
                url = 'http://unused.invalid/'
                def __init__(self, steps):
                    self.steps, self.captured = steps, []
                def __enter__(self):
                    state['gateway'] = self
                    return self
                def __exit__(self, *_):
                    pass
                def assert_consumed(self, location):
                    if len(self.captured) != len(self.steps):
                        raise AssertionError(location)

            def execute(payload):
                if payload == '{invalid':
                    return 2, {'error': {'code': 'validation_failed', 'operation': step['operation'],
                                        'violations': [{'path': '/', 'message': 'The payload must be valid JSON without duplicate properties.'}]}}
                gateway = state['gateway']
                script = gateway.steps[len(gateway.captured)]
                state['counter'] += 1
                message = f"{state['counter']:026d}"
                status = script['scriptedResponse']['statusCode']
                if status == 503 and reuse_503:
                    message = state['normal_message']
                elif state['normal_message'] is None:
                    state['normal_message'] = message
                body = copy.deepcopy(step['expectedGateway']['body'])
                body.update(messageId=message, correlationId=step['envelope'].get('correlationId', message))
                gateway.captured.append({'method': 'POST', 'path': '/api/v1/commands', 'body': body})
                return 2, {'error': {'code': 'gateway_error', 'status': status, 'detail':
                                    'Command response body could not be parsed.' if status == 204 else 'scripted Gateway failure'}}

            def cli(args, *unused, diagnostics=None):
                if diagnostics is not None:
                    diagnostics.append(f'CLI {args[0]} diagnostic')
                if args[0] == 'modules': return 0, modules
                if args[0] == 'operations': return 0, listed
                if args[0] == 'describe': return 0, {'name': step['operation']}
                return execute(args[args.index('--payload') + 1])

            def mcp(tool, args, *unused, diagnostics=None):
                if diagnostics is not None:
                    diagnostics.append(f'MCP {tool} diagnostic')
                if tool == 'list_modules': return False, modules
                if tool == 'list_operations': return False, listed
                if tool == 'describe_operation': return False, {'name': step['operation']}
                code, document = execute(args['payload'])
                return code == 2, document

            head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
            head.cli.side_effect, head.mcp.side_effect = cli, mcp

            def validate(paths, artifact, package, shapes=None, reports=None):
                if reports is not None:
                    reports.append('vector version report')
                return []
            with tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / 'command-204.vector.json'
                evidence = Path(directory) / 'observations'
                source.write_text(json.dumps(vector))
                with self.subTest(supplied=supplied, reuse_503=reuse_503), patch('run_loopback._verify_artifact_in_host'), \
                        patch('run_loopback.validate_vectors', side_effect=validate), redirect_stderr(io.StringIO()) as stderr, \
                        patch('run_loopback._manifest_operations', return_value={step['operation']: 'command'}), \
                        patch('run_loopback._manifest_shapes', return_value={step['operation']: 'opaque-shape'}), \
                        patch('run_loopback.HeadProcess', return_value=head), \
                        patch('run_loopback._preflight_vectors'), patch('run_loopback.ReplayGateway', Gateway), \
                        patch('run_loopback.subprocess.run', return_value=subprocess.CompletedProcess([], 2, '{"error":{"code":"invalid_arguments"}}', '')):
                    if reuse_503:
                        with self.assertRaisesRegex(VectorError, 'gateway-error/messageId:.*reused across distinct calls'):
                            run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [source])],
                                        evidence_dir=evidence)
                    else:
                        self.assertEqual({'modules': ['sample'], 'packageModules': {'Sample.Contracts': ['sample']},
                                          'reported': ['vector version report']}, run_catalog(Path('Host.dll'), [
                            (Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [source])], evidence_dir=evidence))
                    self.assertEqual('reported: vector version report\n', stderr.getvalue())
                for label, calls in [('CLI', ('modules', 'operations', 'describe', 'send')),
                                     ('MCP', ('list_modules', 'list_operations', 'describe_operation', 'send_command'))]:
                    receipts = [f'discovery.modules.{label}', f'discovery.operations.0.{label}',
                                f'{step["operation"]}.{label}.describe', f'{step["operation"]}.{label}.malformed-payload']
                    for name, call in zip(receipts, calls, strict=True):
                        observed = json.loads((evidence / f'{name}.json').read_text())
                        self.assertEqual([f'{label} {call} diagnostic'], observed['stderr'])

    def test_error_masks_only_a_generated_echo_and_preserves_a_supplied_correlation(self):
        from run_loopback import _assert_result_contract, _assert_result_request_binding
        step = json.loads((HERE / 'sample-rename.json').read_text())['invocation']
        message = '01J9MZHXT3RKM0VWXRXGSJDATP'
        step['scriptedResponse'] = {'statusCode': 409, 'body': {'detail': 'conflict'}, 'echoRequestFields': ['correlationId']}
        document = {'error': {'code': 'gateway_error', 'status': 409, 'detail': 'conflict', 'correlationId': message}}
        _assert_result_contract(document, step, 'result')
        _assert_result_request_binding(document, {'correlationId': message}, step, 'result')
        self.assertEqual('<generated>', _mask_result(document, step, 'result')['error']['correlationId'])
        step['envelope']['correlationId'] = message
        self.assertEqual(message, _mask_result(document, step, 'result')['error']['correlationId'])
        step['envelope'].pop('correlationId')
        step['scriptedResponse']['echoRequestFields'] = []
        step['scriptedResponse']['body']['correlationId'] = message
        self.assertEqual(message, _mask_result(document, step, 'result')['error']['correlationId'])

    def test_expected_error_correlation_still_cannot_be_missing_or_wrong(self):
        from run_loopback import _assert_result_contract, _assert_result_request_binding
        step = json.loads((HERE / 'sample-rename.json').read_text())['invocation']
        step['scriptedResponse'] = {'statusCode': 409, 'body': {'detail': 'conflict'}, 'echoRequestFields': ['correlationId']}
        expected = '01J9MZHXT3RKM0VWXRXGSJDATP'
        with self.assertRaisesRegex(VectorError, 'required echoed Gateway correlationId'):
            _assert_result_contract({'error': {'code': 'gateway_error', 'status': 409, 'detail': 'conflict'}}, step, 'result')
        wrong = {'error': {'code': 'gateway_error', 'status': 409, 'detail': 'conflict',
                           'correlationId': '01J9MZHXT3RKM0VWXRXGSJDATK'}}
        with self.assertRaisesRegex(VectorError, 'does not preserve the submitted identifier'):
            _assert_result_request_binding(wrong, {'correlationId': expected}, step, 'result')


class SdkTypedResponseTests(unittest.TestCase):
    def test_quoted_integer_signs_and_leading_zeroes_follow_the_sdk(self):
        from run_loopback import _sdk_response
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        for value, expected in [('+7', 7), ('007', 7), ('-0', 0), ('+0007', 7), ('-7', -7),
                                ('0' * 5000 + '7', 7), ('+' + '0' * 5000 + '7', 7),
                                ('-' + '0' * 5000 + '7', -7), ('-' + '0' * 5000, 0)]:
            step['scriptedResponse']['body']['metadata'] = {'paging': {'pageSize': value, 'offset': value, 'totalCount': value}}
            with self.subTest(value=value):
                self.assertEqual({'pageSize': expected, 'offset': expected, 'totalCount': expected}, _sdk_response(step)['paging'])
        for field, bits in [('pageSize', 32), ('offset', 32), ('totalCount', 64)]:
            for boundary in [-(2 ** (bits - 1)) - 1, -(2 ** (bits - 1)), 2 ** (bits - 1) - 1, 2 ** (bits - 1)]:
                value = ('-' if boundary < 0 else '+') + '0' * 5000 + str(abs(boundary))
                step['scriptedResponse']['body']['metadata'] = {'paging': {field: value}}
                with self.subTest(field=field, boundary=boundary):
                    response = _sdk_response(step)
                    if -(2 ** (bits - 1)) <= boundary < 2 ** (bits - 1):
                        self.assertEqual(boundary, response['paging'][field])
                    else:
                        self.assertIsNone(response)
        for value in [' 7', '7 ', '7.0', '7e0', '+', '--7']:
            step['scriptedResponse']['body']['metadata'] = {'paging': {'pageSize': value}}
            with self.subTest(value=value):
                self.assertIsNone(_sdk_response(step))

    def test_served_at_uses_the_sdk_calendar_timestamp_grammar(self):
        from run_loopback import _sdk_response
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        valid = ['2026-10-22', '2026-10-22T12:34', '2026-10-22T12:34Z',
                 '2026-10-22T12:34:56Z', '2026-10-22T12:34:56.1234567890123456+02:00',
                 '2026-10-22T12:34:56.Z', '2026-10-22T12:34:56.+02:00',
                 '2026-10-22T12:34:56', '2026-10-22T12:34:56+14:00']
        invalid = ['2026-W43-4T12:34:56Z', '2026-10-22 12:34:56Z', '2026-10-22T12:34:56,5Z',
                   '2026-10-22t12:34:56z', '2026-10-22T12:34:56.12345678901234567Z',
                   '2026-10-22T12:34:56+14:01', '2026-10-22T12:34:56+00:60', '2026-02-30T12:34:56Z']
        for value in valid + invalid:
            step['scriptedResponse']['body']['metadata'] = {'servedAt': value}
            with self.subTest(value=value):
                self.assertEqual(value in valid, _sdk_response(step) is not None)

    def test_case_variants_validate_each_typed_value_in_input_order(self):
        from run_loopback import _sdk_response
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        base = {'correlationId': '01J9MZHXT3RKM0VWXRXGSJDATK', 'payload': None}
        invalid = [dict(base, success='true', Success=True),
                   dict(base, correlationId=False, CorrelationId=base['correlationId']),
                   dict(base, metadata={'servedAt': 'not a date', 'ServedAt': '2026-10-22T12:34:56Z'}),
                   dict(base, metadata={'paging': {'pageSize': 'bad', 'PageSize': 7}})]
        for body in invalid:
            step['scriptedResponse']['body'] = body
            with self.subTest(body=body):
                self.assertIsNone(_sdk_response(step))
        step['scriptedResponse']['body'] = dict(base, success=False, Success=True)
        self.assertTrue(_sdk_response(step)['success'])
        step['scriptedResponse']['body'] = dict(base, **{'ſuccess': False})
        self.assertTrue(_sdk_response(step)['success'])

    def test_missing_payload_and_invalid_problem_status_preserve_actual_internal_errors(self):
        from run_loopback import _assert_result_contract
        step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
        step['scriptedResponse']['body'] = {'correlationId': '01J9MZHXT3RKM0VWXRXGSJDATK'}
        for head, message in [('CLI', 'The CLI action failed.'), ('MCP', 'MCP tool invocation failed.')]:
            with self.subTest(head=head):
                _assert_result_contract({'error': {'code': 'internal_error', 'message': message}}, step, 'result', head=head)
                with self.assertRaises(VectorError):
                    _assert_result_contract({'operation': step['operation'], 'tenant': 'sample-tenant', 'document': None}, step, 'result', head=head)
        step['scriptedResponse']['body']['payload'] = None
        _assert_result_contract({'operation': step['operation'], 'tenant': 'sample-tenant', 'document': None}, step, 'result')
        for status in ['422', None, True]:
            step['scriptedResponse'] = {'statusCode': 503, 'body': {'status': status, 'detail': 'bad status'}, 'echoRequestFields': []}
            with self.subTest(status=status):
                _assert_result_contract({'error': {'code': 'internal_error', 'message': 'Operation execution failed.'}}, step, 'result')
                with self.assertRaises(VectorError):
                    _assert_result_contract({'error': {'code': 'gateway_error', 'status': 503, 'detail': 'bad status'}}, step, 'result')

    def test_query_defaults_case_insensitive_properties_and_typed_paging_preserve_payload(self):
        from run_loopback import _assert_result_contract
        opaque = {'MixedCase': [True, 1], 'payload': {'SUCCESS': 'true'}}
        correlation = '01J9MZHXT3RKM0VWXRXGSJDATK'
        cases = [
            ({'correlationId': correlation, 'payload': opaque}, None),
            ({'CORRELATIONID': correlation, 'PAYLOAD': opaque, 'SUCCESS': True,
              'METADATA': {'PAGING': {'PAGESIZE': 7, 'OFFSET': None, 'unknown': True}}}, {'pageSize': 7}),
            ({'correlationId': correlation, 'payload': opaque, 'metadata': {'paging': {
                'pageSize': '7', 'offset': '2', 'totalCount': '3', 'hasMore': False,
                'nextCursor': None, 'unknown': 99}}}, {'pageSize': 7, 'offset': 2, 'totalCount': 3, 'hasMore': False}),
        ]
        for body, paging in cases:
            step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
            step['scriptedResponse']['body'] = body
            document = {'operation': step['operation'], 'tenant': 'sample-tenant', 'document': opaque}
            if paging is not None: document['paging'] = paging
            with self.subTest(body=body):
                _assert_result_contract(document, step, 'result')
                broken = copy.deepcopy(document)
                broken['document']['MixedCase'][0] = 1
                with self.assertRaisesRegex(VectorError, '/document: required result'):
                    _assert_result_contract(broken, step, 'result')

    def test_typed_and_depth_parse_failures_require_exact_errors_instead_of_success_or_correlation(self):
        from run_loopback import _assert_result_contract
        correlation = '01J9MZHXT3RKM0VWXRXGSJDATK'
        base = {'correlationId': correlation, 'payload': {'title': 'Conformance item'}}
        nested = 0
        for _ in range(64): nested = {'nested': nested}
        bodies = [dict(base, success='true'), dict(base, success=None),
                  dict(base, metadata={'paging': []}), dict(base, metadata=[]),
                  dict(base, metadata={'paging': {'pageSize': True}}),
                  dict(base, metadata={'paging': {'pageSize': 1.0}}),
                  dict(base, metadata={'paging': {'pageSize': 2147483648}}),
                  dict(base, ignored=nested)]
        for body in bodies:
            step = json.loads((HERE / 'sample-query.json').read_text())['invocation']
            step['scriptedResponse']['body'] = body
            expected = {'error': {'code': 'gateway_error', 'status': 200,
                                  'detail': 'Query response body could not be parsed.'}}
            with self.subTest(body=body):
                _assert_result_contract(expected, step, 'result')
                with self.assertRaises(VectorError):
                    _assert_result_contract({'operation': step['operation'], 'tenant': 'sample-tenant',
                                             'document': base['payload']}, step, 'result')
                with self.assertRaises(VectorError):
                    _assert_result_contract({'error': dict(expected['error'], correlationId=correlation)}, step, 'result')
        step['scriptedResponse']['body'] = dict(base, ignored=nested['nested'])
        _assert_result_contract({'operation': step['operation'], 'tenant': 'sample-tenant',
                                 'document': base['payload']}, step, 'depth64')

    def test_command_result_properties_are_case_insensitive_but_result_payload_is_opaque(self):
        from run_loopback import _assert_result_contract, _assert_result_request_binding
        step = json.loads((HERE / 'sample-command.json').read_text())['invocation']
        message = '01J9MZHXT3RKM0VWXRXGSJDATP'
        opaque = {'MixedCase': [False, 0], 'RESULTPAYLOAD': {'Success': 'true'}}
        step['scriptedResponse']['body'] = {'MESSAGEID': message, 'RESULTPAYLOAD': opaque}
        step['scriptedResponse']['echoRequestFields'] = ['correlationId']
        document = {'operation': step['operation'], 'tenant': 'sample-tenant',
                    'aggregateId': step['expectedGateway']['body']['aggregateId'], 'status': 'accepted',
                    'messageId': message, 'correlationId': step['envelope']['correlationId'],
                    'idempotencyKey': step['envelope']['idempotencyKey'], 'result': opaque}
        _assert_result_contract(document, step, 'result')
        _assert_result_request_binding(document, {'messageId': '01J9MZHXT3RKM0VWXRXGSJDATM',
                                                 'correlationId': step['envelope']['correlationId']}, step, 'result')
        self.assertEqual(message, _mask_result(document, step, 'result')['messageId'])





class McpInvocationBudgetTests(unittest.TestCase):
    def test_initialize_and_tool_call_share_one_absolute_budget(self):
        import io
        from types import SimpleNamespace
        from unittest.mock import Mock
        from run_loopback import _JsonRpcClient
        tick = [0.0]
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=Mock())
        process.stdout.fileno.return_value = 7
        replies = iter([{'jsonrpc': '2.0', 'id': 1, 'result': {}}, {'jsonrpc': '2.0', 'id': 2, 'result': {}}])
        def read(*_):
            tick[0] += .6
            return (json.dumps(next(replies)) + '\n').encode()
        with patch('run_loopback.time.monotonic', side_effect=lambda: tick[0]), \
                patch('run_loopback.select.select', return_value=([process.stdout], [], [])), \
                patch('run_loopback.os.read', side_effect=read):
            client = _JsonRpcClient(process, 1)
            client.request('initialize', {})
            with self.assertRaisesRegex(VectorError, 'timed out'):
                client.request('tools/call', {})
        self.assertAlmostEqual(1.2, tick[0])

    def test_buffered_reply_after_the_absolute_deadline_is_refused(self):
        import io
        from types import SimpleNamespace
        from run_loopback import _JsonRpcClient
        with patch('run_loopback.time.monotonic', return_value=2):
            client = _JsonRpcClient(SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO()), 1, deadline=1)
            client.pending = b'{"jsonrpc":"2.0","id":1,"result":{}}\n'
            with self.assertRaisesRegex(VectorError, 'timed out'):
                client._read(client.deadline)

    def test_head_refuses_a_valid_result_returned_after_its_invocation_budget(self):
        from unittest.mock import Mock
        from run_loopback import HeadProcess
        tick = [0.0]
        document = {'safe': True}
        client = Mock()
        def request(*_):
            tick[0] += .6
            return {'result': {'structuredContent': document, 'content': [{'text': json.dumps(document)}]}}
        client.request.side_effect = request
        process = Mock()
        process.poll.return_value = None
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback.time.monotonic', side_effect=lambda: tick[0]), \
                patch('run_loopback.subprocess.Popen', return_value=process), \
                patch('run_loopback._JsonRpcClient', return_value=client):
            with self.assertRaisesRegex(VectorError, 'timed out'):
                HeadProcess(Path('Host.dll'), directory, 1).mcp('list_modules', {})

    def test_head_accepts_an_in_time_result_despite_slow_host_shutdown(self):
        from unittest.mock import Mock
        from run_loopback import HeadProcess
        tick = [0.0]
        document = {'safe': True}
        client = Mock()
        def request(*_):
            tick[0] += .3
            return {'result': {'structuredContent': document, 'content': [{'text': json.dumps(document)}]}}
        client.request.side_effect = request
        process = Mock()
        process.poll.return_value = None
        def wait(*_, **__):
            tick[0] += 2
        process.wait.side_effect = wait
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback.time.monotonic', side_effect=lambda: tick[0]), \
                patch('run_loopback.subprocess.Popen', return_value=process), \
                patch('run_loopback._JsonRpcClient', return_value=client):
            outcome = HeadProcess(Path('Host.dll'), directory, 1).mcp('list_modules', {})
        self.assertEqual((False, document), outcome)
        # Shutdown ended after the budget; only the reply time decides acceptance.
        self.assertGreater(tick[0], 1)

    def test_head_never_passes_actor_flag_and_encodes_actor_in_loopback_jwt_sub(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import HeadProcess
        document = {'ok': True}
        seen_profiles = []

        def fake_run(command, **kwargs):
            self.assertNotIn('--actor', command)
            profile_path = Path(kwargs['env']['MCPCLI_CONFORMANCE_PROFILE_PATH'])
            seen_profiles.append(json.loads(profile_path.read_text()))
            return subprocess.CompletedProcess(command, 0, json.dumps(document).encode('utf-8'), b'')

        client = Mock()
        client.request.return_value = {'result': {'structuredContent': document,
                                                 'content': [{'text': json.dumps(document)}]}}
        process = Mock()
        process.poll.return_value = None

        def fake_popen(command, **kwargs):
            self.assertNotIn('--actor', command)
            profile_path = Path(kwargs['env']['MCPCLI_CONFORMANCE_PROFILE_PATH'])
            seen_profiles.append(json.loads(profile_path.read_text()))
            return process

        with tempfile.TemporaryDirectory() as directory:
            head = HeadProcess(Path('Host.dll'), directory, 15)
            with patch('run_loopback.subprocess.run', side_effect=fake_run):
                code, out = head.cli(['send', 'sample.create-item'], 'http://127.0.0.1:18999/', 'tenant-a', 'alice-sub')
            self.assertEqual((0, document), (code, out))
            with patch('run_loopback.subprocess.Popen', side_effect=fake_popen), \
                    patch('run_loopback._JsonRpcClient', return_value=client):
                is_err, out = head.mcp('send_command', {}, 'http://127.0.0.1:18999/', 'tenant-a', 'alice-sub')
            self.assertEqual((False, document), (is_err, out))

        self.assertEqual(2, len(seen_profiles))
        for doc in seen_profiles:
            token = doc['profiles']['conformance']['token']
            parts = token.split('.')
            self.assertEqual(3, len(parts))
            padded = parts[1] + '=' * (-len(parts[1]) % 4)
            claims = json.loads(base64.urlsafe_b64decode(padded))
            self.assertEqual('alice-sub', claims['sub'])

    def test_replay_gateway_serves_routing_catalog_when_configured_and_404_otherwise(self):
        from urllib.error import HTTPError
        from urllib.request import urlopen
        from run_loopback import ReplayGateway

        catalog = json.dumps({
            'schemaVersion': 3, 'generation': 1,
            'rootDigest': '0' * 64, 'operations': [],
        }).encode('utf-8')
        with ReplayGateway([], catalog_bytes=catalog) as gateway:
            with urlopen(gateway.url + 'api/v1/routing/catalog', timeout=5) as response:
                self.assertEqual(200, response.status)
                self.assertEqual(catalog, response.read())
            with self.assertRaises(HTTPError) as unknown:
                urlopen(gateway.url + 'api/v1/other', timeout=5)
            self.assertEqual(404, unknown.exception.code)
            unknown.exception.close()
            self.assertEqual([], gateway.captured)
            gateway.assert_consumed('catalog-only')

        with ReplayGateway([]) as gateway:
            with self.assertRaises(HTTPError) as missing:
                urlopen(gateway.url + 'api/v1/routing/catalog', timeout=5)
            self.assertEqual(404, missing.exception.code)
            missing.exception.close()

    def test_run_catalog_populates_and_restores_replay_gateway_catalog_bytes(self):
        import subprocess
        from unittest.mock import Mock
        from run_loopback import ReplayGateway, run_catalog

        source = HERE / 'sample-query.json'
        step = json.loads(source.read_text())['invocation']
        operation = step['operation']
        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': operation, 'kind': 'read'}]}
        catalog_doc = json.dumps({
            'schemaVersion': 3, 'generation': 1,
            'rootDigest': '0' * 64, 'operations': [],
        })
        observed_catalog = []

        class RecordingGateway:
            def __init__(self, steps):
                observed_catalog.append(ReplayGateway.default_catalog_bytes)
                self.url = 'http://127.0.0.1:18999/'
                self.captured = [{key: copy.deepcopy(step['expectedGateway'][key]) for key in ('method', 'path', 'body')}] if steps else []

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def assert_consumed(self, _):
                pass

        malformed_payload = {'error': {'code': 'validation_failed', 'operation': operation,
                                       'violations': [{'path': '/', 'message': 'The payload must be valid JSON without duplicate properties.'}]}}
        success = {'operation': operation, 'tenant': 'sample-tenant', 'document': {'title': 'Conformance item'}}
        gateway_err = {'error': {'code': 'gateway_error', 'status': 503, 'detail': 'scripted Gateway failure'}}

        head = Mock(_base=Mock(return_value=[]), env={}, timeout=15)
        head.cli.side_effect = [(0, modules), (0, listed), (0, {'name': operation}), (2, malformed_payload)]
        head.mcp.side_effect = [(False, modules), (False, listed), (False, {'name': operation}), (True, malformed_payload)]

        def fake_subprocess(command, **_):
            if '--routing-catalog' in command:
                return subprocess.CompletedProcess(command, 0, catalog_doc + '\n', '')
            return subprocess.CompletedProcess(command, 2, '{"error":{"code":"invalid_arguments"}}', '')

        def fake_run_step(_head, current_step, _url, _label, verify_assertions=True, evidence=None, diagnostics=None):
            doc = copy.deepcopy(success if verify_assertions else gateway_err)
            if evidence is not None:
                evidence.append(doc)
            return doc, {}

        self.assertIsNone(ReplayGateway.default_catalog_bytes)
        with patch('run_loopback._verify_artifact_in_host'), patch('run_loopback.validate_vectors', return_value=[]), \
                patch('run_loopback._manifest_operations', return_value={operation: 'query'}), \
                patch('run_loopback._manifest_shapes', return_value={operation: 'opaque-shape'}), \
                patch('run_loopback._preflight_vectors'), patch('run_loopback.HeadProcess', return_value=head), \
                patch('run_loopback._run_step', side_effect=fake_run_step), \
                patch('run_loopback.ReplayGateway', RecordingGateway), \
                patch('run_loopback.subprocess.run', side_effect=fake_subprocess):
            run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [source])])

        self.assertTrue(observed_catalog)
        self.assertTrue(all(item == (catalog_doc + '\n').encode('utf-8') for item in observed_catalog))
        self.assertIsNone(ReplayGateway.default_catalog_bytes)

    def test_manifest_entry_caches_manifest_catalog_on_head_process(self):
        import subprocess
        from run_loopback import HeadProcess, _manifest_entry
        payload = json.dumps([{'packageId': 'Sample.Contracts', 'operations': [{'name': 'sample.get-item'}]}])
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback._run_adapter',
                      return_value=(subprocess.CompletedProcess([], 0, payload, ''), '')) as adapter:
            head = HeadProcess(Path('Host.dll'), directory, 5)
            first = _manifest_entry(head, 'Sample.Contracts')
            second = _manifest_entry(head, 'sample.contracts')
        self.assertEqual(first, second)
        adapter.assert_called_once()

    def test_mcp_session_reuses_one_process_and_cleans_up_profile_on_error(self):
        from unittest.mock import Mock
        from run_loopback import HeadProcess
        document = {'safe': True}
        client = Mock()
        call_count = 0

        def request(method, params):
            nonlocal call_count
            if method == 'initialize':
                return {'result': {}}
            call_count += 1
            if call_count == 2:
                raise VectorError('simulated mid-session error')
            return {'result': {'structuredContent': document, 'content': [{'text': json.dumps(document)}]}}

        client.request.side_effect = request
        process = Mock()
        process.poll.return_value = None
        process.stdin = Mock()
        process.stdout = Mock()
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback.subprocess.Popen', return_value=process) as popen, \
                patch('run_loopback._JsonRpcClient', return_value=client):
            head = HeadProcess(Path('Host.dll'), directory, 5)
            with self.assertRaisesRegex(VectorError, 'simulated mid-session error'):
                with head._mcp_session('http://127.0.0.1:1', 'tenant-a', 'actor-a') as invoke:
                    profile = Path(popen.call_args.kwargs['env']['MCPCLI_CONFORMANCE_PROFILE_PATH'])
                    self.assertEqual(Path(directory), profile.parent)
                    self.assertTrue(profile.is_file())
                    self.assertEqual((False, document), invoke('get_operation', {'operation': 'a'}))
                    invoke('get_operation', {'operation': 'b'})
            self.assertFalse(profile.exists())
        popen.assert_called_once()
        process.stdin.close.assert_called_once()
        process.stdout.close.assert_called_once()

    def test_exit_stack_non_session_vector_error_closes_all_sessions_without_wrapping(self):
        from unittest.mock import Mock
        from run_loopback import HeadProcess

        document = {'safe': True}
        processes = []

        def spawn(*_args, **_kwargs):
            proc = Mock()
            proc.poll.return_value = None
            proc.stdin = Mock()
            proc.stdout = Mock()
            processes.append(proc)
            return proc

        def make_client(_process, _timeout):
            client = Mock()
            client.request.side_effect = lambda method, _params: (
                {'result': {}} if method == 'initialize'
                else {'result': {'structuredContent': document, 'content': [{'text': json.dumps(document)}]}}
            )
            return client

        original = VectorError('non-session replay mismatch')
        with tempfile.TemporaryDirectory() as directory, \
                patch('run_loopback.subprocess.Popen', side_effect=spawn) as popen, \
                patch('run_loopback._JsonRpcClient', side_effect=make_client):
            head = HeadProcess(Path('Host.dll'), directory, 5)
            with self.assertRaises(VectorError) as failure:
                with ExitStack() as stack:
                    invoke_a = stack.enter_context(head._mcp_session('http://127.0.0.1:1', 'tenant-a', 'actor-a'))
                    invoke_b = stack.enter_context(head._mcp_session('http://127.0.0.1:1', 'tenant-b', 'actor-b'))
                    profiles = [Path(call.kwargs['env']['MCPCLI_CONFORMANCE_PROFILE_PATH']) for call in popen.call_args_list]
                    self.assertEqual((False, document), invoke_a('run_query', {'operation': 'a'}))
                    self.assertEqual((False, document), invoke_b('run_query', {'operation': 'b'}))
                    raise original
            self.assertIs(original, failure.exception)
            self.assertEqual('non-session replay mismatch', str(failure.exception))
            self.assertEqual(2, len(processes))
            for proc in processes:
                proc.stdin.close.assert_called_once()
                proc.stdout.close.assert_called_once()
                proc.wait.assert_called_once()
            for profile in profiles:
                self.assertFalse(profile.exists())

    def test_exit_stack_session_close_oserror_closes_siblings_without_rewrapping(self):
        from unittest.mock import Mock
        from run_loopback import HeadProcess

        document = {'safe': True}
        real_unlink = Path.unlink

        for source in ('stop_process', 'profile_unlink'):
            with self.subTest(source=source):
                processes = []

                def spawn(*_args, **_kwargs):
                    proc = Mock()
                    proc.poll.return_value = None
                    proc.stdin = Mock()
                    proc.stdout = Mock()
                    processes.append(proc)
                    return proc

                def make_client(_process, _timeout):
                    client = Mock()
                    client.request.side_effect = lambda method, _params: (
                        {'result': {}} if method == 'initialize'
                        else {'result': {'structuredContent': document, 'content': [{'text': json.dumps(document)}]}}
                    )
                    return client

                with tempfile.TemporaryDirectory() as directory, \
                        patch('run_loopback.subprocess.Popen', side_effect=spawn) as popen, \
                        patch('run_loopback._JsonRpcClient', side_effect=make_client):
                    head = HeadProcess(Path('Host.dll'), directory, 5)
                    if source == 'stop_process':
                        with self.assertRaises(VectorError) as failure:
                            with ExitStack() as stack:
                                invoke_a = stack.enter_context(head._mcp_session('http://127.0.0.1:1', 'tenant-a', 'actor-a'))
                                invoke_b = stack.enter_context(head._mcp_session('http://127.0.0.1:1', 'tenant-b', 'actor-b'))
                                profiles = [Path(call.kwargs['env']['MCPCLI_CONFORMANCE_PROFILE_PATH'])
                                            for call in popen.call_args_list]
                                self.assertEqual((False, document), invoke_a('run_query', {'operation': 'a'}))
                                self.assertEqual((False, document), invoke_b('run_query', {'operation': 'b'}))
                                processes[1].wait.side_effect = OSError('wait failed on close')
                        self.assertEqual("MCP stdio session: wait failed on close; stderr ''", str(failure.exception))
                        self.assertEqual(1, str(failure.exception).count('MCP stdio session:'))
                        for proc in processes:
                            proc.stdin.close.assert_called_once()
                            proc.stdout.close.assert_called_once()
                        for profile in profiles:
                            self.assertFalse(profile.exists())
                    else:
                        failing_profile = None

                        def guarded_unlink(path, missing_ok=False):
                            if failing_profile is not None and path == failing_profile:
                                raise OSError('unlink permission denied')
                            return real_unlink(path, missing_ok=missing_ok)

                        with patch.object(Path, 'unlink', guarded_unlink):
                            with self.assertRaises(OSError) as failure:
                                with ExitStack() as stack:
                                    invoke_a = stack.enter_context(head._mcp_session('http://127.0.0.1:1', 'tenant-a', 'actor-a'))
                                    invoke_b = stack.enter_context(head._mcp_session('http://127.0.0.1:1', 'tenant-b', 'actor-b'))
                                    profiles = [Path(call.kwargs['env']['MCPCLI_CONFORMANCE_PROFILE_PATH'])
                                                for call in popen.call_args_list]
                                    failing_profile = profiles[1]
                                    self.assertEqual((False, document), invoke_a('run_query', {'operation': 'a'}))
                                    self.assertEqual((False, document), invoke_b('run_query', {'operation': 'b'}))
                        self.assertIs(type(failure.exception), OSError)
                        self.assertEqual('unlink permission denied', str(failure.exception))
                        for proc in processes:
                            proc.stdin.close.assert_called_once()
                            proc.stdout.close.assert_called_once()
                            proc.wait.assert_called_once()
                        self.assertFalse(profiles[0].exists())

    def _run_catalog_with_real_head(self, identities, *, evidence_dir=None, fail_exit_for=()):
        import subprocess
        from run_loopback import HeadProcess, run_catalog

        base_vector = json.loads((HERE / 'sample-query.json').read_text())
        operation = base_vector['operation']

        def make_step(tenant, actor, page_size):
            step = copy.deepcopy(base_vector['invocation'])
            step['envelope']['tenant'] = tenant
            step['envelope']['pageSize'] = page_size
            if actor is not None:
                step['envelope']['actor'] = actor
            else:
                step['envelope'].pop('actor', None)
            step['expectedGateway']['body']['tenant'] = tenant
            step['expectedGateway']['body']['paging']['pageSize'] = page_size
            step['assertions'] = [
                {'path': '/document/title', 'operator': 'equals', 'value': 'Conformance item'},
                {'path': '/tenant', 'operator': 'equals', 'value': tenant},
            ]
            return step

        built_steps = [make_step(tenant, actor, 10 + index) for index, (tenant, actor) in enumerate(identities)]
        vector = copy.deepcopy(base_vector)
        vector['prerequisites'] = built_steps[:-1]
        vector['invocation'] = built_steps[-1]
        vector['postconditions'] = []

        modules = {'modules': [{'name': 'sample'}]}
        listed = {'operations': [{'name': operation, 'kind': 'read'}]}
        malformed_payload = {'error': {'code': 'validation_failed', 'operation': operation,
                                       'violations': [{'path': '/', 'message': 'The payload must be valid JSON without duplicate properties.'}]}}
        gateway_err = {'error': {'code': 'gateway_error', 'status': 503, 'detail': 'scripted Gateway failure'}}

        gateways = {}
        gateway_counter = 0

        class RecordingGateway:
            def __init__(self, steps):
                nonlocal gateway_counter
                gateway_counter += 1
                self.url = f'http://127.0.0.1:{19000 + gateway_counter}/'
                self._steps = list(steps)
                self.captured = []
                gateways[self.url] = self

            def record_next(self):
                step = self._steps[len(self.captured)]
                self.captured.append({key: copy.deepcopy(step['expectedGateway'][key]) for key in ('method', 'path', 'body')})
                return step

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def assert_consumed(self, _):
                assert len(self.captured) == len(self._steps)

        opened_sessions = []
        session_calls = []
        exit_order = []
        direct_mcp_calls = []

        def fake_cli(self_head, args, url=None, tenant=None, actor=None, *, diagnostics=None):
            if args[0] == 'modules':
                return 0, modules
            if args[0] == 'operations':
                return 0, listed
            if args[0] == 'describe':
                return 0, {'name': operation}
            if '--payload' in args and args[args.index('--payload') + 1] == '{invalid':
                return 2, malformed_payload
            step = gateways[url].record_next()
            if step['scriptedResponse']['statusCode'] == 503:
                return 2, copy.deepcopy(gateway_err)
            return 0, {'operation': operation, 'tenant': step['envelope']['tenant'], 'document': {'title': 'Conformance item'}}

        def fake_mcp(self_head, tool, arguments, url=None, tenant=None, actor=None, *, diagnostics=None):
            if tool == 'list_modules':
                return False, modules
            if tool == 'list_operations':
                return False, listed
            if tool == 'describe_operation':
                return False, {'name': operation}
            if arguments.get('payload') == '{invalid':
                return True, malformed_payload
            step = gateways[url].record_next()
            status = step['scriptedResponse']['statusCode']
            direct_mcp_calls.append((status, tenant, actor, arguments.get('pageSize'), diagnostics is not None))
            if status == 503:
                return True, copy.deepcopy(gateway_err)
            return False, {'operation': operation, 'tenant': step['envelope']['tenant'], 'document': {'title': 'Conformance item'}}

        class FakeSession:
            def __init__(self, url, key):
                self.url = url
                self.key = key
                self.session_id = None

            def __enter__(self):
                self.session_id = len(opened_sessions)
                opened_sessions.append(self.key)

                def invoke(tool, arguments):
                    session_calls.append((self.session_id, self.key, tool, arguments.get('pageSize')))
                    step = gateways[self.url].record_next()
                    return False, {'operation': operation, 'tenant': step['envelope']['tenant'], 'document': {'title': 'Conformance item'}}

                return invoke

            def __exit__(self, *_):
                exit_order.append(self.key)
                if self.key in fail_exit_for:
                    raise RuntimeError(f'simulated close failure for {self.key}')

        def fake_mcp_session(self_head, url=None, tenant=None, actor=None):
            return FakeSession(url, (tenant, actor))

        def fake_subprocess(command, **_):
            if '--routing-catalog' in command:
                return subprocess.CompletedProcess(command, 0, '{"schemaVersion":3,"generation":1,"rootDigest":"' + '0' * 64 + '","operations":[]}\n', '')
            return subprocess.CompletedProcess(command, 2, '{"error":{"code":"invalid_arguments"}}', '')

        with tempfile.TemporaryDirectory() as directory:
            vector_path = Path(directory) / 'multi-step.vector.json'
            vector_path.write_text(json.dumps(vector))
            with patch('run_loopback._verify_artifact_in_host'), \
                    patch('run_loopback.validate_vectors', return_value=[]), \
                    patch('run_loopback._manifest_operations', return_value={operation: 'query'}), \
                    patch('run_loopback._manifest_shapes', return_value={operation: 'opaque-shape'}), \
                    patch('run_loopback._preflight_vectors'), \
                    patch('run_loopback.ReplayGateway', RecordingGateway), \
                    patch('run_loopback.subprocess.run', side_effect=fake_subprocess), \
                    patch.object(HeadProcess, 'cli', fake_cli), \
                    patch.object(HeadProcess, 'mcp', fake_mcp), \
                    patch.object(HeadProcess, '_mcp_session', fake_mcp_session), \
                    redirect_stdout(io.StringIO()):
                try:
                    run_catalog(Path('Host.dll'), [(Path('sample.nupkg'), ('Sample.Contracts', '1.0.0'), [vector_path])],
                                evidence_dir=evidence_dir)
                except Exception as error:
                    return opened_sessions, session_calls, exit_order, direct_mcp_calls, error
        return opened_sessions, session_calls, exit_order, direct_mcp_calls, None

    def test_run_catalog_reuses_persistent_mcp_session_for_matching_identity(self):
        opened, calls, exits, direct, error = self._run_catalog_with_real_head([
            ('tenant-a', 'actor-a'),
            ('tenant-a', 'actor-a'),
            ('tenant-a', 'actor-a'),
        ])
        self.assertIsNone(error)
        self.assertEqual([('tenant-a', 'actor-a')], opened)
        self.assertEqual([
            (0, ('tenant-a', 'actor-a'), 'run_query', 10),
            (0, ('tenant-a', 'actor-a'), 'run_query', 11),
            (0, ('tenant-a', 'actor-a'), 'run_query', 12),
        ], calls)
        self.assertEqual([('tenant-a', 'actor-a')], exits)
        self.assertEqual([], [entry for entry in direct if entry[0] == 200])

    def test_run_catalog_isolates_persistent_mcp_sessions_per_distinct_identity(self):
        opened, calls, exits, direct, error = self._run_catalog_with_real_head([
            ('tenant-a', 'actor-1'),
            ('tenant-b', 'actor-1'),
            ('tenant-a', 'actor-2'),
            ('tenant-a', 'actor-1'),
        ])
        self.assertIsNone(error)
        self.assertEqual([
            ('tenant-a', 'actor-1'),
            ('tenant-b', 'actor-1'),
            ('tenant-a', 'actor-2'),
        ], opened)
        self.assertEqual([
            (0, ('tenant-a', 'actor-1'), 'run_query', 10),
            (1, ('tenant-b', 'actor-1'), 'run_query', 11),
            (2, ('tenant-a', 'actor-2'), 'run_query', 12),
            (0, ('tenant-a', 'actor-1'), 'run_query', 13),
        ], calls)
        self.assertEqual([
            ('tenant-a', 'actor-2'),
            ('tenant-b', 'actor-1'),
            ('tenant-a', 'actor-1'),
        ], exits)
        self.assertEqual([], [entry for entry in direct if entry[0] == 200])

    def test_run_catalog_closes_all_open_mcp_sessions_when_one_exit_raises(self):
        for failing_identity in (('tenant-c', 'actor-3'), ('tenant-b', 'actor-2')):
            with self.subTest(failing_identity=failing_identity):
                opened, _, exits, _, error = self._run_catalog_with_real_head(
                    [('tenant-a', 'actor-1'), ('tenant-b', 'actor-2'), ('tenant-c', 'actor-3')],
                    fail_exit_for=(failing_identity,),
                )
                self.assertIsInstance(error, RuntimeError)
                self.assertEqual(f'simulated close failure for {failing_identity}', str(error))
                self.assertEqual([
                    ('tenant-a', 'actor-1'),
                    ('tenant-b', 'actor-2'),
                    ('tenant-c', 'actor-3'),
                ], opened)
                self.assertEqual([
                    ('tenant-c', 'actor-3'),
                    ('tenant-b', 'actor-2'),
                    ('tenant-a', 'actor-1'),
                ], exits)

    def test_run_catalog_with_evidence_dir_uses_fresh_mcp_processes_without_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / 'evidence'
            opened, calls, exits, direct, error = self._run_catalog_with_real_head(
                [('tenant-a', 'actor-1'), ('tenant-a', 'actor-1'), ('tenant-b', 'actor-2')],
                evidence_dir=evidence,
            )
            self.assertIsNone(error)
            self.assertEqual([], opened)
            self.assertEqual([], calls)
            self.assertEqual([], exits)
            self.assertEqual([
                (200, 'tenant-a', 'actor-1', 10, True),
                (200, 'tenant-a', 'actor-1', 11, True),
                (200, 'tenant-b', 'actor-2', 12, True),
            ], [entry for entry in direct if entry[0] == 200])
            self.assertTrue((evidence / 'sample.get-item.MCP.json').is_file())


if __name__ == "__main__":
    unittest.main()
