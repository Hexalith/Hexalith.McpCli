"""Exercise the controller's real child CLI parsers, package custody and OS/discovery contracts."""
import contextlib
import errno
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_redaction import ShortEvidenceCredentialError, is_credential_variable
import product_ci
import product_packages
import test_product_packages as fixtures

SHA = fixtures.SHA


class ProductControllerTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if not is_credential_variable(k)}, clear=True)
        )
        self.fixture = fixtures.ProductPackageTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.product = self.root / 'mcpcli-product'
        self.staged = self.product / 'staged'
        path = self.fixture.staged(); self.fixture.paired_tool()
        shutil.copytree(path.parent, self.staged / 'packages')
        self.tool_intermediate = self.fixture.root / 'src/Hexalith.McpCli/obj/Release/net11.0/Hexalith.McpCli.dll'
        self.tool_intermediate.parent.mkdir(parents=True, exist_ok=True)
        self.tool_intermediate.write_bytes(b'prebuilt tool')
        self.prepared = self.staged / 'prepared.json'
        product_packages.write_new(self.prepared, {'schema': 'mcpcli-product-packages/v1', 'source_sha': SHA,
            'version': '1.0.0', 'packages': product_packages.packages(self.staged / 'packages', '1.0.0')})
        for setting in (patch.object(product_ci, 'ROOT', self.fixture.root),
                        patch.object(product_ci, 'staging_root', return_value=self.product),
                        patch.object(product_ci, 'source_sha', return_value=SHA),
                        patch.object(product_ci, 'source_changes', return_value='')):
            setting.start(); self.addCleanup(setting.stop)
        self.fixture.executable('git', '#!/usr/bin/env python3\nprint(' + repr(SHA) + ')\n')

    def captures(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        for name, data in {'modules.json': b'{"modules":[]}\n', 'operations-sample.json': b'{"operations":[]}\n',
                           'mcp-tools-list.json': b'{"tools":[]}\n'}.items():
            (directory / name).write_bytes(data)
        return directory

    def test_staging_uses_one_no_build_pair_with_private_pack_outputs_and_real_validator(self):
        shutil.rmtree(self.staged)
        commands = []
        pack_workdirs = []
        def execute(command, **kwargs):
            command = list(map(str, command))
            commands.append(command)
            if command[:2] == ['dotnet', 'msbuild']:
                self.assertIs(True, kwargs.get('require_complete_output'))
                return subprocess.CompletedProcess(command, 0, stdout='1.0.0\n', stderr='')
            if command[0] == 'dotnet' and command[1].endswith('.dll'):
                self.assertIs(True, kwargs.get('require_complete_output'))
                return subprocess.CompletedProcess(command, 0, stdout='1.0.0+' + SHA + '\n', stderr='')
            if command[:2] == ['dotnet', 'pack']:
                package_id = Path(command[2]).stem
                nuspec = [Path(arg.removeprefix('-p:NuspecOutputPath=')) for arg in command
                          if arg.startswith('-p:NuspecOutputPath=')]
                self.assertEqual(1, len(nuspec))
                scratch = nuspec[0].parent
                self.assertEqual(scratch / 'nuspec', nuspec[0])
                self.assertEqual(self.product, scratch.parent)
                self.assertNotEqual(self.staged, scratch)
                self.assertTrue(scratch.is_dir())
                pack_workdirs.append(scratch)
                if package_id == 'Hexalith.McpCli':
                    self.assertIn('-p:IntermediateOutputPath=' + str(scratch / 'tool-intermediates') + os.sep, command)
                    self.assertIn('-p:PublishDir=' + str(scratch / 'tool-publish') + os.sep, command)
                    scratch_image = scratch / 'tool-intermediates' / self.tool_intermediate.name
                    self.assertEqual(self.tool_intermediate.read_bytes(), scratch_image.read_bytes())
                    scratch_image.write_bytes(b'writable private intermediate')
                shutil.copyfile(self.fixture.root / 'nupkgs/bootstrap' / (package_id + '.1.0.0.nupkg'),
                                Path(command[command.index('--output') + 1]) / (package_id + '.1.0.0.nupkg'))
                return subprocess.CompletedProcess(command, 0)
            result = subprocess.run(list(map(str, command)), cwd=self.fixture.root, env=self.fixture.env, capture_output=True, text=True, timeout=15)
            self.assertEqual(0, result.returncode, result.stderr)
            return result
        with patch.object(product_ci, 'execute', side_effect=execute): product_ci.stage_packages()
        packed = [command for command in commands if command[:2] == ['dotnet', 'pack']]
        self.assertEqual(2, len(packed))
        self.assertTrue(all('--no-build' in command and '--no-restore' in command for command in packed))
        self.assertEqual(2, len(pack_workdirs))
        self.assertEqual(pack_workdirs[0], pack_workdirs[1])
        self.assertFalse(pack_workdirs[0].exists())
        self.assertEqual({'packages', 'prepared.json'}, {path.name for path in self.staged.iterdir()})
        self.assertEqual(b'prebuilt tool', self.tool_intermediate.read_bytes())
        receipt = product_packages.check_prepared(self.staged / 'packages', self.prepared)
        self.assertEqual(SHA, receipt['source_sha'])
        self.assertEqual('1.0.0+' + SHA, receipt['tool_version'])
        self.fixture.assert_no_push()

    def test_real_staging_refuses_oversized_version_output_before_pack_or_receipt(self):
        shutil.rmtree(self.staged)
        self.fixture.executable('dotnet', '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with (Path(os.environ['RELEASE_TEST_ROOT']) / 'dotnet.log').open('a') as log:
    log.write(json.dumps(args) + '\\n')
if args[0] == 'msbuild':
    print('1.0.0')
elif args[-1] == '--version':
    sys.stdout.write('x' * 129)
else:
    sys.exit(7)
''')
        with patch.dict(os.environ, {'PATH': str(self.fixture.bin) + os.pathsep + os.environ['PATH'],
                                     'RELEASE_TEST_ROOT': str(self.fixture.root)}), \
                patch('product_process.OUTPUT_LIMIT', 128), \
                self.assertRaisesRegex(ValueError, 'required by a caller exceeded the evidence capture limit: stdout'):
            product_ci.stage_packages()
        calls = self.fixture.calls()
        self.assertEqual(2, len(calls))
        self.assertEqual('msbuild', calls[0][0])
        self.assertEqual('--version', calls[1][-1])
        self.assertFalse(self.prepared.exists())
        self.assertEqual([], list((self.staged / 'packages').iterdir()))
        receipts = [json.loads(path.read_bytes()) for path in (self.product / 'diagnostics').glob('*.command.json')]
        oversized, = [receipt for receipt in receipts if receipt['command'][-1] == '--version']
        self.assertEqual({'stdout': 129}, oversized['omittedOutputBytes'])

    def test_source_or_package_drift_refuses_before_children(self):
        for defect in ('head', 'tracked', 'untracked', 'package'):
            with self.subTest(defect=defect):
                original = (self.staged / 'packages' / fixtures.PACKAGE).read_bytes()
                if defect == 'package': (self.staged / 'packages' / fixtures.PACKAGE).write_bytes(original + b'changed')
                head = 'b' * 40 if defect == 'head' else SHA
                changes = ' M source.cs' if defect == 'tracked' else '?? source.cs' if defect == 'untracked' else ''
                try:
                    with patch.object(product_ci, 'source_sha', return_value=head), \
                            patch.object(product_ci, 'source_changes', return_value=changes), \
                            patch.object(product_ci, 'execute') as execute:
                        with self.assertRaises(ValueError): product_ci.package_checks()
                        execute.assert_not_called()
                finally: (self.staged / 'packages' / fixtures.PACKAGE).write_bytes(original)

    def test_platform_identity_mismatch_refuses_before_package_or_test_effects(self):
        for actual, expected in (('Windows', 'Darwin'), ('Darwin', 'Windows'), ('Linux', 'Windows'), ('Linux', None)):
            with self.subTest(actual=actual, expected=expected), patch.object(product_ci.platform, 'system', return_value=actual), \
                    patch.object(product_ci, 'execute') as execute:
                with self.assertRaisesRegex(ValueError, 'registered actual OS'):
                    product_ci.package_checks(platform_checks=True, expected_os=expected)
                execute.assert_not_called()

    def test_product_entry_refuses_short_credentials_before_creating_evidence(self):
        runner_temp = self.root / 'uncreated-runner-temp'
        credential = 'abc1234'
        environment = {'PATH': os.environ.get('PATH', ''), 'MCPCLI_LIVE_TOKEN': credential,
                       'RUNNER_TEMP': str(runner_temp)}
        result = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'product_ci.py'), 'linux'],
                                env=environment, capture_output=True, text=True, timeout=15)
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertEqual('', result.stdout)
        self.assertIn('Structured evidence requires known environment credentials', result.stderr)
        self.assertNotIn(credential, result.stderr)
        self.assertFalse(runner_temp.exists())

    def test_windows_platform_entry_removes_only_the_hosted_postgres_default(self):
        environment = {'RUNNER_ENVIRONMENT': 'github-hosted', 'PGUSER': 'postgres', 'PGPASSWORD': 'root'}
        for actual_os, overrides, succeeds in (
                ('Windows', {}, True),
                ('Darwin', {}, False),
                ('Windows', {'RUNNER_ENVIRONMENT': 'self-hosted'}, False),
                ('Windows', {'PGUSER': 'custom'}, False),
                ('Windows', {'PGPASSWORD': 'custom'}, False),
                ('Windows', {'MCPCLI_LIVE_TOKEN': 'secret'}, False)):
            with self.subTest(actual_os=actual_os, overrides=overrides), \
                    patch.dict(os.environ, environment | overrides, clear=True), \
                    patch.object(sys, 'argv', ['product_ci.py', 'platform', '--expected-os', 'Windows']), \
                    patch.object(product_ci.platform, 'system', return_value=actual_os), \
                    patch.object(product_ci.signal, 'signal'), \
                    patch.object(product_ci, 'package_checks') as checks, \
                    contextlib.redirect_stdout(io.StringIO()) as stdout, \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(0 if succeeds else 1, product_ci.main())
                self.assertEqual('', stdout.getvalue())
                if succeeds:
                    checks.assert_called_once_with(platform_checks=True, expected_os='Windows')
                    self.assertNotIn('PGPASSWORD', os.environ)
                    self.assertEqual('', stderr.getvalue())
                else:
                    checks.assert_not_called()
                    self.assertEqual(
                        'Structured evidence requires known environment credentials of at least eight characters.\n',
                        stderr.getvalue())

    def test_linux_discovery_keeps_preparation_immutable_and_binds_its_exact_hash(self):
        original = self.prepared.read_bytes()
        original_hash = product_packages.digest(self.prepared)
        source = self.captures(self.root / 'linux')
        product_ci.bind_linux_discovery(self.prepared, source)
        self.assertEqual(original, self.prepared.read_bytes())
        manifest = json.loads((self.staged / 'linux-discovery.json').read_text())
        self.assertEqual(original_hash, manifest['preparation_sha256'])
        with self.assertRaises(FileExistsError): product_ci.bind_linux_discovery(self.prepared, source)
        platform = self.captures(self.root / 'platform')
        self.prepared.write_bytes(original + b' ')
        with self.assertRaisesRegex(ValueError, 'preparation binding'):
            product_ci.compare_linux_discovery(self.prepared, platform)
        self.assertEqual(original + b' ', self.prepared.read_bytes())

    def test_raw_discovery_requires_complete_identical_filenames_and_bytes(self):
        source = self.captures(self.root / 'linux')
        product_ci.bind_linux_discovery(self.prepared, source)
        platform = self.captures(self.root / 'platform')
        product_ci.compare_linux_discovery(self.prepared, platform)
        for defect in ('missing', 'extra', 'raw-byte-drift', 'reference-drift'):
            with self.subTest(defect=defect):
                changed = (self.staged / 'discovery/modules.json') if defect == 'reference-drift' else platform / 'modules.json'
                original = changed.read_bytes()
                if defect == 'missing': changed.unlink()
                elif defect == 'extra': (platform / 'extra.json').write_bytes(b'{}')
                else: changed.write_bytes(original + b' ')
                try:
                    with self.assertRaises(ValueError): product_ci.compare_linux_discovery(self.prepared, platform)
                finally:
                    changed.write_bytes(original); (platform / 'extra.json').unlink(missing_ok=True)

    def test_linux_discovery_uses_the_receipt_snapshot_already_validated(self):
        original_hash = product_packages.digest(self.prepared)
        captures = self.captures(self.root / 'captures')

        def capture_digest(path):
            self.assertNotEqual(self.prepared, path, 'Never hash the preparation receipt with an unbounded reopen.')
            return product_packages.digest(path)

        with patch.object(product_ci, 'digest', side_effect=capture_digest):
            product_ci.bind_linux_discovery(self.prepared, captures)
            manifest = json.loads((self.staged / 'linux-discovery.json').read_text())
            self.assertEqual(original_hash, manifest['preparation_sha256'])
            product_ci.compare_linux_discovery(self.prepared, captures)

    def test_linux_discovery_refuses_drift_after_capture_io(self):
        original = self.prepared.read_bytes()
        manifest_path = self.staged / 'linux-discovery.json'
        captures = self.captures(self.root / 'captures')
        product_ci.bind_linux_discovery(self.prepared, captures)
        read_captures = product_ci.discovery_bytes

        def mutate_after_platform_capture_read(path):
            snapshots = read_captures(path)
            if path == captures:
                self.prepared.write_bytes(original + b' ')
            return snapshots

        with patch.object(product_ci, 'discovery_bytes', side_effect=mutate_after_platform_capture_read):
            with self.assertRaisesRegex(ValueError, 'The immutable preparation receipt changed'):
                product_ci.compare_linux_discovery(self.prepared, captures)
        self.prepared.write_bytes(original)
        manifest_path.unlink()
        shutil.rmtree(self.staged / 'discovery')

        def mutate_after_hashing_capture(path):
            capture_hash = product_packages.digest(path)
            self.prepared.write_bytes(original + b' ')
            return capture_hash

        with patch.object(product_ci, 'digest', side_effect=mutate_after_hashing_capture):
            with self.assertRaisesRegex(ValueError, 'The immutable preparation receipt changed'):
                product_ci.bind_linux_discovery(self.prepared, captures)
        self.assertFalse(manifest_path.exists())

    def test_controller_passes_validated_preparation_digest_to_both_children(self):
        preparation_hash = product_packages.digest(self.prepared)
        self.captures(self.root / 'linux-captures')
        product_ci.bind_linux_discovery(self.prepared, self.root / 'linux-captures')
        reached = []

        def execute(command, **_kwargs):
            script = Path(command[1]).name
            if script not in ('smoke-paired-tool.py', 'run-paired-platform-tests.py'):
                return
            reached.append(script)
            self.assertEqual(preparation_hash, command[command.index('--preparation-sha256') + 1])
            if script == 'smoke-paired-tool.py':
                self.captures(Path(command[command.index('--output') + 1]) / 'discovery')
            else:
                self.prepared.write_bytes(self.prepared.read_bytes() + b' ')
                result = subprocess.run(list(map(str, command)), cwd=self.fixture.root, env=self.fixture.env,
                                        capture_output=True, text=True, timeout=15)
                self.assertEqual(1, result.returncode)
                self.assertEqual('', result.stdout)
                self.assertEqual('Platform validation failed: The immutable preparation receipt changed.\n', result.stderr)
                self.assertFalse(Path(command[command.index('--output') + 1]).exists())
                raise subprocess.CalledProcessError(result.returncode, command, output=result.stdout, stderr=result.stderr)

        with patch.object(product_ci.platform, 'system', return_value='Windows'), \
                patch.object(product_ci, 'execute', side_effect=execute):
            with self.assertRaises(subprocess.CalledProcessError):
                product_ci.package_checks(platform_checks=True, expected_os='Windows')
        self.assertEqual(['smoke-paired-tool.py', 'run-paired-platform-tests.py'], reached)

    def test_controller_refuses_missing_preparation_after_the_last_child_succeeds(self):
        finished_children = []
        require_source = product_ci.require_source

        def execute(command, **_kwargs):
            script = Path(command[1]).name
            finished_children.append(script)
            if script == 'smoke-paired-tool.py':
                self.captures(Path(command[command.index('--output') + 1]) / 'discovery')
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')

        def require_source_then_remove_receipt(receipt):
            require_source(receipt)
            if finished_children and finished_children[-1] == 'smoke_bootstrap_consumer.py':
                self.prepared.unlink()

        with patch.object(product_ci, 'execute', side_effect=execute), \
                patch.object(product_ci, 'require_source', side_effect=require_source_then_remove_receipt):
            with self.assertRaisesRegex(ValueError, 'The immutable preparation receipt changed'):
                product_ci.package_checks()
        self.assertEqual(['validate-release-packages.py', 'smoke-paired-tool.py', 'smoke_bootstrap_consumer.py'], finished_children)
        self.assertFalse(self.prepared.exists())

    def test_controller_refuses_mutated_package_bytes_after_consumer_succeeds(self):
        finished_children = []
        original_receipt = self.prepared.read_bytes()
        staged_package = self.staged / 'packages' / fixtures.PACKAGE

        def execute(command, **_kwargs):
            script = Path(command[1]).name
            finished_children.append(script)
            if script == 'smoke-paired-tool.py':
                self.captures(Path(command[command.index('--output') + 1]) / 'discovery')
            elif script == 'smoke_bootstrap_consumer.py':
                staged_package.write_bytes(staged_package.read_bytes() + b'tampered')
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')

        with patch.object(product_ci, 'execute', side_effect=execute):
            with self.assertRaisesRegex(ValueError, '^Preparation receipt does not bind these package bytes and source\\.$'):
                product_ci.package_checks()
        self.assertEqual(['validate-release-packages.py', 'smoke-paired-tool.py', 'smoke_bootstrap_consumer.py'], finished_children)
        self.assertEqual(original_receipt, self.prepared.read_bytes())

    def test_controller_smoke_call_reaches_the_real_cli_parser_and_propagates_failure(self):
        calls = []
        def execute(command, **kwargs):
            calls.append(list(map(str, command)))
            result = subprocess.run(list(map(str, command)), cwd=self.fixture.root, env=self.fixture.env, capture_output=True, text=True, timeout=15)
            if str(command[1]).endswith('smoke-paired-tool.py'):
                self.assertEqual(1, result.returncode, result.stderr)
                self.assertIn('Paired tool smoke failed:', result.stderr)
                self.assertNotIn('unrecognized arguments', result.stderr)
                self.assertNotIn('arguments are required', result.stderr)
                raise subprocess.CalledProcessError(result.returncode, command, output=result.stdout, stderr=result.stderr)
            self.assertEqual(0, result.returncode, result.stderr)
            return result
        with patch.object(product_ci, 'execute', side_effect=execute):
            with self.assertRaises(subprocess.CalledProcessError): product_ci.package_checks()
        self.assertEqual(2, len(calls), 'The controller must stop after the failed actual smoke entry point.')
        self.fixture.assert_no_push()

    def test_controller_platform_runner_call_reaches_real_parser_and_refuses_unsupported_os(self):
        product_ci.bind_linux_discovery(self.prepared, self.captures(self.root / 'linux'))
        reached = []
        def execute(command, **kwargs):
            if str(command[1]).endswith('smoke-paired-tool.py'):
                self.captures(Path(command[command.index('--output') + 1]) / 'discovery')
            if str(command[1]).endswith('run-paired-platform-tests.py'):
                result = subprocess.run(list(map(str, command)), cwd=self.fixture.root, env=self.fixture.env, capture_output=True, text=True, timeout=15)
                reached.append(result)
                self.assertEqual(1, result.returncode)
                self.assertIn('Platform suites require actual Windows or macOS execution', result.stderr)
                self.assertNotIn('arguments are required', result.stderr)
                raise subprocess.CalledProcessError(result.returncode, command, output=result.stdout, stderr=result.stderr)
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')
        with patch.object(product_ci.platform, 'system', return_value='Windows'), patch.object(product_ci, 'execute', side_effect=execute):
            with self.assertRaises(subprocess.CalledProcessError): product_ci.package_checks(platform_checks=True, expected_os='Windows')
        self.assertEqual(1, len(reached))

    def test_linux_entry_point_requires_prepared_python_without_reinstalling_tools(self):
        for phase in ('linux', 'linux-packages', 'linux-census', 'linux-conformance'):
            with self.subTest(phase=phase), \
                    patch.object(sys, 'argv', ['product_ci.py', phase]), \
                    patch.dict(os.environ, {'HEXALITH_CI_PYTHON': str(self.root / 'wrong-python')}), \
                    patch.object(product_ci, 'execute') as execute, contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(1, product_ci.main())
                self.assertIn('shared prepared Python', error.getvalue())
                execute.assert_not_called()

    def test_split_linux_phases_dispatch_and_preserve_combined_linux_order(self):
        for phase, expected in (
                ('linux-packages', ['stage_packages', 'package_checks']),
                ('linux-census', ['init_submodules', 'execute:proprietary-surfaces/v1/check.py']),
                ('linux-conformance', ['catalog_benchmark', 'execute:scripts/tests', 'execute:run-sample-validation.sh',
                                       'execute:run-sample-loopback.sh', 'execute:check_enrolled.py',
                                       'execute:run-vectors.py']),
                ('linux', ['stage_packages', 'package_checks', 'init_submodules',
                           'execute:proprietary-surfaces/v1/check.py', 'catalog_benchmark', 'execute:scripts/tests',
                           'execute:run-sample-validation.sh', 'execute:run-sample-loopback.sh',
                           'execute:check_enrolled.py', 'execute:run-vectors.py'])):
            events = []
            def record_execute(command, **_):
                joined = ' '.join(map(str, command))
                matched = False
                for marker in ('proprietary-surfaces/v1/check.py', 'scripts/tests', 'run-sample-validation.sh',
                               'run-sample-loopback.sh', 'check_enrolled.py', 'tools/live-topology', 'run-vectors.py'):
                    if marker in joined and not (marker == 'tools/live-topology' and 'run-vectors.py' in joined):
                        events.append('execute:' + marker)
                        matched = True
                        break
                if not matched:
                    self.fail(f'Unexpected command executed: {joined}')
                return subprocess.CompletedProcess(command, 0, stdout='', stderr='')
            with self.subTest(phase=phase), \
                    patch.object(sys, 'argv', ['product_ci.py', phase]), \
                    patch.dict(os.environ, {'HEXALITH_CI_PYTHON': sys.executable}), \
                    patch('importlib.metadata.version', return_value='4.26.0'), \
                    patch.object(product_ci.signal, 'signal'), \
                    patch.object(product_ci, 'stage_packages', side_effect=lambda: events.append('stage_packages')), \
                    patch.object(product_ci, 'package_checks', side_effect=lambda: events.append('package_checks')), \
                    patch.object(product_ci, 'initialize_direct_submodules', side_effect=lambda **_: events.append('init_submodules') or []), \
                    patch.object(product_ci, 'execute', side_effect=record_execute), \
                    patch.object(product_ci, 'run_catalog_benchmark', side_effect=lambda source: events.append('catalog_benchmark') if source == SHA else self.fail(source)), \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(0, product_ci.main(), stderr.getvalue())
                self.assertEqual(expected, events)

    def test_catalog_benchmark_requires_a_fresh_strict_acceptance_receipt(self):
        valid = {'result': 'passed', 'fullV1Accepted': True, 'elapsedMilliseconds': 500, 'limitMilliseconds': 500,
                 'processId': 4321, 'assemblies': ['Module.Contracts', 'Sample.Contracts'], 'productionPackages': ['Module.Contracts'],
                 'modules': [{'name': 'module', 'identifierKind': 'String', 'operationCount': 1},
                             {'name': 'sample', 'identifierKind': 'Ulid', 'operationCount': 2}],
                 'failures': [], 'diagnostics': [], 'missingRequiredModules': []}
        rejected = 'did not establish strict v1 acceptance'
        for change, error in (
                ({}, None),
                ({'elapsedMilliseconds': 319.25}, None),
                ({'result': 'verified', 'fullV1Accepted': False}, rejected),
                ({'fullV1Accepted': 1}, rejected),
                ({'elapsedMilliseconds': 500.001}, rejected),
                ({'elapsedMilliseconds': -1}, rejected),
                ({'elapsedMilliseconds': float('nan')}, rejected),
                ({'elapsedMilliseconds': True}, rejected),
                ({'elapsedMilliseconds': '100'}, rejected),
                ({'limitMilliseconds': 501}, rejected),
                ({'processId': 0}, rejected),
                ({'failures': ['failure']}, rejected),
                ({'diagnostics': ['diagnostic']}, rejected),
                ({'missingRequiredModules': ['tenant']}, rejected),
                ({'modules': []}, rejected),
                ({'assemblies': ['private-token-alpha', 'Sample.Contracts']}, 'without changing its acceptance evidence'),
                (None, 'did not produce its acceptance receipt')):
            def execute(command, *, timeout, environment):
                self.assertEqual('dotnet', command[0])
                self.assertEqual(('net11.0', 'Hexalith.McpCli.Core.Tests.dll'), Path(command[1]).parts[-2:])
                self.assertEqual(['-method',
                                  'Hexalith.McpCli.Core.Tests.CatalogPerformanceTests.ColdConstructionProducesValidCatalogAndEnforcesSelectedBudget',
                                  '-failSkips'], command[2:])
                self.assertEqual(120, timeout)
                self.assertEqual('true', environment['MCPCLI_BENCHMARK_REQUIRE_V1'])
                self.assertNotIn('MCPCLI_BENCHMARK_PROBE', environment)
                path = Path(environment['MCPCLI_BENCHMARK_OUTPUT'])
                self.assertEqual(self.root, path.parent.parent)
                self.assertFalse(path.is_relative_to(self.root / 'diagnostics'))
                self.assertFalse(path.exists())
                if change is not None:
                    path.write_text(json.dumps({**valid, **change, 'unexpected': 'private raw field'}))

            before = set((self.root / 'diagnostics').glob('catalog-*/catalog-benchmark.json'))
            with self.subTest(change=change), \
                    patch.dict(os.environ, {'MCPCLI_BENCHMARK_PROBE': '1', 'EVENTSTORE_TOKEN': 'private-token-alpha'}), \
                    patch.object(product_ci, 'staging_root', return_value=self.root), \
                    patch.object(product_ci, 'execute', side_effect=execute):
                if error is None:
                    product_ci.run_catalog_benchmark(SHA)
                    created = set((self.root / 'diagnostics').glob('catalog-*/catalog-benchmark.json')) - before
                    self.assertEqual(1, len(created))
                    published = json.loads(created.pop().read_text())
                    self.assertEqual(SHA, published['source_sha'])
                    self.assertIn('runner', published)
                    self.assertNotIn('unexpected', published)
                    self.assertEqual(change.get('elapsedMilliseconds', 500), published['elapsedMilliseconds'])
                    self.assertTrue(published['fullV1Accepted'])
                else:
                    with self.assertRaisesRegex(ValueError, error):
                        product_ci.run_catalog_benchmark(SHA)
                    self.assertEqual(before, set((self.root / 'diagnostics').glob('catalog-*/catalog-benchmark.json')))
                self.assertEqual([], list(self.root.glob('catalog-*')))

    def test_failing_catalog_benchmark_does_not_publish_its_raw_receipt(self):
        def execute(command, *, environment, **_):
            path = Path(environment['MCPCLI_BENCHMARK_OUTPUT'])
            path.write_text('{"error":"private test output"}')
            raise subprocess.CalledProcessError(1, command)

        with patch.object(product_ci, 'staging_root', return_value=self.root), \
                patch.object(product_ci, 'execute', side_effect=execute):
            with self.assertRaises(subprocess.CalledProcessError):
                product_ci.run_catalog_benchmark(SHA)
        self.assertEqual([], list(self.root.rglob('catalog-benchmark.json')))

    def test_linux_conformance_stops_when_the_strict_catalog_benchmark_fails(self):
        failure = subprocess.CalledProcessError(1, ['dotnet'])
        with patch.object(product_ci, 'require_source'), \
                patch.object(product_ci, 'source_sha', return_value=SHA), \
                patch.object(product_ci, 'run_catalog_benchmark', side_effect=failure), \
                patch.object(product_ci, 'execute') as execute:
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                product_ci.linux_conformance()
            self.assertIs(failure, raised.exception)
            execute.assert_not_called()

    def test_linux_census_initializes_only_missing_direct_roots_non_recursively_and_propagates_failure(self):
        sha_a, sha_b, sha_c = 'a' * 40, 'b' * 40, 'c' * 40
        gitmodules = (
            '[submodule "references/A"]\n\tpath = references/A\n\turl = https://example.invalid/A.git\n'
            '[submodule "references/B"]\n\tpath = references/B\n\turl = https://example.invalid/B.git\n'
            '[submodule "references/C"]\n\tpath = references/C\n\turl = https://example.invalid/C.git\n'
        )
        ls_tree = (
            f'160000 commit {sha_a}\treferences/A\n'
            f'160000 commit {sha_b}\treferences/B\n'
            f'160000 commit {sha_c}\treferences/C\n'
        )
        initialized = {('references/A', sha_a)}
        calls = []

        def fake_git(*args, cwd=None):
            if args == ('show', 'HEAD:.gitmodules'):
                return gitmodules
            if args == ('-c', 'core.quotePath=false', 'ls-tree', '-r', '--full-tree', 'HEAD'):
                return ls_tree
            raise AssertionError(f'Unexpected git call: {args}')

        def fake_execute(command, **kwargs):
            args = list(map(str, command))
            calls.append((args, kwargs))
            if args[:6] == ['git', '--literal-pathspecs', '-c', 'protocol.file.allow=never', '-c', 'submodule.recurse=false']:
                self.assertNotIn('--recursive', args)
                self.assertIn('--init', args)
                self.assertIn('--checkout', args)
                self.assertEqual(480, kwargs.get('timeout'))
                self.assertEqual(self.fixture.root, kwargs.get('cwd'))
                self.assertEqual('0', kwargs['environment']['GIT_TERMINAL_PROMPT'])
                sep = args.index('--')
                for path in args[sep + 1:]:
                    initialized.add((path, {'references/A': sha_a, 'references/B': sha_b, 'references/C': sha_c}[path]))
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')

        with patch.object(product_ci, 'git', side_effect=fake_git), \
                patch.object(product_ci, 'submodule_initialized', side_effect=lambda p, s, cwd=None: (p, s) in initialized), \
                patch.object(product_ci, 'execute', side_effect=fake_execute):
            product_ci.linux_census()

        self.assertEqual(2, len(calls))
        self.assertEqual(['git', '--literal-pathspecs', '-c', 'protocol.file.allow=never', '-c', 'submodule.recurse=false',
                          'submodule', 'update', '--init', '--checkout', '--', 'references/B', 'references/C'], calls[0][0])
        self.assertTrue(calls[1][0][1].endswith('tools/proprietary-surfaces/v1/check.py'))
        self.assertEqual(['--output', str(self.product / 'diagnostics' / 'census.json')], calls[1][0][2:])
        self.assertEqual(300, calls[1][1].get('timeout'))
        self.assertFalse(any('test_census.py' in ' '.join(cmd) for cmd, _ in calls))

        # Skip git submodule init entirely when every direct root already has its pinned commit.
        skip_calls = []
        with patch.object(product_ci, 'git', side_effect=fake_git), \
                patch.object(product_ci, 'submodule_initialized', return_value=True), \
                patch.object(product_ci, 'execute', side_effect=lambda cmd, **kw: skip_calls.append(list(map(str, cmd))) or subprocess.CompletedProcess(cmd, 0)):
            product_ci.linux_census()
        self.assertEqual(1, len(skip_calls))
        self.assertTrue(skip_calls[0][1].endswith('tools/proprietary-surfaces/v1/check.py'))

        # Custom cwd propagates to both direct_submodule_paths and execute().
        custom_cwd = self.root / 'custom-workspace'
        custom_cwd.mkdir()
        git_cwds, exec_cwds = [], []
        custom_init = set()
        def custom_git(*args, cwd=None):
            git_cwds.append(cwd)
            return fake_git(*args, cwd=cwd)
        def custom_exec(command, **kwargs):
            exec_cwds.append(kwargs.get('cwd'))
            custom_init.update({('references/A', sha_a), ('references/B', sha_b), ('references/C', sha_c)})
            return subprocess.CompletedProcess(command, 0)
        with patch.object(product_ci, 'git', side_effect=custom_git), \
                patch.object(product_ci, 'submodule_initialized', side_effect=lambda p, s, cwd=None: (p, s) in custom_init), \
                patch.object(product_ci, 'execute', side_effect=custom_exec):
            product_ci.initialize_direct_submodules(cwd=custom_cwd)
        self.assertTrue(git_cwds and all(c == custom_cwd for c in git_cwds))
        self.assertEqual([custom_cwd], exec_cwds)

        # Still-uninitialized root after init fails closed before invoking check.py.
        with patch.object(product_ci, 'git', side_effect=fake_git), \
                patch.object(product_ci, 'submodule_initialized', return_value=False), \
                patch.object(product_ci, 'execute') as exec_mock:
            with self.assertRaisesRegex(ValueError, 'remain uninitialized'):
                product_ci.linux_census()
            self.assertEqual(1, exec_mock.call_count)

        # Census failure propagates non-zero.
        def failing_census(command, **_):
            if str(command[1]).endswith('check.py'):
                raise subprocess.CalledProcessError(1, command, stderr='error: unapproved-root')
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')

        with patch.object(product_ci, 'git', side_effect=fake_git), \
                patch.object(product_ci, 'submodule_initialized', return_value=True), \
                patch.object(product_ci, 'execute', side_effect=failing_census):
            with self.assertRaises(subprocess.CalledProcessError):
                product_ci.linux_census()

    def test_linux_census_refuses_dirty_before_and_drifted_after(self):
        with patch.object(product_ci, 'source_changes', return_value=' M dirty.py'), \
                patch.object(product_ci, 'initialize_direct_submodules') as init_mock, \
                patch.object(product_ci, 'execute') as exec_mock:
            with self.assertRaisesRegex(ValueError, 'exact clean checkout SHA'):
                product_ci.linux_census()
            init_mock.assert_not_called()
            exec_mock.assert_not_called()
        with patch.object(product_ci, 'source_changes', side_effect=['', '?? drifted.txt']), \
                patch.object(product_ci, 'initialize_direct_submodules', return_value=[]), \
                patch.object(product_ci, 'execute', return_value=subprocess.CompletedProcess([], 0)) as exec_mock:
            with self.assertRaisesRegex(ValueError, 'exact clean checkout SHA'):
                product_ci.linux_census()
            self.assertEqual(1, exec_mock.call_count)

    def test_direct_submodule_paths_rejects_malformed_unsafe_and_mismatched_gitlinks(self):
        sha_a = 'a' * 40
        valid_tree = f'160000 commit {sha_a}\treferences/A\n'
        for label, gitmodules, ls_tree in (
                ('empty', '', ''),
                ('escape-path', '[submodule "bad"]\n\tpath = ../escape\n\turl = https://example.invalid/x.git\n', valid_tree),
                ('control-char-path', '[submodule "bad"]\n\tpath = references/A\x07\n\turl = https://example.invalid/a.git\n', valid_tree),
                ('missing-url', '[submodule "a"]\n\tpath = references/A\n', valid_tree),
                ('control-char-url', '[submodule "a"]\n\tpath = references/A\n\turl = https://example.invalid/\x1ba.git\n', valid_tree),
                ('duplicate', '[submodule "d1"]\n\tpath = references/A\n\turl = https://example.invalid/a.git\n[submodule "d2"]\n\tpath = references/A\n\turl = https://example.invalid/a.git\n', valid_tree),
                ('overlapping', '[submodule "d1"]\n\tpath = references/A\n\turl = https://example.invalid/a.git\n[submodule "d2"]\n\tpath = references/A/B\n\turl = https://example.invalid/b.git\n',
                 f'160000 commit {sha_a}\treferences/A\n160000 commit {sha_a}\treferences/A/B\n'),
                ('invalid-section', '[other]\n\tpath = references/A\n\turl = https://example.invalid/a.git\n', valid_tree),
                ('non-gitlink', '[submodule "a"]\n\tpath = references/A\n\turl = https://example.invalid/a.git\n', f'100644 blob {sha_a}\treferences/A\n'),
                ('undeclared-gitlink', '[submodule "a"]\n\tpath = references/A\n\turl = https://example.invalid/a.git\n',
                 f'160000 commit {sha_a}\treferences/A\n160000 commit {sha_a}\treferences/Extra\n')):
            def fake_git(*args, cwd=None, gm=gitmodules, lt=ls_tree):
                return gm if args == ('show', 'HEAD:.gitmodules') else lt
            with self.subTest(case=label), patch.object(product_ci, 'git', side_effect=fake_git):
                with self.assertRaises(ValueError):
                    product_ci.direct_submodule_paths(cwd=self.root)

    def test_real_submodule_initialized_checks_symlinks_git_dir_and_pinned_commit(self):
        workspace = self.root / 'real-git-ws'
        workspace.mkdir()
        def run_git(repo, *args):
            res = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=Test', '-c', 'user.email=t@example.invalid',
                                  '-C', str(repo), *args], capture_output=True, text=True, check=True)
            return res.stdout.strip()
        run_git(workspace, 'init', '-q')
        # 1. Valid initialized submodule with pinned commit.
        sub = workspace / 'references/valid'
        sub.mkdir(parents=True)
        run_git(sub, 'init', '-q')
        (sub / 'file.txt').write_text('ok\n')
        run_git(sub, 'add', 'file.txt')
        run_git(sub, 'commit', '-q', '-m', 'init')
        pinned_sha = run_git(sub, 'rev-parse', 'HEAD')
        self.assertTrue(product_ci.submodule_initialized('references/valid', pinned_sha, cwd=workspace))
        # 2. Missing pinned commit in submodule object store returns False (forces re-init).
        self.assertFalse(product_ci.submodule_initialized('references/valid', '0' * 40, cwd=workspace))
        # 3. Empty mountpoint returns False.
        (workspace / 'references/empty').mkdir()
        self.assertFalse(product_ci.submodule_initialized('references/empty', pinned_sha, cwd=workspace))
        # 4. Broken .git returns False.
        broken = workspace / 'references/broken'
        broken.mkdir()
        (broken / '.git').write_text('gitdir: /nonexistent/path\n')
        self.assertFalse(product_ci.submodule_initialized('references/broken', pinned_sha, cwd=workspace))
        # 5. Leaf symlink returns False.
        (workspace / 'references/leaf-link').symlink_to(sub)
        self.assertFalse(product_ci.submodule_initialized('references/leaf-link', pinned_sha, cwd=workspace))
        # 6. Intermediate symlink returns False.
        (workspace / 'linked-refs').symlink_to(workspace / 'references')
        self.assertFalse(product_ci.submodule_initialized('linked-refs/valid', pinned_sha, cwd=workspace))

    def test_linux_conformance_refuses_dirty_or_drifted_checkout(self):
        self.assertFalse(hasattr(product_ci, 'sealed_live_source'))
        with patch.object(product_ci, 'source_changes', return_value=' M dirty.cs'), \
                patch.object(product_ci, 'run_catalog_benchmark') as benchmark, \
                patch.object(product_ci, 'execute') as execute:
            with self.assertRaisesRegex(ValueError, 'exact clean checkout SHA'):
                product_ci.linux_conformance()
            benchmark.assert_not_called()
            execute.assert_not_called()
        calls = 0
        def drift_during_run(command, **_):
            nonlocal calls
            calls += 1
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')
        with patch.object(product_ci, 'source_changes', side_effect=['', '?? drifted.txt']), \
                patch.object(product_ci, 'execute', side_effect=drift_during_run), \
                patch.object(product_ci, 'run_catalog_benchmark') as benchmark:
            with self.assertRaisesRegex(ValueError, 'exact clean checkout SHA'):
                product_ci.linux_conformance()
        benchmark.assert_called_once_with(SHA)
        self.assertEqual(5, calls)

    def test_linux_conformance_enforces_clean_head_sha_on_entry_and_exit(self):
        for mode, heads, changes, expected_exit, expected_benchmark, expected_calls, expected_stderr in (
                ('clean', [SHA, SHA, SHA], ['', ''], 0, 1, 5, ''),
                ('dirty-before', [SHA, SHA], [' M source.cs'], 1, 0, 0, 'exact clean checkout SHA'),
                ('head-drift-before', [SHA, 'b' * 40], [''], 1, 0, 0, 'exact clean checkout SHA'),
                ('head-drift-after', [SHA, SHA, 'b' * 40], ['', ''], 1, 1, 5, 'exact clean checkout SHA'),
                ('dirty-after', [SHA, SHA, SHA], ['', '?? drifted.txt'], 1, 1, 5, 'exact clean checkout SHA')):
            with self.subTest(mode=mode):
                with patch.object(sys, 'argv', ['product_ci.py', 'linux-conformance']), \
                        patch.dict(os.environ, {'HEXALITH_CI_PYTHON': sys.executable}), \
                        patch('importlib.metadata.version', return_value='4.26.0'), \
                        patch.object(product_ci.signal, 'signal'), \
                        patch.object(product_ci, 'source_sha', side_effect=heads), \
                        patch.object(product_ci, 'source_changes', side_effect=changes), \
                        patch.object(product_ci, 'run_catalog_benchmark') as benchmark, \
                        patch.object(product_ci, 'execute') as child, \
                        contextlib.redirect_stdout(io.StringIO()) as stdout, \
                        contextlib.redirect_stderr(io.StringIO()) as stderr:
                    self.assertEqual(expected_exit, product_ci.main(), stderr.getvalue())
                    self.assertEqual('', stdout.getvalue())
                    if expected_stderr:
                        self.assertIn(expected_stderr, stderr.getvalue())
                    else:
                        self.assertEqual('', stderr.getvalue())
                    self.assertEqual(expected_benchmark, benchmark.call_count)
                    if expected_benchmark:
                        benchmark.assert_called_once_with(SHA)
                    self.assertEqual(expected_calls, child.call_count)
                    if expected_calls:
                        self.assertIn('--preflight-only', child.call_args.args[0])

    def test_live_preparation_flag_is_rejected_for_all_phases(self):
        for phase in ('stage', 'linux', 'linux-packages', 'linux-census', 'linux-conformance', 'platform'):
            with self.subTest(phase=phase), \
                    patch.object(sys, 'argv', ['product_ci.py', phase, '--live-preparation', 'TestResults/live-ci/preparation.json']), \
                    patch.object(product_ci.signal, 'signal'), \
                    patch.object(product_ci, 'run_catalog_benchmark') as benchmark, \
                    patch.object(product_ci, 'execute') as execute, \
                    contextlib.redirect_stdout(io.StringIO()) as stdout, \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as raised:
                    product_ci.main()
                self.assertEqual(2, raised.exception.code)
                self.assertEqual('', stdout.getvalue())
                self.assertIn('unrecognized arguments: --live-preparation', stderr.getvalue())
                benchmark.assert_not_called()
                execute.assert_not_called()

    def test_read_json_with_digest_refuses_symlinks_fifos_oversized_and_deep_nesting(self):
        regular = self.root / 'valid.json'
        regular.write_text('{"ok": true}\n')
        document, digest_hex = product_packages.read_json_with_digest(regular)
        self.assertEqual({'ok': True}, document)
        self.assertEqual(product_packages.digest(regular), digest_hex)

        symlink = self.root / 'link.json'
        symlink.symlink_to(regular)
        with self.assertRaisesRegex(ValueError, '^Evidence must be a regular file\\.$'):
            product_packages.read_json_with_digest(symlink)
        # Bypass the pre-check to prove O_NOFOLLOW still refuses a symlink swapped before open.
        if hasattr(os, 'O_NOFOLLOW'):
            with patch.object(Path, 'is_symlink', return_value=False), \
                    self.assertRaisesRegex(ValueError, '^Evidence must be a regular file\\.$'):
                product_packages.read_json_with_digest(symlink)

        if hasattr(os, 'mkfifo'):
            fifo = self.root / 'evidence.fifo'
            os.mkfifo(fifo)
            outcome: list[object] = []

            def read_fifo():
                try:
                    outcome.append(product_packages.read_json_with_digest(fifo))
                except BaseException as exc:
                    outcome.append(exc)

            worker = threading.Thread(target=read_fifo, daemon=True)
            worker.start()
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive(), 'read_json_with_digest blocked on a FIFO without O_NONBLOCK')
            self.assertEqual(1, len(outcome))
            self.assertIsInstance(outcome[0], ValueError)
            self.assertEqual('Evidence must be a regular file.', str(outcome[0]))

        with self.assertRaisesRegex(ValueError, '^Evidence must be a regular file\\.$'):
            product_packages.read_json_with_digest(self.root)
        with self.assertRaisesRegex(ValueError, '^Evidence must be a regular file\\.$'):
            product_packages.read_json_with_digest(self.root / 'missing.json')
        with self.assertRaisesRegex(ValueError, '^Evidence must be a regular file\\.$'):
            product_packages.read_json_with_digest(regular / 'child.json')
        # Simulate Windows raising EACCES when opening a directory; non-directory EACCES must still propagate.
        with patch.object(product_packages.os, 'open', side_effect=PermissionError(errno.EACCES, 'Permission denied')), \
                self.assertRaisesRegex(ValueError, '^Evidence must be a regular file\\.$'):
            product_packages.read_json_with_digest(self.root)
        with patch.object(product_packages.os, 'open', side_effect=PermissionError(errno.EACCES, 'Permission denied')), \
                self.assertRaises(PermissionError):
            product_packages.read_json_with_digest(regular)

        oversized = self.root / 'oversized.json'
        oversized.write_text('{"pad": "' + 'x' * 128 + '"}')
        with patch.object(product_packages, 'OUTPUT_LIMIT', 64), \
                self.assertRaisesRegex(ValueError, 'Evidence exceeds the size limit'):
            product_packages.read_json_with_digest(oversized)

        nested = self.root / 'nested.json'
        nested.write_text('{"ok": true}')
        with patch.object(product_packages.json, 'loads', side_effect=RecursionError('maximum recursion depth exceeded')), \
                self.assertRaisesRegex(ValueError, '^Evidence must contain valid JSON\\.$'):
            product_packages.read_json_with_digest(nested)

        array_doc = self.root / 'array.json'
        array_doc.write_text('[1, 2, 3]')
        with self.assertRaisesRegex(ValueError, '^Evidence must contain a JSON object\\.$'):
            product_packages.read_json_with_digest(array_doc)

    def test_source_checks_propagate_root_cwd(self):
        sha_cwds: list[object] = []
        change_cwds: list[object] = []

        def record_sha(*, cwd=None):
            sha_cwds.append(cwd)
            return SHA

        def record_changes(*, cwd=None):
            change_cwds.append(cwd)
            return ''

        shutil.rmtree(self.staged)

        def fake_stage_execute(command, **_kwargs):
            if command[:2] == ['dotnet', 'msbuild']:
                return subprocess.CompletedProcess(command, 0, stdout='1.0.0\n', stderr='')
            if command[0] == 'dotnet' and command[1].endswith('.dll'):
                return subprocess.CompletedProcess(command, 0, stdout='1.0.0+' + SHA + '\n', stderr='')
            if command[:2] == ['dotnet', 'pack']:
                package_id = Path(command[2]).stem
                shutil.copyfile(self.fixture.root / 'nupkgs/bootstrap' / (package_id + '.1.0.0.nupkg'),
                                Path(command[command.index('--output') + 1]) / (package_id + '.1.0.0.nupkg'))
            return subprocess.CompletedProcess(command, 0, stdout='', stderr='')

        with patch.object(product_ci, 'source_sha', side_effect=record_sha), \
                patch.object(product_ci, 'source_changes', side_effect=record_changes):
            product_ci.require_source({'source_sha': SHA})
            self.assertEqual([self.fixture.root], sha_cwds)
            self.assertEqual([self.fixture.root], change_cwds)

            sha_cwds.clear()
            change_cwds.clear()
            with patch.object(product_ci, 'execute', side_effect=fake_stage_execute):
                product_ci.stage_packages()
            self.assertEqual([self.fixture.root] * 3, sha_cwds)
            self.assertEqual([self.fixture.root] * 2, change_cwds)

            sha_cwds.clear()
            change_cwds.clear()
            with patch.object(product_ci, 'execute', return_value=subprocess.CompletedProcess([], 0)), \
                    patch.object(product_ci, 'run_catalog_benchmark'):
                product_ci.linux_conformance()
            self.assertEqual([self.fixture.root] * 3, sha_cwds)
            self.assertEqual([self.fixture.root] * 2, change_cwds)

            sha_cwds.clear()
            change_cwds.clear()
            with patch.object(product_ci, 'initialize_direct_submodules', return_value=[]), \
                    patch.object(product_ci, 'execute', return_value=subprocess.CompletedProcess([], 0)):
                product_ci.linux_census()
            self.assertEqual([self.fixture.root] * 3, sha_cwds)
            self.assertEqual([self.fixture.root] * 2, change_cwds)


class ProductPlatformTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if not is_credential_variable(k)}, clear=True)
        )
        self.temporary = tempfile.TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.runner = importlib.import_module('run-paired-platform-tests')
        self.prepared_path = self.root / 'prepared.json'
        staging = self.root / 'packages'
        staging.mkdir()
        for package in product_packages.PAIR:
            (staging / (package + '.1.0.0.nupkg')).write_bytes(package.encode('ascii'))
        product_packages.write_new(self.prepared_path, {'schema': 'mcpcli-product-packages/v1',
            'source_sha': SHA, 'version': '1.0.0', 'packages': product_packages.packages(staging, '1.0.0')})
        self.preparation_hash = product_packages.digest(self.prepared_path)

    def test_platform_runner_collects_both_suites_before_acceptance(self):
        for mode in ('core-exit-failure', 'core-xml-failure', 'core-launch-failure', 'required-skip', 'passed', 'xml-unreadable',
                     'prepared-mutated', 'prepared-malformed', 'prepared-deleted', 'prepared-directory', 'prepared-inaccessible'):
            output = self.root / ('runner-' + mode); calls = []
            original = self.prepared_path.read_bytes()
            hashed_xml = False
            def execute(argv, **kwargs):
                self.assertIn('-xml', argv, 'Platform checks must reuse already built suites without restore/build.')
                self.assertEqual({'MCPCLI_HOME': str(output.resolve() / 'home')},
                                 {key: value for key, value in kwargs['env'].items() if key.startswith(('EVENTSTORE_', 'MCPCLI_'))})
                self.assertEqual('kept', kwargs['env']['PLATFORM_FIXTURE_KEPT'])
                suite = 'Core' if '.Core.Tests/' in argv[1] else 'Cli'; calls.append(suite)
                if suite == 'Core' and mode == 'core-launch-failure': raise OSError('fixture Core process launch failure')
                xml = Path(argv[argv.index('-xml') + 1])
                if suite == 'Core' and mode == 'core-xml-failure': xml.write_text('<malformed')
                else:
                    root = ElementTree.Element('assemblies'); assembly = ElementTree.SubElement(root, 'assembly')
                    names = [name for name in self.runner.WINDOWS_REQUIRED if f'.{suite}.Tests.' in name]
                    for index, name in enumerate(names):
                        ElementTree.SubElement(assembly, 'test', name=name,
                            result='Skip' if mode == 'required-skip' and suite == 'Core' and index == 0 else 'Pass')
                    if mode == 'core-exit-failure' and suite == 'Core': ElementTree.SubElement(assembly, 'test', name='fixture.CoreFailure', result='Fail')
                    ElementTree.ElementTree(root).write(xml)
                return subprocess.CompletedProcess(argv, 1 if suite == 'Core' and mode == 'core-exit-failure' else 0,
                                                   stdout=(suite + ' diagnostic').encode(), stderr=b'fixture stderr')

            def digest_xml(path):
                nonlocal hashed_xml
                if mode == 'xml-unreadable':
                    raise PermissionError('synthetic XML permission failure')
                result = product_packages.digest(path)
                if mode == 'prepared-mutated':
                    self.prepared_path.write_bytes(original + b' ')
                elif mode == 'prepared-malformed':
                    self.prepared_path.write_bytes(b'{')
                elif mode == 'prepared-deleted':
                    self.prepared_path.unlink(missing_ok=True)
                elif mode == 'prepared-directory' and self.prepared_path.is_file():
                    self.prepared_path.unlink()
                    self.prepared_path.mkdir()
                hashed_xml = True
                return result

            read_json = product_packages.read_json_with_digest

            def read_receipt(path):
                if hashed_xml and mode == 'prepared-inaccessible':
                    raise PermissionError('synthetic receipt permission failure')
                return read_json(path)

            with self.subTest(mode=mode), patch.object(self.runner, 'source_sha', return_value=SHA), \
                    patch.object(self.runner.platform, 'system', return_value='Windows'), \
                    patch.object(self.runner, 'digest', side_effect=digest_xml), \
                    patch.object(product_packages, 'read_json_with_digest', side_effect=read_receipt), \
                    patch.dict(os.environ, {'MCPCLI_FIXTURE_TOKEN': 'removed-fixture-token', 'EVENTSTORE_FIXTURE_URL': 'removed',
                                            'PLATFORM_FIXTURE_KEPT': 'kept'}), \
                    patch.object(self.runner.subprocess, 'run', side_effect=execute):
                if mode == 'passed':
                    self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)
                    self.assertEqual('passed', json.loads((output / 'tests.json').read_text())['status'])
                else:
                    with self.assertRaisesRegex(ValueError, 'after collecting all required suites'):
                        self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)
                    self.assertFalse((output / 'tests.json').exists())
                self.assertEqual(['Core', 'Cli'], calls)
                report = json.loads((output / 'suite-outcomes.json').read_text())
                self.assertEqual(['Core', 'Cli'], [item['suite'] for item in report['suites']])
                self.assertEqual('passed' if mode == 'passed' else 'failed', report['status'])
                if mode == 'xml-unreadable':
                    self.assertEqual(['Platform suite XML could not be hashed.'], report['failures'])
                elif mode.startswith('prepared-'):
                    self.assertEqual(['The immutable preparation receipt changed during platform tests.'], report['failures'])
                    if self.prepared_path.is_dir():
                        self.prepared_path.rmdir()
                    self.prepared_path.write_bytes(original)
                for suite in ('Core', 'Cli'):
                    for suffix in ('.command.json', '.stdout.txt', '.stderr.txt'):
                        self.assertTrue((output / ('Hexalith.McpCli.' + suite + '.Tests' + suffix)).is_file())

    def test_platform_runner_refuses_short_credentials_before_creating_output_or_children(self):
        output = self.root / 'short-cred-output'
        with patch.object(self.runner, 'source_sha', return_value=SHA), \
                patch.object(self.runner.platform, 'system', return_value='Windows'), \
                patch.dict(os.environ, {'GITHUB_TOKEN': 'short'}), \
                patch.object(self.runner.subprocess, 'run') as execute:
            with self.assertRaises(ShortEvidenceCredentialError):
                self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)
            execute.assert_not_called()
            self.assertFalse(output.exists())

        cli_output = self.root / 'short-cred-cli-output'
        with patch.object(sys, 'argv', ['run-paired-platform-tests.py', '--prepared', str(self.prepared_path),
                                        '--preparation-sha256', self.preparation_hash, '--output', str(cli_output)]), \
                patch.dict(os.environ, {'GITHUB_TOKEN': 'a'}), \
                patch.object(self.runner.subprocess, 'run') as execute, \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(1, self.runner.main())
            execute.assert_not_called()
            self.assertFalse(cli_output.exists())
            self.assertIn('Structured evidence requires known environment credentials of at least eight characters.',
                          stderr.getvalue())

    def test_platform_runner_strips_credential_and_nuget_env_vars_and_stages_xml_privately(self):
        output = self.root / 'env-filter-output'
        seen_envs = []
        staged_paths = []

        def execute(argv, **kwargs):
            seen_envs.append(dict(kwargs['env']))
            staged_xml = Path(argv[argv.index('-xml') + 1])
            staged_paths.append(staged_xml)
            self.assertFalse(staged_xml.resolve().is_relative_to(output.resolve()),
                             'Raw child XML must be staged outside the output artifact directory.')
            suite = 'Core' if '.Core.Tests/' in argv[1] else 'Cli'
            root = ElementTree.Element('assemblies')
            assembly = ElementTree.SubElement(root, 'assembly')
            for name in (item for item in self.runner.WINDOWS_REQUIRED if f'.{suite}.Tests.' in item):
                ElementTree.SubElement(assembly, 'test', name=name, result='Pass')
            ElementTree.ElementTree(root).write(staged_xml, encoding='utf-8')
            return subprocess.CompletedProcess(argv, 0, stdout=b'clean stdout\n', stderr=b'')

        host_vars = {
            'NUGET_API_KEY': 'nuget_api_key_fixture_12345',
            'NUGET_PACKAGES': str(self.root / 'host-nuget-packages'),
            'GITHUB_TOKEN': 'ghp_host_github_token_12345',
            'GH_TOKEN': 'gho_host_gh_token_67890',
            'CUSTOM_SECRET': 'custom_secret_fixture_12345',
            'DB_PASSWORD': 'db_password_fixture_12345',
            'APP_PRIVATE_KEY': 'private_key_fixture_12345',
            'CERT_KEY': 'cert_key_fixture_12345',
            'SIGNINGKEY': 'signing_key_fixture_12345',
            'EVENTSTORE_GATEWAY': 'https://fixture.example.invalid',
            'MCPCLI_PROFILE': 'host-profile',
            'SystemRoot': r'C:\Windows',
            'PLATFORM_FIXTURE_KEPT': 'kept-value',
            'DOTNET_ROOT': '/usr/share/dotnet',
        }
        with patch.object(self.runner, 'source_sha', return_value=SHA), \
                patch.object(self.runner.platform, 'system', return_value='Windows'), \
                patch.dict(os.environ, host_vars), \
                patch.object(self.runner.subprocess, 'run', side_effect=execute):
            self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)

        self.assertEqual(2, len(seen_envs))
        stripped = ('NUGET_API_KEY', 'NUGET_PACKAGES', 'GITHUB_TOKEN', 'GH_TOKEN', 'CUSTOM_SECRET',
                    'DB_PASSWORD', 'APP_PRIVATE_KEY', 'CERT_KEY', 'SIGNINGKEY', 'EVENTSTORE_GATEWAY', 'MCPCLI_PROFILE')
        for child_env in seen_envs:
            for key in stripped:
                self.assertNotIn(key, child_env)
            self.assertEqual(str(output.resolve() / 'home'), child_env['MCPCLI_HOME'])
            self.assertEqual(r'C:\Windows', child_env['SystemRoot'])
            self.assertEqual('kept-value', child_env['PLATFORM_FIXTURE_KEPT'])
            self.assertEqual('/usr/share/dotnet', child_env['DOTNET_ROOT'])
        for staged_xml in staged_paths:
            self.assertFalse(staged_xml.exists())
            self.assertFalse(staged_xml.parent.exists())

    def test_platform_runner_redacts_secrets_across_all_retained_artifacts_on_pass_and_fail(self):
        github_token = 'ghp_platform_secret_alpha_12345'
        nuget_secret = 'nuget_secret&entity<beta>67890'
        nuget_xml_named = 'nuget_secret&amp;entity&lt;beta&gt;67890'
        nuget_xml_numeric = 'nuget_secret&#x26;entity&#x3c;beta&#x3e;67890'
        path_secret = 'custom_path_secret_gamma_99999'
        bearer_secret = 'synthetic-bearer-token-987654'
        xml_bearer_secret = 'xml-bearer-token-543210'
        signing_secret = 'raw-signing-key-value'
        private_secret = 'raw-private-key-value'
        secret_temp = self.root / f'temp-{path_secret}'
        secret_temp.mkdir()

        forbidden_markers = (
            github_token, nuget_secret, nuget_xml_named, nuget_xml_numeric,
            path_secret, bearer_secret, xml_bearer_secret, signing_secret, private_secret,
        )

        for mode in ('passed', 'failing-exit', 'malformed-xml', 'launch-error'):
            output = self.root / ('redact-' + mode)

            def execute(argv, **_kwargs):
                suite = 'Core' if '.Core.Tests/' in argv[1] else 'Cli'
                if suite == 'Core' and mode == 'launch-error':
                    raise OSError(f'launch failed with {github_token} at {path_secret}')
                staged_xml = Path(argv[argv.index('-xml') + 1])
                if suite == 'Core' and mode == 'malformed-xml':
                    staged_xml.write_text(
                        f'<malformed token="{github_token}" key="{nuget_xml_named}" auth="Bearer {xml_bearer_secret}"',
                        encoding='utf-8',
                    )
                else:
                    names = [item for item in self.runner.WINDOWS_REQUIRED if f'.{suite}.Tests.' in item]
                    test_nodes = ''.join(f'<test name="{item}" result="Pass"/>' for item in names)
                    if mode == 'failing-exit' and suite == 'Core':
                        extra = (
                            f'<test name="fixture.CoreFailure" result="Fail">'
                            f'<failure><message>Leaked {github_token} and {nuget_xml_named} '
                            f'and {nuget_xml_numeric} and Bearer {xml_bearer_secret}</message></failure>'
                            f'</test>'
                        )
                    else:
                        extra = (
                            f'<test name="fixture.{suite}Diagnostic" result="Pass">'
                            f'<output>Diagnostic {github_token} {nuget_xml_named} {nuget_xml_numeric} '
                            f'Bearer {xml_bearer_secret}</output>'
                            f'</test>'
                        )
                    staged_xml.write_text(
                        f'<assemblies><assembly>{test_nodes}{extra}</assembly></assemblies>',
                        encoding='utf-8',
                    )
                stdout = f'{suite} out {github_token} Bearer {bearer_secret} SigningKey={signing_secret}\n'.encode('utf-8')
                stderr = f'{suite} err {nuget_secret} PrivateKey={private_secret}\n'.encode('utf-8')
                return subprocess.CompletedProcess(
                    argv,
                    1 if suite == 'Core' and mode == 'failing-exit' else 0,
                    stdout=stdout,
                    stderr=stderr,
                )

            with self.subTest(mode=mode), \
                    patch.object(self.runner, 'source_sha', return_value=SHA), \
                    patch.object(self.runner.platform, 'system', return_value='Windows'), \
                    patch.dict(os.environ, {
                        'GITHUB_TOKEN': github_token,
                        'NUGET_API_KEY': nuget_secret,
                        'CUSTOM_SECRET': path_secret,
                        'RUNNER_TEMP': str(secret_temp),
                    }), \
                    patch.object(self.runner.subprocess, 'run', side_effect=execute):
                if mode == 'passed':
                    self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)
                    receipt = json.loads((output / 'tests.json').read_text(encoding='utf-8'))
                    self.assertEqual('passed', receipt['status'])
                    for xml_name, expected_hash in receipt['xml'].items():
                        xml_path = output / xml_name
                        self.assertEqual(expected_hash, product_packages.digest(xml_path))
                        self.runner.inspect_xml(xml_path)
                else:
                    with self.assertRaises(ValueError) as raised:
                        self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)
                    for secret in forbidden_markers:
                        self.assertNotIn(secret, str(raised.exception))
                    self.assertFalse((output / 'tests.json').exists())

            retained_files = [path for path in sorted(output.rglob('*')) if path.is_file()]
            self.assertTrue(retained_files)
            for retained in retained_files:
                text = retained.read_text(encoding='utf-8')
                for secret in forbidden_markers:
                    self.assertNotIn(secret, text, f'Secret leaked into {retained.name} (mode={mode})')

            for suite in ('Core', 'Cli'):
                prefix = 'Hexalith.McpCli.' + suite + '.Tests'
                self.assertIn('[REDACTED]', (output / (prefix + '.command.json')).read_text(encoding='utf-8'))
                if not (suite == 'Core' and mode == 'launch-error'):
                    self.assertIn('[REDACTED]', (output / (prefix + '.stdout.txt')).read_text(encoding='utf-8'))
                    self.assertIn('[REDACTED]', (output / (prefix + '.stderr.txt')).read_text(encoding='utf-8'))
                    self.assertIn('[REDACTED]', (output / (prefix + '.xml')).read_text(encoding='utf-8'))
                else:
                    self.assertIn('[REDACTED]', (output / (prefix + '.stderr.txt')).read_text(encoding='utf-8'))
                    self.assertIn('[REDACTED]', (output / 'suite-outcomes.json').read_text(encoding='utf-8'))

        cli_output = self.root / 'redact-cli-main'
        with patch.object(sys, 'argv', ['run-paired-platform-tests.py', '--prepared', str(self.prepared_path),
                                        '--preparation-sha256', self.preparation_hash, '--output', str(cli_output)]), \
                patch.object(self.runner, 'source_sha', return_value=SHA), \
                patch.object(self.runner.platform, 'system', return_value='Windows'), \
                patch.dict(os.environ, {'GITHUB_TOKEN': github_token, 'RUNNER_TEMP': str(secret_temp)}), \
                patch.object(self.runner.subprocess, 'run', side_effect=OSError(f'secret error {github_token}')), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(1, self.runner.main())
            self.assertNotIn(github_token, stderr.getvalue())
            self.assertIn('[REDACTED]', stderr.getvalue())

    def test_platform_runner_fails_closed_without_persisting_raw_artifacts_when_redaction_fails(self):
        github_token = 'ghp_fail_closed_secret_12345'
        nuget_secret = 'nuget_fail_closed_secret_67890'

        for failure_mode in ('xml-runtime', 'xml-value', 'stdout-stderr', 'command-json', 'xml-binary', 'xml-symlink', 'xml-directory'):
            output = self.root / ('fail-closed-' + failure_mode)
            staged_paths = []
            symlink_target = self.root / f'sensitive-target-{failure_mode}.txt'
            symlink_target.write_text(f'<assemblies><assembly><test name="{github_token}" result="Pass"/></assembly></assemblies>',
                                      encoding='utf-8')

            def execute(argv, **_kwargs):
                staged_xml = Path(argv[argv.index('-xml') + 1])
                staged_paths.append(staged_xml)
                if failure_mode == 'xml-binary':
                    staged_xml.write_bytes(b'\x80\x81raw-' + github_token.encode('utf-8'))
                elif failure_mode == 'xml-symlink':
                    staged_xml.symlink_to(symlink_target)
                elif failure_mode == 'xml-directory':
                    staged_xml.mkdir()
                    (staged_xml / 'nested.xml').write_text(f'<raw>{github_token}</raw>', encoding='utf-8')
                else:
                    staged_xml.write_text(
                        f'<assemblies><assembly><test name="t" result="Pass"><output>{github_token}</output></test></assembly></assemblies>',
                        encoding='utf-8',
                    )
                return subprocess.CompletedProcess(
                    argv, 0,
                    stdout=f'raw stdout {github_token}\n'.encode('utf-8'),
                    stderr=f'raw stderr {nuget_secret}\n'.encode('utf-8'),
                )

            patches = [
                patch.object(self.runner, 'source_sha', return_value=SHA),
                patch.object(self.runner.platform, 'system', return_value='Windows'),
                patch.dict(os.environ, {'GITHUB_TOKEN': github_token, 'NUGET_API_KEY': nuget_secret}),
                patch.object(self.runner.subprocess, 'run', side_effect=execute),
            ]
            if failure_mode == 'xml-runtime':
                patches.append(patch.object(self.runner, 'sanitized_xml', side_effect=RuntimeError('synthetic xml failure')))
                expected_exc = RuntimeError
            elif failure_mode == 'xml-value':
                patches.append(patch.object(self.runner, 'sanitized_xml', side_effect=ValueError('synthetic xml value failure')))
                expected_exc = ValueError
            elif failure_mode == 'stdout-stderr':
                patches.append(patch.object(self.runner, 'sanitized', side_effect=RuntimeError('synthetic stream failure')))
                expected_exc = RuntimeError
            elif failure_mode == 'command-json':
                patches.append(patch.object(self.runner, 'sanitized_values', side_effect=RuntimeError('synthetic command failure')))
                expected_exc = RuntimeError
            elif failure_mode == 'xml-binary':
                expected_exc = UnicodeDecodeError
            else:
                expected_exc = ValueError

            with self.subTest(failure_mode=failure_mode), contextlib.ExitStack() as stack:
                for active in patches:
                    stack.enter_context(active)
                with self.assertRaises(expected_exc):
                    self.runner.run_tests(self.prepared_path, output, expected_sha256=self.preparation_hash)

            self.assertEqual(1, len(staged_paths))
            self.assertFalse(staged_paths[0].exists())
            self.assertFalse(staged_paths[0].parent.exists())
            self.assertFalse((output / 'Hexalith.McpCli.Core.Tests.xml').exists())
            self.assertFalse((output / 'tests.json').exists())
            if failure_mode in ('stdout-stderr', 'command-json'):
                for suffix in ('.stdout.txt', '.stderr.txt', '.command.json'):
                    self.assertFalse((output / ('Hexalith.McpCli.Core.Tests' + suffix)).exists())
            for retained in output.rglob('*'):
                if retained.is_file():
                    raw_bytes = retained.read_bytes()
                    self.assertNotIn(github_token.encode('utf-8'), raw_bytes)
                    self.assertNotIn(nuget_secret.encode('utf-8'), raw_bytes)

    def test_xml_errors_or_empty_execution_are_rejected(self):
        for data in ('<assemblies/>', '<assemblies><assembly errors="1"><test result="Pass"/></assembly></assemblies>',
                     '<assemblies><assembly><test result="Fail"/></assembly></assemblies>'):
            path = self.root / 'tests.xml'; path.write_text(data)
            with self.assertRaises(ValueError): self.runner.inspect_xml(path)

    def test_native_or_malformed_managed_payload_is_rejected(self):
        validator = importlib.import_module('validate-release-packages')
        for data in (b'', b'MZnative', bytes(512)):
            with self.assertRaises(ValueError): validator.validate_managed(data)

    def test_effective_properties_reject_unportable_or_mismatched_packages(self):
        validator = importlib.import_module('validate-release-packages')
        tool = {'id': 'Hexalith.McpCli', 'project': 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'}
        abstractions = {'id': 'Hexalith.McpCli.Abstractions', 'project': 'src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj'}
        valid = {'TargetFramework': 'net11.0', 'TargetFrameworks': '', 'IsPackable': 'true', 'HexalithVerifyPublishedPackage': 'true',
                 'PackAsTool': 'true', 'ToolCommandName': 'hexalith',
                 'UseAppHost': 'false', 'PublishTrimmed': '', 'PublishAot': '', 'PublishReadyToRun': '', 'SelfContained': '',
                 'RuntimeIdentifier': '', 'RuntimeIdentifiers': '', 'CreateRidSpecificToolPackages': '', 'PackageId': 'Hexalith.McpCli', 'Version': '1.0.0'}
        def evaluate(changes, pkg=tool):
            props = {**valid, 'PackageId': pkg['id'], **changes}
            result = subprocess.CompletedProcess([], 0, stdout=json.dumps({'Properties': props}))
            with patch.object(validator.subprocess, 'run', return_value=result): validator.validate_effective_properties([pkg], '1.0.0')
        evaluate({})
        evaluate({}, pkg=abstractions)
        for changes in ({'TargetFramework': 'net9.0'}, {'TargetFramework': 'net10.0'}, {'TargetFrameworks': 'net11.0;net9.0'},
                        {'IsPackable': 'false'}, {'IsPackable': ''},
                        {'HexalithVerifyPublishedPackage': 'false'}, {'HexalithVerifyPublishedPackage': ''},
                        {'PackageId': 'Other'}, {'Version': '9.9.9'}, {'PackAsTool': 'false'}, {'ToolCommandName': 'other'},
                        *({name: 'true'} for name in ('UseAppHost', 'PublishTrimmed', 'PublishAot', 'PublishReadyToRun', 'SelfContained', 'CreateRidSpecificToolPackages')),
                        {'RuntimeIdentifier': 'linux-x64'}, {'RuntimeIdentifiers': 'linux-x64'}):
            with self.subTest(pkg='tool', changes=changes), self.assertRaises(ValueError): evaluate(changes)
        for changes in ({'IsPackable': 'false'}, {'IsPackable': ''},
                        {'HexalithVerifyPublishedPackage': 'false'}, {'HexalithVerifyPublishedPackage': ''}):
            with self.subTest(pkg='abstractions', changes=changes), self.assertRaises(ValueError): evaluate(changes, pkg=abstractions)


if __name__ == '__main__': unittest.main()
