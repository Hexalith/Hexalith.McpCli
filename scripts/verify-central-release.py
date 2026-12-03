#!/usr/bin/env python3
"""Verify central Hexalith.Builds release candidates and post-publish package inventories.

Separates CI fixture package hashes (prepared.json), final ContinuousIntegrationBuild=true
archive hashes (release-manifest.json), and signed nuget.org archive hashes
(hexalith-package-publication.v1.json). Never publishes packages, tags, or releases.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from xml.etree import ElementTree
import zipfile
import zlib

from evidence_redaction import (
    ShortEvidenceCredentialError,
    is_credential_variable,
    require_evidence_credentials,
    sanitized,
    sanitized_values,
)
from product_packages import (PAIR, ROOT, digest, digest_stream, failure_detail, git, packages, read_json_with_digest,
                              require_unchanged_preparation, source_changes, source_sha as git_source_sha, validate_version,
                              write_new)
from product_process import run as run_owned

MANIFEST_PATH = Path('tools/release-packages.json')
TIMING_PATH = Path('docs/release/operator-setup-timing-exception.json')
BUILDS_PATH = Path('references/Hexalith.Builds')
SORTED_PAIR = sorted(PAIR)
SHA40_RE = re.compile(r'[0-9a-f]{40}\Z')
SHA64_RE = re.compile(r'[0-9a-f]{64}\Z')
ARTIFACT_DIGEST_RE = re.compile(r'sha256:[0-9a-f]{64}\Z')
GITHUB_LOGIN_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}\Z')
REPOSITORY = 'Hexalith/Hexalith.McpCli'
EXPECTED_REPOSITORY_URL = f'https://github.com/{REPOSITORY}'
BOT_ACTORS = {'github-actions', 'dependabot', 'renovate', 'hexalith-bot', 'copilot'}
REQUIRED_SMOKE_CHECKS = {
    'version', 'offline-discovery', 'config', 'json-lf',
    'errors', 'mcp-protocol', 'output-file', 'table',
}
REQUIRED_PLATFORMS = {'Linux', 'Windows', 'Darwin'}
TIMING_KEYS = {
    'status', 'reference', 'sha256', 'elapsed_seconds',
    'first_time_operator', 'unassisted_success',
}
CI_PREPARED_KEYS = {'schema', 'source_sha', 'version', 'tool_version', 'packages'}
CI_RECEIPT_KEYS = {
    'schema', 'repository', 'source_sha', 'ci_run_id',
    'status', 'conclusion', 'completed_at_utc', 'platforms', 'ci_fixture_packages',
}
ACCEPTANCE_REQUIRED_KEYS = {
    'schema', 'decision', 'version', 'source_sha', 'final_packages',
    'ci_receipt_sha256', 'approved_by', 'decided_at_utc', 'timing_exception',
}
ACCEPTANCE_OPTIONAL_KEYS = {'readme_sha256', 'release_run_id', 'artifact_digest'}
VALIDATION_RECEIPT_KEYS = {'phase', 'source_sha', 'version', 'packages'}
SMOKE_RECEIPT_KEYS = {
    'schema', 'status', 'os', 'source_sha', 'version', 'packages', 'preparation_sha256',
    'checks', 'discovery',
}
CONSUMER_RECEIPT_KEYS = {
    'schema', 'status', 'source_sha', 'version', 'packages', 'exit_code', 'warning_code',
    'compiler_sha256', 'command_sha256',
}
CANDIDATE_REQUIRED_KEYS = {
    'schema', 'status', 'non_publishing', 'source_sha', 'version', 'ci_fixture_packages',
    'final_packages', 'signed_public_packages', 'receipts', 'approved_by', 'decided_at_utc',
    'timing_exception', 'project_packaging',
}
CANDIDATE_OPTIONAL_KEYS = {'release_run_id', 'artifact_digest'}
CANDIDATE_RECEIPT_HASH_KEYS = {
    'ci_prepared_sha256', 'ci_receipt_sha256', 'release_manifest_sha256', 'validation_sha256',
    'smoke_sha256', 'consumer_sha256', 'acceptance_sha256',
}
PACKAGING_PROPERTIES = {'IsPackable', 'PackageId', 'HexalithVerifyPublishedPackage', 'IsTestProject'}
BUILD_PREREQUISITE_PATHS = (
    Path('src/Hexalith.McpCli/obj/Release/net11.0/ModuleAssemblyManifest.g.cs'),
    Path('src/Hexalith.McpCli/obj/project.assets.json'),
)
MAX_ARCHIVE_BYTES = 2 * 1024 ** 3


def _unique_json_pairs(label: str):
    def hook(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'{label}: duplicate JSON key {key!r}.')
            result[key] = value
        return result
    return hook


def _reject_json_constant(label: str):
    def parser(value):
        raise ValueError(f'{label}: invalid JSON constant {value!r}.')
    return parser


def read_strict_json(path: Path, label: str) -> tuple[dict, str]:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'{label}: expected an existing regular file at {path}.')
    raw = path.read_bytes()
    try:
        document = json.loads(
            raw.decode('utf-8'),
            object_pairs_hook=_unique_json_pairs(label),
            parse_constant=_reject_json_constant(label),
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f'{label}: invalid UTF-8 JSON: {error}') from error
    if not isinstance(document, dict):
        raise ValueError(f'{label}: root JSON value must be an object.')
    require_evidence_credentials()
    try:
        if sanitized_values(document) != document:
            raise ValueError(f'{label}: contains a credential or private key; redact before verification.')
    except RecursionError as error:
        raise ValueError(f'{label}: JSON nesting exceeds recursion limit.') from error
    return document, hashlib.sha256(raw).hexdigest()


def parse_utc_timestamp(value: object, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f'{label}: must be an ISO-8601 UTC timestamp string.')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error:
        raise ValueError(f'{label}: invalid timestamp {value!r}.') from error
    if parsed.utcoffset() != timedelta(0):
        raise ValueError(f'{label}: timestamp must include an explicit UTC timezone offset.')
    return parsed.astimezone(timezone.utc)


def validate_sha40(value: object, label: str) -> str:
    if not isinstance(value, str) or SHA40_RE.fullmatch(value) is None:
        raise ValueError(f'{label}: must be a 40-character lowercase hex SHA.')
    return value


def validate_sha64(value: object, label: str) -> str:
    if not isinstance(value, str) or SHA64_RE.fullmatch(value) is None:
        raise ValueError(f'{label}: must be a 64-character lowercase hex SHA-256.')
    return value


def validate_human_actor(actor: object, expected_actor: str | None = None) -> str:
    if (not isinstance(actor, str) or not actor or actor != actor.strip()
            or re.search(r'[\s\x00-\x1f\x7f]', actor) is not None):
        raise ValueError('Central acceptance approved_by must be a non-empty human actor identifier.')
    lowered = actor.lower()
    if (lowered.endswith('[bot]') or lowered.endswith('-bot') or lowered.endswith('_bot')
            or lowered in BOT_ACTORS or lowered.startswith('copilot-')):
        raise ValueError(f'Central acceptance approved_by refuses bot actor {actor!r}.')
    if GITHUB_LOGIN_RE.fullmatch(actor) is None:
        raise ValueError(f'Central acceptance approved_by must be a valid GitHub login; found {actor!r}.')
    if expected_actor is not None and lowered != expected_actor.lower():
        raise ValueError(f'Central acceptance approved_by {actor!r} does not match expected actor {expected_actor!r}.')
    return actor


def safe_archive_path(name: str) -> bool:
    return (
        isinstance(name, str) and bool(name) and not name.startswith('/')
        and not any(char in name for char in ('\\', ':'))
        and all(part not in ('', '.', '..') for part in name.split('/'))
        and not any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in name)
    )


def payload_map_from_nupkg(path: Path) -> dict[str, str]:
    """Compute sorted nonsignature member SHA-256 map matching Hexalith.Builds package_publication."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Package archive must be a regular file: {path}')
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError(f'Package archive exceeds size limit: {path}')
    try:
        with zipfile.ZipFile(path) as archive:
            seen: set[str] = set()
            file_paths: set[str] = set()
            result: dict[str, str] = {}
            total = 0
            for entry in archive.infolist():
                is_dir = entry.is_dir()
                name = entry.filename.removesuffix('/') if is_dir else entry.filename
                key = name.casefold()
                if entry.orig_filename != entry.filename or '\0' in entry.orig_filename or not safe_archive_path(name) or key in seen:
                    raise ValueError(f'Package archive {path.name} has unsafe or duplicate member {entry.orig_filename!r}.')
                seen.add(key)
                if not is_dir:
                    file_paths.add(key)
                mode = (entry.external_attr >> 16) & 0o170000
                if mode not in (0, 0o040000 if is_dir else 0o100000) or entry.flag_bits & 1:
                    raise ValueError(f'Package archive {path.name} has non-regular or encrypted member {entry.filename!r}.')
                total += entry.file_size
                if entry.file_size > MAX_ARCHIVE_BYTES or total > MAX_ARCHIVE_BYTES:
                    raise ValueError(f'Package archive {path.name} payload exceeds size limit.')
                if not is_dir and key != '.signature.p7s':
                    with archive.open(entry) as member:
                        result[name] = digest_stream(member)
            sorted_paths = sorted(seen)
            for filename in sorted(file_paths):
                prefix = f'{filename}/'
                index = bisect_left(sorted_paths, prefix)
                if index < len(sorted_paths) and sorted_paths[index].startswith(prefix):
                    raise ValueError(f'Package archive {path.name} has a file/ancestor collision at {filename!r}.')
            return dict(sorted(result.items()))
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, NotImplementedError) as error:
        raise ValueError(f'Invalid package archive {path.name}: {error}') from error


def _normalize_repository_url(url: object) -> str | None:
    if not isinstance(url, str):
        return None
    normalized = url.strip().rstrip('/')
    if normalized.endswith('.git'):
        normalized = normalized[:-4]
    return normalized


def inspect_final_archives(
    packages_dir: Path,
    version: str,
    source_sha: str,
    *,
    readme_path: Path | None = None,
    release_manifest_path: Path | None = None,
) -> tuple[dict[str, str], dict | None]:
    validate_version(version)
    validate_sha40(source_sha, 'source_sha')
    packages_dir = Path(packages_dir)
    actual_digests = packages(packages_dir, version, max_archive_bytes=MAX_ARCHIVE_BYTES)
    expected_readme = None
    if readme_path is not None:
        readme = Path(readme_path)
        if readme.is_symlink() or not readme.is_file():
            raise ValueError(f'Source README must be a regular file: {readme}')
        expected_readme = digest(readme)

    for package_id in PAIR:
        filename = f'{package_id}.{version}.nupkg'
        archive_path = packages_dir / filename
        payload = payload_map_from_nupkg(archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            if any(name.casefold() == '.signature.p7s' for name in archive.namelist()):
                raise ValueError(f'Expected the original unsigned final archive for {filename}.')
            nuspecs = [name for name in archive.namelist() if name.casefold().endswith('.nuspec') and '/' not in name]
            if len(nuspecs) != 1:
                raise ValueError(f'{filename} must contain exactly one root .nuspec.')
            try:
                with archive.open(nuspecs[0]) as nuspec:
                    tree = ElementTree.parse(nuspec).getroot()
            except ElementTree.ParseError as error:
                raise ValueError(f'{filename} has malformed .nuspec XML: {error}') from error
            metadata = tree.find('{*}metadata')
            if metadata is None:
                raise ValueError(f'{filename} .nuspec is missing metadata.')
            if metadata.findtext('{*}id') != package_id:
                raise ValueError(f'{filename} .nuspec id mismatch: expected {package_id}.')
            if metadata.findtext('{*}version') != version:
                raise ValueError(f'{filename} .nuspec version mismatch: expected {version}.')
            repository = metadata.find('{*}repository')
            commit = repository.get('commit') if repository is not None else None
            if commit != source_sha:
                raise ValueError(
                    f'Source SHA mismatch in {filename} .nuspec: expected {source_sha}, found {commit!r}.'
                )
            repo_type = repository.get('type') if repository is not None else None
            repo_url = _normalize_repository_url(repository.get('url')) if repository is not None else None
            if repo_type != 'git' or repo_url != EXPECTED_REPOSITORY_URL:
                raise ValueError(
                    f'{filename} .nuspec repository metadata must declare type=git and url={EXPECTED_REPOSITORY_URL}.'
                )
            if expected_readme is not None:
                if 'README.md' not in payload:
                    raise ValueError(f'{filename} is missing packed README.md.')
                if payload['README.md'] != expected_readme:
                    raise ValueError(f'{filename} packed README.md differs from source README.')

    manifest_summary = None
    if release_manifest_path is not None:
        manifest, manifest_sha = read_strict_json(release_manifest_path, 'release-manifest.json')
        if set(manifest) != {'sha', 'version', 'packages', 'containers'}:
            raise ValueError('release-manifest.json must declare exactly sha, version, packages and containers.')
        if manifest.get('sha') != source_sha:
            raise ValueError(
                f"Source SHA mismatch in release-manifest.json: expected {source_sha}, found {manifest.get('sha')!r}."
            )
        if manifest.get('version') != version:
            raise ValueError(
                f"Version mismatch in release-manifest.json: expected {version}, found {manifest.get('version')!r}."
            )
        if manifest.get('containers') != []:
            raise ValueError('release-manifest.json must declare an empty containers list for McpCli.')
        entries = manifest.get('packages')
        if (not isinstance(entries, list) or len(entries) != len(SORTED_PAIR)
                or [item.get('id') for item in entries if isinstance(item, dict)] != SORTED_PAIR):
            raise ValueError(f'release-manifest.json packages must list exactly {SORTED_PAIR}.')
        manifest_packages_dir = Path(release_manifest_path).parent / 'packages'
        for item in entries:
            pkg_id = item['id']
            expected_rel = f'packages/{pkg_id}.{version}.nupkg'
            if item.get('path') != expected_rel:
                raise ValueError(f'release-manifest.json path mismatch for {pkg_id}: expected {expected_rel!r}.')
            if item.get('verifyPublishedPackage') is not True:
                raise ValueError(f'release-manifest.json must set verifyPublishedPackage=true for {pkg_id}.')
            if set(item) != {'id', 'path', 'verifyPublishedPackage'}:
                raise ValueError(f'release-manifest.json package entry for {pkg_id} has unexpected fields.')
            manifest_file = Path(release_manifest_path).parent / expected_rel
            if manifest_file.parent.is_symlink() or manifest_file.is_symlink() or not manifest_file.is_file():
                raise ValueError(f'release-manifest.json must reference an existing regular package file: {manifest_file}.')
        manifest_digests = packages(manifest_packages_dir, version, max_archive_bytes=MAX_ARCHIVE_BYTES)
        _check_package_map(actual_digests, manifest_digests, 'release-manifest.json packages directory')
        manifest_summary = {'path': str(Path(release_manifest_path)), 'sha256': manifest_sha}

    return actual_digests, manifest_summary


def _extract_timing_field(record: dict, camel: str, snake: str, label: str):
    has_camel = camel in record
    has_snake = snake in record
    if not has_camel and not has_snake:
        raise ValueError(f'{label}: missing required field {camel}/{snake}.')
    if has_camel and has_snake:
        if type(record[camel]) is not type(record[snake]) or record[camel] != record[snake]:
            raise ValueError(f'{label}: conflicting values for {camel} and {snake}.')
    return record[camel] if has_camel else record[snake]


def _git_tree_entry(root: Path, source_sha: str, reference: str) -> tuple[str, str, str] | None:
    entry = git('--literal-pathspecs', 'ls-tree', '-z', source_sha, '--', reference, cwd=root)
    metadata, _, name = entry.removesuffix('\0').partition('\t')
    if name != reference:
        return None
    mode, kind, oid = metadata.split()
    return mode, kind, oid


def _validate_timing_claim(timing: object, label: str) -> dict:
    if not isinstance(timing, dict):
        raise ValueError(f'{label} timing_exception must be a JSON object.')
    reference = timing.get('reference')
    if isinstance(reference, str) and reference.split('/', 1)[0].casefold() == '_bmad-output':
        raise ValueError(f'{label} timing_exception must not reference _bmad-output/.')
    if set(timing) != TIMING_KEYS:
        raise ValueError(f'{label} timing_exception must declare exact keys {sorted(TIMING_KEYS)}.')

    status = timing.get('status')
    elapsed = timing['elapsed_seconds']
    first = timing['first_time_operator']
    unassisted = timing['unassisted_success']
    if status == 'accepted-existing-exception':
        if reference != TIMING_PATH.as_posix() or type(elapsed) is not int or elapsed != 685 or (
            first is not False or unassisted is not False
        ):
            raise ValueError(
                f'{label} timing_exception must match {TIMING_PATH.as_posix()} and its 685-second assisted record.'
            )
    elif status == 'superseded-by-fresh-measurement':
        if not safe_archive_path(reference):
            raise ValueError('Fresh timing_exception reference must be a safe tracked path outside _bmad-output/.')
        if type(elapsed) is not int or not 1 <= elapsed <= 900 or first is not True or unassisted is not True:
            raise ValueError('Fresh timing_exception must record a first-time unassisted run within 900 seconds.')
    else:
        raise ValueError(f'{label} has unsupported timing_exception status {status!r}.')
    validate_sha64(timing['sha256'], 'timing_exception.sha256')
    return timing


def validate_timing_exception(timing: object, root: Path = ROOT, *, source_sha: str | None = None) -> dict:
    claim = _validate_timing_claim(timing, 'Central acceptance')
    reference = claim['reference']
    expected_sha = claim['sha256']
    is_fresh = claim['status'] == 'superseded-by-fresh-measurement'
    label = 'Fresh timing_exception' if is_fresh else 'Accepted timing_exception'

    root_path = Path(root)
    current = root_path
    for part in Path(reference).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f'{label} reference must not traverse symlinks.')
    root_resolved = root_path.resolve()
    ref_path = current.resolve()
    if not ref_path.is_relative_to(root_resolved) or not ref_path.is_file():
        raise ValueError(f'{label} reference file is missing or outside repository root.')
    if ref_path.relative_to(root_resolved).parts[0].casefold() == '_bmad-output':
        raise ValueError(f'{label} reference must not resolve inside _bmad-output/.')
    ref_doc, ref_sha = read_strict_json(ref_path, 'fresh timing exception record' if is_fresh else 'timing exception record')
    if ref_sha != expected_sha:
        raise ValueError(f'{label} sha256 does not match the referenced file.')
    if source_sha is not None:
        entry = _git_tree_entry(root_path, source_sha, reference)
        if entry is None or entry[0] not in ('100644', '100755') or entry[1] != 'blob':
            raise ValueError(f'{label} must reference a regular file in the verified Git commit.')
        blob = subprocess.run(
            ['git', '--no-replace-objects', 'cat-file', 'blob', entry[2]],
            cwd=root_path, check=True, capture_output=True, timeout=30,
        ).stdout
        if hashlib.sha256(blob).hexdigest() != expected_sha:
            raise ValueError(f'{label} sha256 does not match the blob in the verified Git commit.')

    if not is_fresh:
        attempts = ref_doc.get('attempts')
        if not isinstance(attempts, list) or not attempts or not isinstance(attempts[0], dict):
            raise ValueError('Tracked timing exception file is missing attempts[0].')
        first = attempts[0]
        if (type(first.get('elapsedSeconds')) is not int or first.get('elapsedSeconds') != 685
                or first.get('firstTimeOperator') is not False
                or first.get('unassistedSuccess') is not False or not first.get('assistance')):
            raise ValueError('Tracked timing exception file does not preserve the accepted 685 s assisted record.')
        return dict(claim)

    attempts = ref_doc.get('attempts')
    root_timing_keys = {
        'elapsedSeconds', 'elapsed_seconds', 'firstTimeOperator', 'first_time_operator',
        'unassistedSuccess', 'unassisted_success',
    }
    has_root_timing = any(key in ref_doc for key in root_timing_keys)
    if has_root_timing and 'attempts' in ref_doc:
        raise ValueError('Fresh timing_exception reference file must not mix root timing fields with attempts.')
    if ref_doc.get('assistance', []) != []:
        raise ValueError('Fresh timing_exception records assistance for the claimed unassisted measurement.')
    if has_root_timing:
        record = ref_doc
    elif isinstance(attempts, list) and attempts and isinstance(attempts[-1], dict):
        record = attempts[-1]
    else:
        raise ValueError('Fresh timing_exception reference file is missing timing measurement fields.')
    if record.get('assistance', []) != []:
        raise ValueError('Fresh timing_exception records assistance for the claimed unassisted measurement.')
    rec_elapsed = _extract_timing_field(record, 'elapsedSeconds', 'elapsed_seconds', 'fresh timing exception record')
    rec_first = _extract_timing_field(record, 'firstTimeOperator', 'first_time_operator', 'fresh timing exception record')
    rec_unassisted = _extract_timing_field(record, 'unassistedSuccess', 'unassisted_success', 'fresh timing exception record')
    if (type(rec_elapsed) is not int or rec_elapsed != claim['elapsed_seconds']
            or rec_first is not True or rec_unassisted is not True):
        raise ValueError('Fresh timing_exception reference file fields do not match the claimed measurement.')
    return dict(claim)


def validate_ci_fixture_package_map(package_map: object, version: str, label: str) -> dict[str, str]:
    expected_names = {f'{pkg}.{version}.nupkg' for pkg in PAIR}
    if not isinstance(package_map, dict) or set(package_map) != expected_names:
        raise ValueError(f'{label} must contain hashes for the exact manifest pair at version {version}.')
    validated = {name: validate_sha64(sha, f'{label} {name}') for name, sha in sorted(package_map.items())}
    if len(set(validated.values())) != len(validated):
        raise ValueError(f'{label} must bind a distinct archive digest to each package.')
    return validated


def validate_ci_fixture_prepared(ci_prepared_path: Path, source_sha: str) -> tuple[dict[str, str], str]:
    doc, doc_sha = read_strict_json(ci_prepared_path, 'CI fixture prepared.json')
    if set(doc) != CI_PREPARED_KEYS:
        raise ValueError(f'CI fixture prepared.json must declare exact keys {sorted(CI_PREPARED_KEYS)}.')
    if doc.get('schema') != 'mcpcli-product-packages/v1':
        raise ValueError('CI fixture prepared.json must use schema mcpcli-product-packages/v1.')
    if doc.get('source_sha') != source_sha:
        raise ValueError(
            f"Source SHA mismatch in CI fixture prepared.json: expected {source_sha}, found {doc.get('source_sha')!r}."
        )
    ci_version = doc.get('version')
    if not isinstance(ci_version, str):
        raise ValueError('CI fixture prepared.json is missing version.')
    validate_version(ci_version)
    tool_version = doc.get('tool_version')
    if (not isinstance(tool_version, str) or not tool_version.strip() or tool_version != tool_version.strip()
            or re.search(r'[\x00-\x1f\x7f]', tool_version) is not None):
        raise ValueError('CI fixture prepared.json requires a non-empty tool_version string.')
    validated = validate_ci_fixture_package_map(doc.get('packages'), ci_version, 'CI fixture prepared.json')
    return validated, doc_sha


def validate_ci_receipt(
    ci_receipt_path: Path,
    source_sha: str,
    ci_fixture_packages: dict[str, str],
    *,
    now: datetime | None = None,
) -> tuple[dict, str, datetime]:
    doc, doc_sha = read_strict_json(ci_receipt_path, '3-OS CI receipt')
    if set(doc) != CI_RECEIPT_KEYS:
        raise ValueError(f'3-OS CI receipt must declare exact keys {sorted(CI_RECEIPT_KEYS)}.')
    if doc.get('schema') != 'mcpcli-central-ci-receipt/v1':
        raise ValueError('3-OS CI receipt must use schema mcpcli-central-ci-receipt/v1.')
    if doc.get('source_sha') != source_sha:
        raise ValueError(
            f"Source SHA mismatch in 3-OS CI receipt: expected {source_sha}, found {doc.get('source_sha')!r}."
        )
    if doc.get('repository') != REPOSITORY:
        raise ValueError(f'3-OS CI receipt repository must be {REPOSITORY}.')
    if type(doc.get('ci_run_id')) is not int or doc['ci_run_id'] < 1:
        raise ValueError('3-OS CI receipt requires a positive integer ci_run_id.')
    if doc.get('status') != 'completed' or doc.get('conclusion') != 'success':
        raise ValueError('3-OS CI receipt must record status=completed and conclusion=success.')
    completed_at = parse_utc_timestamp(doc.get('completed_at_utc'), '3-OS CI receipt completed_at_utc')
    current_time = now or datetime.now(timezone.utc)
    if completed_at > current_time:
        raise ValueError('3-OS CI receipt completed_at_utc cannot be in the future.')
    platforms = doc.get('platforms')
    if not isinstance(platforms, dict) or set(platforms) != REQUIRED_PLATFORMS:
        raise ValueError(f'3-OS CI receipt must cover exact platforms {sorted(REQUIRED_PLATFORMS)}.')
    for system, entry in platforms.items():
        if not isinstance(entry, dict) or set(entry) != {'status'} or entry.get('status') != 'passed':
            raise ValueError(f'3-OS CI receipt platform {system} did not pass.')
    receipt_fixtures = doc.get('ci_fixture_packages')
    if receipt_fixtures != ci_fixture_packages:
        raise ValueError('3-OS CI receipt ci_fixture_packages differs from CI fixture prepared.json.')
    return doc, doc_sha, completed_at


def _check_package_map(actual: dict[str, str], claimed: object, label: str) -> None:
    if not isinstance(claimed, dict) or set(claimed) != set(actual):
        raise ValueError(f'{label}: package map must cover exact pair {sorted(actual)}.')
    for name, expected_digest in actual.items():
        got = claimed.get(name)
        if got != expected_digest:
            raise ValueError(
                f'{label}: final package digest mismatch for {name}: expected {expected_digest}, found {got!r}.'
            )


def _require_receipt_keys(doc: dict, required: set[str], label: str, *, optional: set[str] | None = None) -> None:
    missing = required - doc.keys()
    extra = doc.keys() - required - (optional or set())
    if missing:
        raise ValueError(f'{label} is missing required fields {sorted(missing)}.')
    if extra:
        raise ValueError(f'{label} has unexpected fields {sorted(extra)}.')


def validate_validation_receipt(
    path: Path, source_sha: str, version: str, final_packages: dict[str, str]
) -> tuple[dict, str]:
    doc, doc_sha = read_strict_json(path, 'validator receipt')
    _require_receipt_keys(doc, VALIDATION_RECEIPT_KEYS, 'Validator receipt')
    if doc.get('phase') != 'paired':
        raise ValueError('Validator receipt must record phase=paired.')
    if doc.get('source_sha') != source_sha:
        raise ValueError(
            f"Source SHA mismatch in validator receipt: expected {source_sha}, found {doc.get('source_sha')!r}."
        )
    if doc.get('version') != version:
        raise ValueError(f"Validator receipt version mismatch: expected {version}, found {doc.get('version')!r}.")
    _check_package_map(final_packages, doc.get('packages'), 'validator receipt')
    return doc, doc_sha


def validate_smoke_receipt(
    path: Path, source_sha: str, version: str, final_packages: dict[str, str]
) -> tuple[dict, str]:
    doc, doc_sha = read_strict_json(path, 'tool smoke receipt')
    _require_receipt_keys(doc, SMOKE_RECEIPT_KEYS, 'Tool smoke receipt')
    if doc.get('schema') != 'mcpcli-paired-smoke/v1' or doc.get('status') != 'passed':
        raise ValueError('Tool smoke receipt must be a passing mcpcli-paired-smoke/v1 document.')
    if doc.get('os') not in REQUIRED_PLATFORMS:
        raise ValueError(f'Tool smoke receipt os must be one of {sorted(REQUIRED_PLATFORMS)}.')
    if doc.get('source_sha') != source_sha:
        raise ValueError(
            f"Source SHA mismatch in tool smoke receipt: expected {source_sha}, found {doc.get('source_sha')!r}."
        )
    if doc.get('version') != version:
        raise ValueError(f"Tool smoke receipt version mismatch: expected {version}, found {doc.get('version')!r}.")
    validate_sha64(doc.get('preparation_sha256'), 'tool smoke receipt preparation_sha256')
    _check_package_map(final_packages, doc.get('packages'), 'tool smoke receipt')
    checks = doc.get('checks')
    if (not isinstance(checks, list)
            or not all(isinstance(item, str) for item in checks)
            or len(checks) != len(REQUIRED_SMOKE_CHECKS)
            or set(checks) != REQUIRED_SMOKE_CHECKS):
        raise ValueError(
            f'Tool smoke receipt checks must cover {sorted(REQUIRED_SMOKE_CHECKS)} without duplicates; found {checks!r}.'
        )
    discovery = doc.get('discovery')
    if (not isinstance(discovery, dict)
            or not {'modules.json', 'mcp-tools.json', 'mcp-modules.json'} <= set(discovery)
            or any(not isinstance(sha, str) or SHA64_RE.fullmatch(sha) is None for sha in discovery.values())):
        raise ValueError('Tool smoke receipt discovery hashes are incomplete or malformed.')
    return doc, doc_sha


def validate_consumer_receipt(
    path: Path, source_sha: str, version: str, final_packages: dict[str, str]
) -> tuple[dict, str]:
    doc, doc_sha = read_strict_json(path, 'consumer smoke receipt')
    _require_receipt_keys(doc, CONSUMER_RECEIPT_KEYS, 'Consumer smoke receipt')
    if doc.get('schema') != 'mcpcli-central-consumer/v1' or doc.get('status') != 'passed':
        raise ValueError('Consumer smoke receipt must be a passing mcpcli-central-consumer/v1 document.')
    if doc.get('source_sha') != source_sha:
        raise ValueError(
            f"Source SHA mismatch in consumer smoke receipt: expected {source_sha}, found {doc.get('source_sha')!r}."
        )
    if doc.get('version') != version:
        raise ValueError(f"Consumer smoke receipt version mismatch: expected {version}, found {doc.get('version')!r}.")
    _check_package_map(final_packages, doc.get('packages'), 'consumer smoke receipt')
    if type(doc.get('exit_code')) is not int or doc['exit_code'] != 0:
        raise ValueError('Consumer smoke receipt must record exit_code=0.')
    if doc.get('warning_code') != 'MCPCLI001':
        raise ValueError('Consumer smoke receipt must record MCPCLI001.')
    validate_sha64(doc.get('compiler_sha256'), 'Consumer smoke receipt compiler_sha256')
    validate_sha64(doc.get('command_sha256'), 'Consumer smoke receipt command_sha256')
    return doc, doc_sha


def validate_central_acceptance(
    acceptance_path: Path,
    *,
    source_sha: str,
    version: str,
    final_packages: dict[str, str],
    ci_receipt_sha256: str,
    ci_completed_at: datetime,
    ci_fixture_digests: set[str],
    expected_actor: str | None = None,
    readme_path: Path | None = None,
    root: Path = ROOT,
    now: datetime | None = None,
    require_clean_git: bool = False,
) -> tuple[dict, str]:
    doc, doc_sha = read_strict_json(acceptance_path, 'central acceptance')
    # Reject any human-validation bypass attempt before other schema checks.
    if (doc.get('schema') == 'mcpcli-paired-automated-acceptance/v1'
            or doc.get('authorization') == 'user-requested-human-validation-bypass'
            or any('bypass' in str(key).lower() or 'user-requested-human-validation-bypass' in str(val).lower()
                   for key, val in doc.items())):
        raise ValueError(
            'Central acceptance error: user-requested-human-validation-bypass and legacy automated bypass '
            'schemas are forbidden for future candidates.'
        )
    missing = sorted(ACCEPTANCE_REQUIRED_KEYS - set(doc))
    extra = sorted(set(doc) - ACCEPTANCE_REQUIRED_KEYS - ACCEPTANCE_OPTIONAL_KEYS)
    if missing:
        raise ValueError(f'Central acceptance error: missing required fields {missing}.')
    if extra:
        raise ValueError(f'Central acceptance error: unexpected fields {extra}.')
    if doc['schema'] != 'mcpcli-central-release-acceptance/v1':
        raise ValueError(f"Central acceptance error: invalid schema {doc['schema']!r}.")
    if doc['decision'] != 'approved':
        raise ValueError(f"Central acceptance error: decision must be 'approved', found {doc['decision']!r}.")
    if doc['source_sha'] != source_sha:
        raise ValueError(
            f"Source SHA mismatch in central acceptance: expected {source_sha}, found {doc['source_sha']!r}."
        )
    if doc['version'] != version:
        raise ValueError(
            f"Central acceptance error: version mismatch: expected {version}, found {doc['version']!r}."
        )
    if doc['ci_receipt_sha256'] != ci_receipt_sha256:
        raise ValueError(
            'Central acceptance error: ci_receipt_sha256 does not bind the exact 3-OS CI receipt.'
        )
    validate_human_actor(doc['approved_by'], expected_actor=expected_actor)
    decided_at = parse_utc_timestamp(doc['decided_at_utc'], 'central acceptance decided_at_utc')
    current_time = now or datetime.now(timezone.utc)
    if decided_at < ci_completed_at:
        raise ValueError('Central acceptance error: decided_at_utc cannot precede 3-OS CI completion.')
    if decided_at > current_time:
        raise ValueError('Central acceptance error: decided_at_utc cannot be in the future.')

    claimed = doc['final_packages']
    if not isinstance(claimed, dict) or set(claimed) != set(final_packages):
        raise ValueError(
            f'Central acceptance error: final_packages must bind exact pair {sorted(final_packages)}.'
        )
    for name, actual_digest in final_packages.items():
        if actual_digest in ci_fixture_digests:
            raise ValueError(
                f'Fixture hash rejected for {name}: final archive hash {actual_digest} matches CI fixture prepared.json; '
                'CI fixture packages cannot substitute for ContinuousIntegrationBuild=true release archives.'
            )
    for name, expected_digest in final_packages.items():
        claimed_digest = validate_sha64(claimed.get(name), f'central acceptance final_packages[{name}]')
        if claimed_digest in ci_fixture_digests:
            raise ValueError(
                f'Fixture hash rejected for {name}: central acceptance binds CI fixture hash {claimed_digest} '
                f'instead of final archive hash {expected_digest}.'
            )
        if claimed_digest != expected_digest:
            raise ValueError(
                f'Final package digest mismatch for {name}: acceptance has {claimed_digest}, '
                f'actual archive has {expected_digest}.'
            )
    if 'readme_sha256' in doc:
        claimed_readme = validate_sha64(doc['readme_sha256'], 'central acceptance readme_sha256')
        if readme_path is None:
            raise ValueError('Central acceptance error: readme_sha256 requires the source README.')
        if digest(readme_path) != claimed_readme:
            raise ValueError('Central acceptance error: readme_sha256 does not match source README.')
    if 'release_run_id' in doc and (type(doc['release_run_id']) is not int or doc['release_run_id'] < 1):
        raise ValueError('Central acceptance error: release_run_id must be a positive integer.')
    if 'artifact_digest' in doc and (
        not isinstance(doc['artifact_digest'], str) or ARTIFACT_DIGEST_RE.fullmatch(doc['artifact_digest']) is None
    ):
        raise ValueError('Central acceptance error: artifact_digest must match sha256:<64-hex>.')

    validate_timing_exception(doc['timing_exception'], root=root, source_sha=source_sha if require_clean_git else None)
    return doc, doc_sha


def _parse_msbuild_bool(values: dict[str, str], key: str, rel_path: str) -> bool:
    raw = values.get(key, '')
    if not isinstance(raw, str) or raw.lower() not in ('', 'true', 'false'):
        raise ValueError(f'{rel_path}: invalid MSBuild boolean for {key}: {raw!r}.')
    return raw.lower() == 'true'


def _evaluate_msbuild_properties(
    root: Path, rel_path: str, props: str, *, framework: str | None = None
) -> dict[str, str]:
    argv = [
        'dotnet', 'msbuild', str(root / rel_path),
        '-noAutoResponse', '-nologo', '-tl:off',
        '-p:Configuration=Release',
        '-p:UseHexalithProjectReferences=false',
        '-p:ContinuousIntegrationBuild=true',
    ]
    if framework is not None:
        argv.append(f'-p:TargetFramework={framework}')
    argv.append(f'-getProperty:{props}')
    result = subprocess.run(argv, check=True, capture_output=True, text=True, cwd=root, timeout=120)
    return json.loads(result.stdout)['Properties']


def check_project_packaging(root: Path = ROOT, solution: str = 'Hexalith.McpCli.slnx') -> dict[str, dict[str, str]]:
    root = Path(root).absolute()
    resolved_root = root.resolve()
    if not isinstance(solution, str) or not solution.strip():
        raise ValueError('Solution path must be a non-empty regular file path inside repository root.')
    normalized_solution = solution.replace('\\', '/')
    if normalized_solution.endswith('/'):
        raise ValueError(f'Solution {solution} must be an existing regular file.')
    raw_solution = Path(normalized_solution)
    if raw_solution.is_absolute():
        if raw_solution.is_relative_to(root):
            solution_base = root
            rel_solution_parts = raw_solution.relative_to(root).parts
            solution_path = raw_solution
        elif raw_solution.is_relative_to(resolved_root):
            solution_base = resolved_root
            rel_solution_parts = raw_solution.relative_to(resolved_root).parts
            solution_path = raw_solution
        else:
            raise ValueError(f'Solution {solution} is outside repository root.')
    else:
        solution_base = root
        solution_path = root / raw_solution
        if not solution_path.is_relative_to(root):
            raise ValueError(f'Solution {solution} is outside repository root.')
        rel_solution_parts = solution_path.relative_to(root).parts
    if '..' in rel_solution_parts:
        if not solution_path.resolve().is_relative_to(resolved_root):
            raise ValueError(f'Solution {solution} is outside repository root.')
        raise ValueError(f'Solution {solution} must not contain parent directory segments.')
    current = solution_base
    for part in rel_solution_parts:
        if part in ('', '.'):
            continue
        current = current / part
        if current.is_symlink():
            raise ValueError(f'Solution {solution} must not traverse symlinks.')
    if not solution_path.resolve().is_relative_to(resolved_root):
        raise ValueError(f'Solution {solution} is outside repository root.')
    if not solution_path.is_file():
        raise ValueError(f'Solution {solution} must be an existing regular file.')

    manifest_doc, _ = read_strict_json(root / MANIFEST_PATH, MANIFEST_PATH.as_posix())
    manifest = manifest_doc['packages']
    if [item['id'] for item in manifest] != list(PAIR):
        raise ValueError(f'Manifest {MANIFEST_PATH} must declare exact pair {list(PAIR)}.')
    manifest_by_path = {Path(item['project']).as_posix(): item['id'] for item in manifest}
    if len(manifest_by_path) != len(manifest):
        raise ValueError(f'Manifest {MANIFEST_PATH} must declare a distinct project for each package.')
    slnx = ElementTree.parse(solution_path).getroot()
    project_paths: set[Path] = set()
    for node in slnx.findall('.//Project[@Path]'):
        raw_ref = node.attrib['Path']
        if not raw_ref.strip():
            raise ValueError(f'Solution {solution} contains an empty project path.')
        project_ref = raw_ref.replace('\\', '/')
        if project_ref.endswith('/'):
            raise ValueError(f'Solution {solution} project must be an existing regular file: {project_ref!r}.')
        ref_path = Path(project_ref)
        project = (solution_path.parent / ref_path).resolve()
        if not project.is_relative_to(resolved_root):
            raise ValueError(f'Solution {solution} project is outside repository root: {project_ref!r}.')
        if ref_path.is_absolute():
            if ref_path.is_relative_to(root):
                current_project = root
                parts = ref_path.relative_to(root).parts
            elif ref_path.is_relative_to(resolved_root):
                current_project = resolved_root
                parts = ref_path.relative_to(resolved_root).parts
            else:
                raise ValueError(f'Solution {solution} project is outside repository root: {project_ref!r}.')
        else:
            current_project = solution_path.parent
            parts = ref_path.parts
        for part in parts:
            if part in ('', '.'):
                continue
            if part == '..':
                if current_project in (root, resolved_root):
                    raise ValueError(f'Solution {solution} project is outside repository root: {project_ref!r}.')
                if current_project.is_symlink() or not current_project.is_dir():
                    raise ValueError(f'Solution {solution} project traverses non-directory path: {project_ref!r}.')
                current_project = current_project.parent
                continue
            current_project = current_project / part
            if current_project.is_symlink():
                raise ValueError(f'Solution {solution} project must not traverse symlinks: {project_ref!r}.')
        if not current_project.is_file():
            raise ValueError(f'Solution {solution} project must be an existing regular file: {project_ref!r}.')
        relative = project.relative_to(resolved_root)
        if not relative.as_posix().endswith('.csproj'):
            raise ValueError(f'Solution {solution} project must be a .csproj file: {relative.as_posix()!r}.')
        if relative in project_paths:
            raise ValueError(f'Solution {solution} lists duplicate project {relative.as_posix()!r}.')
        project_paths.add(relative)
    if not project_paths:
        raise ValueError(f'No projects found in solution {solution}.')
    relative_paths = {project.as_posix() for project in project_paths}
    missing_from_solution = sorted(set(manifest_by_path) - relative_paths)
    if missing_from_solution:
        raise ValueError(f'Manifest projects missing from {solution}: {missing_from_solution}.')

    evaluated: dict[str, dict[str, str]] = {}
    props = (
        'IsPackable,PackageId,HexalithVerifyPublishedPackage,IsTestProject,'
        'TargetFramework,TargetFrameworks,IsCrossTargetingBuild'
    )
    for rel_path in sorted(relative_paths):
        outer = _evaluate_msbuild_properties(root, rel_path, props)
        is_cross = _parse_msbuild_bool(outer, 'IsCrossTargetingBuild', rel_path)
        frameworks = [fw.strip() for fw in outer.get('TargetFrameworks', '').split(';') if fw.strip()]
        if is_cross and not frameworks:
            raise ValueError(f'{rel_path}: cross-targeting project is missing TargetFrameworks.')
        inner_values = (
            [_evaluate_msbuild_properties(root, rel_path, props, framework=fw) for fw in frameworks]
            if frameworks else [outer]
        )
        identities = set()
        verify_policies = set()
        for values in [outer, *inner_values]:
            for key in ('IsPackable', 'HexalithVerifyPublishedPackage', 'IsTestProject', 'IsCrossTargetingBuild'):
                _parse_msbuild_bool(values, key, rel_path)
            verify_policies.add(_parse_msbuild_bool(values, 'HexalithVerifyPublishedPackage', rel_path))
        for values in inner_values:
            identities.add((
                _parse_msbuild_bool(values, 'IsPackable', rel_path),
                values.get('PackageId', ''),
                _parse_msbuild_bool(values, 'IsTestProject', rel_path),
            ))
        if len(identities) != 1:
            raise ValueError(f'{rel_path}: release packaging identities differ across target frameworks.')
        if len(verify_policies) != 1:
            raise ValueError(f'{rel_path}: HexalithVerifyPublishedPackage differs across target frameworks.')
        packable, pkg_id, is_test = identities.pop()
        verify_pub = verify_policies.pop()
        evaluated[rel_path] = {
            'IsPackable': str(packable).lower(),
            'PackageId': pkg_id,
            'HexalithVerifyPublishedPackage': str(verify_pub).lower(),
            'IsTestProject': str(is_test).lower(),
        }
        if rel_path in manifest_by_path:
            expected_id = manifest_by_path[rel_path]
            if not packable or is_test or pkg_id != expected_id:
                raise ValueError(
                    f'Manifest project {rel_path} must be a packable non-test project with PackageId={expected_id}.'
                )
            if not verify_pub:
                raise ValueError(f'Manifest project {rel_path} must set HexalithVerifyPublishedPackage=true.')
        else:
            if packable:
                raise ValueError(f'Non-manifest project {rel_path} must set IsPackable=false.')
            if verify_pub:
                raise ValueError(f'Non-manifest project {rel_path} must not set HexalithVerifyPublishedPackage=true.')
    return evaluated


def require_clean_source(root: Path, source_sha: str) -> None:
    actual_head = git_source_sha(cwd=root)
    if actual_head != source_sha:
        raise ValueError(f'Source SHA mismatch: git HEAD is {actual_head}, expected {source_sha}.')
    if source_changes(cwd=root):
        raise ValueError('Working tree has uncommitted changes; clean release source is required.')
    _require_visible_index(root, 'Release source checkout')


def _require_visible_index(root: Path, label: str) -> None:
    index = subprocess.run(
        ['git', 'ls-files', '-v', '-z'], cwd=root, check=True, capture_output=True, timeout=30,
    ).stdout
    if any(entry[:1] == b'S' or entry[:1].islower() for entry in index.split(b'\0')):
        raise ValueError(f'{label} has assume-unchanged or skip-worktree paths.')


def require_clean_builds(root: Path, source_sha: str) -> None:
    reference = BUILDS_PATH.as_posix()
    entry = _git_tree_entry(root, source_sha, reference)
    if entry is None or entry[:2] != ('160000', 'commit'):
        raise ValueError(f'Verified Git commit must declare the direct {reference} gitlink.')
    checkout = Path(root).resolve() / BUILDS_PATH
    if not checkout.is_dir() or checkout.resolve() != checkout:
        raise ValueError(f'{reference} must be an initialized direct checkout.')
    top = git('rev-parse', '--show-toplevel', cwd=checkout)
    if Path(top).resolve() != checkout:
        raise ValueError(f'{reference} must be an initialized direct checkout.')
    head = git_source_sha(cwd=checkout)
    if head != entry[2]:
        raise ValueError(f'{reference} HEAD {head} does not match verified gitlink {entry[2]}.')
    if source_changes(cwd=checkout):
        raise ValueError(f'{reference} working tree has uncommitted changes.')
    _require_visible_index(checkout, f'{reference} checkout')


def _require_output_outside_packages(
    output: Path, packages_dir: Path, release_manifest_path: Path | None = None,
) -> None:
    resolved_output = output.resolve()
    if resolved_output.is_relative_to(Path(packages_dir).resolve()):
        raise ValueError(f'Release evidence output must be outside packages directory: {output}')
    if release_manifest_path is not None:
        manifest_packages = Path(release_manifest_path).parent / 'packages'
        if resolved_output.is_relative_to(manifest_packages.resolve()):
            raise ValueError(f'Release evidence output must be outside release-manifest packages directory: {output}')


def _require_committed_readme(root: Path, source_sha: str, readme_path: Path) -> Path:
    root_path = Path(root)
    root_resolved = root_path.resolve()
    readme = Path(readme_path)
    if readme.is_absolute():
        if readme.is_relative_to(root_path):
            base, rel_parts = root_path, readme.relative_to(root_path).parts
        elif readme.is_relative_to(root_resolved):
            base, rel_parts = root_resolved, readme.relative_to(root_resolved).parts
        else:
            raise ValueError(f'Source README {readme_path} must be inside repository root.')
    else:
        base, rel_parts = root_path, readme.parts
    if not rel_parts or any(part in ('', '.', '..') for part in rel_parts):
        raise ValueError(f'Source README {readme_path} must be a safe path inside repository root.')
    current = base
    for part in rel_parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f'Source README {readme_path} must not traverse symlinks.')
    resolved = current.resolve()
    if not resolved.is_relative_to(root_resolved) or not resolved.is_file():
        raise ValueError(f'Source README {readme_path} is missing or outside repository root.')
    rel_readme = resolved.relative_to(root_resolved).as_posix()
    entry = _git_tree_entry(root_path, source_sha, rel_readme)
    if entry is None or entry[0] not in ('100644', '100755') or entry[1] != 'blob':
        raise ValueError(f'Source README {rel_readme} must be a regular file in the verified Git commit.')
    blob = subprocess.run(
        ['git', '--no-replace-objects', 'cat-file', 'blob', entry[2]],
        cwd=root_path, check=True, capture_output=True, timeout=30,
    ).stdout
    if hashlib.sha256(blob).hexdigest() != digest(current):
        raise ValueError(f'Source README {rel_readme} sha256 does not match the blob in the verified Git commit.')
    return current


def _recheck_release_inputs(
    packages_dir: Path, version: str, final_packages: dict[str, str],
    manifest_path: Path, manifest_sha: str, label: str,
) -> None:
    _check_package_map(final_packages, packages(packages_dir, version, max_archive_bytes=MAX_ARCHIVE_BYTES), label)
    manifest_packages = Path(manifest_path).parent / 'packages'
    if manifest_packages.absolute() != Path(packages_dir).absolute():
        _check_package_map(
            final_packages, packages(manifest_packages, version, max_archive_bytes=MAX_ARCHIVE_BYTES),
            'release-manifest.json packages directory',
        )
    _, current_manifest_sha = read_strict_json(manifest_path, 'release-manifest.json')
    if current_manifest_sha != manifest_sha:
        raise ValueError(f'release-manifest.json bytes changed during {label}.')


def check_archives(
    *,
    packages_dir: Path,
    version: str,
    source_sha: str,
    release_manifest_path: Path,
    output: Path,
    root: Path = ROOT,
) -> None:
    root = Path(root)
    require_clean_source(root, source_sha)
    require_clean_builds(root, source_sha)
    packages_dir = packages_dir.absolute()
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError(f'Archive check output already exists: {output}')
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Archive check output must be outside repository root: {output}')
    _require_output_outside_packages(output, packages_dir, release_manifest_path)
    missing_prereqs = [rel.as_posix() for rel in BUILD_PREREQUISITE_PATHS if not (root / rel).is_file()]
    if missing_prereqs:
        raise ValueError(
            f'Missing Release build outputs ({", ".join(missing_prereqs)}); '
            'run `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx '
            '--no-restore --configuration Release -warnaserror` before check-archives.'
        )
    final_packages, manifest_summary = inspect_final_archives(
        packages_dir, version, source_sha,
        readme_path=root / 'README.md', release_manifest_path=release_manifest_path,
    )
    _require_committed_readme(root, source_sha, root / 'README.md')
    require_evidence_credentials()
    child_env = {key: value for key, value in os.environ.items() if not is_credential_variable(key)}
    output.mkdir(parents=True)
    prepared = output / 'final-prepared.json'
    prepared_document = {
        'schema': 'mcpcli-paired-preparation/v1', 'source_sha': source_sha, 'version': version,
        'tool_version': f'{version}+{source_sha}', 'packages': final_packages,
    }
    write_new(prepared, prepared_document)
    observed_prepared, prepared_sha = read_json_with_digest(prepared)
    if observed_prepared != prepared_document:
        raise ValueError('final-prepared.json changed before archive checks.')
    scripts = root / 'scripts'
    validation_path = output / 'validation.json'
    smoke_output = output / 'smoke'
    run_owned(
        [sys.executable, scripts / 'validate-release-packages.py', packages_dir, version, 'paired',
         '--source-sha', source_sha, '--output', validation_path],
        cwd=root, output=output / 'validate', timeout=300,
        environment=child_env, redaction_environment=os.environ,
    )
    run_owned(
        [sys.executable, scripts / 'smoke-paired-tool.py', '--staging', packages_dir,
         '--prepared', prepared, '--preparation-sha256', prepared_sha, '--output', smoke_output],
        cwd=root, output=output / 'tool-check', timeout=900,
        environment=child_env, redaction_environment=os.environ,
    )
    run_owned(
        [sys.executable, scripts / 'smoke_bootstrap_consumer.py', version, packages_dir, output / 'consumer'],
        cwd=root, output=output / 'consumer-check', timeout=300,
        environment=child_env, redaction_environment=os.environ,
    )
    require_clean_source(root, source_sha)
    require_clean_builds(root, source_sha)
    _recheck_release_inputs(
        packages_dir, version, final_packages, release_manifest_path, manifest_summary['sha256'], 'archive checks',
    )
    evidence_changed = 'final-prepared.json changed during archive checks.'
    require_unchanged_preparation(prepared, prepared_sha, evidence_changed)
    validate_validation_receipt(validation_path, source_sha, version, final_packages)
    smoke_doc, _ = validate_smoke_receipt(smoke_output / 'smoke.json', source_sha, version, final_packages)
    if smoke_doc['preparation_sha256'] != prepared_sha:
        raise ValueError('Tool smoke receipt preparation_sha256 does not match final-prepared.json.')
    consumer_log = output / 'consumer/build.log'
    if consumer_log.is_symlink() or not consumer_log.is_file():
        raise ValueError(f'Consumer smoke build log is missing: {consumer_log}')
    compiler_bytes = consumer_log.read_bytes()
    compiler_text = compiler_bytes.decode('utf-8', errors='replace')
    if sanitized(compiler_text) != compiler_text:
        raise ValueError('Consumer smoke build log contains a credential or private key.')
    if 'MCPCLI001' not in compiler_text:
        raise ValueError('Consumer smoke build log does not contain MCPCLI001.')
    consumer_cmd = output / 'consumer-check.command.json'
    cmd_doc, consumer_cmd_sha = read_strict_json(consumer_cmd, 'consumer command receipt')
    if type(cmd_doc.get('exitCode')) is not int or cmd_doc['exitCode'] != 0:
        raise ValueError('Consumer command receipt did not record exitCode=0.')
    require_unchanged_preparation(prepared, prepared_sha, evidence_changed)
    write_new(output / 'consumer.json', {
        'schema': 'mcpcli-central-consumer/v1', 'status': 'passed', 'source_sha': source_sha,
        'version': version, 'packages': final_packages, 'exit_code': 0, 'warning_code': 'MCPCLI001',
        'compiler_sha256': hashlib.sha256(compiler_bytes).hexdigest(), 'command_sha256': consumer_cmd_sha,
    })


def verify_candidate(
    *,
    packages_dir: Path,
    version: str,
    source_sha: str,
    validation_path: Path,
    smoke_path: Path,
    consumer_path: Path,
    ci_receipt_path: Path,
    acceptance_path: Path,
    output: Path,
    release_manifest_path: Path,
    ci_prepared_path: Path,
    readme_path: Path | None = None,
    expected_actor: str | None = None,
    require_clean_git: bool = False,
    check_projects: bool = False,
    root: Path = ROOT,
    now: datetime | None = None,
) -> dict:
    validate_version(version)
    validate_sha40(source_sha, 'source_sha')
    if release_manifest_path is None:
        raise ValueError('release-manifest.json path is required.')
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError(f'Verification receipt already exists and will not be overwritten: {output}')
    _require_output_outside_packages(output, packages_dir, release_manifest_path)

    if require_clean_git:
        if output.resolve().is_relative_to(Path(root).resolve()):
            raise ValueError(f'Candidate verification output must be outside repository root: {output}')
        require_clean_source(root, source_sha)
        if check_projects:
            require_clean_builds(root, source_sha)

    packaging = None
    if check_projects:
        packaging = check_project_packaging(root=root)
        if require_clean_git:
            require_clean_source(root, source_sha)
            require_clean_builds(root, source_sha)

    effective_readme = (
        _require_committed_readme(root, source_sha, readme_path)
        if require_clean_git and readme_path is not None
        else readme_path
    )
    final_packages, manifest_summary = inspect_final_archives(
        packages_dir, version, source_sha,
        readme_path=effective_readme,
        release_manifest_path=release_manifest_path,
    )

    ci_fixture_packages, ci_prepared_sha = validate_ci_fixture_prepared(ci_prepared_path, source_sha)
    _, ci_receipt_sha, ci_completed_at = validate_ci_receipt(
        ci_receipt_path, source_sha, ci_fixture_packages, now=now,
    )

    _, validation_sha = validate_validation_receipt(validation_path, source_sha, version, final_packages)
    _, smoke_sha = validate_smoke_receipt(smoke_path, source_sha, version, final_packages)
    _, consumer_sha = validate_consumer_receipt(consumer_path, source_sha, version, final_packages)

    ci_fixture_digests = set(ci_fixture_packages.values())
    acceptance, acceptance_sha = validate_central_acceptance(
        acceptance_path,
        source_sha=source_sha,
        version=version,
        final_packages=final_packages,
        ci_receipt_sha256=ci_receipt_sha,
        ci_completed_at=ci_completed_at,
        ci_fixture_digests=ci_fixture_digests,
        expected_actor=expected_actor,
        readme_path=effective_readme,
        root=root,
        now=now,
        require_clean_git=require_clean_git,
    )

    receipt = {
        'schema': 'mcpcli-central-release-verification/v1',
        'status': 'passed',
        'non_publishing': True,
        'source_sha': source_sha,
        'version': version,
        'ci_fixture_packages': ci_fixture_packages,
        'final_packages': final_packages,
        'signed_public_packages': {},
        'receipts': {
            'ci_prepared_sha256': ci_prepared_sha,
            'ci_receipt_sha256': ci_receipt_sha,
            'release_manifest_sha256': manifest_summary['sha256'],
            'validation_sha256': validation_sha,
            'smoke_sha256': smoke_sha,
            'consumer_sha256': consumer_sha,
            'acceptance_sha256': acceptance_sha,
        },
        'approved_by': acceptance['approved_by'],
        'decided_at_utc': acceptance['decided_at_utc'],
        'timing_exception': acceptance['timing_exception'],
    }
    for key in ('release_run_id', 'artifact_digest'):
        if key in acceptance:
            receipt[key] = acceptance[key]
    if packaging is not None:
        receipt['project_packaging'] = packaging
    _recheck_release_inputs(
        packages_dir, version, final_packages, release_manifest_path, manifest_summary['sha256'], 'candidate archives',
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    write_new(output, receipt)
    return receipt


def validate_candidate_project_packaging(projects: object) -> None:
    if not isinstance(projects, dict) or not projects:
        raise ValueError('Candidate verification receipt requires project_packaging evidence.')
    packable_ids = []
    for path, properties in projects.items():
        if (not safe_archive_path(path) or not path.endswith('.csproj')
                or not isinstance(properties, dict) or set(properties) != PACKAGING_PROPERTIES
                or not isinstance(properties['PackageId'], str)
                or any(properties[key] not in ('true', 'false') for key in PACKAGING_PROPERTIES - {'PackageId'})):
            raise ValueError(f'Candidate project_packaging has invalid properties for {path!r}.')
        packable = properties['IsPackable'] == 'true'
        if properties['HexalithVerifyPublishedPackage'] != properties['IsPackable'] or (
            packable and properties['IsTestProject'] != 'false'
        ):
            raise ValueError(f'Candidate project_packaging has invalid release properties for {path!r}.')
        if packable:
            packable_ids.append(properties['PackageId'])
    if sorted(packable_ids) != SORTED_PAIR:
        raise ValueError('Candidate project_packaging must approve exactly the manifest package pair.')


def verify_published(
    *,
    publication_path: Path,
    packages_dir: Path,
    source_sha: str,
    version: str,
    output: Path,
    candidate_receipt_path: Path,
    readme_path: Path | None = None,
) -> dict:
    validate_version(version)
    validate_sha40(source_sha, 'source_sha')
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError(f'Publication verification receipt already exists: {output}')
    _require_output_outside_packages(output, packages_dir)

    final_packages, _ = inspect_final_archives(packages_dir, version, source_sha, readme_path=readme_path)

    candidate, candidate_sha = read_strict_json(candidate_receipt_path, 'candidate verification receipt')
    _require_receipt_keys(candidate, CANDIDATE_REQUIRED_KEYS, 'Candidate verification receipt',
                          optional=CANDIDATE_OPTIONAL_KEYS)
    if candidate.get('schema') != 'mcpcli-central-release-verification/v1' or candidate.get('status') != 'passed':
        raise ValueError('Candidate verification receipt must be a passing mcpcli-central-release-verification/v1.')
    if candidate.get('non_publishing') is not True:
        raise ValueError('Candidate verification receipt must record non_publishing=true.')
    if candidate.get('signed_public_packages') != {}:
        raise ValueError('Candidate verification receipt must record an empty signed_public_packages map.')
    if candidate.get('source_sha') != source_sha:
        raise ValueError(
            f"Source SHA mismatch in candidate receipt: expected {source_sha}, found {candidate.get('source_sha')!r}."
        )
    if candidate.get('version') != version:
        raise ValueError(
            f"Version mismatch in candidate receipt: expected {version}, found {candidate.get('version')!r}."
        )
    _check_package_map(final_packages, candidate.get('final_packages'), 'candidate receipt')
    receipt_hashes = candidate.get('receipts')
    if not isinstance(receipt_hashes, dict) or set(receipt_hashes) != CANDIDATE_RECEIPT_HASH_KEYS:
        raise ValueError(f'Candidate verification receipt requires receipt hashes {sorted(CANDIDATE_RECEIPT_HASH_KEYS)}.')
    for name, sha in receipt_hashes.items():
        validate_sha64(sha, f'Candidate verification receipt {name}')
    validate_human_actor(candidate.get('approved_by'))
    parse_utc_timestamp(candidate.get('decided_at_utc'), 'candidate receipt decided_at_utc')
    _validate_timing_claim(candidate['timing_exception'], 'Candidate verification receipt')
    validate_candidate_project_packaging(candidate.get('project_packaging'))

    raw_ci_fixtures = candidate.get('ci_fixture_packages')
    if not isinstance(raw_ci_fixtures, dict) or not raw_ci_fixtures:
        raise ValueError('Candidate verification receipt must include a non-empty ci_fixture_packages map.')
    prefix = f'{PAIR[0]}.'
    ci_name = next((name for name in raw_ci_fixtures if name.startswith(prefix) and name.endswith('.nupkg')), '')
    ci_version = ci_name.removeprefix(prefix).removesuffix('.nupkg')
    try:
        validate_version(ci_version)
    except ValueError as error:
        raise ValueError('Candidate ci_fixture_packages must name the exact manifest pair at a common valid version.') from error
    ci_fixture_packages = validate_ci_fixture_package_map(raw_ci_fixtures, ci_version, 'Candidate ci_fixture_packages')
    ci_fixture_digests = set(ci_fixture_packages.values())
    final_digests = set(final_packages.values())
    if not ci_fixture_digests.isdisjoint(final_digests):
        raise ValueError('Candidate verification receipt ci_fixture_packages overlaps final_packages hashes.')

    pub, pub_sha = read_strict_json(publication_path, 'hexalith-package-publication.v1.json')
    expected_fields = {
        'schema', 'repository', 'sha', 'version', 'artifactRun', 'artifactId', 'artifactDigest', 'packages',
    }
    if set(pub) != expected_fields or pub['schema'] != 'hexalith.package-publication.v1':
        raise ValueError('Post-publish inventory must match schema hexalith.package-publication.v1.')
    if pub['repository'] != REPOSITORY:
        raise ValueError(f'Post-publish inventory repository must be {REPOSITORY}.')
    if pub['sha'] != source_sha:
        raise ValueError(
            f"Source SHA mismatch in hexalith-package-publication.v1.json: expected {source_sha}, found {pub['sha']!r}."
        )
    if pub['version'] != version:
        raise ValueError(
            f"Version mismatch in hexalith-package-publication.v1.json: expected {version}, found {pub['version']!r}."
        )
    if any(type(pub[key]) is not int or pub[key] < 1 for key in ('artifactRun', 'artifactId')):
        raise ValueError('Post-publish inventory has invalid artifactRun or artifactId.')
    if not isinstance(pub['artifactDigest'], str) or ARTIFACT_DIGEST_RE.fullmatch(pub['artifactDigest']) is None:
        raise ValueError('Post-publish inventory has invalid artifactDigest.')
    for candidate_key, publication_key in (('release_run_id', 'artifactRun'), ('artifact_digest', 'artifactDigest')):
        if candidate_key in candidate and (
            type(candidate[candidate_key]) is not type(pub[publication_key])
            or candidate[candidate_key] != pub[publication_key]
        ):
            raise ValueError(f'Post-publish inventory {publication_key} differs from candidate receipt.')
    entries = pub['packages']
    if not isinstance(entries, list):
        raise ValueError('Post-publish inventory packages must be an array.')
    identities = [item.get('id') for item in entries if isinstance(item, dict)]
    if len(entries) != len(SORTED_PAIR) or identities != SORTED_PAIR:
        raise ValueError(f'Post-publish inventory packages must list exact sorted pair {SORTED_PAIR}.')

    signed_public_packages: dict[str, str] = {}
    for entry in entries:
        if set(entry) != {'id', 'archiveSha256', 'files'}:
            raise ValueError(f"Post-publish inventory entry for {entry.get('id')!r} has invalid keys.")
        pkg_id = entry['id']
        filename = f'{pkg_id}.{version}.nupkg'
        signed_sha = validate_sha64(entry['archiveSha256'], f'published {filename} archiveSha256')
        if signed_sha in final_digests:
            raise ValueError(
                f'Post-publish archiveSha256 for {filename} equals an unsigned final archive hash; '
                'signed nuget.org archive hash must be distinct.'
            )
        if signed_sha in ci_fixture_digests:
            raise ValueError(
                f'Post-publish archiveSha256 for {filename} matches a CI fixture hash and is rejected.'
            )
        if signed_sha in signed_public_packages.values():
            raise ValueError(f'Post-publish inventory reuses a signed archive hash for {filename}.')
        claimed_files = entry['files']
        if not isinstance(claimed_files, dict) or not claimed_files:
            raise ValueError(f'Post-publish inventory files map is empty for {pkg_id}.')
        seen_paths: set[str] = set()
        for name, file_sha in claimed_files.items():
            if not safe_archive_path(name) or name.casefold() == '.signature.p7s' or name.casefold() in seen_paths:
                raise ValueError(f'Post-publish inventory has unsafe or duplicate file path {name!r} in {pkg_id}.')
            validate_sha64(file_sha, f'published {pkg_id}:{name}')
            seen_paths.add(name.casefold())
        local_files = payload_map_from_nupkg(Path(packages_dir) / filename)
        if claimed_files != local_files:
            raise ValueError(
                f'Post-publish nonsignature payload differs from final archive for {filename}.'
            )
        signed_public_packages[filename] = signed_sha

    _check_package_map(
        final_packages, packages(packages_dir, version, max_archive_bytes=MAX_ARCHIVE_BYTES), 'published verification archives',
    )

    receipt = {
        'schema': 'mcpcli-central-publication-verification/v1',
        'status': 'passed',
        'source_sha': source_sha,
        'version': version,
        'repository': pub['repository'],
        'artifact_run': pub['artifactRun'],
        'artifact_id': pub['artifactId'],
        'artifact_digest': pub['artifactDigest'],
        'ci_fixture_packages': ci_fixture_packages,
        'final_packages': final_packages,
        'signed_public_packages': dict(sorted(signed_public_packages.items())),
        'publication_inventory_sha256': pub_sha,
        'candidate_receipt_sha256': candidate_sha,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    write_new(output, receipt)
    return receipt


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='command', required=True)

    checks = subparsers.add_parser('check-archives', help='Run local checks against the downloaded final archives.')
    checks.add_argument('--packages-dir', type=Path, required=True)
    checks.add_argument('--version', required=True)
    checks.add_argument('--source-sha', required=True)
    checks.add_argument('--release-manifest', type=Path, required=True)
    checks.add_argument('--output', type=Path, required=True)

    cand = subparsers.add_parser('verify-candidate', help='Verify final release candidate archives and receipts.')
    cand.add_argument('--packages-dir', type=Path, required=True)
    cand.add_argument('--version', required=True)
    cand.add_argument('--source-sha', required=True)
    cand.add_argument('--validation', type=Path, required=True)
    cand.add_argument('--smoke', type=Path, required=True)
    cand.add_argument('--consumer', type=Path, required=True)
    cand.add_argument('--ci-receipt', type=Path, required=True)
    cand.add_argument('--acceptance', type=Path, required=True)
    cand.add_argument('--output', type=Path, required=True)
    cand.add_argument('--release-manifest', type=Path, required=True)
    cand.add_argument('--ci-prepared', type=Path, required=True)
    cand.add_argument('--expected-actor', required=True, help='Independently confirmed approver GitHub login.')

    pub = subparsers.add_parser('verify-published', help='Verify hexalith-package-publication.v1.json against final archives.')
    pub.add_argument('--publication', type=Path, required=True)
    pub.add_argument('--packages-dir', type=Path, required=True)
    pub.add_argument('--version', required=True)
    pub.add_argument('--source-sha', required=True)
    pub.add_argument('--output', type=Path, required=True)
    pub.add_argument('--candidate-receipt', type=Path, required=True)
    pub.add_argument('--readme', type=Path)

    proj = subparsers.add_parser('check-projects', help='Verify IsPackable and HexalithVerifyPublishedPackage across the solution.')
    proj.add_argument('--solution', default='Hexalith.McpCli.slnx')
    proj.add_argument('--output', type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        require_evidence_credentials()
        if args.command == 'check-archives':
            check_archives(
                packages_dir=args.packages_dir,
                version=args.version,
                source_sha=args.source_sha,
                release_manifest_path=args.release_manifest,
                output=args.output,
            )
        elif args.command == 'verify-candidate':
            verify_candidate(
                packages_dir=args.packages_dir,
                version=args.version,
                source_sha=args.source_sha,
                validation_path=args.validation,
                smoke_path=args.smoke,
                consumer_path=args.consumer,
                ci_receipt_path=args.ci_receipt,
                acceptance_path=args.acceptance,
                output=args.output,
                release_manifest_path=args.release_manifest,
                ci_prepared_path=args.ci_prepared,
                readme_path=ROOT / 'README.md',
                expected_actor=args.expected_actor,
                require_clean_git=True,
                check_projects=True,
                root=ROOT,
            )
        elif args.command == 'verify-published':
            verify_published(
                publication_path=args.publication,
                packages_dir=args.packages_dir,
                source_sha=args.source_sha,
                version=args.version,
                output=args.output,
                candidate_receipt_path=args.candidate_receipt,
                readme_path=args.readme,
            )
        else:
            if args.output and (args.output.exists() or args.output.is_symlink()):
                raise ValueError(f'Project packaging receipt already exists: {args.output}')
            result = check_project_packaging(solution=args.solution)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                write_new(args.output, {'schema': 'mcpcli-project-packaging/v1', 'status': 'passed', 'projects': result})
        return 0
    except ShortEvidenceCredentialError as error:
        print(f'Central release verification failed: {error}', file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, zipfile.BadZipFile, ElementTree.ParseError,
            subprocess.SubprocessError) as error:
        print(f'Central release verification failed: {failure_detail(error)}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
