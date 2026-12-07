#!/usr/bin/env python3
"""Check every production-enrolled package against its restored artifact, approved vectors and Operation Shape coverage."""
from __future__ import annotations

import argparse
from contextlib import ExitStack, redirect_stdout, redirect_stderr
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from verify_artifact import (Verification, archive_hash, check_host, evidence_directory, evidence_run,
                             read_hashed, read_restored_package, require_evidence_directory, resolved_packages,
                             snapshot_inputs, write_evidence)
from validate import _load_json
from run_loopback import run_catalog

HOST_PROJECT = Path('tests/Hexalith.McpCli.ConformanceHost')


def artifact_for(assets: dict, package_id: str, receipt: dict, reports: list[str] | None = None) -> tuple[Path, dict]:
    """Return the integrity-checked restored package; a receipt version that differs is reported, never failed."""
    artifact, restored, _ = approved_artifact(assets, package_id, receipt, reports)
    return artifact, restored


def approved_artifact(assets: dict, package_id: str, receipt: dict, reports: list[str] | None) -> tuple[Path, dict, bytes]:
    if not isinstance(receipt, dict):
        raise RuntimeError(f'{package_id}: approval receipt must be a JSON object.')
    if receipt.get('status') not in (None, 'approved-published-artifact'):
        raise RuntimeError(f'{package_id}: candidate vectors require published-artifact owner approval.')
    if 'artifactHash' in receipt:
        raise RuntimeError(f'{package_id}: approval receipt must not bind an artifact hash; it binds only the inventory and vector hashes.')
    matches = [(key, library) for key, library in assets['libraries'].items()
               if key.rsplit('/', 1)[0].casefold() == package_id.casefold() and library['type'] == 'package']
    if len(matches) != 1:
        raise RuntimeError(f'{package_id}: expected one exact restored package.')
    identity, library = matches[0]
    version = identity.rsplit('/', 1)[1]
    approved_id = receipt.get('packageId')
    if not isinstance(approved_id, str) or approved_id.casefold() != package_id.casefold():
        raise RuntimeError(f'{package_id}: approval receipt does not match the restored package ID.')
    approved_version = receipt.get('version')
    if not isinstance(approved_version, str) or not approved_version.strip():
        raise RuntimeError(f'{package_id}: approval receipt requires the version its vectors were approved against.')
    if not isinstance(receipt.get('approvalReference'), str) or not receipt['approvalReference'].strip():
        raise RuntimeError(f'{package_id}: missing owning-maintainer approval reference.')
    # Restored-package integrity (assets content hash, cached archive hash) stays the artifact binding.
    artifact, restored, data = read_restored_package(assets, identity, library)
    if approved_version != version and reports is not None:
        reports.append(f'{package_id}: approval receipt version {approved_version} differs from restored package version '
                       f'{version}; reported, not failed.')
    return artifact, restored, data


def vector_paths(directory: Path, receipt: dict) -> list[Path]:
    vectors = sorted(directory.rglob('*.vector.json'))
    expected = receipt.get('vectorFilesSha256')
    if not vectors or not isinstance(expected, dict) or not expected:
        raise RuntimeError('Missing complete approved vector filename/SHA256 map.')
    if {path.relative_to(directory).as_posix() for path in vectors} != set(expected):
        raise RuntimeError('Vector files differ from approval: added, removed or changed vector bytes.')
    return vectors


def approved_vectors(directory: Path, receipt: dict) -> list[Path]:
    vectors = vector_paths(directory, receipt)
    actual = {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in vectors}
    if actual != receipt['vectorFilesSha256']:
        raise RuntimeError('Vector files differ from approval: added, removed or changed vector bytes.')
    return vectors


def approval_directory(modules: Path, package_id: str) -> Path:
    matches = [path for path in modules.iterdir() if path.is_dir() and path.name.casefold() == package_id.casefold()]
    if len(matches) != 1:
        raise RuntimeError(f'{package_id}: expected one approval directory (package IDs are case-insensitive).')
    return matches[0]


def inventory_digest(receipt: dict) -> str:
    expected = receipt.get('inventorySha256')
    if not isinstance(expected, str) or re.fullmatch('[0-9a-f]{64}', expected) is None:
        raise RuntimeError('Approval receipt requires inventorySha256 as a lowercase SHA256 digest.')
    return expected


def approved_inventory(inventory: Path, receipt: dict) -> str:
    expected = inventory_digest(receipt)
    if hashlib.sha256(inventory.read_bytes()).hexdigest() != expected:
        raise RuntimeError('Inventory bytes differ from the approved inventorySha256.')
    return expected


def invalidate_previous_receipts(output: Path, lock_child) -> None:
    """Invalidate ordinary receipts without writing through a rejected child directory."""
    seals = list(output.glob('*/artifact.sha512'))
    receipts = list(output.glob('*/verification.json'))
    valid_parents = set()
    invalid_directory = None
    for parent in sorted({path.parent for path in seals + receipts}):
        try:
            require_evidence_directory(parent)
        except RuntimeError as error:
            if invalid_directory is None:
                invalid_directory = error
        else:
            lock_child(parent)
            valid_parents.add(parent)
    invalidate_children([path for path in seals if path.parent in valid_parents],
                        [path for path in receipts if path.parent in valid_parents])
    if invalid_directory is not None:
        raise invalid_directory


def invalidate_children(seals: list[Path], receipts: list[Path]) -> None:
    """An enrollment preflight must never leave a previous successful child receipt current."""
    for path in seals:
        path.unlink()
    for path in receipts:
        write_evidence(path, (json.dumps({'result': 'invalidated',
            'error': 'Enrollment preflight has not verified this package.'}, indent=2) + '\n').encode())


def required_scope(path: Path, modules: set[str]) -> list[str]:
    document = _load_json(path)
    required = document.get('requiredModules') if isinstance(document, dict) else None
    if not isinstance(required, list) or not required or any(not isinstance(name, str) or not name for name in required) \
            or len(required) != len(set(required)):
        raise RuntimeError(f'{path}: /requiredModules must be a nonempty array of unique module names.')
    return sorted(set(required) - modules)


def production_build(repo: Path) -> tuple[Path, Path, dict[Path, str]]:
    project = repo.resolve() / HOST_PROJECT
    host = project / 'bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'
    assets = project / 'obj/project.assets.json'
    if not host.is_file():
        raise RuntimeError('The already built production ConformanceHost is required.')
    if not assets.is_file():
        raise RuntimeError('Production verification requires the restored ConformanceHost assets.')

    built = {}
    for directory in [project / 'bin', project / 'obj']:
        if directory.resolve() != directory:
            raise RuntimeError('Production verification requires regular built outputs and restored assets.')
        for path in directory.rglob('*'):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise RuntimeError('Production verification requires regular built outputs and restored assets.')
            built[path] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else 'directory'
    return host, assets, built


def require_unchanged_build(repo: Path, before: dict[Path, str]) -> None:
    if production_build(repo)[2] != before:
        raise RuntimeError('Production verification changed the shared build outputs or restored assets.')


def retained_selection(root: Path, receipt: dict) -> tuple[Path, dict[Path, str]]:
    """Make sure all retained evidence is still bound to the checks in the receipt."""
    inputs = receipt['retainedInputs']
    if set(inputs['vectors']) != set(receipt['vectors']):
        raise RuntimeError(f"{receipt['packageId']}: retained vector map differs from recorded verification hashes.")
    vector_hashes = {root / path: receipt['vectors'][source] for source, path in inputs['vectors'].items()}
    for path, digest in vector_hashes.items():
        read_hashed(path, digest, 'vector')
    artifact = root / inputs['artifact']
    if archive_hash(artifact.read_bytes()) != receipt['artifactHash']:
        raise RuntimeError(f'{artifact}: retained artifact bytes differ from recorded verification hash.')
    for kind, details in receipt.get('approvalInputs', {}).items():
        if details is not None:
            read_hashed(root / details['retainedInput'], details['sha256'], kind)
    return artifact, vector_hashes


def production_replay(repo: Path, output: Path, results: list[dict], record_progress=None) -> dict:
    """Exercise all approved vectors together through the real combined manifest."""
    progress = {'result': 'pending', 'phase': 'production-inputs', 'checks': []}

    def save():
        if record_progress is not None:
            record_progress(progress)

    try:
        # The caller supplies the ordinary production Release build. Replay
        # must never change its restore graph, package cache or output bytes.
        host, assets, before = production_build(repo)
        progress['phase'] = 'production-replay'
        save()
        selections = []
        vector_hashes = {}
        for receipt in results:
            artifact, approved = retained_selection(output / receipt['packageId'], receipt)
            vector_hashes.update(approved)
            selections.append((artifact, (receipt['packageId'], receipt['version']), list(approved)))
        with tempfile.TemporaryDirectory(prefix='.production-replay-', dir=output) as directory:
            stdout = Path(directory) / 'production-replay.stdout.txt'
            stderr = Path(directory) / 'production-replay.stderr.txt'
            try:
                with stdout.open('w') as out, stderr.open('w') as errors, redirect_stdout(out), redirect_stderr(errors):
                    try:
                        discovered = run_catalog(host, selections, assets_path=assets,
                                    evidence_dir=output / 'production-observations',
                                    expected_modules={receipt['packageId']: receipt['approvedModule'] for receipt in results},
                                    expected_vector_hashes=vector_hashes)
                    except Exception as error:
                        errors.write(str(error) + '\n')
                        raise
            finally:
                for path in (stdout, stderr):
                    if path.exists():
                        path.replace(output / path.name)
        require_unchanged_build(repo, before)
        progress.update(result='passed', packageCount=len(selections),
                        vectorCount=sum(len(vectors) for _, _, vectors in selections),
                        operationCount=sum(len(result['operations']) for result in results), **discovered)
        save()
        return progress
    except Exception as error:
        progress.update(result='failed', error=str(error))
        save()
        raise


def metadata_object(value: object, field: str) -> dict:
    if not isinstance(value, dict):
        raise RuntimeError(f'ConformanceHost dependency metadata {field} must be a JSON object.')
    return value


def runtime_assemblies(library: dict, identity: str) -> set[str]:
    runtime = metadata_object(library.get('runtime', {}), f'{identity}.runtime')
    return {Path(asset).name for asset in runtime if asset.lower().endswith('.dll')}


def check_package_dependencies(record: Verification, repo: Path, host: Path, package: tuple[str, str], env: dict) -> None:
    """Check static managed references against the package's own resolved runtime closure."""
    deps = metadata_object(_load_json(host.with_suffix('.deps.json')), 'root')
    runtime_target = metadata_object(deps.get('runtimeTarget'), 'runtimeTarget')
    target_name = runtime_target.get('name')
    if not isinstance(target_name, str) or not target_name:
        raise RuntimeError('ConformanceHost dependency metadata runtimeTarget.name must be a nonempty string.')
    targets = metadata_object(deps.get('targets'), 'targets')
    target_libraries = metadata_object(targets.get(target_name), target_name)
    target = {name.casefold(): row for name, row in target_libraries.items()}
    if len(target) != len(target_libraries):
        raise RuntimeError('ConformanceHost dependency metadata contains ambiguous library identities.')
    identity = '/'.join(package).casefold()
    root = metadata_object(target.get(identity), identity)
    assemblies = sorted(runtime_assemblies(root, identity))
    if not assemblies:
        raise RuntimeError(f'{package[0]}: the ConformanceHost resolved no managed runtime assemblies.')

    pending = [identity]
    visited = set()
    provided = set()
    rid_assemblies = set()
    while pending:
        dependency = pending.pop()
        if dependency in visited:
            continue
        visited.add(dependency)
        library = metadata_object(target.get(dependency), dependency)
        provided.update(Path(name).stem.casefold() for name in runtime_assemblies(library, dependency))
        runtime_targets = metadata_object(library.get('runtimeTargets', {}), f'{dependency}.runtimeTargets')
        for asset, value in runtime_targets.items():
            field = f'{dependency}.runtimeTargets[{asset}]'
            metadata = metadata_object(value, field)
            asset_type = metadata.get('assetType')
            if not isinstance(asset_type, str) or not asset_type:
                raise RuntimeError(f'ConformanceHost dependency metadata {field}.assetType must be a nonempty string.')
            if asset_type == 'runtime' and asset.lower().endswith('.dll'):
                local_path = metadata.get('localPath', asset)
                if not isinstance(local_path, str) or not local_path:
                    raise RuntimeError(f'ConformanceHost dependency metadata {field}.localPath must be a nonempty string.')
                relative = Path(local_path)
                if relative.anchor or '..' in relative.parts:
                    raise RuntimeError(f'ConformanceHost dependency metadata {field}.localPath must stay inside the host output.')
                rid_assemblies.add((Path(asset).stem.casefold(), host.parent / relative))
        dependencies = metadata_object(library.get('dependencies', {}), f'{dependency}.dependencies')
        for name, version in dependencies.items():
            if not isinstance(version, str) or not version:
                raise RuntimeError(f'ConformanceHost dependency metadata {dependency}.dependencies[{name}] must be a nonempty version.')
            pending.append(f'{name}/{version}'.casefold())

    report = metadata_object(json.loads(record.run(['dotnet', host, '--assembly-references', *assemblies],
                                                  repo, env, 'assembly-references')), 'assembly report')
    references = metadata_object(report.get('references'), 'assembly report references')
    if references.keys() != set(assemblies) or any(not isinstance(items, list) or
            any(not isinstance(name, str) or not name for name in items) for items in references.values()):
        raise RuntimeError(f'{package[0]}: the ConformanceHost omitted package assembly reference metadata.')
    selected = report.get('selectedAssemblies')
    if not isinstance(selected, list) or not selected or any(not isinstance(path, str) or not Path(path).is_absolute()
                                                             for path in selected):
        raise RuntimeError(f'{package[0]}: the ConformanceHost omitted its selected assembly paths.')
    selected_paths = {Path(path) for path in selected}
    provided.update(name for name, path in rid_assemblies if path in selected_paths)
    missing = sorted(f'{name} -> {reference}' for name, items in references.items()
                     for reference in items if reference.casefold() not in provided)
    if missing:
        raise RuntimeError(f"{package[0]}: managed assembly references outside its resolved package dependencies: "
                           + ', '.join(missing))


def check_package(record: Verification, repo: Path, host: Path, assets: dict, package_id: str, env: dict) -> dict:
    tools = repo / 'tools'
    directory = approval_directory(tools / 'conformance-vectors/v1/current/modules', package_id)
    approval = _load_json(directory / 'approval.json')
    reports = []
    artifact, restored, data = approved_artifact(assets, package_id, approval, reports)
    record.report(reports)
    module = approval.get('module')
    if not isinstance(module, str) or not module or '/' in module or '\\' in module:
        raise RuntimeError(f'{package_id}: receipt requires a canonical module name.')
    vectors = vector_paths(directory, approval)
    vector_hashes = {str((directory / name).resolve()): digest for name, digest in approval['vectorFilesSha256'].items()}
    inventories = tools / 'inventory-coverage/v1'
    inventory_hash = inventory_digest(approval)
    accepted = inventories / (module + '-accepted-lint.json')
    accepted = accepted if accepted.exists() else None
    artifact, vectors, inputs = snapshot_inputs(record, artifact, data, vectors,
        inventories / (module + '-approved.json'), accepted,
        expected_inventory_hash=inventory_hash, expected_vector_hashes=vector_hashes, private_approvals=True)
    package = (package_id, restored['version'])
    receipt = record.receipt
    if (receipt['packageId'].casefold(), receipt['version']) != (package_id.casefold(), restored['version']):
        raise RuntimeError(f'{package_id}: restored package archive identity differs from the ConformanceHost assets.')
    receipt.update(packageId=package_id, approvedModule=module, candidateDependencyOverrides=[])
    check_package_dependencies(record, repo, host, package, env)
    check_host(record, host, repo, env, artifact, package, vectors, inputs, accepted, bind_inputs=True)
    return restored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--local', action='store_true', help='collect available-package evidence; never grants full-v1 acceptance')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[3]
    try:
        output = evidence_directory(repo, args.output)
        with evidence_run(output):
            return check_enrollment(repo, output, args.local)
    except (OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1


def check_enrollment(repo: Path, output: Path, local: bool) -> int:
    # Standalone verification can use the same child destination. Hold its
    # lock through invalidation, replay, and the final parent receipt.
    with ExitStack() as locks:
        locked = set()

        def lock_child(path):
            if path not in locked:
                require_evidence_directory(path)
                locks.enter_context(evidence_run(path))
                locked.add(path)

        return _check_enrollment(repo, output, local, lock_child)


def _check_enrollment(repo, output, local, lock_child):
    observations = output / 'production-observations'
    status = {'result': 'pending', 'fullV1Accepted': False, 'packages': [], 'results': [], 'shapes': [], 'reported': []}
    report = output / 'enrolled.json'

    def save():
        write_evidence(report, (json.dumps(status, indent=2) + '\n').encode())

    save()
    records = []
    checking = None

    def collect(items, echo):
        """Reports never change the exit code; each appears once in enrolled.json and as a stderr line."""
        for item in items:
            if item not in status['reported']:
                status['reported'].append(item)
                if echo:
                    print(f'reported: {item}', file=sys.stderr)

    try:
        invalidate_previous_receipts(output, lock_child)
        require_evidence_directory(observations)
        for stale in observations.glob('*.json'):
            stale.unlink()
        for phase in ['restore', 'build', 'replay']:
            for stream in ['stdout', 'stderr']:
                (output / f'production-{phase}.{stream}.txt').unlink(missing_ok=True)
        required_scope(repo / 'tools/conformance-vectors/v1/v1-scope.json', set())
        project = repo / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
        evaluation = subprocess.run(['dotnet', 'msbuild', str(project), '-p:Configuration=Release', '-getItem:PackageReference'],
                                    cwd=repo, capture_output=True, text=True, check=True)
        packages = [p['Identity'] for p in json.loads(evaluation.stdout)['Items']['PackageReference']
                    if any(name.casefold() == 'hexalithcontracts' and value.casefold() == 'true'
                           for name, value in p.items())]
        status['packages'] = packages
        save()
        if not packages:
            raise RuntimeError('Production manifest has no enrolled Contracts packages.')
        try:
            host, assets_path, before = production_build(repo)
        except (RuntimeError, OSError) as error:
            status['productionReplay'] = {'result': 'failed', 'phase': 'production-inputs', 'checks': [], 'error': str(error)}
            raise
        assets = _load_json(assets_path)
        enrolled_ids = {package.casefold() for package in packages}
        support = {identity: library for identity, library in assets['libraries'].items()
                   if identity.rsplit('/', 1)[0].casefold() not in enrolled_ids}
        restored = resolved_packages({**assets, 'libraries': support})
        results = status['results']
        env = {key: value for key, value in os.environ.items() if not key.startswith(('MCPCLI_', 'EVENTSTORE_'))}
        with tempfile.TemporaryDirectory(prefix='mcpcli-enrolled-') as temporary:
            env['MCPCLI_CONFORMANCE_PROFILE_PATH'] = str(Path(temporary) / 'profile.json')
            for package_id in packages:
                child = output / package_id
                lock_child(child)
                record = Verification(child)
                records.append(record)
                checking = record
                restored.append(check_package(record, repo, host, assets, package_id, env))
                checking = None
                result = record.receipt
                results.append(result)
                status['shapes'].extend(result['shapes'])
                collect(result['reported'], echo=False)
                save()
        restored.sort(key=lambda item: (item['id'], item['version']))
        for record in records:
            record.receipt['resolvedPackages'] = restored
            record.save()
        require_unchanged_build(repo, before)

        def record_production(progress):
            status['productionReplay'] = progress
            save()

        status['productionReplay'] = production_replay(repo, output, results, record_production)
        if status['productionReplay']['result'] != 'passed':
            raise RuntimeError('Production replay must pass before enrolled artifacts are sealed.')
        require_unchanged_build(repo, before)
        collect(status['productionReplay'].get('reported', []), echo=True)
        missing = required_scope(repo / 'tools/conformance-vectors/v1/v1-scope.json', set(status['productionReplay']['modules']))
        status.update(missingRequiredModules=missing, fullV1Accepted=not missing and not local)
        if missing and not local:
            raise RuntimeError('Full-v1 gate: missing required production module(s): ' + ', '.join(missing))
        for record in records:
            retained_selection(record.output, record.receipt)
        for record in records:
            record.seal()
        status['result'] = 'local-only' if local else 'passed'
        save()
        print(f'Validated {len(packages)} enrolled production package(s) covering {len(status["shapes"])} Operation Shape(s); '
              f'{len(status["reported"])} reported; full-v1 acceptance: {status["fullV1Accepted"]}.')
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        for record in records:
            collect(record.receipt['reported'], echo=False)
            if checking is None or record is checking:
                record.fail(error)
        status.update(result='failed', fullV1Accepted=False, error=str(error))
        save()
        if isinstance(error, subprocess.CalledProcessError):
            for captured in [error.stdout, error.stderr]:
                if captured:
                    print(captured[-16000:], file=sys.stderr)
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
