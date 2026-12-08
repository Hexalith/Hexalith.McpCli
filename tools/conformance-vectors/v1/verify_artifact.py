#!/usr/bin/env python3
"""Verify an exact Contracts artifact in an isolated generic host, including every vector step."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import configparser
from contextlib import contextmanager, suppress
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from validate import VectorError, _load_json, package_identity, shape_coverage, validate_vectors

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

    def normalize(value: object, location: str) -> str:
        if not isinstance(value, str):
            raise RuntimeError(f'{location}: expected a string hash.')
        return value if value.startswith('sha512-') else 'sha512-' + value

    data = artifact.read_bytes()
    digest = archive_hash(data)
    assets_hash = normalize(library.get('sha512'), f'project.assets.json library {identity!r} sha512')
    metadata = artifact.parent / '.nupkg.metadata'
    # Repository signatures can change raw archive bytes while retaining NuGet's restore content hash.
    content_hash = digest
    if metadata.exists():
        document = _load_json(metadata)
        value = document.get('contentHash') if isinstance(document, dict) else None
        content_hash = normalize(value, f'{metadata}:/contentHash')
    if content_hash != assets_hash:
        raise RuntimeError(f'{identity}: restored bytes differ from the assets content hash.')
    sidecar = artifact.with_suffix('.nupkg.sha512')
    if digest != content_hash and not sidecar.is_file():
        raise RuntimeError(f'{identity}: independent cached archive hash is required when archive and content hashes differ.')
    if sidecar.exists() and normalize(sidecar.read_text().strip(), str(sidecar)) != digest:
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


def check_post_build_packages(assets_path: Path, restored: list[dict]) -> None:
    """Recheck the recorded NuGet archives before the standalone host runs."""
    assets = _load_json(assets_path)
    invalid_metadata = 'Post-build project.assets.json has invalid package closure metadata.'
    if not isinstance(assets, dict) or any(not isinstance(assets.get(key), dict) for key in ('libraries', 'packageFolders')):
        raise RuntimeError(invalid_metadata)
    for identity, library in assets['libraries'].items():
        if not isinstance(library, dict) or not isinstance(library.get('type'), str):
            raise RuntimeError(invalid_metadata)
        if library['type'] == 'package' and (
                not isinstance(library.get('path'), str) or identity.count('/') != 1 or not all(identity.split('/'))):
            raise RuntimeError(invalid_metadata)
    before = {(item['id'], item['version']): item for item in restored}
    after = {(item['id'], item['version']): item for item in resolved_packages(assets)}
    if before == after:
        return

    def format_identity(identity: tuple[str, str]) -> str:
        label = '/'.join(identity)
        if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.+-]{1,128}', label):
            return label
        return '<invalid identity>'

    groups = []
    for label, identities in [
            ('changed', {key for key in before.keys() & after.keys() if before[key] != after[key]}),
            ('added', after.keys() - before.keys()),
            ('removed', before.keys() - after.keys())]:
        if identities:
            groups.append(f"{label}: {', '.join(format_identity(identity) for identity in sorted(identities))}")
    raise RuntimeError(f"Restored package closure changed after the standalone host build ({'; '.join(groups)}).")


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
    excluded = set()
    for candidate in (path for path in feed.iterdir() if path.is_file() and path.suffix.casefold() == '.nupkg'):
        try:
            package_id, version = (part.casefold() for part in package_identity(candidate))
        except (VectorError, RuntimeError):
            # An unknown feed identity could collide with any cached package.
            return overlay
        if package_id in ('.', '..') or not re.fullmatch(r'[a-z0-9_.-]+', package_id):
            return overlay
        package = warm / package_id
        cached = package / version / f'{package_id}.{version}.nupkg'
        canonical = re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:-[a-z0-9-]+(?:\.[a-z0-9-]+)*)?', version)
        cached_hash = None
        if canonical:
            with suppress(OSError):
                if cached.is_file():
                    cached_hash = archive_hash(cached.read_bytes())
        if cached_hash is None or cached_hash != archive_hash(candidate.read_bytes()):
            excluded.add(package_id)
    if not excluded:
        return warm.resolve()
    if os.name != 'posix':
        return overlay
    for package in warm.iterdir():
        if package.is_dir() and package.name.casefold() not in excluded:
            (overlay / package.name).symlink_to(package.resolve(), target_is_directory=True)
    return overlay


def isolated_nuget_environment(repo: Path, packages: Path, feed: Path, env: dict) -> dict:
    fallback = warm_nuget_overlay(repo, packages.with_name(packages.name + '-fallback'), feed, env)
    return {**env, 'NUGET_PACKAGES': str(packages), 'NUGET_FALLBACK_PACKAGES': str(fallback),
            'RestorePackagesPath': str(packages), 'RestoreFallbackFolders': str(fallback),
            'RestoreAdditionalProjectFallbackFolders': ''}


def evidence_directory(repo: Path, output: Path) -> Path:
    """Keep receipts out of the repository's shared build outputs."""
    root = repo.resolve()
    project_dirs = [root, *root.glob('src/*'), *root.glob('tests/*'), *root.glob('tests/fixtures/*')]
    output = output.resolve()
    if any(output.is_relative_to((project / name).resolve())
           for project in project_dirs if project.is_dir() for name in ('bin', 'obj')):
        raise RuntimeError('Verification evidence must be outside the repository build output (bin and obj) trees.')
    return output


def require_evidence_directory(path: Path) -> None:
    """Reject an evidence child that would send writes through an alias or non-directory."""
    if path.resolve() != path or path.is_symlink() or (path.exists() and not path.is_dir()):
        raise RuntimeError(f'{path}: expected an unlinked evidence directory.')


@contextmanager
def evidence_run(output: Path):
    """Prevent two invocations from invalidating or publishing the same evidence at once."""
    output.mkdir(parents=True, exist_ok=True)
    lock_path = output / '.verification-lock'
    if lock_path.is_symlink():
        raise RuntimeError(f'{lock_path}: expected an unlinked verification lock file.')
    flags = os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(lock_path, flags, 0o600), 'r+b') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError(f'{lock_path}: expected an unlinked verification lock file.')
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError(f'{output}: could not lock verification evidence: {error.strerror}.') from error
        # Closing the descriptor releases the lock even if verification fails.
        yield


def write_evidence(path: Path, data: bytes) -> None:
    """Replace a receipt or diagnostic without following an existing leaf link."""
    handle = tempfile.NamedTemporaryFile(dir=path.parent, prefix='.evidence-', delete=False)
    staged = Path(handle.name)
    try:
        with handle:
            handle.write(data)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


class Verification:
    """Keep diagnostics and retained inputs for one artifact verification."""

    def __init__(self, output: Path):
        require_evidence_directory(output)
        self.output = output
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output / 'artifact.sha512').unlink(missing_ok=True)
        self.receipt = {'result': 'pending', 'checks': [], 'reported': [],
                        'approvalInputs': {'inventory': None, 'acceptedLint': None},
                        'evidenceLimit': 'Scripted Gateway replay proves head routing and result parity; it does not prove live authorization or domain effects.'}
        self.save()

    def save(self):
        write_evidence(self.output / 'verification.json', (json.dumps(self.receipt, indent=2) + '\n').encode())

    def report(self, items):
        for item in items:
            if item not in self.receipt['reported']:
                self.receipt['reported'].append(item)
                print(f'reported: {item}', file=sys.stderr)
        self.save()

    def _record_result(self, command: list[str], result: subprocess.CompletedProcess[str], label: str,
                       expected_exit_codes=(0,), *, input_alias: tuple[Path, Path] | None = None) -> str:
        command = list(map(str, command))
        stdout, stderr = result.stdout, result.stderr
        if input_alias is not None:
            staged, retained = map(str, input_alias)
            stdout, stderr = stdout.replace(staged, retained), stderr.replace(staged, retained)
        write_evidence(self.output / (label + '.stdout.txt'), stdout.encode())
        write_evidence(self.output / (label + '.stderr.txt'), stderr.encode())
        self.receipt['checks'].append({'label': label, 'command': command, 'exitCode': result.returncode})
        self.save()
        if result.returncode not in expected_exit_codes:
            for channel, captured in [('stdout', stdout), ('stderr', stderr)]:
                if captured:
                    print(f'{label} {channel} (full output retained in {self.output / (label + "." + channel + ".txt")}):', file=sys.stderr)
                    print(captured[-16000:], end='' if captured.endswith('\n') else '\n', file=sys.stderr)
            raise RuntimeError(f'{label} failed with exit {result.returncode}; see {self.output}.')
        return stdout

    def run(self, command, cwd, env, label, expected_exit_codes=(0,), *, input_alias: tuple[Path, Path] | None = None):
        command = list(map(str, command))
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
        return self._record_result(command, result, label, expected_exit_codes, input_alias=input_alias)

    def seal(self):
        self.receipt['result'] = 'passed'
        self.save()
        artifact = Path(self.receipt['retainedInputs']['artifact']).name
        write_evidence(self.output / 'artifact.sha512', (self.receipt['artifactHash'] + '  ' + artifact + '\n').encode())

    def fail(self, error):
        (self.output / 'artifact.sha512').unlink(missing_ok=True)
        self.receipt.update(result='failed', error=f'{type(error).__name__}: {error}')
        self.save()


def snapshot_inputs(record: Verification, artifact: Path, artifact_bytes: bytes, vectors: list[Path],
                    inventory: Path | None, accepted_lint: Path | None,
                    expected_hash: str | None = None, expected_inventory_hash: str | None = None,
                    expected_vector_hashes: dict[str, str] | None = None, *, private_approvals: bool = False):
    """Bind the exact input bytes retained for both host checks and replay."""
    output, receipt = record.output, record.receipt
    digest = archive_hash(artifact_bytes)
    vector_paths = [path.resolve() for path in vectors]
    if len(set(vector_paths)) != len(vectors):
        raise RuntimeError('Duplicate vector paths are not allowed.')
    vector_bytes = {path: path.read_bytes() for path in vector_paths}
    vector_hashes = {str(path): hashlib.sha256(data).hexdigest() for path, data in vector_bytes.items()}
    input_root = Path(tempfile.mkdtemp(prefix='inputs-', dir=output))
    frozen_feed = input_root / 'artifacts'
    frozen_feed.mkdir()
    frozen_artifact = input_root / 'artifact.nupkg'
    frozen_artifact.write_bytes(artifact_bytes)
    package_id, version = package_identity(frozen_artifact)
    filename = f'{package_id}.{version}.nupkg'
    if re.fullmatch(r'[A-Za-z0-9_.+-]+', filename) is None or re.match(r'(?i)(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', filename):
        raise RuntimeError('Artifact package identity must form a single safe filename.')
    frozen_artifact = frozen_artifact.rename(frozen_feed / filename)
    receipt.update(packageId=package_id, version=version, artifactHash=digest,
                   vectors=vector_hashes, artifactSource=str(artifact),
                   retainedInputs={'artifact': frozen_artifact.relative_to(output).as_posix(), 'vectors': {}})
    record.save()
    if expected_hash is not None and digest != expected_hash:
        raise RuntimeError('Artifact hash differs from --expected-hash.')
    if expected_vector_hashes is not None and vector_hashes != expected_vector_hashes:
        raise RuntimeError('Vector files differ from approval during snapshot capture.')
    frozen_vectors = []
    for index, (source, data) in enumerate(vector_bytes.items()):
        frozen = input_root / 'vectors' / str(index) / source.name
        frozen.parent.mkdir(parents=True)
        frozen.write_bytes(data)
        frozen_vectors.append(frozen)
        receipt['retainedInputs']['vectors'][str(source)] = frozen.relative_to(output).as_posix()
    frozen_inputs = {}
    for key, source in [('inventory', inventory), ('acceptedLint', accepted_lint)]:
        if source is not None:
            data = source.read_bytes()
            frozen = (input_root if private_approvals else output) / (key + '.input.json')
            write_evidence(frozen, data)
            frozen_inputs[key] = frozen
            receipt['approvalInputs'][key] = {'path': str(source.resolve()), 'sha256': hashlib.sha256(data).hexdigest(),
                                              'retainedInput': frozen.relative_to(output).as_posix()}
    record.save()
    if expected_inventory_hash is not None and receipt['approvalInputs']['inventory']['sha256'] != expected_inventory_hash:
        raise RuntimeError('Inventory bytes differ from the approved inventorySha256 during snapshot capture.')
    return frozen_artifact, frozen_vectors, frozen_inputs


def read_hashed(path: Path, expected: str, kind: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError(f'{path}: retained {kind} bytes differ from recorded verification hash.')
    return data


def retained_vector_hashes(record: Verification) -> dict[Path, str]:
    """Map retained vector paths to digests taken at input capture."""
    receipt = record.receipt
    return {record.output / path: receipt['vectors'][source]
            for source, path in receipt['retainedInputs']['vectors'].items()}


def check_host(record: Verification, host: Path, cwd: Path, env: dict, artifact: Path,
               package: tuple[str, str], vectors: list[Path], inputs: dict[str, Path],
               accepted_lint: Path | None, *, bind_inputs: bool = False) -> None:
    receipt = record.receipt
    command = ['dotnet', host]
    snapshot = json.loads(record.run([*command, '--full-catalog'], cwd, env, 'catalog'))
    if snapshot['diagnostics']:
        raise RuntimeError('Catalog diagnostics are not empty.')
    manifest = json.loads(record.run([*command, '--manifest-catalog'], cwd, env, 'manifest-catalog'))
    shapes = manifest_shapes(manifest, package[0])
    operations = sorted(shapes)
    receipt['operations'] = operations
    scoped = set()
    for module in snapshot['modules']:
        defined = set(shapes).intersection(o['name'] for o in module['operations'])
        if defined:
            scoped.update(defined)
            record.run([*command, 'operations', module['name'], '--strict'], cwd, env, 'operations-' + module['name'])
    if scoped != shapes.keys():
        raise RuntimeError(f'{package[0]}: manifest operations differ from the full Catalog.')
    record.run([*command, 'modules', '--strict'], cwd, env, 'modules')
    findings = []
    if len(operations) <= 1:
        for operation in operations:
            description = json.loads(record.run([*command, 'describe', operation, '--lint', '--strict'], cwd, env, operation, (0, 1)))
            findings.extend(dict(finding, operation=operation) for finding in description['lintFindings'])
    else:
        def describe_operation(operation: str) -> tuple[list[str], subprocess.CompletedProcess[str]]:
            cmd = list(map(str, [*command, 'describe', operation, '--lint', '--strict']))
            return cmd, subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)

        with ThreadPoolExecutor(max_workers=min(8, len(operations))) as pool:
            submitted = [(operation, pool.submit(describe_operation, operation)) for operation in operations]
        first_error = None
        for operation, future in submitted:
            try:
                cmd, completed = future.result()
                description = json.loads(record._record_result(cmd, completed, operation, (0, 1)))
                findings.extend(dict(finding, operation=operation) for finding in description['lintFindings'])
            except Exception as error:
                if first_error is None:
                    first_error = error
        if first_error is not None:
            raise first_error
    accepted = []
    if accepted_lint is not None:
        frozen = inputs['acceptedLint']
        accepted = _load_json(frozen, data=read_hashed(frozen, receipt['approvalInputs']['acceptedLint']['sha256'], 'acceptedLint')) \
            if bind_inputs else _load_json(frozen)
    check_lint(findings, accepted)
    receipt['acceptedLint'] = str(accepted_lint) if accepted_lint is not None else None
    reports = []
    snapshots = {path: read_hashed(path, digest, 'vector') for path, digest in retained_vector_hashes(record).items()}
    findings = validate_vectors(vectors, artifact, package, shapes, reports, snapshots=snapshots)
    record.report(reports)
    if findings:
        raise RuntimeError('\n'.join(findings))
    receipt['shapes'] = shape_coverage({_load_json(path, data=snapshots[path])['operation'] for path in vectors}, shapes)
    record.save()
    if 'inventory' in inputs:
        inventory = inputs['inventory']
        if bind_inputs:
            data = read_hashed(inventory, receipt['approvalInputs']['inventory']['sha256'], 'inventory')
            with tempfile.TemporaryDirectory(prefix='mcpcli-inventory-') as directory:
                checked = Path(directory) / inventory.name
                checked.write_bytes(data)
                record.run([*command, '--inventory', checked], cwd, env, 'inventory', input_alias=(checked, inventory))
        else:
            record.run([*command, '--inventory', inventory], cwd, env, 'inventory')
        record.report(stderr_reports((record.output / 'inventory.stderr.txt').read_text()))


def verify(repo: Path, artifact: Path, vectors: list[Path], output: Path,
           inventory: Path | None = None, expected_hash: str | None = None, accepted_lint: Path | None = None,
           align_candidate_dependencies: bool = True, expected_inventory_hash: str | None = None,
           expected_vector_hashes: dict[str, str] | None = None) -> dict:
    output = evidence_directory(repo, output)
    with evidence_run(output):
        return _verify(repo, artifact, vectors, output, inventory, accepted_lint, expected_hash,
                       align_candidate_dependencies, expected_inventory_hash, expected_vector_hashes)


def _verify(repo, artifact, vectors, output, inventory, accepted_lint, expected_hash,
            align_candidate_dependencies, expected_inventory_hash, expected_vector_hashes):
    record = Verification(output)
    output, receipt = record.output, record.receipt
    try:
        original_artifact = artifact.resolve(strict=True)
        artifact, vectors, frozen_inputs = snapshot_inputs(
            record, original_artifact, original_artifact.read_bytes(), vectors, inventory, accepted_lint,
            expected_hash, expected_inventory_hash, expected_vector_hashes)
        package_id, version = receipt['packageId'], receipt['version']
        # Retain other packages from the local candidate feed for the standalone build.
        for source in original_artifact.parent.glob('*.nupkg'):
            if source != original_artifact and source.name.casefold() != artifact.name.casefold():
                (artifact.parent / source.name).write_bytes(source.read_bytes())
        with tempfile.TemporaryDirectory(prefix='mcpcli-artifact-') as temporary:
            scratch = Path(temporary) / 'module'
            scratch.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith(('MCPCLI_', 'EVENTSTORE_'))}
            env['MCPCLI_CONFORMANCE_PROFILE_PATH'] = str(scratch / 'profile.json')
            env = isolated_nuget_environment(repo, scratch / 'packages', artifact.parent, env)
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
            record.run(['dotnet', 'restore', 'host/ArtifactHost.csproj', *common, f'-p:RestoreAdditionalProjectSources={artifact.parent}'],
                       scratch, env, 'restore')
            assets_path = host / 'obj/project.assets.json'
            receipt['resolvedPackages'] = resolved_packages(_load_json(assets_path))
            record.save()
            record.run(['dotnet', 'build', 'host/ArtifactHost.csproj', '--no-restore', '-c', 'Release', '-warnaserror', *common],
                       scratch, env, 'build')
            restored = [item for item in receipt['resolvedPackages']
                        if item['id'].casefold() == package_id.casefold() and item['version'] == version]
            if len(restored) != 1 or restored[0]['artifactHash'] != receipt['artifactHash']:
                raise RuntimeError('Restored package bytes do not match the supplied artifact.')
            check_post_build_packages(assets_path, receipt['resolvedPackages'])
            binary = host / 'bin/Release/net11.0/ArtifactHost.dll'
            check_host(record, binary, scratch, env, artifact, (package_id, version), vectors, frozen_inputs, accepted_lint)
            observations = artifact.parent.parent / 'replay-observations'
            receipt['replayObservations'] = observations.relative_to(output).as_posix()
            vector_hashes = retained_vector_hashes(record)
            digest_args = [arg for path in vectors for arg in ('--expected-vector-sha256', vector_hashes[path])]
            record.run([sys.executable, repo / 'tools/conformance-vectors/v1/run_loopback.py', '--host', binary,
                        '--assets', assets_path, '--artifact', artifact,
                        '--expected-package-id', package_id, '--expected-package-version', version,
                        '--evidence-dir', observations, *digest_args, *vectors], repo, env, 'replay')
        for path, digest in vector_hashes.items():
            read_hashed(path, digest, 'vector')
        if archive_hash(artifact.read_bytes()) != receipt['artifactHash']:
            raise RuntimeError(f'{artifact}: retained artifact bytes differ from recorded verification hash.')
        record.seal()
        print(f'Verified {package_id}@{version}: {len(receipt["operations"])} operations; complete vector replay passed.')
        return receipt
    except Exception as error:
        record.fail(error)
        raise


def main():
    if sys.argv[1:2] == ['--nuget-fallback-overlay']:
        parser = argparse.ArgumentParser(description='Prepare an isolated NuGet package fallback.')
        parser.add_argument('--nuget-fallback-overlay', type=Path, required=True)
        parser.add_argument('feed', type=Path)
        args = parser.parse_args()
        print(warm_nuget_overlay(Path.cwd(), args.nuget_fallback_overlay, args.feed, os.environ))
        return 0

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
