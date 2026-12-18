#!/usr/bin/env python3
"""Bounded CI preparation and acceptance for the existing isolated semantic lane."""
from __future__ import annotations

import ctypes
import ctypes.util
import base64
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_cohort
import native_audit
import native_sources

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from evidence_redaction import require_evidence_credentials, sanitized, sanitized_values, sanitized_xml
from product_packages import canonical_digest, source_changes, source_sha
from retained_output import OUTPUT_LIMIT, read_capped
PROJECT = 'tests/Hexalith.McpCli.Integration.Tests'
TESTS = ROOT / PROJECT / 'bin/Release/net11.0/Hexalith.McpCli.Integration.Tests.dll'
MODULES = native_cohort.MODULES
# Published Testing.Integration remains independent of these test-owned launched SDK hosts.
EVENTSTORE_COHORT = native_cohort.COHORT
# Source owners select their published Tenants packages and assembly version from this cohort.
TENANTS_COHORT = native_cohort.TENANT_COHORTS[EVENTSTORE_COHORT]
NATIVE_SELECTION = ROOT / 'tools/live-topology/native-runtime-current.json'
PACKAGE_GATEWAY = 'tests/Hexalith.McpCli.EventStoreGateway.TestHost/Hexalith.McpCli.EventStoreGateway.TestHost.csproj'
MODULE_AUDIT_PROJECTS = (PACKAGE_GATEWAY,
    'tests/Hexalith.McpCli.AppHost/Hexalith.McpCli.AppHost.csproj',
    'tests/Hexalith.McpCli.ConformanceHost/Hexalith.McpCli.ConformanceHost.csproj',
    PROJECT + '/Hexalith.McpCli.Integration.Tests.csproj')
SERVICES = {'sentry', 'redis', 'placement', 'scheduler'}
NAMESPACES = {'user', 'pid', 'net', 'mnt'}
OWNER_FILE = '.mcpcli-ci-owner'
DEFAULT_EVIDENCE_PATH = 'TestResults/live-ci'
COMMAND_CHANNEL_LIMIT = OUTPUT_LIMIT
ASPIRE_CLI_URL = 'https://github.com/microsoft/aspire/releases/download/v17.0.1/aspire-cli-linux-x64-17.0.1.tar.gz'
ASPIRE_CLI_SHA256 = '4ac8848f88ed56312c42bffa72916483f14ffd58fab98228a50efe555c0dc3d7'
# Exact root selections are a closed policy; owner projects use their native net11 graph.
NATIVE_FOLDERS_VERSION = '2.7.1'
SOURCE_PACKAGE_VERSIONS = {
    'Google.Protobuf': ('Include', '3.36.2'),
    'Grpc.Core.Api': ('Include', '2.85.0'),
    'Grpc.Net.Client': ('Include', '2.85.0'),
    'Grpc.Net.Common': ('Include', '2.85.0'),
    'Grpc.Reflection': ('Include', '2.85.0'),
    'Microsoft.Extensions.AI.Abstractions': ('Include', '11.0.0'),
    'Microsoft.Extensions.Caching.Abstractions': ('Include', '11.0.0'),
    'Hexalith.Commons.UniqueIds': ('Update', '3.0.9'),
    'Microsoft.CodeAnalysis.Analyzers': ('Update', '5.12.0'),
    'Microsoft.CodeAnalysis.Common': ('Update', '5.12.0'),
    'Microsoft.CodeAnalysis.CSharp': ('Update', '5.12.0'),
    'StackExchange.Redis': ('Update', '3.5.0'),
}


def current_runtime_profile() -> dict:
    """Load only the finite current toolchain and its exact pinned native binary map."""
    path = ROOT / 'tools/live-topology/runtime-profile-current.json'
    value = json.loads(path.read_text())
    expected = {'aspire': '17.0.1', 'dapr': '1.19.1', 'daprd': '1.19.3'}
    if value.get('schemaVersion') != 1 or value.get('profile') != 'current-sdk51-aspire1701-dapr1193' \
            or set(value.get('tools', {})) != set(expected):
        raise ValueError('The exact finite current runtime profile is required.')
    if value.get('managedTestHosts') != {'runtime': '11.0.1', 'targetFramework': 'net11.0',
            'projects': ['Hexalith.McpCli.AppHost', 'Hexalith.McpCli.Integration.Tests'],
            'resourceLaunch': {'rollForward': 'Disable', 'highestInstalledRuntime': '11.0.1',
                               'resources': ['eventstore', 'tenants', 'parties', 'projects', 'projects-workers']}}:
        raise ValueError('The exact current owned managed test-host runtime is required.')
    for name, version in expected.items():
        item = value['tools'][name]
        if item.get('version') != version or any(not re.fullmatch('[0-9a-f]{64}', item.get(key, ''))
                for key in ('archiveSha256', 'binarySha256')):
            raise ValueError('Current runtime tool identity or checksum is invalid: ' + name)
    if value['tools']['aspire'].get('url') != ASPIRE_CLI_URL or value['tools']['aspire']['archiveSha256'] != ASPIRE_CLI_SHA256:
        raise ValueError('Current Aspire archive differs from its pinned official release.')
    binaries = value.get('binaries', {})
    if binaries.get('file') != 'binaries-current.json' or binaries.get('sha256') != hashlib.sha256(
            (path.parent / 'binaries-current.json').read_bytes()).hexdigest():
        raise ValueError('The current runtime binary manifest changed or is unbound.')
    return value


def current_managed_runtime_selection(output: str) -> dict:
    """Refuse any missing or newer framework than the exact current runtime image."""
    names = {'Microsoft.NETCore.App', 'Microsoft.AspNetCore.App'}
    found = {name: [] for name in names}
    for line in output.splitlines():
        parts = line.split()
        if parts and parts[0] in names:
            if len(parts) < 3 or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', parts[1]):
                raise ValueError('Current native resources require a stable, measured managed runtime inventory.')
            found[parts[0]].append(tuple(map(int, parts[1].split('.'))))
    if any(not versions or max(versions) != (11, 0, 1) for versions in found.values()):
        raise ValueError('Current native resources require highest installed Core and ASP.NET runtime 11.0.1.')
    return {name: '11.0.1' for name in sorted(names)}


def verify_current_tool_bytes(profile: dict, paths: dict) -> None:
    """A version string alone cannot authenticate an installed executable."""
    if set(paths) != {'aspire', 'dapr', 'daprd'}:
        raise ValueError('The complete exact current executable set is required.')
    for name, path in paths.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != profile['tools'][name]['binarySha256']:
            raise ValueError('Current runtime executable hash mismatch: ' + name)


def require_current_runtime_profile(prepared: dict) -> dict:
    profile = current_runtime_profile()
    path = ROOT / 'tools/live-topology/runtime-profile-current.json'
    if prepared.get('runtimeProfile') != {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                         'binariesSha256': profile['binaries']['sha256']}:
        raise ValueError('The prepared current runtime profile changed or is missing.')
    # Inspect the prepared host through the same PATH selection that its children use.
    if shutil.which('dotnet') != prepared['tools']['executables']['dotnet']['path']:
        raise ValueError('The current PATH no longer selects the prepared dotnet executable.')
    managed = current_managed_runtime_selection(subprocess.check_output(
        ['dotnet', '--list-runtimes'], timeout=30, text=True))
    if prepared['tools'].get('managedResourceRuntimes') != managed:
        raise ValueError('The prepared managed resource runtime selection changed or is missing.')
    verify_current_tool_bytes(profile, {name: prepared['tools']['executables'][name]['path'] for name in ('aspire', 'dapr')}
                              | {'daprd': str(Path.home() / '.dapr/bin/daprd')})
    return profile


def save(path: Path, value, *, environment=None) -> None:
    require_evidence_credentials(environment)
    path.write_text(sanitized(json.dumps(value, indent=2), environment=environment) + '\n')


def live_report_path(evidence: Path) -> Path:
    path = evidence / 'ci-live.json'
    try:
        status = path.lstat()
    except FileNotFoundError:
        return path
    if stat.S_ISLNK(status.st_mode):
        raise ValueError('The ci-live.json report must not be a symbolic link.')
    if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
        raise ValueError('The ci-live.json report must be a regular file with one link.')
    return path


FINAL_REPORT_FAILURE_NOTE = 'Unable to publish final live report'
STAGED_REPORT_CLEANUP_NOTE = 'Unable to remove staged live report'
BOUNDARY_STAGE_CLEANUP_NOTE = 'Unable to remove staged boundary receipt'
BOUNDARY_ROLLBACK_NOTE = 'Unable to roll back boundary receipt'
LIVE_STAGE_CLEANUP_NOTE = 'Unable to remove private live diagnostics'
LIVE_DIAGNOSTICS_FAILURE_NOTE = 'Additional live diagnostics failure'
PRIVATE_SCRATCH_CLEANUP_NOTE = 'Unable to remove private scratch directory'


def remove_private_directory(private: Path, evidence: Path, *,
                             expected_identity: os.stat_result | None = None,
                             expected_parent: Path | None = None) -> None:
    """Remove only an unlinked canonical live-* scratch directory distinct from evidence and ROOT."""
    if not isinstance(private, Path) or not private.is_absolute() or private.parent == private or '..' in private.parts:
        raise ValueError('Private scratch directory must be an absolute normalized directory path.')
    if not private.name.startswith('live-') or len(private.name) <= len('live-'):
        raise ValueError('Private scratch directory must be a live-* scratch directory.')
    try:
        status = private.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
        raise ValueError('Private scratch directory must be an unlinked directory.')
    if any(folder.is_symlink() for folder in private.parents):
        raise ValueError('Private scratch directory must not traverse symbolic links.')
    resolved_private = private.resolve(strict=True)
    if resolved_private != private:
        raise ValueError('Private scratch directory must be an unlinked canonical directory.')
    if expected_parent is not None:
        if any(folder.is_symlink() for folder in (expected_parent, *expected_parent.parents)):
            raise ValueError('Expected private scratch parent must not traverse symbolic links.')
        if resolved_private.parent != expected_parent.resolve(strict=True):
            raise ValueError('Private scratch directory is outside the expected temporary root.')
    resolved_evidence = evidence.resolve()
    if (resolved_private == resolved_evidence
            or resolved_evidence.is_relative_to(resolved_private)
            or resolved_private.is_relative_to(resolved_evidence)):
        raise ValueError('Private scratch directory must not alias or overlap the evidence directory.')
    resolved_root = ROOT.resolve()
    if resolved_private == resolved_root or resolved_root.is_relative_to(resolved_private):
        raise ValueError('Private scratch directory must not alias or contain the repository root.')
    for protected, label in ((resolved_evidence, 'the evidence directory'), (resolved_root, 'the repository root')):
        for ancestor in (protected, *protected.parents):
            try:
                protected_stat = ancestor.stat()
            except FileNotFoundError:
                continue
            if os.path.samestat(status, protected_stat):
                raise ValueError(f'Private scratch directory must not alias or contain {label}.')
    with diagnostic_directory(private.parent) as parent:
        with diagnostic_directory(private.name, parent=parent, missing_ok=True) as target:
            if target is None:
                return
            target_stat = os.fstat(target)
            if not stat.S_ISDIR(target_stat.st_mode) or not os.path.samestat(target_stat, status):
                raise ValueError('Private scratch directory changed before cleanup.')
            if expected_identity is not None and not os.path.samestat(target_stat, expected_identity):
                raise ValueError('Private scratch directory identity changed before cleanup.')
            shutil.rmtree(private.name, dir_fd=parent)


def cleanup_private_directory(private: Path | None, evidence: Path, *,
                              expected_identity: os.stat_result | None = None,
                              expected_parent: Path | None = None,
                              active_failure: BaseException | None = None) -> None:
    if private is None:
        return
    try:
        remove_private_directory(private, evidence,
                                 expected_identity=expected_identity,
                                 expected_parent=expected_parent)
    except BaseException as cleanup_error:
        if active_failure is None:
            raise
        if not isinstance(cleanup_error, Exception):
            raise_diagnostic_failures(active_failure, cleanup_error)
        add_live_publication_note(active_failure, PRIVATE_SCRATCH_CLEANUP_NOTE, cleanup_error)


def render_live_diagnostic(message: Callable[[], str], fallback: str) -> str:
    try:
        return sanitized(message())
    except Exception:
        return fallback


def add_live_publication_note(primary: BaseException, label: str, secondary: Exception) -> None:
    detail = render_live_diagnostic(lambda: live_error_detail(secondary), '[Details unavailable]')
    primary.add_note(f'{label}: {detail}')


@contextmanager
def preserve_live_publication_control(active: BaseException | None, label: str) -> Iterator[None]:
    """Ordinary cleanup failure cannot replace a process-control interruption."""
    try:
        yield
    except Exception as cleanup_error:
        if active is None or isinstance(active, Exception):
            raise
        add_live_publication_note(active, label, cleanup_error)


def save_live_report(evidence: Path, report: dict) -> None:
    require_evidence_credentials()
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=evidence, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(sanitized(json.dumps(report, indent=2)) + '\n')
            stream.close()
            # Recheck at publication. Replacement never opens or truncates the target inode.
            staged.replace(live_report_path(evidence))
        finally:
            with preserve_live_publication_control(sys.exception(), STAGED_REPORT_CLEANUP_NOTE):
                staged.unlink(missing_ok=True)


@contextmanager
def publish_boundary_receipt(evidence: Path, document: dict) -> Iterator[tuple[Path, str]]:
    """Keep rollback active until the report referencing the new receipt is published."""
    require_evidence_credentials()
    receipt_path = evidence / BOUNDARY_RECEIPT_FILE
    if receipt_path.is_symlink() or receipt_path.exists():
        raise ValueError('CI requires a fresh prepared evidence directory without an existing boundary receipt.')
    content = (sanitized(json.dumps(document, indent=2)) + '\n').encode('utf-8')
    receipt_sha256 = hashlib.sha256(content).hexdigest()
    identity = None
    staged = None
    try:
        try:
            with tempfile.NamedTemporaryFile(mode='wb', dir=evidence, delete=False) as stream:
                staged = Path(stream.name)
                # Record the inode before linking so cancellation at the syscall return
                # can still distinguish our receipt from a pre-existing artifact.
                identity = os.fstat(stream.fileno())
                stream.write(content)
            try:
                # Hard-link publication never follows symlinks and atomically refuses existing targets.
                os.link(staged, receipt_path)
            except FileExistsError as error:
                raise ValueError('CI requires a fresh prepared evidence directory without an existing boundary receipt.') from error
        finally:
            if staged is not None:
                with preserve_live_publication_control(sys.exception(), BOUNDARY_STAGE_CLEANUP_NOTE):
                    staged.unlink(missing_ok=True)
        yield receipt_path.resolve(), receipt_sha256
    except BaseException as error:
        if identity is not None:
            with preserve_live_publication_control(error, BOUNDARY_ROLLBACK_NOTE):
                try:
                    if os.path.samestat(identity, receipt_path.lstat()):
                        receipt_path.unlink()
                except FileNotFoundError:
                    pass
        raise


def publish_final_live_report(evidence: Path, report: dict, *, boundary_document: dict | None = None,
                              active_failure: BaseException | None = None) -> None:
    """Preserve an active phase failure, or roll back a failed success publication."""
    passing = report['result'] in ('passed', 'boundary-passed')
    try:
        if boundary_document is None:
            save_live_report(evidence, report)
        else:
            with publish_boundary_receipt(evidence, boundary_document) as (path, sha256):
                report['boundaryReceipt'] = {'path': str(path), 'sha256': sha256}
                save_live_report(evidence, report)
    except BaseException as error:
        if passing:
            # Only discard a reference published by this phase. A remaining run's
            # verified boundary belongs to its already completed predecessor.
            if boundary_document is not None:
                report.pop('boundaryReceipt', None)
            report.update(result='failed', fullLiveAccepted=False, error=f'{type(error).__name__}: {error}')
            try:
                save_live_report(evidence, report)
            except Exception as refusal_error:
                raise error from refusal_error
        elif report['result'] == 'failed' and active_failure is not None and isinstance(error, Exception):
            add_live_publication_note(active_failure, FINAL_REPORT_FAILURE_NOTE, error)
            return
        raise


def read_receipt_bytes(path: Path) -> bytes:
    def open_receipt(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    with open(path, 'rb', opener=open_receipt) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f'The {path.name} receipt must be a regular file.')
        data, size = read_capped(stream, COMMAND_CHANNEL_LIMIT)
        if data is None:
            raise ValueError(f'The {path.name} receipt exceeds the evidence capture limit ({size} bytes).')
        return data


def native_catalog_bundle_receipt(path: Path) -> dict:
    """Bind the exact bundle manifest and verify its closed, regular file tree."""
    def unique_object(entries: list[tuple[str, object]]) -> dict:
        value = dict(entries)
        if len(value) != len(entries):
            raise ValueError('The prepared native catalog bundle manifest contains duplicate keys.')
        return value

    if not path.is_absolute() or not path.is_dir() or any(folder.is_symlink() for folder in (path, *path.parents)):
        raise ValueError('The prepared native catalog bundle must use existing unlinked directories.')
    manifest = read_receipt_bytes(path / 'manifest.json')
    document = json.loads(manifest, object_pairs_hook=unique_object)
    if not isinstance(document, dict) or set(document) != {'schemaVersion', 'files'} \
            or type(document['schemaVersion']) is not int or document['schemaVersion'] != 1 or not isinstance(document['files'], dict):
        raise ValueError('The prepared native catalog bundle manifest schema is invalid.')
    files = document['files'].copy()
    if 'evidence.json' not in files or not all(any(name.startswith(owner + '/') for name in files)
                                                 for owner in ('tenants', 'parties', 'projects')):
        raise ValueError('The prepared native catalog bundle is missing required owners or evidence.')
    if any(not isinstance(digest, str) or re.fullmatch(r'[0-9a-f]{64}', digest) is None for digest in files.values()):
        raise ValueError('The prepared native catalog bundle manifest contains an invalid file SHA-256.')

    def open_bundle_file(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    def verify_directory(directory: Path) -> None:
        entries = list(directory.iterdir())
        if not entries:
            raise ValueError('The prepared native catalog bundle contains an unsealed empty directory.')
        for entry in entries:
            mode = entry.lstat().st_mode
            relative = entry.relative_to(path).as_posix()
            if stat.S_ISDIR(mode):
                verify_directory(entry)
            elif not stat.S_ISREG(mode):
                raise ValueError('The prepared native catalog bundle contains a linked or non-regular entry.')
            elif relative != 'manifest.json':
                expected = files.pop(relative, None)
                if expected is None or (relative != 'evidence.json' and relative.split('/')[0]
                                        not in ('tenants', 'parties', 'projects')):
                    raise ValueError('The prepared native catalog bundle contains an extra file: ' + relative)
                with open(entry, 'rb', opener=open_bundle_file) as stream:
                    status = os.fstat(stream.fileno())
                    if not stat.S_ISREG(status.st_mode) or status.st_size == 0:
                        raise ValueError('The prepared native catalog bundle file is empty or non-regular: ' + relative)
                    actual = hashlib.file_digest(stream, 'sha256').hexdigest()
                if actual != expected:
                    raise ValueError('The prepared native catalog bundle file hash differs: ' + relative)

    verify_directory(path)
    if files:
        raise ValueError('The prepared native catalog bundle is missing files from its manifest.')
    return {'path': str(path), 'sha256': hashlib.sha256(manifest).hexdigest()}


def read_command_channel(stream, environment=None, *, sanitize=sanitized) -> tuple[str, int]:
    content, size = read_capped(stream, COMMAND_CHANNEL_LIMIT)
    if content is not None:
        return sanitize(content.decode(errors='replace'), environment=environment), 0
    # Redaction needs the complete channel. A retained fragment could split a credential.
    return f'[Output omitted: {size} bytes exceed the {COMMAND_CHANNEL_LIMIT}-byte limit.]\n', size


BOUNDED_KILL_AFTER_SECONDS = 30
BOUNDED_CLEANUP_GRACE_SECONDS = 25
BOUNDED_KILL_REAP_SECONDS = 1


def bounded(command: list[str], seconds: int, output: Path, *, cwd=ROOT, environment=None,
            require_complete_stdout: bool = True) -> str:
    """Enforce a process bound, retain both sanitized channels, and propagate failures."""
    environment = dict(os.environ if environment is None else environment)
    require_evidence_credentials(environment)
    output.parent.mkdir(parents=True, exist_ok=True)
    argv = list(map(str, command))
    actual = ['timeout', '--signal=TERM', f'--kill-after={BOUNDED_KILL_AFTER_SECONDS}s', str(seconds), *argv]
    display = ' '.join(sanitized_values(argv, environment=environment))
    print(sanitized(f'Running ({seconds}s): {display}', environment=environment), flush=True)
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        child = subprocess.Popen(actual, cwd=cwd, env=environment, stdout=stdout, stderr=stderr, start_new_session=True)
        interrupted = False
        try:
            code = child.wait(timeout=seconds + 40)
        except BaseException:
            interrupted = True
            raise
        finally:
            cleanup_deadline = time.monotonic() + BOUNDED_CLEANUP_GRACE_SECONDS
            if child.poll() is None:
                try:
                    os.kill(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass  # The child can exit between poll and the supervisor signal.
                try:
                    # The vector runner allocates 21 seconds (17s TERM + 4s KILL)
                    # to stop its detached child group; 25 seconds leaves 4 seconds
                    # for cancellation sealing inside our 30-second kill-after bound.
                    child.wait(timeout=BOUNDED_CLEANUP_GRACE_SECONDS)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait(timeout=BOUNDED_KILL_REAP_SECONDS)
            # GNU timeout itself can exit on TERM before its command's
            # cleanup completes. Allow that owned group the same total grace.
            if interrupted or child.returncode != 0:
                while time.monotonic() < cleanup_deadline:
                    try:
                        os.killpg(child.pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(.05)
            # A supervisor can exit before a TERM-resistant descendant.
            # Its session is task-owned even after the supervisor is reaped.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            content, omitted_stdout = read_command_channel(stdout, environment)
            error, omitted_stderr = read_command_channel(stderr, environment)
            output.parent.joinpath(output.name + '.stdout.txt').write_text(content)
            output.parent.joinpath(output.name + '.stderr.txt').write_text(error)
            receipt = {'command': argv, 'cwd': str(cwd), 'timeoutSeconds': seconds, 'exitCode': child.returncode}
            omitted = {channel: size for channel, size in (('stdout', omitted_stdout), ('stderr', omitted_stderr)) if size}
            if omitted:
                receipt['omittedOutputBytes'] = omitted
            save(output.parent / (output.name + '.command.json'), receipt, environment=environment)
    if code != 0:
        raise RuntimeError(sanitized(f'{display} exited {code}; '
                           f'stdout: {output.parent / (output.name + ".stdout.txt")}; '
                           f'stderr: {output.parent / (output.name + ".stderr.txt")}', environment=environment))
    if omitted_stdout and require_complete_stdout:
        raise RuntimeError('Command stdout exceeded the evidence capture limit.')
    return '' if omitted_stdout else content.strip()


def evidence_directory(*, preparing: bool) -> Path:
    value = os.environ.get('ASPIRE_EVIDENCE_PATH', DEFAULT_EVIDENCE_PATH)
    if not re.fullmatch(r'[A-Za-z0-9_./-]+', value) or value.startswith('/') or any(part in ('', '.', '..') for part in value.split('/')):
        raise ValueError('ASPIRE_EVIDENCE_PATH must be a repository-relative directory without traversal.')
    path = ROOT / value
    if any(item.is_symlink() for item in [path, *path.parents] if ROOT in item.parents):
        raise ValueError('ASPIRE_EVIDENCE_PATH must not traverse symbolic links.')
    if preparing:
        path.mkdir(parents=True, exist_ok=True)
        if any(path.iterdir()):
            raise ValueError('Preparation requires a fresh empty evidence directory; existing files were left unchanged.')
        (path / OWNER_FILE).write_text(uuid.uuid4().hex + '\n')
    elif not path.is_dir() or not (path / OWNER_FILE).is_file() \
            or re.fullmatch(r'[0-9a-f]{32}\n', (path / OWNER_FILE).read_text()) is None:
        raise ValueError('A task-owned prepared evidence directory is required.')
    return path


def require_contract() -> None:
    if os.environ.get('ASPIRE_TEST_PROJECT', PROJECT) != PROJECT:
        raise ValueError(f'ASPIRE_TEST_PROJECT must be {PROJECT}.')
    if os.environ.get('TEST_PLATFORM', 'microsoft-testing-platform') != 'microsoft-testing-platform':
        raise ValueError('TEST_PLATFORM must be microsoft-testing-platform.')


def restored_cohort(project: Path, required: str, *, deployed_required: bool = True, apphost_required: bool = False) -> dict:
    """Verify restored EventStore archives and any assemblies copied to the project output."""
    assets = json.loads((project.parent / 'obj/project.assets.json').read_text())
    libraries = {name: item for name, item in assets['libraries'].items()
                 if name.lower().startswith('hexalith.eventstore.')}
    if required + '/' + EVENTSTORE_COHORT not in libraries or any(
            not name.endswith('/' + EVENTSTORE_COHORT) or item.get('type') != 'package'
            for name, item in libraries.items()):
        raise ValueError(f'{project}: restored assets must contain only the exact published EventStore package cohort.')
    target = assets['targets']['net11.0']
    output = project.parent / 'bin/Release/net11.0'
    packages = {}
    for identity in sorted(libraries):
        name, version = identity.split('/')
        archive_name = name.lower() + '.' + version + '.nupkg'
        folder = next((Path(root) / identity.lower() for root in assets['packageFolders']
                       if (Path(root) / identity.lower() / archive_name).is_file()), None)
        if folder is None:
            raise ValueError(f'The restored package archive is unavailable: {identity}.')
        archive_path = folder / archive_name
        with ZipFile(archive_path) as archive:
            nuspecs = [entry for entry in archive.namelist() if entry.endswith('.nuspec')]
            if len(nuspecs) != 1:
                raise ValueError(f'Package archive must contain one nuspec: {identity}.')
            nuspec = archive.read(nuspecs[0])
            if (folder / (name.lower() + '.nuspec')).read_bytes() != nuspec:
                raise ValueError(f'Extracted package metadata differs from its archive: {identity}.')
            metadata = ET.fromstring(nuspec).find('{*}metadata')
            repository = metadata.find('{*}repository') if metadata is not None else None
            commit = repository.get('commit', '') if repository is not None else ''
            if metadata is None or metadata.findtext('{*}id') != name or metadata.findtext('{*}version') != version \
                    or not re.fullmatch('[0-9a-f]{40}', commit):
                raise ValueError(f'Package archive must identify its exact published identity and source: {identity}.')
            native_cohort.require_restored_archive(archive_path, native_cohort.manifest(NATIVE_SELECTION), identity)
            binaries = {}
            for asset in sorted(target[identity].get('runtime', {})):
                if not asset.lower().endswith('.dll'):
                    continue
                expected = archive.read(asset)
                if (folder / asset).read_bytes() != expected:
                    raise ValueError(f'Extracted package binary differs from its archive: {identity}/{asset}.')
                deployed = output / Path(asset).name
                if deployed.is_file() and deployed.read_bytes() != expected:
                    raise ValueError(f'Deployed EventStore binary differs from its archive: {deployed}.')
                if deployed_required and not deployed.is_file():
                    raise ValueError(f'Launched host is missing its restored EventStore binary: {deployed}.')
                binaries[Path(asset).name] = hashlib.sha256(expected).hexdigest()
            packages[identity] = {'sourceCommit': commit, 'sha256': hashlib.sha256(archive_path.read_bytes()).hexdigest(),
                                  'binaries': binaries}
    owned = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(output.iterdir()) if path.is_file() and path.suffix in ('.dll', '.json')}
    if apphost_required:
        # Native qualification runs on Linux, where the SDK apphost has no extension.
        executable = output / project.stem
        if executable.is_symlink() or not executable.is_file() or not os.access(executable, os.X_OK):
            raise ValueError(f'Launched host is missing its regular executable apphost: {executable}.')
        owned[executable.name] = hashlib.sha256(executable.read_bytes()).hexdigest()
    return {'packages': packages, 'output': owned, 'deploymentRequired': deployed_required}


def gateway_package_provenance(source_root: Path | None = None) -> dict:
    """Bind every launched host, the restored archives and actual configuration to one receipt."""
    source_root = source_root or ROOT / 'references'
    selection = native_cohort.manifest(NATIVE_SELECTION)
    gateway = restored_cohort(ROOT / PACKAGE_GATEWAY, 'Hexalith.EventStore.Gateway', apphost_required=True)
    identity = 'Hexalith.EventStore.Gateway/' + EVENTSTORE_COHORT
    package = gateway['packages'][identity]
    domains = {module: restored_cohort(source_root / module / native_sources.host_project(module),
                                      'Hexalith.EventStore.DomainService')
               for module in native_sources.MODULES}
    worker = restored_cohort(source_root / 'Hexalith.Projects' / native_sources.PROJECTS_WORKER,
                             'Hexalith.EventStore.ServiceDefaults', apphost_required=True)
    adapter = restored_cohort(source_root / 'Hexalith.Parties/src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj',
                              'Hexalith.EventStore.DomainService', deployed_required=True)
    tenant = native_cohort.TENANT_COHORTS[EVENTSTORE_COHORT]
    composition = native_cohort.verify_runtime_assets(ROOT / 'tests/Hexalith.McpCli.AppHost/Hexalith.McpCli.AppHost.csproj',
                                                      selection, 'Hexalith.Tenants.Aspire/' + tenant)
    client = native_cohort.verify_runtime_assets(ROOT / 'tests/Hexalith.McpCli.ConformanceHost/Hexalith.McpCli.ConformanceHost.csproj',
                                                 selection, 'Hexalith.Tenants.Contracts/' + tenant)
    source = ROOT / 'references/Hexalith.EventStore'
    host = (ROOT / PACKAGE_GATEWAY).parent
    manifest = host / 'Configuration/provenance-current.json'
    configuration_source = json.loads(manifest.read_text())
    commit = configuration_source.get('sourceCommit', '')
    expected_files = {
        'Configuration/appsettings.gateway.json': 'src/Hexalith.EventStore/appsettings.json',
        'Properties/launchSettings.json': 'src/Hexalith.EventStore/Properties/launchSettings.json',
    }
    if configuration_source.get('profile') != 'published' \
            or configuration_source.get('eventStoreVersion') != EVENTSTORE_COHORT \
            or configuration_source.get('sourceRepository') != 'https://github.com/Hexalith/Hexalith.EventStore.git' \
            or commit != selection['sources']['Hexalith.EventStore']['commit'] \
            or set(configuration_source.get('files', {})) != set(expected_files):
        raise ValueError('The package configuration snapshot must declare its exact published cohort and native source identity.')
    for relative, original in expected_files.items():
        entry = configuration_source['files'][relative]
        snapshot = (host / relative).read_bytes()
        if entry.get('sourcePath') != original or entry.get('sha256') != hashlib.sha256(snapshot).hexdigest():
            raise ValueError('The package configuration snapshot differs from its declared native source provenance.')
        # Source is needed only by actual live qualification. Builds-only conformance
        # compiles and exercises the same required, owned snapshot without a runtime checkout.
        native = subprocess.check_output(['git', 'show', '--end-of-options', commit + ':' + original],
                                         cwd=source, timeout=10)
        if native != snapshot:
            raise ValueError('The package configuration snapshot differs from its exact native source blob.')
    deployed = host / 'bin/Release/net11.0/appsettings.gateway.json'
    if (host / 'Configuration/appsettings.gateway.json').read_bytes() != deployed.read_bytes():
        raise ValueError('The published gateway configuration differs from its source-bound snapshot.')
    paths = [manifest, *(host / relative for relative in expected_files), deployed,
             ROOT / 'tests/Hexalith.McpCli.AppHost/appsettings.json']
    paths.extend(sorted((ROOT / 'tests/Hexalith.McpCli.AppHost/DaprComponents').glob('*.yaml')))
    for module in native_sources.MODULES:
        directory = (source_root / module / native_sources.host_project(module)).parent
        paths.extend(sorted(directory.glob('appsettings*.json')))
        paths.extend(sorted((directory / 'bin/Release/net11.0').glob('appsettings*.json')))
    directory = (source_root / 'Hexalith.Projects' / native_sources.PROJECTS_WORKER).parent
    paths.extend(sorted(directory.glob('appsettings*.json')))
    paths.extend(sorted((directory / 'bin/Release/net11.0').glob('appsettings*.json')))
    configuration = {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else 'source-fixtures/' + str(path.relative_to(source_root)):
                     hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    return {'profile': 'published', 'version': EVENTSTORE_COHORT, 'sourceCommit': package['sourceCommit'],
            'sha256': package['sha256'], 'gatewayHost': gateway, 'domainHosts': domains, 'partiesAdapter': adapter,
            'projectsWorker': worker,
            'compositionHost': composition, 'clientHost': client,
            'configurationSourceCommit': commit, 'configuration': configuration}


def source_package_versions(own_versions: ET.Element) -> dict[str, str]:
    """Validate the finite unconditional current package selections without legacy injections."""
    rows = own_versions.findall('./ItemGroup/PackageVersion')
    expected = {name: {mode: name, 'Version': version}
                for name, (mode, version) in SOURCE_PACKAGE_VERSIONS.items()}
    if len(rows) != len(expected) or len(list(own_versions.iter('PackageVersion'))) != len(rows) \
            or any(group.attrib for group in own_versions.findall('ItemGroup') if group.findall('PackageVersion')) \
            or any(item.attrib != expected.get(item.get('Update') or item.get('Include')) or len(item) for item in rows) \
            or {item.get('Update') or item.get('Include') for item in rows} != set(expected):
        raise ValueError('The source package selections require the exact finite unconditional root package overrides.')
    return {name: version for name, (_, version) in SOURCE_PACKAGE_VERSIONS.items()}


def msbuild_path_literal(path: Path) -> str:
    """Escape a literal path before embedding it in MSBuild expressions or imports."""
    return re.sub(r"[%$@'();?*]", lambda match: f'%{ord(match[0]):02X}', str(path))


def require_source_catalog(prepared: dict) -> Path:
    """Recheck the pinned source catalog and exact private override before any child rebuild."""
    require_current_runtime_profile(prepared)
    native_cohort.reject_nested_catalogs(ROOT)
    private = Path(prepared['privateDirectory'])
    catalog = ROOT / 'references/Hexalith.Builds/Props/Directory.Packages.props'
    expected = prepared.get('sourcePackageCatalog', {})
    declared = subprocess.check_output(['git', 'rev-parse', 'HEAD:references/Hexalith.Builds'], cwd=ROOT, timeout=10, text=True).strip()
    checkout = catalog.parent.parent
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=checkout, timeout=10, text=True).strip()
    status = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=all'], cwd=checkout, timeout=10, text=True).strip()
    if actual != declared or actual != expected.get('buildsCommit') or status or checkout.is_symlink() \
            or hashlib.sha256(catalog.read_bytes()).hexdigest() != expected.get('catalogSha256'):
        raise ValueError('The prepared root-declared source package catalog identity or bytes changed.')
    files = {'source-runtime-packages.props': 'overlaySha256', 'source-runtime-overrides.targets': 'overridesSha256',
             'source-runtime-after-directory.targets': 'afterDirectorySha256',
             'source-restore.config': 'restoreConfigSha256'}
    for name, key in files.items():
        path = private / name
        if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected.get(key):
            raise ValueError('The prepared private source package override changed or is missing.')
    nested_catalog = private / 'Hexalith.Builds' / 'Props' / 'Directory.Packages.props'
    nested_provenance = private / 'Hexalith.Builds' / 'Props' / 'ContainerProvenance.targets'
    provenance = ROOT / 'references/Hexalith.Builds/Props/ContainerProvenance.targets'
    if (private / 'Hexalith.Builds' / '.git').exists() or nested_catalog.is_symlink() or nested_provenance.is_symlink() \
            or not nested_catalog.is_file() or not nested_provenance.is_file() \
            or hashlib.sha256(nested_catalog.read_bytes()).hexdigest() != expected.get('overlaySha256') \
            or hashlib.sha256(nested_provenance.read_bytes()).hexdigest() != expected.get('nestedProvenanceSha256') \
            or not provenance.is_file() or hashlib.sha256(provenance.read_bytes()).hexdigest() != expected.get('nestedProvenanceSha256'):
        raise ValueError('The prepared private source package override changed or is missing.')
    own_versions = ET.parse(ROOT / 'Directory.Build.props').getroot()
    redis = [item.get('Version') for item in own_versions.iter('PackageVersion')
             if item.get('Update') == 'StackExchange.Redis']
    if redis != ['3.5.0']:
        raise ValueError('The prepared source package override differs from the exact root Redis pin.')
    source_package_versions(own_versions)
    return private / 'source-runtime-overrides.targets'


def reader_audit_provenance(prepared: dict | None = None) -> dict:
    """Retain exact package-byte coverage from successful online all-dependency audits."""
    projects = [PACKAGE_GATEWAY, 'tests/Hexalith.McpCli.AppHost/Hexalith.McpCli.AppHost.csproj',
                'tests/Hexalith.McpCli.ConformanceHost/Hexalith.McpCli.ConformanceHost.csproj',
                *(f'references/Hexalith.{name}/src/Hexalith.{name}/Hexalith.{name}.csproj' for name in ('Tenants', 'Parties')),
                'references/Hexalith.Parties/src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj',
                'references/Hexalith.Projects/' + native_sources.host_project('Hexalith.Projects'),
                'references/Hexalith.Projects/' + native_sources.PROJECTS_WORKER]
    if prepared is not None:
        projects = [*MODULE_AUDIT_PROJECTS, *projects[3:]]
    packages, archives, sources = {}, {}, {}
    for relative in projects:
        project = ROOT / relative
        if prepared is not None and relative in prepared['nativeAudits']:
            receipt = prepared['nativeAudits'][relative]
            native_audit.require_audit(receipt, project)
            project = Path(receipt['privateDirectory']) / 'audit.csproj'
        elif prepared is not None and relative.startswith('references/'):
            project = Path(prepared['sourceFixtureRoot']) / relative.removeprefix('references/')
        assets = json.loads(project.parent.joinpath('obj/project.assets.json').read_text())
        audit = assets.get('project', {}).get('restore', {}).get('restoreAuditProperties', {})
        warning_policy = assets.get('project', {}).get('restore', {}).get('warningProperties', {})
        dependency_warnings = {framework + '/' + name: item.get('noWarn', [])
                               for framework, data in assets.get('project', {}).get('frameworks', {}).items()
                               for name, item in data.get('dependencies', {}).items() if item.get('noWarn')}
        suppressed = [*warning_policy.get('noWarn', []), *warning_policy.get('warnNotAsError', []),
                      *(code for codes in dependency_warnings.values() for code in codes)]
        if any(audit.get(name) != value for name, value in
               {'enableAudit': 'true', 'auditLevel': 'low', 'auditMode': 'all'}.items()) \
                or audit.get('suppressedAdvisories') or warning_policy.get('allWarningsAsErrors') is not True \
                or any(re.fullmatch(r'NU19\d{2}', code, re.IGNORECASE) for code in suppressed) \
                or any(item.get('level', '').lower() in ('warning', 'error') for item in assets.get('logs', [])):
            raise ValueError('The native reader requires unsuppressed low-level online all-dependency vulnerability audits with all warnings as errors.')
        graph = {}
        for identity, item in assets['libraries'].items():
            if item.get('type') != 'package':
                continue
            digest = item.get('sha512', '')
            if not re.fullmatch(r'[A-Za-z0-9+/]{86}==', digest) or identity in packages and packages[identity] != digest:
                raise ValueError('The audited package graph has missing or disagreeing package content hashes.')
            filename = identity.lower().replace('/', '.') + '.nupkg'
            archive = next((Path(folder) / identity.lower() / filename for folder in assets['packageFolders']
                            if (Path(folder) / identity.lower() / filename).is_file()), None)
            if archive is None:
                raise ValueError('An online audited package archive is missing: ' + identity)
            archive_hash = base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
            if identity in archives and archives[identity] != archive_hash:
                raise ValueError('Online audited archive bytes disagree: ' + identity)
            archives[identity] = archive_hash
            graph[identity] = packages[identity] = digest
        if not graph:
            raise ValueError('The online audited package graph is empty.')
        sources[relative] = {'packages': graph, 'policy': {'audit': audit, 'warnings': warning_policy,
                                                         'dependencyNoWarn': dependency_warnings}}
    builder = ROOT / 'references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder'
    program = 'references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder/Program.cs'
    extras = sorted(path.relative_to(ROOT).as_posix() for path in builder.glob('*.cs')
                    if path.is_file() and not path.is_symlink()
                    and path.name != 'Program.cs')
    inputs = ['global.json', 'Directory.Build.props', 'Directory.Packages.props',
              'references/Hexalith.Builds/Props/Directory.Packages.props',
              'references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder/Hexalith.Platform.CatalogBuilder.csproj',
              program, *extras]
    return {'schemaVersion': 1, 'result': 'audited', 'sdkVersion': EVENTSTORE_COHORT,
            'sources': sources, 'packages': packages, 'archives': archives,
            'inputs': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in inputs},
            **({'nativeAudits': prepared['nativeAudits'], 'sourceAdvisories': prepared['sourceAdvisories']} if prepared is not None else {})}


def source_restore_caches(private: Path, attempt: int) -> tuple[Path, Path]:
    if type(attempt) is not int or attempt not in (0, 1):
        raise ValueError('The prepared source advisory proof must identify a valid restore attempt.')
    suffix = '-retry-1' if attempt == 1 else ''
    return private / ('packages' + suffix), private / ('source-http' + suffix)


def prove_source_advisories(private: Path, package_cache: Path, tools: dict, bounded, evidence: Path,
                            receipt: dict, *,
                            restored_packages: set[str] | dict | None = None,
                            recovery_attempt: int = 0,
                            prior_rotation_diag: dict | None = None) -> None:
    """Prove restore advisories as soon as the HTTP cache exists; reuse that snapshot for module audits."""
    source_http = Path(receipt['nugetHttpCache'])
    snapshot_name = 'source-advisories' if recovery_attempt == 0 else 'source-advisories-retry-1'
    snapshot = private / snapshot_name
    source_diag_path = evidence / 'source-advisories-diagnostic.json'
    advisories = native_audit.online_advisories(
        source_http, snapshot, bounded,
        restored_packages=restored_packages,
        diagnostic_path=source_diag_path,
        recovery_attempt=recovery_attempt,
    )
    if prior_rotation_diag is not None:
        final_diag_file = snapshot / 'diagnostic.json'
        final_diag = json.loads(final_diag_file.read_text())
        final_diag['priorRotationDiagnostic'] = prior_rotation_diag
        native_audit.write_diagnostic(final_diag, final_diag_file, source_diag_path)
        advisories['priorRotationDiagnostic'] = {
            'classification': prior_rotation_diag['classification'],
            'offendingPages': prior_rotation_diag['offendingPages'],
            'cacheRetrievedAtUtc': prior_rotation_diag['cacheRetrievedAtUtc'],
            'onlineRetrievedAtUtc': prior_rotation_diag['onlineRetrievedAtUtc'],
        }
    receipt['sourceAdvisories'] = advisories
    receipt.setdefault('advisoryDiagnostics', {})['source'] = str(source_diag_path)
    receipt['nativeAudits'] = {}
    latest_proven = snapshot
    for index, relative in enumerate(MODULE_AUDIT_PROJECTS):
        module_diag = evidence / f'module-audit-{index}-advisory-diagnostic.json'
        audit = native_audit.audit_project(
            ROOT / relative,
            private / ('module-audit-' + str(index)),
            evidence / ('module-audit-' + str(index)),
            tools['sdkPolicy'],
            bounded,
            proven_advisories=latest_proven,
            diagnostic_path=module_diag,
        )
        receipt['nativeAudits'][relative] = audit
        receipt.setdefault('advisoryDiagnostics', {})[relative] = str(module_diag)
        audited_snapshot = Path(audit['advisories']['directory'])
        if audited_snapshot.is_dir():
            latest_proven = audited_snapshot
        # The isolated metadata reader has no external network. Seed its private cache
        # only from these freshly audited package bytes; never change the module cache.
        for package in (Path(audit['privateDirectory']) / 'packages').iterdir():
            if not package.is_dir():
                continue
            for version in package.iterdir():
                if not version.is_dir():
                    continue
                target = package_cache / package.name / version.name
                if target.exists():
                    for archive in version.glob('*.nupkg'):
                        if (target / archive.name).read_bytes() != archive.read_bytes():
                            raise ValueError('Private source/reader caches disagree on audited archive bytes.')
                else:
                    shutil.copytree(version, target)


def require_reader_audit(prepared: dict) -> Path:
    """Refuse drift in the retained audit proof or its current online audited graphs."""
    expected = prepared.get('readerAudit', {})
    path = Path(expected.get('path', ''))
    if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected.get('sha256') \
            or json.loads(path.read_text()) != reader_audit_provenance(prepared if 'nativeAudits' in prepared else None):
        raise ValueError('The native reader online audit proof changed or is missing.')
    return path


def require_head_catalog(prepared: dict) -> Path:
    """Require the sealed capture bytes and exact prepared head DLL inventory."""
    expected = prepared.get('headCatalog', {})
    path = Path(expected.get('path', ''))
    if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected.get('sha256'):
        raise ValueError('The prepared head Catalog capture changed or is missing.')
    capture = json.loads(path.read_text())
    binaries = {name: value for name, value in prepared['gateway']['clientHost']['output'].items()
                if name.endswith('.dll')}
    if not binaries or capture.get('result') != 'passed' or capture.get('binariesSha256') != binaries:
        raise ValueError('The head Catalog capture DLL inventory differs from preparation.')
    return path


def require_prepared_source(expected: str | None) -> None:
    if source_sha(cwd=ROOT) != expected or source_changes(cwd=ROOT):
        raise ValueError('Live CI requires the exact clean McpCli checkout SHA from preparation; source drift is refused.')


def require_prepared_provenance(prepared: dict, evidence: Path) -> dict:
    selection = native_cohort.manifest(NATIVE_SELECTION)
    if prepared.get('selection') != selection:
        raise ValueError('The authenticated native source/package selection changed after preparation.')
    private_directory = prepared.get('privateDirectory')
    if not isinstance(private_directory, str) or not private_directory.strip():
        raise ValueError('The preparation receipt must name a private directory.')
    private_root = Path(private_directory)
    bundle = private_root / 'native-catalog-bundle'
    if prepared.get('nativeCatalogBundle') != native_catalog_bundle_receipt(bundle):
        raise ValueError('The prepared native catalog bundle no longer matches its preparation receipt.')
    require_source_catalog(prepared)
    discovery = prepared.get('discovery')
    discovered_path = evidence / 'integration-discovery.json'
    if not isinstance(discovery, dict) or discovery.get('path') != str(discovered_path.resolve()):
        raise ValueError('Prepared Integration test discovery receipt is required in the current evidence directory.')
    discovery_bytes = read_receipt_bytes(discovered_path)
    if hashlib.sha256(discovery_bytes).hexdigest() != discovery.get('sha256'):
        raise ValueError('Prepared Integration test discovery changed after preparation.')
    discovered = json.loads(discovery_bytes)
    if (not isinstance(discovered, dict) or discovered.get('tests') != expected_discovery()
            or discovered.get('binarySha256') != hashlib.sha256(TESTS.read_bytes()).hexdigest()):
        raise ValueError('Prepared Integration test discovery or binary changed after preparation.')
    if 'sourceAdvisories' in prepared:
        source_advisories = prepared['sourceAdvisories']
        if not isinstance(source_advisories, dict) or source_advisories.get('classification') != native_audit.CLASSIFICATION_MATCH:
            raise ValueError('The native source fixture advisory proof must record a verified match.')
        raw_snapshot_dir = source_advisories.get('directory', str(private_root / 'source-advisories'))
        if not isinstance(raw_snapshot_dir, str) or not raw_snapshot_dir:
            raise ValueError('The native source fixture advisory proof directory is invalid or outside preparation.')
        snapshot_dir = Path(raw_snapshot_dir)
        resolved_snapshot_dir = snapshot_dir.resolve()
        if snapshot_dir.is_symlink() or not snapshot_dir.is_dir() \
                or not resolved_snapshot_dir.is_relative_to(private_root) \
                or resolved_snapshot_dir == private_root:
            raise ValueError('The native source fixture advisory proof directory is invalid or outside preparation.')
        pages = source_advisories.get('pages')
        if not isinstance(pages, dict) or not pages:
            raise ValueError('The native source fixture advisory proof must include verified pages.')
        for name, page in pages.items():
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', name) \
                    or not isinstance(page, dict) or not isinstance(page.get('sha256'), str):
                raise ValueError('The native source fixture advisory proof has an invalid page entry.')
            path = snapshot_dir / (name + '.json')
            if path.is_symlink() or not path.is_file() \
                    or not path.resolve().is_relative_to(resolved_snapshot_dir) \
                    or hashlib.sha256(path.read_bytes()).hexdigest() != page['sha256']:
                raise ValueError('The native source fixture advisory proof changed after preparation.')
    for source in prepared['sources']:
        if source.get('gitlinkOnly'):
            gitlink = subprocess.check_output(['git', 'ls-tree', 'HEAD', source['path']], cwd=ROOT, timeout=10, text=True).split()
            if len(gitlink) < 3 or gitlink[0] != '160000' or gitlink[1] != 'commit' or gitlink[2] != source['selectedCommit']:
                raise ValueError('The prepared gitlink identity changed before execution.')
            continue
        checkout = ROOT / source['path']
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=checkout, timeout=10, text=True).strip()
        status = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=all'], cwd=checkout, timeout=10, text=True).strip()
        remote = subprocess.check_output(['git', 'remote', 'get-url', 'origin'], cwd=checkout, timeout=10, text=True).strip()
        if commit != source['selectedCommit'] or status or remote != source['repository']:
            raise ValueError('The prepared qualified source identity or clean owned files changed before execution.')
    if 'sourceFixtures' in prepared:
        source_proof = prepared['sourceFixtures']
        source_path = Path(source_proof['path'])
        if hashlib.sha256(source_path.read_bytes()).hexdigest() != source_proof['sha256']:
            raise ValueError('The private source fixture receipt changed after preparation.')
        fixtures = json.loads(source_path.read_text())
        native_sources.require(fixtures)
        if prepared.get('partiesC05Qualification'):
            native_sources.require_parties_legacy_host(fixtures)
    actual = gateway_package_provenance(Path(prepared['sourceFixtureRoot']) if 'sourceFixtureRoot' in prepared else None)
    if prepared.get('gateway') != actual:
        def first_difference(expected: object, observed: object, path: str = 'gateway') -> str:
            if isinstance(expected, dict) and isinstance(observed, dict):
                for key in sorted(expected.keys() | observed.keys()):
                    if key not in expected or key not in observed:
                        return path + '.' + key
                    if expected[key] != observed[key]:
                        return first_difference(expected[key], observed[key], path + '.' + key)
            return path
        changed = first_difference(prepared.get('gateway'), actual)
        raise ValueError('The prepared gateway package identity or bytes changed before isolated execution: ' + changed + '.')
    require_reader_audit(prepared)
    require_head_catalog(prepared)
    return actual


def expected_discovery() -> list[str]:
    plans = ROOT / 'tools/live-topology/plans-current'
    operations = sorted(json.loads(path.read_text())['operation'] for path in
                        (ROOT / 'tools/conformance-vectors/v1/current/modules').rglob('*.vector.json')
                        if (plans / (json.loads(path.read_text())['operation'] + '.json')).is_file())
    if not operations or len(set(operations)) != len(operations):
        raise ValueError('Live discovery requires unique approved vectors with companion plans.')
    return sorted([class_name + '.' + method for _, class_name, method in INDEPENDENT_CASES] +
                  ['Hexalith.McpCli.Integration.Tests.LiveVectorTests.ApprovedVectorHasPersistentSemantics(operation: "' + operation + '")'
                   for operation in operations])


def discover_integration(evidence: Path) -> dict:
    binary_sha256 = hashlib.sha256(TESTS.read_bytes()).hexdigest()
    output = bounded(['dotnet', str(TESTS), '-nocolor', '-preEnumerateTheories', '-list', 'full/json'],
                     60, evidence / 'integration-discovery')
    if hashlib.sha256(TESTS.read_bytes()).hexdigest() != binary_sha256:
        raise ValueError('The built Integration test binary changed during discovery.')
    discovered = json.loads(output)
    if not isinstance(discovered, list) or any(
            not isinstance(row, dict) or any(not isinstance(row.get(field), str)
                for field in ('Class', 'Method', 'DisplayName')) or type(row.get('Explicit')) is not bool
            for row in discovered):
        raise ValueError('Integration test discovery must return a complete JSON list of test cases.')
    found = sorted(row['DisplayName'] for row in discovered)
    if found != expected_discovery() or any(row['Explicit'] or
            row['DisplayName'].partition('(')[0].rsplit('.', 1) != [row['Class'], row['Method']] for row in discovered):
        raise ValueError('Integration test discovery must equal every approved companion-plan vector and the exact independent boundary, Projects qualification, and smoke cases; extra, duplicate or missing tests refuse delegation.')
    path = evidence / 'integration-discovery.json'
    save(path, {'tests': found, 'binarySha256': binary_sha256})
    return {'path': str(path.resolve()), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def prepare(evidence: Path) -> None:
    receipt = {'result': 'preparing', 'runId': uuid.uuid4().hex, 'sources': [], 'tools': {},
               'ownershipId': (evidence / OWNER_FILE).read_text().strip()}
    save(evidence / 'preparation.json', receipt)
    save_live_report(evidence, {'result': 'not-run', 'fullLiveAccepted': False})
    private = None
    private_identity = None
    temporary_root = None
    try:
        if os.environ.get('MCPCLI_QUALIFY_PARTIES_C05') == '1':
            receipt['partiesC05Qualification'] = True
        require_contract()
        if sys.version_info < (3, 11, 4) or platform.system() != 'Linux' or platform.machine() != 'x86_64':
            raise RuntimeError('Live CI requires Linux amd64 and Python 3.11.4 or later.')
        for tool in ('timeout', 'git', 'dotnet', 'docker', 'dapr', 'aspire', 'unshare', 'ip', 'curl', 'bash'):
            if not shutil.which(tool):
                raise RuntimeError(f'Missing prerequisite: {tool}')
        receipt['source_sha'] = source_sha(cwd=ROOT)
        require_prepared_source(receipt['source_sha'])
        for library in ('libssl.so.3', 'libcrypto.so.3'):
            try:
                ctypes.CDLL(library)
            except OSError as error:
                raise RuntimeError(f'Missing prerequisite shared library: {library}') from error
        for library in ('z', 'zstd'):
            if not ctypes.util.find_library(library):
                raise RuntimeError(f'Missing prerequisite shared library: {library}')
        tools = receipt['tools']
        receipt['discovery'] = discover_integration(evidence)
        tools['sdkPolicy'] = json.loads((ROOT / 'global.json').read_text())['sdk']
        # This command runs at ROOT, so the SDK resolver enforces global.json,
        # including its explicitly permitted patch roll-forward policy.
        tools['dotnet'] = bounded(['dotnet', '--version'], 30, evidence / 'dotnet-version')
        tools['managedResourceRuntimes'] = current_managed_runtime_selection(
            bounded(['dotnet', '--list-runtimes'], 30, evidence / 'dotnet-shared-runtimes'))
        profile = current_runtime_profile()
        cli_version = profile['tools']['dapr']['version']
        runtime_version = profile['tools']['daprd']['version']
        tools['dapr'] = bounded(['dapr', '--version'], 30, evidence / 'dapr-version')
        versions = {line.strip() for line in tools['dapr'].splitlines()}
        if not {f'CLI version: {cli_version}', f'Runtime version: {runtime_version}'} <= versions:
            raise RuntimeError(f'Dapr CLI {cli_version} and initialized runtime {runtime_version} are required; '
                               'initialize Dapr in the reusable workflow.')
        daprd = Path.home() / '.dapr/bin/daprd'
        if not daprd.is_file():
            raise RuntimeError(f'Missing initialized Dapr runtime: {daprd}')
        bounded(['docker', 'info', '--format', '{{.ServerVersion}}'], 30, evidence / 'docker-info')
        namespace_probe = ['unshare', '--user', '--map-root-user', '--net', '--pid', '--mount', '--fork', '--mount-proc', 'true']
        bounded(namespace_probe, 30, evidence / 'namespace-probe')
        temporary_root = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir()).resolve()
        if temporary_root.is_relative_to(evidence.resolve()):
            raise RuntimeError('RUNNER_TEMP must be outside the evidence upload directory; no private directory was created.')
        # Leave room for Aspire's Unix logging socket below each private run's temp directory.
        private = Path(tempfile.mkdtemp(prefix='live-', dir=temporary_root)).resolve()
        private_identity = private.lstat()
        receipt['privateDirectory'] = str(private)
        save(evidence / 'preparation.json', receipt)
        tools['aspire'] = bounded(['aspire', '--version'], 30, evidence / 'aspire-version')
        aspire_version = profile['tools']['aspire']['version']
        if tools['aspire'].split('+')[0] != aspire_version:
            raise RuntimeError(f'Aspire CLI {aspire_version} is required.')
        tools['hostPython'] = sys.version
        tools['executables'] = {name: {'path': shutil.which(name), 'sha256': hashlib.sha256(Path(shutil.which(name)).read_bytes()).hexdigest()}
                                for name in ('aspire', 'dapr', 'dotnet')}
        tools['daprdSha256'] = hashlib.sha256(daprd.read_bytes()).hexdigest()
        verify_current_tool_bytes(profile, {name: tools['executables'][name]['path'] for name in ('aspire', 'dapr')} | {'daprd': str(daprd)})
        receipt['runtimeProfile'] = {'sha256': hashlib.sha256((ROOT / 'tools/live-topology/runtime-profile-current.json').read_bytes()).hexdigest(),
                                     'binariesSha256': profile['binaries']['sha256']}
        bundle = Path.home() / '.aspire'
        qualified = os.environ.get('HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE')
        if not qualified or not Path(qualified).is_dir():
            raise RuntimeError('The shared environment must supply its authenticated Aspire comparison bundle.')
        fresh_bundle = Path(qualified)
        expected_bundle = {str(path.relative_to(fresh_bundle)): hashlib.sha256(path.read_bytes()).hexdigest()
                           for path in fresh_bundle.rglob('*') if path.is_file()}
        if not {'dcp/dcp', 'dashboard/Aspire.Dashboard'} <= set(expected_bundle):
            raise RuntimeError('Selected qualified Aspire CLI did not extract its required embedded bundle files.')
        for relative, expected_hash in expected_bundle.items():
            installed = bundle / 'bundle' / relative
            if not installed.is_file() or hashlib.sha256(installed.read_bytes()).hexdigest() != expected_hash:
                raise RuntimeError(f'Qualified Aspire bundle mismatch: {relative}; installed bytes differ from the selected CLI embedded bundle.')
        if any(path.is_symlink() for path in fresh_bundle.rglob('*')) or any(path.is_symlink() for path in (bundle / 'bundle').rglob('*')):
            raise RuntimeError('The qualified Aspire bundle must not contain symbolic links.')
        actual_bundle = {str(path.relative_to(bundle / 'bundle')): hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in (bundle / 'bundle').rglob('*') if path.is_file()}
        if actual_bundle != expected_bundle:
            raise RuntimeError('The installed Aspire bundle differs from the complete shared comparison tree.')
        tools['aspireBundle'] = expected_bundle
        save(evidence / 'aspire-bundle-hashes.json', expected_bundle)
        for relative in ('dcp/dcp', 'dashboard/Aspire.Dashboard'):
            binary = Path.home() / '.aspire/bundle' / relative
            tools[relative] = {'path': str(binary), 'sha256': hashlib.sha256(binary.read_bytes()).hexdigest()}
        selection = native_cohort.manifest(NATIVE_SELECTION)
        receipt['selection'] = selection
        # Source fixtures have their own cache; the shared module assets and outputs remain untouched.
        package_cache, source_http = source_restore_caches(private, 0)
        package_cache.mkdir()
        receipt['nugetPackages'] = str(package_cache)
        archives = private / 'public-archives'
        archives.mkdir()
        for package in selection['packages']:
            name = package['id'].lower() + '.' + package['version'] + '.nupkg'
            archive = archives / name
            url = f'https://api.nuget.org/v3-flatcontainer/{package["id"].lower()}/{package["version"]}/{name}'
            bounded(['curl', '--fail', '--silent', '--show-error', '--location', '--connect-timeout', '15', '--max-time', '120',
                     url, '-o', str(archive)], 130, evidence / ('public-' + package['id']))
            native_cohort.verify_archive(archive, package)
        # Source checkouts do not initialize their nested Builds gitlinks. Use the pinned root
        # catalog, container provenance targets, and current package policy for source hosts,
        # retaining each owner's native net11 graph.
        builds_root = ROOT / 'references/Hexalith.Builds'
        declared_builds = bounded(['git', 'rev-parse', 'HEAD:references/Hexalith.Builds'],
                                  10, evidence / 'builds-declared', cwd=ROOT)
        actual_builds = bounded(['git', 'rev-parse', 'HEAD'], 10, evidence / 'builds-actual', cwd=builds_root)
        builds_status = bounded(['git', 'status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=all'],
                                10, evidence / 'builds-status', cwd=builds_root)
        if actual_builds != declared_builds or builds_status or builds_root.is_symlink():
            raise ValueError('The root-declared Builds catalog must match its pinned clean direct checkout.')
        catalog = builds_root / 'Props/Directory.Packages.props'
        provenance = builds_root / 'Props/ContainerProvenance.targets'
        if not provenance.is_file():
            raise ValueError('The qualified source catalog requires the pinned Builds ContainerProvenance.targets.')
        own_versions = ET.parse(ROOT / 'Directory.Build.props').getroot()
        redis = [item.get('Version') for item in own_versions.iter('PackageVersion')
                 if item.get('Update') == 'StackExchange.Redis']
        if not catalog.is_file() or redis != ['3.5.0']:
            raise ValueError('The qualified source catalog requires the exact root Redis 3.5.0 override.')
        mcpcli = [item.text for item in own_versions.iter('HexalithMcpCliVersion')]
        if mcpcli != ['6.0.0']:
            raise ValueError('The qualified source catalog requires the exact root McpCli 6.0.0 pin.')
        tenants = [item.text for item in own_versions.iter('HexalithTenantsVersion')]
        if tenants != [TENANTS_COHORT]:
            raise ValueError(f'The qualified source catalog requires the exact root Tenants {TENANTS_COHORT} pin.')
        selections = source_package_versions(own_versions)
        overlay = private / 'source-runtime-packages.props'
        project_xml = ET.Element('Project')
        # Select fixture versions before the shared catalog applies its defaults. Projects
        # needs the qualified Folders client/contracts pair that fits the native SDK cohort.
        # This overlay also reaches the SDK's unparameterized source builds.
        fixture_versions = ET.SubElement(project_xml, 'PropertyGroup')
        ET.SubElement(fixture_versions, 'HexalithTenantsVersion').text = TENANTS_COHORT
        ET.SubElement(fixture_versions, 'HexalithFoldersVersion').text = NATIVE_FOLDERS_VERSION
        ET.SubElement(project_xml, 'Import', {'Project': msbuild_path_literal(catalog)})
        versions = ET.SubElement(project_xml, 'ItemGroup')
        for package, version in selections.items():
            ET.SubElement(versions, 'PackageVersion',
                          {SOURCE_PACKAGE_VERSIONS[package][0]: package, 'Version': version})
        ET.ElementTree(project_xml).write(overlay, encoding='utf-8', xml_declaration=True)
        # Standard post-import configuration reaches only the separate source fixtures
        # and SDK metadata preparation, preserving the shared module outputs.
        overrides = private / 'source-runtime-overrides.targets'
        overrides_xml = ET.Element('Project')
        # Keep fixture SDK preparation on the same compiler warning policy as
        # source compilation. Owner props can append exemptions even when the inherited
        # TreatWarningsAsErrors is true, changing deterministic assembly bytes.
        ET.SubElement(ET.SubElement(overrides_xml, 'PropertyGroup'), 'WarningsNotAsErrors')
        # Launch uses DOTNET_ROLL_FORWARD=Disable, so target the measured SDK patch.
        ET.SubElement(ET.SubElement(overrides_xml, 'PropertyGroup'), 'TargetLatestRuntimePatch').text = 'true'
        versions = ET.SubElement(overrides_xml, 'ItemGroup')
        for package, version in selections.items():
            # Owner metadata preparation can import the bare catalog, which lacks some root Include rows.
            ET.SubElement(versions, 'PackageVersion',
                          {'Include': package, 'Exclude': '@(PackageVersion)', 'Version': version})
            ET.SubElement(versions, 'PackageVersion', {'Update': package, 'Version': version})
        # The AppHost loads the root's Abstractions assembly. Source owners must
        # compile against that same version in their private fixture graph.
        ET.SubElement(ET.SubElement(overrides_xml, 'ItemGroup'), 'PackageVersion',
                      {'Update': 'Hexalith.McpCli.Abstractions', 'Version': mcpcli[0]})
        # Frozen owner props carry a separate legacy test harness pin. These private
        # runtime builds use the selected package cohort for every EventStore row.
        ET.SubElement(ET.SubElement(overrides_xml, 'ItemGroup'), 'PackageVersion',
                      {'Update': 'Hexalith.EventStore.Testing.Integration', 'Version': '$(HexalithEventStoreVersion)'})
        # The frozen Projects adapter disables transitive central pinning. Promote the
        # patched Builds version to a private direct reference until the source pin advances.
        projects_adapter = 'Hexalith.Projects.EventStoreExtensions'
        adapter_packages = ET.SubElement(overrides_xml, 'ItemGroup', {
            'Condition': f"'$(MSBuildProjectName)' == '{projects_adapter}'"})
        ET.SubElement(adapter_packages, 'PackageReference',
                      {'Include': 'Microsoft.Bcl.Cryptography', 'PrivateAssets': 'all'})
        # Telemetry 11's replacement logging generator orders two nested Log types
        # nondeterministically. Keep the actual current Tenant source/runtime packages,
        # but select the standard LoggerMessage generator consistently before sealing.
        tenant_condition = "'$(MSBuildProjectName)' == 'Hexalith.Tenants'"
        ET.SubElement(ET.SubElement(overrides_xml, 'PropertyGroup', {'Condition': tenant_condition}),
                      'DisableMicrosoftExtensionsLoggingSourceGenerator').text = 'false'
        logging = ET.SubElement(overrides_xml, 'Target', {
            'Name': 'McpCliRequireDeterministicLoggingGenerator', 'BeforeTargets': 'CoreCompile',
            'Condition': tenant_condition})
        for item, filename, package, version in (
                ('_McpCliTelemetryLoggingGenerator', 'Microsoft.Gen.Logging', 'Microsoft.Extensions.Telemetry.Abstractions', '11.0.1'),
                ('_McpCliStandardLoggingGenerator', 'Microsoft.Extensions.Logging.Generators', 'Microsoft.NETCore.App.Ref', '11.0.1')):
            ET.SubElement(ET.SubElement(logging, 'ItemGroup'), item, {
                'Include': '@(Analyzer)', 'Condition': "'%(Analyzer.Filename)' == '" + filename + "'"})
            ET.SubElement(logging, 'Error', {'Condition': "'@(" + item + "->Count())' != '1'",
                'Text': 'The current Tenant fixture requires exactly one ' + filename + ' generator.'})
            identity = "'%(" + item + ".NuGetPackageId)' == '" + package \
                + "' And '%(" + item + ".NuGetPackageVersion)' == '" + version + "'"
            if package == 'Microsoft.NETCore.App.Ref':
                identity += " And '%(" + item + ".FrameworkReferenceName)' == 'Microsoft.NETCore.App'" \
                    + " And '%(" + item + ".FrameworkReferenceVersion)' == '11.0.1'"
            ET.SubElement(ET.SubElement(logging, 'ItemGroup'), item + 'Expected', {
                'Include': '@(' + item + ')', 'Condition': identity})
            ET.SubElement(logging, 'Error', {'Condition': "'@(" + item + "Expected->Count())' != '1'",
                'Text': f"The current Tenant fixture requires the exact {package} {version} generator identity. "
                        f"Found @({item}->'%(NuGetPackageId)/%(NuGetPackageVersion)')."})
        ET.SubElement(ET.SubElement(logging, 'ItemGroup'), 'Analyzer', {
            'Remove': '@(_McpCliTelemetryLoggingGenerator)'})
        ET.ElementTree(overrides_xml).write(overrides, encoding='utf-8', xml_declaration=True)
        # Microsoft.Common.targets imports CustomAfterMicrosoftCommonTargets inside
        # CurrentVersion.targets, then Directory.Build.targets. The published Tenants
        # fixture uses this late import to keep the catalog flags consistent across
        # the explicit preparation build and subsequent SDK/Aspire builds.
        after_directory = private / 'source-runtime-after-directory.targets'
        after_xml = ET.Element('Project')
        tenants_projects = ("'$(MSBuildProjectName)' == 'Hexalith.Tenants' or "
                            "$(MSBuildProjectName.StartsWith('Hexalith.Tenants.'))")
        catalog_properties = ET.SubElement(after_xml, 'PropertyGroup', {'Condition': tenants_projects})
        ET.SubElement(catalog_properties, 'HexalithTenantsCatalogArtifactsAvailable').text = 'true'
        ET.SubElement(catalog_properties, 'DefineConstants').text = (
            '$(DefineConstants);HEXALITH_DEVELOPMENT_CATALOG_COHORT;HEXALITH_DEVELOPMENT_CATALOG_SOURCE;'
            'HEXALITH_TECHNICAL_HTTP_CATALOG_BINDING;HEXALITH_CHECKPOINTED_TENANT_PROJECTION')
        # Parties 4.0.3 needs explicit catalog flags when built with EventStore 7.2.0.
        parties_projects = ("'$(MSBuildProjectName)' == 'Hexalith.Parties' or "
                            "$(MSBuildProjectName.StartsWith('Hexalith.Parties.'))")
        parties_properties = ET.SubElement(after_xml, 'PropertyGroup', {'Condition': parties_projects})
        ET.SubElement(parties_properties, 'DefineConstants').text = (
            '$(DefineConstants);HEXALITH_EVENTSTORE_CATALOG_API;HEXALITH_EVENTSTORE_CATALOG_HOSTS;'
            'HEXALITH_EVENTSTORE_QUERY_SELECTOR_BINDINGS;HES_CANCELLABLE_PROJECTIONS')
        projects_projects = ("'$(MSBuildProjectName)' == 'Hexalith.Projects' or "
                             "$(MSBuildProjectName.StartsWith('Hexalith.Projects.'))")
        projects_properties = ET.SubElement(after_xml, 'PropertyGroup', {'Condition': projects_projects})
        ET.SubElement(projects_properties, 'DefineConstants').text = (
            '$(DefineConstants);HEXALITH_EVENTSTORE_CATALOG_API;HEXALITH_EVENTSTORE_CATALOG_HOSTS;'
            'HEXALITH_EVENTSTORE_QUERY_SELECTOR_BINDINGS;HES_CANCELLABLE_PROJECTIONS')
        worker_properties = ET.SubElement(after_xml, 'PropertyGroup',
                                          {'Condition': "'$(MSBuildProjectName)' == 'Hexalith.Projects.Workers'"})
        ET.SubElement(worker_properties, 'DefineConstants').text = '$(DefineConstants);SUPPORTED_PROJECT_READ_SOURCE'
        ET.SubElement(after_xml, 'Target', {'Name': 'ValidateCatalogSdkSelection'})
        ET.SubElement(after_xml, 'Target', {'Name': 'ValidateCanonicalBoundaryPackageCohort'})
        ET.ElementTree(after_xml).write(after_directory, encoding='utf-8', xml_declaration=True)
        # SDK PrepareEventStoreDevelopmentOwnerAsync runs `dotnet build` without -p: overlays.
        # Tenants/Parties Directory.Packages.props import Hexalith3 from
        # ../../Hexalith.Builds (two levels above the fixture root). Place the
        # overlay catalog and provenance there, outside the sealed Git copy.
        nested_props = private / 'Hexalith.Builds' / 'Props'
        if nested_props.exists() or (private / 'Hexalith.Builds').is_symlink():
            raise ValueError('The private Hexalith.Builds overlay path is occupied.')
        nested_props.mkdir(parents=True)
        shutil.copyfile(overlay, nested_props / 'Directory.Packages.props')
        shutil.copyfile(provenance, nested_props / 'ContainerProvenance.targets')
        source_restore_config = private / 'source-restore.config'
        native_audit.write_restore_config(source_restore_config)
        receipt['nugetHttpCache'] = str(source_http)
        source_environment = dict(os.environ, NUGET_PACKAGES=str(package_cache),
                                  NUGET_HTTP_CACHE_PATH=str(source_http),
                                  CustomAfterMicrosoftCommonTargets=str(overrides),
                                  CustomAfterDirectoryBuildTargets=str(after_directory),
                                  RestoreConfigFile=str(source_restore_config))
        receipt['sourcePackageCatalog'] = {'buildsCommit': actual_builds,
                                           'catalogSha256': hashlib.sha256(catalog.read_bytes()).hexdigest(),
                                           'overlaySha256': hashlib.sha256(overlay.read_bytes()).hexdigest(),
                                           'overridesSha256': hashlib.sha256(overrides.read_bytes()).hexdigest(),
                                           'afterDirectorySha256': hashlib.sha256(after_directory.read_bytes()).hexdigest(),
                                           'restoreConfigSha256': hashlib.sha256(source_restore_config.read_bytes()).hexdigest(),
                                           'nestedProvenanceSha256': hashlib.sha256(provenance.read_bytes()).hexdigest()}
        receipt['sources'] = native_cohort.select_sources(ROOT, selection, evidence, bounded)
        fixture_root = private / 'source-fixtures'
        source_proof = native_sources.create(ROOT, fixture_root, selection, evidence, bounded)
        receipt['sourceFixtureRoot'] = str(fixture_root)

        def source_properties(module: str) -> list[str]:
            properties = ['-p:NuGetAudit=true', '-p:NuGetAuditMode=all', '-p:NuGetAuditLevel=low', '-p:TreatWarningsAsErrors=true',
                          '-p:WarningsNotAsErrors=',
                          '-p:UseHexalithProjectReferences=false', '-p:UseNuGetDeps=true',
                          '-p:HexalithEventStoreFromSource=false', '-p:HexalithEventStoreVersion=' + EVENTSTORE_COHORT,
                          '-p:HexalithMcpCliVersion=' + mcpcli[0]]
            if module in native_sources.MODULES:
                properties.append('-p:HexalithBuildPackageVersions1=' + str(overlay))
                # Owner Directory.Packages.props imports Hexalith3BuildPackageProps
                # without Exists(); the isolated fixture has no nested Builds checkout.
                properties.append('-p:Hexalith1BuildPackageProps=' + str(overlay))
                properties.append('-p:Hexalith2BuildPackageProps=' + str(overlay))
                properties.append('-p:Hexalith3BuildPackageProps=' + str(overlay))
                properties.append('-p:HexalithContainerProvenanceTargets=' + str(provenance))
            return properties

        def restore_source_fixtures(attempt: int) -> set[str]:
            suffix = '' if attempt == 0 else '-retry-1'
            force_flag = ['--force'] if attempt > 0 else []
            source_diag_path = evidence / 'source-advisories-diagnostic.json'
            restored_identities: set[str] = set()
            restored_assets_paths: list[Path] = []

            def run_restore(project_rel: str, stem: str, working: Path, extra: list[str]) -> None:
                evidence_stem = evidence / (stem + suffix)
                assets_path = working / Path(project_rel).parent / 'obj/project.assets.json'
                try:
                    bounded(
                        ['dotnet', 'restore', project_rel, '--configfile', str(source_restore_config),
                         *force_flag, '-p:Configuration=Release', '-warnaserror', *extra],
                        300, evidence_stem, cwd=working, environment=source_environment,
                        require_complete_stdout=False,
                    )
                except RuntimeError as error:
                    known = restored_identities | native_audit.restored_package_identities(assets_path)
                    raise native_audit.classify_restore_failure(
                        error, evidence_stem, diagnostic_path=source_diag_path,
                        restored_packages=known, recovery_attempt=attempt,
                    ) from error
                restored_assets_paths.append(assets_path)
                restored_identities.update(native_audit.restored_package_identities(assets_path))

            for source in receipt['sources']:
                module = source['module']
                if module not in native_sources.MODULES:
                    continue
                properties = source_properties(module)
                working = fixture_root / module
                project = native_sources.host_project(module)
                run_restore(project, module + '-restore', working, properties)
                if module == 'Hexalith.Parties':
                    run_restore(
                        'src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj',
                        'parties-adapter-restore', working, ['-p:CopyLocalLockFileAssemblies=true', *properties],
                    )
                    if receipt.get('partiesC05Qualification'):
                        run_restore(native_sources.PARTIES_LEGACY_HOST, 'parties-legacy-mcp-restore', working, properties)
                if module == 'Hexalith.Projects':
                    # The Server restore also writes adapter assets. Its own project can
                    # declare audit exemptions independently of the Server's settings.
                    adapter_assets = working / 'src' / projects_adapter / 'obj/project.assets.json'
                    restored_assets_paths.append(adapter_assets)
                    restored_identities.update(native_audit.restored_package_identities(adapter_assets))
                    run_restore(native_sources.PROJECTS_WORKER, 'projects-workers-restore', working, properties)

            for assets_path in restored_assets_paths:
                native_audit.require_policy(
                    assets_path, diagnostic_path=source_diag_path,
                    restored_packages=restored_identities, recovery_attempt=attempt,
                )
                if attempt > 0:
                    native_audit.package_graph(assets_path)
            return restored_identities

        # Restore every source owner first, then prove the advisory HTTP cache before the long
        # compiles. Later builds use --no-restore so the audit source cannot rotate that snapshot.
        # On confirmed forward rotation, allow at most one fresh isolated re-restore in brand new caches.
        source_restored_packages = restore_source_fixtures(attempt=0)
        try:
            prove_source_advisories(
                private, package_cache, tools, bounded, evidence, receipt,
                restored_packages=source_restored_packages, recovery_attempt=0,
            )
        except native_audit.AdvisoryVerificationError as error:
            if error.classification != native_audit.CLASSIFICATION_CONFIRMED_ROTATION or 'sourceAdvisories' in receipt:
                raise
            prior_rotation_diag = error.diagnostic
            native_audit.write_diagnostic(prior_rotation_diag, evidence / 'source-advisories-attempt-0-diagnostic.json')
            package_cache, source_http = source_restore_caches(private, 1)
            package_cache.mkdir()
            receipt['nugetPackages'] = str(package_cache)
            receipt['nugetHttpCache'] = str(source_http)
            source_environment['NUGET_PACKAGES'] = str(package_cache)
            source_environment['NUGET_HTTP_CACHE_PATH'] = str(source_http)
            source_diag_path = evidence / 'source-advisories-diagnostic.json'
            retry_snapshot_diag = private / 'source-advisories-retry-1/diagnostic.json'
            try:
                source_restored_packages = restore_source_fixtures(attempt=1)
                prove_source_advisories(
                    private, package_cache, tools, bounded, evidence, receipt,
                    restored_packages=source_restored_packages,
                    recovery_attempt=1, prior_rotation_diag=prior_rotation_diag,
                )
            except native_audit.AdvisoryVerificationError as retry_error:
                if retry_error.classification == native_audit.CLASSIFICATION_CONFIRMED_ROTATION and 'sourceAdvisories' not in receipt:
                    escalated = dict(
                        retry_error.diagnostic,
                        classification=native_audit.CLASSIFICATION_PERSISTENT_MISMATCH,
                        reason='second_mismatch_after_retry',
                        priorRotationDiagnostic=prior_rotation_diag,
                    )
                    native_audit.write_diagnostic(escalated, retry_snapshot_diag, source_diag_path)
                    pages = ', '.join(escalated.get('offendingPages', [])) or 'index'
                    raise native_audit.AdvisoryVerificationError(
                        f'The native audit encountered {native_audit.CLASSIFICATION_PERSISTENT_MISMATCH} after single fresh source retry '
                        f'(second mismatch on {pages}).',
                        native_audit.CLASSIFICATION_PERSISTENT_MISMATCH,
                        escalated,
                    ) from retry_error
                if 'sourceAdvisories' not in receipt:
                    native_audit.preserve_prior_rotation(
                        retry_error, prior_rotation_diag,
                        retry_snapshot_diag if retry_snapshot_diag.parent.is_dir() else None,
                        source_diag_path,
                    )
                raise
            except RuntimeError as retry_error:
                if 'sourceAdvisories' not in receipt:
                    native_audit.preserve_prior_rotation(
                        retry_error, prior_rotation_diag,
                        retry_snapshot_diag if retry_snapshot_diag.parent.is_dir() else None,
                        source_diag_path,
                    )
                raise
        for source in receipt['sources']:
            module = source['module']
            if module not in native_sources.MODULES:
                continue
            properties = source_properties(module)
            working = fixture_root / module
            project = native_sources.host_project(module)
            source['HexalithEventStoreVersion'] = bounded(
                ['dotnet', 'msbuild', project, '-restore:false', '-getProperty:HexalithEventStoreVersion', *properties],
                30, evidence / (module + '-eventstore-version'), cwd=working, environment=source_environment)
            if source['HexalithEventStoreVersion'] != EVENTSTORE_COHORT:
                raise ValueError(f'{module} did not select the exact published EventStore cohort.')
            bounded(['dotnet', 'build', project, '--no-restore', '--configuration', 'Release', '-warnaserror', '-m:1',
                     *properties], 300, evidence / (module + '-build'), cwd=working, environment=source_environment,
                    require_complete_stdout=False)
            if module == 'Hexalith.Parties':
                bounded(['dotnet', 'build', 'src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj',
                         '--no-restore', '--configuration', 'Release', '-warnaserror', '-m:1', '-p:CopyLocalLockFileAssemblies=true', *properties],
                        300, evidence / 'parties-adapter-build', cwd=working, environment=source_environment,
                        require_complete_stdout=False)
                if receipt.get('partiesC05Qualification'):
                    bounded(['dotnet', 'build', native_sources.PARTIES_LEGACY_HOST, '--no-restore',
                             '--configuration', 'Release', '-warnaserror', '-m:1', *properties], 300,
                            evidence / 'parties-legacy-mcp-build', cwd=working, environment=source_environment,
                            require_complete_stdout=False)
            if module == 'Hexalith.Projects':
                bounded(['dotnet', 'build', native_sources.PROJECTS_WORKER, '--no-restore',
                         '--configuration', 'Release', '-warnaserror', '-m:1', *properties],
                        300, evidence / 'projects-workers-build', cwd=working, environment=source_environment,
                        require_complete_stdout=False)
            post_build_diagnostic = evidence / 'source-advisories-post-build-diagnostic.json'
            try:
                native_audit.require_cached_advisory_snapshot(source_http, receipt['sourceAdvisories'], post_build_diagnostic)
            except native_audit.AdvisoryVerificationError:
                receipt['advisoryDiagnostics']['sourcePostBuild'] = str(post_build_diagnostic)
                raise
        source_path = evidence / 'native-source-fixtures.json'
        native_sources.seal(source_proof)
        if receipt.get('partiesC05Qualification'):
            native_sources.require_parties_legacy_host(source_proof)
        save(source_path, source_proof)
        receipt['sourceFixtures'] = {'path': str(source_path.resolve()), 'sha256': hashlib.sha256(source_path.read_bytes()).hexdigest()}
        receipt['gateway'] = gateway_package_provenance(fixture_root)
        audit_path = evidence / 'native-reader-audit.json'
        save(audit_path, reader_audit_provenance(receipt))
        receipt['readerAudit'] = {'path': str(audit_path.resolve()), 'sha256': hashlib.sha256(audit_path.read_bytes()).hexdigest()}
        catalog_bundle = private / 'native-catalog-bundle'
        catalog_tmp = private / 'catalog-preparation-tmp'
        catalog_tmp.mkdir(mode=0o700)
        bounded(['dotnet', str(ROOT / 'tests/Hexalith.McpCli.AppHost/bin/Release/net11.0/Hexalith.McpCli.AppHost.dll'),
                 '--environment=Development', '--Topology:UsePackagedGateway=true', '--Topology:PrepareNativeCatalog=true',
                 '--Topology:NativeCatalogBundlePath=' + str(catalog_bundle)], 510, evidence / 'native-catalog-preparation',
                environment=dict(source_environment, McpCliCurrentNativeProfile='true', UseHexalithProjectReferences='false',
                                 UseNuGetDeps='true', HexalithEventStoreFromSource='false', HexalithEventStoreVersion=EVENTSTORE_COHORT,
                                 MCPCLI_NATIVE_SOURCE_FIXTURES=receipt['sourceFixtures']['path'],
                                 MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256=receipt['sourceFixtures']['sha256'],
                                 MCPCLI_NATIVE_READER_AUDIT_PATH=str(audit_path),
                                 MCPCLI_NATIVE_READER_AUDIT_SHA256=receipt['readerAudit']['sha256'],
                                 TMPDIR=str(catalog_tmp), TEMP=str(catalog_tmp), TMP=str(catalog_tmp)))
        receipt['nativeCatalogBundle'] = native_catalog_bundle_receipt(catalog_bundle)
        native_sources.require(json.loads(source_path.read_text()))
        python = Path(os.environ.get('HEXALITH_CI_PYTHON', ''))
        if not python.is_file():
            raise RuntimeError('The shared environment must supply its prepared Python interpreter.')
        tools['python'] = bounded([str(python), '--version'], 30, evidence / 'python-version')
        tools['jsonschema'] = bounded([str(python), '-c', 'import importlib.metadata; print(importlib.metadata.version("jsonschema"))'],
                                     30, evidence / 'jsonschema-version')
        if tools['jsonschema'] != '4.26.0':
            raise RuntimeError('The native product lane requires prepared jsonschema 4.26.0.')
        catalog_path = evidence / 'head-catalog.json'
        bounded([str(python), str(ROOT / 'tools/live-topology/capture_heads.py'), '--host',
                 str(ROOT / 'tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll'),
                 '--output', str(catalog_path)], 180, evidence / 'head-catalog-capture')
        receipt['headCatalog'] = {'path': str(catalog_path.resolve()), 'sha256': hashlib.sha256(catalog_path.read_bytes()).hexdigest()}
        runtime = private / 'runtime'
        bounded([str(python), str(ROOT / 'tools/live-topology/bootstrap-runtime.py'), str(runtime)], 900, evidence / 'runtime-bootstrap')
        binaries = json.loads((ROOT / 'tools/live-topology/binaries-current.json').read_text())
        for row in binaries:
            path = runtime / 'bin' / Path(row['source']).name
            if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
                raise RuntimeError(f'Private runtime binary hash mismatch: {path.name}')
        require_prepared_source(receipt['source_sha'])
        receipt.update(result='prepared', python=str(python), runtime=str(runtime),
                       path=str(python.parent) + os.pathsep + os.environ['PATH'])
        # The run step reads this receipt from the same task-owned evidence directory by default.
        save(evidence / 'preparation.json', receipt)
        print(f'Prepared live CI: {evidence / "preparation.json"}', flush=True)
    except BaseException as error:
        receipt.update(result='failed', error=f'{type(error).__name__}: {error}')
        try:
            save(evidence / 'preparation.json', receipt)
        finally:
            cleanup_private_directory(
                private, evidence,
                expected_identity=private_identity,
                expected_parent=temporary_root,
                active_failure=sys.exception() or error,
            )
        raise


def require_owned(path: Path, runtime: Path, *,
                  owned_bytes: bytes | None = None,
                  outside_bytes: bytes | None = None) -> dict:
    resolved = path.resolve()
    if resolved.name != 'result.json' or resolved.parent.parent != (runtime / 'runs').resolve():
        raise ValueError('Isolated receipt is outside the prepared runtime.')
    if owned_bytes is None:
        owned_bytes = read_receipt_bytes(path)
    if outside_bytes is None:
        outside_bytes = read_receipt_bytes(path.parent / 'outside.json')
    try:
        owned = json.loads(owned_bytes.decode('utf-8'))
        outside_doc = json.loads(outside_bytes.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise ValueError('Private runtime receipt or namespace proof is malformed.') from error
    if not isinstance(owned, dict) or not isinstance(outside_doc, dict) or 'namespaces' not in outside_doc:
        raise ValueError('Private runtime did not prove prerequisites, private namespaces and owned cleanup.')
    stopped = owned.get('ownedInfrastructureStopped', {})
    namespaces = owned.get('namespaces', {})
    outside = outside_doc['namespaces']
    def native_namespaces(value):
        return isinstance(value, dict) and set(value) == NAMESPACES and all(
            isinstance(identity, str) and re.fullmatch(name + r':\[[1-9][0-9]*\]', identity)
            for name, identity in value.items())
    if type(owned.get('commandExitCode')) is not int or owned['commandExitCode'] != 0 \
            or 'error' in owned or 'cleanupErrors' in owned \
            or type(owned.get('supervisorPid')) is not int or owned['supervisorPid'] != 1 \
            or owned.get('prerequisitesReady') is not True \
            or not isinstance(stopped, dict) or set(stopped) != SERVICES \
            or any(type(value) is not int or not -signal.NSIG < value <= 255 for value in stopped.values()) \
            or not native_namespaces(namespaces) or not native_namespaces(outside) \
            or any(namespaces[key] == outside[key] for key in namespaces):
        raise ValueError('Private runtime did not prove prerequisites, private namespaces and owned cleanup.')
    return owned


@contextmanager
def diagnostic_directory(path: Path | str, *, parent: int | None = None,
                         missing_ok: bool = False, create: bool = False) -> Iterator[int | None]:
    if create:
        try:
            os.mkdir(path, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    except FileNotFoundError:
        if not missing_ok:
            raise
        yield None
        return
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def read_diagnostic(directory: int, name: str, environment=None, *, sanitize=sanitized) -> str:
    def open_leaf(path, flags):
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)

    with open(name, 'rb', opener=open_leaf) as stream:
        status = os.fstat(stream.fileno())
        if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
            raise ValueError(f'The {name} diagnostic must be a regular file with one link.')
        content, _ = read_command_channel(stream, environment, sanitize=sanitize)
        return content


def publish_diagnostic(directory: int, name: str, content: str) -> None:
    # Stage a private file and replace the leaf, never write through an existing inode.
    staged = '.mcpcli-redacted-' + uuid.uuid4().hex
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='') as stream:
            stream.write(content)
        os.replace(staged, name, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        try:
            os.unlink(staged, dir_fd=directory)
        except FileNotFoundError:
            pass


def copy_diagnostics(runtime: Path, output: Path) -> None:
    """Copy an explicit allowlist, excluding state stores, issuer credentials and keys."""
    environment = dict(os.environ)
    require_evidence_credentials(environment)
    names = {'result.json', 'outside.json', 'command.stdout.txt', 'command.stderr.txt',
             'sentry.log', 'redis.log', 'placement.log', 'scheduler.log', 'initial-redis-backup.json', 'native-catalog.json'}
    with diagnostic_directory(runtime / 'runs', missing_ok=True) as runs:
        if runs is None:
            return
        for run in sorted(os.listdir(runs)):
            if not stat.S_ISDIR(os.stat(run, dir_fd=runs, follow_symlinks=False).st_mode):
                continue
            with diagnostic_directory(run, parent=runs) as directory:
                for name in sorted(names):
                    try:
                        mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
                    except FileNotFoundError:
                        continue
                    if not stat.S_ISREG(mode):
                        continue
                    content = read_diagnostic(directory, name, environment)
                    with (diagnostic_directory(output.parent) as output_parent,
                          diagnostic_directory(output.name, parent=output_parent, create=True) as destination,
                          diagnostic_directory(run, parent=destination, create=True) as copied):
                        publish_diagnostic(copied, name, content)


INDEPENDENT_CASE_TIMEOUT = 960
RUN_TIMEOUT_SECONDS = 13800
RUN_REMAINING_TIMEOUT_SECONDS = 12840
CLEANUP_HEADROOM_SECONDS = 600
BOUNDARY_RECEIPT_FILE = 'boundary-receipt.json'
PRE_VECTOR_CASES = (
    ('boundary', 'Hexalith.McpCli.Integration.Tests.SharedHeadBoundaryTests', 'SharedHeadsPreserveAuthorizationAndDeactivationSafety'),
)
POST_VECTOR_CASES = (
    ('projects-qualification', 'Hexalith.McpCli.Integration.Tests.ProjectsReadQualificationTests', 'QualifiesPopulatedReadsAndAccessDenial'),
    ('smoke', 'Hexalith.McpCli.Integration.Tests.GatewaySmokeTests', 'AuthenticatedQueryReturnsSuccessfulDocument'),
)
INDEPENDENT_CASES = (*PRE_VECTOR_CASES, *POST_VECTOR_CASES)


def require_independent_case(path: Path, class_name: str, method: str, *, xml_bytes: bytes | None = None) -> None:
    """Reject skipped, replaced, duplicate or runner-error cases even after a zero process exit."""
    raw = read_receipt_bytes(path) if xml_bytes is None else xml_bytes
    try:
        xml = ET.fromstring(raw)
    except (ET.ParseError, LookupError, ValueError) as error:
        raise ValueError(f'Independent case must contain valid XML for {class_name}.{method}.') from error
    assemblies, cases = xml.findall('assembly'), xml.findall('.//test')
    if len(assemblies) != 1 or len(cases) != 1 or any(assemblies[0].get(key) != value for key, value in
            [('total', '1'), ('passed', '1'), ('failed', '0'), ('skipped', '0'), ('errors', '0')]) \
            or cases[0].get('result') != 'Pass' or cases[0].get('method') != method or cases[0].get('type') != class_name:
        raise ValueError(f'Independent case must contain exactly one passing, unskipped {class_name}.{method}.')


def require_directory_identity(actual: os.stat_result, expected: os.stat_result) -> None:
    if not stat.S_ISDIR(actual.st_mode) or not os.path.samestat(actual, expected):
        raise ValueError('Live generation staging directory changed before use.')


def redact_generation(generation: Path, *, staging_identity: os.stat_result | None = None,
                      parent_identity: os.stat_result | None = None) -> None:
    """Sanitize retained child stdout/stderr logs and test XML inside one generation directory."""
    def visit(directory: int) -> None:
        for name in sorted(os.listdir(directory)):
            status = os.stat(name, dir_fd=directory, follow_symlinks=False)
            channel = name == 'tests.xml' or name.endswith(('.stdout.txt', '.stderr.txt'))
            if not channel and stat.S_ISDIR(status.st_mode):
                with diagnostic_directory(name, parent=directory) as child:
                    visit(child)
            elif not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
                raise ValueError(f'The {name} diagnostic must be a regular file with one link.')
            elif channel:
                content = read_diagnostic(directory, name, sanitize=sanitized_xml if name == 'tests.xml' else sanitized)
                publish_diagnostic(directory, name, content)

    with diagnostic_directory(generation.parent) as parent:
        if parent_identity is not None:
            require_directory_identity(os.fstat(parent), parent_identity)
        with diagnostic_directory(generation.name, parent=parent) as directory:
            if staging_identity is not None:
                require_directory_identity(os.fstat(directory), staging_identity)
            visit(directory)


class LiveGeneration:
    """Keep raw output outside any live upload until a single atomic promotion."""

    def __init__(self, evidence: Path, run_id: str):
        self.output = evidence / run_id
        staging_parent = evidence.parent
        # A local diagnostic invocation may select a nested evidence path. Keep its
        # raw files out of the default upload root as well as the selected one.
        default_upload = ROOT / DEFAULT_EVIDENCE_PATH
        if staging_parent.is_relative_to(default_upload):
            staging_parent = default_upload.parent
        if staging_parent.resolve(strict=True) != staging_parent or evidence.resolve(strict=True) != evidence:
            raise ValueError('Live generation staging and the evidence path must not traverse symbolic links.')
        with (diagnostic_directory(staging_parent) as parent, diagnostic_directory(evidence) as destination):
            self.evidence_identity = os.fstat(destination)
            if os.fstat(parent).st_dev != self.evidence_identity.st_dev:
                raise ValueError('Live generation staging and the evidence directory must share a filesystem.')
            try:
                os.stat(self.output.name, dir_fd=destination, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), self.output)
        self.private = Path(tempfile.mkdtemp(prefix='.mcpcli-live-stage-', dir=staging_parent))
        self.private_identity = self.private.lstat()
        self.staging = self.private / 'generation'
        self.staging_identity = None
        try:
            with diagnostic_directory(self.private) as private:
                require_directory_identity(os.fstat(private), self.private_identity)
                os.mkdir(self.staging.name, mode=0o700, dir_fd=private)
                self.staging_identity = os.stat(self.staging.name, dir_fd=private, follow_symlinks=False)
        except BaseException as error:
            discard_live_generation(self, error)
            raise

    def redact(self) -> None:
        redact_generation(self.staging, staging_identity=self.staging_identity, parent_identity=self.private_identity)

    def publish(self) -> None:
        # Linux renameat2 with RENAME_NOREPLACE prevents overwriting even an empty
        # destination. Do not copy if the filesystem refuses this atomic move.
        rename = ctypes.CDLL(None, use_errno=True).renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        with diagnostic_directory(self.private) as source_parent:
            require_directory_identity(os.fstat(source_parent), self.private_identity)
            with diagnostic_directory(self.output.parent) as destination:
                if not os.path.samestat(os.fstat(destination), self.evidence_identity):
                    raise ValueError('Live evidence directory changed before generation publication.')
                current = os.stat(self.staging.name, dir_fd=source_parent, follow_symlinks=False)
                require_directory_identity(current, self.staging_identity)
                if rename(source_parent, os.fsencode(self.staging.name), destination, os.fsencode(self.output.name), 1):
                    error = ctypes.get_errno()
                    raise OSError(error, os.strerror(error), self.output)

    def discard(self) -> None:
        with diagnostic_directory(self.private.parent) as parent:
            with diagnostic_directory(self.private.name, parent=parent, missing_ok=True) as private:
                if private is None:
                    return
                require_directory_identity(os.fstat(private), self.private_identity)
                if self.staging_identity is not None:
                    try:
                        current = os.stat(self.staging.name, dir_fd=private, follow_symlinks=False)
                    except FileNotFoundError:
                        pass  # The generation was atomically published (or is already gone).
                    else:
                        require_directory_identity(current, self.staging_identity)
                shutil.rmtree(self.private.name, dir_fd=parent)


def live_error_detail(error: BaseException) -> str:
    return '\n'.join((f'{type(error).__name__}: {error}', *getattr(error, '__notes__', ())))


def raise_diagnostic_failures(first: BaseException, second: BaseException) -> None:
    """Keep the first failure unless the second is a cancellation."""
    if isinstance(first, Exception) and not isinstance(second, Exception):
        first, second = second, first
    first.add_note(f'Additional diagnostics failure: {live_error_detail(second)}')
    raise first from second


def redact_live_generation(generation: LiveGeneration, *, boundary: bool) -> None:
    try:
        generation.redact()
    except BaseException as first:
        if boundary:
            try:
                generation.redact()
                generation.publish()
            except BaseException as retry:
                raise_diagnostic_failures(first, retry)
        # A retry salvages uploadable diagnostics, not the failed boundary run.
        raise
    generation.publish()


def collect_live_diagnostics(runtime: Path | None, generation: LiveGeneration | None,
                             *, redact: bool = True, boundary: bool = False) -> None:
    if generation is None:
        return
    failure = None
    try:
        collect_and_publish_live_diagnostics(runtime, generation, redact=redact, boundary=boundary)
    except BaseException as error:
        failure = error
        raise
    finally:
        discard_live_generation(generation, failure)


def discard_live_generation(generation: LiveGeneration, failure: BaseException | None) -> None:
    try:
        generation.discard()
    except BaseException as cleanup_error:
        if failure is None:
            raise
        if not isinstance(cleanup_error, Exception):
            raise_diagnostic_failures(failure, cleanup_error)
        add_live_publication_note(failure, LIVE_STAGE_CLEANUP_NOTE, cleanup_error)


def collect_and_publish_live_diagnostics(runtime: Path | None, generation: LiveGeneration,
                                         *, redact: bool, boundary: bool) -> None:
    copy_error = None
    if runtime is not None:
        try:
            copy_diagnostics(runtime, generation.staging / 'runtime-diagnostics')
        except BaseException as error:
            copy_error = error
    try:
        if redact:
            redact_live_generation(generation, boundary=boundary)
    except BaseException as error:
        if copy_error is not None:
            raise_diagnostic_failures(copy_error, error)
        raise
    if copy_error is not None:
        raise copy_error


def report_live_diagnostics_failure(report: dict, error: BaseException, primary: BaseException | None) -> bool:
    """Record diagnostics and indicate whether they should become the propagated failure."""
    detail = live_error_detail(error)
    if report['result'] != 'failed':
        report.update(result='failed', fullLiveAccepted=False, error=detail)
        return True
    report['diagnosticsError'] = detail
    if primary is not None and not isinstance(primary, Exception):
        safe_detail = render_live_diagnostic(lambda: detail, '[Details unavailable]')
        primary.add_note(f'{LIVE_DIAGNOSTICS_FAILURE_NOTE}: {safe_detail}')
        return False
    return not isinstance(error, Exception)


def load_prepared_context(evidence: Path) -> tuple[dict, Path, Path, dict[str, str], str, str]:
    """Validate caller contract, preparation provenance, runtime binaries, and build child environment."""
    require_contract()
    source = Path(os.environ.get('MCPCLI_CI_PREPARATION', str(evidence / 'preparation.json')))
    if source.resolve() != (evidence / 'preparation.json').resolve():
        raise ValueError('Preparation must come from the current evidence directory.')
    preparation_bytes = read_receipt_bytes(evidence / 'preparation.json')
    prepared = json.loads(preparation_bytes)
    ownership_id = (evidence / OWNER_FILE).read_text().strip()
    if prepared.get('result') != 'prepared' or prepared.get('ownershipId') != ownership_id:
        raise ValueError('Current successful preparation receipt is required.')
    require_prepared_source(prepared.get('source_sha'))
    gateway = require_prepared_provenance(prepared, evidence)
    source_overrides = require_source_catalog(prepared)
    reader_audit = require_reader_audit(prepared)
    prepared_runtime = Path(prepared['runtime']).resolve()
    python = Path(prepared['python'])
    if not prepared_runtime.is_dir() or not python.is_file() or not TESTS.is_file():
        raise ValueError('Prepared private runtime, Python and built Release integration tests are required.')
    for row in json.loads((ROOT / 'tools/live-topology/binaries-current.json').read_text()):
        binary = prepared_runtime / 'bin' / Path(row['source']).name
        if hashlib.sha256(binary.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(f'Prepared runtime binary hash mismatch: {binary.name}')
    private_root = Path(prepared['privateDirectory']).resolve()
    catalog_bundle = private_root / 'native-catalog-bundle'
    # The reader audit checked above seals the advisory proof for the successful restore.
    attempt = prepared.get('sourceAdvisories', {}).get('recoveryAttempt')
    nuget_packages, nuget_http_cache = source_restore_caches(private_root, attempt)
    for field, label, cache in (('nugetPackages', 'package', nuget_packages),
                                ('nugetHttpCache', 'HTTP', nuget_http_cache)):
        if prepared.get(field) != str(cache) or cache.is_symlink() or not cache.is_dir():
            raise ValueError(f'Prepared NuGet {label} cache is invalid or differs from the verified restore attempt.')
    environment = os.environ.copy()
    for key in list(environment):
        if key == 'MCPCLI_QUALIFY_PARTIES_C05' or key.startswith(('MCPCLI_LIVE_', 'EVENTSTORE_')):
            del environment[key]
    environment.update(McpCliCurrentNativeProfile='true', MCPCLI_ISOLATED_RUNTIME_DIR=str(prepared_runtime),
                       NUGET_PACKAGES=str(nuget_packages),
                       MCPCLI_NATIVE_SOURCE_FIXTURES=prepared['sourceFixtures']['path'],
                       MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256=prepared['sourceFixtures']['sha256'],
                       CustomAfterMicrosoftCommonTargets=str(source_overrides),
                       CustomAfterDirectoryBuildTargets=str(source_overrides.with_name('source-runtime-after-directory.targets')),
                       RestoreConfigFile=str(source_overrides.with_name('source-restore.config')),
                       NUGET_HTTP_CACHE_PATH=str(nuget_http_cache),
                       UseHexalithProjectReferences='false', UseNuGetDeps='true',
                       HexalithEventStoreFromSource='false', HexalithEventStoreVersion=EVENTSTORE_COHORT,
                       Topology__UsePackagedGateway='true',
                       MCPCLI_EVENTSTORE_PACKAGE_SOURCE_COMMIT=gateway['sourceCommit'],
                       MCPCLI_NATIVE_READER_AUDIT_PATH=str(reader_audit),
                       MCPCLI_NATIVE_READER_AUDIT_SHA256=prepared['readerAudit']['sha256'],
                       MCPCLI_NATIVE_CATALOG_BUNDLE_PATH=str(catalog_bundle),
                       MCPCLI_NATIVE_CATALOG_BUNDLE_SHA256=prepared['nativeCatalogBundle']['sha256'],
                       PATH=str(python.parent) + os.pathsep + prepared['path'])
    return prepared, prepared_runtime, python, environment, ownership_id, hashlib.sha256(preparation_bytes).hexdigest()


def require_preparation_digest(evidence: Path, expected: str) -> None:
    if hashlib.sha256(read_receipt_bytes(evidence / 'preparation.json')).hexdigest() != expected:
        raise ValueError('The preparation.json receipt changed during the live phase.')


def retained_generation_paths(detail: str, generation: Path, output: Path) -> str:
    # Keep report-facing links useful after promotion without changing recorded argv.
    return detail.replace(str(generation) + os.sep, str(output) + os.sep)


def execute_independent_cases(cases, *, evidence: Path, generation: Path, output: Path, prepared: dict, python: Path,
                              runtime: Path, environment: dict, report: dict,
                              independent_receipts: list[Path], independent_errors: list[str]) -> None:
    """Run each registered independent case once with fresh state and current provenance."""
    for name, class_name, method in cases:
        case = generation / name
        case.mkdir()
        try:
            require_prepared_provenance(prepared, evidence)
            bounded([str(python), str(ROOT / 'tools/live-topology/run-isolated.py'), '--', 'dotnet', str(TESTS),
                     '-class', class_name, '-failSkips', '-result-xml', str(case / 'tests.xml')],
                    INDEPENDENT_CASE_TIMEOUT, case / 'process', environment={**environment, 'MCPCLI_LIVE_OUTPUT': str(case),
                        **({'MCPCLI_QUALIFY_PARTIES_C05': '1'} if name == 'boundary' and prepared.get('partiesC05Qualification') else {})})
            require_independent_case(case / 'tests.xml', class_name, method)
            lines = (case / 'process.stdout.txt').read_text().splitlines()
            runs = [Path(line.removeprefix('Isolated run: ')) for line in lines if line.startswith('Isolated run: ')]
            if len(runs) != 1:
                raise ValueError(f'Independent {name} omitted its isolated runtime receipt.')
            raw_receipt = runs[0] / 'result.json'
            require_owned(raw_receipt, runtime)
            receipt = raw_receipt.resolve()
            if receipt in independent_receipts:
                raise ValueError('Independent cases reused an isolated runtime receipt.')
            independent_receipts.append(receipt)
            report[name] = {'result': 'passed', 'receipt': str(receipt)}
        except Exception as error:
            detail = retained_generation_paths(str(error), generation, output)
            report[name] = {'result': 'failed', 'error': f'{type(error).__name__}: {detail}'}
            independent_errors.append(f'independent {name} failed: {detail}')


def execute_vectors_and_post_cases(*, evidence: Path, generation: Path, output: Path, prepared: dict, python: Path,
                                   runtime: Path, environment: dict, report: dict,
                                   independent_receipts: list[Path], independent_errors: list[str],
                                   vector_budget: int | None = None) -> None:
    """Execute the remaining cases and match each passing case to a distinct owned run."""
    vectors = generation / 'vectors'
    lane_path = vectors / 'live-lane.json'
    retained_lane_path = output / 'vectors/live-lane.json'
    require_prepared_provenance(prepared, evidence)
    vector_error = None
    expected = []
    vector_runs: set[Path] = set()
    pre_vector_runs = {receipt.parent for receipt in independent_receipts}
    budget = (RUN_TIMEOUT_SECONDS - len(INDEPENDENT_CASES) * INDEPENDENT_CASE_TIMEOUT - CLEANUP_HEADROOM_SECONDS
              if vector_budget is None else vector_budget)
    try:
        # Give each qualified AppHost startup its own share of the fixture budget.
        bounded([str(python), str(ROOT / 'tools/live-topology/run-vectors.py'),
                 '--max-workers', '1', '--output', str(vectors)],
                budget,
                generation / 'vectors-process', environment=environment, require_complete_stdout=False)
        lane = json.loads(read_receipt_bytes(lane_path))
        # The live set is every approved vector with a companion plan; a vector without one is loopback-only.
        expected = sorted(operation for operation in (json.loads(path.read_text())['operation'] for path in
                          (ROOT / 'tools/conformance-vectors/v1/current/modules').rglob('*.vector.json'))
                          if (ROOT / 'tools/live-topology/plans-current' / (operation + '.json')).is_file())
        outcomes = lane.get('vectors', [])
        if not expected or len(set(expected)) != len(expected) or lane.get('coverage') != expected \
                or lane.get('result') != 'passed' or lane.get('fullLiveAccepted') is not True \
                or lane.get('failFastTriggered', False) is not False \
                or type(lane.get('skipped', 0)) is not int or lane.get('skipped', 0) != 0 \
                or type(lane.get('passed')) is not int or lane['passed'] != len(expected) \
                or type(lane.get('failed')) is not int or lane['failed'] != 0 \
                or sorted(item.get('operation', '') for item in outcomes) != expected \
                or any(item.get('result') != 'passed' or type(item.get('exitCode')) is not int
                       or item['exitCode'] != 0 for item in outcomes):
            raise ValueError('Complete current passing evidence for every approved live vector is required; partial/preflight/skipped evidence is refused.')
        for item in outcomes:
            raw_vector_receipt = Path(item['isolatedReceipt'])
            require_owned(raw_vector_receipt, runtime)
            vector_receipt = raw_vector_receipt.resolve()
            vector_run = vector_receipt.parent
            if vector_run in vector_runs:
                raise ValueError('Vectors reused an isolated runtime directory.')
            if vector_run in pre_vector_runs:
                raise ValueError('Vector reused an independent case isolated runtime receipt.')
            vector_runs.add(vector_run)
        report['vectors'] = {'result': 'passed', 'count': len(expected), 'receipt': str(retained_lane_path)}
    except BaseException as error:
        failures = []
        interrupted = []
        skipped_fail_fast = []
        fail_fast_reason = None
        lane_error = None
        try:
            lane = json.loads(read_receipt_bytes(lane_path))
            lane_error = lane.get('error')
            fail_fast_reason = lane.get('failFastReason')
            def interrupted_worker(item):
                return item.get('result') == 'running' or (
                    item.get('result') == 'failed' and item.get('exitCode') == 143)
            failures = [{key: item.get(key) for key in ('operation', 'result', 'error')}
                        for item in lane.get('vectors', []) if item.get('result') == 'failed' and not interrupted_worker(item)]
            interrupted = [{key: item.get(key) for key in ('operation', 'result', 'error')}
                           for item in lane.get('vectors', []) if interrupted_worker(item)]
            skipped_fail_fast = [item.get('operation') for item in lane.get('vectors', [])
                                 if item.get('result') == 'skipped-fail-fast']
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):
            pass  # Retain the original failure and still attempt the post-vector independent cases.
        detail = '; failed Operations: ' + ', '.join(str(item['operation']) for item in failures) if failures else ''
        if interrupted:
            detail += '; interrupted Operations: ' + ', '.join(str(item['operation']) for item in interrupted)
        if skipped_fail_fast:
            detail += f'; skipped-fail-fast Operations ({len(skipped_fail_fast)}): ' + ', '.join(map(str, skipped_fail_fast))
        if fail_fast_reason:
            detail += f'; fail-fast reason: {fail_fast_reason}'
        if lane_error:
            detail += f'; lane error: {lane_error}'
        detail += f'; lane receipt: {retained_lane_path}; runner stdout: {output / "vectors-process.stdout.txt"}'
        vector_error = RuntimeError(retained_generation_paths(str(error) + detail, generation, output))
        for outcome in (*failures, *interrupted):
            if isinstance(outcome.get('error'), str):
                outcome['error'] = retained_generation_paths(outcome['error'], generation, output)
        if isinstance(lane_error, str):
            lane_error = retained_generation_paths(lane_error, generation, output)
        report['vectors'] = {'result': 'failed', 'error': str(vector_error), 'failures': failures,
                             'interrupted': interrupted, 'skippedFailFast': skipped_fail_fast,
                             'failFastReason': fail_fast_reason, 'laneError': lane_error,
                             'receipt': str(retained_lane_path)}
        if not isinstance(error, Exception):
            print(sanitized(f'Live CI interrupted: {type(error).__name__}: {vector_error}'), file=sys.stderr)
            raise
    execute_independent_cases(POST_VECTOR_CASES, evidence=evidence, generation=generation, output=output,
                              prepared=prepared, python=python,
                              runtime=runtime, environment=environment, report=report,
                              independent_receipts=independent_receipts, independent_errors=independent_errors)
    if vector_error or independent_errors:
        raise RuntimeError('; '.join(([str(vector_error)] if vector_error else []) + independent_errors))
    independent_runs = {receipt.parent for receipt in independent_receipts}
    if vector_runs & independent_runs:
        raise ValueError('An independent case reused a vector isolated runtime directory.')
    runs = runtime / 'runs'
    actual_runs = set(runs.iterdir())
    if actual_runs != vector_runs | independent_runs or any(run.is_symlink() or not run.is_dir() for run in actual_runs):
        raise ValueError(f'Expected exactly {len(expected)} fresh vector runtimes and {len(INDEPENDENT_CASES)} independent runtimes matching the verified receipts.')


def verify_boundary_receipt(evidence: Path, prepared: dict, preparation_sha256: str, runtime: Path, ownership_id: str,
                            prior_report: dict | None) -> tuple[dict, str, list[Path]]:
    """Verify the hash-bound boundary receipt and its retained artifacts."""
    receipt_path = evidence / BOUNDARY_RECEIPT_FILE
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise ValueError('Verified boundary-receipt.json is required before running remaining live checks.')
    require_preparation_digest(evidence, preparation_sha256)
    raw_bytes = read_receipt_bytes(receipt_path)
    receipt_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    expected_ref = {'path': str(receipt_path.resolve()), 'sha256': receipt_sha256}
    if (not isinstance(prior_report, dict)
            or prior_report.get('result') != 'boundary-passed'
            or prior_report.get('phase') != 'boundary'
            or prior_report.get('preparationRunId') != prepared['runId']
            or prior_report.get('boundaryReceipt') != expected_ref):
        raise ValueError('A verified boundary-passed ci-live.json matching boundary-receipt.json is required before running remaining live checks.')
    try:
        document = json.loads(raw_bytes.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise ValueError('The boundary-receipt.json file is malformed.') from error
    if not isinstance(document, dict):
        raise ValueError('The boundary-receipt.json file must be a JSON object.')
    recorded_digest = document.get('contentSha256')
    payload = {key: value for key, value in document.items() if key != 'contentSha256'}
    if not isinstance(recorded_digest, str) or canonical_digest(payload) != recorded_digest:
        raise ValueError('The boundary-receipt.json content hash does not match its fields.')
    boundary_run_id = document.get('boundaryRunId')
    if (document.get('schema') != 'mcpcli-live-boundary/v1'
            or document.get('result') != 'passed'
            or document.get('fullLiveAccepted') is not False
            or document.get('ownershipId') != ownership_id
            or document.get('preparationRunId') != prepared['runId']
            or document.get('preparationSha256') != preparation_sha256
            or document.get('runtime') != str(runtime.resolve())
            or not isinstance(boundary_run_id, str)
            or re.fullmatch(r'[0-9a-f]{32}', boundary_run_id) is None
            or prior_report.get('runId') != boundary_run_id
            or document.get('output') != str((evidence / boundary_run_id).resolve())):
        raise ValueError('The boundary-receipt.json metadata does not match the current prepared evidence.')
    cases = document.get('cases')
    expected_names = {name for name, _, _ in PRE_VECTOR_CASES}
    if not isinstance(cases, dict) or set(cases) != expected_names:
        raise ValueError('The boundary-receipt.json file must cover every pre-vector independent case.')
    independent_receipts: list[Path] = []
    for name, class_name, method in PRE_VECTOR_CASES:
        entry = cases[name]
        if (not isinstance(entry, dict)
                or entry.get('result') != 'passed'
                or entry.get('className') != class_name
                or entry.get('method') != method
                or not isinstance(entry.get('receipt'), str)
                or not isinstance(entry.get('testsXml'), str)):
            raise ValueError(f'The boundary-receipt.json entry for {name} is incomplete or did not pass.')
        raw_case_receipt = Path(entry['receipt'])
        if raw_case_receipt.is_symlink() or not raw_case_receipt.is_file():
            raise ValueError(f'The boundary runtime receipt must be a regular file: {name}.')
        case_receipt = raw_case_receipt.resolve()
        if case_receipt.name != 'result.json' or case_receipt.parent.parent != (runtime / 'runs').resolve():
            raise ValueError('Isolated receipt is outside the prepared runtime.')
        raw_outside = raw_case_receipt.parent / 'outside.json'
        if raw_outside.is_symlink() or not raw_outside.is_file():
            raise ValueError(f'The boundary namespace proof must be a regular file: {name}.')
        case_receipt_bytes = read_receipt_bytes(raw_case_receipt)
        outside_bytes = read_receipt_bytes(raw_outside)
        require_owned(raw_case_receipt, runtime, owned_bytes=case_receipt_bytes, outside_bytes=outside_bytes)
        if case_receipt in independent_receipts:
            raise ValueError('Boundary receipt reused an isolated runtime receipt.')
        if hashlib.sha256(case_receipt_bytes).hexdigest() != entry.get('receiptSha256'):
            raise ValueError(f'The boundary runtime receipt changed after run-boundary: {name}.')
        if hashlib.sha256(outside_bytes).hexdigest() != entry.get('outsideSha256'):
            raise ValueError(f'The boundary namespace proof changed after run-boundary: {name}.')
        raw_expected_xml = evidence / boundary_run_id / name / 'tests.xml'
        raw_tests_xml = Path(entry['testsXml'])
        if raw_tests_xml.is_symlink() or raw_expected_xml.is_symlink() or not raw_tests_xml.is_file():
            raise ValueError(f'The boundary tests.xml artifact must be a regular file: {name}.')
        tests_xml = raw_tests_xml.resolve()
        if tests_xml != raw_expected_xml.resolve():
            raise ValueError(f'The boundary tests.xml artifact changed or is missing: {name}.')
        tests_xml_bytes = read_receipt_bytes(raw_tests_xml)
        if hashlib.sha256(tests_xml_bytes).hexdigest() != entry.get('testsXmlSha256'):
            raise ValueError(f'The boundary tests.xml artifact changed or is missing: {name}.')
        require_independent_case(tests_xml, class_name, method, xml_bytes=tests_xml_bytes)
        if entry.get('runDirectory') != case_receipt.parent.name:
            raise ValueError(f'The boundary run directory identity changed: {name}.')
        independent_receipts.append(case_receipt)
    if document.get('runtimeRuns') != sorted(receipt.parent.name for receipt in independent_receipts):
        raise ValueError('The boundary receipt run directories do not match its verified cases.')
    return document, receipt_sha256, independent_receipts


def require_fresh_boundary_runtime(runtime: Path, independent_receipts: list[Path]) -> None:
    runs_dir = runtime / 'runs'
    if runs_dir.is_symlink() or not runs_dir.is_dir():
        raise ValueError('CI requires a fresh prepared runtime containing the verified boundary run.')
    actual_runs = sorted(path.name for path in runs_dir.iterdir())
    if actual_runs != sorted(receipt.parent.name for receipt in independent_receipts):
        raise ValueError('CI requires a fresh prepared runtime containing only the verified boundary run.')


def run_boundary(evidence: Path) -> None:
    receipt_path = evidence / BOUNDARY_RECEIPT_FILE
    if receipt_path.is_symlink() or receipt_path.exists():
        raise ValueError('CI requires a fresh prepared evidence directory without an existing boundary receipt.')
    report = {'result': 'running', 'phase': 'boundary', 'fullLiveAccepted': False, 'runId': uuid.uuid4().hex}
    save_live_report(evidence, report)
    runtime = None
    boundary_document = None
    generation = None
    diagnostics_attempted = False
    redaction_attempted = False
    try:
        prepared, prepared_runtime, python, environment, ownership_id, preparation_sha256 = load_prepared_context(evidence)
        runs_dir = prepared_runtime / 'runs'
        if runs_dir.is_symlink() or runs_dir.exists():
            raise ValueError('CI requires a fresh prepared runtime with no previous runs.')
        runtime = prepared_runtime
        generation = LiveGeneration(evidence, report['runId'])
        report.update(preparationRunId=prepared['runId'], output=str(generation.output))
        report['vectors'] = {'result': 'not-run', 'reason': 'Boundary phase only; remaining live vectors, Projects qualification, and smoke have not executed yet.'}
        independent_errors: list[str] = []
        independent_receipts: list[Path] = []
        execute_independent_cases(PRE_VECTOR_CASES, evidence=evidence, generation=generation.staging, output=generation.output,
                                  prepared=prepared, python=python,
                                  runtime=runtime, environment=environment, report=report,
                                  independent_receipts=independent_receipts, independent_errors=independent_errors)
        if independent_errors:
            report['vectors'] = {'result': 'not-run', 'reason': 'Independent safety cases failed before vector execution.'}
            raise RuntimeError('; '.join(independent_errors))
        require_prepared_provenance(prepared, evidence)
        actual_runs = sorted(path.name for path in (runtime / 'runs').iterdir())
        if len(actual_runs) != len(PRE_VECTOR_CASES):
            raise ValueError(f'Expected exactly {len(PRE_VECTOR_CASES)} fresh boundary runtime(s).')
        # Publish redacted boundary outputs at their final paths before hashing.
        diagnostics_attempted = True
        copy_diagnostics(runtime, generation.staging / 'runtime-diagnostics')
        redaction_attempted = True
        redact_live_generation(generation, boundary=True)
        cases = {}
        for name, class_name, method in PRE_VECTOR_CASES:
            raw_case_receipt = Path(report[name]['receipt'])
            raw_tests_xml = generation.output / name / 'tests.xml'
            case_receipt_bytes = read_receipt_bytes(raw_case_receipt)
            outside_bytes = read_receipt_bytes(raw_case_receipt.parent / 'outside.json')
            require_owned(raw_case_receipt, runtime, owned_bytes=case_receipt_bytes, outside_bytes=outside_bytes)
            tests_xml_bytes = read_receipt_bytes(raw_tests_xml)
            require_independent_case(raw_tests_xml, class_name, method, xml_bytes=tests_xml_bytes)
            case_receipt = raw_case_receipt.resolve()
            tests_xml = raw_tests_xml.resolve()
            cases[name] = {
                'className': class_name,
                'method': method,
                'result': 'passed',
                'receipt': str(case_receipt),
                'receiptSha256': hashlib.sha256(case_receipt_bytes).hexdigest(),
                'outsideSha256': hashlib.sha256(outside_bytes).hexdigest(),
                'testsXml': str(tests_xml),
                'testsXmlSha256': hashlib.sha256(tests_xml_bytes).hexdigest(),
                'runDirectory': case_receipt.parent.name,
            }
        boundary_payload = {
            'schema': 'mcpcli-live-boundary/v1',
            'result': 'passed',
            'fullLiveAccepted': False,
            'ownershipId': ownership_id,
            'preparationRunId': prepared['runId'],
            'preparationSha256': preparation_sha256,
            'boundaryRunId': report['runId'],
            'output': str(generation.output.resolve()),
            'runtime': str(runtime.resolve()),
            'cases': cases,
            'runtimeRuns': actual_runs,
        }
        boundary_document = {**boundary_payload, 'contentSha256': canonical_digest(boundary_payload)}
        require_preparation_digest(evidence, preparation_sha256)
        require_prepared_source(prepared['source_sha'])
        report.update(result='boundary-passed', fullLiveAccepted=False)
    except BaseException as error:
        report.update(result='failed', fullLiveAccepted=False, error=live_error_detail(error))
        raise
    finally:
        primary = sys.exception()
        try:
            collect_live_diagnostics(runtime if not diagnostics_attempted else None, generation,
                                     redact=not redaction_attempted, boundary=True)
        except BaseException as error:
            if report_live_diagnostics_failure(report, error, primary):
                raise
        finally:
            publish_final_live_report(
                evidence, report, boundary_document=boundary_document if report['result'] == 'boundary-passed' else None,
                active_failure=sys.exception())


def run_remaining(evidence: Path) -> None:
    prior_report = None
    ci_live_path = live_report_path(evidence)
    try:
        prior_report = json.loads(read_receipt_bytes(ci_live_path))
    except (OSError, ValueError, RecursionError):
        pass
    report = {'result': 'running', 'phase': 'remaining', 'fullLiveAccepted': False, 'runId': uuid.uuid4().hex}
    save_live_report(evidence, report)
    runtime = None
    generation = None
    private_directory = None
    private_identity = None
    try:
        prepared, prepared_runtime, python, environment, ownership_id, preparation_sha256 = load_prepared_context(evidence)
        boundary_document, receipt_sha256, independent_receipts = verify_boundary_receipt(
            evidence, prepared, preparation_sha256, prepared_runtime, ownership_id, prior_report)
        require_fresh_boundary_runtime(prepared_runtime, independent_receipts)
        raw_private = prepared.get('privateDirectory')
        if isinstance(raw_private, str) and raw_private.strip():
            candidate_private = Path(raw_private)
            candidate_identity = candidate_private.lstat()
        else:
            candidate_private = None
            candidate_identity = None
        runtime = prepared_runtime
        private_directory = candidate_private
        private_identity = candidate_identity
        generation = LiveGeneration(evidence, report['runId'])
        report.update(preparationRunId=prepared['runId'], output=str(generation.output),
                      boundaryReceipt={'path': str((evidence / BOUNDARY_RECEIPT_FILE).resolve()), 'sha256': receipt_sha256})
        for name, _, _ in PRE_VECTOR_CASES:
            report[name] = {'result': 'passed', 'receipt': boundary_document['cases'][name]['receipt'],
                            'boundaryRunId': boundary_document['boundaryRunId']}
        report['vectors'] = {'result': 'not-run', 'reason': 'Vector execution has not completed.'}
        independent_errors: list[str] = []
        remaining_vector_budget = (
            RUN_REMAINING_TIMEOUT_SECONDS
            - len(POST_VECTOR_CASES) * INDEPENDENT_CASE_TIMEOUT
            - CLEANUP_HEADROOM_SECONDS
        )
        execute_vectors_and_post_cases(evidence=evidence, generation=generation.staging, output=generation.output,
                                       prepared=prepared, python=python,
                                       runtime=runtime, environment=environment, report=report,
                                       independent_receipts=independent_receipts, independent_errors=independent_errors,
                                       vector_budget=remaining_vector_budget)
    except BaseException as error:
        report.update(result='failed', fullLiveAccepted=False, error=f'{type(error).__name__}: {error}')
        missing = [name for name, _, _ in POST_VECTOR_CASES if not report.get(name)]
        if isinstance(error, Exception) and report.get('vectors', {}).get('result') == 'failed' and missing:
            label = 'smoke' if missing == ['smoke'] else ', '.join(missing)
            combined = RuntimeError(f'{report["vectors"]["error"]}; independent {label} failed: {error}')
            report['error'] = f'RuntimeError: {combined}'
            raise combined from error
        raise
    finally:
        primary = sys.exception()
        try:
            try:
                collect_live_diagnostics(runtime, generation)
                if report['result'] == 'running':
                    require_prepared_provenance(prepared, evidence)
                    verify_boundary_receipt(evidence, prepared, preparation_sha256, runtime, ownership_id, prior_report)
                    require_prepared_source(prepared['source_sha'])
                    report.update(result='passed', fullLiveAccepted=True)
            finally:
                cleanup_private_directory(
                    private_directory, evidence,
                    expected_identity=private_identity,
                    active_failure=sys.exception() or primary,
                )
        except BaseException as error:
            if report_live_diagnostics_failure(report, error, primary):
                raise
        finally:
            publish_final_live_report(evidence, report, active_failure=sys.exception())


def run(evidence: Path) -> None:
    report = {'result': 'running', 'fullLiveAccepted': False, 'runId': uuid.uuid4().hex}
    save_live_report(evidence, report)
    runtime = None
    generation = None
    private_directory = None
    private_identity = None
    try:
        prepared, prepared_runtime, python, environment, _, preparation_sha256 = load_prepared_context(evidence)
        runs_dir = prepared_runtime / 'runs'
        if runs_dir.is_symlink() or runs_dir.exists():
            raise ValueError('CI requires a fresh prepared runtime with no previous runs.')
        raw_private = prepared.get('privateDirectory')
        if isinstance(raw_private, str) and raw_private.strip():
            candidate_private = Path(raw_private)
            candidate_identity = candidate_private.lstat()
        else:
            candidate_private = None
            candidate_identity = None
        runtime = prepared_runtime
        private_directory = candidate_private
        private_identity = candidate_identity
        generation = LiveGeneration(evidence, report['runId'])
        report.update(preparationRunId=prepared['runId'], output=str(generation.output))
        report['vectors'] = {'result': 'not-run', 'reason': 'Pre-vector safety and provenance checks have not passed.'}
        independent_errors: list[str] = []
        independent_receipts: list[Path] = []
        execute_independent_cases(PRE_VECTOR_CASES, evidence=evidence, generation=generation.staging, output=generation.output,
                                  prepared=prepared, python=python,
                                  runtime=runtime, environment=environment, report=report,
                                  independent_receipts=independent_receipts, independent_errors=independent_errors)
        if independent_errors:
            report['vectors'] = {'result': 'not-run', 'reason': 'Independent safety cases failed before vector execution.'}
            raise RuntimeError('; '.join(independent_errors))
        execute_vectors_and_post_cases(evidence=evidence, generation=generation.staging, output=generation.output,
                                       prepared=prepared, python=python,
                                       runtime=runtime, environment=environment, report=report,
                                       independent_receipts=independent_receipts, independent_errors=independent_errors)
    except BaseException as error:
        report.update(result='failed', fullLiveAccepted=False, error=f'{type(error).__name__}: {error}')
        missing = [name for name, _, _ in POST_VECTOR_CASES if not report.get(name)]
        if isinstance(error, Exception) and report.get('vectors', {}).get('result') == 'failed' and missing:
            label = 'smoke' if missing == ['smoke'] else ', '.join(missing)
            combined = RuntimeError(f'{report["vectors"]["error"]}; independent {label} failed: {error}')
            report['error'] = f'RuntimeError: {combined}'
            raise combined from error
        raise
    finally:
        primary = sys.exception()
        try:
            try:
                collect_live_diagnostics(runtime, generation)
                if report['result'] == 'running':
                    require_prepared_provenance(prepared, evidence)
                    require_preparation_digest(evidence, preparation_sha256)
                    require_prepared_source(prepared['source_sha'])
                    report.update(result='passed', fullLiveAccepted=True)
            finally:
                cleanup_private_directory(
                    private_directory, evidence,
                    expected_identity=private_identity,
                    active_failure=sys.exception() or primary,
                )
        except BaseException as error:
            if report_live_diagnostics_failure(report, error, primary):
                raise
        finally:
            publish_final_live_report(evidence, report, active_failure=sys.exception())


def print_live_note(note: str) -> None:
    try:
        print(render_live_diagnostic(lambda: note, '[Diagnostic note unavailable]'), file=sys.stderr)
    except Exception:
        # A note is best-effort, including when standard error is unavailable.
        pass


def main() -> int:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        require_evidence_credentials()
        evidence = evidence_directory(preparing=sys.argv[1:] == ['prepare'])
        if sys.argv[1:] == ['prepare']:
            prepare(evidence)
        elif sys.argv[1:] == ['run']:
            run(evidence)
        elif sys.argv[1:] == ['run-boundary']:
            run_boundary(evidence)
        elif sys.argv[1:] == ['run-remaining']:
            run_remaining(evidence)
        else:
            raise ValueError('Expected prepare, run, run-boundary or run-remaining.')
        return 0
    except Exception as error:
        label = f'Live CI failed: {type(error).__name__}'
        print(render_live_diagnostic(lambda: f'{label}: {error}', f'{label}: [Details unavailable]'), file=sys.stderr)
        for note in getattr(error, '__notes__', ()):
            print_live_note(note)
        return 1
    except SystemExit as error:
        # Python does not display exception notes for a numeric SystemExit.
        if isinstance(error.code, int):
            prefixes = tuple(f'{label}: ' for label in (FINAL_REPORT_FAILURE_NOTE, STAGED_REPORT_CLEANUP_NOTE,
                                                         BOUNDARY_STAGE_CLEANUP_NOTE, BOUNDARY_ROLLBACK_NOTE,
                                                         LIVE_STAGE_CLEANUP_NOTE, LIVE_DIAGNOSTICS_FAILURE_NOTE,
                                                         PRIVATE_SCRATCH_CLEANUP_NOTE))
            for note in getattr(error, '__notes__', ()):
                if note.startswith(prefixes):
                    print_live_note(note)
        raise


if __name__ == '__main__':
    raise SystemExit(main())
