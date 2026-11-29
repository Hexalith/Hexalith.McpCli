#!/usr/bin/env python3
"""Verify an exact Contracts artifact in an isolated generic host, including every vector step."""
from __future__ import annotations

import argparse
import base64
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from validate import _load_json, package_identity, shape_coverage, validate_vectors

# Generic test-only sources the isolated host compiles beside the ConformanceHost adapter.
HOST_SOURCES = ('InventoryCoverage*.cs', 'OperationShape.cs')
HOST_SOURCE_EXCLUSIONS = ('InventoryCoverageTests.cs', 'InventoryCoverageContractsAssembly.cs')


def copy_host_sources(core_tests: Path, destination: Path) -> None:
    """Copy the generic inventory gate and the single Operation Shape derivation the adapter compiles."""
    for pattern in HOST_SOURCES:
        for source in core_tests.glob(pattern):
            if source.name not in HOST_SOURCE_EXCLUSIONS:
                shutil.copy2(source, destination / source.name)


def stderr_reports(text: str) -> list[str]:
    """Collect the adapter's non-failing ``reported: …`` stderr lines."""
    return [line.removeprefix('reported: ') for line in text.splitlines() if line.startswith('reported: ')]


def manifest_shapes(manifest: list, package_id: str) -> dict[str, str]:
    """Read one package's operation-to-Operation-Shape map from the adapter's --manifest-catalog document."""
    matching = [item for item in manifest if isinstance(item, dict) and str(item.get('packageId', '')).casefold() == package_id.casefold()]
    if len(matching) != 1:
        raise RuntimeError(f'{package_id}: manifest Catalog must contain exactly one entry for the package; found {len(matching)}.')
    shapes = {item.get('name'): item.get('shape') for item in matching[0].get('operations', [])}
    if not shapes or len(shapes) != len(matching[0]['operations']) or any(
            not isinstance(name, str) or not isinstance(shape, str) or not shape for name, shape in shapes.items()):
        raise RuntimeError(f'{package_id}: manifest Catalog requires unique operations, each with an Operation Shape.')
    return shapes


def resolve_builds_props(repo: Path) -> Path:
    """Use the declared owning catalog, with a sibling fallback for private fixtures."""
    result = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--show-superproject-working-tree'],
                            capture_output=True, text=True, check=False)
    enclosing = result.stdout.strip() if result.returncode == 0 else ''
    workspace = Path(enclosing) if enclosing else repo
    source = workspace / 'references/Hexalith.Builds/Props'
    if enclosing or source.is_dir():
        modules = configparser.ConfigParser()
        if not modules.read(workspace / '.gitmodules') or not any(
                section.startswith('submodule ') and modules[section].get('path') == 'references/Hexalith.Builds'
                for section in modules.sections()):
            raise FileNotFoundError(f'{workspace}/.gitmodules does not declare references/Hexalith.Builds.')
        if not source.is_dir():
            raise FileNotFoundError(f'Root-declared Builds props are unavailable at {source}.')
        return source

    for parent in (repo.parent, repo.parent.parent):
        sibling = parent / 'Hexalith.Builds/Props'
        if sibling.is_dir():
            return sibling
    raise FileNotFoundError(f'Root-declared Builds props are unavailable for {repo}.')


def check_lint(findings: list[dict], accepted: list[dict]) -> None:
    if not isinstance(accepted, list):
        raise RuntimeError('Accepted lint must be an array of objects.')
    expected = set()
    for row in accepted:
        if not isinstance(row, dict) or set(row) != {'operation', 'code', 'property', 'approvalReference'} or any(not isinstance(value, str) or not value.strip() for value in row.values()):
            raise RuntimeError('Accepted lint requires exact operation, code, property and approvalReference.')
        key = (row['operation'], row['code'], row['property'])
        if key in expected:
            raise RuntimeError('Duplicate accepted lint exception.')
        expected.add(key)
    actual = {(row['operation'], row['code'], row.get('property')) for row in findings}
    if actual != expected:
        raise RuntimeError(f'Description lint differs from exact approvals: unapproved={sorted(actual - expected)!r}, stale={sorted(expected - actual)!r}')


def archive_hash(data: bytes) -> str:
    return 'sha512-' + base64.b64encode(hashlib.sha512(data).digest()).decode('ascii')


def read_restored_package(assets: dict, identity: str, library: dict) -> tuple[Path, dict, bytes]:
    """Read the archive once and distinguish its exact hash from NuGet's restore content hash."""
    package_id, version = identity.rsplit('/', 1)
    candidates = [Path(folder) / library['path'] / f'{package_id.lower()}.{version.lower()}.nupkg'
                  for folder in assets['packageFolders']]
    artifact = next((path for path in candidates if path.is_file()), None)
    if artifact is None:
        raise RuntimeError(f'{identity}: exact restored .nupkg is unavailable.')
    normalize = lambda value: value if value.startswith('sha512-') else 'sha512-' + value
    data = artifact.read_bytes()
    digest = archive_hash(data)
    assets_hash = normalize(library.get('sha512', ''))
    metadata = artifact.parent / '.nupkg.metadata'
    # Repository signatures can change raw archive bytes while retaining NuGet's restore content hash.
    content_hash = normalize(_load_json(metadata)['contentHash']) if metadata.exists() else digest
    if content_hash != assets_hash:
        raise RuntimeError(f'{identity}: restored bytes differ from the assets content hash.')
    sidecar = artifact.with_suffix('.nupkg.sha512')
    if digest != content_hash and not sidecar.is_file():
        raise RuntimeError(f'{identity}: independent cached archive hash is required when archive and content hashes differ.')
    if sidecar.exists() and normalize(sidecar.read_text().strip()) != digest:
        raise RuntimeError(f'{identity}: restored bytes differ from the cached archive hash.')
    return artifact, {'id': package_id, 'version': version, 'artifactHash': digest,
                      'assetsHash': assets_hash, 'cacheContentHash': content_hash}, data


def restored_package(assets: dict, identity: str, library: dict) -> tuple[Path, dict]:
    artifact, restored, _ = read_restored_package(assets, identity, library)
    return artifact, restored


def resolved_packages(assets: dict) -> list[dict]:
    """Retain actual restored identities, archive hashes and independently matched restore content hashes."""
    return [restored_package(assets, identity, library)[1]
            for identity, library in sorted(assets['libraries'].items()) if library['type'] == 'package']


def warm_nuget_overlay(repo: Path, overlay: Path, feed: Path, env: dict) -> Path:
    """Offer the warm package cache only as a fallback, excluding IDs that could shadow the feed."""
    overlay.mkdir()
    configured = env.get('NUGET_PACKAGES')
    if not configured:
        result = subprocess.run(['dotnet', 'nuget', 'locals', 'global-packages', '--list', '--force-english-output'],
                                cwd=repo, env=env, capture_output=True, text=True, check=False)
        if result.returncode == 0 and result.stdout.startswith('global-packages: '):
            configured = result.stdout.removeprefix('global-packages: ').strip()
    if not configured or not (warm := repo / configured).is_dir():
        return overlay

    # Use the .nuspec rather than the filename. A version outside the canonical
    # path spelling might alias a different warm entry under NuGet normalization.
    collisions = set()
    for candidate in feed.glob('*.nupkg'):
        package_id, version = (part.casefold() for part in package_identity(candidate))
        package = warm / package_id
        if not package.is_dir():
            continue
        cached = package / version / f'{package_id}.{version}.nupkg'
        canonical = re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:-[a-z0-9-]+(?:\.[a-z0-9-]+)*)?', version)
        if not canonical or not cached.is_file() or archive_hash(cached.read_bytes()) != archive_hash(candidate.read_bytes()):
            collisions.add(package_id)
    if not collisions:
        return warm.resolve()
    if os.name != 'posix':
        return overlay
    for package in warm.iterdir():
        if package.is_dir() and package.name.casefold() not in collisions:
            (overlay / package.name).symlink_to(package.resolve(), target_is_directory=True)
    return overlay


def isolated_nuget_environment(repo: Path, packages: Path, feed: Path, env: dict) -> dict:
    fallback = warm_nuget_overlay(repo, packages.with_name(packages.name + '-fallback'), feed, env)
    return {**env, 'NUGET_PACKAGES': str(packages), 'NUGET_FALLBACK_PACKAGES': str(fallback),
            'RestorePackagesPath': str(packages), 'RestoreFallbackFolders': str(fallback),
            'RestoreAdditionalProjectFallbackFolders': ''}


def verify(repo: Path, artifact: Path, vectors: list[Path], output: Path,
           inventory: Path | None = None, expected_hash: str | None = None, accepted_lint: Path | None = None,
           align_candidate_dependencies: bool = True, expected_inventory_hash: str | None = None,
           expected_vector_hashes: dict[str, str] | None = None) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    # Invalidate stale success before even resolving the new artifact or reading inputs.
    (output / 'artifact.sha512').unlink(missing_ok=True)
    receipt = {'result': 'pending', 'checks': [], 'reported': [],
               'approvalInputs': {'inventory': None, 'acceptedLint': None},
               'evidenceLimit': 'Scripted Gateway replay proves head routing and result parity; it does not prove live authorization or domain effects.'}

    def save():
        (output / 'verification.json').write_text(json.dumps(receipt, indent=2) + '\n')

    def report(items):
        """Record and print each new non-failing report; reports never change the result."""
        for item in items:
            if item not in receipt['reported']:
                receipt['reported'].append(item)
                print(f'reported: {item}', file=sys.stderr)
        save()

    save()

    def run(command, cwd, env, label, expected_exit_codes=(0,)):
        result = subprocess.run(list(map(str, command)), cwd=cwd, env=env, capture_output=True, text=True)
        (output / (label + '.stdout.txt')).write_text(result.stdout)
        (output / (label + '.stderr.txt')).write_text(result.stderr)
        receipt['checks'].append({'label': label, 'command': list(map(str, command)), 'exitCode': result.returncode})
        save()
        if result.returncode not in expected_exit_codes:
            for channel, captured in [('stdout', result.stdout), ('stderr', result.stderr)]:
                if captured:
                    print(f'{label} {channel} (full output retained in {output / (label + "." + channel + ".txt")}):', file=sys.stderr)
                    print(captured[-16000:], end='' if captured.endswith('\n') else '\n', file=sys.stderr)
            raise RuntimeError(f'{label} failed with exit {result.returncode}; see {output}.')
        return result.stdout

    try:
        artifact = artifact.resolve(strict=True)
        original_artifact = artifact
        artifact_bytes = artifact.read_bytes()
        digest = 'sha512-' + base64.b64encode(hashlib.sha512(artifact_bytes).digest()).decode('ascii')
        vector_bytes = {path.resolve(): path.read_bytes() for path in vectors}
        if len(vector_bytes) != len(vectors):
            raise RuntimeError('Duplicate vector paths are not allowed.')
        vector_hashes = {str(path): hashlib.sha256(data).hexdigest() for path, data in vector_bytes.items()}
        input_root = Path(tempfile.mkdtemp(prefix='inputs-', dir=output))
        frozen_feed = input_root / 'artifacts'
        frozen_feed.mkdir(parents=True, exist_ok=True)
        artifact = input_root / 'artifact.nupkg'
        artifact.write_bytes(artifact_bytes)
        package_id, version = package_identity(artifact)
        filename = f'{package_id}.{version}.nupkg'
        if re.fullmatch(r'[A-Za-z0-9_.+-]+', filename) is None or re.match(r'(?i)(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', filename):
            raise RuntimeError('Artifact package identity must form a single safe filename.')
        artifact = artifact.rename(frozen_feed / filename)
        receipt.update(packageId=package_id, version=version, artifactHash=digest,
                       vectors=vector_hashes,
                       artifactSource=str(original_artifact),
                       retainedInputs={'artifact': artifact.relative_to(output).as_posix(), 'vectors': {}})
        save()
        if expected_hash is not None and digest != expected_hash:
            raise RuntimeError('Artifact hash differs from --expected-hash.')
        if expected_vector_hashes is not None and vector_hashes != expected_vector_hashes:
            raise RuntimeError('Vector files differ from approval during snapshot capture.')
        vectors = []
        for index, (source, data) in enumerate(vector_bytes.items()):
            frozen = input_root / 'vectors' / str(index) / source.name
            frozen.parent.mkdir(parents=True, exist_ok=True)
            frozen.write_bytes(data)
            vectors.append(frozen)
            receipt['retainedInputs']['vectors'][str(source)] = frozen.relative_to(output).as_posix()
        # Retain other packages in a local candidate feed, without rereading the selected artifact.
        for source in original_artifact.parent.glob('*.nupkg'):
            if source != original_artifact and source.name.casefold() != artifact.name.casefold():
                (frozen_feed / source.name).write_bytes(source.read_bytes())
        frozen_inputs = {}
        for key, source in [('inventory', inventory), ('acceptedLint', accepted_lint)]:
            if source is not None:
                data = source.read_bytes()
                frozen = output / (key + '.input.json')
                frozen.write_bytes(data)
                frozen_inputs[key] = frozen
                receipt['approvalInputs'][key] = {'path': str(source.resolve()), 'sha256': hashlib.sha256(data).hexdigest(), 'retainedInput': frozen.name}
        save()
        if expected_inventory_hash is not None and receipt['approvalInputs']['inventory']['sha256'] != expected_inventory_hash:
            raise RuntimeError('Inventory bytes differ from the approved inventorySha256 during snapshot capture.')
        with tempfile.TemporaryDirectory(prefix='mcpcli-artifact-') as temporary:
            scratch = Path(temporary) / 'module'
            scratch.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith(('MCPCLI_', 'EVENTSTORE_'))}
            env['MCPCLI_CONFORMANCE_PROFILE_PATH'] = str(scratch / 'profile.json')
            env['NUGET_PACKAGES'] = str(scratch / 'packages')
            env['NUGET_HTTP_CACHE_PATH'] = str(scratch / 'http-cache')
            shutil.copytree(repo / 'src', scratch / 'src', ignore=shutil.ignore_patterns('bin', 'obj', '.git'))
            shutil.copytree(resolve_builds_props(repo), scratch.parent / 'Hexalith.Builds/Props')
            for name in ['Directory.Build.props', 'Directory.Build.targets', 'Directory.Packages.props', 'global.json', '.editorconfig']:
                if (repo / name).exists():
                    shutil.copy2(repo / name, scratch / name)
            # The isolated host selects its own candidate; shipped module references must not leak into its graph.
            tool_project = scratch / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
            tree = ET.parse(tool_project)
            for parent in tree.getroot().iter():
                for item in list(parent):
                    if item.tag == 'PackageReference':
                        metadata = {child.tag.casefold(): child.text or '' for child in item}
                        metadata.update((name.casefold(), value) for name, value in item.attrib.items())
                        if metadata.get('hexalithcontracts', '').casefold() == 'true':
                            parent.remove(item)
            tree.write(tool_project, encoding='unicode')
            # Select the exact candidate dependency versions; record them so this cannot masquerade as shipped enrollment.
            with zipfile.ZipFile(artifact) as archive:
                nuspec = ET.fromstring(archive.read(next(n for n in archive.namelist() if n.endswith('.nuspec'))))
            dependencies = {d.attrib['id']: d.attrib['version'] for d in nuspec.iter() if d.tag.endswith('dependency')}
            receipt['artifactDependencies'] = dependencies
            common = []
            for name, prop in [('Hexalith.EventStore.Contracts', 'HexalithEventStoreVersion'),
                               ('Hexalith.Commons.UniqueIds', 'HexalithCommonsVersion')]:
                if align_candidate_dependencies and name in dependencies:
                    common.append(f'-p:{prop}={dependencies[name]}')
            receipt['candidateDependencyOverrides'] = common
            props = scratch / 'Directory.Packages.props'
            tree = ET.parse(props)
            group = ET.SubElement(tree.getroot(), 'ItemGroup')
            ET.SubElement(group, 'PackageVersion', Remove=package_id)
            ET.SubElement(group, 'PackageVersion', Include=package_id, Version=version)
            tree.write(props, encoding='unicode')
            host = scratch / 'host'
            host.mkdir()
            for source in (repo / 'tests/Hexalith.McpCli.ConformanceHost').glob('*.cs'):
                shutil.copy2(source, host / source.name)
            copy_host_sources(repo / 'tests/Hexalith.McpCli.Core.Tests', host)
            project = ET.Element('Project', Sdk='Microsoft.NET.Sdk')
            group = ET.SubElement(project, 'PropertyGroup')
            for key, value in [('OutputType', 'Exe'), ('IsPackable', 'false'), ('RequireContractsFlag', 'true')]:
                ET.SubElement(group, key).text = value
            group = ET.SubElement(project, 'ItemGroup')
            ET.SubElement(group, 'ProjectReference', Include='../src/Hexalith.McpCli/Hexalith.McpCli.csproj')
            ET.SubElement(group, 'PackageReference', Include=package_id, HexalithContracts='true')
            ET.SubElement(project, 'Import', Project='../src/Hexalith.McpCli/Build/ModuleAssemblyManifest.targets')
            ET.ElementTree(project).write(host / 'ArtifactHost.csproj', encoding='unicode')
            run(['dotnet', 'restore', 'host/ArtifactHost.csproj', *common, f'-p:RestoreAdditionalProjectSources={artifact.parent}'], scratch, env, 'restore')
            receipt['resolvedPackages'] = resolved_packages(_load_json(host / 'obj/project.assets.json'))
            save()
            run(['dotnet', 'build', 'host/ArtifactHost.csproj', '--no-restore', '-c', 'Release', '-m:1', '-warnaserror', *common], scratch, env, 'build')
            cached = scratch / 'packages' / package_id.lower() / version.lower() / (package_id.lower() + '.' + version.lower() + '.nupkg')
            if not cached.exists() or hashlib.sha512(cached.read_bytes()).digest() != hashlib.sha512(artifact.read_bytes()).digest():
                raise RuntimeError('Restored package bytes do not match the supplied artifact.')
            command = ['dotnet', host / 'bin/Release/net11.0/ArtifactHost.dll']
            snapshot = json.loads(run([*command, '--full-catalog'], scratch, env, 'catalog'))
            if snapshot['diagnostics']:
                raise RuntimeError('Catalog diagnostics are not empty.')
            operations = sorted(o['name'] for m in snapshot['modules'] for o in m['operations'])
            receipt['operations'] = operations
            for module in snapshot['modules']:
                run([*command, 'operations', module['name'], '--strict'], scratch, env, 'operations-' + module['name'])
            run([*command, 'modules', '--strict'], scratch, env, 'modules')
            findings = []
            for operation in operations:
                description = json.loads(run([*command, 'describe', operation, '--lint', '--strict'], scratch, env, operation, (0, 1)))
                findings.extend(dict(finding, operation=operation) for finding in description['lintFindings'])
            check_lint(findings, _load_json(frozen_inputs['acceptedLint']) if accepted_lint is not None else [])
            receipt['acceptedLint'] = str(accepted_lint) if accepted_lint is not None else None
            shapes = manifest_shapes(json.loads(run([*command, '--manifest-catalog'], scratch, env, 'manifest-catalog')), package_id)
            reports = []
            findings = validate_vectors(vectors, artifact, (package_id, version), shapes, reports)
            report(reports)
            if findings:
                raise RuntimeError('\n'.join(findings))
            receipt['shapes'] = shape_coverage({_load_json(path)['operation'] for path in vectors}, shapes)
            save()
            if inventory is not None:
                run([*command, '--inventory', frozen_inputs['inventory']], scratch, env, 'inventory')
                report(stderr_reports((output / 'inventory.stderr.txt').read_text()))
            observations = input_root / 'replay-observations'
            receipt['replayObservations'] = observations.relative_to(output).as_posix()
            run([sys.executable, repo / 'tools/conformance-vectors/v1/run_loopback.py', '--host', command[1],
                 '--assets', host / 'obj/project.assets.json', '--artifact', artifact,
                 '--expected-package-id', package_id, '--expected-package-version', version,
                 '--evidence-dir', observations, *vectors], repo, env, 'replay')
        receipt['result'] = 'passed'
        save()
        (output / 'artifact.sha512').write_text(digest + '  ' + artifact.name + '\n')
        print(f'Verified {package_id}@{version}: {len(operations)} operations; complete vector replay passed.')
        return receipt
    except Exception as error:
        (output / 'artifact.sha512').unlink(missing_ok=True)
        receipt['result'] = 'failed'
        receipt['error'] = f'{type(error).__name__}: {error}'
        save()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--inventory', type=Path)
    parser.add_argument('--expected-hash')
    parser.add_argument('--accepted-lint', type=Path)
    parser.add_argument('vectors', nargs='+', type=Path)
    args = parser.parse_args()
    try:
        verify(Path(__file__).resolve().parents[3], args.artifact, [p.resolve() for p in args.vectors],
               args.output.resolve(), args.inventory, args.expected_hash, args.accepted_lint)
    except (RuntimeError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
