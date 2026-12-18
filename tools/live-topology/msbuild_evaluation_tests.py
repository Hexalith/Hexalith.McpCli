"""Opt-in checks of native build pins and targets evaluated by the installed .NET SDK."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ci import SOURCE_PACKAGE_VERSIONS, _CiHooksBase


class MsbuildEvaluationTests(_CiHooksBase, unittest.TestCase):
    def test_after_directory_import_replaces_published_tenants_catalog_sdk_errors(self):
        prepared = self.prepare()
        after_directory = Path(prepared['privateDirectory']) / 'source-runtime-after-directory.targets'
        probe = self.root / 'probe'
        probe.mkdir()
        (probe / 'Directory.Build.targets').write_text(
            '<Project><PropertyGroup><HexalithTenantsCatalogArtifactsAvailable>false'
            '</HexalithTenantsCatalogArtifactsAvailable></PropertyGroup>'
            '<Target Name="ValidateCatalogSdkSelection" BeforeTargets="Build">'
            '<Error Text="Catalog SDK selection is not qualified." /></Target>'
            '<Target Name="ValidateCanonicalBoundaryPackageCohort" BeforeTargets="Build">'
            '<Error Text="Current Tenants packages require EventStore 5.3.0 or 5.3.1." /></Target>'
            '</Project>')
        (probe / 'Hexalith.Tenants.csproj').write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
            '<EnableDefaultItems>false</EnableDefaultItems></PropertyGroup></Project>')
        project = str(probe / 'Hexalith.Tenants.csproj')
        dotnet = shutil.which('dotnet')
        targets = [dotnet, 'msbuild', project, '-nologo', '-restore:false',
                   '-t:ValidateCatalogSdkSelection;ValidateCanonicalBoundaryPackageCohort']
        refused = subprocess.run(targets, cwd=probe, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn('Catalog SDK selection is not qualified.', refused.stdout + refused.stderr)
        environment = dict(os.environ, CustomAfterDirectoryBuildTargets=str(after_directory))
        qualified = subprocess.run(targets, cwd=probe, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, qualified.returncode, qualified.stdout + qualified.stderr)
        properties = subprocess.run(
            [dotnet, 'msbuild', project, '-nologo', '-restore:false',
             '-getProperty:HexalithTenantsCatalogArtifactsAvailable,DefineConstants'],
            cwd=probe, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, properties.returncode, properties.stdout + properties.stderr)
        values = json.loads(properties.stdout)['Properties']
        self.assertEqual('true', values['HexalithTenantsCatalogArtifactsAvailable'])
        self.assertIn('HEXALITH_DEVELOPMENT_CATALOG_SOURCE', values['DefineConstants'])
        self.assertIn('HEXALITH_CHECKPOINTED_TENANT_PROJECTION', values['DefineConstants'])

    def test_after_directory_enables_parties_catalog_api_for_eventstore_540(self):
        prepared = self.prepare()
        after_directory = Path(prepared['privateDirectory']) / 'source-runtime-after-directory.targets'
        probe = self.root / 'parties-catalog-api-probe'
        probe.mkdir()
        (probe / 'Hexalith.Parties.Contracts.csproj').write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
            '<EnableDefaultItems>false</EnableDefaultItems></PropertyGroup></Project>')
        project = str(probe / 'Hexalith.Parties.Contracts.csproj')
        dotnet = shutil.which('dotnet')
        evaluate = [dotnet, 'msbuild', project, '-nologo', '-restore:false', '-getProperty:DefineConstants']
        refused = subprocess.run(evaluate, cwd=probe, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
        self.assertEqual(0, refused.returncode, refused.stdout + refused.stderr)
        self.assertNotIn('HEXALITH_EVENTSTORE_CATALOG_API', refused.stdout)
        environment = dict(os.environ, CustomAfterDirectoryBuildTargets=str(after_directory))
        qualified = subprocess.run(evaluate, cwd=probe, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, qualified.returncode, qualified.stdout + qualified.stderr)
        self.assertIn('HEXALITH_EVENTSTORE_CATALOG_API', qualified.stdout)

    def test_parties_hexalith3_import_uses_overlay_instead_of_nested_builds(self):
        prepared = self.prepare()
        overlay = Path(prepared['privateDirectory']) / 'source-runtime-packages.props'
        probe = self.root / 'parties-hexalith3-probe'
        probe.mkdir()
        (probe / 'Directory.Packages.props').write_text(
            '<Project><PropertyGroup>'
            '<Hexalith3BuildPackageProps>$(MSBuildThisFileDirectory)../../Hexalith.Builds/Props/Directory.Packages.props'
            '</Hexalith3BuildPackageProps></PropertyGroup>'
            '<Import Project="$(Hexalith3BuildPackageProps)" Condition="\'$(HexalithVersionsLoaded)\' != \'true\'" />'
            '</Project>')
        (probe / 'Hexalith.Parties.csproj').write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
            '<EnableDefaultItems>false</EnableDefaultItems>'
            '<ManagePackageVersionsCentrally>true</ManagePackageVersionsCentrally></PropertyGroup></Project>')
        project = str(probe / 'Hexalith.Parties.csproj')
        dotnet = shutil.which('dotnet')
        evaluate = [dotnet, 'msbuild', project, '-nologo', '-restore:false', '-getProperty:TargetFramework']
        refused = subprocess.run(evaluate, cwd=probe, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn('MSB4019', refused.stdout + refused.stderr)
        self.assertIn('Hexalith3BuildPackageProps', refused.stdout + refused.stderr)
        qualified = subprocess.run(
            evaluate + ['-p:Hexalith3BuildPackageProps=' + str(overlay)],
            cwd=probe, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
        self.assertEqual(0, qualified.returncode, qualified.stdout + qualified.stderr)
        self.assertEqual('net11.0', qualified.stdout.strip())

    def test_unparameterized_sdk_prepare_resolves_private_builds_layout(self):
        prepared = self.prepare()
        private = Path(prepared['privateDirectory'])
        probe = private / 'source-fixtures' / 'Hexalith.Tenants-probe'
        probe.mkdir(parents=True)
        (probe / 'Directory.Packages.props').write_text(
            '<Project><PropertyGroup>'
            '<Hexalith3BuildPackageProps>$(MSBuildThisFileDirectory)../../Hexalith.Builds/Props/Directory.Packages.props'
            '</Hexalith3BuildPackageProps></PropertyGroup>'
            '<Import Project="$(Hexalith3BuildPackageProps)" Condition="\'$(HexalithVersionsLoaded)\' != \'true\'" />'
            '</Project>')
        (probe / 'Hexalith.Tenants.csproj').write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
            '<EnableDefaultItems>false</EnableDefaultItems>'
            '<ManagePackageVersionsCentrally>true</ManagePackageVersionsCentrally></PropertyGroup></Project>')
        project = str(probe / 'Hexalith.Tenants.csproj')
        dotnet = shutil.which('dotnet')
        evaluate = [dotnet, 'msbuild', project, '-nologo', '-restore:false', '-getProperty:TargetFramework']
        qualified = subprocess.run(evaluate, cwd=probe, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
        self.assertEqual(0, qualified.returncode, qualified.stdout + qualified.stderr)
        self.assertEqual('net11.0', qualified.stdout.strip())
        nested = private / 'Hexalith.Builds' / 'Props' / 'Directory.Packages.props'
        original = nested.read_bytes()
        try:
            nested.unlink()
            refused = subprocess.run(evaluate, cwd=probe, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
            self.assertNotEqual(0, refused.returncode)
            self.assertIn('MSB4019', refused.stdout + refused.stderr)
        finally:
            nested.write_bytes(original)

    def test_current_tenant_generator_selection_uses_real_msbuild_and_refuses_identity_drift(self):
        prepared = self.prepare()
        override = Path(prepared['privateDirectory']) / 'source-runtime-overrides.targets'
        telemetry = ('telemetry/Microsoft.Gen.Logging.dll', 'Microsoft.Extensions.Telemetry.Abstractions', '11.0.1')
        standard = ('logging/Microsoft.Extensions.Logging.Generators.dll', 'Microsoft.NETCore.App.Ref', '11.0.1')
        metrics = ('telemetry/Microsoft.Gen.Metrics.dll', 'Microsoft.Extensions.Telemetry.Abstractions', '11.0.1')
        other = ('unrelated/Other.Analyzer.dll', 'Other.Analyzer', '1.0.0')

        def execute(name, analyzers, project_name='Hexalith.Tenants'):
            directory = self.root / ('generator-' + name)
            directory.mkdir()
            project = directory / (project_name + '.proj')
            xml = ET.Element('Project')
            ET.SubElement(ET.SubElement(xml, 'PropertyGroup'), 'DisableMicrosoftExtensionsLoggingSourceGenerator').text = 'true'
            items = ET.SubElement(xml, 'ItemGroup')
            for path, package, version in analyzers:
                item = ET.SubElement(items, 'Analyzer', {'Include': path})
                ET.SubElement(item, 'NuGetPackageId').text = package
                ET.SubElement(item, 'NuGetPackageVersion').text = version
                if package == 'Microsoft.NETCore.App.Ref':
                    ET.SubElement(item, 'FrameworkReferenceName').text = 'Untrusted.Framework' if name == 'wrong-standard-framework' else 'Microsoft.NETCore.App'
                    if name != 'missing-standard-framework-version':
                        ET.SubElement(item, 'FrameworkReferenceVersion').text = '11.0.0' if name == 'wrong-standard-framework-version' else '11.0.1'
            ET.SubElement(xml, 'Import', {'Project': str(override)})
            target = ET.SubElement(xml, 'Target', {'Name': 'CoreCompile'})
            ET.SubElement(target, 'WriteLinesToFile', {
                'File': '$(MSBuildProjectDirectory)/remaining.txt', 'Overwrite': 'true',
                'Lines': "@(Analyzer->'%(Filename)|%(NuGetPackageId)|%(NuGetPackageVersion)')"})
            ET.ElementTree(xml).write(project, encoding='utf-8', xml_declaration=True)
            result = subprocess.run([shutil.which('dotnet'), 'msbuild', str(project), '-nologo', '-t:CoreCompile',
                                     '-getProperty:DisableMicrosoftExtensionsLoggingSourceGenerator'],
                                    cwd=self.root, capture_output=True, text=True, timeout=30)
            return result, directory / 'remaining.txt'

        cases = {
            'missing-telemetry': [standard, metrics, other],
            'missing-standard': [telemetry, metrics, other],
            'duplicate-telemetry': [telemetry, ('duplicate/' + telemetry[0], *telemetry[1:]), standard],
            'duplicate-standard': [telemetry, standard, ('duplicate/' + standard[0], *standard[1:])],
            'wrong-telemetry-package': [(telemetry[0], 'Untrusted.Package', telemetry[2]), standard],
            'wrong-standard-package': [telemetry, (standard[0], 'Untrusted.Package', standard[2])],
            'previous-telemetry-version': [(telemetry[0], telemetry[1], '11.0.0'), standard],
            'wrong-telemetry-version': [(telemetry[0], telemetry[1], '11.0.2'), standard],
            'wrong-standard-version': [telemetry, (standard[0], standard[1], '11.0.0')],
            'wrong-standard-framework': [telemetry, standard],
            'wrong-standard-framework-version': [telemetry, standard],
            'missing-standard-framework-version': [telemetry, standard],
        }
        tasks = [
            ('selected', [telemetry, standard, metrics, other], 'Hexalith.Tenants'),
            ('unrelated', [telemetry, standard, metrics, other], 'Other.Host'),
            *((name, analyzers, 'Hexalith.Tenants') for name, analyzers in cases.items()),
        ]
        with ThreadPoolExecutor(max_workers=min(8, len(tasks))) as pool:
            results = list(pool.map(lambda item: execute(*item), tasks))
        selected, remaining = results[0]
        self.assertEqual(0, selected.returncode, selected.stdout + selected.stderr)
        self.assertEqual('false', selected.stdout.strip())
        self.assertEqual({'Microsoft.Extensions.Logging.Generators|Microsoft.NETCore.App.Ref|11.0.1',
                          'Microsoft.Gen.Metrics|Microsoft.Extensions.Telemetry.Abstractions|11.0.1',
                          'Other.Analyzer|Other.Analyzer|1.0.0'}, set(remaining.read_text().splitlines()))
        unchanged, remaining = results[1]
        self.assertEqual(0, unchanged.returncode, unchanged.stdout + unchanged.stderr)
        self.assertEqual('true', unchanged.stdout.strip())
        self.assertEqual(4, len(remaining.read_text().splitlines()))
        for name, (result, remaining) in zip(cases, results[2:]):
            with self.subTest(case=name):
                self.assertNotEqual(0, result.returncode)
                self.assertIn('The current Tenant fixture requires', result.stdout + result.stderr)
                self.assertFalse(remaining.exists())

    def test_inherited_source_override_pins_abstractions_during_real_msbuild_evaluation(self):
        prepared = self.prepare()
        override = Path(prepared['privateDirectory']) / 'source-runtime-overrides.targets'
        project = self.root / 'Hexalith.Parties.csproj'
        project.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
                           '</PropertyGroup><ItemGroup><PackageVersion Include="Hexalith.McpCli.Abstractions" '
                           'Version="2.0.2" /><PackageReference Include="Microsoft.Extensions.Logging.Abstractions" ExcludeAssets="all" /></ItemGroup></Project>')
        environment = dict(os.environ, CustomAfterMicrosoftCommonTargets=str(override))
        result = subprocess.run([shutil.which('dotnet'), 'msbuild', str(project), '-nologo', '-getItem:PackageVersion,PackageReference', '-getProperty:RestoreEnablePackagePruning'],
                                cwd=self.root, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        packages = json.loads(result.stdout)['Items']['PackageVersion']
        self.assertEqual(['6.0.0'], [item['Version'] for item in packages
                                   if item['Identity'] == 'Hexalith.McpCli.Abstractions'])
        effective = json.loads(result.stdout)
        logging = next(item for item in effective['Items']['PackageReference'] if item['Identity'] == 'Microsoft.Extensions.Logging.Abstractions')
        self.assertEqual('all', logging.get('ExcludeAssets', ''))
        self.assertEqual('true', effective['Properties']['RestoreEnablePackagePruning'])
        probe_names = ('Hexalith.McpCli.EventStoreGateway.TestHost', 'Hexalith.Tenants', 'Hexalith.Parties.EventStoreExtensions',
                       'Hexalith.McpCli', 'Hexalith.McpCli.ConformanceHost', 'Hexalith.McpCli.AppHost')
        dotnet = shutil.which('dotnet')

        def evaluate_pruning(name):
            probe = self.root / (name + '.csproj')
            probe.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework></PropertyGroup></Project>')
            return subprocess.run([dotnet, 'msbuild', str(probe), '-nologo', '-getProperty:RestoreEnablePackagePruning'],
                                  cwd=self.root, env=environment, capture_output=True, text=True, timeout=30)

        with ThreadPoolExecutor(max_workers=len(probe_names)) as pool:
            pruning_results = list(pool.map(evaluate_pruning, probe_names))
        for name, actual in zip(probe_names, pruning_results):
            with self.subTest(project=name):
                self.assertEqual(0, actual.returncode, actual.stdout + actual.stderr)
                self.assertEqual('true', actual.stdout.strip())

    def test_current_source_catalog_preserves_owner_framework_and_package_graphs(self):
        self.assert_current_source_project_graphs()

    def test_current_source_catalog_escapes_quoted_and_special_workspace_path_literals(self):
        with tempfile.TemporaryDirectory(prefix="mcpcli ' & % $ @ (owner) ") as directory:
            fixture = MsbuildEvaluationTests()
            with patch.object(tempfile, 'tempdir', directory):
                fixture.setUp()
            try:
                fixture.assert_current_source_project_graphs()
            finally:
                fixture.doCleanups()

    def assert_current_source_project_graphs(self):
        catalog = self.root / 'references/Hexalith.Builds/Props/Directory.Packages.props'
        original_versions = {package: '11.0.0' for package in ('Microsoft.AspNetCore.Authentication.JwtBearer',
                             'Microsoft.AspNetCore.OpenApi', 'Microsoft.AspNetCore.SignalR.StackExchangeRedis')}
        original_versions.update({'Hexalith.Commons.UniqueIds': '3.0.0', 'Microsoft.OpenApi': '3.11.0',
                                  'Unrelated.Package': '99.0.0', 'Hexalith.Commons.Other': '3.0.0',
                                  'Microsoft.Bcl.Cryptography': '11.0.1'})
        original_versions.update({package: '3.0.0' for package in ('Hexalith.Commons', 'Hexalith.Commons.Http')})
        original_versions.update({package: '0.0.1' for package, (mode, _) in SOURCE_PACKAGE_VERSIONS.items() if mode == 'Update'})
        catalog.write_text('<Project><ItemGroup>' + ''.join(
            '<PackageVersion Include="' + package + '" Version="' + version + '" />'
            for package, version in original_versions.items()) + '</ItemGroup></Project>')
        prepared = self.prepare()
        private = Path(prepared['privateDirectory'])
        overlay = private / 'source-runtime-packages.props'
        override = private / 'source-runtime-overrides.targets'
        self.assertEqual([{mode: package, 'Version': version} for package, (mode, version) in SOURCE_PACKAGE_VERSIONS.items()],
                         [item.attrib for item in ET.parse(overlay).getroot().iter('PackageVersion')])
        expected_versions = original_versions | {package: version for package, (_, version) in SOURCE_PACKAGE_VERSIONS.items()}
        projects = [
            ('tests/Hexalith.McpCli.EventStoreGateway.TestHost', 'net11.0', True),
            ('references/Hexalith.Tenants/src/Hexalith.Tenants', 'net11.0', True),
            ('references/Hexalith.Tenants/src/Hexalith.Tenants.Contracts', 'net11.0', True),
            ('references/Hexalith.Tenants/src/Hexalith.Tenants.Server', 'net11.0', True),
            ('references/Hexalith.Parties/src/Hexalith.Parties', 'net11.0', True),
            ('references/Hexalith.Parties/src/Hexalith.Parties.Contracts', 'net11.0', True),
            ('references/Hexalith.Parties/src/Hexalith.Parties.Security', 'net11.0', True),
            ('references/Hexalith.Parties/src/Hexalith.Parties.EventStoreExtensions', 'net11.0', True),
            ('references/Hexalith.Projects/src/Hexalith.Projects.Server', 'net11.0', True),
            ('references/Hexalith.Projects/src/Hexalith.Projects.EventStoreExtensions', 'net11.0', True),
            ('src/Hexalith.McpCli', 'net11.0', False),
            ('tests/Hexalith.McpCli.ConformanceHost', 'net11.0', False),
            ('tests/Hexalith.McpCli.AppHost', 'net11.0', False),
            ('references/Other/src/Hexalith.Tenants', 'net11.0', False),
            ('references/Hexalith.Tenants/src-extra/Other.Host', 'net11.0', False),
            ('references/Hexalith.Parties/src-extra/Other.Host', 'net11.0', False),
        ]
        net11_projects = projects
        net10_projects = [(relative, 'net10.0', selected) for relative, _, selected in net11_projects if selected]
        dotnet = shutil.which('dotnet')
        for phase in ('overlay-only', 'hook-only', 'both'):
            environment = os.environ.copy()
            environment.pop('CustomAfterMicrosoftCommonTargets', None)
            if phase != 'overlay-only':
                environment['CustomAfterMicrosoftCommonTargets'] = str(override)
            import_project = str(catalog if phase == 'hook-only' else overlay)

            def evaluate_graph(entry):
                relative, framework, _selected = entry
                directory = self.root / relative
                directory.mkdir(parents=True, exist_ok=True)
                project = directory / (directory.name + '.csproj')
                # The initial catalog import precedes the owner's TargetFramework.
                document = ET.Element('Project', {'Sdk': 'Microsoft.NET.Sdk'})
                ET.SubElement(document, 'Import', {'Project': import_project})
                ET.SubElement(ET.SubElement(document, 'PropertyGroup'), 'TargetFramework').text = framework
                if directory.name == 'Hexalith.Projects.EventStoreExtensions':
                    ET.SubElement(ET.SubElement(document, 'ItemGroup'), 'PackageReference',
                                  {'Include': 'Microsoft.Bcl.Cryptography', 'PrivateAssets': 'all'})
                ET.ElementTree(document).write(project, encoding='utf-8', xml_declaration=True)
                return subprocess.run([dotnet, 'msbuild', str(project), '-nologo',
                                       '-p:ImportDirectoryBuildProps=false', '-p:ImportDirectoryBuildTargets=false',
                                       '-getItem:PackageVersion,PackageReference', '-getProperty:TargetFramework'],
                                      cwd=self.root, env=environment, capture_output=True, text=True, timeout=30)

            for group in (net11_projects, net10_projects):
                with ThreadPoolExecutor(max_workers=min(8, len(group))) as pool:
                    group_results = list(pool.map(evaluate_graph, group))
                for (relative, framework, _selected), result in zip(group, group_results):
                    with self.subTest(phase=phase, project=relative, framework=framework):
                        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                        actual = json.loads(result.stdout)
                        self.assertEqual(framework, actual['Properties']['TargetFramework'])
                        self.assertEqual(expected_versions,
                                         {item['Identity']: item['Version'] for item in actual['Items']['PackageVersion']})
                        self.assertEqual(len(expected_versions), len(actual['Items']['PackageVersion']))
                        references = [item for item in actual['Items']['PackageReference']
                                      if item['Identity'] == 'Microsoft.Bcl.Cryptography']
                        patched = Path(relative).name == 'Hexalith.Projects.EventStoreExtensions'
                        self.assertEqual(['all'] if patched else [], [item.get('PrivateAssets') for item in references])
                        self.assertTrue(all('Version' not in item and 'VersionOverride' not in item for item in references))


if __name__ == '__main__':
    unittest.main()
