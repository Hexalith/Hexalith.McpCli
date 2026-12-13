"""Removal-sensitive checks for strict plans and immutable vector assertions."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from live_plans import ROOT, check_dependencies, digest, execution_selection, freeze_input, load_plan, resolve, typed
from validate import VectorError, _decode_json


class PlanTests(unittest.TestCase):
    def test_execution_uses_frozen_bytes_and_rejects_approval_races(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'source.json', Path(directory) / 'inputs' / 'frozen.json'
            source.write_text('{"approved":true}')
            expected = digest(source)
            frozen = freeze_input(source, target, expected)
            source.write_text('{"approved":false}')
            self.assertEqual('{"approved":true}', frozen.read_text())
            self.assertEqual(expected, digest(frozen))
            with self.assertRaisesRegex(VectorError, 'input changed after approval'):
                freeze_input(source, target, expected)
            self.assertEqual('{"approved":true}', frozen.read_text())

    def test_full_preflight_checks_all_calls_and_child_checks_only_selected_calls(self):
        selections = [{'operation': 'fixture.first'}, {'operation': 'fixture.second'}]
        self.assertEqual(selections, execution_selection(selections, None))
        self.assertEqual([selections[1]], execution_selection(selections, 'fixture.second'))
        with self.assertRaisesRegex(VectorError, 'Exactly one'):
            execution_selection(selections, 'missing')
        with self.assertRaisesRegex(VectorError, 'Exactly one'):
            execution_selection(selections + [selections[0]], 'fixture.first')

    def setUp(self):
        self.vector = ROOT / 'tools/conformance-vectors/v1/current/modules/Hexalith.Tenants.Contracts/list-tenants.vector.json'
        self.path = ROOT / 'tools/live-topology/plans-current/tenants.list-tenants.json'
        self.plan = json.loads(self.path.read_text())

    def reject(self, mutate, message):
        plan = copy.deepcopy(self.plan)
        mutate(plan)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'plan.json'
            path.write_text(json.dumps(plan))
            with self.assertRaisesRegex(VectorError, message):
                load_plan(path, self.vector)

    def test_current_companion_plans_cover_the_approved_live_set(self):
        vectors = {json.loads(path.read_text())['operation']: path
                   for path in (ROOT / 'tools/conformance-vectors/v1/current/modules').rglob('*.vector.json')}
        plans = {path.stem: path for path in (ROOT / 'tools/live-topology/plans-current').glob('*.json')}
        expected = {
            'parties.get-party', 'parties.list-parties', 'parties.update-party', 'projects.list',
            'tenants.get-tenant', 'tenants.get-tenant-audit', 'tenants.list-tenants', 'tenants.update-tenant',
        }
        cohort = {operation.split('.', 1)[0] for operation in expected}
        self.assertEqual(25, sum(operation.split('.', 1)[0] in cohort for operation in vectors))
        self.assertEqual(expected, {operation for operation in plans if operation.split('.', 1)[0] in cohort})
        for operation, plan in plans.items():
            with self.subTest(operation=operation):
                self.assertIn(operation, vectors)
                load_plan(plan, vectors[operation])

    def test_semantic_receipt_requires_each_query_head_and_only_one_command_head(self):
        from live_plans import declared_phases, require_phases
        selection = {'vector': self.vector, 'plan': self.plan}
        phases = [dict(phase, result='passed', attempts=[{'result': 'passed', 'exitCode': 0}])
                  for phase in declared_phases(selection)]
        require_phases(selection, phases)
        self.assertTrue(any(phase['head'] == 'mcp' for phase in phases))
        self.assertTrue(all(phase['kind'] == 'query' for phase in phases if phase['head'] == 'mcp'))
        for index, phase in enumerate(phases):
            if phase['head'] == 'mcp':
                with self.assertRaises(VectorError): require_phases(selection, phases[:index] + phases[index + 1:])
                broken = copy.deepcopy(phases)
                broken[index]['head'] = 'cli'
                with self.assertRaises(VectorError): require_phases(selection, broken)

    def test_unreviewed_or_stale_restored_package_fails_preflight(self):
        policy = {'baselinePackages': {'Gateway.Client': '1.0.0'}, 'modules': {'Example.Contracts': '2.0.0'}}
        approved = {'Gateway.Client/1.0.0': {'type': 'package'}, 'Example.Contracts/2.0.0': {'type': 'package'}}
        check_dependencies({'libraries': approved}, policy)
        for change in ['new-version', 'missing', 'extra']:
            libraries = approved.copy()
            if change == 'new-version':
                libraries.pop('Gateway.Client/1.0.0'); libraries['Gateway.Client/1.1.0'] = {'type': 'package'}
            elif change == 'missing': libraries.pop('Gateway.Client/1.0.0')
            else: libraries['Domain.Server/1.0.0'] = {'type': 'package'}
            with self.subTest(change=change), self.assertRaisesRegex(VectorError, 'dependency closure differs'):
                check_dependencies({'libraries': libraries}, policy)
        with self.assertRaisesRegex(VectorError, 'duplicate package'):
            check_dependencies({'libraries': {'Gateway.Client/0.9.0': {'type': 'package'}, **approved}}, policy)

    def test_policy_package_ids_cannot_collide_case_insensitively(self):
        for policy in [
                {'baselinePackages': {'Gateway.Client': '0.9.0', 'gateway.client': '1.0.0'}, 'modules': {}},
                {'baselinePackages': {}, 'modules': {'Gateway.Client': '0.9.0', 'gateway.client': '1.0.0'}},
                {'baselinePackages': {'Gateway.Client': '0.9.0'}, 'modules': {'gateway.client': '1.0.0'}},
                {'baselinePackages': {'Gateway.Client': '0.9.0'}, 'modules': {'Gateway.Client': '1.0.0'}}]:
            with self.subTest(policy=policy), self.assertRaisesRegex(VectorError, 'policy.*duplicate package'):
                check_dependencies({'libraries': {'Gateway.Client/1.0.0': {'type': 'package'}}}, policy)

    def test_unknown_fields_fail_closed(self):
        self.reject(lambda p: p.update(retryCommands=True), 'Additional properties')
        self.reject(lambda p: p['actions'][0].update(ignoreAssertions=True), 'not valid under any')

    def test_observation_assertion_operands_keep_strict_json_types(self):
        for operand in [True, False, 1.0, -1, '1']:
            with self.subTest(operator='arrayLength', operand=operand):
                self.reject(lambda p: p['actions'][1]['query']['assertions'][0].update(
                    operator='arrayLength', value=operand), 'arrayLength requires')
        for operand in [1, 0, 'true', None]:
            with self.subTest(operator='exists', operand=operand):
                self.reject(lambda p: p['actions'][1]['query']['assertions'][0].update(
                    operator='exists', value=operand), 'exists requires')

    def test_stale_vector_hash_rejects_plan(self):
        self.reject(lambda p: p.update(vectorSha256='0' * 64), 'stale vector')

    def test_duplicate_or_missing_steps_fail(self):
        self.reject(lambda p: p['actions'].append(p['actions'][0]), 'exactly once')
        self.reject(lambda p: p['actions'].pop(0), 'exactly once')

    def test_command_without_persisted_barrier_fails(self):
        self.reject(lambda p: p['actions'].pop(1), 'persisted read barrier')

    def test_cursor_assertion_cannot_be_dropped(self):
        action = next(i for i, a in enumerate(self.plan['actions']) if a.get('step') == '/invocation')
        self.reject(lambda p: p['actions'][action].pop('assertionBindings'), 'scripted assertion')

    def test_static_assertion_cannot_be_replaced(self):
        action = next(i for i, a in enumerate(self.plan['actions']) if a.get('step') == '/invocation')
        self.reject(lambda p: p['actions'][action]['assertionBindings'][0].update(index=0), 'cannot weaken static')

    def test_unresolved_cursor_is_rejected_before_execution(self):
        self.reject(lambda p: p['actions'][-1]['bindings'][0].update(capture='missing'), 'unresolved capture')

    def test_scripted_input_requires_explicit_binding(self):
        self.reject(lambda p: p['actions'][-1].pop('bindings'), 'no live binding')

    def test_input_binding_cannot_change_static_fields(self):
        self.reject(lambda p: p['actions'][-1]['bindings'][0].update(path='/payload/From'), 'time binding|static binding')

    def test_duplicate_binding_target_is_rejected(self):
        self.reject(lambda p: p['actions'][-1]['bindings'].append(
            copy.deepcopy(p['actions'][-1]['bindings'][0])), 'duplicate binding target')

    def test_cursor_binding_requires_a_capture_of_the_returned_cursor(self):
        invocation = next(i for i, action in enumerate(self.plan['actions']) if action.get('step') == '/invocation')
        def mutate(plan):
            plan['actions'][invocation]['captures'].append(
                {'name': 'other-string', 'path': '/document/items/0/userId', 'type': 'string'})
            plan['actions'][-1]['bindings'][0]['capture'] = 'other-string'
        self.reject(mutate, 'cursor must bind a captured returned cursor')

    def test_time_binding_requires_a_timestamp_capture(self):
        self.vector = ROOT / 'tools/conformance-vectors/v1/current/modules/Hexalith.Tenants.Contracts/get-tenant-audit.vector.json'
        self.plan = json.loads((ROOT / 'tools/live-topology/plans-current/tenants.get-tenant-audit.json').read_text())
        action = next(i for i, item in enumerate(self.plan['actions']) if item.get('label') == 'time-upper-inclusive')
        self.reject(lambda p: p['actions'][action]['bindings'][0].update(capture='continuation'),
                    'time binding requires a timestamp capture')

    def test_step_binding_cannot_replace_static_cursor_input(self):
        # Keep the plan valid while changing only the frozen fixture input and its exact digest.
        vector = json.loads(self.vector.read_text())
        vector['postconditions'][0]['envelope']['cursor'] = 'approved-static-cursor'
        with tempfile.TemporaryDirectory() as directory:
            self.vector = Path(directory) / 'vector.json'
            self.vector.write_text(json.dumps(vector))
            self.plan['vectorSha256'] = digest(self.vector)
            self.reject(lambda _: None, 'cannot weaken static vector inputs')

    def test_duplicate_capture_name_is_rejected(self):
        invocation = next(i for i, action in enumerate(self.plan['actions']) if action.get('step') == '/invocation')
        self.reject(lambda p: p['actions'][invocation]['captures'].append(
            copy.deepcopy(p['actions'][invocation]['captures'][0])), 'duplicate capture')

    def test_duplicate_assertion_binding_index_is_rejected(self):
        invocation = next(i for i, action in enumerate(self.plan['actions']) if action.get('step') == '/invocation')
        self.reject(lambda p: p['actions'][invocation]['assertionBindings'].append(
            copy.deepcopy(p['actions'][invocation]['assertionBindings'][0])), 'invalid or duplicate assertion selector')

    def test_assertion_binding_requires_matching_capture_type_phase_and_path(self):
        invocation = next(i for i, action in enumerate(self.plan['actions']) if action.get('step') == '/invocation')
        for mismatch in ['type', 'phase', 'path']:
            def mutate(plan):
                capture = plan['actions'][invocation]['captures'][0]
                if mismatch == 'type':
                    capture['type'] = 'timestamp'
                elif mismatch == 'path':
                    capture['path'] = '/document/items/0/userId'
                else:
                    plan['actions'][1]['captures'] = [plan['actions'][invocation]['captures'].pop()]
            with self.subTest(mismatch=mismatch):
                self.reject(mutate, 'cannot weaken static vector assertions')

    def test_capture_types_are_checked_without_coercion(self):
        for value in [None, '', 2, True, []]:
            with self.subTest(value=value), self.assertRaises(VectorError):
                typed(value, 'string')
        for value in ['2026-01-01', 'not-a-date', '2026-01-01T00:00:00']:
            with self.subTest(value=value), self.assertRaises(VectorError):
                typed(value, 'timestamp')
        self.assertEqual('real-cursor', typed('real-cursor', 'string'))

    def test_real_typed_values_bind_existing_targets(self):
        call = {'envelope': {'cursor': 'scripted-cursor'}, 'payload': {'From': 'old'}}
        bindings = _decode_json('['
            '{"path":"/envelope/cursor","capture":"cursor"},'
            '{"path":"/payload/From","capture":"time","offsetSeconds":-0.001}]')
        actual = resolve(call, bindings, {'cursor': 'real-cursor', 'time': '2026-01-01T00:00:00Z'})
        self.assertEqual('real-cursor', actual['envelope']['cursor'])
        self.assertEqual('2025-12-31T23:59:59.999000+00:00', actual['payload']['From'])
        self.assertEqual('scripted-cursor', call['envelope']['cursor'])
        with self.assertRaisesRegex(VectorError, 'Unresolved capture'):
            resolve(call, [{'path': '/envelope/cursor', 'capture': 'missing'}], {})
        with self.assertRaisesRegex(VectorError, 'does not exist'):
            resolve(call, [{'path': '/envelope/missing', 'capture': 'cursor'}], {'cursor': 'real'})

    def test_float_assertion_selector_reports_located_integer_failure(self):
        action = next(i for i, a in enumerate(self.plan['actions']) if a.get('step') == '/invocation')
        self.reject(lambda p: p['actions'][action]['assertionBindings'][0].update(index=6.0),
                    r'/actions/.*assertionBindings index requires a nonnegative integer token')

    def test_envelope_only_assertions_cannot_qualify_as_persisted_barriers(self):
        for assertions in [[{'path': '/operation', 'operator': 'equals', 'value': 'tenants.get-tenant'}],
                           [{'path': '/document/missing', 'operator': 'exists', 'value': False}]]:
            with self.subTest(assertions=assertions):
                self.reject(lambda p: p['actions'][1]['query'].update(assertions=assertions), 'persisted read barrier')

    def test_negative_party_predicates_and_complete_update_observation_are_retained(self):
        for name, fields in [('list-parties', {'Type', 'Active', 'CreatedAfter'}),
                             ('search-parties', {'Query', 'Type', 'Active'})]:
            directory = 'plans-current' if name == 'list-parties' else 'plans'
            plan = json.loads((ROOT / 'tools/live-topology' / directory / ('parties.' + name + '.json')).read_text())
            negatives = [action for action in plan['actions'] if action.get('label', '').startswith('nonmatching-')]
            self.assertEqual({field.lower() for field in fields}, {action['label'].removeprefix('nonmatching-') for action in negatives})
            for action in negatives:
                self.assertIn({'path': '/document/items', 'operator': 'arrayLength', 'value': 0}, action['query']['assertions'])
        plan = json.loads((ROOT / 'tools/live-topology/plans-current/parties.update-party.json').read_text())
        observation = next(action['query'] for action in plan['actions'] if action.get('label') == 'persisted-invocation')
        expected = {'/document/personDetails/lastName': 'Lovelace', '/document/type': 'Person',
                    '/document/contactChannels/0/id': 'email-story49', '/document/contactChannels/0/type': 'Email',
                    '/document/contactChannels/0/isPreferred': True}
        actual = {assertion['path']: assertion['value'] for assertion in observation['assertions'] if assertion['operator'] == 'equals'}
        self.assertEqual(expected, {key: actual[key] for key in expected})

    def test_create_party_observation_retains_complete_submitted_content(self):
        plan = json.loads((ROOT / 'tools/live-topology/plans/parties.create-party.json').read_text())
        observation = next(action['query'] for action in plan['actions'] if action.get('label') == 'persisted-invocation')
        expected = {('/document/id', 'equals'): 'party-story49', ('/document/type', 'equals'): 'Person',
                    ('/document/isActive', 'equals'): True, ('/document/isErased', 'equals'): False,
                    ('/document/personDetails/firstName', 'equals'): 'Ada',
                    ('/document/personDetails/lastName', 'equals'): 'Lovelace',
                    ('/document/contactChannels', 'arrayLength'): 1,
                    ('/document/contactChannels/0/id', 'equals'): 'email-story49',
                    ('/document/contactChannels/0/type', 'equals'): 'Email',
                    ('/document/contactChannels/0/value', 'equals'): 'ada@example.test',
                    ('/document/contactChannels/0/isPreferred', 'equals'): True,
                    ('/document/identifiers', 'arrayLength'): 1,
                    ('/document/identifiers/0/id', 'equals'): 'external-story49',
                    ('/document/identifiers/0/type', 'equals'): 'Other',
                    ('/document/identifiers/0/value', 'equals'): 'customer-49'}
        actual = {(item['path'], item['operator']): item['value'] for item in observation['assertions']}
        self.assertEqual(expected, {key: actual[key] for key in expected})

    def test_malformed_core_output_retains_sanitized_process_diagnostics(self):
        import live_plans
        import subprocess
        from types import SimpleNamespace
        from unittest.mock import patch
        head = SimpleNamespace(_base=lambda: ['dotnet', '/selected/adapter.dll'], timeout=30,
                               env={'EVENTSTORE_TOKEN': 'private-token', 'CLIENT_SECRET': 'private-secret'})
        for stdout in ['not-json private-token', '["private-token"]']:
            with self.subTest(stdout=stdout), patch.object(live_plans.subprocess, 'run', return_value=
                    subprocess.CompletedProcess([], 2, stdout, 'adapter stderr private-secret')) as process:
                with self.assertRaisesRegex(VectorError, 'no valid document') as failure:
                    live_plans.validate_call(head, {'operation': 'fixture.operation'})
                message = str(failure.exception)
                self.assertIn('fixture.operation', message)
                self.assertIn('"command": ["dotnet", "/selected/adapter.dll", "--validate-vectors",', message)
                self.assertIn('"exitCode": 2', message)
                self.assertIn(json.dumps(stdout.replace('private-token', '<redacted>')), message)
                self.assertIn('"stderr": "adapter stderr <redacted>"', message)
                self.assertNotIn('private-token', message)
                self.assertNotIn('private-secret', message)
                process.assert_called_once()

    def test_failed_core_responses_retain_sanitized_process_diagnostics(self):
        import live_plans
        import subprocess
        from types import SimpleNamespace
        from unittest.mock import patch
        head = SimpleNamespace(_base=lambda: ['dotnet', '/selected/adapter.dll'], timeout=30,
                               env={'EVENTSTORE_TOKEN': 'private-token'})
        for code, result in [(7, {'findings': [], 'requests': [{}]}),
                             (0, {'findings': ['incompatible private-token'], 'requests': [{}]}),
                             (0, {'findings': [], 'requests': []}),
                             (0, {'findings': [], 'requests': None}),
                             (0, {'findings': [], 'requests': {'unexpected': 'shape'}})]:
            stdout = json.dumps(result)
            with self.subTest(code=code, result=result), patch.object(live_plans.subprocess, 'run', return_value=
                    subprocess.CompletedProcess([], code, stdout, 'adapter stderr private-token')) as process:
                with self.assertRaisesRegex(VectorError, 'resolved Core compatibility failed') as failure:
                    live_plans.validate_call(head, {'operation': 'fixture.operation'})
                message = str(failure.exception)
                self.assertIn('"command": ["dotnet", "/selected/adapter.dll", "--validate-vectors",', message)
                self.assertIn(f'"exitCode": {code}', message)
                self.assertIn(json.dumps(stdout.replace('private-token', '<redacted>')), message)
                self.assertIn('"stderr": "adapter stderr <redacted>"', message)
                self.assertNotIn('private-token', message)
                process.assert_called_once()

    def test_actual_preflight_delegates_artifact_inventory_and_core_rejections(self):
        import live_plans
        from unittest.mock import patch
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        for boundary in ['check_adapter_dependencies', 'artifact_for', '_verify_artifact_in_host', 'approved_inventory', '_preflight_vectors', 'validate_call']:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as directory, \
                    patch.object(live_plans, 'check_adapter_dependencies'), \
                    patch.object(live_plans, boundary, side_effect=VectorError('delegated-rejection-' + boundary)) as delegated:
                with self.assertRaisesRegex(VectorError, 'delegated-rejection-' + boundary):
                    live_plans.preflight(host, Path(directory), operation='parties.list-parties')
                delegated.assert_called_once()

    def test_actual_inventory_coverage_and_vector_validator_rejections_stop_preflight(self):
        import live_plans
        import subprocess
        from unittest.mock import patch
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        real_run = subprocess.run
        inventory_calls = []
        def run(arguments, **kwargs):
            if '--inventory' in arguments:
                inventory_calls.append(arguments)
                if kwargs.get('check'):
                    raise subprocess.CalledProcessError(1, arguments, '["inventory finding"]', 'coverage diagnostics')
                return subprocess.CompletedProcess(arguments, 1, '["inventory finding"]', 'coverage diagnostics')
            return real_run(arguments, **kwargs)
        with tempfile.TemporaryDirectory() as directory, patch.object(live_plans, 'check_adapter_dependencies'), \
                patch.object(live_plans.subprocess, 'run', side_effect=run):
            with self.assertRaisesRegex(VectorError, 'inventory coverage failed') as failure:
                live_plans.preflight(host, Path(directory), operation='parties.list-parties')
            self.assertIn('inventory finding', str(failure.exception))
            self.assertIn('coverage diagnostics', str(failure.exception))
            self.assertIn('exit 1', str(failure.exception))
        self.assertEqual(1, len(inventory_calls))
        with tempfile.TemporaryDirectory() as directory, patch.object(live_plans, 'check_adapter_dependencies'), \
                patch.object(live_plans, 'validate_vectors', return_value=['vector validator finding']) as validate:
            with self.assertRaisesRegex(VectorError, 'vector validator finding'):
                live_plans.preflight(host, Path(directory), operation='parties.list-parties')
            validate.assert_called_once()

    def test_changed_companion_observations_pass_actual_core_validation(self):
        from live_plans import HeadProcess, validate_calls
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        queries = []
        for path in sorted((ROOT / 'tools/live-topology/plans-current').glob('*.json')):
            plan = json.loads(path.read_text())
            for action in plan['actions']:
                if 'query' in action:
                    queries.append(action['query'])
        self.assertTrue(queries)
        with tempfile.TemporaryDirectory() as home:
            head = HeadProcess(host, home, 30)
            validate_calls(head, queries)

    def test_batched_validate_calls_rejects_invalid_item_and_falls_back_when_patched(self):
        import live_plans
        from unittest.mock import patch
        from live_plans import HeadProcess, validate_calls
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        plan = json.loads((ROOT / 'tools/live-topology/plans-current/tenants.list-tenants.json').read_text())
        valid_query = next(action['query'] for action in plan['actions'] if 'query' in action)
        invalid_query = copy.deepcopy(valid_query)
        invalid_query['payload']['UnexpectedProperty'] = True
        with tempfile.TemporaryDirectory() as home:
            head = HeadProcess(host, home, 30)
            with self.assertRaisesRegex(VectorError, 'resolved Core compatibility failed'):
                validate_calls(head, [valid_query, invalid_query])
            with patch.object(live_plans, 'validate_call') as single:
                validate_calls(head, [valid_query, invalid_query])
            self.assertEqual(2, single.call_count)

    def test_batched_validate_calls_guards_malformed_truncated_failed_and_secret_outputs(self):
        import live_plans
        import subprocess
        from types import SimpleNamespace
        from unittest.mock import patch
        head = SimpleNamespace(_base=lambda: ['dotnet', '/selected/adapter.dll'], timeout=30,
                               env={'EVENTSTORE_TOKEN': 'private-token', 'CLIENT_SECRET': 'private-secret'})
        calls = [{'operation': 'fixture.first'}, {'operation': 'fixture.second'}]
        for stdout in ['not-json private-token', '["private-token"]']:
            with self.subTest(malformed=stdout), patch.object(live_plans.subprocess, 'run', return_value=
                    subprocess.CompletedProcess([], 2, stdout, 'adapter stderr private-secret')) as process:
                with self.assertRaisesRegex(VectorError, 'no valid document') as failure:
                    live_plans.validate_calls(head, calls)
                message = str(failure.exception)
                self.assertIn('fixture.first, fixture.second', message)
                self.assertIn('"command": ["dotnet", "/selected/adapter.dll", "--validate-vectors",', message)
                self.assertIn('"exitCode": 2', message)
                self.assertIn(json.dumps(stdout.replace('private-token', '<redacted>')), message)
                self.assertIn('"stderr": "adapter stderr <redacted>"', message)
                self.assertNotIn('private-token', message)
                self.assertNotIn('private-secret', message)
                process.assert_called_once()
                self.assertEqual(2, len(process.call_args.args[0]) - 3)
        for code, result in [(7, {'findings': [], 'requests': [{}, {}]}),
                             (0, {'findings': ['incompatible private-token'], 'requests': [{}, {}]}),
                             (0, {'findings': [], 'requests': [{}]}),
                             (0, {'findings': [], 'requests': []}),
                             (0, {'findings': [], 'requests': [{}, {}, {}]}),
                             (0, {'findings': [], 'requests': None}),
                             (0, {'findings': [], 'requests': {'unexpected': 'shape'}})]:
            stdout = json.dumps(result)
            with self.subTest(code=code, result=result), patch.object(live_plans.subprocess, 'run', return_value=
                    subprocess.CompletedProcess([], code, stdout, 'adapter stderr private-token')) as process:
                with self.assertRaisesRegex(VectorError, 'resolved Core compatibility failed') as failure:
                    live_plans.validate_calls(head, calls)
                message = str(failure.exception)
                self.assertIn('fixture.first, fixture.second', message)
                self.assertIn(f'"exitCode": {code}', message)
                self.assertIn(json.dumps(stdout.replace('private-token', '<redacted>')), message)
                self.assertIn('"stderr": "adapter stderr <redacted>"', message)
                self.assertNotIn('private-token', message)
                process.assert_called_once()
                self.assertEqual(2, len(process.call_args.args[0]) - 3)

    def test_enrolled_packages_cache_invalidates_on_directory_packages_props_and_manifest_targets(self):
        import live_plans
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            project = repo / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
            project.parent.mkdir(parents=True)
            project.write_text('<Project />')
            (repo / 'Directory.Build.props').write_text('<Project />')
            (repo / 'Directory.Build.targets').write_text('<Project />')
            packages_props = repo / 'Directory.Packages.props'
            packages_props.write_text('<Project><PropertyGroup><A>1</A></PropertyGroup></Project>')
            builds_props = repo / 'references/Hexalith.Builds/Props/Directory.Packages.props'
            builds_props.parent.mkdir(parents=True)
            builds_props.write_text('<Project />')
            manifest_targets = project.parent / 'Build/ModuleAssemblyManifest.targets'
            manifest_targets.parent.mkdir(parents=True)
            manifest_targets.write_text('<Project><PropertyGroup><B>1</B></PropertyGroup></Project>')

            seen_keys = []

            def fake_cached(project_str, key):
                seen_keys.append(key)
                return ('Hexalith.Tenants.Contracts',)

            with patch.object(live_plans, '_cached_enrolled_packages', side_effect=fake_cached):
                live_plans._enrolled_packages(project, repo)
                live_plans._enrolled_packages(project, repo)
                packages_props.write_text('<Project><PropertyGroup><A>2</A></PropertyGroup></Project>')
                live_plans._enrolled_packages(project, repo)
                manifest_targets.write_text('<Project><PropertyGroup><B>2</B></PropertyGroup></Project>')
                live_plans._enrolled_packages(project, repo)

            self.assertEqual(seen_keys[0], seen_keys[1])
            self.assertNotEqual(seen_keys[1], seen_keys[2])
            self.assertNotEqual(seen_keys[2], seen_keys[3])
            key_paths = {entry[0] for entry in seen_keys[0]}
            self.assertIn(str(packages_props), key_paths)
            self.assertIn(str(manifest_targets), key_paths)


class LiveKindCoverageTests(unittest.TestCase):
    """Per-kind live coverage, plan-backed selections, orphan plans, reports and the restored binding."""
    HOST = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'

    @classmethod
    def setUpClass(cls):
        from concurrent.futures import ThreadPoolExecutor
        import subprocess
        from live_plans import HeadProcess
        policy = json.loads((ROOT / 'tools/dependency-policy.json').read_text())
        project = ROOT / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
        packages_list = list(policy['modules'])

        def read_inventory(package):
            receipt = json.loads((ROOT / 'tools/conformance-vectors/v1/current/modules' / package / 'approval.json').read_text())
            inventory = ROOT / 'tools/inventory-coverage/v1' / (receipt['module'] + '-approved.json')
            with tempfile.TemporaryDirectory() as home:
                head = HeadProcess(cls.HOST, home, 30)
                result = subprocess.run(head._base() + ['--inventory', str(inventory)], env=head.env,
                                        capture_output=True, text=True, timeout=30)
            if result.returncode != 0 or json.loads(result.stdout) != []:
                raise AssertionError(f'{package}: unexpected inventory result ({result.returncode}): {result.stdout!r}')
            return package, (inventory, tuple(line.removeprefix('reported: ') for line in result.stderr.splitlines()
                                              if line.startswith('reported: ')))

        def read_enrolled():
            evaluation = subprocess.run(['dotnet', 'msbuild', str(project), '-p:Configuration=Release', '-getItem:PackageReference'],
                                        cwd=ROOT, capture_output=True, text=True, check=True)
            return tuple(item['Identity'] for item in json.loads(evaluation.stdout)['Items']['PackageReference']
                         if any(key.casefold() == 'hexalithcontracts' and value.casefold() == 'true'
                                for key, value in item.items()))

        with ThreadPoolExecutor(max_workers=len(packages_list) + 1) as pool:
            enrolled_future = pool.submit(read_enrolled)
            inventory_futures = [pool.submit(read_inventory, package) for package in packages_list]
            cls._cached_enrolled_packages = enrolled_future.result()
            cls._cached_inventory_reports = dict(future.result() for future in inventory_futures)

        assets = json.loads((project.parent / 'obj/project.assets.json').read_text())
        cls._cached_restored_versions = {identity.rsplit('/', 1)[0].casefold(): identity.rsplit('/', 1)[1]
                                         for identity, library in assets['libraries'].items() if library['type'] == 'package'}
        cls._cached_package_vectors = {}
        for package in cls._cached_enrolled_packages:
            directory = ROOT / 'tools/conformance-vectors/v1/current/modules' / package
            receipt = json.loads((directory / 'approval.json').read_text())
            vectors = [(relative, json.loads((directory / relative).read_text()))
                       for relative in sorted(receipt['vectorFilesSha256'])]
            cls._cached_package_vectors[package] = (receipt, vectors)

    def test_each_declared_kind_needs_a_plan_backed_vector(self):
        from live_plans import require_live_kinds
        operations = {'module.write': 'command', 'module.read': 'query', 'module.list': 'query'}
        require_live_kinds('module', operations, {'module.write', 'module.list'})
        for planned, kind in [({'module.write'}, 'query'), ({'module.read', 'other.write'}, 'command'), (set(), 'command')]:
            with self.subTest(planned=planned):
                with self.assertRaises(VectorError) as failure:
                    require_live_kinds('module', operations, planned)
                self.assertEqual(f"module: Operation kind '{kind}' has no approved live vector with a companion plan.",
                                 str(failure.exception))
        require_live_kinds('module', {'module.read': 'query'}, {'module.read'})

    def test_every_plan_needs_an_approved_vector(self):
        from live_plans import plan_operations, require_plans_have_vectors
        require_plans_have_vectors({'module.read'}, {'module.read', 'module.loopback-only'})
        with self.assertRaises(VectorError) as failure:
            require_plans_have_vectors({'module.read', 'module.zeta', 'module.orphan'}, {'module.read'})
        self.assertEqual('Live plan(s) without an approved vector: module.orphan, module.zeta.', str(failure.exception))
        with tempfile.TemporaryDirectory() as directory:
            for name in ['module.read.json', 'module.write.json', 'notes.txt']:
                (Path(directory) / name).write_text('{}')
            self.assertEqual({'module.read', 'module.write'}, plan_operations(Path(directory)))

    def inventory_reports(self):
        """Read the inventory producer directly, independently of runner report forwarding."""
        return {package: (inventory, list(reports)) for package, (inventory, reports) in self._cached_inventory_reports.items()}

    def expected_reports(self, output, inventory_reports, approval_version=None, vector_version=None, extra_inventory_reports=()):
        """Require every current report in its phase order, including controlled version mutations."""
        expected = []
        for package in self._cached_enrolled_packages:
            receipt, vectors = self._cached_package_vectors[package]
            version = self._cached_restored_versions[package.casefold()]
            approved = receipt['version'] if approval_version is None else approval_version
            if approved != version:
                expected.append(f'{package}: approval receipt version {approved} differs from restored package version '
                                f'{version}; reported, not failed.')
            for relative, vector in vectors:
                selected = vector['package']['version'] if vector_version is None else vector_version
                if selected != version:
                    frozen = output / 'inputs' / package / relative
                    expected.append(f'{frozen}:/package/version: vector {vector["package"]["id"]}@{selected} '
                                    f'differs from release artifact version {version}; reported, not failed')
            inventory, producer_reports = inventory_reports[package]
            frozen = output / 'inputs' / package / 'inventory.json'
            for report in producer_reports:
                self.assertTrue(report.startswith(str(inventory) + ':'), report)
                expected.append(str(frozen) + report[len(str(inventory)):])
            for report in extra_inventory_reports:
                if report not in expected:
                    expected.append(report)
        return expected

    def preflight(self, plans=None, *, expected_inventory_reports=None, expected_approval_version=None,
                  expected_vector_version=None, expected_extra_inventory_reports=(), **patches):
        import live_plans
        from unittest.mock import patch
        inventory_reports = self.inventory_reports() if expected_inventory_reports is None else expected_inventory_reports
        real = live_plans.plan_operations(ROOT / 'tools/live-topology/plans-current')
        with tempfile.TemporaryDirectory() as directory, patch.object(live_plans, 'check_dependencies'), \
                patch.object(live_plans, 'plan_operations', return_value=real if plans is None else plans(real)):
            for name, value in patches.items():
                self.enterContext(patch.object(live_plans, name, value))
            reports = []
            selections = live_plans.preflight(self.HOST, Path(directory), operation='parties.list-parties', reports=reports)
            self.expected_current_reports = self.expected_reports(Path(directory), inventory_reports, expected_approval_version,
                                                                  expected_vector_version, expected_extra_inventory_reports)
            return selections, json.loads((Path(directory) / 'bindings.json').read_text()), reports

    def test_vector_without_a_plan_stays_loopback_only(self):
        selections, bindings, reports = self.preflight(lambda real: real - {'tenants.get-tenant-audit'})
        self.assertEqual(['parties.list-parties'], [item['operation'] for item in selections])
        operations = sorted(item['operation'] for item in bindings)
        self.assertNotIn('tenants.get-tenant-audit', operations)
        planned = {path.stem for path in (ROOT / 'tools/live-topology/plans-current').glob('*.json')} - {'tenants.get-tenant-audit'}
        self.assertEqual(sorted(vector['operation'] for vector in
                                (json.loads(path.read_text()) for path in
                                 (ROOT / 'tools/conformance-vectors/v1/current/modules').rglob('*.vector.json'))
                                if vector['operation'] in planned), operations)
        self.assertEqual(self.expected_current_reports, reports)

    def test_missing_live_operation_shape_fails_naming_module_shape_and_operations(self):
        import live_plans
        from live_plans import HeadProcess, require_live_shapes
        require_live_shapes('module', {'module.a': 'shape-1', 'module.b': 'shape-1', 'module.c': 'shape-2'}, {'module.a', 'module.c'})
        with self.assertRaises(VectorError) as unit_failure:
            require_live_shapes('module', {'module.a': 'shape-1', 'module.b': 'shape-1', 'module.c': 'shape-2'}, {'module.a'})
        self.assertEqual(
            "module: Operation Shape 'shape-2' has no live companion plan or independent proof (operations: module.c).",
            str(unit_failure.exception),
        )
        with tempfile.TemporaryDirectory() as home:
            shapes = live_plans._manifest_shapes(HeadProcess(self.HOST, home, 30), 'Hexalith.Parties.Contracts')
        expected_shape = shapes['parties.get-party']
        with self.assertRaises(VectorError) as failure:
            self.preflight(lambda real: real - {'parties.get-party'})
        self.assertEqual(
            f"parties: Operation Shape '{expected_shape}' has no live companion plan or independent proof (operations: parties.get-party).",
            str(failure.exception),
        )

    def test_current_independent_proofs_account_for_uncovered_projects_shape(self):
        import live_plans
        manifest = ROOT / 'tools/live-topology' / live_plans.INDEPENDENT_PROOFS_FILE
        plans = live_plans.plan_operations(ROOT / 'tools/live-topology/plans-current')
        with tempfile.TemporaryDirectory() as directory:
            frozen = Path(directory) / 'inputs' / live_plans.INDEPENDENT_PROOFS_FILE
            proofs = live_plans.load_independent_proofs(manifest, frozen, plans=plans)
            self.assertEqual({'projects.describe'}, set(proofs))
            self.assertEqual('projects-qualification', proofs['projects.describe']['case'])
            self.assertEqual(manifest.read_bytes(), frozen.read_bytes())
            selections = live_plans.preflight(self.HOST, Path(directory) / 'preflight', operation='parties.list-parties')
            self.assertEqual(['parties.list-parties'], [item['operation'] for item in selections])
            self.assertTrue((Path(directory) / 'preflight/inputs' / live_plans.INDEPENDENT_PROOFS_FILE).is_file())
            bindings = json.loads((Path(directory) / 'preflight/bindings.json').read_text())
            self.assertEqual(sorted(plans), sorted(item['operation'] for item in bindings))
            self.assertNotIn('projects.describe', {item['operation'] for item in bindings})

    def test_missing_or_empty_independent_proofs_cannot_waive_uncovered_shape(self):
        import live_plans
        from unittest.mock import patch
        from live_plans import HeadProcess
        with tempfile.TemporaryDirectory() as home:
            shapes = live_plans._manifest_shapes(HeadProcess(self.HOST, home, 30), 'Hexalith.Projects.Contracts')
        expected_shape = shapes['projects.describe']
        with patch.object(live_plans, 'INDEPENDENT_PROOFS_FILE', 'nonexistent-independent-proofs.json'), \
                self.assertRaisesRegex(VectorError, 'missing or non-regular independent live proofs manifest'):
            self.preflight()
        with patch.object(live_plans, 'load_independent_proofs', return_value={}), \
                self.assertRaises(VectorError) as failure:
            self.preflight()
        self.assertEqual(
            f"projects: Operation Shape '{expected_shape}' has no live companion plan or independent proof (operations: projects.describe).",
            str(failure.exception),
        )

    def test_invalid_independent_proof_bindings_are_rejected(self):
        import live_plans
        valid_manifest = json.loads((ROOT / 'tools/live-topology' / live_plans.INDEPENDENT_PROOFS_FILE).read_text())
        valid_entry = valid_manifest['proofs'][0]
        plans = live_plans.plan_operations(ROOT / 'tools/live-topology/plans-current')

        # Direct manifest schema, case, duplicate, plan-overlap, symlink, and digest validation.
        cases = [
            ('non-dict-root', lambda _d: [], 'exact keys schemaVersion and proofs'),
            ('non-dict-root-key-list', lambda _d: ['schemaVersion', 'proofs'], 'exact keys schemaVersion and proofs'),
            ('non-list-proofs', lambda d: dict(d, proofs={}), 'proofs must be a JSON array'),
            ('non-dict-entry', lambda d: dict(d, proofs=[sorted(live_plans.INDEPENDENT_PROOF_FIELDS)]), 'exact keys'),
            ('unknown-top-key', lambda d: {**d, 'extra': True}, 'exact keys schemaVersion and proofs'),
            ('wrong-schema-version', lambda d: {**d, 'schemaVersion': 2}, 'unsupported independent live proofs schemaVersion'),
            ('bool-schema-version', lambda d: {**d, 'schemaVersion': True}, 'unsupported independent live proofs schemaVersion'),
            ('unknown-entry-key', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'waive': True}]}, 'exact keys'),
            ('empty-string-field', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'method': ''}]}, 'nonempty trimmed string'),
            ('non-string-field', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'method': 123}]}, 'nonempty trimmed string'),
            ('blank-field', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'method': '   '}]}, 'nonempty trimmed string'),
            ('bad-hex-digest', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'vectorSha256': 'Z' * 64}]}, '64 lowercase hexadecimal'),
            ('unknown-case', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'case': 'unknown-case'}]}, 'unknown CI independent case'),
            ('unknown-class', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'class': 'WrongClass'}]}, 'unknown CI independent case'),
            ('unknown-method', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'method': 'WrongMethod'}]}, 'unknown CI independent case'),
            ('duplicate-operation', lambda d: {**d, 'proofs': [d['proofs'][0], copy.deepcopy(d['proofs'][0])]}, 'duplicate independent proof'),
            ('plan-overlap', lambda d: {**d, 'proofs': [{**d['proofs'][0], 'operation': 'projects.list'}]}, 'overlaps with a companion plan'),
        ]
        for name, build_doc, expected_message in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                doc = build_doc(copy.deepcopy(valid_manifest))
                path = Path(directory) / 'proofs.json'
                path.write_text(json.dumps(doc))
                with self.assertRaisesRegex(VectorError, expected_message):
                    live_plans.load_independent_proofs(path, Path(directory) / 'frozen.json', plans=plans)

        with self.subTest(case='symlink-manifest'), tempfile.TemporaryDirectory() as directory:
            real_file = Path(directory) / 'real.json'
            real_file.write_text(json.dumps(valid_manifest))
            link = Path(directory) / 'link.json'
            link.symlink_to(real_file)
            with self.assertRaisesRegex(VectorError, 'missing or non-regular independent live proofs manifest'):
                live_plans.load_independent_proofs(link, Path(directory) / 'frozen.json', plans=plans)

        # End-to-end preflight checks for wrong vectorSha256, orphan entry, and plan overlap.
        from unittest.mock import patch
        with self.subTest(case='preflight-wrong-digest'):
            bad = dict(valid_entry, vectorSha256='0' * 64)
            with patch.object(live_plans, 'load_independent_proofs', return_value={'projects.describe': bad}), \
                    self.assertRaisesRegex(VectorError, "projects.describe.*vectorSha256.*does not match approved vector digest"):
                self.preflight()

        with self.subTest(case='preflight-orphan-entry'):
            orphan = dict(valid_entry, operation='projects.nonexistent')
            with patch.object(live_plans, 'load_independent_proofs', return_value={
                        'projects.describe': valid_entry,
                        'projects.nonexistent': orphan,
                    }), \
                    self.assertRaisesRegex(VectorError, 'Independent live proof\\(s\\) without an approved vector: projects\\.nonexistent\\.'):
                self.preflight()

        with self.subTest(case='preflight-plan-overlap'):
            with self.assertRaisesRegex(VectorError, "overlaps with a companion plan"):
                self.preflight(lambda real: real | {'projects.describe'})

    def test_missing_live_kind_fails_naming_the_module_and_kind(self):
        # Derived from the approved vectors, so a Parties amendment that adds a planned query needs no edit here.
        documents = (json.loads(path.read_text()) for path in
                     (ROOT / 'tools/conformance-vectors/v1/current/modules/Hexalith.Parties.Contracts').glob('*.vector.json'))
        queries = {document['operation'] for document in documents if document['kind'] == 'query'}
        self.assertTrue(queries)
        with self.assertRaises(VectorError) as failure:
            self.preflight(lambda real: real - queries)
        self.assertEqual("parties: Operation kind 'query' has no approved live vector with a companion plan.", str(failure.exception))

    def test_live_preflight_rechecks_operation_shape_coverage_with_the_host_shapes(self):
        import live_plans
        real_shapes = live_plans._manifest_shapes

        def with_uncovered_shape(head, package):
            shapes = real_shapes(head, package)
            return dict(shapes, **{'parties.extra': 'uncovered-shape'}) if package.casefold() == 'hexalith.parties.contracts' else shapes
        with self.assertRaises(VectorError) as failure:
            self.preflight(_manifest_shapes=with_uncovered_shape)
        self.assertEqual("parties: Operation Shape 'uncovered-shape' has no approved vector (operations: parties.extra).",
                         str(failure.exception))

    def test_vector_version_differences_reach_the_preflight_reports(self):
        import validate
        from unittest.mock import patch
        real_load = validate._load_json
        older = []

        def older_vectors(path):
            document = real_load(path)
            if not Path(path).name.endswith('.vector.json'):
                return document
            if str(path) not in [item[0] for item in older]:
                older.append((str(path), document['package']['id']))
            return dict(document, package=dict(document['package'], version='0.0.1'))
        self.enterContext(patch.object(validate, '_load_json', older_vectors))
        selections, bindings, reports = self.preflight(expected_vector_version='0.0.1')
        restored = {binding['packageId'].casefold(): binding['version'] for binding in bindings}
        self.assertEqual(len(list((ROOT / 'tools/conformance-vectors/v1/current/modules').rglob('*.vector.json'))), len(older))
        self.assertEqual(self.expected_current_reports, reports)
        self.assertEqual([f'{path}:/package/version: vector {package}@0.0.1 differs from release artifact version '
                          f'{restored[package.casefold()]}; reported, not failed' for path, package in older],
                         [report for report in reports if ':/package/version:' in report])
        self.assertEqual(['parties.list-parties'], [item['operation'] for item in selections])

    def test_orphan_plan_fails_preflight(self):
        with self.assertRaises(VectorError) as failure:
            self.preflight(lambda real: real | {'parties.retired-operation'})
        self.assertEqual('Live plan(s) without an approved vector: parties.retired-operation.', str(failure.exception))

    def test_version_difference_is_reported_and_the_binding_uses_the_restored_package(self):
        import live_plans
        real_load = live_plans._load_json
        def older_receipt(path):
            document = real_load(path)
            return dict(document, version='0.0.1') if Path(path).name == 'approval.json' else document
        selections, bindings, reports = self.preflight(expected_approval_version='0.0.1', _load_json=older_receipt)
        restored = {binding['packageId']: (binding['version'], binding['artifactHash']) for binding in bindings}
        assets = json.loads((ROOT / 'src/Hexalith.McpCli/obj/project.assets.json').read_text())
        # The expected versions come from the restored assets, so a version-only module release needs no edit here.
        restored_versions = {key.rsplit('/', 1)[0].casefold(): key.rsplit('/', 1)[1]
                             for key, library in assets['libraries'].items() if library['type'] == 'package'}
        self.assertTrue(restored)
        self.assertEqual(self.expected_current_reports, reports)
        self.assertEqual([f'{package}: approval receipt version 0.0.1 differs from restored package version '
                          f'{restored_versions[package.casefold()]}; reported, not failed.' for package in restored],
                         [report for report in reports if ': approval receipt version ' in report])
        for package, (version, artifact_hash) in restored.items():
            identity = f'{package}/{version}'
            self.assertIn(identity, assets['libraries'])
            self.assertEqual(live_plans.restored_package(assets, identity, assets['libraries'][identity])[1]['artifactHash'], artifact_hash)
        self.assertEqual(['parties.list-parties'], [item['operation'] for item in selections])

    def test_discovery_must_equal_the_flagged_package_manifests(self):
        import live_plans
        real_cli = live_plans.HeadProcess.cli
        def cli(head, arguments, *rest, **kwargs):
            code, document = real_cli(head, arguments, *rest, **kwargs)
            if arguments[:2] == ['operations', 'tenants']:
                document = dict(document, operations=document['operations'][1:])
            return code, document
        with self.assertRaises(VectorError) as failure:
            self.preflight(HeadProcess=type('Head', (live_plans.HeadProcess,), {'cli': cli}))
        self.assertEqual('Complete production Catalog discovery differs from the flagged package manifests.', str(failure.exception))

    def test_inventory_reports_are_forwarded_without_failing(self):
        import live_plans
        import subprocess
        real_run = subprocess.run
        def run(arguments, **kwargs):
            result = real_run(arguments, **kwargs)
            if '--inventory' in arguments:
                return subprocess.CompletedProcess(arguments, result.returncode, result.stdout,
                                                   result.stderr + 'reported: inventory.json:public operation x: reported\nother line\n')
            return result
        from unittest.mock import patch
        expected_inventory = self.inventory_reports()
        with patch.object(live_plans.subprocess, 'run', side_effect=run):
            _, _, reports = self.preflight(expected_inventory_reports=expected_inventory,
                                           expected_extra_inventory_reports=['inventory.json:public operation x: reported'])
        self.assertEqual(self.expected_current_reports, reports)

    def test_parallel_preflight_propagates_worker_validation_error(self):
        import threading
        import live_plans
        from unittest.mock import patch
        real_validate = live_plans.validate_call
        lock = threading.Lock()
        seen = 0
        def fail_second(head, call):
            nonlocal seen
            with lock:
                seen += 1
                current = seen
            if current == 2:
                raise VectorError('simulated parallel preflight worker failure')
            return real_validate(head, call)
        with patch.object(live_plans, 'validate_call', side_effect=fail_second):
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(VectorError, 'simulated parallel preflight worker failure'):
                    live_plans.preflight(self.HOST, Path(directory) / 'preflight', ROOT)


class InventoryAdapterReportTests(unittest.TestCase):
    """The real built adapter keeps its stdout findings array and exit code and reports on stderr."""
    HOST = LiveKindCoverageTests.HOST

    def inventory(self, home, mutate):
        document = json.loads((ROOT / 'tools/inventory-coverage/v1/parties-approved.json').read_text())
        mutate(document)
        path = Path(home) / 'inventory.json'
        path.write_text(json.dumps(document))
        return path

    def run_adapter(self, home, path):
        import subprocess
        from live_plans import HeadProcess
        head = HeadProcess(self.HOST, home, 30)
        return subprocess.run(head._base() + ['--inventory', str(path)], env=head.env, capture_output=True, text=True,
                              timeout=60, check=False)

    def test_unmentioned_operation_is_reported_on_stderr_without_a_finding(self):
        removed = {}
        def drop_target(document):
            removed.update(next(target for target in document['targets'] if target['name'] == 'parties.list-parties'))
            document['targets'].remove(removed)
            for row in document['legacyRows']:
                row['targetIds'] = [identity for identity in row['targetIds'] if identity != removed['id']]
        with tempfile.TemporaryDirectory() as home:
            path = self.inventory(home, drop_target)
            result = self.run_adapter(home, path)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('[]\n', result.stdout)
        self.assertEqual(f"reported: {path}:internal operation parties.list-parties: reported, not failed; no inventory row "
                         f"mentions this cataloged operation / '{removed['contractType']}'.\n"
                         f"reported: {path}:public operation parties.list-parties: reported, not failed; no inventory row "
                         "mentions this cataloged operation.\n", result.stderr)

    def test_findings_stay_on_stdout_with_a_failing_exit_code(self):
        def pending(document):
            document['legacyRows'][0]['approval']['status'] = 'pending'
        with tempfile.TemporaryDirectory() as home:
            path = self.inventory(home, pending)
            result = self.run_adapter(home, path)
        self.assertEqual(1, result.returncode)
        self.assertEqual([f"{path}:row L01: approval.status must be 'approved'; actual 'pending'."], json.loads(result.stdout))
        self.assertEqual('', result.stderr)


class AdapterDependencyTests(unittest.TestCase):
    def test_actual_built_adapter_matches_restored_production_closure(self):
        import live_plans
        host = ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        assets = json.loads((ROOT / 'src/Hexalith.McpCli/obj/project.assets.json').read_text())
        live_plans.check_adapter_dependencies(host, assets)

    def fixture(self, root):
        import base64
        import hashlib
        import zipfile
        root = Path(root)
        host = root / 'adapter.dll'
        host.write_bytes(b'fixture adapter')
        target = '.NETCoreApp,Version=v11.0'
        assets = {'libraries': {}, 'targets': {target: {}}, 'packageFolders': {str(root / 'cache'): {}}}
        deps = {'runtimeTarget': {'name': target}, 'libraries': {}, 'targets': {target: {}}}
        for name, filename in [('Gateway.Client', 'Gateway.Client.dll'), ('Example.Contracts', 'Example.Contracts.dll'),
                               ('Shared.Framework', 'System.Runtime.dll')]:
            identity = name + '/1.0.0'
            relative = name.lower() + '/1.0.0'
            package = root / 'cache' / relative / (name.lower() + '.1.0.0.nupkg')
            package.parent.mkdir(parents=True)
            content = (name + ' approved runtime assembly').encode()
            asset = 'lib/net11.0/' + filename
            with zipfile.ZipFile(package, 'w') as archive: archive.writestr(asset, content)
            content_hash = base64.b64encode(hashlib.sha512(package.read_bytes()).digest()).decode()
            assets['libraries'][identity] = {'type': 'package', 'path': relative, 'sha512': content_hash}
            assets['targets'][target][identity] = {'runtime': {asset: {}}}
            if name != 'Shared.Framework':
                (root / filename).write_bytes(content)
                deps['libraries'][identity] = {'type': 'package', 'sha512': 'sha512-' + content_hash}
                deps['targets'][target][identity] = {'runtime': {asset: {}}}
        host.with_suffix('.deps.json').write_text(json.dumps(deps))
        return host, assets, deps

    def test_adapter_closure_rejects_stale_private_bytes_and_dependency_metadata(self):
        import live_plans
        from unittest.mock import patch
        for defect in [None, 'bytes', 'identity', 'dependency-reference', 'content-hash', 'runtime-asset', 'shared-private-override']:
            with self.subTest(defect=defect), tempfile.TemporaryDirectory() as directory:
                host, assets, deps = self.fixture(directory)
                identity = 'Gateway.Client/1.0.0'
                if defect == 'bytes': (host.parent / 'Gateway.Client.dll').write_bytes(b'stale gateway client build')
                if defect == 'identity': deps['libraries']['Gateway.Client/0.9.0'] = deps['libraries'].pop(identity)
                if defect == 'dependency-reference': deps['targets'][deps['runtimeTarget']['name']][identity]['dependencies'] = {'Example.Contracts': '0.9.0'}
                if defect == 'content-hash': deps['libraries'][identity]['sha512'] = 'sha512-wrong'
                if defect == 'runtime-asset': deps['targets'][deps['runtimeTarget']['name']][identity]['runtime'] = {'lib/net9.0/Gateway.Client.dll': {}}
                if defect == 'shared-private-override': (host.parent / 'System.Runtime.dll').write_bytes(b'unreviewed private override')
                host.with_suffix('.deps.json').write_text(json.dumps(deps))
                with patch.object(live_plans, 'shared_runtime_assemblies', return_value={'System.Runtime.dll'}):
                    if defect:
                        with self.assertRaisesRegex((VectorError, RuntimeError), 'differ|missing'):
                            live_plans.check_adapter_dependencies(host, assets)
                    else:
                        live_plans.check_adapter_dependencies(host, assets)

    def test_rid_runtime_assets_verify_present_bytes_and_restored_inventory(self):
        import base64
        import hashlib
        import live_plans
        import zipfile
        from unittest.mock import patch
        for defect in [None, 'absent-other-os', 'bytes', 'unrestored-asset', 'rid', 'asset-type',
                       'flat-approved', 'flat-fallback', 'flat-stale', 'flat-stale-beside-nested', 'flat-undeclared']:
            with self.subTest(defect=defect), tempfile.TemporaryDirectory() as directory:
                host, assets, deps = self.fixture(directory)
                identity = 'Gateway.Client/1.0.0'
                target = deps['runtimeTarget']['name']
                flat = defect is not None and defect.startswith('flat-')
                filename = 'Gateway.Helper.dll' if flat else 'Gateway.Client.dll'
                asset = 'runtimes/win/lib/net11.0/' + filename
                metadata = {'rid': 'win', 'assetType': 'runtime'}
                deps['targets'][target][identity]['runtimeTargets'] = {asset: metadata.copy()}
                assets['targets'][target][identity]['runtimeTargets'] = {} if defect == 'unrestored-asset' else {asset: metadata}
                if defect == 'rid': deps['targets'][target][identity]['runtimeTargets'][asset]['rid'] = 'linux-x64'
                if defect == 'asset-type': deps['targets'][target][identity]['runtimeTargets'][asset]['assetType'] = 'native'
                package = host.parent / 'cache/gateway.client/1.0.0/gateway.client.1.0.0.nupkg'
                with zipfile.ZipFile(package, 'a') as archive:
                    archive.writestr(asset, b'approved RID assembly')
                    if flat:
                        fallback = 'runtimes/unix/lib/net11.0/' + filename
                        metadata = {'rid': 'unix', 'assetType': 'runtime'}
                        archive.writestr(fallback, b'approved fallback assembly')
                        deps['targets'][target][identity]['runtimeTargets'][fallback] = metadata
                        assets['targets'][target][identity]['runtimeTargets'][fallback] = metadata.copy()
                if defect == 'flat-undeclared':
                    del deps['targets'][target][identity]['runtimeTargets']
                content_hash = base64.b64encode(hashlib.sha512(package.read_bytes()).digest()).decode()
                assets['libraries'][identity]['sha512'] = content_hash
                deps['libraries'][identity]['sha512'] = 'sha512-' + content_hash
                host.with_suffix('.deps.json').write_text(json.dumps(deps))
                if defect not in ('absent-other-os', 'flat-approved', 'flat-fallback', 'flat-stale', 'flat-undeclared'):
                    output = host.parent / asset
                    output.parent.mkdir(parents=True)
                    output.write_bytes(b'stale RID assembly' if defect == 'bytes' else b'approved RID assembly')
                if flat:
                    flat_bytes = {
                        'flat-approved': b'approved RID assembly',
                        'flat-fallback': b'approved fallback assembly',
                    }.get(defect, b'stale flattened RID assembly')
                    (host.parent / filename).write_bytes(flat_bytes)
                with patch.object(live_plans, 'shared_runtime_assemblies', return_value={'System.Runtime.dll'}):
                    if defect == 'flat-undeclared':
                        with self.assertRaisesRegex(VectorError, 'present executable RID runtime asset is undeclared'):
                            live_plans.check_adapter_dependencies(host, assets)
                    elif defect in ('bytes', 'flat-stale', 'flat-stale-beside-nested', 'unrestored-asset', 'rid', 'asset-type'):
                        message = ('private runtime DLL bytes differ' if defect in ('bytes', 'flat-stale', 'flat-stale-beside-nested')
                                   else 'RID runtime asset differs')
                        with self.assertRaisesRegex(VectorError, message):
                            live_plans.check_adapter_dependencies(host, assets)
                    else:
                        live_plans.check_adapter_dependencies(host, assets)

    def test_genuine_stale_compiled_gateway_client_is_rejected_with_current_deps(self):
        import base64
        import hashlib
        import live_plans
        import shutil
        import subprocess
        import zipfile
        from unittest.mock import patch
        sdk = subprocess.run(['dotnet', '--list-sdks'], capture_output=True, text=True, timeout=30, check=True).stdout.splitlines()[-1]
        sdk_version, sdk_root = sdk.split(' ', 1)
        compiler = Path(sdk_root.strip('[]')) / sdk_version / 'Roslyn/bincore/csc.dll'
        runtime = next(line for line in subprocess.run(['dotnet', '--list-runtimes'], capture_output=True, text=True,
                       timeout=30, check=True).stdout.splitlines() if line.startswith('Microsoft.NETCore.App 11.'))
        _, runtime_version, runtime_root = runtime.split(maxsplit=2)
        corelib = Path(runtime_root.strip('[]')) / runtime_version / 'System.Private.CoreLib.dll'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host, assets, deps = self.fixture(root)
            binaries = []
            for version in ['1.0.0.0', '0.9.0.0']:
                build = root / version
                build.mkdir()
                source = build / 'Client.cs'
                source.write_text('[assembly:System.Reflection.AssemblyVersion("' + version + '")] public class GatewayClient { public int Revision => ' + ('1' if version.startswith('1') else '0') + '; }')
                assembly = build / 'Gateway.Client.dll'
                subprocess.run(['dotnet', str(compiler), '-nologo', '-target:library', '-out:' + str(assembly),
                                '-reference:' + str(corelib), str(source)], capture_output=True, text=True, timeout=30, check=True)
                binaries.append(assembly)
            identity = 'Gateway.Client/1.0.0'
            package = root / 'cache/gateway.client/1.0.0/gateway.client.1.0.0.nupkg'
            with zipfile.ZipFile(package, 'w') as archive:
                archive.write(binaries[0], 'lib/net11.0/Gateway.Client.dll')
            content_hash = base64.b64encode(hashlib.sha512(package.read_bytes()).digest()).decode()
            assets['libraries'][identity]['sha512'] = content_hash
            deps['libraries'][identity]['sha512'] = 'sha512-' + content_hash
            host.with_suffix('.deps.json').write_text(json.dumps(deps))
            shutil.copyfile(binaries[0], host.parent / 'Gateway.Client.dll')
            with patch.object(live_plans, 'shared_runtime_assemblies', return_value={'System.Runtime.dll'}):
                live_plans.check_adapter_dependencies(host, assets)
                shutil.copyfile(binaries[1], host.parent / 'Gateway.Client.dll')
                with self.assertRaisesRegex(VectorError, 'Gateway.Client.dll.*private runtime DLL bytes differ'):
                    live_plans.check_adapter_dependencies(host, assets)
