"""Keep the packaged sample fixture independent of real production enrollments."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch
import zipfile

from run_packaged_process_fixture import enroll_fixture, require_enrolled_replay, sdk_response_cases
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

    def test_unavailable_warm_archive_is_excluded_without_blocking_private_restore(self):
        self.cached.parent.mkdir(parents=True)
        original = self.candidate.read_bytes()
        self.cached.write_bytes(original)
        read_bytes = Path.read_bytes
        for problem in (FileNotFoundError('evicted'), PermissionError('unreadable')):
            with self.subTest(problem=problem):
                def read(path):
                    if path == self.cached:
                        raise problem
                    return read_bytes(path)

                primary = self.primary.with_name(type(problem).__name__)
                with patch.object(Path, 'read_bytes', read):
                    environment = isolated_nuget_environment(self.root, primary, self.feed, self.env())
                fallback = Path(environment['NUGET_FALLBACK_PACKAGES'])
                self.assertFalse((fallback / 'sample.contracts').exists())
                self.assertEqual(str(primary), environment['NUGET_PACKAGES'])
                self.assertEqual(original, self.cached.read_bytes())
                if os.name == 'posix':
                    self.assertEqual(self.support, (fallback / self.support.relative_to(self.warm)).resolve())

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

    @unittest.skipUnless(os.name == 'posix', 'The filtered NuGet fallback is POSIX-only.')
    def test_real_restore_uses_fallback_for_a_dependency_absent_from_the_candidate_feed(self):
        def make_package(feed, package_id, dependencies=''):
            path = feed / f'{package_id}.1.0.0.nupkg'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr(f'{package_id}.nuspec', '<package><metadata>'
                                 f'<id>{package_id}</id><version>1.0.0</version><authors>Fixture</authors>'
                                 f'<description>Restore fixture</description>{dependencies}</metadata></package>')
                archive.writestr('lib/net11.0/_._', b'')

        def restore(name, package_id, source, environment):
            project = self.root / name / 'fixture.csproj'
            project.parent.mkdir()
            project.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
                               f'</PropertyGroup><ItemGroup><PackageReference Include="{package_id}" Version="1.0.0" />'
                               '</ItemGroup></Project>')
            completed = subprocess.run(['dotnet', 'restore', str(project), '--source', str(source)], cwd=self.root,
                                       env=environment, capture_output=True, text=True, timeout=30)
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            return json.loads((project.parent / 'obj/project.assets.json').read_text())

        warm_feed = self.root / 'seed-feed'
        warm_feed.mkdir()
        make_package(warm_feed, 'Fixture.Support')
        make_package(self.feed, 'Fixture.Candidate',
                     '<dependencies><dependency id="Fixture.Support" version="[1.0.0]"/></dependencies>')
        warm_env = {**os.environ, 'NUGET_PACKAGES': str(self.warm), 'RestorePackagesPath': str(self.warm),
                    'NUGET_FALLBACK_PACKAGES': '', 'RestoreFallbackFolders': ''}
        restore('warm-project', 'Fixture.Support', warm_feed, warm_env)
        before = self.warm_files()
        environment = isolated_nuget_environment(self.root, self.primary, self.feed, warm_env)
        assets = restore('candidate-project', 'Fixture.Candidate', self.feed, environment)
        self.assertEqual({self.primary, Path(environment['RestoreFallbackFolders'])},
                         {Path(path) for path in assets['packageFolders']})
        self.assertTrue((self.primary / 'fixture.candidate/1.0.0/fixture.candidate.1.0.0.nupkg').is_file())
        self.assertFalse((self.primary / 'fixture.support').exists())
        self.assertEqual(before, self.warm_files())


class SampleWorkspaceTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'The sample loopback entry point requires POSIX Bash.')
    def test_termination_joins_both_pack_jobs_before_removing_scratch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tools = root / 'checkout/tools/conformance-vectors/v1'
            tools.mkdir(parents=True)
            script = tools / 'run-sample-loopback.sh'
            shutil.copy2(Path(__file__).with_name(script.name), script)
            scratch = root / 'scratch'
            scratch.mkdir()
            dotnet = root / 'dotnet'
            dotnet.write_text(f'#!{sys.executable}\n' + '''
import os
from pathlib import Path
import signal
import sys
import time

root = Path(os.environ['PACK_TEST_ROOT'])
name = 'abstractions' if 'Abstractions' in sys.argv[2] else 'sample'
feed = Path(sys.argv[sys.argv.index('--output') + 1])

def terminate(*_):
    time.sleep(0.1)
    (root / (name + '-stopped')).write_text('feed present' if feed.is_dir() else 'feed already removed')
    sys.exit(143)

signal.signal(signal.SIGTERM, terminate)
(root / (name + '-started')).touch()
time.sleep(5)
sys.exit(12)
''')
            dotnet.chmod(0o700)
            environment = {**os.environ, 'PATH': str(root) + os.pathsep + os.environ['PATH'],
                           'TMPDIR': str(scratch), 'PACK_TEST_ROOT': str(root)}
            with subprocess.Popen(['bash', str(script)], env=environment, start_new_session=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as shell:
                try:
                    deadline = time.monotonic() + 5
                    while len(list(root.glob('*-started'))) != 2 and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertEqual(2, len(list(root.glob('*-started'))))
                    shell.terminate()
                    stdout, stderr = shell.communicate(timeout=10)
                    self.assertEqual((143, '', ''), (shell.returncode, stdout, stderr))
                finally:
                    if shell.poll() is None:
                        os.killpg(shell.pid, signal.SIGKILL)
                        shell.communicate(timeout=5)
            self.assertEqual(['feed present', 'feed present'],
                             [path.read_text() for path in sorted(root.glob('*-stopped'))])
            self.assertEqual([], list(scratch.iterdir()))

    @unittest.skipUnless(os.name == 'posix', 'The sample loopback entry point requires POSIX Bash.')
    def test_failed_pack_waits_for_its_sibling_before_removing_scratch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tools = root / 'checkout/tools/conformance-vectors/v1'
            tools.mkdir(parents=True)
            script = tools / 'run-sample-loopback.sh'
            shutil.copy2(Path(__file__).with_name(script.name), script)
            scratch = root / 'scratch'
            scratch.mkdir()
            dotnet = root / 'dotnet'
            dotnet.write_text(f'#!{sys.executable}\n' + '''
import os
from pathlib import Path
import sys
import time

root = Path(os.environ['PACK_TEST_ROOT'])
started = root / 'sibling-started'
if 'Abstractions' in sys.argv[2]:
    deadline = time.monotonic() + 5
    while not started.exists():
        if time.monotonic() >= deadline:
            sys.exit(12)
        time.sleep(0.01)
    sys.exit(7)
started.touch()
time.sleep(0.3)
feed = Path(sys.argv[sys.argv.index('--output') + 1])
(root / 'sibling-state').write_text('feed present' if feed.is_dir() else 'feed already removed')
''')
            dotnet.chmod(0o700)
            environment = {**os.environ, 'PATH': str(root) + os.pathsep + os.environ['PATH'],
                           'TMPDIR': str(scratch), 'PACK_TEST_ROOT': str(root)}
            result = subprocess.run(['bash', str(script)], env=environment, capture_output=True, text=True, timeout=15)
            self.assertEqual(7, result.returncode, result.stdout + result.stderr)
            self.assertEqual('feed present', (root / 'sibling-state').read_text())
            self.assertEqual([], list(scratch.iterdir()))

    @unittest.skipUnless(os.name == 'posix', 'The sample gate entry points require POSIX Bash.')
    def test_sample_gates_write_pack_and_restore_outputs_to_task_scratch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            checkout = root / 'checkout'
            tools = checkout / 'tools/conformance-vectors/v1'
            tools.mkdir(parents=True)
            executables = root / 'bin'
            executables.mkdir()
            scratch = root / 'scratch'
            scratch.mkdir()
            program = f'#!{sys.executable}\n' + '''
import os
from pathlib import Path
import sys

tool, *args = sys.argv
if Path(tool).name == 'python3' and '--nuget-fallback-overlay' in args:
    print(args[args.index('--nuget-fallback-overlay') + 1])
if Path(tool).name == 'dotnet' and args[0] == 'pack':
    option = '-p:NuspecOutputPath='
    directory = next((Path(arg.removeprefix(option)) for arg in args if arg.startswith(option)),
                     Path(args[1]).parent / 'obj')
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'sample.nuspec').write_text('generated package specification')
if Path(tool).name == 'dotnet' and args[0] == 'restore':
    assert Path(args[1]).is_relative_to(os.environ['TMPDIR'])
    primary = Path(os.environ['NUGET_PACKAGES'])
    assert primary.is_relative_to(os.environ['TMPDIR'])
    assert os.environ['RestorePackagesPath'] == str(primary)
    fallback = Path(os.environ['NUGET_FALLBACK_PACKAGES'])
    assert fallback == primary.with_name('packages-fallback')
    assert os.environ['RestoreFallbackFolders'] == str(fallback)
'''
            for command in ('dotnet', 'python3'):
                stub = executables / command
                stub.write_text(program)
                stub.chmod(0o700)
            environment = {**os.environ, 'PATH': str(executables) + os.pathsep + os.environ['PATH'], 'TMPDIR': str(scratch)}
            for script in ('run-sample-validation.sh', 'run-sample-loopback.sh'):
                with self.subTest(script=script):
                    shutil.copy2(Path(__file__).with_name(script), tools / script)
                    result = subprocess.run(['bash', str(tools / script)], cwd=checkout, env=environment,
                                            capture_output=True, text=True, timeout=15)
                    self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                    for group in ('src', 'tests'):
                        self.assertEqual([], list((checkout / group).rglob('*.nuspec')))
                    self.assertEqual([], list(scratch.iterdir()))


class ProcessFixtureEvidenceTests(unittest.TestCase):
    def test_requires_production_and_each_child_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            child = output / 'Sample.Contracts'
            child.mkdir()
            observations = output / 'production-observations'
            observations.mkdir()
            retained = {'sample-read.vector.json': 'read.vector.json', 'sample-write.vector.json': 'write.vector.json'}
            result = {'packageId': child.name, 'result': 'passed', 'artifactHash': 'sha512-sample',
                      'retainedInputs': {'artifact': 'inputs/artifacts/sample.nupkg', 'vectors': retained},
                      'vectors': dict.fromkeys(retained, 'hash'), 'checks': []}
            report = {'results': [result], 'productionReplay': {'result': 'passed', 'packageCount': 1, 'vectorCount': 2}}
            for operation, path in zip(('sample.read', 'sample.write'), retained.values()):
                (child / path).write_text(json.dumps({'operation': operation}))
                for label in ('CLI', 'MCP'):
                    for suffix in ('', '.gateway-error'):
                        (observations / f'{operation}.{label}{suffix}.json').write_text('{}')
            receipt = child / 'verification.json'
            receipt.write_text(json.dumps(result))
            digest = child / 'artifact.sha512'
            digest.write_text('sha512-sample  sample.nupkg\n')
            self.assertEqual(observations, require_enrolled_replay(report, output))
            omitted = observations / 'sample.write.MCP.gateway-error.json'
            omitted.unlink()
            with self.assertRaisesRegex(RuntimeError, r'observations for sample\.write\.MCP\.gateway-error\.json'):
                require_enrolled_replay(report, output)
            omitted.write_text('{}')
            report['productionReplay']['result'] = 'pending'
            with self.assertRaisesRegex(RuntimeError, 'did not finish production replay'):
                require_enrolled_replay(report, output)
            report['productionReplay']['result'] = 'passed'
            digest.write_text('sha512-wrong  sample.nupkg\n')
            with self.assertRaisesRegex(RuntimeError, 'did not seal its package checks'):
                require_enrolled_replay(report, output)


class SdkResponseBatchingTests(unittest.TestCase):
    def test_sdk_response_cases_executes_all_41_query_steps_once_across_five_batches(self):
        repo = Path(__file__).resolve().parents[3]
        original_query = json.loads((repo / 'tools/conformance-vectors/v1/sample-query.json').read_text())
        launched = []
        lock = threading.Lock()

        def fake_run(command, cwd, env, expected=0):
            vectors = [Path(arg) for arg in command if str(arg).endswith('.vector.json')]
            with lock:
                launched.append((list(map(str, command)), vectors))
            batch_name = vectors[0].parent.name
            return subprocess.CompletedProcess(command, 0, f'{batch_name}:ok\n', '')

        class StubGateway:
            def __init__(self, steps, catalog_bytes=None):
                self.url = 'http://127.0.0.1:19999/'
                self.consumed = False

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def assert_consumed(self, _):
                self.consumed = True

        def fake_run_step(_head, _step, _url, label):
            message = 'The CLI action failed.' if label == 'CLI' else 'MCP tool invocation failed.'
            return {'error': {'code': 'internal_error', 'message': message}}, {}

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            host = root / 'Host.dll'
            artifact = root / 'Sample.Contracts.1.0.0.nupkg'
            with patch('run_packaged_process_fixture.run', side_effect=fake_run), \
                    patch('run_loopback._routing_catalog_bytes', return_value=None), \
                    patch('run_loopback.ReplayGateway', StubGateway), \
                    patch('run_loopback._run_step', side_effect=fake_run_step), \
                    redirect_stdout(io.StringIO()):
                sdk_response_cases(repo, root, host, artifact, {})

            self.assertEqual(5, len(launched))
            batches_by_index = {}
            for command, vectors in launched:
                self.assertEqual(str(repo / 'tools/conformance-vectors/v1/run_loopback.py'), command[1])
                batch_dir = vectors[0].parent
                self.assertTrue(all(path.parent == batch_dir for path in vectors))
                batch_index = int(batch_dir.name.removeprefix('batch-'))
                self.assertNotIn(batch_index, batches_by_index)
                batches_by_index[batch_index] = vectors

            self.assertEqual([0, 1, 2, 3, 4], sorted(batches_by_index))
            batch_sizes = []
            executed_steps = []
            for batch_index in range(5):
                vectors = batches_by_index[batch_index]
                expected_names = (
                    ['sample.create-item.vector.json', 'sample.rename-item.vector.json', 'sample.get-item.vector.json']
                    if batch_index == 0
                    else ['sample.create-item.vector.json', 'sample.get-item.vector.json']
                )
                self.assertEqual(expected_names, [path.name for path in vectors])
                query_doc = json.loads((vectors[0].parent / 'sample.get-item.vector.json').read_text())
                self.assertEqual([], query_doc['postconditions'])
                steps = query_doc['prerequisites'] + [query_doc['invocation']]
                batch_sizes.append(len(steps))
                executed_steps.extend(steps)
                if batch_index == 4:
                    self.assertEqual([], query_doc['prerequisites'])
                    self.assertEqual(original_query['invocation'], query_doc['invocation'])

            self.assertEqual([10, 10, 10, 10, 1], batch_sizes)
            self.assertEqual(41, len(executed_steps))
            self.assertEqual(41, len({json.dumps(step, sort_keys=True) for step in executed_steps}))
            opaque = {'MixedCase': [True, 1], 'payload': {'SUCCESS': 'true'}}
            correlation = '01J9MZHXT3RKM0VWXRXGSJDATK'
            base = {'correlationId': correlation, 'payload': opaque}
            nested = 0
            for _ in range(63):
                nested = {'nested': nested}
            expected_responses = [
                (200, base),
                (200, {'CORRELATIONID': correlation, 'PAYLOAD': opaque, 'SUCCESS': True,
                       'METADATA': {'PAGING': {'PAGESIZE': 7, 'OFFSET': None, 'unknown': 7}}}),
                (202, dict(base, metadata={'paging': {'offset': None}})),
                (202, dict(base, metadata={'paging': {'pageSize': '-1'}})),
                (200, dict(base, metadata={'paging': {'pageSize': '7', 'offset': '2',
                      'totalCount': '3', 'hasMore': False, 'nextCursor': None, 'unknown': True}})),
                (200, dict(base, metadata={'paging': {'pageSize': '+007', 'offset': '+2', 'totalCount': '+3'}})),
                (200, dict(base, metadata={'paging': {'pageSize': '0' * 5000 + '7'}})),
                (200, dict(base, payload=None)),
                (200, dict(base, **{'ſuccess': False})),
                (200, dict(base, success=False, Success=True)),
                (200, dict(base, ignored=nested)),
                (200, dict(base, metadata={'paging': []})),
                (200, dict(base, success='true')),
                (200, dict(base, ignored={'nested': nested})),
                (200, dict(base, success='true', Success=True)),
                (200, dict(base, correlationId=False, CorrelationId=correlation)),
                (200, dict(base, metadata={'servedAt': 'bad', 'ServedAt': '2026-10-22T12:34:56Z'})),
                (200, dict(base, metadata={'paging': {'pageSize': 'bad', 'PageSize': 7}})),
                *[
                    (200, dict(base, metadata={'servedAt': timestamp}))
                    for timestamp in [
                        '2026-10-22', '2026-10-22T12:34', '2026-10-22T12:34Z',
                        '2026-10-22T12:34:56Z', '2026-10-22T12:34:56.1234567890123456+02:00',
                        '2026-10-22T12:34:56.Z', '2026-10-22T12:34:56.+02:00',
                        '2026-10-22T12:34:56', '2026-10-22T12:34:56+14:00',
                        '2026-W43-4T12:34:56Z', '2026-10-22 12:34:56Z', '2026-10-22T12:34:56,5Z',
                        '2026-10-22t12:34:56z', '2026-10-22T12:34:56.12345678901234567Z',
                        '2026-10-22T12:34:56+14:01', '2026-10-22T12:34:56+00:60',
                    ]
                ],
                (304, {}),
                (200, dict(base, success=False, errorMessage='scripted semantic failure')),
                (409, {'status': 422, 'detail': 'status override'}),
                (503, {'status': '422', 'detail': 'bad status'}),
                (503, {'status': None, 'detail': 'bad status'}),
                (503, {'status': True, 'detail': 'bad status'}),
                (original_query['invocation']['scriptedResponse']['statusCode'],
                 original_query['invocation']['scriptedResponse']['body']),
            ]
            self.assertEqual(
                expected_responses,
                [(step['scriptedResponse']['statusCode'], step['scriptedResponse']['body']) for step in executed_steps],
            )
            self.assertEqual(
                'batch-0:ok\nbatch-1:ok\nbatch-2:ok\nbatch-3:ok\nbatch-4:ok\n',
                (root / 'sdk-response-cases/replay.stdout.txt').read_text(),
            )
            self.assertTrue((root / 'sdk-response-cases/missing-payload-head-outcomes.json').is_file())


if __name__ == '__main__':
    unittest.main()
