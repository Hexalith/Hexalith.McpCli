"""Current vector amendments are bounded and historical evidence stays immutable."""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import native_cohort

ROOT = Path(__file__).resolve().parents[2]


class CurrentCohortTests(unittest.TestCase):
    def test_historical_native_selection_and_all_vectors_and_plans_are_preserved(self):
        authority = json.loads((ROOT / 'evidence/release-maintenance-20261112/current-cohort/authorization.json').read_text())
        for relative, digest in authority['historicalInputs'].items():
            with self.subTest(path=relative):
                self.assertEqual(digest, hashlib.sha256((ROOT / relative).read_bytes()).hexdigest())
        self.assertEqual(authority['historicalNativeRuntimeSha256'], hashlib.sha256(
            (ROOT / 'tools/live-topology/native-runtime.json').read_bytes()).hexdigest())
        self.assertIs(False, authority['runtimeAcceptance'])

    def test_current_vectors_only_change_package_versions_party_hints_and_two_command_keys(self):
        legacy = ROOT / 'tools/conformance-vectors/v1/modules'
        current = ROOT / 'tools/conformance-vectors/v1/current/modules'
        legacy_vectors = {p.relative_to(legacy) for p in legacy.rglob('*.vector.json')}
        legacy_packages = {p.parts[0] for p in legacy_vectors}
        current_legacy_vectors = {p.relative_to(current) for p in current.rglob('*.vector.json')
                                  if p.relative_to(current).parts[0] in legacy_packages}
        self.assertEqual(legacy_vectors, current_legacy_vectors)
        changes = []
        keyed_commands = {
            'parties.update-party': '01J9MZHXT3RKM0VWXRXGSJDATM',
            'tenants.update-tenant': '01JAT0V8M4XQ4K3W5Z6Y7B8C9E',
        }

        def transform(value, package):
            if isinstance(value, dict):
                if value.get('id') == package and 'version' in value:
                    value['version'] = {'Hexalith.Parties.Contracts': '3.1.1', 'Hexalith.Tenants.Contracts': '7.0.7'}[package]
                if 'projectionActorType' in value and package == 'Hexalith.Parties.Contracts':
                    self.assertIn(value['projectionActorType'], ('PartyDetailProjectionQueryActor', 'PartyIndexProjectionQueryActor'))
                    self.assertEqual('party', value['domain'])
                    self.assertIn(value['projectionType'], ('party-detail', 'party-index'))
                    changes.append(value.pop('projectionActorType'))
                for child in value.values(): transform(child, package)
            elif isinstance(value, list):
                for child in value: transform(child, package)
        for path in legacy.rglob('*.vector.json'):
            with self.subTest(vector=path.name):
                expected = json.loads(path.read_bytes())
                transform(expected, expected['package']['id'])
                vector = current / path.relative_to(legacy)
                operation = expected['operation']
                if operation in keyed_commands:
                    key = keyed_commands[operation]
                    self.assertRegex(key, r'\A[0-7][0-9A-HJKMNP-TV-Z]{25}\Z')
                    invocation = expected['invocation']
                    invocation['envelope']['idempotencyKey'] = key
                    invocation['expectedGateway']['body']['idempotencyKey'] = key
                    invocation['assertions'].append({'path': '/idempotencyKey', 'operator': 'equals', 'value': key})

                    approval = json.loads(vector.with_name('approval.json').read_bytes())
                    amendment = ROOT / approval['vectorAmendmentReference']
                    self.assertTrue(amendment.is_file())
                    approved_scope = amendment.read_text().split('<frozen-after-approval', 1)[1].split(
                        '</frozen-after-approval>', 1)[0]
                    self.assertIn(operation, approved_scope)
                    plan = json.loads((ROOT / f'tools/live-topology/plans-current/{operation}.json').read_bytes())
                    digest = hashlib.sha256(vector.read_bytes()).hexdigest()
                    self.assertEqual(digest, approval['vectorFilesSha256'][vector.name])
                    self.assertEqual(digest, plan['vectorSha256'])
                    self.assertEqual('command', expected['prerequisites'][0]['kind'])
                    self.assertEqual('query', expected['postconditions'][0]['kind'])
                self.assertEqual(expected, json.loads(vector.read_bytes()))
        self.assertTrue(changes)

    def test_manifest_accepts_retained_sdk42_tenants707_tuple(self):
        retained = json.loads((ROOT / 'tools/live-topology/native-runtime-current.json').read_text())
        retained['eventStoreVersion'] = '4.2.0'
        for source in retained['sources'].values():
            source['commit'] = 'a' * 40
        for package in retained['packages']:
            package['version'] = '4.2.0' if package['id'].startswith('Hexalith.EventStore.') else '7.0.7'
            package['sourceCommit'] = 'a' * 40
            package['sha256'] = 'b' * 64
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic-retained-selection.json'
            path.write_text(json.dumps(retained))
            self.assertEqual(retained, native_cohort.manifest(path))

    def test_manifest_accepts_each_closed_cohort_and_refuses_crossed_or_unknown_versions(self):
        old = native_cohort.manifest(ROOT / 'tools/live-topology/native-runtime.json')
        current = native_cohort.manifest(ROOT / 'tools/live-topology/native-runtime-current.json')
        self.assertEqual('4.1.0', old['eventStoreVersion'])
        self.assertEqual('6.0.0', current['eventStoreVersion'])
        self.assertNotIn('Hexalith.Projects', old['sources'])
        self.assertIn('Hexalith.Projects', current['sources'])
        missing = copy.deepcopy(current)
        del missing['sources']['Hexalith.Projects']
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'missing-projects.json'
            path.write_text(json.dumps(missing))
            with self.assertRaisesRegex(ValueError, 'complete exact public cohort'):
                native_cohort.manifest(path)
        for version, replace_packages in [('4.1.0', False), ('4.2.0', False), ('4.3.0', False), ('5.1.0-local', False),
                                          ('4.3.0', True), ('4.2.0', True), ('5.2.0', True)]:
            crossed = copy.deepcopy(current)
            crossed['eventStoreVersion'] = version
            if replace_packages:
                for package in crossed['packages']:
                    if package['id'].startswith('Hexalith.EventStore.'):
                        package['version'] = version
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'selection.json'
                path.write_text(json.dumps(crossed))
                with self.assertRaises(ValueError): native_cohort.manifest(path)


if __name__ == '__main__':
    unittest.main()
