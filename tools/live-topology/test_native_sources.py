"""Exercise actual private Git fixtures and byte/identity custody without starting services."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import native_sources


class NativeSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._template_temporary = tempfile.TemporaryDirectory()
        cls._template_root = Path(cls._template_temporary.name) / 'module'
        cls._template_root.mkdir()
        cls._template_selection = {'sources': {}}
        for module in native_sources.MODULES:
            checkout = cls._template_root / 'references' / module
            checkout.mkdir(parents=True)
            subprocess.run(['git', 'init', '--quiet', str(checkout)], check=True)
            project = checkout / 'src' / module / (module + '.csproj')
            project.parent.mkdir(parents=True)
            project.write_text('<Project/>')
            if module == 'Hexalith.Parties':
                legacy = checkout / native_sources.PARTIES_LEGACY_HOST
                legacy.parent.mkdir(parents=True)
                legacy.write_text('<Project/>')
            (checkout / '.gitignore').write_text('bin/\nobj/\n')
            subprocess.run(['git', 'add', '.'], cwd=checkout, check=True)
            subprocess.run(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                            '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'test: fixture source'], cwd=checkout, check=True)
            commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=checkout).decode().strip()
            cls._template_selection['sources'][module] = {'commit': commit}

    @classmethod
    def tearDownClass(cls):
        cls._template_temporary.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'module'
        shutil.copytree(self._template_root, self.root)
        self.selection = copy.deepcopy(self._template_selection)
        self.calls = []

    def bounded(self, command, _seconds, _output, *, cwd=None, **_kwargs):
        self.calls.append(command)
        subprocess.run(command, cwd=cwd, check=True, capture_output=True)
        return ''

    def create(self):
        return native_sources.create(self.root, self.root.parent / 'private', self.selection, self.root.parent, self.bounded)

    def test_private_fixtures_preserve_source_identity_and_seal_source_assets_and_outputs(self):
        proof = self.create()
        for module, entry in proof['modules'].items():
            checkout = Path(entry['path'])
            output = checkout / 'src' / module / 'bin/Release/net11.0/host.dll'
            output.parent.mkdir(parents=True)
            output.write_bytes(b'distinct fixture build')
            assets = checkout / 'src' / module / 'obj/project.assets.json'
            assets.parent.mkdir()
            assets.write_text('{}')
            self.assertFalse((checkout / 'references/Hexalith.Builds/.git').exists())
        native_sources.seal(proof)
        native_sources.require(proof)
        self.assertEqual('prepared', proof['result'])
        self.assertEqual(set(native_sources.MODULES), set(proof['modules']))
        entry = proof['modules']['Hexalith.Tenants']
        self.assertIn('src/Hexalith.Tenants/bin/Release/net11.0/host.dll', entry['files'])
        self.assertIn('src/Hexalith.Tenants/obj/project.assets.json', entry['files'])
        output = Path(entry['path']) / 'src/Hexalith.Tenants/bin/Release/net11.0/host.dll'
        output.write_bytes(b'changed fixture')
        with self.assertRaisesRegex(ValueError, 'bytes changed'):
            native_sources.require(proof)
        self.assertFalse(any((self.root / 'references/Hexalith.Tenants').rglob('host.dll')))

    def test_dirty_source_is_rejected_before_it_can_become_a_new_seal(self):
        proof = self.create()
        project = Path(proof['modules']['Hexalith.Parties']['path']) / 'src/Hexalith.Parties/Hexalith.Parties.csproj'
        project.write_text('<Changed/>')
        with self.assertRaisesRegex(ValueError, 'source identity'):
            native_sources.seal(proof)

    def test_parties_legacy_qualification_requires_and_seals_the_complete_host(self):
        proof = self.create()
        entry = proof['modules']['Hexalith.Parties']
        checkout = Path(entry['path'])
        with self.assertRaisesRegex(ValueError, 'real, separately built and sealed'):
            native_sources.require_parties_legacy_host(native_sources.seal(proof))
        assets = checkout / 'src/Hexalith.Parties.Mcp/obj/project.assets.json'
        assets.parent.mkdir(parents=True)
        assets.write_text('{}')
        for suffix in ('.dll', '.deps.json', '.runtimeconfig.json'):
            output = checkout / (native_sources.PARTIES_LEGACY_OUTPUT + suffix)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(suffix)
        native_sources.seal(proof)
        self.assertIn(str(output.relative_to(checkout)), entry['files'])
        native_sources.require_parties_legacy_host(proof)
        native_sources.require(proof)
        output.write_text('mutated runtime configuration')
        with self.assertRaisesRegex(ValueError, 'bytes changed'):
            native_sources.require(proof)

    def test_nested_builds_and_in_place_source_fixtures_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            native_sources.create(self.root, self.root / 'private', self.selection, self.root, self.bounded)
        proof = self.create()
        nested = Path(proof['modules']['Hexalith.Tenants']['path']) / 'references/Hexalith.Builds/Props/Directory.Packages.props'
        nested.parent.mkdir(parents=True)
        nested.write_text('<Project/>')
        with self.assertRaises(ValueError):
            native_sources.seal(proof)

    def test_missing_local_checkout_fetches_origin_without_nested_submodules(self):
        module = 'Hexalith.Projects'
        shutil.rmtree(self.root / 'references' / module)
        (self.root / 'references' / module).mkdir()
        commit = self.selection['sources'][module]['commit']
        calls = []

        def bounded(command, _seconds, _output, *, cwd=None, **_kwargs):
            calls.append(command)
            if command[1] == 'clone' and str(command[-2]).endswith('Hexalith.Projects'):
                raise AssertionError('An uninitialized gitlink must not clone the empty local path.')
            if command[1] == 'clone':
                subprocess.run(command, check=True, capture_output=True)
                return ''
            if command[:2] == ['git', 'init']:
                subprocess.run(['git', 'init', '--quiet'], cwd=cwd, check=True)
                return ''
            if command[:3] == ['git', 'remote', 'add']:
                subprocess.run(command, cwd=cwd, check=True, capture_output=True)
                return ''
            if command[1] == 'fetch':
                self.assertIn('--no-recurse-submodules', command)
                return ''
            if command[1] == 'checkout':
                self.assertIn('--no-recurse-submodules', command)
                return ''
            subprocess.run(command, cwd=cwd, check=True, capture_output=True)
            return ''

        proof = native_sources.create(self.root, self.root.parent / 'private-gitlink', self.selection,
                                      self.root.parent, bounded)
        self.assertEqual(commit, proof['modules'][module]['commit'])
        self.assertEqual([commit], [command[-1] for command in calls if command[1] == 'fetch'])
        self.assertTrue(any(command[1] == 'init' for command in calls))
        self.assertFalse(any(command[1] == 'clone' and str(command[-2]).endswith(module) for command in calls))

    def test_seal_scopes_hashed_files_to_build_and_runtime_trees_while_git_guards_whole_checkout(self):
        checkout = self.root / 'references' / 'Hexalith.Projects'
        sealed_extras = {
            'Directory.Build.props': '<Project/>',
            'module/hexalith.module-manifest.v2.json': '{"schemaVersion":2}',
            'deploy/dapr/statestore.yaml': 'apiVersion: dapr.io/v1alpha1',
            'eng/build.ps1': 'Write-Output ok',
            '.config/dotnet-tools.json': '{"version":1}',
            'references/Directory.Build.targets': '<Project/>',
        }
        excluded_extras = {
            '_bmad-output/large-evidence.bin': 'not-a-build-input',
            'docs/guide.md': '# Guide',
            '.agents/skill.md': '# Skill',
            'tests/UnitTest.cs': 'class UnitTest {}',
        }
        for rel, content in {**sealed_extras, **excluded_extras}.items():
            target = checkout / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        subprocess.run(['git', 'add', '.'], cwd=checkout, check=True)
        subprocess.run(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                        '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'test: add build and non-build trees'],
                       cwd=checkout, check=True)
        self.selection['sources']['Hexalith.Projects']['commit'] = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=checkout).decode().strip()

        proof = self.create()
        native_sources.seal(proof)
        native_sources.require(proof)
        entry = proof['modules']['Hexalith.Projects']
        private_checkout = Path(entry['path'])

        for rel in ('.gitignore', 'src/Hexalith.Projects/Hexalith.Projects.csproj', *sealed_extras):
            self.assertIn(rel, entry['files'])
            self.assertEqual(hashlib.sha256((private_checkout / rel).read_bytes()).hexdigest(), entry['files'][rel])
        for rel in excluded_extras:
            self.assertNotIn(rel, entry['files'])

        unsealed = private_checkout / '_bmad-output/large-evidence.bin'
        unsealed.write_text('tampered-outside-sealed-hash-list')
        with self.assertRaisesRegex(ValueError, 'source identity'):
            native_sources.require(proof)
        unsealed.write_text(excluded_extras['_bmad-output/large-evidence.bin'])
        native_sources.require(proof)

        broken_link = private_checkout / 'src/Hexalith.Projects.Server/bin/Release/net11.0/dangling.dll'
        broken_link.parent.mkdir(parents=True, exist_ok=True)
        broken_link.symlink_to(private_checkout / 'does-not-exist.dll')
        with self.assertRaisesRegex(ValueError, 'symbolic links'):
            native_sources.seal(proof)


if __name__ == '__main__':
    unittest.main()
