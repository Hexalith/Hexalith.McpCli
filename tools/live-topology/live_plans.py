#!/usr/bin/env python3
"""Strict, hash-bound companion plans; no domain-specific execution behavior."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import functools
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import zipfile

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from evidence_redaction import sanitized
sys.path.insert(0, str(ROOT / 'tools/conformance-vectors/v1'))
from validate import VectorError, _encode_json, _load_json, shape_coverage, validate_vectors
from check_enrolled import approved_inventory, approved_vectors, approval_directory, artifact_for, required_scope
from run_loopback import HeadProcess, _manifest_operations, _manifest_shapes, _pointer, _preflight_vectors, _steps, _verify_artifact_in_host
from verify_artifact import restored_package

BINDING_KEYS = ('packageId', 'version', 'artifactHash', 'vectorSha256', 'planSha256', 'approvalSha256', 'inventorySha256')
INDEPENDENT_PROOFS_FILE = 'independent-live-proofs-current.json'
INDEPENDENT_PROOF_FIELDS = frozenset({'operation', 'case', 'class', 'method', 'vectorSha256'})
SHA256_PATTERN = re.compile(r'[0-9a-f]{64}\Z')
PLAN_TYPES = jsonschema.Draft202012Validator.TYPE_CHECKER
# Let integral numeric values reach the plan's existing located token checks.
PlanValidator = jsonschema.validators.extend(jsonschema.Draft202012Validator, type_checker=PLAN_TYPES.redefine(
    'integer', lambda checker, value: (isinstance(value, Decimal) and value == value.to_integral_value())
    or PLAN_TYPES.is_type(value, 'integer')))
_ORIGINAL_SUBPROCESS_RUN = subprocess.run


@functools.lru_cache(maxsize=1)
def _plan_validator() -> PlanValidator:
    schema = _load_json(Path(__file__).with_name('live-plan.schema.json'))
    return PlanValidator(schema)


def selection_binding(selection: dict) -> dict:
    return {key: selection[key] for key in BINDING_KEYS}


def declared_phases(selection: dict) -> list[dict]:
    steps = dict(_steps(_load_json(selection['vector'])))
    phases = []
    for action in selection['plan']['actions']:
        call = steps[action['step']] if 'step' in action else action['query']
        for head in ('cli', 'mcp') if call['kind'] == 'query' else ('cli',):
            phases.append({'phase': action.get('step', action.get('label')), 'operation': call['operation'],
                           'kind': call['kind'], 'head': head})
    return phases


def require_phases(selection: dict, phases: list[dict]) -> None:
    expected = declared_phases(selection)
    if len(phases) != len(expected):
        raise VectorError('Semantic receipt omits or duplicates declared phases.')
    for declared, phase in zip(expected, phases):
        if any(phase.get(key) != value for key, value in declared.items()) or phase.get('result') != 'passed' \
                or not phase.get('attempts') or phase['attempts'][-1].get('result') != 'passed' \
                or phase['attempts'][-1].get('exitCode') != 0 \
                or (declared['kind'] == 'command' and len(phase['attempts']) != 1):
            raise VectorError(f"{declared['phase']}: incomplete semantic phase or invalid Command attempt cardinality")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise VectorError('Expected an RFC3339 timestamp string.')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('timezone required')
        return parsed
    except ValueError as error:
        raise VectorError(f'Invalid timestamp {value!r}.') from error


def typed(value: object, kind: str) -> object:
    if not isinstance(value, str) or not value.strip():
        raise VectorError(f'Capture must be a nonempty {kind} string.')
    if kind == 'timestamp':
        timestamp(value)
    return value


def replace(document: dict, path: str, value: object) -> None:
    tokens = path[1:].split('/')
    parent = document
    for token in tokens[:-1]:
        token = token.replace('~1', '/').replace('~0', '~')
        if not isinstance(parent, dict) or token not in parent:
            raise VectorError(f'Binding target does not exist: {path}')
        parent = parent[token]
    key = tokens[-1].replace('~1', '/').replace('~0', '~')
    if not isinstance(parent, dict) or key not in parent:
        raise VectorError(f'Binding target does not exist: {path}')
    parent[key] = value


def resolve(call: dict, bindings: list[dict], values: dict) -> dict:
    result = copy.deepcopy(call)
    for binding in bindings:
        if binding['capture'] not in values:
            raise VectorError(f"Unresolved capture {binding['capture']!r} at {binding['path']}")
        value = values[binding['capture']]
        if 'offsetSeconds' in binding:
            value = (timestamp(value) + timedelta(seconds=float(binding['offsetSeconds']))).isoformat()
        replace(result, binding['path'], value)
    return result


def load_plan(path: Path, vector_path: Path) -> dict:
    plan = _load_json(path)
    errors = sorted(_plan_validator().iter_errors(plan), key=lambda e: str(e.path))
    if errors:
        raise VectorError(f'{path}: /' + '/'.join(map(str, errors[0].path)) + ': ' + errors[0].message)
    vector = _load_json(vector_path)
    if plan['operation'] != vector['operation'] or plan['vectorSha256'] != digest(vector_path):
        raise VectorError(f'{path}: stale vector/Operation binding')
    steps = dict(_steps(vector))
    selected = [action['step'] for action in plan['actions'] if 'step' in action]
    if selected != list(steps):
        raise VectorError(f'{path}: each declared step must appear exactly once, in vector order')
    captures: dict[str, tuple[str, str, str]] = {}
    for index, action in enumerate(plan['actions']):
        location = f'{path}:/actions/{index}'
        call = steps[action['step']] if 'step' in action else action['query']
        for assertion in call['assertions']:
            if assertion['operator'] == 'arrayLength' and (type(assertion['value']) is not int or assertion['value'] < 0):
                raise VectorError(f'{location}: arrayLength requires a nonnegative integer token')
            if assertion['operator'] == 'exists' and type(assertion['value']) is not bool:
                raise VectorError(f'{location}: exists requires a boolean token')
        bound_paths = set()
        for binding in action.get('bindings', []):
            if binding['path'] in bound_paths:
                raise VectorError(f'{location}: duplicate binding target')
            bound_paths.add(binding['path'])
            capture = captures.get(binding['capture'])
            if capture is None:
                raise VectorError(f'{location}: unresolved capture {binding["capture"]}')
            if binding['path'] == '/envelope/cursor':
                if capture[0] != 'string' or capture[2] != '/paging/nextCursor':
                    raise VectorError(f'{location}: cursor must bind a captured returned cursor')
            elif binding['path'] in ('/payload/From', '/payload/To') and 'query' in action:
                if capture[0] != 'timestamp':
                    raise VectorError(f'{location}: time binding requires a timestamp capture')
            else:
                raise VectorError(f'{location}: unsupported or static binding target {binding["path"]}')
            if 'step' in action:
                present, original = _pointer(call, binding['path'])
                if not present or not isinstance(original, str) or not original.startswith('scripted-'):
                    raise VectorError(f'{location}: cannot weaken static vector inputs')
        for capture in action.get('captures', []):
            if capture['name'] in captures:
                raise VectorError(f'{location}: duplicate capture {capture["name"]}')
            captures[capture['name']] = (capture['type'], action.get('step', action.get('label')), capture['path'])
        replacements = set()
        for binding in action.get('assertionBindings', []):
            assertion_index = binding['index']
            if type(assertion_index) is not int or assertion_index < 0:
                raise VectorError(f'{location}: assertionBindings index requires a nonnegative integer token')
            if assertion_index >= len(call['assertions']) or assertion_index in replacements:
                raise VectorError(f'{location}: invalid or duplicate assertion selector')
            replacements.add(assertion_index)
            assertion = call['assertions'][assertion_index]
            capture = captures.get(binding['capture'])
            if assertion['operator'] != 'equals' or assertion['path'] != '/paging/nextCursor' \
                    or not isinstance(assertion['value'], str) or not assertion['value'].startswith('scripted-') \
                    or capture != ('string', action.get('step'), assertion['path']):
                raise VectorError(f'{location}: cannot weaken static vector assertions')
        for assertion_index, assertion in enumerate(call['assertions']):
            if isinstance(assertion['value'], str) and assertion['value'].startswith('scripted-') \
                    and assertion_index not in replacements:
                raise VectorError(f'{location}: scripted assertion must bind a real capture')
        if isinstance(call['envelope'].get('cursor'), str) and call['envelope']['cursor'].startswith('scripted-') \
                and '/envelope/cursor' not in bound_paths:
            raise VectorError(f'{location}: scripted cursor input has no live binding')
        if call['kind'] == 'command':
            following = plan['actions'][index + 1] if index + 1 < len(plan['actions']) else {}
            assertions = following.get('query', {}).get('assertions', [])
            if not any(assertion['path'].startswith('/document/') and
                       (assertion['operator'] != 'exists' or assertion['value'] is True) for assertion in assertions):
                raise VectorError(f'{location}: each Command needs an explicit persisted read barrier with document assertions')
    return plan


def validate_call(head: HeadProcess, call: dict) -> None:
    """Run resolved calls through the production Core without contacting a Gateway."""
    with tempfile.TemporaryDirectory(prefix='mcpcli-live-core-') as directory:
        path = Path(directory) / 'call.json'
        path.write_text(_encode_json({'prerequisites': [], 'invocation': call, 'postconditions': []}))
        command = head._base() + ['--validate-vectors', str(path)]
        process = subprocess.run(command, env=head.env,
                                 capture_output=True, text=True, timeout=head.timeout, check=False)
        def sanitize(value: str) -> str:
            return sanitized(value, environment=head.env, marker='<redacted>')
        diagnostic = json.dumps({'command': [sanitize(argument) for argument in command],
                                 'exitCode': process.returncode, 'stdout': sanitize(process.stdout),
                                 'stderr': sanitize(process.stderr)})
        try:
            result = json.loads(process.stdout)
        except ValueError as error:
            raise VectorError(f"{call['operation']}: Core live-call validation returned no valid document. {diagnostic}") from error
        if not isinstance(result, dict):
            raise VectorError(f"{call['operation']}: Core live-call validation returned no valid document. {diagnostic}")
        if process.returncode or result.get('findings') or not isinstance(result.get('requests'), list) \
                or len(result['requests']) != 1:
            raise VectorError(f"{call['operation']}: resolved Core compatibility failed: {sanitize(str(result.get('findings')))}; {diagnostic}")


_ORIGINAL_VALIDATE_CALL = validate_call


def validate_calls(head: HeadProcess, calls: list[dict]) -> None:
    """Validate one or more resolved calls through production Core in a single host invocation."""
    if not calls:
        return
    if validate_call is not _ORIGINAL_VALIDATE_CALL:
        for call in calls:
            validate_call(head, call)
        return
    if len(calls) == 1:
        validate_call(head, calls[0])
        return
    with tempfile.TemporaryDirectory(prefix='mcpcli-live-core-') as directory:
        paths = []
        for index, call in enumerate(calls):
            path = Path(directory) / f'call-{index:04d}.json'
            path.write_text(_encode_json({'prerequisites': [], 'invocation': call, 'postconditions': []}))
            paths.append(path)
        command = head._base() + ['--validate-vectors', *[str(path) for path in paths]]
        process = subprocess.run(command, env=head.env,
                                 capture_output=True, text=True, timeout=head.timeout, check=False)

        def sanitize(value: str) -> str:
            return sanitized(value, environment=head.env, marker='<redacted>')

        diagnostic = json.dumps({'command': [sanitize(argument) for argument in command],
                                 'exitCode': process.returncode, 'stdout': sanitize(process.stdout),
                                 'stderr': sanitize(process.stderr)})
        label = ', '.join(dict.fromkeys(call['operation'] for call in calls))
        try:
            result = json.loads(process.stdout)
        except ValueError as error:
            raise VectorError(f"{label}: Core live-call validation returned no valid document. {diagnostic}") from error
        if not isinstance(result, dict):
            raise VectorError(f"{label}: Core live-call validation returned no valid document. {diagnostic}")
        if process.returncode or result.get('findings') or not isinstance(result.get('requests'), list) \
                or len(result['requests']) != len(calls):
            raise VectorError(f"{label}: resolved Core compatibility failed: {sanitize(str(result.get('findings')))}; {diagnostic}")


def check_dependencies(assets: dict, policy: dict) -> None:
    """Require the reviewed exact production closure, including the Gateway client."""
    expected = {}
    for packages in (policy['baselinePackages'], policy['modules']):
        for name, version in packages.items():
            if name.casefold() in expected:
                raise VectorError(f'Production dependency policy has duplicate package {name}.')
            expected[name.casefold()] = version
    actual = {}
    for identity, library in assets['libraries'].items():
        if library['type'] != 'package':
            continue
        name, version = identity.rsplit('/', 1)
        if name.casefold() in actual:
            raise VectorError(f'Restored production dependency closure has duplicate package {name}.')
        actual[name.casefold()] = version
    if actual != expected:
        differences = {name: {'approved': expected.get(name), 'restored': actual.get(name)}
                       for name in sorted(actual.keys() | expected.keys()) if actual.get(name) != expected.get(name)}
        raise VectorError('Restored production dependency closure differs from tools/dependency-policy.json: ' + json.dumps(differences))


@functools.lru_cache(maxsize=1)
def _installed_runtime_assemblies() -> tuple[tuple[str, str, frozenset[str]], ...]:
    installed = subprocess.run(['dotnet', '--list-runtimes'], capture_output=True, text=True, timeout=30, check=True)
    runtimes = []
    for line in installed.stdout.splitlines():
        name, version, location = line.split(maxsplit=2)
        assemblies = frozenset(path.name for path in (Path(location.strip('[]')) / version).glob('*.dll'))
        runtimes.append((name, version, assemblies))
    return tuple(runtimes)


def shared_runtime_assemblies(host: Path) -> set[str]:
    """Only declared installed shared frameworks may supply absent private assemblies."""
    options = _load_json(host.with_suffix('.runtimeconfig.json'))['runtimeOptions']
    frameworks = options.get('frameworks', []) + ([options['framework']] if 'framework' in options else [])
    names = set()
    for name, version, assemblies in _installed_runtime_assemblies():
        if any(name == framework['name'] and version.split('.')[:2] == framework['version'].split('.')[:2]
               for framework in frameworks):
            names.update(assemblies)
    return names


def check_adapter_dependencies(host: Path, assets: dict) -> None:
    """Bind executable metadata and private package runtime DLLs, including RID assets, to the approved restore; satellite resources are not compared."""
    deps = _load_json(host.with_suffix('.deps.json'))
    actual = {identity: value for identity, value in deps['libraries'].items() if value['type'] == 'package'}
    expected = {identity: value for identity, value in assets['libraries'].items() if value['type'] == 'package'}
    if set(actual) - set(expected):
        raise VectorError(f'{host}: executable dependency identities differ from the approved production closure')
    target_name = deps['runtimeTarget']['name']
    target = deps['targets'][target_name]
    versions = {identity.rsplit('/', 1)[0].casefold(): identity.rsplit('/', 1)[1] for identity in expected}
    for entry in target.values():
        for name, version in entry.get('dependencies', {}).items():
            if name.casefold() in versions and version != versions[name.casefold()]:
                raise VectorError(f'{host}: executable dependency reference differs from production restore: {name}@{version}')
    restored_target = assets['targets'].get(target_name, assets['targets'].get(target_name.split('/')[0]))
    if restored_target is None:
        # Modern NuGet assets use the short TFM; executable deps retain the framework moniker.
        moniker = re.fullmatch(r'\.NETCoreApp,Version=v([0-9]+\.[0-9]+)(/[^/]+)?', target_name)
        if moniker:
            tfm = 'net' + moniker[1]
            restored_target = assets['targets'].get(tfm + (moniker[2] or ''), assets['targets'].get(tfm))
    if restored_target is None:
        raise VectorError(f'{host}: executable runtime target differs from production restore')
    shared = shared_runtime_assemblies(host)
    for identity, library in expected.items():
        runtime = {asset for asset in restored_target.get(identity, {}).get('runtime', {}) if asset.endswith('.dll')}
        if identity not in actual:
            if any((host.parent / Path(asset).name).exists() or Path(asset).name not in shared for asset in runtime):
                raise VectorError(f'{host}: executable dependency identity is missing: {identity}')
            continue
        if actual[identity].get('sha512') != 'sha512-' + library['sha512'].removeprefix('sha512-'):
            raise VectorError(f'{host}: executable dependency content hash differs: {identity}')
        selected = {asset for asset in target.get(identity, {}).get('runtime', {}) if asset.endswith('.dll')}
        if selected - runtime or any(asset not in selected and
                                    ((host.parent / Path(asset).name).exists() or Path(asset).name not in shared)
                                    for asset in runtime):
            raise VectorError(f'{host}: executable dependency runtime assets differ: {identity}')
        artifact, _ = restored_package(assets, identity, library)
        with zipfile.ZipFile(artifact) as archive:
            # RID-specific runtime assets may legitimately be absent on another OS.
            rid_assets = target.get(identity, {}).get('runtimeTargets', {})
            restored_rid = restored_target.get(identity, {}).get('runtimeTargets', {})
            ordinary_names = {Path(asset).name for asset in selected}
            flattened = {}
            for asset, metadata in rid_assets.items():
                if asset not in restored_rid or any(metadata.get(key) != restored_rid[asset].get(key)
                                                    for key in ('rid', 'assetType')):
                    raise VectorError(f'{host}: executable RID runtime asset differs: {identity}: {asset}')
                if metadata.get('assetType') == 'runtime' and asset.endswith('.dll'):
                    output = host.parent / asset
                    if output.exists() and (not output.is_file() or output.read_bytes() != archive.read(asset)):
                        raise VectorError(f'{output}: private runtime DLL bytes differ from restored package {identity}')
                    if output.name not in ordinary_names:
                        flattened.setdefault(output.name, []).append(asset)
            for asset, metadata in restored_rid.items():
                if asset in rid_assets or metadata.get('assetType') != 'runtime' or not asset.endswith('.dll'):
                    continue
                output = host.parent / asset
                if output.exists() or (output.name not in ordinary_names and output.name not in flattened
                                       and (host.parent / output.name).exists()):
                    raise VectorError(f'{host}: present executable RID runtime asset is undeclared: {identity}: {asset}')
            # Several declared RIDs may provide the same basename. A flat, RID-only
            # copy must match one of those assets even if its nested copy also exists.
            for filename, candidates in flattened.items():
                output = host.parent / filename
                if not output.exists():
                    continue
                content = output.read_bytes() if output.is_file() else None
                if not any(content == archive.read(asset) for asset in candidates):
                    raise VectorError(f'{output}: private runtime DLL bytes differ from restored package {identity}')
            for asset in selected:
                output = host.parent / Path(asset).name
                if not output.exists() and output.name in shared:
                    continue
                if not output.is_file() or asset not in archive.namelist() or output.read_bytes() != archive.read(asset):
                    raise VectorError(f'{output}: private runtime DLL bytes differ from restored package {identity}')


def freeze_input(source: Path, target: Path, expected_hash: str | None = None) -> Path:
    """Capture execution bytes once; validate the captured bytes against approval."""
    target.parent.mkdir(parents=True, exist_ok=True)
    content = source.read_bytes()
    if expected_hash is not None and hashlib.sha256(content).hexdigest() != expected_hash:
        raise VectorError(f'{source}: input changed after approval preflight')
    target.write_bytes(content)
    return target


def execution_selection(selections: list[dict], operation: str | None) -> list[dict]:
    """Full-lane preflight validates every call; a child validates its selected calls."""
    if operation is None:
        return selections
    selected = [item for item in selections if item['operation'] == operation]
    if len(selected) != 1:
        raise VectorError('Exactly one approved Operation must be selected.')
    return selected


def plan_operations(directory: Path) -> set[str]:
    """The Operations that have a companion live plan."""
    return {path.name.removesuffix('.json') for path in directory.glob('*.json')}


def _ci_independent_cases() -> tuple[tuple[str, str, str], ...]:
    directory = str(Path(__file__).resolve().parent)
    if directory not in sys.path:
        sys.path.insert(0, directory)
    import ci
    return ci.INDEPENDENT_CASES


def load_independent_proofs(
    path: Path,
    frozen_target: Path | None = None,
    *,
    plans: set[str] | None = None,
    independent_cases: tuple[tuple[str, str, str], ...] | None = None,
) -> dict[str, dict]:
    """Freeze and validate declarative independent live proof bindings."""
    if path.is_symlink() or not path.is_file():
        raise VectorError(f'{path}: missing or non-regular independent live proofs manifest.')
    source = freeze_input(path, frozen_target) if frozen_target is not None else path
    document = _load_json(source)
    if not isinstance(document, dict) or set(document) != {'schemaVersion', 'proofs'}:
        raise VectorError(f'{path}: independent live proofs manifest must contain exact keys schemaVersion and proofs.')
    if type(document['schemaVersion']) is not int or document['schemaVersion'] != 1:
        raise VectorError(f'{path}: unsupported independent live proofs schemaVersion {document["schemaVersion"]!r}.')
    entries = document['proofs']
    if not isinstance(entries, list):
        raise VectorError(f'{path}: proofs must be a JSON array.')
    allowed_cases = set(_ci_independent_cases() if independent_cases is None else independent_cases)
    proofs: dict[str, dict] = {}
    for index, entry in enumerate(entries):
        location = f'{path}:/proofs/{index}'
        if not isinstance(entry, dict) or set(entry) != INDEPENDENT_PROOF_FIELDS:
            raise VectorError(f'{location}: independent proof must contain exact keys {sorted(INDEPENDENT_PROOF_FIELDS)}.')
        for field in ('operation', 'case', 'class', 'method', 'vectorSha256'):
            value = entry[field]
            if not isinstance(value, str) or not value or value.strip() != value:
                raise VectorError(f'{location}/{field}: must be a nonempty trimmed string.')
        if SHA256_PATTERN.fullmatch(entry['vectorSha256']) is None:
            raise VectorError(f'{location}/vectorSha256: must be 64 lowercase hexadecimal characters.')
        operation = entry['operation']
        if operation in proofs:
            raise VectorError(f"{location}: duplicate independent proof for operation '{operation}'.")
        case_identity = (entry['case'], entry['class'], entry['method'])
        if case_identity not in allowed_cases:
            raise VectorError(
                f"{location}: independent proof for '{operation}' references unknown CI independent case "
                f"{entry['case']!r} ({entry['class']}.{entry['method']})."
            )
        if plans is not None and operation in plans:
            raise VectorError(
                f"{location}: independent proof for '{operation}' overlaps with a companion plan in plans-current/."
            )
        proofs[operation] = entry
    return proofs


def require_live_kinds(module: str, operations: dict[str, str], planned: set[str]) -> None:
    """Each Operation kind a module declares needs at least one approved vector with a companion plan."""
    for kind in sorted(set(operations.values())):
        if not any(operations[name] == kind for name in planned if name in operations):
            raise VectorError(f"{module}: Operation kind '{kind}' has no approved live vector with a companion plan.")


def require_live_shapes(module: str, expected_shapes: dict[str, str], live_covered: set[str]) -> None:
    """Each Operation Shape a module declares needs a live companion plan or a verified independent live proof."""
    uncovered = [
        f"{module}: Operation Shape '{group['shape']}' has no live companion plan or independent proof "
        f"(operations: {', '.join(group['operations'])})."
        for group in shape_coverage(live_covered, expected_shapes)
        if not group['vectors']
    ]
    if uncovered:
        raise VectorError('\n'.join(uncovered))


def require_plans_have_vectors(plans: set[str], approved: set[str]) -> None:
    """A companion plan is only meaningful beside an approved vector for the same Operation."""
    orphans = sorted(plans - approved)
    if orphans:
        raise VectorError('Live plan(s) without an approved vector: ' + ', '.join(orphans) + '.')


def require_independent_proofs_have_vectors(independent_proofs: dict[str, dict], approved: set[str]) -> None:
    """An independent live proof binding must refer to an approved vector in the enrolled cohort."""
    orphans = sorted(set(independent_proofs) - approved)
    if orphans:
        raise VectorError('Independent live proof(s) without an approved vector: ' + ', '.join(orphans) + '.')


@functools.lru_cache(maxsize=4)
def _cached_enrolled_packages(project: str, key: tuple[tuple[str, str | None], ...]) -> tuple[str, ...]:
    evaluated = subprocess.run(['dotnet', 'msbuild', project, '-p:Configuration=Release', '-getItem:PackageReference'],
                               capture_output=True, text=True, timeout=60, check=True)
    return tuple(p['Identity'] for p in json.loads(evaluated.stdout)['Items']['PackageReference']
                 if any(k.casefold() == 'hexalithcontracts' and v.casefold() == 'true' for k, v in p.items()))


def _enrolled_packages(project: Path, repo: Path) -> list[str]:
    if subprocess.run is not _ORIGINAL_SUBPROCESS_RUN:
        evaluated = subprocess.run(['dotnet', 'msbuild', str(project), '-p:Configuration=Release', '-getItem:PackageReference'],
                                   capture_output=True, text=True, timeout=60, check=True)
        return [p['Identity'] for p in json.loads(evaluated.stdout)['Items']['PackageReference']
                if any(k.casefold() == 'hexalithcontracts' and v.casefold() == 'true' for k, v in p.items())]
    inputs = (
        project,
        repo / 'Directory.Build.props',
        repo / 'Directory.Build.targets',
        repo / 'references/Hexalith.Builds/Props/Directory.Packages.props',
    )
    key = tuple((str(path), digest(path) if path.is_file() else None) for path in inputs)
    return list(_cached_enrolled_packages(str(project.resolve()), key))


def preflight(host: Path, output: Path, repo: Path = ROOT, *, operation: str | None = None,
              reports: list[str] | None = None) -> list[dict]:
    """Recheck the enrollment, approvals, inventories, Operation Shape live coverage, independent proofs and plans.

    Live selections are the approved vectors that have a companion plan; a vector without one stays loopback-only
    unless covered by a verified independent live proof binding.
    Non-failing reports, such as a version difference or an uninventoried operation, are appended to ``reports``.
    """
    reported: list[str] = [] if reports is None else reports

    def report(items) -> None:
        for item in items:
            if item not in reported:
                reported.append(item)

    output.mkdir(parents=True, exist_ok=True)
    project = repo / 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
    packages = _enrolled_packages(project, repo)
    if not packages or len(set(packages)) != len(packages):
        raise VectorError('Production enrollment is empty or duplicated.')
    assets = _load_json(project.parent / 'obj/project.assets.json')
    check_dependencies(assets, _load_json(repo / 'tools/dependency-policy.json'))
    check_adapter_dependencies(host, assets)
    selections, catalog, modules, approved_operations = [], {}, set(), set()
    plans_directory = repo / 'tools/live-topology/plans-current'
    plans = plan_operations(plans_directory)
    independent_proofs = load_independent_proofs(
        repo / 'tools/live-topology' / INDEPENDENT_PROOFS_FILE,
        output / 'inputs' / INDEPENDENT_PROOFS_FILE,
        plans=plans,
    )
    with tempfile.TemporaryDirectory(prefix='mcpcli-live-preflight-') as home:
        head = HeadProcess(host, home, 30)
        if {entry['packageId'] for entry in head._manifest_catalog()} != set(packages):
            raise VectorError('Adapter manifest differs from production enrollment.')

        def run_inventory_check(package_id: str, inventory_path: Path) -> list[str]:
            inventory_check = subprocess.run(head._base() + ['--inventory', str(inventory_path)], env=head.env,
                                             capture_output=True, text=True, timeout=30, check=False)
            if inventory_check.returncode or json.loads(inventory_check.stdout):
                raise VectorError(f'{package_id}: inventory coverage failed (exit {inventory_check.returncode}); '
                                  f'stdout: {inventory_check.stdout!r}; stderr: {inventory_check.stderr!r}')
            return [line.removeprefix('reported: ') for line in inventory_check.stderr.splitlines()
                    if line.startswith('reported: ')]

        parallel_inventory = subprocess.run is _ORIGINAL_SUBPROCESS_RUN and len(packages) > 1
        package_records = []
        for package in packages:
            directory = approval_directory(repo / 'tools/conformance-vectors/v1/current/modules', package)
            receipt_path = freeze_input(directory / 'approval.json', output / 'inputs' / package / 'approval.json')
            receipt = _load_json(receipt_path)
            receipt_reports: list[str] = []
            artifact, restored = artifact_for(assets, package, receipt, receipt_reports)
            vectors = approved_vectors(directory, receipt)
            vectors = [freeze_input(source, output / 'inputs' / package / source.relative_to(directory),
                                    receipt['vectorFilesSha256'][source.relative_to(directory).as_posix()])
                       for source in vectors]
            inventory_source = repo / 'tools/inventory-coverage/v1' / (receipt['module'] + '-approved.json')
            inventory = freeze_input(inventory_source, output / 'inputs' / package / 'inventory.json', receipt['inventorySha256'])
            approved_inventory(inventory, receipt)
            _verify_artifact_in_host(host, artifact, (package, restored['version']))
            operations = _manifest_operations(head, package)
            shapes = _manifest_shapes(head, package)
            vector_reports: list[str] = []
            findings = validate_vectors(vectors, artifact, (package, restored['version']), shapes,
                                        vector_reports)
            if findings:
                raise VectorError('\n'.join(findings))
            if not parallel_inventory:
                report(receipt_reports)
                report(vector_reports)
                report(run_inventory_check(package, inventory))
            package_records.append((package, receipt_path, receipt, restored, vectors, inventory,
                                    operations, shapes, receipt_reports, vector_reports))

        if parallel_inventory:
            with ThreadPoolExecutor(max_workers=len(package_records)) as pool:
                inventory_results = list(pool.map(lambda item: run_inventory_check(item[0], item[5]), package_records))
            for (_, _, _, _, _, _, _, _, receipt_reports, vector_reports), inv_reports in zip(package_records, inventory_results):
                report(receipt_reports)
                report(vector_reports)
                report(inv_reports)

        for package, receipt_path, receipt, restored, vectors, inventory, operations, shapes, _, _ in package_records:
            for catalog_operation, kind in operations.items():
                if catalog_operation in catalog or catalog_operation.split('.')[0] != receipt['module']:
                    raise VectorError('Duplicate or mismatched owning Catalog Operation.')
                catalog[catalog_operation] = 'write' if kind == 'command' else 'read'
            modules.add(receipt['module'])
            planned = set()
            module_vector_digests: dict[str, str] = {}
            for source in vectors:
                vector = _load_json(source)
                vector_operation = vector['operation']
                approved_operations.add(vector_operation)
                module_vector_digests[vector_operation] = digest(source)
                if vector_operation not in plans:
                    continue  # Loopback-only: an approved vector without a companion plan has no live case.
                planned.add(vector_operation)
                plan_path = freeze_input(plans_directory / (vector_operation + '.json'),
                                         output / 'inputs' / package / 'plans' / (vector_operation + '.json'))
                plan = load_plan(plan_path, source)
                selections.append({'operation': vector_operation, 'vector': source, 'planPath': plan_path,
                                   'plan': plan, 'packageId': package, 'version': restored['version'],
                                   'artifactHash': restored['artifactHash'], 'inventorySha256': digest(inventory),
                                   'approvalSha256': digest(receipt_path),
                                   'vectorSha256': digest(source), 'planSha256': digest(plan_path)})
            module_independent_proofs: set[str] = set()
            for proof_operation, proof in independent_proofs.items():
                if proof_operation in module_vector_digests:
                    if proof['vectorSha256'] != module_vector_digests[proof_operation]:
                        raise VectorError(
                            f"Independent live proof for '{proof_operation}' vectorSha256 {proof['vectorSha256']!r} "
                            f"does not match approved vector digest {module_vector_digests[proof_operation]!r}."
                        )
                    module_independent_proofs.add(proof_operation)
            require_live_kinds(receipt['module'], operations, planned)
            require_live_shapes(receipt['module'], shapes, planned | module_independent_proofs)
        if required_scope(repo / 'tools/conformance-vectors/v1/v1-scope.json', modules):
            raise VectorError('Full v1 scope is missing required modules.')
        sorted_modules = sorted(modules)
        discovery_commands = [['modules', '--strict'], *(['operations', module, '--strict'] for module in sorted_modules)]
        with ThreadPoolExecutor(max_workers=len(discovery_commands)) as pool:
            discovery_results = list(pool.map(head.cli, discovery_commands))
        exit_code, discovered = discovery_results[0]
        if exit_code or {m['name'] for m in discovered['modules']} != modules:
            raise VectorError('Complete production Catalog differs from approved modules.')
        found = {}
        for exit_code, document in discovery_results[1:]:
            if exit_code:
                raise VectorError('Complete production Catalog discovery failed.')
            found.update({op['name']: op['kind'] for op in document['operations']})
        if found != catalog:
            raise VectorError('Complete production Catalog discovery differs from the flagged package manifests.')
        require_plans_have_vectors(plans, approved_operations)
        require_independent_proofs_have_vectors(independent_proofs, approved_operations)
        selected = execution_selection(selections, operation)
        _preflight_vectors(head, [item['vector'] for item in selected], catalog, output / 'core-preflight.json')

        def resolve_selected_item(item: dict) -> list[dict]:
            values = {}
            steps = dict(_steps(_load_json(item['vector'])))
            resolved_calls = []
            for action in item['plan']['actions']:
                call = steps[action['step']] if 'step' in action else action['query']
                resolved = resolve(call, action.get('bindings', []), values)
                if catalog.get(resolved['operation']) != ('write' if resolved['kind'] == 'command' else 'read'):
                    raise VectorError('Plan call is absent from the production Catalog.')
                resolved_calls.append(resolved)
                for capture in action.get('captures', []):
                    values[capture['name']] = '2026-01-01T00:00:00+00:00' if capture['type'] == 'timestamp' else 'live-preflight-cursor'
            return resolved_calls

        if validate_call is _ORIGINAL_VALIDATE_CALL:
            all_resolved = [call for item in selected for call in resolve_selected_item(item)]
            validate_calls(head, all_resolved)
        else:
            failed = threading.Event()

            def validate_selected_item(item: dict) -> None:
                for resolved in resolve_selected_item(item):
                    if failed.is_set():
                        return
                    try:
                        validate_call(head, resolved)
                    except BaseException:
                        failed.set()
                        raise

            if len(selected) > 1:
                with ThreadPoolExecutor(max_workers=min(8, len(selected))) as pool:
                    list(pool.map(validate_selected_item, selected))
            else:
                for item in selected:
                    validate_selected_item(item)
    bindings = [{k: v for k, v in item.items() if k not in ('vector', 'plan', 'planPath')} for item in selections]
    (output / 'bindings.json').write_text(json.dumps(bindings, indent=2) + '\n')
    return selected
