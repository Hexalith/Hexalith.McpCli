"""Regression checks for restoring the exact approved artifact before enrollment validation."""
import base64
import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import check_enrolled
from check_enrolled import artifact_for, approved_vectors
from verify_artifact import (archive_hash, check_lint, evidence_run, manifest_shapes, resolved_packages, resolve_builds_props,
                             stderr_reports, verify)

MANIFEST = json.dumps([{'packageId': 'Module.Contracts', 'assemblyName': 'Module.Contracts',
                        'operations': [{'name': 'module.read', 'kind': 'query', 'shape': 'opaque-shape'}]}])


def write_restore_assets(project, cache, data, package_id='Module.Contracts', version='1.0.0', primary=None):
    relative = Path(package_id.lower()) / version.lower()
    archive = cache / relative / f'{package_id.lower()}.{version.lower()}.nupkg'
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(data)
    assets = project / 'obj/project.assets.json'
    assets.parent.mkdir(parents=True, exist_ok=True)
    document = json.loads(assets.read_text()) if assets.exists() else {'libraries': {}, 'packageFolders': {}}
    document['libraries'][f'{package_id}/{version}'] = {
        'type': 'package', 'path': relative.as_posix(), 'sha512': archive_hash(data),
    }
    if primary is not None:
        document['packageFolders'][str(primary)] = {}
    document['packageFolders'][str(cache)] = {}
    assets.write_text(json.dumps(document))
    return archive


class BuildsPropsResolutionTests(unittest.TestCase):
    def test_uses_declared_workspace_checkout_without_nested_initialization(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            repo = workspace / 'references/Hexalith.McpCli'
            repo.mkdir(parents=True)
            props = workspace / 'references/Hexalith.Builds/Props'
            props.mkdir(parents=True)
            (workspace / '.gitmodules').write_text('[submodule "Hexalith.Builds"]\n\tpath = references/Hexalith.Builds\n')
            with patch('verify_artifact.subprocess.run', return_value=subprocess.CompletedProcess([], 0, str(workspace) + '\n', '')):
                self.assertEqual(props, resolve_builds_props(repo))
            self.assertFalse((repo / 'references/Hexalith.Builds').exists())

    def test_enclosing_catalog_wins_over_an_existing_nested_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            repo = workspace / 'references/Hexalith.McpCli'
            nested = repo / 'references/Hexalith.Builds/Props'
            nested.mkdir(parents=True)
            props = workspace / 'references/Hexalith.Builds/Props'
            props.mkdir(parents=True)
            (workspace / '.gitmodules').write_text('[submodule "Hexalith.Builds"]\n\tpath = references/Hexalith.Builds\n')
            with patch('verify_artifact.subprocess.run', return_value=subprocess.CompletedProcess([], 0, str(workspace) + '\n', '')):
                self.assertEqual(props, resolve_builds_props(repo))

    def test_standalone_catalog_requires_its_own_declaration(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary)
            props = repo / 'references/Hexalith.Builds/Props'
            props.mkdir(parents=True)
            with patch('verify_artifact.subprocess.run', return_value=subprocess.CompletedProcess([], 0, '', '')):
                with self.assertRaisesRegex(FileNotFoundError, 'does not declare references/Hexalith.Builds'):
                    resolve_builds_props(repo)
                (repo / '.gitmodules').write_text('[submodule "Hexalith.Builds"]\n\tpath = references/Hexalith.Builds\n')
                self.assertEqual(props, resolve_builds_props(repo))

    def test_private_fixture_uses_supported_sibling_import_tree_without_nested_catalog(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = root / 'module'
            repo.mkdir()
            props = root / 'Hexalith.Builds/Props'
            props.mkdir(parents=True)
            with patch('verify_artifact.subprocess.run', return_value=subprocess.CompletedProcess([], 1, '', '')):
                self.assertEqual(props, resolve_builds_props(repo))
            self.assertFalse((repo / 'references/Hexalith.Builds').exists())

    def test_refuses_undeclared_workspace_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            repo = workspace / 'references/Hexalith.McpCli'
            repo.mkdir(parents=True)
            (workspace / 'references/Hexalith.Builds/Props').mkdir(parents=True)
            (workspace / '.gitmodules').write_text('[submodule "Other"]\n\tpath = references/Other\n')
            with patch('verify_artifact.subprocess.run', return_value=subprocess.CompletedProcess([], 0, str(workspace) + '\n', '')):
                with self.assertRaisesRegex(FileNotFoundError, 'does not declare references/Hexalith.Builds'):
                    resolve_builds_props(repo)


class EnrolledArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.artifact = self.root / 'module.contracts/1.0.0/module.contracts.1.0.0.nupkg'
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_bytes(b'exact restored package bytes')
        digest = base64.b64encode(hashlib.sha512(self.artifact.read_bytes()).digest()).decode('ascii')
        self.assets = {'libraries': {'Module.Contracts/1.0.0': {'type': 'package', 'path': 'module.contracts/1.0.0', 'sha512': digest}},
                       'packageFolders': {str(self.root): {}}}
        self.digest = 'sha512-' + digest
        self.receipt = {'packageId': 'Module.Contracts', 'version': '1.0.0', 'approvalReference': 'test-only owner fixture'}

    def test_returns_the_integrity_checked_restored_package_and_its_identity(self):
        reports = []
        artifact, restored = artifact_for(self.assets, 'Module.Contracts', self.receipt, reports)
        self.assertEqual(self.artifact, artifact)
        self.assertEqual(('Module.Contracts', '1.0.0', self.digest), (restored['id'], restored['version'], restored['artifactHash']))
        self.assertEqual([], reports)

    def test_package_identity_is_case_insensitive(self):
        self.receipt['packageId'] = 'MODULE.contracts'
        self.assertEqual(self.artifact, artifact_for(self.assets, 'module.CONTRACTS', self.receipt)[0])

    def test_replacing_restored_package_bytes_fails(self):
        self.artifact.write_bytes(b'same package version, different bytes')
        with self.assertRaisesRegex(RuntimeError, '^Module.Contracts/1.0.0: restored bytes differ from the assets content hash\\.$'):
            artifact_for(self.assets, 'Module.Contracts', self.receipt)

    def test_restored_integrity_binds_the_artifact_without_a_receipt_hash(self):
        self.artifact.write_bytes(b'new package bytes')
        self.assets['libraries']['Module.Contracts/1.0.0']['sha512'] = base64.b64encode(hashlib.sha512(self.artifact.read_bytes()).digest()).decode('ascii')
        artifact, restored = artifact_for(self.assets, 'Module.Contracts', self.receipt)
        self.assertEqual(self.artifact, artifact)
        self.assertEqual('sha512-' + self.assets['libraries']['Module.Contracts/1.0.0']['sha512'], restored['artifactHash'])

    def test_receipt_cannot_bind_an_artifact_hash(self):
        for value in [self.digest, 'sha512-other', None]:
            with self.subTest(value=value):
                receipt = dict(self.receipt, artifactHash=value)
                with self.assertRaisesRegex(RuntimeError, '^Module.Contracts: approval receipt must not bind an artifact hash; '
                                            'it binds only the inventory and vector hashes\\.$'):
                    artifact_for(self.assets, 'Module.Contracts', receipt)
        receipt = dict(self.receipt, historicalCandidate={'artifactHash': 'sha512-historical'})
        self.assertEqual(self.artifact, artifact_for(self.assets, 'Module.Contracts', receipt)[0])

    def test_version_difference_is_reported_and_never_fails(self):
        for version in ['0.9.0', '1.0.0-rc', '1.0.0.0']:
            with self.subTest(version=version):
                reports = []
                artifact, restored = artifact_for(self.assets, 'Module.Contracts', dict(self.receipt, version=version), reports)
                self.assertEqual(self.artifact, artifact)
                self.assertEqual('1.0.0', restored['version'])
                self.assertEqual([f'Module.Contracts: approval receipt version {version} differs from restored package '
                                  'version 1.0.0; reported, not failed.'], reports)
                self.assertEqual(self.artifact, artifact_for(self.assets, 'Module.Contracts', dict(self.receipt, version=version))[0])

    def test_other_package_ids_missing_versions_and_missing_approval_do_not_pass(self):
        for field, value, message in [
                ('packageId', 'Other.Contracts', 'approval receipt does not match the restored package ID.'),
                ('packageId', None, 'approval receipt does not match the restored package ID.'),
                ('version', None, 'approval receipt requires the version its vectors were approved against.'),
                ('version', ' ', 'approval receipt requires the version its vectors were approved against.'),
                ('version', 7, 'approval receipt requires the version its vectors were approved against.'),
                ('approvalReference', '', 'missing owning-maintainer approval reference.')]:
            with self.subTest(field=field, value=value):
                receipt = copy.deepcopy(self.receipt)
                receipt[field] = value
                reports = []
                with self.assertRaises(RuntimeError) as failure:
                    artifact_for(self.assets, 'Module.Contracts', receipt, reports)
                self.assertEqual('Module.Contracts: ' + message, str(failure.exception))
                self.assertEqual([], reports)

    def test_pending_candidate_cannot_enroll_even_with_matching_artifact(self):
        self.receipt['status'] = 'pending-published-artifact-and-owner-approval'
        with self.assertRaisesRegex(RuntimeError, 'require published-artifact owner approval'):
            artifact_for(self.assets, 'Module.Contracts', self.receipt)

    def test_missing_restored_package_fails(self):
        self.artifact.unlink()
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            artifact_for(self.assets, 'Module.Contracts', self.receipt)

    def test_missing_enrolled_package_fails(self):
        self.assets['libraries'] = {}
        with self.assertRaisesRegex(RuntimeError, 'expected one exact restored package'):
            artifact_for(self.assets, 'Module.Contracts', self.receipt)


class AcceptedLintTests(unittest.TestCase):
    def test_exact_accepted_lint_preserves_existing_contract_approval(self):
        finding = {'operation': 'tenants.list-tenants', 'code': 'payload_paging_member', 'property': '/properties/PageSize'}
        accepted = dict(finding, approvalReference='test-only previous approval')
        check_lint([finding], [accepted])
        for field, value in [('operation', 'parties.list-parties'), ('property', '/properties/Cursor'), ('code', 'missing_description')]:
            with self.subTest(field=field):
                changed = dict(finding, **{field: value})
                with self.assertRaisesRegex(RuntimeError, 'differs from exact approvals'):
                    check_lint([changed], [accepted])

    def test_missing_and_stale_lint_approvals_fail(self):
        finding = {'operation': 'parties.list-parties', 'code': 'payload_paging_member', 'property': '/properties/PageSize'}
        with self.assertRaises(RuntimeError):
            check_lint([finding], [])
        with self.assertRaises(RuntimeError):
            check_lint([], [dict(finding, approvalReference='test-only')])
        with self.assertRaises(RuntimeError):
            check_lint([], [dict(finding, approvalReference='')])


class ApprovedVectorSetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.first = self.root / 'first.vector.json'
        self.second = self.root / 'nested/second.vector.json'
        self.second.parent.mkdir()
        self.first.write_text('{"operation":"module.first"}')
        self.second.write_text('{"operation":"module.second"}')
        self.receipt = {'vectorFilesSha256': {p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                            for p in [self.first, self.second]}}

    def test_matches_all_approved_relative_names_and_bytes(self):
        self.assertEqual([self.first, self.second], approved_vectors(self.root, self.receipt))

    def test_changed_vector_cannot_reuse_approved_artifact_receipt(self):
        self.first.write_text('{"operation":"module.first","assertions":[]}')
        with self.assertRaisesRegex(RuntimeError, 'differ from approval'):
            approved_vectors(self.root, self.receipt)

    def test_added_vector_cannot_hide_from_coverage(self):
        (self.root / 'added.vector.json').write_text('{}')
        with self.assertRaisesRegex(RuntimeError, 'differ from approval'):
            approved_vectors(self.root, self.receipt)

    def test_removed_or_renamed_vector_requires_fresh_approval(self):
        self.second.rename(self.root / 'renamed.vector.json')
        with self.assertRaisesRegex(RuntimeError, 'differ from approval'):
            approved_vectors(self.root, self.receipt)

    def test_missing_filename_hash_map_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, 'Missing complete approved vector'):
            approved_vectors(self.root, {})


class MalformedAcceptedLintTests(unittest.TestCase):
    def test_only_an_array_of_objects_is_accepted(self):
        for malformed in [{}, "", 0, False, None, [""], [[]], [None]]:
            with self.subTest(value=malformed):
                with self.assertRaises(RuntimeError):
                    check_lint([], malformed)
        check_lint([], [])

    def test_accepted_lint_requires_exact_fields_and_unique_exceptions(self):
        accepted = {'operation': 'tenants.list-tenants', 'code': 'payload_paging_member',
                    'property': '/properties/PageSize', 'approvalReference': 'test-only previous approval'}
        for field in accepted:
            with self.subTest(missing=field):
                changed = {key: value for key, value in accepted.items() if key != field}
                with self.assertRaisesRegex(RuntimeError, '^Accepted lint requires exact operation, code, property and approvalReference\\.$'):
                    check_lint([], [changed])
        for changed in [dict(accepted, extra='unapproved field'),
                        {key if key != 'approvalReference' else 'reference': value for key, value in accepted.items()}]:
            with self.subTest(row=changed):
                with self.assertRaisesRegex(RuntimeError, '^Accepted lint requires exact operation, code, property and approvalReference\\.$'):
                    check_lint([], [changed])
        with self.assertRaisesRegex(RuntimeError, '^Duplicate accepted lint exception\\.$'):
            check_lint([], [accepted, dict(accepted)])


class VerifierFailureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.repo = self.root / 'repo'
        self.enterContext(patch.dict(os.environ, {'NUGET_PACKAGES': str(self.root / 'missing-warm-cache')}))
        for name in ['src', 'references/Hexalith.Builds/Props', 'tests/Hexalith.McpCli.ConformanceHost', 'tests/Hexalith.McpCli.Core.Tests']:
            (self.repo / name).mkdir(parents=True, exist_ok=True)
        self.enterContext(patch('verify_artifact.resolve_builds_props',
                                return_value=self.repo / 'references/Hexalith.Builds/Props'))
        (self.repo / 'Directory.Packages.props').write_text('<Project />')
        project = self.repo / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
        project.parent.mkdir(parents=True)
        project.write_text('<Project />')
        (self.repo / 'tests/Hexalith.McpCli.ConformanceHost/Program.cs').write_text('// test fixture')
        self.artifact = self.root / 'Module.Contracts.1.0.0.nupkg'
        with zipfile.ZipFile(self.artifact, 'w') as archive:
            archive.writestr('Module.Contracts.nuspec', '<package><metadata><id>Module.Contracts</id><version>1.0.0</version></metadata></package>')
        self.output = self.root / 'output'
        self.output.mkdir()
        (self.output / 'verification.json').write_text('{"result":"passed"}')
        (self.output / 'artifact.sha512').write_text('old successful hash')

    def assert_failed_without_old_success(self):
        receipt = json.loads((self.output / 'verification.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertFalse((self.output / 'artifact.sha512').exists())
        return receipt

    def test_missing_artifact_invalidates_previous_success_before_preflight(self):
        with self.assertRaises(FileNotFoundError):
            verify(self.repo, self.root / 'missing.nupkg', [], self.output)
        self.assert_failed_without_old_success()

    def test_wrong_artifact_hash_retains_failed_identity(self):
        with self.assertRaises(RuntimeError) as failure:
            verify(self.repo, self.artifact, [], self.output, expected_hash='old approved bytes')
        self.assertEqual('Artifact hash differs from --expected-hash.', str(failure.exception))
        self.assertEqual('Module.Contracts', self.assert_failed_without_old_success()['packageId'])

    def test_duplicate_vector_paths_cannot_be_hidden_by_snapshot_capture(self):
        vector = self.root / 'read.vector.json'
        vector.write_text('{"operation":"module.read"}')
        with patch('verify_artifact.subprocess.run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Duplicate vector paths'):
                verify(self.repo, self.artifact, [vector, vector], self.output)
        run.assert_not_called()
        self.assert_failed_without_old_success()

    def test_path_bearing_package_identity_cannot_escape_the_frozen_feed(self):
        sentinel = self.root / 'sentinel.1.0.0.nupkg'
        sentinel_bytes = b'existing file outside the frozen feed'
        malformed = [('id', str(self.root / 'sentinel')), ('id', '../../../sentinel'),
                     ('id', r'..\..\..\sentinel'), ('id', r'C:\sentinel'), ('id', r'C:sentinel'),
                     ('id', r'\sentinel'), ('id', r'\\server\share\sentinel'), ('id', 'CON'),
                     ('id', 'Module?Contracts'), ('version', '../sentinel'), ('version', r'..\sentinel'),
                     ('version', r'C:\sentinel'), ('version', '1.0.0:sentinel')]
        for field, value in malformed:
            with self.subTest(field=field, value=value):
                sentinel.write_bytes(sentinel_bytes)
                (self.output / 'verification.json').write_text('{"result":"passed"}')
                (self.output / 'artifact.sha512').write_text('old successful hash')
                identity = {'id': 'Module.Contracts', 'version': '1.0.0', field: value}
                nuspec = ET.Element('package')
                metadata = ET.SubElement(nuspec, 'metadata')
                for key, text in identity.items():
                    ET.SubElement(metadata, key).text = text
                with zipfile.ZipFile(self.artifact, 'w') as archive:
                    archive.writestr('Module.Contracts.nuspec', ET.tostring(nuspec))
                with patch('verify_artifact.subprocess.run') as run:
                    try:
                        with self.assertRaisesRegex(RuntimeError, '^Artifact package identity must form a single safe filename\\.$'):
                            verify(self.repo, self.artifact, [], self.output)
                    finally:
                        self.assertEqual(sentinel_bytes, sentinel.read_bytes())
                        run.assert_not_called()
                self.assert_failed_without_old_success()

    def test_subprocess_failure_retains_and_prints_diagnostics_and_freezes_approval_inputs(self):
        inventory = self.root / 'inventory.json'
        accepted = self.root / 'lint.json'
        inventory.write_text('{"purpose":"fixture"}')
        accepted.write_text('[]')
        original = inventory.read_bytes()
        def fail_restore(command, **kwargs):
            pending = json.loads((self.output / 'verification.json').read_text())
            self.assertEqual('pending', pending['result'])
            self.assertFalse((self.output / 'artifact.sha512').exists())
            inventory.write_text('{"changed":"after input capture"}')
            return subprocess.CompletedProcess(command, 7, 'useful restore stdout', 'specific restore failure')
        captured = io.StringIO()
        with patch('verify_artifact.subprocess.run', side_effect=fail_restore), redirect_stderr(captured):
            with self.assertRaisesRegex(RuntimeError, 'restore failed with exit 7'):
                verify(self.repo, self.artifact, [], self.output, inventory=inventory, accepted_lint=accepted)
        receipt = self.assert_failed_without_old_success()
        self.assertEqual(hashlib.sha256(original).hexdigest(), receipt['approvalInputs']['inventory']['sha256'])
        self.assertEqual(original, (self.output / receipt['approvalInputs']['inventory']['retainedInput']).read_bytes())
        self.assertEqual(hashlib.sha256(b'[]').hexdigest(), receipt['approvalInputs']['acceptedLint']['sha256'])
        self.assertIn('useful restore stdout', captured.getvalue())
        self.assertIn('specific restore failure', captured.getvalue())
        self.assertEqual('specific restore failure', (self.output / 'restore.stderr.txt').read_text())
        self.assertEqual(7, receipt['checks'][0]['exitCode'])


class CandidateHostPreparationTests(unittest.TestCase):
    setUp = VerifierFailureTests.setUp

    def test_candidate_dependency_overrides_apply_only_when_alignment_is_enabled(self):
        dependencies = {'Hexalith.EventStore.Contracts': '3.125.1', 'Hexalith.Commons.UniqueIds': '2.30.2'}
        nuspec = ET.Element('package')
        metadata = ET.SubElement(nuspec, 'metadata')
        ET.SubElement(metadata, 'id').text = 'Module.Contracts'
        ET.SubElement(metadata, 'version').text = '1.0.0'
        group = ET.SubElement(metadata, 'dependencies')
        for name, version in dependencies.items():
            ET.SubElement(group, 'dependency', id=name, version=version)
        with zipfile.ZipFile(self.artifact, 'w') as archive:
            archive.writestr('Module.Contracts.nuspec', ET.tostring(nuspec))
        for align in [True, False]:
            with self.subTest(align_candidate_dependencies=align):
                expected = ['-p:HexalithEventStoreVersion=3.125.1', '-p:HexalithCommonsVersion=2.30.2'] if align else []
                def execute(command, cwd, **kwargs):
                    if command[1] == 'restore':
                        write_restore_assets(Path(cwd) / 'host', Path(cwd) / 'packages', self.artifact.read_bytes())
                        feed = command[-1]
                        self.assertTrue(feed.startswith('-p:RestoreAdditionalProjectSources='))
                        self.assertEqual(['dotnet', 'restore', 'host/ArtifactHost.csproj', *expected, feed], command)
                        return subprocess.CompletedProcess(command, 0, '', '')
                    self.assertEqual(['dotnet', 'build', 'host/ArtifactHost.csproj', '--no-restore', '-c',
                                      'Release', '-warnaserror', *expected], command)
                    return subprocess.CompletedProcess(command, 7, '', '')
                # Omitting the true flag also pins the documented default candidate path.
                options = {} if align else {'align_candidate_dependencies': False}
                with patch('verify_artifact.subprocess.run', side_effect=execute) as run:
                    with self.assertRaisesRegex(RuntimeError, 'build failed with exit 7'):
                        verify(self.repo, self.artifact, [], self.output, **options)
                self.assertEqual(2, run.call_count)
                receipt = json.loads((self.output / 'verification.json').read_text())
                self.assertEqual('failed', receipt['result'])
                self.assertEqual(dependencies, receipt['artifactDependencies'])
                self.assertEqual(expected, receipt['candidateDependencyOverrides'])

    def test_candidate_host_removes_inherited_contracts_but_preserves_stack_references(self):
        project = self.repo / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
        project.write_text('''<Project><ItemGroup>
          <PackageReference Include="Existing.Contracts" HexalithContracts="true" />
          <PackageReference Include="Metadata.Contracts"><HexalithContracts>TRUE</HexalithContracts></PackageReference>
          <PackageReference Include="LowerAttribute.Contracts" hexalithcontracts="true" />
          <PackageReference Include="MixedAttribute.Contracts" hexalithContracts="TRUE" />
          <PackageReference Include="LowerElement.Contracts"><hexalithcontracts>true</hexalithcontracts></PackageReference>
          <PackageReference Include="MixedElement.Contracts"><hexalithContracts>TRUE</hexalithContracts></PackageReference>
          <PackageReference Include="Hexalith.EventStore.Contracts" hexalithcontracts="false" />
          <PackageReference Include="Microsoft.Extensions.Hosting"><hexalithContracts>FALSE</hexalithContracts></PackageReference>
        </ItemGroup></Project>''')
        def inspect_restore(command, cwd, **kwargs):
            selected = ET.parse(Path(cwd) / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj')
            self.assertEqual(['Hexalith.EventStore.Contracts', 'Microsoft.Extensions.Hosting'],
                             [item.get('Include') for item in selected.iter('PackageReference')])
            host = ET.parse(Path(cwd) / 'host/ArtifactHost.csproj')
            self.assertEqual(['Module.Contracts'], [item.get('Include') for item in host.iter('PackageReference')])
            return subprocess.CompletedProcess(command, 7, '', '')
        with patch('verify_artifact.subprocess.run', side_effect=inspect_restore) as run:
            with self.assertRaisesRegex(RuntimeError, 'restore failed with exit 7'):
                verify(self.repo, self.artifact, [], self.output)
        run.assert_called_once()

    def test_candidate_host_compiles_the_generic_gate_and_the_single_shape_derivation(self):
        core = self.repo / 'tests/Hexalith.McpCli.Core.Tests'
        for name in ['InventoryCoverageGate.cs', 'InventoryCoverageRow.cs', 'InventoryCoverageTests.cs',
                     'InventoryCoverageContractsAssembly.cs', 'OperationShape.cs', 'OperationShapeTests.cs', 'ShapeCoverageGate.cs']:
            (core / name).write_text('// ' + name)
        def inspect_restore(command, cwd, **kwargs):
            self.assertEqual(['InventoryCoverageGate.cs', 'InventoryCoverageRow.cs', 'OperationShape.cs', 'Program.cs'],
                             sorted(path.name for path in (Path(cwd) / 'host').glob('*.cs')))
            return subprocess.CompletedProcess(command, 7, '', '')
        with patch('verify_artifact.subprocess.run', side_effect=inspect_restore) as run:
            with self.assertRaisesRegex(RuntimeError, 'restore failed with exit 7'):
                verify(self.repo, self.artifact, [], self.output)
        run.assert_called_once()

    def test_candidate_pin_replaces_existing_versions_and_adds_unlisted_packages(self):
        for prior_version in [None, '0.9.0']:
            with self.subTest(prior_version=prior_version):
                props = self.repo / 'Directory.Packages.props'
                props.write_text('<Project />' if prior_version is None else
                                 f'<Project><ItemGroup><PackageVersion Include="Module.Contracts" Version="{prior_version}" /></ItemGroup></Project>')
                def inspect_restore(command, cwd, **kwargs):
                    selected = ET.parse(Path(cwd) / 'Directory.Packages.props')
                    pins = [item.attrib for item in selected.iter('PackageVersion')]
                    self.assertEqual([{'Remove': 'Module.Contracts'}, {'Include': 'Module.Contracts', 'Version': '1.0.0'}], pins[-2:])
                    return subprocess.CompletedProcess(command, 7, '', '')
                with patch('verify_artifact.subprocess.run', side_effect=inspect_restore) as run:
                    with self.assertRaisesRegex(RuntimeError, 'restore failed with exit 7'):
                        verify(self.repo, self.artifact, [], self.output)
                run.assert_called_once()

    def test_candidate_rejects_restore_with_consistent_metadata_for_different_archive_bytes(self):
        def execute(command, cwd, **kwargs):
            if command[1] == 'restore':
                scratch = Path(cwd)
                write_restore_assets(scratch / 'host', scratch / 'packages', b'a different restored archive')
            return subprocess.CompletedProcess(command, 0, '', '')
        with patch('verify_artifact.subprocess.run', side_effect=execute):
            with self.assertRaisesRegex(RuntimeError, r'^Restored package bytes do not match the supplied artifact\.$'):
                verify(self.repo, self.artifact, [], self.output)
        receipt = json.loads((self.output / 'verification.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertEqual(['restore', 'build'], [check['label'] for check in receipt['checks']])
        self.assertFalse((self.output / 'artifact.sha512').exists())

    def test_candidate_rechecks_supporting_package_closure_after_build_before_host_checks(self):
        support_id = 'Support.Dependency'
        support_bytes = b'original signed supporting package'
        content_hash = archive_hash(b'canonical supporting package content')
        support_hash = archive_hash(support_bytes)
        closure_error = 'Restored package closure changed after the standalone host build'
        for scenario, expected_error in [
                ('unchanged', None),
                ('archive-only change', f'{support_id}/1.0.0: restored bytes differ from the cached archive hash.'),
                ('rehashed archive', f'{closure_error} (changed: {support_id}/1.0.0).'),
                ('added to assets', f'{closure_error} (added: Alpha.Dependency/1.0.0, Zulu.Dependency/1.0.0).'),
                ('removed from assets', f'{closure_error} (removed: {support_id}/1.0.0).'),
                ('invalid assets', 'Post-build project.assets.json has invalid package closure metadata.')]:
            with self.subTest(scenario=scenario):
                def execute(command, cwd, **kwargs):
                    scratch = Path(cwd)
                    project, packages = scratch / 'host', scratch / 'packages'
                    assets = project / 'obj/project.assets.json'
                    support = packages / 'support.dependency/1.0.0/support.dependency.1.0.0.nupkg'
                    sidecar = support.with_suffix('.nupkg.sha512')
                    if command[1] == 'restore':
                        write_restore_assets(project, packages, self.artifact.read_bytes())
                        self.assertEqual(support, write_restore_assets(project, packages, support_bytes, support_id))
                        document = json.loads(assets.read_text())
                        document['libraries'][f'{support_id}/1.0.0']['sha512'] = content_hash
                        assets.write_text(json.dumps(document))
                        support.with_name('.nupkg.metadata').write_text(json.dumps({'contentHash': content_hash}))
                        sidecar.write_text(support_hash.removeprefix('sha512-'))
                    elif command[1] == 'build':
                        if scenario in ('archive-only change', 'rehashed archive'):
                            new_bytes = b'different supporting package archive'
                            support.write_bytes(new_bytes)
                            if scenario == 'rehashed archive':
                                sidecar.write_text(archive_hash(new_bytes).removeprefix('sha512-'))
                        if scenario == 'added to assets':
                            for package_id in ('Zulu.Dependency', 'Alpha.Dependency'):
                                write_restore_assets(project, packages, b'new package archive', package_id)
                        elif scenario in ('removed from assets', 'invalid assets'):
                            document = json.loads(assets.read_text())
                            if scenario == 'removed from assets':
                                del document['libraries'][f'{support_id}/1.0.0']
                            else:
                                del document['packageFolders']
                            assets.write_text(json.dumps(document))
                    return subprocess.CompletedProcess(command, 0, '', '')

                def check_host(record, *_):
                    record.receipt['operations'] = []

                with patch('verify_artifact.subprocess.run', side_effect=execute), \
                        patch('verify_artifact.check_host', side_effect=check_host) as host, \
                        redirect_stdout(io.StringIO()):
                    if expected_error is None:
                        verification = verify(self.repo, self.artifact, [], self.output)
                        self.assertEqual('passed', verification['result'])
                        self.assertEqual(['restore', 'build', 'replay'], [check['label'] for check in verification['checks']])
                        self.assertTrue((self.output / 'artifact.sha512').is_file())
                        host.assert_called_once()
                    else:
                        with self.assertRaises(RuntimeError) as failure:
                            verify(self.repo, self.artifact, [], self.output)
                        self.assertEqual(expected_error, str(failure.exception))
                        verification = json.loads((self.output / 'verification.json').read_text())
                        self.assertEqual('failed', verification['result'])
                        self.assertEqual(f'RuntimeError: {expected_error}', verification['error'])
                        self.assertFalse((self.output / 'artifact.sha512').exists())
                        self.assertEqual(['restore', 'build'], [check['label'] for check in verification['checks']])
                        host.assert_not_called()
                    support_record = next(item for item in verification['resolvedPackages'] if item['id'] == support_id)
                    self.assertEqual(support_hash, support_record['artifactHash'])
                    self.assertEqual(content_hash, support_record['assetsHash'])
                    self.assertEqual(content_hash, support_record['cacheContentHash'])

    def test_unclassifiable_adjacent_archive_uses_private_fallback_and_verifies_selected_candidate(self):
        (self.root / 'unclassifiable.nupkg').write_bytes(b'not a NuGet archive')
        warm = self.root / 'warm'
        (warm / 'support').mkdir(parents=True)
        expected = self.artifact.read_bytes()

        def execute(command, cwd, env, **kwargs):
            if command[1] == 'restore':
                packages = Path(env['NUGET_PACKAGES'])
                self.assertNotEqual(warm, packages)
                self.assertEqual([], list(Path(env['NUGET_FALLBACK_PACKAGES']).iterdir()))
                feed = Path(command[-1].split('=', 1)[1])
                self.assertEqual(expected, (feed / self.artifact.name).read_bytes())
                write_restore_assets(Path(cwd) / 'host', packages, expected)
            return subprocess.CompletedProcess(command, 0, '', '')

        def check(record, *_):
            record.receipt['operations'] = []

        with patch.dict(os.environ, {'NUGET_PACKAGES': str(warm)}), \
             patch('verify_artifact.subprocess.run', side_effect=execute), \
             patch('verify_artifact.check_host', side_effect=check), redirect_stdout(io.StringIO()):
            receipt = verify(self.repo, self.artifact, [], self.output, expected_hash=archive_hash(expected))
        self.assertEqual(('passed', 'Module.Contracts', '1.0.0'),
                         (receipt['result'], receipt['packageId'], receipt['version']))
        self.assertEqual(archive_hash(expected), receipt['resolvedPackages'][0]['artifactHash'])

    def test_candidate_checks_and_seals_only_bytes_captured_before_restore(self):
        vectors = [self.root / name for name in ('z-read.vector.json', 'a-read.vector.json')]
        originals = [b'{"operation":"module.read"}', b'{"operation": "module.read"}']
        for path, payload in zip(vectors, originals, strict=True):
            path.write_bytes(payload)
        digests = [hashlib.sha256(payload).hexdigest() for payload in originals]

        def retained_paths(receipt):
            return [self.output / receipt['retainedInputs']['vectors'][str(path)] for path in vectors]

        for changed_when in (None, 'build', 'replay', 'artifact-replay'):
            with self.subTest(changed_when=changed_when):
                def execute(command, cwd, **kwargs):
                    pending = json.loads((self.output / 'verification.json').read_text())
                    retained = retained_paths(pending)
                    if command[1] == 'restore':
                        scratch = Path(cwd)
                        write_restore_assets(scratch / 'host', scratch / 'packages', self.artifact.read_bytes())
                    if command[1] == changed_when == 'build':
                        retained[1].write_bytes(originals[1] + b'\n')
                    if command[2:] == ['--full-catalog']:
                        return subprocess.CompletedProcess(command, 0,
                            '{"diagnostics":[],"modules":[{"name":"module","operations":[{"name":"module.read"}]}]}', '')
                    if command[2:] == ['--manifest-catalog']:
                        return subprocess.CompletedProcess(command, 0, MANIFEST, '')
                    if command[2:4] == ['describe', 'module.read']:
                        return subprocess.CompletedProcess(command, 0, '{"lintFindings":[]}', '')
                    if command[1].endswith('run_loopback.py'):
                        self.assertEqual(['--expected-vector-sha256', digests[0], '--expected-vector-sha256', digests[1],
                                          *map(str, retained)], command[-6:])
                        if changed_when == 'replay':
                            retained[1].write_bytes(originals[1] + b'\n')
                        if changed_when == 'artifact-replay':
                            retained_artifact = Path(command[command.index('--artifact') + 1])
                            retained_artifact.write_bytes(b'changed after replay')
                    return subprocess.CompletedProcess(command, 0, '', '')

                with patch('verify_artifact.subprocess.run', side_effect=execute), \
                        patch('verify_artifact.validate_vectors', return_value=[]) as validate, \
                        redirect_stdout(io.StringIO()):
                    if changed_when is None:
                        receipt = verify(self.repo, self.artifact, vectors, self.output)
                        self.assertEqual('passed', receipt['result'])
                        self.assertTrue((self.output / 'artifact.sha512').is_file())
                    else:
                        kind = 'artifact' if changed_when == 'artifact-replay' else 'vector'
                        with self.assertRaisesRegex(RuntimeError, f'retained {kind} bytes differ from recorded verification hash'):
                            verify(self.repo, self.artifact, vectors, self.output)
                        receipt = json.loads((self.output / 'verification.json').read_text())
                        self.assertEqual('failed', receipt['result'])
                        self.assertFalse((self.output / 'artifact.sha512').exists())
                    if changed_when == 'build':
                        validate.assert_not_called()
                        self.assertNotIn('replay', [entry['label'] for entry in receipt['checks']])
                    else:
                        self.assertEqual(dict(zip(retained_paths(receipt), originals, strict=True)),
                                         validate.call_args.kwargs['snapshots'])
                        self.assertEqual('replay', receipt['checks'][-1]['label'])


class EnrolledPreflightTests(unittest.TestCase):
    def setUp(self):
        VerifierFailureTests.setUp(self)
        self.package_id = 'Module.Contracts'
        self.directory = self.repo / 'tools/conformance-vectors/v1/current/modules' / self.package_id
        self.directory.mkdir(parents=True)
        self.vector = self.directory / 'read.vector.json'
        self.vector.write_text('{"operation":"module.read"}')
        self.inventory = self.repo / 'tools/inventory-coverage/v1/module-approved.json'
        self.inventory.parent.mkdir(parents=True)
        self.inventory.write_text('{"purpose":"fixture"}')
        self.project = self.repo / 'tests/Hexalith.McpCli.ConformanceHost'
        self.host = self.project / 'bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        self.host.parent.mkdir(parents=True)
        self.host.write_bytes(b'already-built host')
        self.cache = self.root / 'packages'
        self.cached = write_restore_assets(self.project, self.cache, self.artifact.read_bytes())
        self.runtime_target = {}
        self.add_runtime_library(self.package_id, 'Module.Contracts.dll')
        self.receipt = {'packageId': self.package_id, 'version': '1.0.0', 'module': 'module',
                        'approvalReference': 'test-only fixture',
                        'inventorySha256': hashlib.sha256(self.inventory.read_bytes()).hexdigest(),
                        'vectorFilesSha256': {'read.vector.json': hashlib.sha256(self.vector.read_bytes()).hexdigest()}}
        self.child = self.output / self.package_id
        self.child.mkdir()
        self.seed_successful_child()

    def add_runtime_library(self, package_id, assembly, dependencies=None, runtime_targets=None):
        self.runtime_target[f'{package_id}/1.0.0'] = {
            'runtime': {f'lib/net11.0/{assembly}': {}} if assembly else {},
            'dependencies': dependencies or {},
            'runtimeTargets': runtime_targets or {},
        }
        self.write_runtime_target()

    def write_runtime_target(self):
        target_name = '.NETCoreApp,Version=v11.0'
        self.host.with_suffix('.deps.json').write_text(json.dumps({
            'runtimeTarget': {'name': target_name},
            'targets': {target_name: self.runtime_target},
        }))

    def seed_successful_child(self):
        (self.child / 'verification.json').write_text('{"result":"passed","checks":[{"label":"replay","exitCode":0}]}')
        (self.child / 'artifact.sha512').write_text('previous successful artifact')

    def invoke(self, evaluation_error=None, contracts_metadata='HexalithContracts', local=False,
               required=('module',), production_error=None, production=None, packages=None,
               host_reply=None, inventory_stderr='', diagnostics=(), during_replay=None):
        (self.directory / 'approval.json').write_text(json.dumps(self.receipt))
        scope = self.repo / 'tools/conformance-vectors/v1/v1-scope.json'
        scope.write_text(json.dumps({'requiredModules': list(required)}))
        self.commands = []
        manifest = json.loads(MANIFEST)
        if packages and 'Later.Contracts' in packages:
            manifest.append({'packageId': 'Later.Contracts', 'operations': [{'name': 'later.read', 'shape': 'other-shape'}]})

        def execute(command, **kwargs):
            self.commands.append(command)
            _, target, *arguments = command
            output, error, code = '{}', '', 0
            if target == 'msbuild':
                if evaluation_error is not None:
                    raise evaluation_error
                output = json.dumps({'Items': {'PackageReference': [
                    {'Identity': package, contracts_metadata: 'true'} for package in (packages or [self.package_id])]}})
            else:
                self.assertEqual(str(self.host), target)
                if host_reply:
                    reply = host_reply(arguments)
                    if reply is not None:
                        return subprocess.CompletedProcess(command, *reply)
                if arguments[0] == '--assembly-references':
                    output = json.dumps({'references': {file: [] for file in arguments[1:]},
                                         'selectedAssemblies': [str(self.host)]})
                elif '--full-catalog' in arguments:
                    output = json.dumps({'diagnostics': list(diagnostics), 'modules': [
                        {'name': entry['operations'][0]['name'].split('.')[0], 'operations': entry['operations']}
                        for entry in manifest]})
                elif '--manifest-catalog' in arguments:
                    output = json.dumps(manifest)
                elif arguments[0] == 'describe':
                    output = '{"lintFindings":[]}'
                elif '--inventory' in arguments:
                    output, error = '[]', inventory_stderr
            return subprocess.CompletedProcess(command, code, output, error)

        def replay(repo, output, results, record_progress):
            for candidate in results:
                child = output / candidate['packageId']
                self.assertFalse((child / 'artifact.sha512').exists())
                self.assertEqual('pending', json.loads((child / 'verification.json').read_text())['result'])
            if during_replay is not None:
                during_replay()
            if production_error is not None:
                raise production_error
            return production or {'result': 'passed', 'modules': ['module']}

        captured = io.StringIO()
        with patch.object(check_enrolled, '__file__', str(self.repo / 'tools/conformance-vectors/v1/check_enrolled.py')), \
             patch.object(sys, 'argv', ['check_enrolled.py', '--output', str(self.output)] + (['--local'] if local else [])), \
             patch('check_enrolled.subprocess.run', side_effect=execute), \
             patch('check_enrolled.check_host', wraps=check_enrolled.check_host) as checked, \
             patch('verify_artifact.validate_vectors', return_value=[]), \
             patch('check_enrolled.production_replay', side_effect=replay) as self.replay, \
             redirect_stderr(captured), redirect_stdout(io.StringIO()):
            code = check_enrolled.main()
        return code, json.loads((self.output / 'enrolled.json').read_text()), captured.getvalue(), checked

    def assert_invalidated_child(self):
        self.assertNotEqual('passed', json.loads((self.child / 'verification.json').read_text())['result'])
        self.assertFalse((self.child / 'artifact.sha512').exists())

    def test_strict_success_reuses_release_host_and_seals_receipt_after_full_replay(self):
        code, report, diagnostic, checked = self.invoke()
        self.assertEqual(0, code, diagnostic)
        self.assertEqual('passed', report['result'])
        self.assertIs(True, report['fullV1Accepted'])
        self.assertEqual([], report['missingRequiredModules'])
        self.assertEqual([], report['reported'])
        self.assertEqual('', diagnostic)
        checked.assert_called_once()
        self.replay.assert_called_once()
        result = report['results'][0]
        self.assertEqual([{'module': 'module', 'shape': 'opaque-shape',
                           'operations': ['module.read'], 'vectors': ['module.read']}], report['shapes'])
        self.assertEqual(['assembly-references', 'catalog', 'manifest-catalog', 'operations-module', 'modules', 'module.read', 'inventory'],
                         [check['label'] for check in result['checks']])
        self.assertEqual(1, sum(cmd[1] == 'msbuild' for cmd in self.commands))
        self.assertTrue(all(command[1] in ('msbuild', str(self.host)) for command in self.commands))
        self.assertEqual('passed', result['result'])
        self.assertEqual(result, json.loads((self.child / 'verification.json').read_text()))
        self.assertEqual(archive_hash(self.artifact.read_bytes()) + '  Module.Contracts.1.0.0.nupkg\n',
                         (self.child / 'artifact.sha512').read_text())
        self.assertEqual('passed', report['productionReplay']['result'])

    def test_receipt_version_difference_is_reported_and_verification_still_runs(self):
        self.receipt['version'] = '0.9.0'
        code, report, diagnostic, checked = self.invoke()
        message = 'Module.Contracts: approval receipt version 0.9.0 differs from restored package version 1.0.0; reported, not failed.'
        self.assertEqual(0, code)
        self.assertEqual('passed', report['result'])
        self.assertEqual([message], report['reported'])
        self.assertEqual(f'reported: {message}\n', diagnostic)
        checked.assert_called_once()

    def test_receipt_artifact_hash_binding_is_refused_before_host_checks(self):
        self.receipt['artifactHash'] = 'sha512-previously-bound'
        code, report, diagnostic, checked = self.invoke()
        message = ('Module.Contracts: approval receipt must not bind an artifact hash; '
                   'it binds only the inventory and vector hashes.')
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertEqual(message, report['error'])
        self.assertEqual(message + '\n', diagnostic)
        checked.assert_not_called()
        self.assert_invalidated_child()

    def test_inventory_and_production_reports_reach_enrolled_json_once(self):
        production = {'result': 'passed', 'modules': ['module'], 'reported': ['inventory report', 'replay-only report']}
        code, report, diagnostic, _ = self.invoke(inventory_stderr='reported: inventory report\n', production=production)
        self.assertEqual(0, code)
        self.assertEqual(['inventory report', 'replay-only report'], report['reported'])
        self.assertEqual('reported: inventory report\nreported: replay-only report\n', diagnostic)

    def test_first_package_progress_is_written_before_a_later_package_fails(self):
        package_ids = [self.package_id, 'Later.Contracts']
        locate = check_enrolled.approval_directory

        def fail_later(modules, package):
            if package == package_ids[1]:
                partial = json.loads((self.output / 'enrolled.json').read_text())
                self.assertEqual('pending', partial['result'])
                self.assertEqual(['module.read'], partial['results'][0]['operations'])
                self.assertEqual('pending', partial['results'][0]['result'])
                self.assertEqual(1, len(partial['shapes']))
                self.assertFalse(partial['fullV1Accepted'])
                raise RuntimeError('later package failed')
            return locate(modules, package)

        with patch('check_enrolled.approval_directory', side_effect=fail_later):
            code, report, diagnostic, checked = self.invoke(packages=package_ids)
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual('later package failed\n', diagnostic)
        self.assertEqual(package_ids, report['packages'])
        self.assertEqual(['module.read'], report['results'][0]['operations'])
        self.assertEqual(1, len(report['shapes']))
        self.assertNotIn('productionReplay', report)
        checked.assert_called_once()
        self.assert_invalidated_child()

    def test_empty_production_manifest_fails_even_in_local_mode(self):
        code, report, diagnostic, checked = self.invoke(contracts_metadata='Unmarked', local=True)
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual([], report['packages'])
        self.assertEqual('Production manifest has no enrolled Contracts packages.', report['error'])
        self.assertEqual('Production manifest has no enrolled Contracts packages.\n', diagnostic)
        checked.assert_not_called()

    def test_failed_production_rerun_removes_previous_observations_logs_and_child_success(self):
        observations = self.output / 'production-observations'
        observations.mkdir()
        stale = observations / 'old.json'
        stale.write_text('{"documents":[{"status":"accepted"}]}')
        logs = [self.output / f'production-{phase}.{stream}.txt'
                for phase in ['restore', 'build', 'replay'] for stream in ['stdout', 'stderr']]
        for log in logs:
            log.write_text('PASS previous production run')
        code, report, diagnostic, checked = self.invoke(production_error=RuntimeError('production replay failed'))
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual('production replay failed', report['error'])
        self.assertEqual('production replay failed\n', diagnostic)
        self.assertFalse(stale.exists())
        self.assertEqual([], [log.name for log in logs if log.exists()])
        self.assert_invalidated_child()
        checked.assert_called_once()

    def test_inventory_requires_the_exact_approved_digest_before_host_checks(self):
        for mutation in ['changed bytes', 'missing digest', 'wrong digest', 'malformed digest']:
            with self.subTest(mutation=mutation):
                self.seed_successful_child()
                original = copy.deepcopy(self.receipt)
                if mutation == 'changed bytes':
                    self.inventory.write_text('{"purpose":"fixture","changed":true}')
                elif mutation == 'missing digest':
                    self.receipt.pop('inventorySha256')
                else:
                    self.receipt['inventorySha256'] = '0' * 64 if mutation == 'wrong digest' else []
                code, report, diagnostic, checked = self.invoke()
                self.assertEqual(1, code)
                self.assertEqual('failed', report['result'])
                self.assertIn('inventorySha256', diagnostic)
                checked.assert_not_called()
                self.assert_invalidated_child()
                self.receipt = original
                self.inventory.write_text('{"purpose":"fixture"}')

    def test_malformed_receipt_roots_fail_deterministically(self):
        for value in [[], 'text', 1, None, False]:
            with self.subTest(value=value):
                self.seed_successful_child()
                self.receipt = value
                code, report, diagnostic, checked = self.invoke()
                self.assertEqual(1, code)
                self.assertEqual('failed', report['result'])
                self.assertIn('approval receipt must be a JSON object', diagnostic)
                self.assertNotIn('AttributeError', diagnostic)
                checked.assert_not_called()
                self.assert_invalidated_child()

    def test_evaluation_failure_invalidates_old_child_success_before_preflight(self):
        code, report, diagnostic, checked = self.invoke(evaluation_error=subprocess.CalledProcessError(9, ['dotnet'], stderr='specific evaluation failure'))
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertIn('specific evaluation failure', diagnostic)
        checked.assert_not_called()
        self.assert_invalidated_child()

    def test_existing_approval_directory_and_package_id_ignore_case(self):
        self.package_id = 'module.CONTRACTS'
        self.receipt['packageId'] = 'MODULE.contracts'
        self.directory = self.directory.rename(self.directory.with_name('mOdUlE.cOnTrAcTs'))
        self.vector = self.directory / self.vector.name
        code, report, diagnostic, checked = self.invoke()
        self.assertEqual(0, code, diagnostic)
        self.assertEqual('passed', report['result'])
        self.assertEqual(self.package_id, report['results'][0]['packageId'])
        self.assertEqual(self.receipt['inventorySha256'], report['results'][0]['approvalInputs']['inventory']['sha256'])
        self.assertEqual({str(self.vector.resolve()): self.receipt['vectorFilesSha256'][self.vector.name]},
                         report['results'][0]['vectors'])
        checked.assert_called_once()

    def test_enrollment_metadata_name_is_case_insensitive(self):
        for metadata in ['HexalithContracts', 'hexalithcontracts', 'hexalithContracts', 'HEXALITHCONTRACTS']:
            with self.subTest(metadata=metadata):
                code, report, diagnostic, checked = self.invoke(contracts_metadata=metadata)
                self.assertEqual(0, code)
                self.assertEqual([self.package_id], report['packages'])
                self.assertEqual('passed', report['results'][0]['result'])
                self.assertEqual('', diagnostic)
                checked.assert_called_once()
                retained = self.child / report['results'][0]['retainedInputs']['artifact']
                self.assertEqual(self.artifact.read_bytes(), retained.read_bytes())

    def test_ambiguous_case_variant_directories_fail(self):
        entries = [Mock(), Mock()]
        for entry, name in zip(entries, ['Module.Contracts', 'module.contracts']):
            entry.name = name
            entry.is_dir.return_value = True
        with patch('check_enrolled.Path.iterdir', return_value=iter(entries)):
            code, report, diagnostic, checked = self.invoke()
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertIn('expected one approval directory', diagnostic)
        checked.assert_not_called()

    def test_missing_approval_directory_fails_before_host_checks(self):
        self.directory = self.directory.rename(self.directory.with_name('Unrelated.Contracts'))
        code, report, diagnostic, checked = self.invoke()
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertEqual('Module.Contracts: expected one approval directory (package IDs are case-insensitive).\n', diagnostic)
        checked.assert_not_called()
        self.assert_invalidated_child()

    def test_missing_or_invalid_module_names_fail_before_host_checks(self):
        for value in [None, '', 7, 'module/name', 'module\\name']:
            with self.subTest(module=value):
                self.seed_successful_child()
                self.receipt['module'] = value
                code, report, diagnostic, checked = self.invoke()
                self.assertEqual(1, code)
                self.assertEqual('failed', report['result'])
                self.assertEqual('Module.Contracts: receipt requires a canonical module name.\n', diagnostic)
                checked.assert_not_called()
                self.assert_invalidated_child()

    def test_vector_and_inventory_mutation_before_capture_cannot_pass(self):
        snapshot = check_enrolled.snapshot_inputs
        for path, message in [(self.vector, 'Vector files differ from approval during snapshot capture'),
                              (self.inventory, 'approved inventorySha256 during snapshot capture')]:
            with self.subTest(path=path):
                original = path.read_bytes()
                def mutate(*args, **kwargs):
                    path.write_bytes(b'{"changed":"before input capture"}')
                    return snapshot(*args, **kwargs)
                with patch('check_enrolled.snapshot_inputs', side_effect=mutate):
                    code, report, diagnostic, checked = self.invoke()
                self.assertEqual(1, code)
                self.assertEqual('failed', report['result'])
                self.assertIn(message, diagnostic)
                self.assert_invalidated_child()
                checked.assert_not_called()
                path.write_bytes(original)

    def test_enrolled_reads_original_artifact_vectors_and_inventory_once_before_host_checks(self):
        sources = {path: path.read_bytes() for path in [self.cached, self.vector, self.inventory]}
        reads = []
        read = Path.read_bytes
        def count(path):
            if path in sources:
                reads.append(path)
            return read(path)
        def mutate(arguments):
            if arguments == ['--full-catalog']:
                self.vector.write_bytes(b'{"operation":"mutated.vector"}')
                self.inventory.write_bytes(b'{"purpose":"mutated inventory"}')
        with patch.object(Path, 'read_bytes', count):
            code, report, diagnostic, _ = self.invoke(host_reply=mutate)
        self.assertEqual(0, code, diagnostic)
        self.assertCountEqual(sources, reads)
        result = report['results'][0]
        self.assertEqual(sources[self.cached], (self.child / result['retainedInputs']['artifact']).read_bytes())
        self.assertEqual(sources[self.vector], (self.child / result['retainedInputs']['vectors'][str(self.vector)]).read_bytes())
        self.assertEqual(sources[self.inventory], (self.child / result['approvalInputs']['inventory']['retainedInput']).read_bytes())

    def test_missing_required_module_fails_full_gate_after_available_replay(self):
        code, report, diagnostic, checked = self.invoke(required=['module', 'tenants'])
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual(['tenants'], report['missingRequiredModules'])
        self.assertEqual({'result': 'passed', 'modules': ['module']}, report['productionReplay'])
        self.assertIn('Full-v1 gate: missing required production module(s): tenants', diagnostic)
        self.assert_invalidated_child()
        checked.assert_called_once()

    def test_local_evidence_cannot_grant_full_acceptance_even_when_scope_is_present(self):
        for missing in [[], ['tenants']]:
            with self.subTest(missing=missing):
                code, report, diagnostic, _ = self.invoke(local=True, required=['module', *missing])
                self.assertEqual(0, code)
                self.assertEqual('local-only', report['result'])
                self.assertFalse(report['fullV1Accepted'])
                self.assertEqual(missing, report['missingRequiredModules'])
                self.assertEqual('', diagnostic)

    def test_full_scope_comes_from_combined_discovery_instead_of_receipt_labels(self):
        self.receipt['module'] = 'tenants'
        shutil.copy2(self.inventory, self.inventory.with_name('tenants-approved.json'))
        code, report, diagnostic, _ = self.invoke(required=['tenants'])
        self.assertEqual(1, code)
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual(['tenants'], report['missingRequiredModules'])
        self.assertIn('missing required production module(s): tenants', diagnostic)

    def test_nonempty_full_catalog_diagnostics_prevent_replay_and_sealing(self):
        code, report, diagnostic, _ = self.invoke(diagnostics=['unexpected diagnostic'])
        self.assertEqual(1, code)
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual('Catalog diagnostics are not empty.\n', diagnostic)
        self.replay.assert_not_called()
        self.assert_invalidated_child()

    def test_missing_or_linked_host_is_rejected_before_checks(self):
        elsewhere = self.root / 'host.dll'
        self.host.rename(elsewhere)
        for diagnostic in ['already built production ConformanceHost', 'requires regular built outputs']:
            with self.subTest(diagnostic=diagnostic):
                code, report, error, checked = self.invoke()
                self.assertEqual(1, code)
                self.assertEqual('production-inputs', report['productionReplay']['phase'])
                self.assertIn(diagnostic, error)
                checked.assert_not_called()
                self.replay.assert_not_called()
                self.assert_invalidated_child()
                if not self.host.is_symlink():
                    self.make_fixture_symlink(self.host, elsewhere)

    def make_fixture_symlink(self, link, target, *, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except OSError as error:
            if getattr(error, 'winerror', None) != 1314:
                raise
            self.skipTest('Creating a Windows symlink requires Developer Mode or the symlink privilege.')

    def test_evidence_inside_a_shared_build_tree_is_refused_before_writes(self):
        alias = self.root / 'build-alias'
        self.make_fixture_symlink(alias, self.project, directory=True)
        before = check_enrolled.production_build(self.repo)[2]
        cli_outputs = self.repo / 'src/Hexalith.McpCli/obj'
        cli_outputs.mkdir(parents=True, exist_ok=True)
        for output in (self.host.parent / 'evidence', alias / 'obj/evidence', cli_outputs / 'evidence'):
            with self.subTest(output=output):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.object(check_enrolled, '__file__', str(self.repo / 'tools/conformance-vectors/v1/check_enrolled.py')), \
                     patch.object(sys, 'argv', ['check_enrolled.py', '--output', str(output)]), \
                     patch('check_enrolled.subprocess.run') as execute, redirect_stdout(stdout), redirect_stderr(stderr):
                    self.assertEqual(1, check_enrolled.main())
                execute.assert_not_called()
                self.assertEqual('', stdout.getvalue())
                self.assertEqual('Verification evidence must be outside the repository build output (bin and obj) trees.\n',
                                 stderr.getvalue())
                self.assertFalse(output.exists())
                self.assertEqual(before, check_enrolled.production_build(self.repo)[2])

    def test_standalone_evidence_cannot_be_written_inside_another_project_build_tree(self):
        for folder in ('tests/AnotherProject', 'tests/fixtures/FixtureProject'):
            with self.subTest(folder=folder):
                project = self.repo / folder
                project.mkdir(parents=True)
                output = project / 'obj/verification'
                with patch('verify_artifact.subprocess.run') as execute, \
                        self.assertRaisesRegex(RuntimeError, 'outside the repository build output'):
                    verify(self.repo, self.artifact, [], output)
                execute.assert_not_called()
                self.assertFalse(output.exists())

    def test_enrollment_invalidates_stale_success_without_writing_through_linked_directories(self):
        target = self.project / 'obj'
        (target / 'verification.json').write_text('build fixture')
        (target / 'artifact.sha512').write_text('build fixture')
        before = check_enrolled.production_build(self.repo)[2]
        for name in ['production-observations', 'Previous.Contracts']:
            with self.subTest(name=name):
                self.seed_successful_child()
                report_path = self.output / 'enrolled.json'
                report_path.write_text('{"result":"passed","fullV1Accepted":true}')
                linked = self.output / name
                self.make_fixture_symlink(linked, target, directory=True)
                try:
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with patch.object(check_enrolled, '__file__', str(self.repo / 'tools/conformance-vectors/v1/check_enrolled.py')), \
                            patch.object(sys, 'argv', ['check_enrolled.py', '--output', str(self.output)]), \
                            patch('check_enrolled.subprocess.run') as execute, redirect_stdout(stdout), redirect_stderr(stderr):
                        self.assertEqual(1, check_enrolled.main())
                    execute.assert_not_called()
                    self.assertEqual('', stdout.getvalue())
                    self.assertEqual(f'{linked}: expected an unlinked evidence directory.\n', stderr.getvalue())
                    report = json.loads(report_path.read_text())
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullV1Accepted'])
                    self.assertEqual(f'{linked}: expected an unlinked evidence directory.', report['error'])
                    self.assert_invalidated_child()
                    self.assertEqual(before, check_enrolled.production_build(self.repo)[2])
                finally:
                    linked.unlink()

    def test_concurrent_enrollment_cannot_invalidate_evidence_owned_by_another_run(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with evidence_run(self.output), \
                patch.object(check_enrolled, '__file__', str(self.repo / 'tools/conformance-vectors/v1/check_enrolled.py')), \
                patch.object(sys, 'argv', ['check_enrolled.py', '--output', str(self.output)]), \
                patch('check_enrolled.subprocess.run') as execute, redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(1, check_enrolled.main())
        execute.assert_not_called()
        self.assertEqual('', stdout.getvalue())
        self.assertTrue(stderr.getvalue().startswith(f'{self.output}: could not lock verification evidence:'))
        self.assertFalse((self.output / 'enrolled.json').exists())
        self.assertEqual('previous successful artifact', (self.child / 'artifact.sha512').read_text())
        # A previous holder closing the descriptor does not prevent a later run.
        with evidence_run(self.output):
            pass

    def test_enrollment_cannot_invalidate_a_child_locked_by_standalone_verification(self):
        old_receipt = (self.child / 'verification.json').read_bytes()
        old_seal = (self.child / 'artifact.sha512').read_bytes()
        with evidence_run(self.child):
            code, report, diagnostic, checked = self.invoke()
        self.assertEqual((1, 'failed', False), (code, report['result'], report['fullV1Accepted']))
        self.assertTrue(diagnostic.startswith(f'{self.child}: could not lock verification evidence:'))
        self.assertEqual(report['error'] + '\n', diagnostic)
        checked.assert_not_called()
        self.replay.assert_not_called()
        self.assertEqual(old_receipt, (self.child / 'verification.json').read_bytes())
        self.assertEqual(old_seal, (self.child / 'artifact.sha512').read_bytes())

    def test_enrollment_invalidates_unlocked_siblings_before_and_after_locked_children(self):
        unlocked_before = self.output / 'Alpha.Contracts'
        unlocked_between = self.output / 'Omega.Contracts'
        locked_second = self.output / 'Sigma.Contracts'
        unlocked_after = self.output / 'Zeta.Contracts'
        for directory in (unlocked_before, unlocked_between, locked_second, unlocked_after):
            directory.mkdir()
            (directory / 'verification.json').write_text('{"result":"passed","checks":[{"label":"replay","exitCode":0}]}')
            (directory / 'artifact.sha512').write_text('previous successful artifact')
        locked_snapshots = {
            directory: ((directory / 'verification.json').read_bytes(), (directory / 'artifact.sha512').read_bytes())
            for directory in (self.child, locked_second)
        }
        with evidence_run(self.child), evidence_run(locked_second):
            code, report, diagnostic, checked = self.invoke()
        self.assertEqual((1, 'failed', False), (code, report['result'], report['fullV1Accepted']))
        self.assertTrue(diagnostic.startswith(f'{self.child}: could not lock verification evidence:'))
        self.assertEqual(report['error'] + '\n', diagnostic)
        checked.assert_not_called()
        self.replay.assert_not_called()
        for directory, (old_receipt, old_seal) in locked_snapshots.items():
            self.assertEqual(old_receipt, (directory / 'verification.json').read_bytes())
            self.assertEqual(old_seal, (directory / 'artifact.sha512').read_bytes())
        for directory in (unlocked_before, unlocked_between, unlocked_after):
            self.assertFalse((directory / 'artifact.sha512').exists())
            invalidated = json.loads((directory / 'verification.json').read_text())
            self.assertEqual('invalidated', invalidated['result'])
            self.assertEqual('Enrollment preflight has not verified this package.', invalidated['error'])

    def test_standalone_verification_cannot_replace_the_child_during_enrollment_replay(self):
        # Cover the selected-package lock even on a fresh evidence destination.
        (self.child / 'verification.json').unlink()
        (self.child / 'artifact.sha512').unlink()

        def verify_during_replay():
            pending = (self.child / 'verification.json').read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'could not lock verification evidence'):
                verify(self.repo, self.artifact, [], self.child)
            self.assertEqual(pending, (self.child / 'verification.json').read_bytes())

        code, report, diagnostic, _ = self.invoke(during_replay=verify_during_replay)
        self.assertEqual((0, 'passed', ''), (code, report['result'], diagnostic))
        self.assertEqual(report['results'][0], json.loads((self.child / 'verification.json').read_text()))
        self.assertTrue((self.child / 'artifact.sha512').is_file())

    def test_receipt_replacement_does_not_change_the_contents_of_a_linked_file(self):
        target = self.project / 'obj/unchanged.txt'
        target.write_text('build fixture')
        receipt = self.child / 'verification.json'
        receipt.unlink()
        self.make_fixture_symlink(receipt, target)
        code, report, diagnostic, _ = self.invoke()
        self.assertEqual(0, code, diagnostic)
        self.assertEqual('', diagnostic)
        self.assertFalse(receipt.is_symlink())
        self.assertEqual(report['results'][0], json.loads(receipt.read_text()))
        self.assertEqual('build fixture', target.read_text())

    def test_build_accepts_a_link_above_the_checkout_but_rejects_links_inside_outputs(self):
        alias = self.root / 'parent-link'
        self.make_fixture_symlink(alias, self.root, directory=True)
        repo = alias / self.repo.name
        self.assertEqual(check_enrolled.production_build(self.repo), check_enrolled.production_build(repo))
        self.make_fixture_symlink(self.host.parent / 'linked-output', self.output, directory=True)
        with self.assertRaisesRegex(RuntimeError, 'requires regular built outputs and restored assets'):
            check_enrolled.production_build(repo)

    def test_changed_or_added_build_outputs_prevent_replay_and_sealing(self):
        assets = self.project / 'obj/project.assets.json'
        original = assets.read_bytes()
        new = self.host.parent / 'another.dll'
        for path in [assets, new]:
            with self.subTest(path=path):
                def mutate(arguments):
                    if arguments == ['--full-catalog']:
                        path.write_bytes(b'changed shared build output')
                code, report, diagnostic, _ = self.invoke(host_reply=mutate)
                self.assertEqual(1, code)
                self.assertEqual('failed', report['result'])
                self.assertIn('changed the shared build outputs or restored assets', diagnostic)
                self.replay.assert_not_called()
                self.assert_invalidated_child()
                assets.write_bytes(original)
                new.unlink(missing_ok=True)

    def test_changed_build_during_replay_cannot_seal_artifacts(self):
        code, report, diagnostic, _ = self.invoke(
            during_replay=lambda: self.host.write_bytes(b'mutated during replay'))
        self.assertEqual(1, code)
        self.replay.assert_called_once()
        self.assertEqual('failed', report['result'])
        self.assertFalse(report['fullV1Accepted'])
        self.assertIn('changed the shared build outputs or restored assets', diagnostic)
        self.assert_invalidated_child()

    def test_mutated_retained_inputs_after_replay_cannot_seal_artifacts(self):
        accepted = self.inventory.with_name('module-accepted-lint.json')
        accepted.write_bytes(b'[]')
        for kind in ['artifact', 'vector', 'inventory', 'acceptedLint']:
            with self.subTest(kind=kind):
                touched = {}

                def mutate():
                    receipt = json.loads((self.child / 'verification.json').read_text())
                    paths = receipt['retainedInputs']
                    relative = {'artifact': paths['artifact'], 'vector': next(iter(paths['vectors'].values())),
                                'inventory': receipt['approvalInputs']['inventory']['retainedInput'],
                                'acceptedLint': receipt['approvalInputs']['acceptedLint']['retainedInput']}[kind]
                    path = self.child / relative
                    touched['path'] = path
                    path.write_bytes(path.read_bytes() + b'\n')

                code, report, diagnostic, _ = self.invoke(during_replay=mutate)
                self.assertEqual(1, code)
                self.replay.assert_called_once()
                self.assertEqual(('failed', False), (report['result'], report['fullV1Accepted']))
                message = f"{touched['path']}: retained {kind} bytes differ from recorded verification hash."
                self.assertEqual(message, report['error'])
                self.assertEqual(message + '\n', diagnostic)
                self.assert_invalidated_child()

    def test_preflight_refuses_changed_retained_inventory_before_calling_the_host_with_it(self):
        paths = []

        def mutate(arguments):
            if arguments == ['--full-catalog']:
                retained = next(self.child.glob('inputs-*/inventory.input.json'))
                retained.write_bytes(b'{"purpose":"unverified inventory"}')
                paths.append(retained)

        code, report, diagnostic, _ = self.invoke(host_reply=mutate)
        self.assertEqual(1, code)
        self.assertEqual(('failed', False), (report['result'], report['fullV1Accepted']))
        message = f'{paths[0]}: retained inventory bytes differ from recorded verification hash.'
        self.assertEqual(message, report['error'])
        self.assertEqual(message + '\n', diagnostic)
        self.assertFalse(any('--inventory' in command for command in self.commands))
        self.replay.assert_not_called()
        self.assert_invalidated_child()

    def test_inventory_adapter_checks_a_private_copy_and_names_the_retained_input(self):
        used = {}

        def verify_inventory(arguments):
            if arguments[0] == '--inventory':
                checked = Path(arguments[1])
                retained = next(self.child.glob('inputs-*/inventory.input.json'))
                used.update(checked=checked, retained=retained)
                self.assertNotEqual(retained, checked)
                self.assertEqual(self.inventory.read_bytes(), checked.read_bytes())
                return 0, '[]', f'reported: {checked}: inventory observation\n'

        code, report, diagnostic, _ = self.invoke(host_reply=verify_inventory)
        self.assertEqual(0, code, diagnostic)
        self.assertFalse(used['checked'].exists())
        message = f"{used['retained']}: inventory observation"
        self.assertEqual([message], report['reported'])
        self.assertEqual(f'reported: {message}\n', diagnostic)

    def enroll_later_package(self):
        package_id = 'Later.Contracts'
        archive = self.root / f'{package_id}.1.0.0.nupkg'
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr(f'{package_id}.nuspec',
                             f'<package><metadata><id>{package_id}</id><version>1.0.0</version></metadata></package>')
        write_restore_assets(self.project, self.cache, archive.read_bytes(), package_id)
        self.add_runtime_library(package_id, 'Later.Contracts.dll')
        other = self.directory.with_name(package_id)
        other.mkdir()
        vector = other / self.vector.name
        vector.write_text('{"operation":"later.read"}')
        (other / 'approval.json').write_text(json.dumps(self.receipt | {
            'packageId': package_id, 'module': 'later',
            'vectorFilesSha256': {vector.name: hashlib.sha256(vector.read_bytes()).hexdigest()}}))
        shutil.copy2(self.inventory, self.inventory.with_name('later-approved.json'))
        return package_id

    def test_only_the_package_dependency_closure_can_satisfy_a_managed_reference(self):
        later = self.enroll_later_package()
        packages = [self.package_id, later]
        self.add_runtime_library('Provider', 'Referenced.Assembly.dll')
        self.add_runtime_library('Bridge', 'Bridge.dll', {'Provider': '1.0.0'})
        self.add_runtime_library(later, 'Later.Contracts.dll', {'Bridge': '1.0.0'})

        def references(arguments):
            if arguments == ['--assembly-references', 'Module.Contracts.dll']:
                return 0, json.dumps({'references': {'Module.Contracts.dll': ['Referenced.Assembly']},
                                      'selectedAssemblies': [str(self.host)]}), ''

        code, report, diagnostic, checked = self.invoke(packages=packages, host_reply=references)
        message = ('Module.Contracts: managed assembly references outside its resolved package dependencies: '
                   'Module.Contracts.dll -> Referenced.Assembly')
        self.assertEqual((1, 'failed', message, message + '\n'),
                         (code, report['result'], report['error'], diagnostic))
        self.assert_invalidated_child()
        checked.assert_not_called()
        self.replay.assert_not_called()

        self.add_runtime_library(self.package_id, 'Module.Contracts.dll', {'bRiDgE': '1.0.0'})
        code, report, diagnostic, checked = self.invoke(packages=packages, host_reply=references)
        self.assertEqual((0, 'passed', ''), (code, report['result'], diagnostic))
        self.assertEqual(2, checked.call_count)
        self.replay.assert_called_once()

    def test_only_a_selected_rid_asset_can_supply_a_managed_reference(self):
        later = self.enroll_later_package()
        packages = [self.package_id, later]
        rid_asset = 'runtimes/win/lib/net11.0/Referenced.Assembly.dll'
        copied_asset = 'runtime/win/Referenced.Assembly.dll'
        self.add_runtime_library('Rid.Provider', None, runtime_targets={
            rid_asset: {'assetType': 'runtime', 'rid': 'win', 'localPath': copied_asset}})
        self.add_runtime_library('Portable.Provider', 'Referenced.Assembly.dll')
        self.add_runtime_library(self.package_id, 'Module.Contracts.dll', {'Rid.Provider': '1.0.0'})
        self.add_runtime_library(later, 'Later.Contracts.dll', {'Portable.Provider': '1.0.0'})
        selected = self.host.parent / 'Referenced.Assembly.dll'

        def references(arguments):
            if arguments == ['--assembly-references', 'Module.Contracts.dll']:
                return 0, json.dumps({'references': {'Module.Contracts.dll': ['Referenced.Assembly']},
                                      'selectedAssemblies': [str(selected)]}), ''

        code, report, diagnostic, checked = self.invoke(packages=packages, host_reply=references)
        message = ('Module.Contracts: managed assembly references outside its resolved package dependencies: '
                   'Module.Contracts.dll -> Referenced.Assembly')
        self.assertEqual((1, 'failed', message, message + '\n'),
                         (code, report['result'], report['error'], diagnostic))
        self.assert_invalidated_child()
        checked.assert_not_called()
        self.replay.assert_not_called()

        selected = self.host.parent / copied_asset
        code, report, diagnostic, checked = self.invoke(packages=packages, host_reply=references)
        self.assertEqual((0, 'passed', ''), (code, report['result'], diagnostic))
        self.assertEqual(2, checked.call_count)
        self.replay.assert_called_once()

    def test_malformed_dependency_metadata_is_recorded_as_a_failure(self):
        identity = f'{self.package_id}/1.0.0'
        normal = self.runtime_target[identity]
        for field, bad, suffix in [
            ('dependencies', [], 'dependencies must be a JSON object.'),
            ('dependencies', {'Bridge': []}, 'dependencies[Bridge] must be a nonempty version.'),
            ('runtime', [], 'runtime must be a JSON object.'),
            ('runtimeTargets', [], 'runtimeTargets must be a JSON object.'),
            ('runtimeTargets', {'bad': []}, 'runtimeTargets[bad] must be a JSON object.'),
            ('runtimeTargets', {'fake.dll': {'assetType': 'runtime', 'localPath': []}},
             'runtimeTargets[fake.dll].localPath must be a nonempty string.'),
        ]:
            with self.subTest(field=field, bad=bad):
                self.seed_successful_child()
                self.runtime_target[identity] = normal | {field: bad}
                self.write_runtime_target()
                code, report, diagnostic, checked = self.invoke()
                message = f'ConformanceHost dependency metadata {identity.casefold()}.{suffix}'
                self.assertEqual((1, 'failed', message, message + '\n'),
                                 (code, report['result'], report['error'], diagnostic))
                child = json.loads((self.child / 'verification.json').read_text())
                self.assertEqual(('failed', 'RuntimeError: ' + message), (child['result'], child['error']))
                self.assert_invalidated_child()
                checked.assert_not_called()
                self.replay.assert_not_called()

    def test_combined_host_limits_lint_findings_to_the_package_manifest(self):
        package_id = self.enroll_later_package()

        def lint(arguments):
            if arguments == ['describe', 'later.read', '--lint', '--strict']:
                output = json.dumps({'lintFindings': [{'code': 'missing_description', 'property': '/properties/Name'}]})
                return 1, output, ''
        code, report, diagnostic, _ = self.invoke(packages=[self.package_id, package_id], host_reply=lint)
        self.assertEqual(1, code)
        self.assertEqual('failed', report['result'])
        self.assertFalse(report['fullV1Accepted'])
        self.assertEqual(1, len(report['results']))
        earlier = report['results'][0]
        self.assertEqual(['module.read'], earlier['operations'])
        self.assertEqual('pending', earlier['result'])
        self.assertNotIn('error', earlier)
        self.assertEqual(['assembly-references', 'catalog', 'manifest-catalog', 'operations-module', 'modules', 'module.read', 'inventory'],
                         [check['label'] for check in earlier['checks']])
        self.assertEqual(earlier, json.loads((self.child / 'verification.json').read_text()))
        later = json.loads((self.output / package_id / 'verification.json').read_text())
        self.assertEqual(['later.read'], later['operations'])
        self.assertEqual('failed', later['result'])
        self.assertIn("unapproved=[('later.read', 'missing_description', '/properties/Name')]", diagnostic)
        self.assertEqual('RuntimeError: ' + diagnostic.rstrip('\n'), later['error'])
        self.assertEqual([[str(self.host), 'describe', f'{module}.read', '--lint', '--strict'] for module in ('module', 'later')],
                         [command[1:] for command in self.commands if 'describe' in command])
        self.replay.assert_not_called()
        self.assert_invalidated_child()
        self.assertFalse((self.output / package_id / 'artifact.sha512').exists())

    def test_combined_replay_failure_invalidates_every_unsealed_child(self):
        packages = [self.package_id, self.enroll_later_package()]
        code, report, diagnostic, _ = self.invoke(packages=packages,
            production_error=RuntimeError('combined replay failed'))
        self.assertEqual((1, 'failed', False, 'combined replay failed\n'),
                         (code, report['result'], report['fullV1Accepted'], diagnostic))
        self.replay.assert_called_once()
        self.assertEqual(packages, [result['packageId'] for result in report['results']])
        for result in report['results']:
            child = self.output / result['packageId']
            self.assertEqual(('failed', 'RuntimeError: combined replay failed'), (result['result'], result['error']))
            self.assertEqual(result, json.loads((child / 'verification.json').read_text()))
            self.assertFalse((child / 'artifact.sha512').exists())


class FrozenArtifactInputTests(unittest.TestCase):
    setUp = VerifierFailureTests.setUp

    def test_mutating_original_inputs_during_restore_cannot_change_verified_bytes(self):
        self.artifact = self.artifact.rename(self.root / 'download.nupkg')
        expected_filename = 'Module.Contracts.1.0.0.nupkg'
        (self.root / expected_filename.lower()).write_bytes(b'unselected package with the canonical filename')
        vector = self.root / 'read.vector.json'
        vector.write_text('{"operation":"module.read"}')
        inventory = self.root / 'approved.json'
        inventory.write_text('{"purpose":"fixture"}')
        artifact_bytes, vector_bytes, inventory_bytes = self.artifact.read_bytes(), vector.read_bytes(), inventory.read_bytes()
        source_reads = {self.artifact: 0, vector: 0}
        original_read = Path.read_bytes
        def count_reads(path):
            if path in source_reads:
                source_reads[path] += 1
            return original_read(path)
        def execute(command, cwd, **kwargs):
            cwd = Path(cwd)
            stdout = '{}'
            if command[1] == 'restore':
                self.artifact.write_bytes(b'changed original artifact during restore')
                vector.write_text('{"changed":"during restore"}')
                inventory.write_text('{"changed":"during restore"}')
                feed = Path(next(value.split('=', 1)[1] for value in command if value.startswith('-p:RestoreAdditionalProjectSources=')))
                self.assertNotEqual(self.artifact.parent, feed)
                self.assertEqual([expected_filename], [path.name for path in feed.glob('*.nupkg')])
                self.assertEqual(artifact_bytes, (feed / expected_filename).read_bytes())
                write_restore_assets(cwd / 'host', cwd / 'packages', artifact_bytes)
            elif '--full-catalog' in command:
                stdout = json.dumps({'diagnostics': [], 'modules': [{'name': 'module', 'operations': [{'name': 'module.read'}]}]})
            elif '--manifest-catalog' in command:
                stdout = MANIFEST
            elif 'describe' in command:
                stdout = '{"lintFindings":[]}'
            elif '--inventory' in command:
                self.assertEqual(inventory_bytes, Path(command[-1]).read_bytes())
            elif '--artifact' in command:
                supplied_artifact = Path(command[command.index('--artifact') + 1])
                self.assertNotEqual(self.artifact, supplied_artifact)
                self.assertEqual(artifact_bytes, supplied_artifact.read_bytes())
                self.assertNotEqual(vector, Path(command[-1]))
                self.assertEqual(vector_bytes, Path(command[-1]).read_bytes())
            return subprocess.CompletedProcess(command, 0, stdout, '')
        def validate(vectors, artifact, package, shapes, reports, *, snapshots):
            self.assertEqual(artifact_bytes, artifact.read_bytes())
            self.assertEqual({vectors[0]: vector_bytes}, snapshots)
            self.assertEqual(('Module.Contracts', '1.0.0'), package)
            self.assertEqual({'module.read': 'opaque-shape'}, shapes)
            self.assertEqual([], reports)
            return []
        with patch('verify_artifact.subprocess.run', side_effect=execute), \
             patch('verify_artifact.validate_vectors', side_effect=validate) as validation, \
             patch.object(Path, 'read_bytes', count_reads), redirect_stdout(io.StringIO()):
            receipt = verify(self.repo, self.artifact, [vector], self.output, inventory=inventory)
        self.assertEqual('passed', receipt['result'])
        self.assertEqual({self.artifact: 1, vector: 1}, source_reads)
        self.assertEqual(str(self.artifact), receipt['artifactSource'])
        self.assertEqual(expected_filename, Path(receipt['retainedInputs']['artifact']).name)
        self.assertEqual({str(vector): hashlib.sha256(vector_bytes).hexdigest()}, receipt['vectors'])
        self.assertEqual(artifact_bytes, (self.output / receipt['retainedInputs']['artifact']).read_bytes())
        self.assertEqual(vector_bytes, (self.output / receipt['retainedInputs']['vectors'][str(vector)]).read_bytes())
        validation.assert_called_once()
        self.assertEqual([{'module': 'module', 'shape': 'opaque-shape', 'operations': ['module.read'], 'vectors': ['module.read']}],
                         receipt['shapes'])
        self.assertEqual([], receipt['reported'])
        self.assertTrue((self.output / 'artifact.sha512').exists())

    def test_unapproved_lint_blocks_replay_and_exact_acceptance_allows_completion(self):
        vector = self.root / 'read.vector.json'
        vector.write_text('{"operation":"module.read"}')
        finding = {'code': 'missing_description', 'severity': 'warning', 'message': 'Missing description.',
                   'property': '/properties/Name'}
        accepted = self.root / 'accepted-lint.json'
        accepted.write_text(json.dumps([{'operation': 'module.read', 'code': finding['code'],
                                         'property': finding['property'], 'approvalReference': 'test-only recorded approval'}]))
        artifact_bytes = self.artifact.read_bytes()
        def execute(command, cwd, **kwargs):
            cwd = Path(cwd)
            stdout, exit_code = '{}', 0
            if command[1] == 'restore':
                write_restore_assets(cwd / 'host', cwd / 'packages', artifact_bytes)
            elif '--full-catalog' in command:
                stdout = json.dumps({'diagnostics': [], 'modules': [{'name': 'module', 'operations': [{'name': 'module.read'}]}]})
            elif '--manifest-catalog' in command:
                stdout = MANIFEST
            elif 'describe' in command:
                stdout, exit_code = json.dumps({'lintFindings': [finding]}), 1
            return subprocess.CompletedProcess(command, exit_code, stdout, '')
        for accepted_lint in [None, accepted]:
            with self.subTest(accepted=accepted_lint is not None):
                (self.output / 'artifact.sha512').write_text('old successful hash')
                with patch('verify_artifact.subprocess.run', side_effect=execute), \
                     patch('verify_artifact.validate_vectors', return_value=[]) as validation, redirect_stdout(io.StringIO()):
                    if accepted_lint is None:
                        with self.assertRaisesRegex(RuntimeError, 'Description lint differs from exact approvals: unapproved='):
                            verify(self.repo, self.artifact, [vector], self.output)
                    else:
                        verify(self.repo, self.artifact, [vector], self.output, accepted_lint=accepted_lint)
                receipt = json.loads((self.output / 'verification.json').read_text())
                self.assertEqual([1], [check['exitCode'] for check in receipt['checks'] if check['label'] == 'module.read'])
                replays = [check for check in receipt['checks'] if check['label'] == 'replay']
                if accepted_lint is None:
                    self.assertEqual('failed', receipt['result'])
                    self.assertFalse((self.output / 'artifact.sha512').exists())
                    self.assertEqual([], replays)
                    validation.assert_not_called()
                else:
                    self.assertEqual('passed', receipt['result'])
                    self.assertEqual([0], [check['exitCode'] for check in replays])
                    self.assertTrue((self.output / 'artifact.sha512').exists())
                    self.assertEqual(str(accepted), receipt['acceptedLint'])
                    validation.assert_called_once()


class VerificationReportTests(unittest.TestCase):
    setUp = VerifierFailureTests.setUp

    def execute(self, inventory_stderr):
        artifact_bytes = self.artifact.read_bytes()
        def run(command, cwd, **kwargs):
            cwd = Path(cwd)
            stdout, stderr = '{}', ''
            if command[1] == 'restore':
                write_restore_assets(cwd / 'host', cwd / 'packages', artifact_bytes)
            elif '--full-catalog' in command:
                stdout = json.dumps({'diagnostics': [], 'modules': [{'name': 'module', 'operations': [{'name': 'module.read'}]}]})
            elif '--manifest-catalog' in command:
                stdout = MANIFEST
            elif 'describe' in command:
                stdout = '{"lintFindings":[]}'
            elif '--inventory' in command:
                stdout, stderr = '[]', inventory_stderr
            return subprocess.CompletedProcess(command, 0, stdout, stderr)
        return run

    def test_vector_and_inventory_reports_are_recorded_printed_once_and_never_fail(self):
        vector = self.root / 'read.vector.json'
        vector.write_text('{"operation":"module.read"}')
        inventory = self.root / 'inventory.json'
        inventory.write_text('{"purpose":"fixture"}')
        def validate(vectors, artifact, package, shapes, reports, *, snapshots):
            reports.append('vector version report')
            return []
        inventory_stderr = ('reported: inventory public report\nunrelated diagnostic\n'
                            'reported: vector version report\nreported: inventory internal report\n')
        captured = io.StringIO()
        with patch('verify_artifact.subprocess.run', side_effect=self.execute(inventory_stderr)), \
             patch('verify_artifact.validate_vectors', side_effect=validate), \
             redirect_stdout(io.StringIO()), redirect_stderr(captured):
            receipt = verify(self.repo, self.artifact, [vector], self.output, inventory=inventory)
        expected = ['vector version report', 'inventory public report', 'inventory internal report']
        self.assertEqual('passed', receipt['result'])
        self.assertEqual(expected, receipt['reported'])
        self.assertEqual(expected, json.loads((self.output / 'verification.json').read_text())['reported'])
        self.assertEqual(''.join(f'reported: {item}\n' for item in expected), captured.getvalue())
        self.assertTrue((self.output / 'artifact.sha512').exists())

    def test_uncovered_shape_from_the_manifest_catalog_fails_verification(self):
        vector = self.root / 'read.vector.json'
        vector.write_text(json.dumps(json.loads((Path(__file__).parent / 'sample-query.json').read_text()) | {'operation': 'module.read'}))
        manifest = json.dumps([{'packageId': 'Module.Contracts', 'operations': [
            {'name': 'module.read', 'kind': 'query', 'shape': 'covered'},
            {'name': 'module.write', 'kind': 'command', 'shape': 'uncovered'}]}])
        def validate(vectors, artifact, package, shapes, reports, *, snapshots):
            self.assertEqual({'module.read': 'covered', 'module.write': 'uncovered'}, shapes)
            return ["module: Operation Shape 'uncovered' has no approved vector (operations: module.write)."]
        run = self.execute('')
        with patch('verify_artifact.subprocess.run', side_effect=lambda command, cwd, **kwargs:
                       subprocess.CompletedProcess(command, 0, manifest, '') if '--manifest-catalog' in command else
                       subprocess.CompletedProcess(command, 0, json.dumps({'diagnostics': [], 'modules': [
                           {'name': 'module', 'operations': [{'name': 'module.read'}, {'name': 'module.write'}]}]}), '')
                       if '--full-catalog' in command else run(command, cwd, **kwargs)), \
             patch('verify_artifact.validate_vectors', side_effect=validate), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "^module: Operation Shape 'uncovered' has no approved vector \\(operations: module.write\\)\\.$"):
                verify(self.repo, self.artifact, [vector], self.output)
        receipt = json.loads((self.output / 'verification.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertNotIn('shapes', receipt)
        self.assertFalse((self.output / 'artifact.sha512').exists())

    def test_manifest_shapes_require_one_package_entry_with_a_shape_per_operation(self):
        entry = {'packageId': 'MODULE.contracts', 'operations': [{'name': 'module.read', 'kind': 'query', 'shape': 'key'}]}
        self.assertEqual({'module.read': 'key'}, manifest_shapes([entry], 'Module.Contracts'))
        for manifest, message in [
                ([], 'Module.Contracts: manifest Catalog must contain exactly one entry for the package; found 0.'),
                ([entry, entry], 'Module.Contracts: manifest Catalog must contain exactly one entry for the package; found 2.'),
                ([dict(entry, operations=[])], 'Module.Contracts: manifest Catalog requires unique operations, each with an Operation Shape.'),
                ([dict(entry, operations=[{'name': 'module.read', 'kind': 'query'}])],
                 'Module.Contracts: manifest Catalog requires unique operations, each with an Operation Shape.'),
                ([dict(entry, operations=[{'name': 'module.read', 'kind': 'query', 'shape': ''}])],
                 'Module.Contracts: manifest Catalog requires unique operations, each with an Operation Shape.'),
                ([dict(entry, operations=entry['operations'] * 2)],
                 'Module.Contracts: manifest Catalog requires unique operations, each with an Operation Shape.')]:
            with self.subTest(manifest=manifest):
                with self.assertRaises(RuntimeError) as failure:
                    manifest_shapes(manifest, 'Module.Contracts')
                self.assertEqual(message, str(failure.exception))

    def test_only_prefixed_stderr_lines_are_reports(self):
        self.assertEqual(['first', 'second: detail'],
                         stderr_reports('reported: first\nnot reported: x\n reported: indented\nreported: second: detail\n'))

    def test_check_host_parallel_describe_preserves_operation_order_and_stringifies_commands(self):
        vector = self.root / 'read.vector.json'
        vector.write_text(json.dumps(json.loads((Path(__file__).parent / 'sample-query.json').read_text()) | {'operation': 'module.b'}))
        manifest = json.dumps([{'packageId': 'Module.Contracts', 'operations': [
            {'name': 'module.c', 'kind': 'query', 'shape': 's1'},
            {'name': 'module.a', 'kind': 'query', 'shape': 's2'},
            {'name': 'module.b', 'kind': 'query', 'shape': 's3'}]}])

        run = self.execute('')
        def fake_run(command, cwd, **kwargs):
            if '--manifest-catalog' in command:
                return subprocess.CompletedProcess(command, 0, manifest, '')
            if '--full-catalog' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'diagnostics': [], 'modules': [
                    {'name': 'module', 'operations': [{'name': 'module.a'}, {'name': 'module.b'}, {'name': 'module.c'}]}]}), '')
            if 'modules' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'modules': [{'name': 'module'}]}), '')
            if 'operations' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'operations': [
                    {'name': 'module.a'}, {'name': 'module.b'}, {'name': 'module.c'}]}), '')
            if 'describe' in command:
                op = command[command.index('describe') + 1]
                return subprocess.CompletedProcess(command, 0, json.dumps({'name': op, 'lintFindings': []}), '')
            return run(command, cwd, **kwargs)

        with patch('verify_artifact.subprocess.run', side_effect=fake_run), \
                patch('verify_artifact.validate_vectors', return_value=[]), \
                redirect_stdout(io.StringIO()):
            receipt = verify(self.repo, self.artifact, [vector], self.output)
        describe_checks = [c for c in receipt['checks'] if c['label'].startswith('module.')]
        self.assertEqual(['module.a', 'module.b', 'module.c'], [c['label'] for c in describe_checks])
        self.assertTrue(all(isinstance(part, str) for check in describe_checks for part in check['command']))

    def test_check_host_parallel_describe_failure_records_all_completed_diagnostics(self):
        vector = self.root / 'read.vector.json'
        vector.write_text(json.dumps(json.loads((Path(__file__).parent / 'sample-query.json').read_text()) | {'operation': 'module.a'}))
        manifest = json.dumps([{'packageId': 'Module.Contracts', 'operations': [
            {'name': 'module.d', 'kind': 'query', 'shape': 's4'},
            {'name': 'module.b', 'kind': 'query', 'shape': 's2'},
            {'name': 'module.a', 'kind': 'query', 'shape': 's1'},
            {'name': 'module.c', 'kind': 'query', 'shape': 's3'}]}])
        describe_outcomes = {
            'module.a': (0, json.dumps({'name': 'module.a', 'lintFindings': []}), 'diag-a\n'),
            'module.b': (2, '{"error":"bad-b"}', 'err-b\n'),
            'module.c': (0, json.dumps({'name': 'module.c', 'lintFindings': []}), 'diag-c\n'),
            'module.d': (2, '{"error":"bad-d"}', 'err-d\n'),
        }

        run = self.execute('')
        def fake_run(command, cwd, **kwargs):
            if '--manifest-catalog' in command:
                return subprocess.CompletedProcess(command, 0, manifest, '')
            if '--full-catalog' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'diagnostics': [], 'modules': [
                    {'name': 'module', 'operations': [{'name': name} for name in sorted(describe_outcomes)]}]}), '')
            if 'modules' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'modules': [{'name': 'module'}]}), '')
            if 'operations' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'operations': [
                    {'name': name} for name in sorted(describe_outcomes)]}), '')
            if 'describe' in command:
                op = command[command.index('describe') + 1]
                code, out, err = describe_outcomes[op]
                return subprocess.CompletedProcess(command, code, out, err)
            return run(command, cwd, **kwargs)

        with patch('verify_artifact.subprocess.run', side_effect=fake_run), \
                patch('verify_artifact.validate_vectors') as validate, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, r'^module\.b failed with exit 2;'):
                verify(self.repo, self.artifact, [vector], self.output)

        validate.assert_not_called()
        self.assertFalse((self.output / 'artifact.sha512').exists())
        receipt = json.loads((self.output / 'verification.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertIn('module.b failed with exit 2', receipt['error'])
        describe_checks = [c for c in receipt['checks'] if c['label'].startswith('module.')]
        self.assertEqual(['module.a', 'module.b', 'module.c', 'module.d'], [c['label'] for c in describe_checks])
        self.assertEqual([0, 2, 0, 2], [c['exitCode'] for c in describe_checks])
        for op, (_, expected_out, expected_err) in describe_outcomes.items():
            self.assertEqual(expected_out, (self.output / f'{op}.stdout.txt').read_text())
            self.assertEqual(expected_err, (self.output / f'{op}.stderr.txt').read_text())

    def test_check_host_parallel_describe_worker_exception_records_completed_siblings(self):
        vector = self.root / 'read.vector.json'
        vector.write_text(json.dumps(json.loads((Path(__file__).parent / 'sample-query.json').read_text()) | {'operation': 'module.b'}))
        manifest = json.dumps([{'packageId': 'Module.Contracts', 'operations': [
            {'name': 'module.c', 'kind': 'query', 'shape': 's3'},
            {'name': 'module.a', 'kind': 'query', 'shape': 's1'},
            {'name': 'module.b', 'kind': 'query', 'shape': 's2'}]}])

        run = self.execute('')
        def fake_run(command, cwd, **kwargs):
            if '--manifest-catalog' in command:
                return subprocess.CompletedProcess(command, 0, manifest, '')
            if '--full-catalog' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'diagnostics': [], 'modules': [
                    {'name': 'module', 'operations': [{'name': 'module.a'}, {'name': 'module.b'}, {'name': 'module.c'}]}]}), '')
            if 'modules' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'modules': [{'name': 'module'}]}), '')
            if 'operations' in command:
                return subprocess.CompletedProcess(command, 0, json.dumps({'operations': [
                    {'name': 'module.a'}, {'name': 'module.b'}, {'name': 'module.c'}]}), '')
            if 'describe' in command:
                op = command[command.index('describe') + 1]
                if op == 'module.a':
                    raise OSError('spawn failed for module.a')
                return subprocess.CompletedProcess(command, 0, json.dumps({'name': op, 'lintFindings': []}), f'diag-{op}\n')
            return run(command, cwd, **kwargs)

        with patch('verify_artifact.subprocess.run', side_effect=fake_run), \
                patch('verify_artifact.validate_vectors') as validate, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(OSError, r'^spawn failed for module\.a$'):
                verify(self.repo, self.artifact, [vector], self.output)

        validate.assert_not_called()
        self.assertFalse((self.output / 'artifact.sha512').exists())
        receipt = json.loads((self.output / 'verification.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertEqual('OSError: spawn failed for module.a', receipt['error'])
        describe_checks = [c for c in receipt['checks'] if c['label'].startswith('module.')]
        self.assertEqual(['module.b', 'module.c'], [c['label'] for c in describe_checks])
        for op in ('module.b', 'module.c'):
            self.assertEqual(json.dumps({'name': op, 'lintFindings': []}), (self.output / f'{op}.stdout.txt').read_text())
            self.assertEqual(f'diag-{op}\n', (self.output / f'{op}.stderr.txt').read_text())


class ResolvedPackageEvidenceTests(unittest.TestCase):
    setUp = EnrolledArtifactTests.setUp

    def test_records_actual_restored_version_and_both_hashes(self):
        records = resolved_packages(self.assets)
        self.assertEqual('Module.Contracts', records[0]['id'])
        self.assertEqual('1.0.0', records[0]['version'])
        self.assertEqual(self.digest, records[0]['artifactHash'])
        self.assertEqual(records[0]['assetsHash'], records[0]['artifactHash'])

    def test_changed_resolved_support_bytes_fail(self):
        self.artifact.write_bytes(b'modified restored support package')
        with self.assertRaisesRegex(RuntimeError, 'differ from the assets content hash'):
            resolved_packages(self.assets)


class SignedPackageHashTests(unittest.TestCase):
    setUp = EnrolledArtifactTests.setUp

    def test_non_string_hashes_are_refused_with_their_package_or_metadata_location(self):
        identity = 'Module.Contracts/1.0.0'
        library = self.assets['libraries'][identity]
        metadata = self.artifact.parent / '.nupkg.metadata'
        for value in (None, 123, [], {}):
            with self.subTest(source='assets', value=value):
                library['sha512'] = value
                with self.assertRaises(RuntimeError) as error:
                    resolved_packages(self.assets)
                self.assertEqual(f'project.assets.json library {identity!r} sha512: expected a string hash.',
                                 str(error.exception))
                library['sha512'] = self.digest
            with self.subTest(source='metadata', value=value):
                metadata.write_text(json.dumps({'contentHash': value}))
                with self.assertRaises(RuntimeError) as error:
                    resolved_packages(self.assets)
                self.assertEqual(f'{metadata}:/contentHash: expected a string hash.', str(error.exception))

    def test_matching_content_metadata_without_archive_sidecar_cannot_authorize_signed_bytes(self):
        canonical = 'NuGet canonical restore content hash'
        self.assets['libraries']['Module.Contracts/1.0.0']['sha512'] = canonical
        (self.artifact.parent / '.nupkg.metadata').write_text(json.dumps({'contentHash': canonical}))
        for archive in [b'original signed archive', b'changed signed dependency archive']:
            with self.subTest(archive=archive):
                self.artifact.write_bytes(archive)
                with self.assertRaisesRegex(RuntimeError, 'independent cached archive hash is required'):
                    resolved_packages(self.assets)

    def test_restore_content_hash_and_exact_archive_hash_can_differ(self):
        canonical = 'NuGet canonical restore content hash'
        self.assets['libraries']['Module.Contracts/1.0.0']['sha512'] = canonical
        (self.artifact.parent / '.nupkg.metadata').write_text(json.dumps({'contentHash': canonical}))
        self.artifact.with_suffix('.nupkg.sha512').write_text(self.digest.removeprefix('sha512-'))
        self.assertEqual(self.artifact, artifact_for(self.assets, 'Module.Contracts', self.receipt)[0])
        restored = resolved_packages(self.assets)[0]
        self.assertEqual('sha512-' + canonical, restored['assetsHash'])
        self.assertEqual(self.digest, restored['artifactHash'])
        self.assertNotEqual(restored['assetsHash'], restored['artifactHash'])
        self.artifact.write_bytes(b'changed signed archive bytes')
        with self.assertRaisesRegex(RuntimeError, 'cached archive hash'):
            artifact_for(self.assets, 'Module.Contracts', self.receipt)

class FullV1ScopeTests(unittest.TestCase):
    def test_required_modules_cannot_be_replaced_by_local_green(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'v1-scope.json'
            source.write_text(json.dumps({'requiredModules': ['parties', 'tenants']}))
            self.assertEqual(['tenants'], check_enrolled.required_scope(source, {'parties', 'sample'}))
            self.assertEqual([], check_enrolled.required_scope(source, {'parties', 'tenants'}))
            for invalid in [{}, {'requiredModules': []}, {'requiredModules': ['parties', 'parties']},
                            {'requiredModules': [None]}, []]:
                source.write_text(json.dumps(invalid))
                with self.subTest(invalid=invalid), self.assertRaisesRegex(RuntimeError, 'requiredModules'):
                    check_enrolled.required_scope(source, {'parties', 'tenants'})


class CombinedConsumptionHashTests(unittest.TestCase):
    def built_host(self, repo):
        host = repo / 'tests/Hexalith.McpCli.ConformanceHost'
        binary = host / 'bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b'already built production host')
        assets = host / 'obj/project.assets.json'
        assets.parent.mkdir()
        assets.write_text('{}')
        return binary

    def test_combined_replay_uses_retained_inputs_host_assets_and_every_approved_module(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            self.built_host(repo)
            output = repo / 'evidence'
            receipts, selections = [], []
            for module in ['first', 'second']:
                package_id = module.title() + '.Contracts'
                retained = output / package_id / 'inputs-retained'
                retained.mkdir(parents=True)
                artifact = retained / 'contracts.nupkg'
                artifact.write_bytes(b'retained package bytes')
                vector = retained / 'read.vector.json'
                vector.write_text(json.dumps({'operation': module + '.read'}))
                receipts.append({'packageId': package_id, 'version': '1.0.0', 'approvedModule': module,
                    'operations': [module + '.read'], 'artifactHash': archive_hash(artifact.read_bytes()), 'retainedInputs': {
                        'artifact': 'inputs-retained/contracts.nupkg',
                        'vectors': {'original/read.json': 'inputs-retained/read.vector.json'}},
                    'vectors': {'original/read.json': hashlib.sha256(vector.read_bytes()).hexdigest()}})
                selections.append((artifact, (package_id, '1.0.0'), [vector]))
            with patch('check_enrolled.subprocess.run', return_value=subprocess.CompletedProcess([], 0, '', '')), \
                    patch('check_enrolled.run_catalog', return_value={'modules': ['first', 'second']}) as replay:
                progress = check_enrolled.production_replay(repo, output, receipts)
            host = repo / 'tests/Hexalith.McpCli.ConformanceHost'
            replay.assert_called_once_with(host / 'bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll', selections,
                assets_path=host / 'obj/project.assets.json', evidence_dir=output / 'production-observations',
                expected_modules={'First.Contracts': 'first', 'Second.Contracts': 'second'},
                expected_vector_hashes={sources[0]: hashlib.sha256(sources[0].read_bytes()).hexdigest()
                                        for _, _, sources in selections})
            self.assertEqual('passed', progress['result'])
            self.assertEqual(2, progress['operationCount'])
            self.assertEqual(2, progress['vectorCount'])

    def test_retained_vector_mutation_before_production_replay_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.built_host(root)
            output = root / 'evidence'
            package = output / 'Module.Contracts'
            package.mkdir(parents=True)
            vector = package / 'read.vector.json'
            vector.write_text('{"operation":"module.read"}')
            receipt = {'packageId': 'Module.Contracts', 'version': '1.0.0', 'approvedModule': 'module',
                       'operations': ['module.read'],
                       'retainedInputs': {'artifact': 'module.nupkg', 'vectors': {'original.json': vector.name}},
                       'vectors': {'original.json': hashlib.sha256(vector.read_bytes()).hexdigest()}}
            vector.write_text('{"operation":"module.read","changed":true}')
            with patch('check_enrolled.subprocess.run') as commands, \
                    patch('check_enrolled.run_catalog') as replay:
                with self.assertRaisesRegex(RuntimeError, 'retained vector bytes differ from recorded verification hash'):
                    check_enrolled.production_replay(root, output, [receipt])
            replay.assert_not_called()
            commands.assert_not_called()


class ProductionProgressTests(unittest.TestCase):
    def test_missing_built_host_and_replay_failures_retain_structured_progress(self):
        for failed_phase in ['production-inputs', 'production-replay']:
            with self.subTest(phase=failed_phase), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                output = root / 'evidence'
                package = output / 'Module.Contracts'
                package.mkdir(parents=True)
                artifact = package / 'module.nupkg'
                artifact.write_bytes(b'approved artifact')
                vector = package / 'read.vector.json'
                vector.write_text('{"operation":"module.read"}')
                receipt = {'result': 'pending', 'packageId': 'Module.Contracts', 'version': '1.0.0', 'approvedModule': 'module',
                           'operations': ['module.read'], 'artifactHash': archive_hash(artifact.read_bytes()),
                           'retainedInputs': {'artifact': artifact.name, 'vectors': {'original.json': vector.name}},
                           'vectors': {'original.json': hashlib.sha256(vector.read_bytes()).hexdigest()}}
                if failed_phase == 'production-replay':
                    CombinedConsumptionHashTests().built_host(root)
                progress = []
                expected = 'specific replay failure' if failed_phase == 'production-replay' else 'already built production ConformanceHost'
                with patch('check_enrolled.run_catalog', side_effect=RuntimeError('specific replay failure')) as catalog:
                    with self.assertRaisesRegex(RuntimeError, expected):
                        check_enrolled.production_replay(root, output, [receipt], lambda item: progress.append(dict(item)))
                self.assertEqual('failed', progress[-1]['result'])
                self.assertEqual(failed_phase, progress[-1]['phase'])
                self.assertEqual([], progress[-1]['checks'])
                if failed_phase == 'production-replay':
                    catalog.assert_called_once()
                    self.assertIn(expected, (output / 'production-replay.stderr.txt').read_text())
                else:
                    catalog.assert_not_called()
