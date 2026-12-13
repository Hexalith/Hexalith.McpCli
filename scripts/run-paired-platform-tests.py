#!/usr/bin/env python3
"""Run the required platform suites and retain actual xUnit XML, including skips."""

import argparse
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from xml.etree import ElementTree
from evidence_redaction import (
    ShortEvidenceCredentialError,
    is_credential_variable,
    require_evidence_credentials,
    sanitized,
    sanitized_values,
    sanitized_xml,
)
from product_packages import check_prepared_with_digest, digest, failure_detail, require_unchanged_preparation, source_sha, write_new

WINDOWS_REQUIRED = [
    'Hexalith.McpCli.Core.Tests.ProfileStoreTests.WindowsProfileFilesHavePrivateAcls',
    'Hexalith.McpCli.Core.Tests.ProfileStoreTests.WindowsRestrictionPreservesInheritedExistingFiles',
    'Hexalith.McpCli.Core.Tests.ProfileStoreTests.WindowsTemporaryFileHasPrivateAclBeforeTokenBytesAreWritten',
    'Hexalith.McpCli.Cli.Tests.ConfigCommandTests.ConcurrentSetProcessesPreserveBothValuesAsync',
    'Hexalith.McpCli.Cli.Tests.ConfigCommandTests.VerbsNeverOpenAdminProfilesAsync',
    'Hexalith.McpCli.Cli.Tests.CliOutputContractTests.MissingExistingFileStagingDirectoryPreventsMutationAsync',
    'Hexalith.McpCli.Cli.Tests.CliOutputContractTests.WindowsInaccessibleExistingOutputPreventsProfileMutationAsync',
]


def inspect_xml(path):
    root = ElementTree.parse(path).getroot()
    tests = root.findall('.//test')
    assemblies = root.findall('.//assembly')
    if (not any(test.get('result') == 'Pass' for test in tests) or root.findall('.//error')
            or any(int(assembly.get('failed', '0')) or int(assembly.get('errors', '0')) for assembly in assemblies)
            or any(test.get('result') not in ('Pass', 'Skip') for test in tests)):
        raise ValueError('Platform suite has no executed tests or contains a failure.')
    return {test.get('name'): test.get('result') for test in tests}


def _stage_redacted_xml(staged_xml: Path, destination: Path, *, environment) -> bool:
    """Read privately staged XML, redact it, and persist only redacted bytes."""
    if staged_xml.is_symlink():
        raise ValueError('Staged platform XML must be a regular file.')
    if not staged_xml.exists():
        return False
    if not staged_xml.is_file():
        raise ValueError('Staged platform XML must be a regular file.')
    raw = staged_xml.read_bytes()
    encoding = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8'
    decoded = raw.decode('utf-16' if encoding == 'utf-16' else 'utf-8-sig')
    redacted = sanitized_xml(decoded, environment=environment)
    try:
        with destination.open('x', encoding=encoding, newline='\n') as handle:
            handle.write(redacted)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return True


def run_tests(prepared_path, output, *, expected_sha256):
    host_env = dict(os.environ)
    require_evidence_credentials(host_env)
    prepared_path = Path(prepared_path)
    prepared, preparation_hash = check_prepared_with_digest(
        prepared_path.parent / 'packages', prepared_path, expected_sha256=expected_sha256)
    if source_sha() != prepared['source_sha']:
        raise ValueError('Platform tests do not use the preparation source SHA.')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    system = platform.system()
    if system not in ('Windows', 'Darwin'):
        raise ValueError('Platform suites require actual Windows or macOS execution.')
    suites = ['Core', 'Cli'] if system == 'Windows' else ['Cli']
    env = {
        key: value
        for key, value in host_env.items()
        if not key.upper().startswith(('EVENTSTORE_', 'MCPCLI_', 'NUGET_')) and not is_credential_variable(key)
    }
    env['MCPCLI_HOME'] = str(output / 'home')

    def redact_text(value: str) -> str:
        return sanitized(value, environment=host_env)

    def redact_bytes(value: bytes) -> bytes:
        return redact_text(value.decode('utf-8', errors='replace')).encode('utf-8')

    def command(name, arguments, required=True):
        argv = [str(item) for item in arguments]
        try:
            result = subprocess.run(argv, env=env, capture_output=True)
        except OSError as error:
            safe_error = redact_text(str(error))
            safe_command = sanitized_values(
                {'argv': argv, 'exit_code': None, 'error': str(error)},
                environment=host_env,
            )
            (output / f'{name}.stdout.txt').write_bytes(b'')
            (output / f'{name}.stderr.txt').write_text(safe_error + '\n', encoding='utf-8', newline='\n')
            write_new(output / f'{name}.command.json', safe_command)
            raise
        safe_stdout = redact_bytes(result.stdout)
        safe_stderr = redact_bytes(result.stderr)
        safe_command = sanitized_values({'argv': argv, 'exit_code': result.returncode}, environment=host_env)
        (output / f'{name}.stdout.txt').write_bytes(safe_stdout)
        (output / f'{name}.stderr.txt').write_bytes(safe_stderr)
        write_new(output / f'{name}.command.json', safe_command)
        if required:
            result.check_returncode()
        return result

    outcomes = {}
    failures = []
    reports = []
    staging_parent = host_env.get('RUNNER_TEMP') or host_env.get('TMPDIR') or None
    with tempfile.TemporaryDirectory(prefix='mcpcli-platform-xml-', dir=staging_parent) as xml_staging:
        staging_dir = Path(xml_staging)
        for suite in suites:
            name = 'Hexalith.McpCli.' + suite + '.Tests'
            staged_xml = staging_dir / (name + '.xml')
            xml = output / (name + '.xml')
            report = {'suite': suite, 'exit_code': None, 'xml_status': 'missing'}
            reports.append(report)
            try:
                result = command(
                    name,
                    ['dotnet', f'tests/{name}/bin/Release/net11.0/{name}.dll', '-xml', str(staged_xml)],
                    required=False,
                )
                report['exit_code'] = result.returncode
                if result.returncode:
                    failures.append(f'{name} exited {result.returncode}')
            except (OSError, subprocess.SubprocessError) as error:
                safe_error = redact_text(str(error))
                report['launch_error'] = safe_error
                failures.append(f'{name} could not complete: {safe_error}')
            try:
                _stage_redacted_xml(staged_xml, xml, environment=host_env)
            finally:
                if staged_xml.is_symlink() or staged_xml.is_file():
                    staged_xml.unlink(missing_ok=True)
            try:
                outcomes.update(inspect_xml(xml))
                report['xml_status'] = 'passed'
            except (OSError, ValueError, ElementTree.ParseError) as error:
                safe_error = redact_text(str(error))
                report['xml_status'] = 'failed'
                report['xml_error'] = safe_error
                failures.append(f'{name} XML: {safe_error}')
    if system == 'Windows':
        missing = [name for name in WINDOWS_REQUIRED if outcomes.get(name) != 'Pass']
        if missing:
            failures.append('Required Windows tests did not pass: ' + ', '.join(missing))
    if not failures:
        try:
            xml_hashes = {path.name: digest(path) for path in sorted(output.glob('*.xml'))}
            require_unchanged_preparation(prepared_path, preparation_hash,
                                          'The immutable preparation receipt changed during platform tests.')
        except ValueError as error:
            failures.append(redact_text(str(error)))
        except OSError:
            failures.append('Platform suite XML could not be hashed.')
    outcomes_document = sanitized_values({
        'schema': 'mcpcli-paired-suite-outcomes/v1',
        'os': system,
        'status': 'failed' if failures else 'passed',
        'source_sha': prepared['source_sha'],
        'version': prepared['version'],
        'packages': prepared['packages'],
        'suites': reports,
        'failures': failures,
    }, environment=host_env)
    write_new(output / 'suite-outcomes.json', outcomes_document)
    if failures:
        raise ValueError(redact_text('Platform suites failed after collecting all required suites: ' + '; '.join(failures)))
    write_new(output / 'tests.json', {'schema': 'mcpcli-paired-platform-tests/v1', 'os': system, 'status': 'passed',
                                     'source_sha': prepared['source_sha'], 'version': prepared['version'],
                                     'packages': prepared['packages'], 'suites': suites,
                                     'xml': xml_hashes})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepared', type=Path, required=True)
    parser.add_argument('--preparation-sha256', required=True, help='Require this exact SHA-256 of the prepared receipt bytes.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        run_tests(args.prepared, args.output, expected_sha256=args.preparation_sha256)
        return 0
    except ShortEvidenceCredentialError as error:
        print(f'Platform validation failed: {error}', file=sys.stderr)
        return 1
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, RecursionError, OverflowError) as error:
        print(f'Platform validation failed: {failure_detail(error)}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
