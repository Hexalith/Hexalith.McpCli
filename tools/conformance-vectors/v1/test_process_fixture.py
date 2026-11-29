"""Keep the packaged sample fixture independent of real production enrollments."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch
import zipfile

from run_packaged_process_fixture import enroll_fixture, require_enrolled_replay
from verify_artifact import archive_hash, isolated_nuget_environment, restored_package


class ProcessFixtureEnrollmentTests(unittest.TestCase):
    def test_replaces_existing_enrollments_and_preserves_stack_references(self):
        project = ET.fromstring('''<Project><ItemGroup>
          <PackageReference Include="Existing.Contracts" HexalithContracts="true" />
          <PackageReference Include="Metadata.Contracts"><HexalithContracts>TRUE</HexalithContracts></PackageReference>
          <PackageReference Include="LowerAttribute.Contracts" hexalithcontracts="true" />
          <PackageReference Include="MixedAttribute.Contracts" hexalithContracts="TRUE" />
          <PackageReference Include="LowerElement.Contracts"><hexalithcontracts>true</hexalithcontracts></PackageReference>
          <PackageReference Include="MixedElement.Contracts"><hexalithContracts>TRUE</hexalithContracts></PackageReference>
          <PackageReference Include="Hexalith.EventStore.Contracts" hexalithcontracts="false" />
          <PackageReference Include="Microsoft.Extensions.Hosting"><hexalithContracts>FALSE</hexalithContracts></PackageReference>
        </ItemGroup></Project>''')
        enroll_fixture(project, 'Synthetic.Contracts')
        references = list(project.iter('PackageReference'))
        self.assertEqual(['Hexalith.EventStore.Contracts', 'Microsoft.Extensions.Hosting',
                          'Synthetic.Contracts'], [item.get('Include') for item in references])
        self.assertEqual('true', references[-1].get('HexalithContracts'))
        enroll_fixture(project, 'Synthetic.Contracts')
        self.assertEqual(3, len(list(project.iter('PackageReference'))))


    def test_combined_population_preserves_all_existing_enrollments_without_duplicates(self):
        project = ET.fromstring('''<Project><ItemGroup>
          <PackageReference Include="First.Contracts" HexalithContracts="true" />
          <PackageReference Include="Second.Contracts"><HexalithContracts>TRUE</HexalithContracts></PackageReference>
          <PackageReference Include="Stack.Root" />
        </ItemGroup></Project>''')
        for _ in range(2):
            enroll_fixture(project, 'Synthetic.Contracts', preserve_existing=True)
            self.assertEqual(['First.Contracts', 'Second.Contracts', 'Stack.Root', 'Synthetic.Contracts'],
                             [item.get('Include') for item in project.iter('PackageReference')])


class PackageFallbackTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temporary).resolve()
        self.feed = self.root / 'feed'
        self.feed.mkdir()
        self.candidate = self.feed / 'arbitrary-download-name.nupkg'
        with zipfile.ZipFile(self.candidate, 'w') as package:
            package.writestr('Sample.Contracts.nuspec', '<package><metadata><id>Sample.Contracts</id>'
                             '<version>1.0.0</version></metadata></package>')
        self.warm = self.root / 'warm'
        self.support = self.warm / 'transitive/1.1.0/metadata'
        self.support.parent.mkdir(parents=True)
        self.support.write_bytes(b'downloaded supporting package')
        self.cached = self.warm / 'sample.contracts/1.0.0/sample.contracts.1.0.0.nupkg'
        self.primary = self.root / 'private-packages'

    def env(self):
        return {'NUGET_PACKAGES': str(self.warm), 'NUGET_HTTP_CACHE_PATH': str(self.root / 'warm-http'),
                'NUGET_FALLBACK_PACKAGES': str(self.root / 'unfiltered-fallback'),
                'RestorePackagesPath': str(self.warm), 'RestoreFallbackFolders': str(self.warm)}

    def warm_files(self):
        return {path.relative_to(self.warm): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.warm.rglob('*') if path.is_file()}

    def test_clean_fallback_keeps_transitives_read_only_and_uses_a_private_write_path(self):
        before = self.warm_files()
        environment = isolated_nuget_environment(self.root, self.primary, self.feed, self.env())
        fallback = Path(environment['NUGET_FALLBACK_PACKAGES'])
        self.assertEqual(str(self.primary), environment['NUGET_PACKAGES'])
        self.assertEqual(str(self.primary), environment['RestorePackagesPath'])
        self.assertEqual(str(fallback), environment['RestoreFallbackFolders'])
        self.assertEqual(self.env()['NUGET_HTTP_CACHE_PATH'], environment['NUGET_HTTP_CACHE_PATH'])
        if os.name == 'posix':
            self.assertEqual(self.support, (fallback / self.support.relative_to(self.warm)).resolve())
        self.assertFalse((fallback / 'sample.contracts').exists())
        self.assertEqual(before, self.warm_files())

    def test_same_bytes_in_fallback_are_resolved_with_restore_hashes_checked(self):
        self.cached.parent.mkdir(parents=True)
        data = self.candidate.read_bytes()
        self.cached.write_bytes(data)
        environment = isolated_nuget_environment(self.root, self.primary, self.feed, self.env())
        fallback = Path(environment['NUGET_FALLBACK_PACKAGES'])
        self.assertEqual(self.warm, fallback)
        self.assertFalse(self.primary.exists())
        assets = {'packageFolders': {str(self.primary): {}, str(fallback): {}}}
        library = {'path': 'sample.contracts/1.0.0', 'sha512': archive_hash(data)}
        archive, hashes = restored_package(assets, 'Sample.Contracts/1.0.0', library)
        self.assertEqual(self.cached, archive)
        self.assertEqual(archive_hash(data), hashes['artifactHash'])
        (self.cached.parent / '.nupkg.metadata').write_text(json.dumps({'contentHash': 'wrong content hash'}))
        with self.assertRaisesRegex(RuntimeError, 'differ from the assets content hash'):
            restored_package(assets, 'Sample.Contracts/1.0.0', library)
        (self.cached.parent / '.nupkg.metadata').write_text(json.dumps({'contentHash': archive_hash(data)}))
        self.cached.with_suffix('.nupkg.sha512').write_text('wrong archive hash')
        with self.assertRaisesRegex(RuntimeError, 'differ from the cached archive hash'):
            restored_package(assets, 'Sample.Contracts/1.0.0', library)

    def test_different_archive_bytes_exclude_the_whole_id_and_keep_other_transitives(self):
        self.cached.parent.mkdir(parents=True)
        with zipfile.ZipFile(self.candidate) as package:
            nuspec = package.read('Sample.Contracts.nuspec')
        with zipfile.ZipFile(self.cached, 'w') as package:
            package.writestr('Sample.Contracts.nuspec', nuspec)
            package.writestr('other', b'different package file')
        other_version = self.cached.parent.with_name('2.0.0')
        other_version.mkdir()
        (other_version / 'other').write_bytes(b'other cached version')
        before = self.warm_files()
        environment = isolated_nuget_environment(self.root, self.primary, self.feed, self.env())
        fallback = Path(environment['NUGET_FALLBACK_PACKAGES'])
        self.assertNotEqual(self.warm, fallback)
        self.assertFalse((fallback / 'sample.contracts').exists())
        if os.name == 'posix':
            self.assertTrue((fallback / 'transitive').is_symlink())
        self.assertEqual(before, self.warm_files())

    def test_absent_warm_cache_uses_empty_fallback_and_private_write_path(self):
        environment = isolated_nuget_environment(
            self.root, self.primary, self.feed, {'NUGET_PACKAGES': str(self.root / 'missing')})
        self.assertEqual(str(self.primary), environment['NUGET_PACKAGES'])
        self.assertEqual([], list(Path(environment['NUGET_FALLBACK_PACKAGES']).iterdir()))

    def test_discovers_the_configured_default_cache_with_dotnet(self):
        result = subprocess.CompletedProcess([], 0, f'global-packages: {self.warm}\n', '')
        with patch('verify_artifact.subprocess.run', return_value=result) as resolve:
            environment = isolated_nuget_environment(self.root, self.primary, self.feed, {})
        resolve.assert_called_once_with(['dotnet', 'nuget', 'locals', 'global-packages', '--list', '--force-english-output'],
                                       cwd=self.root, env={}, capture_output=True, text=True, check=False)
        fallback = Path(environment['NUGET_FALLBACK_PACKAGES'])
        if os.name == 'posix':
            self.assertEqual(self.support, (fallback / self.support.relative_to(self.warm)).resolve())


class ProcessFixtureEvidenceTests(unittest.TestCase):
    def test_requires_production_and_each_child_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            child = output / 'Sample.Contracts'
            child.mkdir()
            observations = output / 'production-observations'
            observations.mkdir()
            result = {'packageId': child.name, 'result': 'passed', 'artifactHash': 'sha512-sample',
                      'retainedInputs': {'artifact': 'inputs/artifacts/sample.nupkg'},
                      'vectors': {'sample.vector.json': 'hash'}, 'checks': []}
            report = {'results': [result], 'productionReplay': {'result': 'passed', 'packageCount': 1, 'vectorCount': 1}}
            receipt = child / 'verification.json'
            receipt.write_text(json.dumps(result))
            digest = child / 'artifact.sha512'
            digest.write_text('sha512-sample  sample.nupkg\n')
            self.assertEqual(observations, require_enrolled_replay(report, output))
            report['productionReplay']['result'] = 'pending'
            with self.assertRaisesRegex(RuntimeError, 'did not finish production replay'):
                require_enrolled_replay(report, output)
            report['productionReplay']['result'] = 'passed'
            digest.write_text('sha512-wrong  sample.nupkg\n')
            with self.assertRaisesRegex(RuntimeError, 'did not seal its package checks'):
                require_enrolled_replay(report, output)


if __name__ == '__main__':
    unittest.main()
