"""Removal-sensitive unit tests for scripts/verify-central-release.py."""

import argparse
import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_redaction import ShortEvidenceCredentialError, is_credential_variable
import product_packages
from product_packages import ROOT, digest

VERIFIER = importlib.import_module('verify-central-release')
VALIDATE_PACKAGES = importlib.import_module('validate-release-packages')
TOOL_SMOKE = importlib.import_module('smoke-paired-tool')
CONSUMER_SMOKE = importlib.import_module('smoke_bootstrap_consumer')
SHA = 'a' * 40
OTHER_SHA = 'b' * 40
VERSION = '3.0.1'
TIMING_FILE = ROOT / 'docs/release/operator-setup-timing-exception.json'
PROJECT_PACKAGING = {
    f'src/{package}/{package}.csproj': {
        'IsPackable': 'true', 'PackageId': package,
        'HexalithVerifyPublishedPackage': 'true', 'IsTestProject': 'false',
    }
    for package in product_packages.PAIR
}


def make_nupkg(
    path: Path,
    package_id: str,
    version: str,
    commit: str,
    readme: bytes | None,
    extra_payload: bytes = b'final',
    *,
    repo_type: str = 'git',
    repo_url: str = 'https://github.com/Hexalith/Hexalith.McpCli',
    nuspec_extension: str = '.nuspec',
    extra_members: tuple[tuple[str | zipfile.ZipInfo, bytes], ...] = (),
    compression: int = zipfile.ZIP_STORED,
) -> str:
    nuspec = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://schemas.microsoft.com/packaging/2012/06/nuspec.xsd">'
        '<metadata>'
        f'<id>{package_id}</id>'
        f'<version>{version}</version>'
        f'<repository type="{repo_type}" url="{repo_url}" commit="{commit}" />'
        '</metadata></package>'
    ).encode('utf-8')
    with zipfile.ZipFile(path, 'w', compression=compression) as archive:
        archive.writestr(f'{package_id}{nuspec_extension}', nuspec)
        if readme is not None:
            archive.writestr('README.md', readme)
        archive.writestr('content/marker.bin', extra_payload)
        for name, content in extra_members:
            archive.writestr(name, content)
    return digest(path)


def publication_inventory(fx, *, source_sha=SHA):
    return {
        'schema': 'hexalith.package-publication.v1',
        'repository': 'Hexalith/Hexalith.McpCli',
        'sha': source_sha,
        'version': VERSION,
        'artifactRun': 99999,
        'artifactId': 88888,
        'artifactDigest': 'sha256:' + 'd' * 64,
        'packages': [
            {
                'id': pkg_id,
                'archiveSha256': hashlib.sha256(f'signed-{pkg_id}'.encode()).hexdigest(),
                'files': VERIFIER.payload_map_from_nupkg(fx['packages_dir'] / f'{pkg_id}.{VERSION}.nupkg'),
            }
            for pkg_id in sorted(product_packages.PAIR)
        ],
    }


class CentralReleaseVerifierTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if not is_credential_variable(k)}, clear=True)
        )
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = datetime.now(timezone.utc)
        self.ci_completed = self.now - timedelta(minutes=15)
        self.decided_at = self.now - timedelta(minutes=5)

    def build_valid_fixture(self, name: str = 'valid', *, source_sha: str = SHA, readme_bytes: bytes = b'# Hexalith.McpCli\n'):
        base = self.root / name
        packages_dir = base / 'release/packages'
        packages_dir.mkdir(parents=True)
        ci_dir = base / 'ci/packages'
        ci_dir.mkdir(parents=True)
        readme = base / 'README.md'
        readme.write_bytes(readme_bytes)

        final_packages = {}
        ci_packages = {}
        for pkg_id in ('Hexalith.McpCli.Abstractions', 'Hexalith.McpCli'):
            fname = f'{pkg_id}.{VERSION}.nupkg'
            final_packages[fname] = make_nupkg(packages_dir / fname, pkg_id, VERSION, source_sha, readme_bytes, b'final-ci-build')
            ci_fname = f'{pkg_id}.3.0.0.nupkg'
            ci_packages[ci_fname] = make_nupkg(ci_dir / ci_fname, pkg_id, '3.0.0', source_sha, readme_bytes, b'ci-fixture-only')

        manifest_path = base / 'release/release-manifest.json'
        manifest_path.write_text(json.dumps({
            'sha': source_sha,
            'version': VERSION,
            'packages': [
                {'id': 'Hexalith.McpCli', 'path': f'packages/Hexalith.McpCli.{VERSION}.nupkg', 'verifyPublishedPackage': True},
                {'id': 'Hexalith.McpCli.Abstractions', 'path': f'packages/Hexalith.McpCli.Abstractions.{VERSION}.nupkg', 'verifyPublishedPackage': True},
            ],
            'containers': [],
        }), encoding='utf-8')

        ci_prepared = base / 'ci/prepared.json'
        ci_prepared.write_text(json.dumps({
            'schema': 'mcpcli-product-packages/v1',
            'source_sha': source_sha,
            'version': '3.0.0',
            'tool_version': '3.0.0',
            'packages': ci_packages,
        }), encoding='utf-8')

        ci_receipt = base / 'ci-receipt.json'
        ci_receipt.write_text(json.dumps({
            'schema': 'mcpcli-central-ci-receipt/v1',
            'repository': 'Hexalith/Hexalith.McpCli',
            'source_sha': source_sha,
            'ci_run_id': 46068136287,
            'status': 'completed',
            'conclusion': 'success',
            'completed_at_utc': self.ci_completed.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'platforms': {
                'Linux': {'status': 'passed'},
                'Windows': {'status': 'passed'},
                'Darwin': {'status': 'passed'},
            },
            'ci_fixture_packages': ci_packages,
        }), encoding='utf-8')

        validation = base / 'validation.json'
        validation.write_text(json.dumps({
            'phase': 'paired',
            'source_sha': source_sha,
            'version': VERSION,
            'packages': final_packages,
        }), encoding='utf-8')

        smoke = base / 'smoke.json'
        final_prepared = base / 'final-prepared.json'
        final_prepared.write_text(json.dumps({
            'schema': 'mcpcli-paired-preparation/v1',
            'source_sha': source_sha,
            'version': VERSION,
            'tool_version': f'{VERSION}+{source_sha}',
            'packages': final_packages,
        }), encoding='utf-8')
        smoke.write_text(json.dumps({
            'schema': 'mcpcli-paired-smoke/v1',
            'status': 'passed',
            'os': 'Linux',
            'source_sha': source_sha,
            'version': VERSION,
            'packages': final_packages,
            'preparation_sha256': digest(final_prepared),
            'checks': sorted(VERIFIER.REQUIRED_SMOKE_CHECKS),
            'discovery': {
                'modules.json': '1' * 64,
                'mcp-tools.json': '2' * 64,
                'mcp-modules.json': '3' * 64,
            },
        }), encoding='utf-8')

        consumer = base / 'consumer.json'
        consumer_log = base / 'build.log'
        consumer_log.write_bytes(b'MissingDescriptionQuery.cs(2,1): warning MCPCLI001: blank\r\n')
        consumer_command = base / 'consumer-check.command.json'
        consumer_command.write_text('{"exitCode":0}\n', encoding='utf-8')
        consumer.write_text(json.dumps({
            'schema': 'mcpcli-central-consumer/v1',
            'status': 'passed',
            'source_sha': source_sha,
            'version': VERSION,
            'packages': final_packages,
            'exit_code': 0,
            'warning_code': 'MCPCLI001',
            'compiler_sha256': digest(consumer_log),
            'command_sha256': digest(consumer_command),
        }), encoding='utf-8')

        acceptance = base / 'acceptance.json'
        acceptance.write_text(json.dumps({
            'schema': 'mcpcli-central-release-acceptance/v1',
            'decision': 'approved',
            'version': VERSION,
            'source_sha': source_sha,
            'final_packages': final_packages,
            'ci_receipt_sha256': digest(ci_receipt),
            'approved_by': 'jpiquot',
            'decided_at_utc': self.decided_at.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'readme_sha256': digest(readme),
            'timing_exception': {
                'status': 'accepted-existing-exception',
                'reference': 'docs/release/operator-setup-timing-exception.json',
                'sha256': digest(TIMING_FILE),
                'elapsed_seconds': 685,
                'first_time_operator': False,
                'unassisted_success': False,
            },
        }), encoding='utf-8')

        return {
            'base': base,
            'packages_dir': packages_dir,
            'manifest': manifest_path,
            'ci_prepared': ci_prepared,
            'ci_receipt': ci_receipt,
            'validation': validation,
            'smoke': smoke,
            'final_prepared': final_prepared,
            'consumer': consumer,
            'consumer_log': consumer_log,
            'consumer_command': consumer_command,
            'acceptance': acceptance,
            'readme': readme,
            'final_packages': final_packages,
            'ci_packages': ci_packages,
        }

    def _prepare_fake_repo(self, base: Path, readme_bytes: bytes = b'# Hexalith.McpCli\n') -> Path:
        repo = base / 'repo'
        repo.mkdir(parents=True, exist_ok=True)
        (repo / 'README.md').write_bytes(readme_bytes)
        for rel in VERIFIER.BUILD_PREREQUISITE_PATHS:
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('{}', encoding='utf-8')
        return repo

    def run_git(self, repo: Path, *args: str) -> str:
        return subprocess.run(
            ['git', *args], cwd=repo, capture_output=True, text=True, check=True,
        ).stdout.strip()

    def init_git(self, repo: Path) -> None:
        repo.mkdir(parents=True, exist_ok=True)
        self.run_git(repo, 'init', '-q')
        self.run_git(repo, 'config', 'core.autocrlf', 'false')
        self.run_git(repo, 'config', 'user.name', 'Release Test')
        self.run_git(repo, 'config', 'user.email', 'release@example.test')
        self.run_git(repo, 'config', 'commit.gpgsign', 'false')

    def pin_builds_fixture(self, repo: Path) -> Path:
        checkout = repo / VERIFIER.BUILDS_PATH
        self.init_git(checkout)
        props = checkout / 'Build.props'
        props.write_text('<Project />\n', encoding='utf-8')
        self.run_git(checkout, 'add', props.name)
        self.run_git(checkout, 'commit', '-qm', 'test: capture fixture build properties')
        pin = self.run_git(checkout, 'rev-parse', 'HEAD')
        self.run_git(repo, 'update-index', '--add', '--cacheinfo', f'160000,{pin},{VERIFIER.BUILDS_PATH.as_posix()}')
        return props

    def run_verify(self, fx, output: Path, **overrides):
        kwargs = dict(
            packages_dir=fx['packages_dir'],
            version=VERSION,
            source_sha=SHA,
            validation_path=fx['validation'],
            smoke_path=fx['smoke'],
            consumer_path=fx['consumer'],
            ci_receipt_path=fx['ci_receipt'],
            acceptance_path=fx['acceptance'],
            output=output,
            release_manifest_path=fx['manifest'],
            ci_prepared_path=fx['ci_prepared'],
            readme_path=fx['readme'],
            now=self.now,
        )
        kwargs.update(overrides)
        return VERIFIER.verify_candidate(**kwargs)

    def candidate_command(self, fx, output: Path, *, source_sha=SHA):
        return [
            'verify-candidate',
            '--packages-dir', str(fx['packages_dir']),
            '--version', VERSION,
            '--source-sha', source_sha,
            '--validation', str(fx['validation']),
            '--smoke', str(fx['smoke']),
            '--consumer', str(fx['consumer']),
            '--ci-receipt', str(fx['ci_receipt']),
            '--acceptance', str(fx['acceptance']),
            '--release-manifest', str(fx['manifest']),
            '--ci-prepared', str(fx['ci_prepared']),
            '--output', str(output),
        ]

    def test_valid_rehearsal_emits_separate_ci_fixture_and_final_hashes(self):
        fx = self.build_valid_fixture()
        output = fx['base'] / 'verified.json'
        receipt = self.run_verify(fx, output)
        self.assertEqual(receipt['schema'], 'mcpcli-central-release-verification/v1')
        self.assertEqual(receipt['status'], 'passed')
        self.assertTrue(receipt['non_publishing'])
        self.assertEqual(receipt['final_packages'], fx['final_packages'])
        self.assertEqual(receipt['ci_fixture_packages'], fx['ci_packages'])
        self.assertEqual(receipt['signed_public_packages'], {})
        self.assertNotEqual(set(receipt['final_packages'].values()), set(receipt['ci_fixture_packages'].values()))
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.run_verify(fx, output)

    def test_changed_package_digest_is_rejected_with_package_and_digest(self):
        fx = self.build_valid_fixture('tamper-archive')
        pkg_name = f'Hexalith.McpCli.{VERSION}.nupkg'
        original_digest = fx['final_packages'][pkg_name]
        target = fx['packages_dir'] / pkg_name
        tampered_digest = make_nupkg(target, 'Hexalith.McpCli', VERSION, SHA, fx['readme'].read_bytes(), b'tampered-bytes')
        self.assertNotEqual(tampered_digest, original_digest)
        output = fx['base'] / 'verified.json'
        with self.assertRaisesRegex(
            ValueError,
            rf'{re.escape(pkg_name)}: expected {tampered_digest}, found {original_digest!r}',
        ):
            self.run_verify(fx, output)
        self.assertFalse(output.exists())

    def test_acceptance_digest_mismatch_is_rejected_with_package_and_digest(self):
        fx = self.build_valid_fixture('tamper-acceptance-digest')
        acc = json.loads(fx['acceptance'].read_text())
        acc['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg'] = 'f' * 64
        fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        output = fx['base'] / 'verified.json'
        with self.assertRaisesRegex(ValueError, rf'Hexalith\.McpCli\.{VERSION}\.nupkg.*{"f" * 64}'):
            self.run_verify(fx, output)
        self.assertFalse(output.exists())

    def test_wrong_source_sha_refused_in_nuspec_manifest_ci_receipt_and_acceptance(self):
        fx = self.build_valid_fixture('wrong-nuspec')
        make_nupkg(fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg', 'Hexalith.McpCli', VERSION, OTHER_SHA, fx['readme'].read_bytes())
        with self.assertRaisesRegex(ValueError, 'Source SHA mismatch'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('wrong-manifest')
        m = json.loads(fx['manifest'].read_text())
        m['sha'] = OTHER_SHA
        fx['manifest'].write_text(json.dumps(m), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Source SHA mismatch'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('wrong-ci-receipt')
        ci = json.loads(fx['ci_receipt'].read_text())
        ci['source_sha'] = OTHER_SHA
        fx['ci_receipt'].write_text(json.dumps(ci), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Source SHA mismatch'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('wrong-acceptance-sha')
        acc = json.loads(fx['acceptance'].read_text())
        acc['source_sha'] = OTHER_SHA
        fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Source SHA mismatch'):
            self.run_verify(fx, fx['base'] / 'out.json')

    def test_nuspec_repository_metadata_and_separate_manifest_directory(self):
        fx = self.build_valid_fixture('bad-repo-type')
        make_nupkg(
            fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg',
            'Hexalith.McpCli', VERSION, SHA, fx['readme'].read_bytes(),
            repo_type='svn',
        )
        with self.assertRaisesRegex(ValueError, 'repository metadata'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('bad-repo-url')
        make_nupkg(
            fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg',
            'Hexalith.McpCli', VERSION, SHA, fx['readme'].read_bytes(),
            repo_url='https://github.com/Other/Repo',
        )
        with self.assertRaisesRegex(ValueError, 'repository metadata'):
            self.run_verify(fx, fx['base'] / 'out.json')

        # Accepts trailing .git suffix on repository URL.
        fx_git = self.build_valid_fixture('git-suffix-url')
        pkg_name = f'Hexalith.McpCli.{VERSION}.nupkg'
        new_digest = make_nupkg(
            fx_git['packages_dir'] / pkg_name,
            'Hexalith.McpCli', VERSION, SHA, fx_git['readme'].read_bytes(),
            b'final-ci-build',
            repo_url='https://github.com/Hexalith/Hexalith.McpCli.git',
        )
        for key in ('validation', 'smoke', 'consumer'):
            doc = json.loads(fx_git[key].read_text())
            doc['packages'][pkg_name] = new_digest
            fx_git[key].write_text(json.dumps(doc), encoding='utf-8')
        acc = json.loads(fx_git['acceptance'].read_text())
        acc['final_packages'][pkg_name] = new_digest
        fx_git['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        self.run_verify(fx_git, fx_git['base'] / 'ok.json')

        # Extra file inside release-manifest.json's packages/ dir when --packages-dir is separate.
        fx_sep = self.build_valid_fixture('separate-manifest-dir')
        separate_pkgs = fx_sep['base'] / 'copied-packages'
        shutil.copytree(fx_sep['packages_dir'], separate_pkgs)
        (fx_sep['packages_dir'] / 'extra.nupkg').write_bytes(b'stray')
        with self.assertRaisesRegex(ValueError, 'manifest pair and no other files'):
            self.run_verify(fx_sep, fx_sep['base'] / 'out.json', packages_dir=separate_pkgs)

    def test_candidate_refuses_invalid_nuspec_and_zip_members(self):
        package_id = 'Hexalith.McpCli'
        link = zipfile.ZipInfo('content/link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for label, nuspec_id, nuspec_version, extra_members, message in (
            ('wrong-id', 'Hexalith.Other', VERSION, (), r'\.nuspec id mismatch'),
            ('wrong-version', package_id, '9.9.9', (), r'\.nuspec version mismatch'),
            ('two-nuspecs', package_id, VERSION, (('other.NuSpEc', b''),), r'exactly one root \.nuspec'),
            ('unsafe-member', package_id, VERSION, (('../outside', b''),), 'unsafe or duplicate member'),
            ('duplicate-member', package_id, VERSION, (('content/MARKER.bin', b''),), 'unsafe or duplicate member'),
            ('symlink-member', package_id, VERSION, ((link, b'target'),), 'non-regular or encrypted member'),
        ):
            with self.subTest(label=label):
                fx = self.build_valid_fixture(label)
                archive = fx['packages_dir'] / f'{package_id}.{VERSION}.nupkg'
                package_sha = make_nupkg(
                    archive, nuspec_id, nuspec_version, SHA, fx['readme'].read_bytes(), extra_members=extra_members,
                )
                # Rebind the receipts to the malformed archive so a digest refusal cannot hide a removed guard.
                for receipt_type in ('validation', 'smoke', 'consumer', 'acceptance'):
                    doc = json.loads(fx[receipt_type].read_text(encoding='utf-8'))
                    field = 'final_packages' if receipt_type == 'acceptance' else 'packages'
                    doc[field][archive.name] = package_sha
                    fx[receipt_type].write_text(json.dumps(doc), encoding='utf-8')
                output = fx['base'] / 'verified.json'
                with self.assertRaisesRegex(ValueError, message):
                    self.run_verify(fx, output)
                self.assertFalse(output.exists())

    def test_inspect_final_archives_accepts_mixed_case_nuspec_extension(self):
        fx = self.build_valid_fixture('mixed-case-nuspec')
        package_id = 'Hexalith.McpCli'
        archive = fx['packages_dir'] / f'{package_id}.{VERSION}.nupkg'
        package_sha = make_nupkg(
            archive, package_id, VERSION, SHA, fx['readme'].read_bytes(), nuspec_extension='.NuSpEc',
        )
        actual, _ = VERIFIER.inspect_final_archives(
            fx['packages_dir'], VERSION, SHA, readme_path=fx['readme'], release_manifest_path=fx['manifest'],
        )
        self.assertEqual(actual, {**fx['final_packages'], archive.name: package_sha})

    def test_archive_payload_rejects_oversized_and_corrupt_zip_members(self):
        package_id = 'Hexalith.McpCli'
        archive = self.root / 'archive.nupkg'
        make_nupkg(
            archive, package_id, VERSION, SHA, None, b'a' * 768,
            extra_members=(('content/second.bin', b'b' * 768),), compression=zipfile.ZIP_DEFLATED,
        )
        with patch.object(VERIFIER, 'MAX_ARCHIVE_BYTES', archive.stat().st_size - 1):
            with self.assertRaisesRegex(ValueError, 'Package archive exceeds size limit'):
                VERIFIER.payload_map_from_nupkg(archive)

        self.assertLess(archive.stat().st_size, 1024)
        with patch.object(VERIFIER, 'MAX_ARCHIVE_BYTES', 1024):
            with self.assertRaisesRegex(ValueError, 'payload exceeds size limit'):
                VERIFIER.payload_map_from_nupkg(archive)

        with zipfile.ZipFile(archive) as package:
            member = package.getinfo('content/marker.bin')
        raw = bytearray(archive.read_bytes())
        name_size, extra_size = struct.unpack_from('<HH', raw, member.header_offset + 26)
        data_offset = member.header_offset + 30 + name_size + extra_size
        raw[data_offset] = 0x07  # A DEFLATE block with a reserved block type.
        archive.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, r'Invalid package archive archive\.nupkg: .*invalid block type'):
            VERIFIER.payload_map_from_nupkg(archive)
        with patch.object(zipfile.ZipFile, 'open', side_effect=EOFError('truncated member')):
            with self.assertRaisesRegex(ValueError, r'Invalid package archive archive\.nupkg: truncated member'):
                VERIFIER.payload_map_from_nupkg(archive)

    def test_final_archive_size_limit_precedes_digest_and_keeps_other_callers(self):
        fx = self.build_valid_fixture('archive-cap-before-digest')
        with patch.object(VERIFIER, 'MAX_ARCHIVE_BYTES', 1), patch.object(product_packages, 'digest') as hasher:
            with self.assertRaisesRegex(ValueError, 'Package archive exceeds size limit'):
                VERIFIER.inspect_final_archives(fx['packages_dir'], VERSION, SHA)
            hasher.assert_not_called()
        self.assertEqual(product_packages.packages(fx['packages_dir'], VERSION), fx['final_packages'])

    def test_archive_and_member_digests_use_bounded_reads(self):
        fx = self.build_valid_fixture('streaming-archive')
        filename = f'Hexalith.McpCli.{VERSION}.nupkg'
        archive = fx['packages_dir'] / filename
        chunk_sizes: list[object] = []
        original_digest_stream = product_packages.digest_stream

        def recording_digest_stream(stream):
            class BoundedStream:
                def read(self, size=-1):
                    chunk_sizes.append(size)
                    return stream.read(size)

            return original_digest_stream(BoundedStream())

        with patch.object(Path, 'read_bytes', side_effect=AssertionError('Archive read in full')), patch.object(
            zipfile.ZipFile, 'read', side_effect=AssertionError('Member read in full'),
        ), patch.object(product_packages, 'digest_stream', side_effect=recording_digest_stream), patch.object(
            VERIFIER, 'digest_stream', side_effect=recording_digest_stream,
        ):
            self.assertEqual(digest(archive), fx['final_packages'][filename])
            payload = VERIFIER.payload_map_from_nupkg(archive)
        self.assertTrue(chunk_sizes)
        self.assertTrue(all(type(size) is int and 0 < size <= 1024 * 1024 for size in chunk_sizes), chunk_sizes)
        self.assertEqual(payload['content/marker.bin'], hashlib.sha256(b'final-ci-build').hexdigest())

    def test_archive_rejects_nul_name_and_file_ancestor_collisions_in_both_orders(self):
        archive_path = self.root / 'unsafe-members.nupkg'
        with zipfile.ZipFile(archive_path, 'w') as archive:
            archive.writestr('content/marker.bin', b'payload')
        raw = archive_path.read_bytes()
        self.assertEqual(raw.count(b'content/marker.bin'), 2)
        archive_path.write_bytes(raw.replace(b'content/marker.bin', b'content/marker\x00bin'))
        with self.assertRaisesRegex(ValueError, r'unsafe or duplicate member .*\\x00'):
            VERIFIER.payload_map_from_nupkg(archive_path)

        archive_path.write_bytes(raw.replace(b'content/marker.bin', b'content\\marker.bin'))
        with self.assertRaisesRegex(ValueError, r'unsafe or duplicate member'):
            VERIFIER.payload_map_from_nupkg(archive_path)

        # OS-independent simulation of Windows zipfile rewriting backslash to slash in filename while preserving orig_filename.
        archive_path.write_bytes(raw)
        orig_infolist = zipfile.ZipFile.infolist

        def windows_sanitized_infolist(zf):
            infos = orig_infolist(zf)
            for info in infos:
                if info.filename == 'content/marker.bin':
                    info.orig_filename = 'content\\marker.bin'
            return infos

        with patch.object(zipfile.ZipFile, 'infolist', autospec=True, side_effect=windows_sanitized_infolist):
            with self.assertRaisesRegex(ValueError, r'unsafe or duplicate member'):
                VERIFIER.payload_map_from_nupkg(archive_path)

        for paths in (('content/file', 'content/File/child'), ('content/File/child', 'content/file')):
            with self.subTest(paths=paths):
                with zipfile.ZipFile(archive_path, 'w') as archive:
                    for name in paths:
                        archive.writestr(name, b'payload')
                with self.assertRaisesRegex(ValueError, 'file/ancestor collision'):
                    VERIFIER.payload_map_from_nupkg(archive_path)

    def test_release_manifest_refuses_single_field_mismatches(self):
        fx = self.build_valid_fixture('manifest-fields')
        original = json.loads(fx['manifest'].read_text(encoding='utf-8'))
        package, other = original['packages']
        for field, value, message in (
            ('version', '9.9.9', 'Version mismatch in release-manifest'),
            ('containers', [{'id': 'unexpected'}], 'empty containers list'),
            ('packages', [{**package, 'path': f'./{package["path"]}'}, other], 'path mismatch'),
            ('unexpected', True, 'must declare exactly sha, version, packages and containers'),
            ('packages', [{**package, 'unexpected': True}, other], 'package entry .* has unexpected fields'),
        ):
            with self.subTest(field=field):
                fx['manifest'].write_text(json.dumps({**original, field: value}), encoding='utf-8')
                output = fx['base'] / 'verified.json'
                with self.assertRaisesRegex(ValueError, message):
                    self.run_verify(fx, output)
                self.assertFalse(output.exists())

    def test_fixture_hash_substituted_for_final_is_rejected(self):
        fx = self.build_valid_fixture('fixture-in-acceptance')
        acc = json.loads(fx['acceptance'].read_text())
        ci_hash = fx['ci_packages']['Hexalith.McpCli.3.0.0.nupkg']
        acc['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg'] = ci_hash
        fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        output = fx['base'] / 'out.json'
        with self.assertRaisesRegex(ValueError, 'Fixture hash rejected'):
            self.run_verify(fx, output)
        self.assertFalse(output.exists())

        fx2 = self.build_valid_fixture('fixture-bytes-as-final')
        pkg_name = f'Hexalith.McpCli.{VERSION}.nupkg'
        ci_prep = json.loads(fx2['ci_prepared'].read_text())
        ci_prep['packages']['Hexalith.McpCli.3.0.0.nupkg'] = fx2['final_packages'][pkg_name]
        fx2['ci_prepared'].write_text(json.dumps(ci_prep), encoding='utf-8')
        ci_rec = json.loads(fx2['ci_receipt'].read_text())
        ci_rec['ci_fixture_packages'] = ci_prep['packages']
        fx2['ci_receipt'].write_text(json.dumps(ci_rec), encoding='utf-8')
        acc2 = json.loads(fx2['acceptance'].read_text())
        acc2['ci_receipt_sha256'] = digest(fx2['ci_receipt'])
        fx2['acceptance'].write_text(json.dumps(acc2), encoding='utf-8')
        output = fx2['base'] / 'out.json'
        with self.assertRaisesRegex(ValueError, 'final archive hash .* matches CI fixture'):
            self.run_verify(fx2, output)
        self.assertFalse(output.exists())

    def test_invalid_or_missing_acceptance_and_bypass_attempts_are_rejected(self):
        fx = self.build_valid_fixture('missing-acc')
        fx['acceptance'].unlink()
        with self.assertRaisesRegex(ValueError, 'central acceptance'):
            self.run_verify(fx, fx['base'] / 'out.json')

        for actor in ('github-actions[bot]', 'dependabot[bot]', 'github-actions', 'renovate', 'release-bot', 'release_bot', 'copilot', 'copilot-swe'):
            fx = self.build_valid_fixture('bot-' + actor.replace('[', '').replace(']', ''))
            acc = json.loads(fx['acceptance'].read_text())
            acc['approved_by'] = actor
            fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
            with self.subTest(actor=actor), self.assertRaisesRegex(ValueError, 'bot actor'):
                self.run_verify(fx, fx['base'] / 'out.json')

        for actor in ('bad_user', '-leading', 'trailing-', 'double--hyphen', 'bad/user', 'a' * 40):
            fx = self.build_valid_fixture('login-' + str(abs(hash(actor))))
            acc = json.loads(fx['acceptance'].read_text())
            acc['approved_by'] = actor
            fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
            with self.subTest(actor=actor), self.assertRaisesRegex(ValueError, 'valid GitHub login'):
                self.run_verify(fx, fx['base'] / 'out.json')

        bad_times = [
            ('no-tz', '2026-11-28T11:55:00', 'timezone offset'),
            ('non-utc', self.decided_at.astimezone(timezone(timedelta(hours=1))).isoformat(), 'UTC timezone offset'),
            ('before-ci', (self.ci_completed - timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'precede 3-OS CI'),
            ('future', (self.now + timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'in the future'),
        ]
        for label, value, pattern in bad_times:
            fx = self.build_valid_fixture('ts-' + label)
            acc = json.loads(fx['acceptance'].read_text())
            acc['decided_at_utc'] = value
            fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                self.run_verify(fx, fx['base'] / 'out.json')

        for label, patch_fn in [
            ('legacy-schema', lambda d: d.update(schema='mcpcli-paired-automated-acceptance/v1', authorization='user-requested-human-validation-bypass')),
            ('bypass-auth', lambda d: d.update(authorization='user-requested-human-validation-bypass')),
            ('bypass-key', lambda d: d.update(bypass='true')),
            ('bypass-value', lambda d: d.update(approved_by='user-requested-human-validation-bypass')),
        ]:
            fx = self.build_valid_fixture('bypass-' + label)
            acc = json.loads(fx['acceptance'].read_text())
            patch_fn(acc)
            fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, 'bypass.*forbidden'):
                self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('bundle-only')
        acc = json.loads(fx['acceptance'].read_text())
        del acc['final_packages']
        acc['artifact_digest'] = 'sha256:' + 'c' * 64
        fx['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'missing required fields'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('dup-keys')
        raw = fx['acceptance'].read_text()
        fx['acceptance'].write_text('{"decision":"rejected",' + raw[1:], encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'duplicate JSON key'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('no-verify-flag')
        m = json.loads(fx['manifest'].read_text())
        m['packages'][0]['verifyPublishedPackage'] = False
        fx['manifest'].write_text(json.dumps(m), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'verifyPublishedPackage=true'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('missing-os')
        ci = json.loads(fx['ci_receipt'].read_text())
        del ci['platforms']['Darwin']
        fx['ci_receipt'].write_text(json.dumps(ci), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'exact platforms'):
            self.run_verify(fx, fx['base'] / 'out.json')

        fx = self.build_valid_fixture('missing-smoke-check')
        sm = json.loads(fx['smoke'].read_text())
        sm['checks'].remove('errors')
        fx['smoke'].write_text(json.dumps(sm), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'smoke receipt checks'):
            self.run_verify(fx, fx['base'] / 'out.json')

    def test_acceptance_refuses_single_field_mismatches(self):
        fx = self.build_valid_fixture('acceptance-fields')
        original = json.loads(fx['acceptance'].read_text(encoding='utf-8'))
        for field, value, message in (
            ('decision', 'rejected', "decision must be 'approved'"),
            ('schema', 'mcpcli-central-release-acceptance/v2', 'invalid schema'),
            ('unexpected', True, 'unexpected fields'),
            ('ci_receipt_sha256', 'c' * 64, 'does not bind the exact 3-OS CI receipt'),
            ('release_run_id', True, 'release_run_id must be a positive integer'),
            ('release_run_id', 0, 'release_run_id must be a positive integer'),
            ('artifact_digest', 'sha256:deadbeef', 'artifact_digest must match'),
        ):
            with self.subTest(field=field, value=value):
                fx['acceptance'].write_text(json.dumps({**original, field: value}), encoding='utf-8')
                output = fx['base'] / 'verified.json'
                with self.assertRaisesRegex(ValueError, message):
                    self.run_verify(fx, output)
                self.assertFalse(output.exists())

    def test_acceptance_facing_refusals_pin_exact_guard_messages(self):
        fx = self.build_valid_fixture('acceptance-facing-guards')
        original_acc = json.loads(fx['acceptance'].read_text(encoding='utf-8'))
        valid_ts = original_acc['decided_at_utc']
        cand_out = fx['base'] / 'candidate.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING):
            self.run_verify(fx, cand_out, check_projects=True)
        cand_orig = json.loads(cand_out.read_text(encoding='utf-8'))
        pub_path = fx['base'] / 'publication.json'
        pub_path.write_text(json.dumps(publication_inventory(fx)), encoding='utf-8')

        for bad_ts in (123, '', f' {valid_ts} '):
            with self.subTest(decided_at_utc=bad_ts):
                fx['acceptance'].write_text(json.dumps({**original_acc, 'decided_at_utc': bad_ts}), encoding='utf-8')
                out = fx['base'] / 'bad-ts.json'
                with self.assertRaisesRegex(
                    ValueError,
                    r'central acceptance decided_at_utc: must be an ISO-8601 UTC timestamp string\.',
                ):
                    self.run_verify(fx, out)
                self.assertFalse(out.exists())
        fx['acceptance'].write_text(json.dumps(original_acc), encoding='utf-8')

        for bad_sha in ('A' * 40, 'abc', 123):
            with self.subTest(verify_candidate_sha=bad_sha):
                out = fx['base'] / 'bad-cand-sha.json'
                with self.assertRaisesRegex(ValueError, r'source_sha: must be a 40-character lowercase hex SHA\.'):
                    self.run_verify(fx, out, source_sha=bad_sha)
                self.assertFalse(out.exists())
            with self.subTest(verify_published_sha=bad_sha):
                out = fx['base'] / 'bad-pub-sha.json'
                with self.assertRaisesRegex(ValueError, r'source_sha: must be a 40-character lowercase hex SHA\.'):
                    VERIFIER.verify_published(
                        publication_path=pub_path, packages_dir=fx['packages_dir'],
                        source_sha=bad_sha, version=VERSION, output=out, candidate_receipt_path=cand_out,
                    )
                self.assertFalse(out.exists())

        for bad_actor in ('', ' jpiquot ', 'jpi\x07quot', 'jpi quot', 123):
            with self.subTest(approved_by=bad_actor):
                fx['acceptance'].write_text(json.dumps({**original_acc, 'approved_by': bad_actor}), encoding='utf-8')
                out = fx['base'] / 'bad-actor.json'
                with self.assertRaisesRegex(
                    ValueError,
                    r'Central acceptance approved_by must be a non-empty human actor identifier\.',
                ):
                    self.run_verify(fx, out)
                self.assertFalse(out.exists())
        fx['acceptance'].write_text(json.dumps(original_acc), encoding='utf-8')

        for bad_timing in (None, [], 'accepted-existing-exception', 42):
            with self.subTest(candidate_timing=bad_timing):
                fx['acceptance'].write_text(
                    json.dumps({**original_acc, 'timing_exception': bad_timing}), encoding='utf-8',
                )
                out = fx['base'] / 'bad-timing.json'
                with self.assertRaisesRegex(ValueError, r'Central acceptance timing_exception must be a JSON object\.'):
                    self.run_verify(fx, out)
                self.assertFalse(out.exists())
            with self.subTest(published_timing=bad_timing):
                bad_cand = fx['base'] / 'bad-cand-timing.json'
                bad_cand.write_text(json.dumps({**cand_orig, 'timing_exception': bad_timing}), encoding='utf-8')
                out = fx['base'] / 'bad-pub-timing.json'
                with self.assertRaisesRegex(
                    ValueError,
                    r'Candidate verification receipt timing_exception must be a JSON object\.',
                ):
                    VERIFIER.verify_published(
                        publication_path=pub_path, packages_dir=fx['packages_dir'],
                        source_sha=SHA, version=VERSION, output=out, candidate_receipt_path=bad_cand,
                    )
                self.assertFalse(out.exists())

    def test_validate_timing_exception_covers_accepted_and_fresh_measurement_branches(self):
        repo = self.root / 'timing-repo'
        (repo / 'docs/release').mkdir(parents=True)
        tracked = repo / 'docs/release/operator-setup-timing-exception.json'
        tracked.write_bytes(TIMING_FILE.read_bytes())

        valid_accepted = {
            'status': 'accepted-existing-exception',
            'reference': 'docs/release/operator-setup-timing-exception.json',
            'sha256': digest(tracked),
            'elapsed_seconds': 685,
            'first_time_operator': False,
            'unassisted_success': False,
        }
        self.assertEqual(VERIFIER.validate_timing_exception(valid_accepted, root=repo), valid_accepted)

        for label, bad, pattern in (
            ('float-elapsed', {**valid_accepted, 'elapsed_seconds': 685.0}, '685-second assisted record'),
            ('int-zero-first', {**valid_accepted, 'first_time_operator': 0}, '685-second assisted record'),
            ('int-zero-unassisted', {**valid_accepted, 'unassisted_success': 0}, '685-second assisted record'),
            ('extra-key', {**valid_accepted, 'extra': True}, 'exact keys'),
            ('wrong-hash', {**valid_accepted, 'sha256': '0' * 64}, 'sha256 does not match the referenced file'),
            ('wrong-reference', {**valid_accepted, 'reference': 'docs/release/other.json'}, '685-second assisted record'),
            ('bmad-ref', {**valid_accepted, 'reference': '_bmad-output/implementation-artifacts/evidence/story-4-17/timing-attempts.json'}, 'must not reference _bmad-output/'),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.validate_timing_exception(bad, root=repo)

        for field, value in (
            ('elapsedSeconds', 685.0), ('firstTimeOperator', True),
            ('unassistedSuccess', True), ('assistance', []),
        ):
            with self.subTest(tracked_field=field):
                tampered_doc = json.loads(TIMING_FILE.read_text(encoding='utf-8'))
                tampered_doc['attempts'][0][field] = value
                tracked.write_text(json.dumps(tampered_doc), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'accepted 685 s'):
                    VERIFIER.validate_timing_exception({**valid_accepted, 'sha256': digest(tracked)}, root=repo)

        # Valid superseded-by-fresh-measurement (flat and attempts formats).
        fresh_flat = repo / 'docs/release/fresh-flat.json'
        fresh_flat.write_text(json.dumps({
            'elapsed_seconds': 420, 'first_time_operator': True, 'unassisted_success': True,
        }), encoding='utf-8')
        fresh_timing = {
            'status': 'superseded-by-fresh-measurement',
            'reference': 'docs/release/fresh-flat.json',
            'sha256': digest(fresh_flat),
            'elapsed_seconds': 420,
            'first_time_operator': True,
            'unassisted_success': True,
        }
        self.assertEqual(VERIFIER.validate_timing_exception(fresh_timing, root=repo), fresh_timing)

        with self.assertRaisesRegex(ValueError, 'sha256 does not match the referenced file'):
            VERIFIER.validate_timing_exception({**fresh_timing, 'sha256': '0' * 64}, root=repo)

        fresh_record = json.loads(fresh_flat.read_text(encoding='utf-8'))
        for field, value in (('first_time_operator', False), ('unassisted_success', False)):
            with self.subTest(claim_field=field), self.assertRaisesRegex(ValueError, 'first-time unassisted run'):
                VERIFIER.validate_timing_exception({**fresh_timing, field: value}, root=repo)
            fresh_flat.write_text(json.dumps({**fresh_record, field: value}), encoding='utf-8')
            with self.subTest(record_field=field), self.assertRaisesRegex(ValueError, 'do not match'):
                VERIFIER.validate_timing_exception({**fresh_timing, 'sha256': digest(fresh_flat)}, root=repo)
            fresh_flat.write_text(json.dumps(fresh_record), encoding='utf-8')

        fresh_flat.write_text(json.dumps({**fresh_record, 'elapsed_seconds': 900}), encoding='utf-8')
        fresh_boundary = {**fresh_timing, 'elapsed_seconds': 900, 'sha256': digest(fresh_flat)}
        self.assertEqual(VERIFIER.validate_timing_exception(fresh_boundary, root=repo), fresh_boundary)

        fresh_flat.write_text(json.dumps({**fresh_record, 'elapsed_seconds': 901}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'within 900 seconds'):
            VERIFIER.validate_timing_exception({
                **fresh_timing, 'elapsed_seconds': 901, 'sha256': digest(fresh_flat),
            }, root=repo)
        fresh_flat.write_text(json.dumps(fresh_record), encoding='utf-8')

        fresh_attempts = repo / 'docs/release/fresh-attempts.json'
        fresh_attempts.write_text(json.dumps({
            'attempts': [{'elapsedSeconds': 510, 'firstTimeOperator': True, 'unassistedSuccess': True}],
        }), encoding='utf-8')
        fresh_attempts_timing = {
            'status': 'superseded-by-fresh-measurement',
            'reference': 'docs/release/fresh-attempts.json',
            'sha256': digest(fresh_attempts),
            'elapsed_seconds': 510,
            'first_time_operator': True,
            'unassisted_success': True,
        }
        self.assertEqual(VERIFIER.validate_timing_exception(fresh_attempts_timing, root=repo), fresh_attempts_timing)

        # Reject mixing root timing keys with attempts, and reject non-empty root assistance with attempts.
        for label, payload, pattern in (
            (
                'mixed-root-elapsed-and-attempts',
                {
                    'elapsed_seconds': 420, 'first_time_operator': True, 'unassisted_success': True,
                    'attempts': [{'elapsedSeconds': 999, 'firstTimeOperator': False, 'unassistedSuccess': False,
                                  'assistance': ['Observer intervened.']}],
                },
                'must not mix root timing fields with attempts',
            ),
            (
                'mixed-root-flag-and-attempts',
                {
                    'firstTimeOperator': True,
                    'attempts': [{'elapsedSeconds': 510, 'firstTimeOperator': True, 'unassistedSuccess': True}],
                },
                'must not mix root timing fields with attempts',
            ),
            (
                'root-assistance-with-attempts',
                {
                    'assistance': ['Observer suggested a command.'],
                    'attempts': [{'elapsedSeconds': 510, 'firstTimeOperator': True, 'unassistedSuccess': True}],
                },
                'records assistance',
            ),
            (
                'attempt-assistance',
                {
                    'attempts': [{
                        'elapsedSeconds': 510, 'firstTimeOperator': True, 'unassistedSuccess': True,
                        'assistance': ['Observer typed the token.'],
                    }],
                },
                'records assistance',
            ),
        ):
            mixed_file = repo / f'docs/release/{label}.json'
            mixed_file.write_text(json.dumps(payload), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.validate_timing_exception({
                    **fresh_attempts_timing,
                    'reference': f'docs/release/{label}.json',
                    'sha256': digest(mixed_file),
                    'elapsed_seconds': 420 if 'elapsed_seconds' in payload else 510,
                }, root=repo)

        # Reject extra keys, non-timing JSON file, mismatched fields, and unsupported status.
        with self.assertRaisesRegex(ValueError, 'exact keys'):
            VERIFIER.validate_timing_exception({**fresh_timing, 'nested': {'k': 'v'}}, root=repo)
        non_timing = repo / 'docs/release/not-timing.json'
        non_timing.write_text(json.dumps({'unrelated': 1}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'missing timing measurement'):
            VERIFIER.validate_timing_exception({
                **fresh_timing, 'reference': 'docs/release/not-timing.json', 'sha256': digest(non_timing),
            }, root=repo)
        mismatched = repo / 'docs/release/mismatch-timing.json'
        mismatched.write_text(json.dumps({
            'elapsed_seconds': 700, 'first_time_operator': True, 'unassisted_success': True,
        }), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'do not match'):
            VERIFIER.validate_timing_exception({
                **fresh_timing, 'reference': 'docs/release/mismatch-timing.json', 'sha256': digest(mismatched),
            }, root=repo)
        with self.assertRaisesRegex(ValueError, 'unsupported timing_exception status'):
            VERIFIER.validate_timing_exception({**fresh_timing, 'status': 'waived'}, root=repo)

        # Reject leaf symlink and ancestor symlink escaping into _bmad-output/.
        bmad_target = repo / '_bmad-output/secret-timing.json'
        bmad_target.parent.mkdir(parents=True)
        bmad_target.write_text(json.dumps({
            'elapsed_seconds': 420, 'first_time_operator': True, 'unassisted_success': True,
        }), encoding='utf-8')
        for reference in ('_bmad-output/secret-timing.json', '_BMAD-OUTPUT/secret-timing.json'):
            with self.subTest(reference=reference), self.assertRaisesRegex(ValueError, 'must not reference _bmad-output'):
                VERIFIER.validate_timing_exception({
                    **fresh_timing, 'reference': reference, 'sha256': digest(bmad_target),
                }, root=repo)
        leaf_link = repo / 'docs/release/linked-timing.json'
        leaf_link.symlink_to(bmad_target)
        with self.assertRaisesRegex(ValueError, 'must not traverse symlinks'):
            VERIFIER.validate_timing_exception({
                **fresh_timing, 'reference': 'docs/release/linked-timing.json', 'sha256': digest(bmad_target),
            }, root=repo)
        dir_link = repo / 'docs/linked-dir'
        dir_link.symlink_to(bmad_target.parent, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'must not traverse symlinks'):
            VERIFIER.validate_timing_exception({
                **fresh_timing, 'reference': 'docs/linked-dir/secret-timing.json', 'sha256': digest(bmad_target),
            }, root=repo)

    def test_smoke_receipt_requires_exact_checks_and_valid_platform(self):
        # Duplicate smoke checks, unhashable check item, bad os, bad preparation_sha256.
        for label, mutate, pattern in (
            ('dup-checks', lambda d: d['checks'].append('errors'), 'without duplicates'),
            ('unhashable-check', lambda d: d.__setitem__('checks', [{}] + sorted(VERIFIER.REQUIRED_SMOKE_CHECKS)[:-1]), 'without duplicates'),
            ('bad-os', lambda d: d.__setitem__('os', 'FreeBSD'), 'receipt os'),
            ('bad-prep-sha', lambda d: d.__setitem__('preparation_sha256', 'not-a-sha'), 'preparation_sha256'),
        ):
            fx = self.build_valid_fixture('smoke-' + label)
            sm = json.loads(fx['smoke'].read_text())
            mutate(sm)
            fx['smoke'].write_text(json.dumps(sm), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                self.run_verify(fx, fx['base'] / 'out.json')

    def test_extract_timing_field_requires_matching_values_and_types_for_both_spellings(self):
        for record, result in (
            ({'firstTimeOperator': True}, True),
            ({'first_time_operator': True}, True),
            ({'firstTimeOperator': True, 'first_time_operator': True}, True),
        ):
            with self.subTest(record=record):
                self.assertIs(VERIFIER._extract_timing_field(
                    record, 'firstTimeOperator', 'first_time_operator', 'timing fixture',
                ), result)
        for record, message in (
            ({'firstTimeOperator': True, 'first_time_operator': False}, 'conflicting values'),
            ({'firstTimeOperator': True, 'first_time_operator': 1}, 'conflicting values'),
            ({}, 'missing required field'),
        ):
            with self.subTest(record=record), self.assertRaisesRegex(ValueError, message):
                VERIFIER._extract_timing_field(record, 'firstTimeOperator', 'first_time_operator', 'timing fixture')

    def test_archive_check_receipts_require_all_emitted_hashes(self):
        fx = self.build_valid_fixture('missing-archive-check-hash')
        output = fx['base'] / 'verified.json'
        for receipt_type, field in (
            ('smoke', 'preparation_sha256'), ('consumer', 'compiler_sha256'), ('consumer', 'command_sha256'),
        ):
            with self.subTest(receipt=receipt_type, field=field):
                path = fx[receipt_type]
                original = path.read_bytes()
                doc = json.loads(original)
                del doc[field]
                path.write_text(json.dumps(doc), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, field):
                    self.run_verify(fx, output)
                self.assertFalse(output.exists())
                path.write_bytes(original)

    def test_ci_prepared_and_receipt_refuse_single_field_mismatches(self):
        fx = self.build_valid_fixture('ci-fields')
        prepared = json.loads(fx['ci_prepared'].read_text(encoding='utf-8'))
        for field, value, message in (
            ('schema', 'mcpcli-product-packages/v2', 'must use schema'),
            ('source_sha', OTHER_SHA, 'Source SHA mismatch in CI fixture prepared'),
            ('version', None, 'missing version'),
            ('version', 'invalid', 'version'),
            ('packages', {'wrong.nupkg': 'a' * 64}, 'exact manifest pair'),
        ):
            with self.subTest(prepared_field=field, value=value):
                fx['ci_prepared'].write_text(json.dumps({**prepared, field: value}), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, message):
                    VERIFIER.validate_ci_fixture_prepared(fx['ci_prepared'], SHA)

        receipt = json.loads(fx['ci_receipt'].read_text(encoding='utf-8'))
        not_passed = {**receipt['platforms'], 'Windows': {'status': 'failed'}}
        for field, value, message in (
            ('schema', 'mcpcli-central-ci-receipt/v2', 'must use schema'),
            ('source_sha', OTHER_SHA, 'Source SHA mismatch in 3-OS CI receipt'),
            ('ci_run_id', True, 'positive integer ci_run_id'),
            ('ci_run_id', 0, 'positive integer ci_run_id'),
            ('status', 'in_progress', 'status=completed'),
            ('conclusion', 'failure', 'conclusion=success'),
            ('platforms', not_passed, 'platform Windows did not pass'),
        ):
            with self.subTest(ci_receipt_field=field, value=value):
                fx['ci_receipt'].write_text(json.dumps({**receipt, field: value}), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, message):
                    VERIFIER.validate_ci_receipt(fx['ci_receipt'], SHA, fx['ci_packages'], now=self.now)

        # CI fixture prepared.json extra key and invalid tool_version.
        for label, mutate, pattern in (
            ('extra-key', lambda d: d.__setitem__('unexpected', 1), 'exact keys'),
            ('empty-tool-version', lambda d: d.__setitem__('tool_version', '   '), 'tool_version'),
            ('non-str-tool-version', lambda d: d.__setitem__('tool_version', 123), 'tool_version'),
        ):
            fx = self.build_valid_fixture('prep-' + label)
            doc = json.loads(fx['ci_prepared'].read_text())
            mutate(doc)
            fx['ci_prepared'].write_text(json.dumps(doc), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                self.run_verify(fx, fx['base'] / 'out.json')

        # 3-OS CI receipt extra top-level key, extra platform key, and future completed_at_utc.
        for label, mutate, pattern in (
            ('extra-top-key', lambda d: d.__setitem__('extra', True), 'exact keys'),
            ('extra-platform-key', lambda d: d['platforms']['Linux'].__setitem__('extra', 1), 'platform Linux'),
            ('future-completed', lambda d: d.__setitem__('completed_at_utc', (self.now + timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ')), 'in the future'),
        ):
            fx = self.build_valid_fixture('ci-' + label)
            doc = json.loads(fx['ci_receipt'].read_text())
            mutate(doc)
            fx['ci_receipt'].write_text(json.dumps(doc), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                self.run_verify(fx, fx['base'] / 'out.json')

    def test_candidate_refuses_same_digest_for_both_ci_fixture_identities(self):
        fx = self.build_valid_fixture('same-ci-digest')
        duplicated = dict.fromkeys(fx['ci_packages'], next(iter(fx['ci_packages'].values())))
        for key, field in (('ci_prepared', 'packages'), ('ci_receipt', 'ci_fixture_packages')):
            receipt = json.loads(fx[key].read_bytes())
            receipt[field] = duplicated
            fx[key].write_text(json.dumps(receipt), encoding='utf-8')
        acceptance = json.loads(fx['acceptance'].read_bytes())
        acceptance['ci_receipt_sha256'] = digest(fx['ci_receipt'])
        fx['acceptance'].write_text(json.dumps(acceptance), encoding='utf-8')
        output = fx['base'] / 'verified.json'
        with self.assertRaisesRegex(ValueError, 'CI fixture prepared.json.*distinct archive digest'):
            self.run_verify(fx, output)
        self.assertFalse(output.exists())

    def test_archive_check_receipts_refuse_single_field_mismatches(self):
        fx = self.build_valid_fixture('archive-receipt-fields')
        for receipt_type, checks in (
            ('validation', [('phase', 'bootstrap', 'phase=paired')]),
            ('smoke', [
                ('schema', 'mcpcli-paired-smoke/v2', 'passing mcpcli-paired-smoke/v1'),
                ('status', 'failed', 'passing mcpcli-paired-smoke/v1'),
            ]),
            ('consumer', [
                ('schema', 'mcpcli-paired-consumer/v1', 'passing mcpcli-central-consumer/v1'),
                ('status', 'failed', 'passing mcpcli-central-consumer/v1'),
            ]),
        ):
            path = fx[receipt_type]
            original = path.read_bytes()
            doc = json.loads(original)
            checks += [
                ('source_sha', OTHER_SHA, 'Source SHA mismatch'),
                ('version', '9.9.9', 'version mismatch'),
                ('packages', {**fx['final_packages'], f'Hexalith.McpCli.{VERSION}.nupkg': '0' * 64}, 'final package digest mismatch'),
                ('packages', {**fx['final_packages'], f'Hexalith.McpCli.Extra.{VERSION}.nupkg': '0' * 64}, 'package map must cover exact pair'),
                ('unexpected', True, 'has unexpected fields.*unexpected'),
            ]
            if receipt_type == 'smoke':
                for discovery_name in doc['discovery']:
                    missing_discovery = {name: sha for name, sha in doc['discovery'].items() if name != discovery_name}
                    checks.append(('discovery', missing_discovery, 'discovery hashes are incomplete'))
            for field, value, message in checks:
                with self.subTest(receipt=receipt_type, field=field, value=value):
                    path.write_text(json.dumps({**doc, field: value}), encoding='utf-8')
                    output = fx['base'] / 'verified.json'
                    with self.assertRaisesRegex(ValueError, message):
                        self.run_verify(fx, output)
                    self.assertFalse(output.exists())
            path.write_bytes(original)

    def test_readme_parity_and_missing_readme_path_and_manifest_none_and_recursion(self):
        # acceptance with readme_sha256 fails closed when readme_path is omitted.
        fx = self.build_valid_fixture('readme-omitted')
        with self.assertRaisesRegex(ValueError, 'requires the source README'):
            self.run_verify(fx, fx['base'] / 'out.json', readme_path=None)

        # Packed README mismatch and missing packed README.
        fx_diff = self.build_valid_fixture('readme-diff')
        other_readme = fx_diff['base'] / 'OTHER_README.md'
        other_readme.write_bytes(b'# Different\n')
        with self.assertRaisesRegex(ValueError, 'packed README.md differs'):
            self.run_verify(fx_diff, fx_diff['base'] / 'out.json', readme_path=other_readme)

        fx_missing = self.build_valid_fixture('readme-missing')
        make_nupkg(fx_missing['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg', 'Hexalith.McpCli', VERSION, SHA, None)
        with self.assertRaisesRegex(ValueError, 'missing packed README.md'):
            self.run_verify(fx_missing, fx_missing['base'] / 'out.json')

        # Acceptance readme_sha256 mismatch against source README.
        fx_acc_readme = self.build_valid_fixture('readme-acc-mismatch')
        acc = json.loads(fx_acc_readme['acceptance'].read_text())
        acc['readme_sha256'] = '9' * 64
        fx_acc_readme['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'readme_sha256 does not match'):
            self.run_verify(fx_acc_readme, fx_acc_readme['base'] / 'out.json')

        # verify_candidate guards release_manifest_path=None cleanly with ValueError.
        fx_none = self.build_valid_fixture('manifest-none')
        with self.assertRaisesRegex(ValueError, 'release-manifest.json path is required'):
            self.run_verify(fx_none, fx_none['base'] / 'out.json', release_manifest_path=None)

        # read_strict_json catches RecursionError (during parsing or sanitization) and converts to ValueError.
        deep = fx['base'] / 'deep.json'
        deep.write_text('{"a":' * 2000 + '1' + '}' * 2000, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'invalid UTF-8 JSON|recursion limit'):
            VERIFIER.read_strict_json(deep, 'deep')

        # Post-validation archive mutation in verify_candidate reports expected=original, found=mutated.
        fx_mut = self.build_valid_fixture('verify-post-mutate')
        original_digest = fx_mut['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg']
        mutated_bytes = b'post-validation-mutated'
        mutated_digest = hashlib.sha256(mutated_bytes).hexdigest()
        original_validate_acc = VERIFIER.validate_central_acceptance

        def mutate_during_acceptance(*args, **kwargs):
            res = original_validate_acc(*args, **kwargs)
            (fx_mut['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg').write_bytes(mutated_bytes)
            return res

        mut_out = fx_mut['base'] / 'out.json'
        with patch.object(VERIFIER, 'validate_central_acceptance', side_effect=mutate_during_acceptance):
            with self.assertRaisesRegex(
                ValueError,
                rf'candidate archives: final package digest mismatch.*expected {original_digest}, found {mutated_digest!r}',
            ):
                self.run_verify(fx_mut, mut_out)
        self.assertFalse(mut_out.exists())

    def test_candidate_refuses_late_changes_to_manifest_and_its_separate_package_directory(self):
        for mode, diagnostic in (
            ('manifest', r'release-manifest.json bytes changed'),
            ('package', r'release-manifest.json packages directory: final package digest mismatch'),
        ):
            with self.subTest(mode=mode):
                fx = self.build_valid_fixture(f'candidate-mutation-{mode}')
                supplied = fx['base'] / 'supplied'
                shutil.copytree(fx['packages_dir'], supplied)
                target = fx['manifest'] if mode == 'manifest' else fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg'
                original_validate_acceptance = VERIFIER.validate_central_acceptance

                def mutate(*args, **kwargs):
                    result = original_validate_acceptance(*args, **kwargs)
                    target.write_bytes(target.read_bytes() + b'\n')
                    return result

                output = fx['base'] / 'verified.json'
                with patch.object(VERIFIER, 'validate_central_acceptance', side_effect=mutate):
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        self.run_verify(fx, output, packages_dir=supplied)
                self.assertFalse(output.exists())

    def test_documented_release_evidence_preserves_files_bound_by_verification_receipts(self):
        fx = self.build_valid_fixture('retained-evidence')
        verified = fx['base'] / 'verified.json'
        published = fx['base'] / 'published.json'
        inventory = fx['base'] / 'hexalith-package-publication.v1.json'
        inventory.write_text(json.dumps(publication_inventory(fx)), encoding='utf-8')
        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING):
            self.run_verify(fx, verified, check_projects=True)
        VERIFIER.verify_published(
            publication_path=inventory, packages_dir=fx['packages_dir'], source_sha=SHA,
            version=VERSION, output=published, candidate_receipt_path=verified,
        )
        candidate = json.loads(verified.read_bytes())['receipts']
        publication = json.loads(published.read_bytes())
        smoke = json.loads(fx['smoke'].read_bytes())
        consumer = json.loads(fx['consumer'].read_bytes())

        candidate_inputs = {
            'ci_prepared_sha256': ('ci-prepared.json', fx['ci_prepared']),
            'ci_receipt_sha256': ('ci-receipt.json', fx['ci_receipt']),
            'acceptance_sha256': ('acceptance.json', fx['acceptance']),
            'validation_sha256': ('final-checks/validation.json', fx['validation']),
            'consumer_sha256': ('final-checks/consumer.json', fx['consumer']),
            'smoke_sha256': ('final-checks/smoke/smoke.json', fx['smoke']),
            'release_manifest_sha256': ('release-manifest.json', fx['manifest']),
        }
        self.assertEqual(set(candidate), set(candidate_inputs))
        bound_files = {
            path: (original, candidate[key])
            for key, (path, original) in candidate_inputs.items()
        }
        bound_files.update({
            'final-checks/final-prepared.json': (fx['final_prepared'], smoke['preparation_sha256']),
            'final-checks/consumer/build.log': (fx['consumer_log'], consumer['compiler_sha256']),
            'final-checks/consumer-check.command.json': (fx['consumer_command'], consumer['command_sha256']),
            'verified.json': (verified, publication['candidate_receipt_sha256']),
            'hexalith-package-publication.v1.json': (inventory, publication['publication_inventory_sha256']),
            'published.json': (published, digest(published)),
        })
        docs = (ROOT / 'README.md').read_text(encoding='utf-8')
        procedure = docs.partition('\n### Single end-to-end release procedure\n')[2].split('\n### ', 1)[0]
        retention_step = procedure.partition('\n6. ')[2]
        documented = re.findall(r'^   \| `([^`]+)` \| `([^`]+)` \|$', retention_step, re.MULTILINE)
        expected = {
            (path, 'RELEASE_DIR' if path == 'release-manifest.json' else 'EVIDENCE_DIR')
            for path in bound_files
        }
        self.assertCountEqual(documented, expected)
        repo = self.root / 'evidence-repo'
        self.init_git(repo)
        self.run_git(repo, 'config', 'core.autocrlf', 'true')
        for config in ('.gitignore', '.gitattributes'):
            shutil.copyfile(ROOT / config, repo / config)
        retention = Path(f'docs/release/evidence/v{VERSION}')
        staged_digests = {}
        for path, (original, recorded_sha) in bound_files.items():
            destination = retention / path
            (repo / destination).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, repo / destination)
            staged_digests[destination.as_posix()] = recorded_sha
        self.run_git(repo, 'add', '--', retention.as_posix())
        staged = self.run_git(repo, 'ls-files', '--', retention.as_posix()).splitlines()
        self.assertCountEqual(staged, staged_digests)
        for path in staged:
            with self.subTest(path=path):
                blob = subprocess.run(['git', 'show', f':{path}'], cwd=repo, check=True, capture_output=True).stdout
                self.assertEqual(hashlib.sha256(blob).hexdigest(), staged_digests[path])

    def test_verify_published_separates_signed_hashes_and_enforces_payload_and_candidate_guards(self):
        fx = self.build_valid_fixture('pub-valid')
        acceptance = json.loads(fx['acceptance'].read_text())
        acceptance.update(release_run_id=99999, artifact_digest='sha256:' + 'd' * 64)
        fx['acceptance'].write_text(json.dumps(acceptance), encoding='utf-8')
        cand_out = fx['base'] / 'candidate.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING):
            self.run_verify(fx, cand_out, check_projects=True)

        pub_doc = publication_inventory(fx)
        pub_path = fx['base'] / 'hexalith-package-publication.v1.json'
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        pub_out = fx['base'] / 'pub-verified.json'
        receipt = VERIFIER.verify_published(
            publication_path=pub_path,
            packages_dir=fx['packages_dir'],
            source_sha=SHA,
            version=VERSION,
            output=pub_out,
            candidate_receipt_path=cand_out,
            readme_path=fx['readme'],
        )
        self.assertEqual(receipt['status'], 'passed')
        self.assertEqual(receipt['ci_fixture_packages'], fx['ci_packages'])
        self.assertEqual(receipt['final_packages'], fx['final_packages'])
        signed_packages = {f"{entry['id']}.{VERSION}.nupkg": entry['archiveSha256'] for entry in pub_doc['packages']}
        self.assertEqual(receipt['signed_public_packages'], signed_packages)
        self.assertEqual(json.loads(pub_out.read_bytes())['signed_public_packages'], signed_packages)

        # Overwrite refusal on existing output.
        with self.assertRaisesRegex(ValueError, 'already exists'):
            VERIFIER.verify_published(
                publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                version=VERSION, output=pub_out, candidate_receipt_path=cand_out,
            )

        # Case-insensitive .SIGNATURE.P7S ignored in payload_map_from_nupkg and refused in publication inventory.
        signed_zip = fx['base'] / 'signed-upper.nupkg'
        shutil.copyfile(fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg', signed_zip)
        with zipfile.ZipFile(signed_zip, 'a') as zf:
            zf.writestr('.SIGNATURE.P7S', b'sig')
        self.assertEqual(
            VERIFIER.payload_map_from_nupkg(signed_zip),
            VERIFIER.payload_map_from_nupkg(fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg'),
        )
        bad_sig_inv = json.loads(json.dumps(pub_doc))
        bad_sig_inv['packages'][0]['files']['.SIGNATURE.P7S'] = 'a' * 64
        pub_path.write_text(json.dumps(bad_sig_inv), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'unsafe or duplicate file path'):
            VERIFIER.verify_published(
                publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                version=VERSION, output=fx['base'] / 'pub-bad-sig.json', candidate_receipt_path=cand_out,
            )

        # Reject any overlap between hash layers or between signed packages.
        for label, bad_sha, pattern in (
            ('equals-final', fx['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg'], 'equals an unsigned final archive hash'),
            ('equals-other-final', fx['final_packages'][f'Hexalith.McpCli.Abstractions.{VERSION}.nupkg'], 'equals an unsigned final archive hash'),
            ('equals-fixture', fx['ci_packages']['Hexalith.McpCli.3.0.0.nupkg'], 'matches a CI fixture hash'),
            ('equals-other-signed', pub_doc['packages'][1]['archiveSha256'], 'reuses a signed archive hash'),
        ):
            inv = json.loads(json.dumps(pub_doc))
            inv['packages'][0]['archiveSha256'] = bad_sha
            pub_path.write_text(json.dumps(inv), encoding='utf-8')
            refused = fx['base'] / f'pub-{label}.json'
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=refused, candidate_receipt_path=cand_out,
                )
            self.assertFalse(refused.exists())

        # Candidate receipt guards: non_publishing, signed_public_packages, ci_fixture_packages, release_run_id=True.
        cand_orig = json.loads(cand_out.read_text(encoding='utf-8'))
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        packable_path = next(iter(PROJECT_PACKAGING))
        non_packable_path = 'src/Core/Core.csproj'
        non_packable = {
            'IsPackable': 'false', 'PackageId': 'Core',
            'HexalithVerifyPublishedPackage': 'false', 'IsTestProject': 'false',
        }
        candidate_mutations = [
            ('wrong-schema', lambda c: c.__setitem__('schema', 'mcpcli-central-release-verification/v2'), {}, 'must be a passing'),
            ('failed-status', lambda c: c.update(status='failed'), {}, 'must be a passing'),
            ('wrong-source', lambda c: c.__setitem__('source_sha', OTHER_SHA), {}, 'Source SHA mismatch in candidate receipt'),
            ('wrong-version', lambda c: c.__setitem__('version', '9.9.9'), {}, 'Version mismatch in candidate receipt'),
            ('missing-approver', lambda c: c.pop('approved_by'), {}, 'missing required fields.*approved_by'),
            ('invalid-approver', lambda c: c.update(approved_by='invalid.actor'), {}, 'approved_by.*valid GitHub login'),
            ('bot-approver', lambda c: c.update(approved_by='dependabot'), {}, 'approved_by refuses bot actor'),
            ('missing-decision-time', lambda c: c.pop('decided_at_utc'), {}, 'missing required fields.*decided_at_utc'),
            ('non-utc-decision-time', lambda c: c.update(decided_at_utc='2026-11-28T12:00:00+01:00'), {}, 'decided_at_utc.*explicit UTC'),
            ('malformed-decision-time', lambda c: c.update(decided_at_utc='invalid'), {}, 'decided_at_utc.*invalid timestamp'),
            ('missing-timing-decision', lambda c: c.pop('timing_exception'), {}, 'missing required fields.*timing_exception'),
            ('other-final-bytes', lambda c: c['final_packages'].__setitem__(f'Hexalith.McpCli.{VERSION}.nupkg', '0' * 64), {}, 'candidate receipt: final package digest mismatch'),
            ('extra-final-package', lambda c: c['final_packages'].__setitem__(f'Hexalith.McpCli.Extra.{VERSION}.nupkg', '0' * 64), {}, 'candidate receipt: package map must cover exact pair'),
            ('non-publishing-false', lambda c: c.__setitem__('non_publishing', False), {}, 'non_publishing=true'),
            ('non-empty-signed', lambda c: c.__setitem__('signed_public_packages', {'a': '1' * 64}), {}, 'empty signed_public_packages'),
            ('missing-ci-fixtures', lambda c: c.pop('ci_fixture_packages'), {}, 'missing required fields.*ci_fixture_packages'),
            ('missing-second-fixture', lambda c: c['ci_fixture_packages'].pop('Hexalith.McpCli.3.0.0.nupkg'), {}, 'exact manifest pair'),
            ('wrong-second-fixture', lambda c: c['ci_fixture_packages'].__setitem__('other.3.0.0.nupkg', c['ci_fixture_packages'].pop('Hexalith.McpCli.3.0.0.nupkg')), {}, 'exact manifest pair'),
            ('different-fixture-version', lambda c: c['ci_fixture_packages'].__setitem__('Hexalith.McpCli.3.0.1.nupkg', c['ci_fixture_packages'].pop('Hexalith.McpCli.3.0.0.nupkg')), {}, 'exact manifest pair'),
            ('invalid-shared-fixture-version', lambda c: c.update(ci_fixture_packages={name.replace('3.0.0', '03.0.0'): sha for name, sha in c['ci_fixture_packages'].items()}), {}, 'common valid version'),
            ('same-fixture-digest', lambda c: c.update(ci_fixture_packages=dict.fromkeys(c['ci_fixture_packages'], next(iter(c['ci_fixture_packages'].values())))), {}, 'distinct archive digest'),
            ('overlapping-ci-fixtures', lambda c: c['ci_fixture_packages'].__setitem__('Hexalith.McpCli.3.0.0.nupkg', fx['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg']), {}, 'overlaps final_packages'),
            ('missing-project-evidence', lambda c: c.pop('project_packaging'), {}, 'missing required fields.*project_packaging'),
            ('empty-project-evidence', lambda c: c.update(project_packaging={}), {}, 'requires project_packaging evidence'),
            ('unsafe-project-path', lambda c: c['project_packaging'].__setitem__('../Core.csproj', non_packable), {}, 'invalid properties'),
            ('non-csproj-project-path', lambda c: c['project_packaging'].__setitem__('src/Core/Core.txt', non_packable), {}, 'invalid properties'),
            ('invalid-project-property', lambda c: c['project_packaging'].__setitem__(non_packable_path, {**non_packable, 'IsTestProject': 'invalid'}), {}, 'invalid properties'),
            ('packable-test-project', lambda c: c['project_packaging'][packable_path].update(IsTestProject='true'), {}, 'invalid release properties'),
            ('incomplete-project-pair', lambda c: c['project_packaging'].pop(packable_path), {}, 'approve exactly the manifest package pair'),
            ('missing-signature-verification', lambda c: c['project_packaging'][packable_path].update(HexalithVerifyPublishedPackage='false'), {}, 'invalid release properties'),
            ('missing-receipts', lambda c: c.pop('receipts'), {}, 'missing required fields.*receipts'),
            ('malformed-acceptance-hash', lambda c: c['receipts'].update(acceptance_sha256='invalid'), {}, 'acceptance_sha256.*64-character'),
            ('bool-release-run-id', lambda c: c.__setitem__('release_run_id', True), {'artifactRun': 1}, 'artifactRun differs'),
            ('unexpected-field', lambda c: c.update(unexpected=True), {}, 'has unexpected fields.*unexpected'),
        ]
        candidate_mutations.extend(
            (f'missing-{field}', lambda c, field=field: c['receipts'].pop(field), {}, 'requires receipt hashes')
            for field in ('acceptance_sha256', 'validation_sha256', 'smoke_sha256', 'consumer_sha256',
                          'ci_prepared_sha256', 'ci_receipt_sha256', 'release_manifest_sha256')
        )
        for label, mutate_cand, pub_override, pattern in candidate_mutations:
            bad_cand = fx['base'] / f'cand-{label}.json'
            c = json.loads(json.dumps(cand_orig))
            mutate_cand(c)
            bad_cand.write_text(json.dumps(c), encoding='utf-8')
            pub_path.write_text(json.dumps({**pub_doc, **pub_override}), encoding='utf-8')
            refused = fx['base'] / f'pub-cand-{label}.json'
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=refused, candidate_receipt_path=bad_cand,
                )
            self.assertFalse(refused.exists())

        # Inventory identity/metadata mismatches.
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        for field, value, pattern in (
            ('repository', 'Other/Repository', 'repository must be Hexalith/Hexalith.McpCli'),
            ('artifactRun', 1, 'artifactRun differs from candidate receipt'),
            ('artifactDigest', 'sha256:' + '1' * 64, 'artifactDigest differs from candidate receipt'),
            ('sha', OTHER_SHA, 'Source SHA mismatch in hexalith-package-publication.v1.json'),
            ('version', '9.9.9', 'Version mismatch in hexalith-package-publication.v1.json'),
        ):
            pub_path.write_text(json.dumps({**pub_doc, field: value}), encoding='utf-8')
            bad_out = fx['base'] / f'pub-bad-{field}.json'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=bad_out, candidate_receipt_path=cand_out,
                )
            self.assertFalse(bad_out.exists())

        for label, change, message in (
            ('single-package', lambda d: d['packages'].pop(), 'exact sorted pair'),
            ('wrong-inventory-schema', lambda d: d.update(schema='hexalith.package-publication.v2'), 'must match schema'),
            ('extra-inventory-field', lambda d: d.update(extra=True), 'must match schema'),
            ('missing-inventory-field', lambda d: d.pop('artifactId'), 'must match schema'),
            ('extra-entry-field', lambda d: d['packages'][0].update(extra=True), 'has invalid keys'),
            ('missing-entry-field', lambda d: d['packages'][0].pop('archiveSha256'), 'has invalid keys'),
            ('zero-artifact-id', lambda d: d.update(artifactId=0), 'invalid artifactRun or artifactId'),
            ('malformed-artifact-digest', lambda d: d.update(artifactDigest='sha256:deadbeef'), 'invalid artifactDigest'),
            ('malformed-archive-digest', lambda d: d['packages'][0].update(archiveSha256='deadbeef'), 'archiveSha256.*64-character'),
        ):
            inv = json.loads(json.dumps(pub_doc))
            change(inv)
            pub_path.write_text(json.dumps(inv), encoding='utf-8')
            bad_out = fx['base'] / f'pub-bad-{label}.json'
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, message):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=bad_out, candidate_receipt_path=cand_out,
                )
            self.assertFalse(bad_out.exists())

        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        different_readme = fx['base'] / 'different-readme.md'
        different_readme.write_bytes(b'Different README\n')
        bad_out = fx['base'] / 'pub-bad-readme.json'
        with self.assertRaisesRegex(ValueError, 'packed README.md differs from source README'):
            VERIFIER.verify_published(
                publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                version=VERSION, output=bad_out, candidate_receipt_path=cand_out,
                readme_path=different_readme,
            )
        self.assertFalse(bad_out.exists())

        # Mutating any nonsignature file digest in publication inventory must fail.
        pub_mut = json.loads(json.dumps(pub_doc))
        pub_mut['packages'][0]['files']['README.md'] = '0' * 64
        pub_path.write_text(json.dumps(pub_mut), encoding='utf-8')
        bad_out = fx['base'] / 'pub-bad-payload.json'
        with self.assertRaisesRegex(ValueError, 'nonsignature payload differs'):
            VERIFIER.verify_published(
                publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                version=VERSION, output=bad_out, candidate_receipt_path=cand_out,
            )
        self.assertFalse(bad_out.exists())

        # Post-payload archive mutation before writing output must fail.
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        orig_payload_map = VERIFIER.payload_map_from_nupkg
        calls = 0

        def mutate_on_last_payload(path):
            nonlocal calls
            result = orig_payload_map(path)
            calls += 1
            if calls == 4:
                (fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg').write_bytes(b'mutated-after-payload')
            return result

        pub_mut_out = fx['base'] / 'pub-post-mutate.json'
        with patch.object(VERIFIER, 'payload_map_from_nupkg', side_effect=mutate_on_last_payload):
            with self.assertRaisesRegex(ValueError, 'published verification archives: final package digest mismatch'):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=pub_mut_out, candidate_receipt_path=cand_out,
                )
        self.assertFalse(pub_mut_out.exists())

    def test_verify_published_checks_all_candidate_timing_fields(self):
        fx = self.build_valid_fixture('publication-timing')
        candidate_path = fx['base'] / 'candidate.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING):
            candidate = self.run_verify(fx, candidate_path, check_projects=True)
        publication_path = fx['base'] / 'publication.json'
        publication_path.write_text(json.dumps(publication_inventory(fx)), encoding='utf-8')

        def verify(timing, output):
            candidate_path.write_text(json.dumps({**candidate, 'timing_exception': timing}), encoding='utf-8')
            return VERIFIER.verify_published(
                publication_path=publication_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                version=VERSION, output=output, candidate_receipt_path=candidate_path,
            )

        accepted = candidate['timing_exception']
        fresh = {
            'status': 'superseded-by-fresh-measurement', 'reference': 'docs/release/fresh.json',
            'sha256': '1' * 64, 'elapsed_seconds': 420, 'first_time_operator': True,
            'unassisted_success': True,
        }
        passed = verify(fresh, fx['base'] / 'published.json')
        self.assertEqual(passed['status'], 'passed')
        for timing, label, changes, message in (
            (accepted, 'unknown-status', {'status': 'waived'}, 'unsupported timing_exception status'),
            (accepted, 'extra-field', {'extra': True}, 'must declare exact keys'),
            (accepted, 'wrong-reference', {'reference': 'docs/release/other.json'}, 'must match'),
            (accepted, 'bad-sha', {'sha256': 'deadbeef'}, 'sha256.*64-character'),
            (accepted, 'wrong-elapsed', {'elapsed_seconds': 686}, '685-second assisted record'),
            (accepted, 'float-elapsed', {'elapsed_seconds': 685.0}, '685-second assisted record'),
            (accepted, 'first-time', {'first_time_operator': True}, '685-second assisted record'),
            (accepted, 'unassisted', {'unassisted_success': True}, '685-second assisted record'),
            (fresh, 'bmad-reference', {'reference': '_BMAD-OUTPUT/timing.json'}, 'must not reference _bmad-output'),
            (fresh, 'unsafe-reference', {'reference': '../timing.json'}, 'safe tracked path'),
            (fresh, 'bad-sha', {'sha256': 'deadbeef'}, 'sha256.*64-character'),
            (fresh, 'too-short', {'elapsed_seconds': 0}, 'first-time unassisted run'),
            (fresh, 'too-long', {'elapsed_seconds': 901}, 'first-time unassisted run'),
            (fresh, 'float-elapsed', {'elapsed_seconds': 420.0}, 'first-time unassisted run'),
            (fresh, 'returning-operator', {'first_time_operator': False}, 'first-time unassisted run'),
            (fresh, 'assisted', {'unassisted_success': False}, 'first-time unassisted run'),
        ):
            with self.subTest(status=timing['status'], label=label):
                refused = fx['base'] / 'refused.json'
                with self.assertRaisesRegex(ValueError, message):
                    verify({**timing, **changes}, refused)
                self.assertFalse(refused.exists())

    def test_cli_dispatches_all_subcommands_and_refuses_credentials(self):
        repo = self._prepare_fake_repo(self.root / 'cli-source')
        self.init_git(repo)
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        self.run_git(repo, 'add', 'README.md', 'src', VERIFIER.TIMING_PATH.as_posix())
        self.pin_builds_fixture(repo)
        self.run_git(repo, 'commit', '-qm', 'test: capture source for the central release CLI')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        fx = self.build_valid_fixture('cli', source_sha=head)
        out_ok = fx['base'] / 'cli-ok.json'
        command = self.candidate_command(fx, out_ok, source_sha=head)
        packaging = PROJECT_PACKAGING
        with patch.object(VERIFIER, 'ROOT', repo), patch.object(
            VERIFIER, 'check_project_packaging', return_value=packaging,
        ), patch.object(
            VERIFIER, 'require_clean_builds', wraps=VERIFIER.require_clean_builds,
        ) as require_builds, patch.object(
            VERIFIER, 'verify_candidate', wraps=VERIFIER.verify_candidate,
        ) as verify:
            self.assertEqual(VERIFIER.main([*command, '--expected-actor', 'jpiquot']), 0)
        self.assertEqual(require_builds.call_args_list, [call(repo, head), call(repo, head)])
        self.assertEqual(json.loads(out_ok.read_text(encoding='utf-8'))['project_packaging'], packaging)
        self.assertIs(verify.call_args.kwargs['require_clean_git'], True)
        self.assertIs(verify.call_args.kwargs['check_projects'], True)
        self.assertEqual(verify.call_args.kwargs['readme_path'], repo / 'README.md')
        self.assertEqual(verify.call_args.kwargs['expected_actor'], 'jpiquot')

        # verify-published CLI pass and fail.
        pub_doc = publication_inventory(fx, source_sha=head)
        pub_path = fx['base'] / 'pub.json'
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        pub_out = fx['base'] / 'cli-pub-ok.json'
        self.assertEqual(VERIFIER.main([
            'verify-published', '--publication', str(pub_path), '--packages-dir', str(fx['packages_dir']),
            '--version', VERSION, '--source-sha', head, '--candidate-receipt', str(out_ok),
            '--readme', str(fx['readme']), '--output', str(pub_out),
        ]), 0)
        self.assertTrue(pub_out.is_file())
        pub_bad_sha = fx['base'] / 'cli-pub-bad.json'
        with contextlib.redirect_stderr(io.StringIO()) as bad_sha_err, contextlib.redirect_stdout(io.StringIO()) as bad_sha_out:
            self.assertEqual(VERIFIER.main([
                'verify-published', '--publication', str(pub_path), '--packages-dir', str(fx['packages_dir']),
                '--version', VERSION, '--source-sha', OTHER_SHA, '--candidate-receipt', str(out_ok),
                '--output', str(pub_bad_sha),
            ]), 1)
        self.assertIn('Source SHA mismatch', bad_sha_err.getvalue())
        self.assertEqual(bad_sha_out.getvalue(), '')
        self.assertFalse(pub_bad_sha.exists())
        wrong_readme = fx['base'] / 'wrong-readme.md'
        wrong_readme.write_bytes(b'# Mismatched README\n')
        pub_bad_readme = fx['base'] / 'cli-pub-bad-readme.json'
        with contextlib.redirect_stderr(io.StringIO()) as pub_err, contextlib.redirect_stdout(io.StringIO()) as pub_stdout:
            self.assertEqual(VERIFIER.main([
                'verify-published', '--publication', str(pub_path), '--packages-dir', str(fx['packages_dir']),
                '--version', VERSION, '--source-sha', head, '--candidate-receipt', str(out_ok),
                '--readme', str(wrong_readme), '--output', str(pub_bad_readme),
            ]), 1)
        self.assertIn('packed README.md differs from source README', pub_err.getvalue())
        self.assertEqual(pub_stdout.getvalue(), '')
        self.assertFalse(pub_bad_readme.exists())

        # check-projects CLI refuses existing output BEFORE calling check_project_packaging.
        existing = fx['base'] / 'existing-proj.json'
        existing.write_text('{}', encoding='utf-8')
        with patch.object(VERIFIER, 'check_project_packaging') as check_proj, \
                contextlib.redirect_stderr(io.StringIO()) as existing_err, \
                contextlib.redirect_stdout(io.StringIO()) as existing_out:
            self.assertEqual(VERIFIER.main(['check-projects', '--output', str(existing)]), 1)
            check_proj.assert_not_called()
        self.assertIn('already exists', existing_err.getvalue())
        self.assertEqual(existing_out.getvalue(), '')
        self.assertEqual(existing.read_bytes(), b'{}')

        new_proj_out = fx['base'] / 'proj-out.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value={'a': {'IsPackable': 'true'}}):
            self.assertEqual(VERIFIER.main(['check-projects', '--output', str(new_proj_out)]), 0)
        self.assertEqual(json.loads(new_proj_out.read_text(encoding='utf-8'))['status'], 'passed')

        # check-archives CLI dispatch.
        archive_command = [
            'check-archives', '--packages-dir', str(fx['packages_dir']), '--version', VERSION,
            '--source-sha', head, '--release-manifest', str(fx['manifest']), '--output', str(fx['base'] / 'ca-out'),
        ]
        with patch.object(VERIFIER, 'check_archives') as mock_check_archives:
            self.assertEqual(VERIFIER.main(archive_command), 0)
            mock_check_archives.assert_called_once_with(
                packages_dir=fx['packages_dir'], version=VERSION, source_sha=head,
                release_manifest_path=fx['manifest'], output=fx['base'] / 'ca-out',
            )
        with patch.object(VERIFIER, 'check_archives', side_effect=RuntimeError('Process cleanup failed')), \
                contextlib.redirect_stderr(io.StringIO()) as error, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(VERIFIER.main(archive_command), 1)
        self.assertEqual(error.getvalue(), 'Central release verification failed: Process cleanup failed\n')
        self.assertEqual(out.getvalue(), '')
        self.assertFalse((fx['base'] / 'ca-out').exists())

        # Credential inside JSON refused; short ambient credential refused without echoing token.
        leaked = fx['base'] / 'leaked.json'
        leaked.write_text(json.dumps({'token': 'Bearer secret-canary-value-123456'}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'contains a credential'):
            VERIFIER.read_strict_json(leaked, 'leaked')

        short_out = fx['base'] / 'short-cred-out.json'
        expected_short_msg = (
            'Central release verification failed: '
            'Structured evidence requires known environment credentials of at least eight characters.\n'
        )
        for short_value in ('abc1234', 'eight'):
            with self.subTest(short_value=short_value), patch.dict(os.environ, {'MCPCLI_LIVE_TOKEN': short_value}), \
                    contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(VERIFIER.main(['check-projects', '--output', str(short_out)]), 1)
            self.assertEqual(err.getvalue(), expected_short_msg)
            self.assertEqual(out.getvalue(), '')
            self.assertNotIn('[REDACTED]', err.getvalue())
            if short_value == 'abc1234':
                self.assertNotIn(short_value, err.getvalue())
            self.assertFalse(short_out.exists())

    def test_strict_json_refuses_nonstandard_numeric_constants(self):
        path = self.root / 'receipt.json'
        for constant in ('NaN', 'Infinity', '-Infinity'):
            with self.subTest(constant=constant):
                path.write_text(f'{{"nested": [{{"value": {constant}}}]}}', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, "receipt: invalid JSON constant " + repr(constant)):
                    VERIFIER.read_strict_json(path, 'receipt')

    def test_candidate_cli_requires_actor_and_refuses_dirty_source(self):
        fx = self.build_valid_fixture('strict-cli')
        output = fx['base'] / 'verified.json'
        command = self.candidate_command(fx, output)
        with contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as exit_error:
            VERIFIER.main(command)
        self.assertEqual(exit_error.exception.code, 2)
        self.assertIn('the following arguments are required: --expected-actor', error.getvalue())
        self.assertFalse(output.exists())

        with patch.object(VERIFIER, 'git_source_sha', return_value=SHA), patch.object(
            VERIFIER, 'source_changes', return_value=' M README.md',
        ), contextlib.redirect_stderr(io.StringIO()) as error, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(VERIFIER.main([*command, '--expected-actor', 'jpiquot']), 1)
        self.assertIn('Working tree has uncommitted changes', error.getvalue())
        self.assertEqual(out.getvalue(), '')
        self.assertFalse(output.exists())

    def test_candidate_clean_git_refuses_different_head_and_dirty_tree(self):
        fx = self.build_valid_fixture('strict-source')
        output = fx['base'] / 'verified.json'
        for head, changes, message in (
            (OTHER_SHA, '', 'Source SHA mismatch: git HEAD'),
            (SHA, '?? untracked.txt', 'Working tree has uncommitted changes'),
        ):
            with self.subTest(head=head, changes=changes), patch.object(
                VERIFIER, 'git_source_sha', return_value=head,
            ), patch.object(VERIFIER, 'source_changes', return_value=changes):
                with self.assertRaisesRegex(ValueError, message):
                    self.run_verify(fx, output, require_clean_git=True)
                self.assertFalse(output.exists())

    def test_clean_source_refuses_root_assume_unchanged_and_skip_worktree_paths(self):
        repo = self._prepare_fake_repo(self.root / 'hidden-source')
        self.init_git(repo)
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        readme = repo / 'README.md'
        readme.write_bytes(b'# Previously committed README\n')
        self.run_git(repo, 'add', '.')
        self.pin_builds_fixture(repo)
        self.run_git(repo, 'commit', '-qm', 'test: capture release source')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        fx = self.build_valid_fixture('hidden-source-candidate', source_sha=head)
        acceptance = json.loads(fx['acceptance'].read_bytes())

        for flag, path, changed_bytes in (
            ('assume-unchanged', readme, fx['readme'].read_bytes()),
            ('skip-worktree', timing, timing.read_bytes() + b'\n'),
        ):
            with self.subTest(flag=flag):
                original = path.read_bytes()
                relative = path.relative_to(repo).as_posix()
                self.run_git(repo, 'update-index', f'--{flag}', '--', relative)
                path.write_bytes(changed_bytes)
                self.assertEqual(product_packages.source_changes(cwd=repo), '')
                acceptance['timing_exception']['sha256'] = digest(timing)
                fx['acceptance'].write_text(json.dumps(acceptance), encoding='utf-8')
                output = fx['base'] / f'{flag}.json'
                readme_path = readme if path == readme else fx['readme']
                with self.assertRaisesRegex(ValueError, 'Release source checkout has assume-unchanged or skip-worktree paths'):
                    self.run_verify(fx, output, source_sha=head, readme_path=readme_path, require_clean_git=True, root=repo)
                self.assertFalse(output.exists())
                archive_output = fx['base'] / f'archive-checks-{flag}'
                with patch.object(VERIFIER, 'run_owned') as run:
                    with self.assertRaisesRegex(ValueError, 'Release source checkout has assume-unchanged or skip-worktree paths'):
                        VERIFIER.check_archives(
                            packages_dir=fx['packages_dir'], version=VERSION, source_sha=head,
                            release_manifest_path=fx['manifest'], output=archive_output, root=repo,
                        )
                    run.assert_not_called()
                self.assertFalse(archive_output.exists())
                path.write_bytes(original)
                self.run_git(repo, 'update-index', f'--no-{flag}', '--', relative)

    def test_strict_candidate_refuses_in_tree_output_and_rechecks_checkouts_after_msbuild(self):
        repo = self._prepare_fake_repo(self.root / 'msbuild-checkout')
        self.init_git(repo)
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        self.run_git(repo, 'add', 'README.md', 'src', VERIFIER.TIMING_PATH.as_posix())
        props = self.pin_builds_fixture(repo)
        self.run_git(repo, 'commit', '-qm', 'test: capture release source')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        fx = self.build_valid_fixture('msbuild-candidate', source_sha=head)
        options = dict(source_sha=head, root=repo, readme_path=repo / 'README.md', require_clean_git=True, check_projects=True)

        inside_output = repo / 'reports/verified.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING) as evaluate:
            with self.assertRaisesRegex(ValueError, 'Candidate verification output must be outside repository root'):
                self.run_verify(fx, inside_output, **options)
            evaluate.assert_not_called()
        self.assertFalse(inside_output.parent.exists())

        for path, message in (
            (repo / 'README.md', 'Working tree has uncommitted changes'),
            (props, 'Hexalith.Builds working tree has uncommitted changes'),
        ):
            with self.subTest(path=path):
                original = path.read_bytes()
                output = fx['base'] / 'verified.json'

                def mutate_after_msbuild(*, root):
                    self.assertEqual(root, repo)
                    path.write_bytes(original + b'\n')
                    return PROJECT_PACKAGING

                try:
                    with patch.object(VERIFIER, 'check_project_packaging', side_effect=mutate_after_msbuild) as evaluate:
                        with self.assertRaisesRegex(ValueError, message):
                            self.run_verify(fx, output, **options)
                        evaluate.assert_called_once_with(root=repo)
                    self.assertFalse(output.exists())
                finally:
                    path.write_bytes(original)

    def test_strict_candidate_binds_fresh_timing_to_its_committed_blob(self):
        repo = self.root / 'timing-source'
        self.init_git(repo)
        self.run_git(repo, 'config', 'core.autocrlf', 'true')
        shutil.copyfile(ROOT / '.gitattributes', repo / '.gitattributes')
        (repo / '.gitignore').write_text('ignored/\n', encoding='utf-8')
        fresh = {'elapsed_seconds': 420, 'first_time_operator': True, 'unassisted_success': True}
        measurement = 'docs/release/operator-setup-measurement.json'
        tracked = repo / measurement
        tracked.parent.mkdir(parents=True)
        tracked.write_text(json.dumps({**fresh, 'assistance': []}, indent=2) + '\n', encoding='utf-8', newline='\n')
        preserved_paths = (measurement, 'README.md', VERIFIER.TIMING_PATH.as_posix())
        for relative in preserved_paths[1:]:
            shutil.copyfile(ROOT / relative, repo / relative)
        expected_hashes = {relative: digest(repo / relative) for relative in preserved_paths}
        assisted = repo / 'assisted.json'
        assisted.write_text(json.dumps({**fresh, 'assistance': ['Observer suggested a command.']}), encoding='utf-8')
        self.run_git(repo, 'add', '.gitattributes', '.gitignore', 'assisted.json', *preserved_paths)
        self.run_git(repo, 'commit', '-qm', 'test: capture the release timing fixture')
        for relative in preserved_paths:
            (repo / relative).unlink()
        self.run_git(repo, 'checkout', '--', *preserved_paths)
        for relative, expected in expected_hashes.items():
            with self.subTest(relative=relative):
                self.assertEqual(digest(repo / relative), expected)
                self.assertNotIn(b'\r', (repo / relative).read_bytes())
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        fx = self.build_valid_fixture('strict-fresh', source_sha=head, readme_bytes=(repo / 'README.md').read_bytes())
        acceptance = json.loads(fx['acceptance'].read_bytes())
        ignored = repo / 'ignored/fresh.json'
        ignored.parent.mkdir()
        shutil.copyfile(tracked, ignored)

        def verify(reference: Path, output: Path):
            acceptance['timing_exception'] = {
                'status': 'superseded-by-fresh-measurement',
                'reference': reference.relative_to(repo).as_posix(),
                'sha256': digest(reference),
                **fresh,
            }
            fx['acceptance'].write_text(json.dumps(acceptance), encoding='utf-8')
            return self.run_verify(fx, output, source_sha=head, readme_path=repo / 'README.md', require_clean_git=True, root=repo)

        passed = verify(tracked, fx['base'] / 'commit-verified.json')
        self.assertEqual(passed['timing_exception']['sha256'], digest(tracked))
        for reference, message in (
            (ignored, 'must reference a regular file in the verified Git commit'),
            (assisted, 'records assistance'),
        ):
            with self.subTest(reference=reference):
                output = fx['base'] / 'refused.json'
                with self.assertRaisesRegex(ValueError, message):
                    verify(reference, output)
                self.assertFalse(output.exists())

        self.run_git(repo, 'update-index', '--assume-unchanged', measurement)
        tracked.write_text(json.dumps(fresh, indent=2), encoding='utf-8')
        self.assertEqual(self.run_git(repo, 'status', '--porcelain'), '')
        with self.assertRaisesRegex(ValueError, 'sha256 does not match the blob in the verified Git commit'):
            VERIFIER.validate_timing_exception({
                'status': 'superseded-by-fresh-measurement',
                'reference': tracked.relative_to(repo).as_posix(),
                'sha256': digest(tracked),
                **fresh,
            }, root=repo, source_sha=head)

    def test_existing_timing_exception_requires_a_regular_committed_file_without_symlink_ancestors(self):
        repo = self.root / 'accepted-timing-repo'
        self.init_git(repo)
        self.run_git(repo, 'commit', '--allow-empty', '-qm', 'test: empty source tree')
        empty_head = self.run_git(repo, 'rev-parse', 'HEAD')
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        original = TIMING_FILE.read_bytes()
        timing.write_bytes(original)
        claim = {
            'status': 'accepted-existing-exception', 'reference': VERIFIER.TIMING_PATH.as_posix(),
            'sha256': digest(timing), 'elapsed_seconds': 685,
            'first_time_operator': False, 'unassisted_success': False,
        }
        with self.assertRaisesRegex(ValueError, 'must reference a regular file in the verified Git commit'):
            VERIFIER.validate_timing_exception(claim, root=repo, source_sha=empty_head)

        self.run_git(repo, 'add', '--', VERIFIER.TIMING_PATH.as_posix())
        self.run_git(repo, 'commit', '-qm', 'test: capture the assisted timing record')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        self.assertEqual(VERIFIER.validate_timing_exception(claim, root=repo, source_sha=head), claim)

        timing.write_bytes(original + b'\n')
        with self.assertRaisesRegex(ValueError, 'sha256 does not match the blob in the verified Git commit'):
            VERIFIER.validate_timing_exception({**claim, 'sha256': digest(timing)}, root=repo, source_sha=head)

        timing.write_bytes(original)
        direct = timing.parent
        alias_target = direct.rename(repo / 'release-copy')
        direct.symlink_to(alias_target, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'must not traverse symlinks'):
            VERIFIER.validate_timing_exception(claim, root=repo, source_sha=head)

    def test_strict_candidate_binds_in_repo_readme_to_committed_git_blob(self):
        repo = self._prepare_fake_repo(self.root / 'readme-blob-repo', b'# Committed README\n')
        self.init_git(repo)
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        self.run_git(repo, 'add', 'README.md', 'src', VERIFIER.TIMING_PATH.as_posix())
        self.run_git(repo, 'commit', '-qm', 'test: commit README for blob binding')
        head = self.run_git(repo, 'rev-parse', 'HEAD')

        fx = self.build_valid_fixture('readme-blob', source_sha=head)
        # Positive case: archive README matches committed README.
        committed_readme = repo / 'README.md'
        committed_bytes = committed_readme.read_bytes()
        for pkg_id in product_packages.PAIR:
            fname = f'{pkg_id}.{VERSION}.nupkg'
            fx['final_packages'][fname] = make_nupkg(
                fx['packages_dir'] / fname, pkg_id, VERSION, head, committed_bytes, b'final-ci-build',
            )
        for key in ('validation', 'smoke', 'consumer', 'acceptance'):
            doc = json.loads(fx[key].read_text(encoding='utf-8'))
            doc['final_packages' if key == 'acceptance' else 'packages'] = fx['final_packages']
            if key == 'acceptance':
                doc['readme_sha256'] = digest(committed_readme)
            fx[key].write_text(json.dumps(doc), encoding='utf-8')
        ok_out = fx['base'] / 'ok.json'
        self.run_verify(fx, ok_out, source_sha=head, readme_path=committed_readme, require_clean_git=True, root=repo)
        self.assertTrue(ok_out.is_file())

        # Negative case 1: working-tree README diverges from committed blob (even if require_clean_source is bypassed).
        drifted_bytes = b'# Working tree README drift\n'
        committed_readme.write_bytes(drifted_bytes)
        for pkg_id in product_packages.PAIR:
            fname = f'{pkg_id}.{VERSION}.nupkg'
            fx['final_packages'][fname] = make_nupkg(
                fx['packages_dir'] / fname, pkg_id, VERSION, head, drifted_bytes, b'final-ci-build',
            )
        for key in ('validation', 'smoke', 'consumer', 'acceptance'):
            doc = json.loads(fx[key].read_text(encoding='utf-8'))
            doc['final_packages' if key == 'acceptance' else 'packages'] = fx['final_packages']
            if key == 'acceptance':
                doc['readme_sha256'] = digest(committed_readme)
            fx[key].write_text(json.dumps(doc), encoding='utf-8')
        drift_out = fx['base'] / 'drift.json'
        with patch.object(VERIFIER, 'require_clean_source'):
            with self.assertRaisesRegex(ValueError, 'Source README README.md sha256 does not match the blob in the verified Git commit'):
                self.run_verify(fx, drift_out, source_sha=head, readme_path=committed_readme, require_clean_git=True, root=repo)
        self.assertFalse(drift_out.exists())

        # Negative case 2: untracked README file inside repo not present in verified Git commit.
        untracked_readme = repo / 'untracked-README.md'
        untracked_readme.write_bytes(drifted_bytes)
        untracked_out = fx['base'] / 'untracked.json'
        with patch.object(VERIFIER, 'require_clean_source'):
            with self.assertRaisesRegex(ValueError, 'Source README untracked-README.md must be a regular file in the verified Git commit'):
                self.run_verify(fx, untracked_out, source_sha=head, readme_path=untracked_readme, require_clean_git=True, root=repo)
        self.assertFalse(untracked_out.exists())
        untracked_readme.unlink()

        # Negative case 3: check_archives refuses README working-tree drift from committed Git blob.
        archive_drift_out = fx['base'] / 'archive-readme-drift'
        with patch.object(VERIFIER, 'require_clean_source'), patch.object(VERIFIER, 'require_clean_builds'), \
                patch.object(VERIFIER, 'run_owned') as run:
            with self.assertRaisesRegex(ValueError, 'Source README README.md sha256 does not match the blob in the verified Git commit'):
                VERIFIER.check_archives(
                    packages_dir=fx['packages_dir'], version=VERSION, source_sha=head,
                    release_manifest_path=fx['manifest'], output=archive_drift_out, root=repo,
                )
            run.assert_not_called()
        self.assertFalse(archive_drift_out.exists())

        # Negative case 4: external readme_path outside repo root is refused when require_clean_git=True.
        committed_readme.write_bytes(committed_bytes)
        for pkg_id in product_packages.PAIR:
            fname = f'{pkg_id}.{VERSION}.nupkg'
            fx['final_packages'][fname] = make_nupkg(
                fx['packages_dir'] / fname, pkg_id, VERSION, head, committed_bytes, b'final-ci-build',
            )
        for key in ('validation', 'smoke', 'consumer', 'acceptance'):
            doc = json.loads(fx[key].read_text(encoding='utf-8'))
            doc['final_packages' if key == 'acceptance' else 'packages'] = fx['final_packages']
            if key == 'acceptance':
                doc['readme_sha256'] = digest(committed_readme)
            fx[key].write_text(json.dumps(doc), encoding='utf-8')
        external_readme = fx['base'] / 'external-README.md'
        external_readme.write_bytes(committed_bytes)
        external_out = fx['base'] / 'external-readme.json'
        with self.assertRaisesRegex(ValueError, 'must be inside repository root'):
            self.run_verify(fx, external_out, source_sha=head, readme_path=external_readme, require_clean_git=True, root=repo)
        self.assertFalse(external_out.exists())

        # Negative case 5: symlink ancestor inside repo root pointing to committed README is refused.
        link_dir = repo / 'readme-link-dir'
        link_dir.symlink_to(repo, target_is_directory=True)
        linked_out = fx['base'] / 'linked-ancestor-readme.json'
        with patch.object(VERIFIER, 'require_clean_source'):
            with self.assertRaisesRegex(ValueError, 'must not traverse symlinks'):
                self.run_verify(fx, linked_out, source_sha=head, readme_path=link_dir / 'README.md', require_clean_git=True, root=repo)
        self.assertFalse(linked_out.exists())

    def test_release_source_checks_use_the_original_commit_tree(self):
        repo = self._prepare_fake_repo(self.root / 'source-object')
        self.init_git(repo)
        readme = repo / 'README.md'
        original_readme = readme.read_bytes()
        self.run_git(repo, 'add', 'README.md', 'src')
        self.run_git(repo, 'commit', '-qm', 'test: capture original source')
        original = self.run_git(repo, 'rev-parse', 'HEAD')

        changed_readme = b'# Different fixture README\n'
        readme.write_bytes(changed_readme)
        self.run_git(repo, 'commit', '-qam', 'test: capture alternate source')
        alternate = self.run_git(repo, 'rev-parse', 'HEAD')
        self.run_git(repo, 'checkout', '-q', '--detach', original)
        self.run_git(repo, 'replace', original, alternate)

        self.assertEqual(readme.read_bytes(), original_readme)
        VERIFIER.require_clean_source(repo, original)
        self.assertEqual(VERIFIER._require_committed_readme(repo, original, readme), readme)

        readme.write_bytes(changed_readme)
        self.run_git(repo, 'add', 'README.md')
        with self.assertRaisesRegex(ValueError, 'clean release source is required'):
            VERIFIER.require_clean_source(repo, original)
        with self.assertRaisesRegex(ValueError, 'sha256 does not match the blob'):
            VERIFIER._require_committed_readme(repo, original, readme)

    def test_verified_readme_and_timing_hashes_use_the_original_blobs(self):
        repo = self._prepare_fake_repo(self.root / 'source-blobs')
        self.init_git(repo)
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        self.run_git(repo, 'add', 'README.md', 'src', VERIFIER.TIMING_PATH.as_posix())
        self.run_git(repo, 'commit', '-qm', 'test: capture committed release evidence')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        alternate = self.root / 'alternate-blob.txt'
        alternate.write_bytes(b'Different fixture bytes\n')
        replacement = self.run_git(repo, 'hash-object', '-w', str(alternate))
        for path in ('README.md', VERIFIER.TIMING_PATH.as_posix()):
            original = self.run_git(repo, 'rev-parse', f'{head}:{path}')
            self.run_git(repo, 'replace', original, replacement)

        readme = repo / 'README.md'
        self.assertEqual(VERIFIER._require_committed_readme(repo, head, readme), readme)
        claim = {
            'status': 'accepted-existing-exception', 'reference': VERIFIER.TIMING_PATH.as_posix(),
            'sha256': digest(timing), 'elapsed_seconds': 685,
            'first_time_operator': False, 'unassisted_success': False,
        }
        self.assertEqual(VERIFIER.validate_timing_exception(claim, root=repo, source_sha=head), claim)

    def test_strict_candidate_resolves_relative_readme_against_root_not_cwd(self):
        repo_readme_bytes = b'# Verified Repo README\n'
        other_readme_bytes = b'# Different README\n'
        repo = self._prepare_fake_repo(self.root / 'rel-readme-repo', repo_readme_bytes)
        self.init_git(repo)
        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        self.run_git(repo, 'add', 'README.md', 'src', VERIFIER.TIMING_PATH.as_posix())
        self.run_git(repo, 'commit', '-qm', 'test: commit README for relative path binding')
        head = self.run_git(repo, 'rev-parse', 'HEAD')

        self.assertFalse(Path.cwd().resolve().is_relative_to(repo.resolve()))

        # Positive: relative readme_path resolves against root, not CWD.
        fx_repo = self.build_valid_fixture('rel-readme-repo-match', source_sha=head, readme_bytes=repo_readme_bytes)
        ok_out = fx_repo['base'] / 'ok.json'
        self.run_verify(fx_repo, ok_out, source_sha=head, readme_path=Path('README.md'), require_clean_git=True, root=repo)
        self.assertTrue(ok_out.is_file())

        # Negative 1: archives matching a different README must fail inspect_final_archives.
        fx_other = self.build_valid_fixture('rel-readme-other-match', source_sha=head, readme_bytes=other_readme_bytes)
        bad_archive_out = fx_other['base'] / 'bad-archive.json'
        with self.assertRaisesRegex(ValueError, 'packed README.md differs from source README'):
            self.run_verify(
                fx_other, bad_archive_out, source_sha=head, readme_path=Path('README.md'),
                require_clean_git=True, root=repo,
            )
        self.assertFalse(bad_archive_out.exists())

        # Negative 2: archives matching root README but acceptance binding a different README must fail validate_central_acceptance.
        acc = json.loads(fx_repo['acceptance'].read_text(encoding='utf-8'))
        acc['readme_sha256'] = hashlib.sha256(other_readme_bytes).hexdigest()
        fx_repo['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        bad_acc_out = fx_repo['base'] / 'bad-acceptance.json'
        with self.assertRaisesRegex(ValueError, 'readme_sha256 does not match source README'):
            self.run_verify(
                fx_repo, bad_acc_out, source_sha=head, readme_path=Path('README.md'),
                require_clean_git=True, root=repo,
            )
        self.assertFalse(bad_acc_out.exists())

    def test_symlink_targets_refused_for_json_readme_and_consumer_log(self):
        fx = self.build_valid_fixture('symlink-targets')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())

        # 1. read_strict_json refuses a symlink pointing to a valid JSON file.
        valid_json = fx['base'] / 'valid-target.json'
        valid_json.write_text('{"ok": true}\n', encoding='utf-8')
        json_link = fx['base'] / 'linked-receipt.json'
        json_link.symlink_to(valid_json)
        self.assertEqual(VERIFIER.read_strict_json(valid_json, 'valid receipt')[0], {'ok': True})
        with self.assertRaisesRegex(ValueError, 'linked receipt: expected an existing regular file'):
            VERIFIER.read_strict_json(json_link, 'linked receipt')

        # 2. inspect_final_archives(readme_path=...) refuses a symlink pointing to the matching README.
        readme_link = fx['base'] / 'README-link.md'
        readme_link.symlink_to(fx['readme'])
        VERIFIER.inspect_final_archives(fx['packages_dir'], VERSION, SHA, readme_path=fx['readme'])
        with self.assertRaisesRegex(ValueError, 'Source README must be a regular file'):
            VERIFIER.inspect_final_archives(fx['packages_dir'], VERSION, SHA, readme_path=readme_link)

        # 3. check_archives refuses consumer/build.log when it is a symlink to a real MCPCLI001 log.
        real_log = fx['base'] / 'real-build.log'
        real_log.write_text('MissingDescriptionQuery.cs(2,1): warning MCPCLI001: blank\n', encoding='utf-8')
        archive_out = fx['base'] / 'symlink-consumer-log'

        def write_symlink_log(command, *, output, **_kwargs):
            script = command[1].name
            if script == 'validate-release-packages.py':
                shutil.copyfile(fx['validation'], Path(command[-1]))
            elif script == 'smoke-paired-tool.py':
                smoke_dir = Path(command[-1])
                smoke_dir.mkdir()
                smoke = json.loads(fx['smoke'].read_bytes())
                smoke['preparation_sha256'] = digest(Path(command[command.index('--prepared') + 1]))
                (smoke_dir / 'smoke.json').write_text(json.dumps(smoke), encoding='utf-8')
            elif script == 'smoke_bootstrap_consumer.py':
                cdir = Path(command[4])
                cdir.mkdir()
                (cdir / 'build.log').symlink_to(real_log)
                Path(output).with_suffix('.command.json').write_text('{"exitCode": 0}\n', encoding='utf-8')

        with patch.object(VERIFIER, 'require_clean_source'), patch.object(
            VERIFIER, 'require_clean_builds',
        ), patch.object(VERIFIER, '_require_committed_readme'), patch.object(
            VERIFIER, 'run_owned', side_effect=write_symlink_log,
        ):
            with self.assertRaisesRegex(ValueError, 'Consumer smoke build log is missing'):
                VERIFIER.check_archives(
                    packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                    release_manifest_path=fx['manifest'], output=archive_out, root=repo,
                )
        self.assertFalse((archive_out / 'consumer.json').exists())

    def test_strict_candidate_and_archive_checks_require_clean_builds_at_verified_gitlink(self):
        repo = self._prepare_fake_repo(self.root / 'strict-builds')
        self.init_git(repo)
        props = self.pin_builds_fixture(repo)
        checkout = props.parent
        pin = self.run_git(checkout, 'rev-parse', 'HEAD')
        props.write_text('<Project><PropertyGroup /></Project>\n', encoding='utf-8')
        self.run_git(checkout, 'commit', '-qam', 'test: change fixture build properties')

        timing = repo / VERIFIER.TIMING_PATH
        timing.parent.mkdir(parents=True)
        shutil.copyfile(TIMING_FILE, timing)
        self.run_git(repo, 'add', 'README.md', 'src', VERIFIER.TIMING_PATH.as_posix())
        self.run_git(repo, 'commit', '-qm', 'test: pin the direct fixture build checkout')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        fx = self.build_valid_fixture('strict-builds', source_sha=head)
        output = fx['base'] / 'verified.json'
        archive_output = fx['base'] / 'archive-checks'
        options = dict(source_sha=head, root=repo, readme_path=repo / 'README.md', require_clean_git=True, check_projects=True)

        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING) as evaluate, \
                patch.object(VERIFIER, 'run_owned') as run:
            def assert_refused(message):
                with self.assertRaisesRegex(ValueError, message):
                    self.run_verify(fx, output, **options)
                with self.assertRaisesRegex(ValueError, message):
                    VERIFIER.check_archives(
                        packages_dir=fx['packages_dir'], version=VERSION, source_sha=head,
                        release_manifest_path=fx['manifest'], output=archive_output, root=repo,
                    )
                evaluate.assert_not_called()
                run.assert_not_called()
                self.assertFalse(output.exists())
                self.assertFalse(archive_output.exists())

            with self.subTest(state='gitlink mismatch'):
                assert_refused('Hexalith.Builds HEAD .* does not match verified gitlink')

            self.run_git(checkout, 'checkout', '--quiet', '--detach', pin)
            props.write_text('<Project><PropertyGroup /></Project>\n', encoding='utf-8')
            with self.subTest(state='dirty tree'):
                assert_refused('Hexalith.Builds working tree has uncommitted changes')

            self.run_git(checkout, 'update-index', '--assume-unchanged', props.name)
            with self.subTest(state='assume-unchanged path'):
                assert_refused('Hexalith.Builds checkout has assume-unchanged')

            props.write_text('<Project />\n', encoding='utf-8')
            self.run_git(checkout, 'update-index', '--no-assume-unchanged', props.name)
            receipt = self.run_verify(fx, output, **options)
            self.assertEqual(receipt['project_packaging'], PROJECT_PACKAGING)
            evaluate.assert_called_once_with(root=repo)

    def test_require_clean_builds_refuses_uninitialized_symlinked_and_ordinary_checkout_paths(self):
        repo = self.root / 'builds-checkout-states'
        self.init_git(repo)
        checkout = repo / VERIFIER.BUILDS_PATH
        props = self.pin_builds_fixture(repo)
        self.run_git(repo, 'commit', '-qm', 'test: capture Builds gitlink')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        self.assertEqual(props.parent, checkout)
        moved = checkout.rename(self.root / 'moved-builds-checkout')

        with self.subTest(state='uninitialized empty directory'):
            checkout.mkdir()
            with self.assertRaisesRegex(ValueError, 'must be an initialized direct checkout'):
                VERIFIER.require_clean_builds(repo, head)
            checkout.rmdir()

        with self.subTest(state='symlinked checkout'):
            checkout.symlink_to(moved, target_is_directory=True)
            with patch.object(VERIFIER, 'git', wraps=VERIFIER.git) as read_git:
                with self.assertRaisesRegex(ValueError, 'must be an initialized direct checkout'):
                    VERIFIER.require_clean_builds(repo, head)
            read_git.assert_called_once_with(
                '--literal-pathspecs', 'ls-tree', '-z', head, '--', VERIFIER.BUILDS_PATH.as_posix(), cwd=repo,
            )
            checkout.unlink()

        with self.subTest(state='tracked directory without gitlink'):
            self.run_git(repo, 'update-index', '--force-remove', '--', VERIFIER.BUILDS_PATH.as_posix())
            checkout.mkdir()
            (checkout / props.name).write_bytes((moved / props.name).read_bytes())
            self.run_git(repo, 'add', '--', VERIFIER.BUILDS_PATH.as_posix())
            self.run_git(repo, 'commit', '-qm', 'test: use an ordinary directory instead of the gitlink')
            ordinary_head = self.run_git(repo, 'rev-parse', 'HEAD')
            with self.assertRaisesRegex(ValueError, 'must declare the direct references/Hexalith.Builds gitlink'):
                VERIFIER.require_clean_builds(repo, ordinary_head)

    def test_candidate_requires_the_manifest_and_its_package_paths(self):
        fx = self.build_valid_fixture('missing-manifest')
        output = fx['base'] / 'verified.json'
        original = fx['manifest'].read_text()
        fx['manifest'].unlink()
        with self.assertRaisesRegex(ValueError, 'release-manifest.json.*existing regular file'):
            self.run_verify(fx, output)
        detached = fx['base'] / 'release-manifest.json'
        detached.write_text(original, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'release-manifest.json.*existing regular package file'):
            self.run_verify(fx, output, release_manifest_path=detached)
        self.assertFalse(output.exists())

    def test_candidate_rejects_signed_archive_and_extra_manifest_entry(self):
        fx = self.build_valid_fixture('signed-final')
        output = fx['base'] / 'verified.json'
        with zipfile.ZipFile(fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg', 'a') as archive:
            archive.writestr('.signature.p7s', b'signature marker')
        with self.assertRaisesRegex(ValueError, 'original unsigned final archive'):
            self.run_verify(fx, output)
        self.assertFalse(output.exists())

        fx = self.build_valid_fixture('extra-entry')
        output = fx['base'] / 'verified.json'
        manifest = json.loads(fx['manifest'].read_text())
        manifest['packages'].append(None)
        VERIFIER.write_new(fx['base'] / 'release/extra-entry.json', manifest)
        with self.assertRaisesRegex(ValueError, 'packages must list exactly'):
            self.run_verify(fx, output, release_manifest_path=fx['base'] / 'release/extra-entry.json')
        self.assertFalse(output.exists())

    def test_ci_receipt_requires_mcpcli_identity_and_recorded_fixture_hashes(self):
        for index, (change, message) in enumerate((
            ({'repository': 'Other/Repository'}, 'repository must be'),
            ({'ci_fixture_packages': None}, 'differs from CI fixture prepared.json'),
            ({'ci_fixture_packages': {'wrong.nupkg': 'a' * 64}}, 'differs from CI fixture prepared.json'),
        )):
            fx = self.build_valid_fixture(f'invalid-ci-{index}')
            receipt = json.loads(fx['ci_receipt'].read_text())
            fx['ci_receipt'].write_text(json.dumps({**receipt, **change}), encoding='utf-8')
            output = fx['base'] / 'verified.json'
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                self.run_verify(fx, output)
            self.assertFalse(output.exists())

    def test_consumer_receipt_requires_central_compiler_evidence(self):
        for index, (field, value, message) in enumerate((
            ('exit_code', None, 'exit_code=0'),
            ('exit_code', False, 'exit_code=0'),
            ('warning_code', None, 'MCPCLI001'),
            ('compiler_sha256', 'bad', 'compiler_sha256'),
            ('command_sha256', 'bad', 'command_sha256'),
        )):
            fx = self.build_valid_fixture(f'invalid-consumer-{index}')
            receipt = json.loads(fx['consumer'].read_text())
            receipt[field] = value
            fx['consumer'].write_text(json.dumps(receipt), encoding='utf-8')
            output = fx['base'] / 'verified.json'
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, message):
                self.run_verify(fx, output)
            self.assertFalse(output.exists())

    def test_acceptance_requires_the_current_version_and_both_archives(self):
        fx = self.build_valid_fixture('wrong-acceptance-pair')
        acceptance = json.loads(fx['acceptance'].read_text())
        output = fx['base'] / 'verified.json'
        for changes, error in [
            ({'version': '3.0.0'}, 'version mismatch'),
            ({'final_packages': {'old.nupkg': 'a' * 64}}, 'final_packages must bind exact pair'),
        ]:
            fx['acceptance'].write_text(json.dumps({**acceptance, **changes}), encoding='utf-8')
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, error):
                self.run_verify(fx, output)
            self.assertFalse(output.exists())

    def test_candidate_checks_the_independently_confirmed_approver(self):
        fx = self.build_valid_fixture('confirmed-approver')
        output = fx['base'] / 'verified.json'

        with self.assertRaisesRegex(ValueError, 'does not match expected actor'):
            self.run_verify(fx, output, expected_actor='another-maintainer')
        self.assertFalse(output.exists())

        receipt = self.run_verify(fx, output, expected_actor='jpiquot')
        self.assertEqual(receipt['approved_by'], 'jpiquot')

        mixed_expected_output = fx['base'] / 'verified-mixed-expected.json'
        mixed_expected_receipt = self.run_verify(fx, mixed_expected_output, expected_actor='JPiquot')
        self.assertEqual(mixed_expected_receipt['approved_by'], 'jpiquot')

        fx_mixed_actor = self.build_valid_fixture('confirmed-approver-mixed-case')
        acc = json.loads(fx_mixed_actor['acceptance'].read_text())
        acc['approved_by'] = 'JPiquot'
        fx_mixed_actor['acceptance'].write_text(json.dumps(acc), encoding='utf-8')
        mixed_actor_output = fx_mixed_actor['base'] / 'verified.json'
        mixed_actor_receipt = self.run_verify(fx_mixed_actor, mixed_actor_output, expected_actor='jpiquot')
        self.assertEqual(mixed_actor_receipt['approved_by'], 'JPiquot')

    def test_release_commands_protect_supplied_and_manifest_package_directories(self):
        fx = self.build_valid_fixture('protected-packages')
        repo = self._prepare_fake_repo(fx['base'])
        manifest_packages = fx['packages_dir']
        supplied_packages = fx['base'] / 'copied-packages'
        shutil.copytree(manifest_packages, supplied_packages)
        candidate_path = fx['base'] / 'candidate.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value=PROJECT_PACKAGING):
            self.run_verify(fx, candidate_path, check_projects=True)
        publication_path = fx['base'] / 'publication.json'
        publication_path.write_text(json.dumps(publication_inventory(fx)), encoding='utf-8')

        def check(output):
            VERIFIER.check_archives(
                packages_dir=supplied_packages, version=VERSION, source_sha=SHA,
                release_manifest_path=fx['manifest'], output=output, root=repo,
            )

        def verify(output):
            self.run_verify(fx, output, packages_dir=supplied_packages)

        def published(output):
            VERIFIER.verify_published(
                publication_path=publication_path, packages_dir=supplied_packages,
                source_sha=SHA, version=VERSION, output=output, candidate_receipt_path=candidate_path,
            )

        for directory, message, commands in (
            (supplied_packages, 'outside packages directory', (check, verify, published)),
            (manifest_packages, 'outside release-manifest packages directory', (check, verify)),
        ):
            alias = fx['base'] / f'{directory.name}-alias'
            alias.symlink_to(directory, target_is_directory=True)
            for command in commands:
                with self.subTest(directory=directory, command=command.__name__), \
                        patch.object(VERIFIER, 'require_clean_source'), \
                        patch.object(VERIFIER, 'require_clean_builds'), \
                        patch.object(VERIFIER, 'run_owned') as run:
                    with self.assertRaisesRegex(ValueError, message):
                        command(alias / 'new-output/receipt.json')
                    run.assert_not_called()
                    for packages in (supplied_packages, manifest_packages):
                        self.assertEqual(product_packages.packages(packages, VERSION), fx['final_packages'])

    def test_check_archives_guards_prerequisites_output_location_and_consumer_evidence(self):
        self.enterContext(patch.object(VERIFIER, 'require_clean_builds'))
        self.enterContext(patch.object(VERIFIER, '_require_visible_index'))
        self.enterContext(patch.object(VERIFIER, '_require_committed_readme'))
        fx = self.build_valid_fixture('check-archives')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
        output = fx['base'] / 'archive-checks'
        options = dict(packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                       release_manifest_path=fx['manifest'], output=output, root=repo)

        with patch.object(VERIFIER, 'git_source_sha', return_value=OTHER_SHA):
            with self.assertRaisesRegex(ValueError, 'Source SHA mismatch'):
                VERIFIER.check_archives(**options)
        with patch.object(VERIFIER, 'git_source_sha', return_value=SHA), patch.object(
                VERIFIER, 'source_changes', return_value=' M README.md'):
            with self.assertRaisesRegex(ValueError, 'uncommitted changes'):
                VERIFIER.check_archives(**options)
        self.assertFalse(output.exists())

        # Refuse --output inside repo root before creating output directory.
        inside_output = repo / 'inside-evidence'
        with patch.object(VERIFIER, 'require_clean_source'):
            with self.assertRaisesRegex(ValueError, 'outside repository root'):
                VERIFIER.check_archives(**{**options, 'output': inside_output})
        self.assertFalse(inside_output.exists())

        # Fail fast if Release build outputs are missing before creating output directory.
        for missing_rel in VERIFIER.BUILD_PREREQUISITE_PATHS:
            target = repo / missing_rel
            saved = target.read_bytes()
            target.unlink()
            try:
                with patch.object(VERIFIER, 'require_clean_source'):
                    with self.assertRaisesRegex(ValueError, 'dotnet restore Hexalith.McpCli.slnx'):
                        VERIFIER.check_archives(**options)
                self.assertFalse(output.exists())
            finally:
                target.write_bytes(saved)

        canary = 'synthetic-release-evidence-canary'

        def write_probe_evidence(command, *, output, mode='passed', **_kwargs):
            script = command[1].name
            if script == 'validate-release-packages.py' and mode != 'missing-validation':
                validation = json.loads(fx['validation'].read_bytes())
                if mode == 'invalid-validation':
                    validation['phase'] = 'bootstrap'
                Path(command[-1]).write_text(json.dumps(validation), encoding='utf-8')
            elif script == 'smoke-paired-tool.py' and mode != 'missing-smoke':
                smoke_dir = Path(command[-1])
                smoke_dir.mkdir()
                smoke = json.loads(fx['smoke'].read_bytes())
                smoke['preparation_sha256'] = (
                    '0' * 64 if mode == 'wrong-smoke-prep'
                    else digest(Path(command[command.index('--prepared') + 1]))
                )
                if mode == 'invalid-smoke':
                    smoke['status'] = 'failed'
                (smoke_dir / 'smoke.json').write_text(json.dumps(smoke), encoding='utf-8')
            elif script == 'smoke_bootstrap_consumer.py':
                cdir = Path(command[4])
                cdir.mkdir()
                if mode != 'missing-log':
                    log = '0 Warning(s)\n' if mode == 'no-warning' else 'warning MCPCLI001\n'
                    if mode == 'credential':
                        log += f'Bearer {canary}\n'
                    (cdir / 'build.log').write_text(log, encoding='utf-8')
                if mode != 'missing-cmd':
                    Path(output).with_suffix('.command.json').write_text(
                        json.dumps({'exitCode': 1 if mode == 'nonzero-cmd' else 0}), encoding='utf-8',
                    )

        with patch.object(VERIFIER, 'git_source_sha', return_value=SHA), patch.object(
                VERIFIER, 'source_changes', return_value=''), patch.object(
                VERIFIER, 'run_owned', side_effect=write_probe_evidence) as run:
            expected_env = {key: value for key, value in os.environ.items() if not is_credential_variable(key)}
            VERIFIER.check_archives(**options)
        prepared_path = output / 'final-prepared.json'
        staging = fx['packages_dir']
        self.assertEqual(run.call_args_list, [
            call(
                [sys.executable, repo / 'scripts/validate-release-packages.py', staging, VERSION, 'paired',
                 '--source-sha', SHA, '--output', output / 'validation.json'],
                cwd=repo, output=output / 'validate', timeout=300,
                environment=expected_env, redaction_environment=os.environ,
            ),
            call(
                [sys.executable, repo / 'scripts/smoke-paired-tool.py', '--staging', staging,
                 '--prepared', prepared_path, '--preparation-sha256', digest(prepared_path), '--output', output / 'smoke'],
                cwd=repo, output=output / 'tool-check', timeout=900,
                environment=expected_env, redaction_environment=os.environ,
            ),
            call(
                [sys.executable, repo / 'scripts/smoke_bootstrap_consumer.py', VERSION, staging, output / 'consumer'],
                cwd=repo, output=output / 'consumer-check', timeout=300,
                environment=expected_env, redaction_environment=os.environ,
            ),
        ])
        parsed_validator = []
        original_parse_args = argparse.ArgumentParser.parse_args

        def capture_validator_args(parser_self, *args, **kwargs):
            parsed_validator.append(original_parse_args(parser_self, *args, **kwargs))
            raise SystemExit(0)

        with self.subTest(parser=VALIDATE_PACKAGES.__name__), \
                patch.object(sys, 'argv', list(map(str, run.call_args_list[0].args[0][1:]))), \
                patch.object(argparse.ArgumentParser, 'parse_args', new=capture_validator_args):
            with self.assertRaises(SystemExit) as exited:
                VALIDATE_PACKAGES.main()
            self.assertEqual(exited.exception.code, 0)
        self.assertEqual(len(parsed_validator), 1)
        self.assertEqual(vars(parsed_validator[0]), {
            'staging': staging,
            'version': VERSION,
            'phase': 'paired',
            'source_sha': SHA,
            'output': output / 'validation.json',
        })
        for check, smoke_module, parsed_args, parsed_kwargs in (
            (run.call_args_list[1], TOOL_SMOKE, (staging, prepared_path, output / 'smoke'),
             {'expected_sha256': digest(prepared_path)}),
            (run.call_args_list[2], CONSUMER_SMOKE, (VERSION, str(staging), output / 'consumer'), {}),
        ):
            with self.subTest(parser=smoke_module.__name__), \
                    patch.object(sys, 'argv', list(map(str, check.args[0][1:]))), \
                    patch.object(smoke_module, 'smoke', return_value=0) as smoke:
                self.assertEqual(smoke_module.main(), 0)
                smoke.assert_called_once_with(*parsed_args, **parsed_kwargs)
        consumer, _ = VERIFIER.validate_consumer_receipt(output / 'consumer.json', SHA, VERSION, fx['final_packages'])
        prepared = product_packages.check_prepared(staging, prepared_path)
        self.assertEqual(consumer['packages'], fx['final_packages'])
        self.assertEqual(consumer['compiler_sha256'], digest(output / 'consumer/build.log'))
        self.assertEqual(consumer['command_sha256'], digest(output / 'consumer-check.command.json'))
        self.assertEqual(prepared, {
            'schema': 'mcpcli-paired-preparation/v1', 'source_sha': SHA, 'version': VERSION,
            'tool_version': f'{VERSION}+{SHA}', 'packages': fx['final_packages'],
        })

        # Refuse incomplete probe evidence and a raw log containing a credential.
        for mode, pattern in (
            ('missing-validation', 'validator receipt: expected an existing regular file.*validation.json'),
            ('missing-smoke', 'tool smoke receipt: expected an existing regular file.*smoke.json'),
            ('invalid-validation', 'Validator receipt must record phase=paired'),
            ('invalid-smoke', 'Tool smoke receipt must be a passing mcpcli-paired-smoke/v1 document'),
            ('wrong-smoke-prep', 'preparation_sha256 does not match final-prepared.json'),
            ('missing-log', 'build log is missing'),
            ('no-warning', 'does not contain MCPCLI001'),
            ('credential', 'build log contains a credential'),
            ('missing-cmd', 'consumer command receipt'),
            ('nonzero-cmd', 'exitCode=0'),
        ):
            out_case = fx['base'] / f'consumer-case-{mode}'
            with self.subTest(mode=mode), patch.object(VERIFIER, 'require_clean_source'), patch.object(
                    VERIFIER, 'run_owned', side_effect=lambda *args, **kwargs: write_probe_evidence(
                        *args, mode=mode, **kwargs,
                    )):
                with self.assertRaisesRegex(ValueError, pattern) as error:
                    VERIFIER.check_archives(**{**options, 'output': out_case})
                self.assertNotIn(canary, str(error.exception))
            self.assertFalse((out_case / 'consumer.json').exists())

        supplied = fx['base'] / 'supplied'
        shutil.copytree(fx['packages_dir'], supplied)
        for target, diagnostic in (
            (fx['manifest'], r'release-manifest.json bytes changed'),
            (fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg',
             r'release-manifest.json packages directory: final package digest mismatch'),
        ):
            with self.subTest(mutated=target.name):
                original = target.read_bytes()
                out_case = fx['base'] / f'mutated-{target.name}'

                def mutate_after_consumer(command, **kwargs):
                    write_probe_evidence(command, **kwargs)
                    if command[1].name == 'smoke_bootstrap_consumer.py':
                        target.write_bytes(original + b'\n')

                try:
                    with patch.object(VERIFIER, 'require_clean_source'), patch.object(
                            VERIFIER, 'run_owned', side_effect=mutate_after_consumer):
                        with self.assertRaisesRegex(ValueError, diagnostic):
                            VERIFIER.check_archives(**{**options, 'packages_dir': supplied, 'output': out_case})
                    self.assertFalse((out_case / 'consumer.json').exists())
                finally:
                    target.write_bytes(original)

    def test_check_archives_scrubs_ambient_credentials_and_refuses_short_credentials(self):
        self.enterContext(patch.object(VERIFIER, 'require_clean_source'))
        self.enterContext(patch.object(VERIFIER, 'require_clean_builds'))
        self.enterContext(patch.object(VERIFIER, '_require_committed_readme'))
        fx = self.build_valid_fixture('scrub-env')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
        output = fx['base'] / 'archive-checks-scrubbed'
        captured_envs = []

        def capture_probe(command, *, output, environment=None, redaction_environment=None, **_kwargs):
            captured_envs.append((
                command[1].name,
                environment,
                dict(redaction_environment) if redaction_environment is not None else None,
            ))
            script = command[1].name
            if script == 'validate-release-packages.py':
                shutil.copyfile(fx['validation'], Path(command[-1]))
            elif script == 'smoke-paired-tool.py':
                smoke_dir = Path(command[-1])
                smoke_dir.mkdir()
                smoke = json.loads(fx['smoke'].read_bytes())
                smoke['preparation_sha256'] = digest(Path(command[command.index('--prepared') + 1]))
                (smoke_dir / 'smoke.json').write_text(json.dumps(smoke), encoding='utf-8')
            elif script == 'smoke_bootstrap_consumer.py':
                cdir = Path(command[4])
                cdir.mkdir()
                (cdir / 'build.log').write_text('warning MCPCLI001\n', encoding='utf-8')
                Path(output).with_suffix('.command.json').write_text('{"exitCode": 0}\n', encoding='utf-8')

        ambient = {
            'GH_TOKEN': 'synthetic-gh-credential-value',
            'NUGET_API_KEY': 'synthetic-nuget-api-key-value',
            'AZURE_CLIENT_SECRET': 'synthetic-azure-secret-value',
            'CHECK_ARCHIVES_KEEP': 'kept',
        }
        with patch.dict(os.environ, ambient), patch.object(VERIFIER, 'run_owned', side_effect=capture_probe):
            VERIFIER.check_archives(
                packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                release_manifest_path=fx['manifest'], output=output, root=repo,
            )
        self.assertEqual(
            [name for name, _, _ in captured_envs],
            ['validate-release-packages.py', 'smoke-paired-tool.py', 'smoke_bootstrap_consumer.py'],
        )
        for name, env, redaction_env in captured_envs:
            with self.subTest(script=name):
                self.assertIsInstance(env, dict)
                self.assertEqual(env.get('CHECK_ARCHIVES_KEEP'), 'kept')
                for secret_key in ('GH_TOKEN', 'NUGET_API_KEY', 'AZURE_CLIENT_SECRET'):
                    self.assertNotIn(secret_key, env)
                    self.assertEqual(redaction_env.get(secret_key), ambient[secret_key])
                self.assertFalse(any(is_credential_variable(key) for key in env))

        # End-to-end check with real product_process.run: children never receive ambient credentials,
        # while retained probe stdout/stderr files still redact ambient credential values.
        scripts_dir = repo / 'scripts'
        scripts_dir.mkdir(exist_ok=True)
        canary_value = ambient['GH_TOKEN']
        (scripts_dir / 'validate-release-packages.py').write_text(
            'import os, pathlib, shutil, sys\n'
            'if any(k in os.environ for k in ("GH_TOKEN", "NUGET_API_KEY", "AZURE_CLIENT_SECRET")): sys.exit(9)\n'
            f'print("val-out " + {canary_value!r})\n'
            f'print("val-err " + {canary_value!r}, file=sys.stderr)\n'
            f'shutil.copyfile({str(fx["validation"])!r}, sys.argv[sys.argv.index("--output") + 1])\n',
            encoding='utf-8',
        )
        (scripts_dir / 'smoke-paired-tool.py').write_text(
            'import hashlib, json, os, pathlib, sys\n'
            'if any(k in os.environ for k in ("GH_TOKEN", "NUGET_API_KEY", "AZURE_CLIENT_SECRET")): sys.exit(9)\n'
            f'print("smoke-out " + {canary_value!r})\n'
            f'print("smoke-err " + {canary_value!r}, file=sys.stderr)\n'
            'out = pathlib.Path(sys.argv[sys.argv.index("--output") + 1])\n'
            'out.mkdir(parents=True)\n'
            'prep = pathlib.Path(sys.argv[sys.argv.index("--prepared") + 1])\n'
            f'doc = json.loads(pathlib.Path({str(fx["smoke"])!r}).read_text(encoding="utf-8"))\n'
            'doc["preparation_sha256"] = hashlib.sha256(prep.read_bytes()).hexdigest()\n'
            '(out / "smoke.json").write_text(json.dumps(doc), encoding="utf-8")\n',
            encoding='utf-8',
        )
        (scripts_dir / 'smoke_bootstrap_consumer.py').write_text(
            'import os, pathlib, sys\n'
            'if any(k in os.environ for k in ("GH_TOKEN", "NUGET_API_KEY", "AZURE_CLIENT_SECRET")): sys.exit(9)\n'
            f'print("cons-out " + {canary_value!r})\n'
            f'print("cons-err " + {canary_value!r}, file=sys.stderr)\n'
            'out = pathlib.Path(sys.argv[3])\n'
            'out.mkdir(parents=True)\n'
            '(out / "build.log").write_text("warning MCPCLI001\\n", encoding="utf-8")\n',
            encoding='utf-8',
        )
        real_out = fx['base'] / 'archive-checks-real-redaction'
        with patch.dict(os.environ, ambient):
            VERIFIER.check_archives(
                packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                release_manifest_path=fx['manifest'], output=real_out, root=repo,
            )
        self.assertTrue((real_out / 'consumer.json').is_file())
        for stem in ('validate', 'tool-check', 'consumer-check'):
            for suffix in ('.stdout.txt', '.stderr.txt'):
                text = (real_out / f'{stem}{suffix}').read_text(encoding='utf-8')
                self.assertIn('[REDACTED]', text, f'{stem}{suffix}')
                self.assertNotIn(canary_value, text, f'{stem}{suffix}')

        short_output = fx['base'] / 'archive-checks-short-cred'
        with patch.dict(os.environ, {'MCPCLI_LIVE_TOKEN': 'eight'}), patch.object(
            VERIFIER, 'inspect_final_archives', return_value=(fx['final_packages'], {'sha256': '0' * 64}),
        ), patch.object(VERIFIER, 'run_owned') as run:
            with self.assertRaises(ShortEvidenceCredentialError):
                VERIFIER.check_archives(
                    packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                    release_manifest_path=fx['manifest'], output=short_output, root=repo,
                )
            run.assert_not_called()
        self.assertFalse(short_output.exists())

    def test_check_archives_refuses_mutation_after_consumer_or_failed_check(self):
        self.enterContext(patch.object(VERIFIER, 'require_clean_builds'))
        self.enterContext(patch.object(VERIFIER, '_require_committed_readme'))
        fx = self.build_valid_fixture('mutating-consumer')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
        output = fx['base'] / 'archive-checks'
        options = dict(packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                       release_manifest_path=fx['manifest'], output=output, root=repo)
        original_digest = fx['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg']
        mutated_digest = hashlib.sha256(b'mutated').hexdigest()

        def mutate_after_smoke(command, **_kwargs):
            if command[1].name == 'smoke_bootstrap_consumer.py':
                path = fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg'
                path.write_bytes(b'mutated')

        with patch.object(VERIFIER, 'require_clean_source'), patch.object(
                VERIFIER, 'run_owned', side_effect=mutate_after_smoke):
            with self.assertRaisesRegex(
                ValueError,
                rf'archive checks: final package digest mismatch.*expected {original_digest}, found {mutated_digest!r}',
            ):
                VERIFIER.check_archives(**options)
        self.assertFalse((output / 'consumer.json').exists())

        fx = self.build_valid_fixture('failed-consumer')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
        output = fx['base'] / 'archive-checks'
        options.update(packages_dir=fx['packages_dir'], release_manifest_path=fx['manifest'],
                       output=output, root=repo)
        failure = subprocess.CalledProcessError(1, 'consumer')
        with patch.object(VERIFIER, 'require_clean_source'), patch.object(
                VERIFIER, 'run_owned', side_effect=(None, None, failure)):
            with self.assertRaises(subprocess.CalledProcessError):
                VERIFIER.check_archives(**options)
        self.assertFalse((output / 'consumer.json').exists())

    def test_check_archives_refuses_modified_or_symlinked_final_prepared(self):
        self.enterContext(patch.object(VERIFIER, 'require_clean_source'))
        self.enterContext(patch.object(VERIFIER, 'require_clean_builds'))
        self.enterContext(patch.object(VERIFIER, '_require_committed_readme'))

        for mode in ('modified-in-place', 'symlink-replaced', 'modified-before-seal'):
            with self.subTest(mode=mode):
                fx = self.build_valid_fixture(f'prepared-{mode}')
                repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
                output = fx['base'] / 'archive-checks'
                external_copy = fx['base'] / 'external-prepared.json'

                def tamper_prepared(command, *, output, **_kwargs):
                    script = command[1].name
                    if script == 'validate-release-packages.py':
                        shutil.copyfile(fx['validation'], Path(command[-1]))
                    elif script == 'smoke-paired-tool.py':
                        prepared_arg = Path(command[command.index('--prepared') + 1])
                        if mode == 'modified-in-place':
                            doc = json.loads(prepared_arg.read_text(encoding='utf-8'))
                            doc['tool_version'] = VERSION
                            prepared_arg.write_text(json.dumps(doc), encoding='utf-8')
                        elif mode == 'symlink-replaced':
                            external_copy.write_bytes(prepared_arg.read_bytes())
                            prepared_arg.unlink()
                            prepared_arg.symlink_to(external_copy)
                        smoke_dir = Path(command[-1])
                        smoke_dir.mkdir()
                        smoke = json.loads(fx['smoke'].read_bytes())
                        smoke['preparation_sha256'] = digest(prepared_arg)
                        (smoke_dir / 'smoke.json').write_text(json.dumps(smoke), encoding='utf-8')
                    elif script == 'smoke_bootstrap_consumer.py':
                        cdir = Path(command[4])
                        cdir.mkdir()
                        (cdir / 'build.log').write_text('warning MCPCLI001\n', encoding='utf-8')
                        Path(output).with_suffix('.command.json').write_text('{"exitCode": 0}\n', encoding='utf-8')

                read_strict_json = VERIFIER.read_strict_json

                def tamper_after_consumer_receipt(path, label):
                    snapshot = read_strict_json(path, label)
                    if mode == 'modified-before-seal' and label == 'consumer command receipt':
                        prepared_arg = output / 'final-prepared.json'
                        prepared_arg.write_bytes(prepared_arg.read_bytes() + b' ')
                    return snapshot

                with patch.object(VERIFIER, 'run_owned', side_effect=tamper_prepared), \
                        patch.object(VERIFIER, 'read_strict_json', side_effect=tamper_after_consumer_receipt):
                    with self.assertRaisesRegex(ValueError, r'final-prepared\.json changed during archive checks\.'):
                        VERIFIER.check_archives(
                            packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                            release_manifest_path=fx['manifest'], output=output, root=repo,
                        )
                self.assertFalse((output / 'consumer.json').exists())

    def test_check_archives_refuses_changed_preparation_before_starting_children(self):
        fx = self.build_valid_fixture('prepared-changed-on-create')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
        output = fx['base'] / 'archive-checks'

        def write_changed_preparation(path, payload):
            self.assertEqual('final-prepared.json', path.name)
            product_packages.write_new(path, {**payload, 'tool_version': VERSION})

        with patch.object(VERIFIER, 'require_clean_source'), patch.object(VERIFIER, 'require_clean_builds'), \
                patch.object(VERIFIER, '_require_committed_readme'), \
                patch.object(VERIFIER, 'write_new', side_effect=write_changed_preparation), \
                patch.object(VERIFIER, 'run_owned') as run:
            with self.assertRaisesRegex(ValueError, r'final-prepared\.json changed before archive checks\.'):
                VERIFIER.check_archives(
                    packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                    release_manifest_path=fx['manifest'], output=output, root=repo,
                )
            run.assert_not_called()
        self.assertFalse((output / 'consumer.json').exists())

    def test_check_archives_refuses_source_dirtied_by_smoke(self):
        self.enterContext(patch.object(VERIFIER, 'require_clean_builds'))
        self.enterContext(patch.object(VERIFIER, '_require_visible_index'))
        self.enterContext(patch.object(VERIFIER, '_require_committed_readme'))
        fx = self.build_valid_fixture('smoke-dirties-source')
        repo = self._prepare_fake_repo(fx['base'], fx['readme'].read_bytes())
        output = fx['base'] / 'archive-checks'
        dirtied = repo / 'leftover.txt'

        def run_check(command, **kwargs):
            if command[1].name == 'smoke-paired-tool.py':
                dirtied.write_text('smoke residue', encoding='utf-8')
            if command[1].name == 'smoke_bootstrap_consumer.py':
                consumer_dir = Path(command[4])
                consumer_dir.mkdir()
                (consumer_dir / 'build.log').write_text('warning MCPCLI001\n', encoding='utf-8')
                Path(kwargs['output']).with_suffix('.command.json').write_text('{"exitCode":0}', encoding='utf-8')

        def changes(*, cwd):
            self.assertEqual(cwd, repo)
            return '?? leftover.txt' if dirtied.exists() else ''

        with patch.object(VERIFIER, 'git_source_sha', return_value=SHA), patch.object(
            VERIFIER, 'source_changes', side_effect=changes,
        ), patch.object(VERIFIER, 'run_owned', side_effect=run_check):
            with self.assertRaisesRegex(ValueError, 'Working tree has uncommitted changes'):
                VERIFIER.check_archives(
                    packages_dir=fx['packages_dir'], version=VERSION, source_sha=SHA,
                    release_manifest_path=fx['manifest'], output=output, root=repo,
                )
        self.assertTrue(dirtied.exists())
        self.assertFalse((output / 'consumer.json').exists())

    def test_check_archives_refuses_builds_dirtied_by_smoke(self):
        repo = self._prepare_fake_repo(self.root / 'smoke-dirties-builds')
        self.init_git(repo)
        self.run_git(repo, 'add', 'README.md', 'src')
        props = self.pin_builds_fixture(repo)
        self.run_git(repo, 'commit', '-qm', 'test: pin Builds for archive checks')
        head = self.run_git(repo, 'rev-parse', 'HEAD')
        fx = self.build_valid_fixture('smoke-dirties-builds', source_sha=head)
        output = fx['base'] / 'archive-checks'

        def run_check(command, **kwargs):
            if command[1].name == 'smoke-paired-tool.py':
                props.write_text('<Project><PropertyGroup /></Project>\n', encoding='utf-8')
            if command[1].name == 'smoke_bootstrap_consumer.py':
                consumer_dir = Path(command[4])
                consumer_dir.mkdir()
                shutil.copyfile(fx['consumer_log'], consumer_dir / 'build.log')
                shutil.copyfile(fx['consumer_command'], Path(kwargs['output']).with_suffix('.command.json'))

        with patch.object(VERIFIER, 'run_owned', side_effect=run_check):
            with self.assertRaisesRegex(ValueError, 'Hexalith.Builds working tree has uncommitted changes'):
                VERIFIER.check_archives(
                    packages_dir=fx['packages_dir'], version=VERSION, source_sha=head,
                    release_manifest_path=fx['manifest'], output=output, root=repo,
                )
        self.assertEqual(product_packages.source_changes(cwd=repo), '')
        self.assertTrue((output / 'consumer/build.log').is_file())
        self.assertFalse((output / 'consumer.json').exists())

    def test_check_project_packaging_enforces_flags_booleans_cross_targeting_and_manifest(self):
        manifest_root = self.root / 'proj-check'
        (manifest_root / 'tools').mkdir(parents=True)
        (manifest_root / 'tools/release-packages.json').write_text(
            (ROOT / 'tools/release-packages.json').read_text(encoding='utf-8'), encoding='utf-8'
        )
        solution = manifest_root / 'Hexalith.McpCli.slnx'
        solution.write_text(
            '<Solution>'
            '<Project Path="src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj" />'
            '<Project Path="src/Hexalith.McpCli/Hexalith.McpCli.csproj" />'
            '<Project Path="src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj" />'
            '</Solution>',
            encoding='utf-8',
        )
        for rel_proj in (
            'src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj',
            'src/Hexalith.McpCli/Hexalith.McpCli.csproj',
            'src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj',
        ):
            proj_file = manifest_root / rel_proj
            proj_file.parent.mkdir(parents=True, exist_ok=True)
            proj_file.write_text('<Project />\n', encoding='utf-8')

        seen_calls = []

        def fake_msbuild(props_by_project):
            def runner(argv, **kwargs):
                seen_calls.append((argv, kwargs))
                proj = Path(argv[2]).relative_to(manifest_root).as_posix()
                fw = next((arg.split('=', 1)[1] for arg in argv if arg.startswith('-p:TargetFramework=')), None)
                entry = props_by_project[(proj, fw)] if (proj, fw) in props_by_project else props_by_project[proj]
                return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({'Properties': entry}), stderr='')
            return runner

        good = {
            'src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj': {
                'IsPackable': 'true', 'PackageId': 'Hexalith.McpCli.Abstractions',
                'HexalithVerifyPublishedPackage': 'true', 'IsTestProject': 'false',
                'TargetFramework': 'net11.0', 'TargetFrameworks': '', 'IsCrossTargetingBuild': 'false',
            },
            'src/Hexalith.McpCli/Hexalith.McpCli.csproj': {
                'IsPackable': 'true', 'PackageId': 'Hexalith.McpCli',
                'HexalithVerifyPublishedPackage': 'true', 'IsTestProject': 'false',
                'TargetFramework': 'net11.0', 'TargetFrameworks': '', 'IsCrossTargetingBuild': 'false',
            },
            'src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj': {
                'IsPackable': 'false', 'PackageId': 'Hexalith.McpCli.Core',
                'HexalithVerifyPublishedPackage': '', 'IsTestProject': 'false',
                'TargetFramework': 'net11.0', 'TargetFrameworks': '', 'IsCrossTargetingBuild': 'false',
            },
        }
        with patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(good)):
            evaluated = VERIFIER.check_project_packaging(root=manifest_root)
        self.assertEqual(len(evaluated), 3)
        for argv, kwargs in seen_calls:
            self.assertIn('-noAutoResponse', argv)
            self.assertIn('-p:UseHexalithProjectReferences=false', argv)
            self.assertIn('-p:ContinuousIntegrationBuild=true', argv)
            self.assertEqual(kwargs.get('timeout'), 120)

        tool_project = 'src/Hexalith.McpCli/Hexalith.McpCli.csproj'
        core_project = 'src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj'
        for project, field, value, message in (
            (core_project, 'IsPackable', 'true', 'Non-manifest project.*IsPackable=false'),
            (core_project, 'HexalithVerifyPublishedPackage', 'true', 'Non-manifest project.*must not set HexalithVerifyPublishedPackage=true'),
            (core_project, 'IsCrossTargetingBuild', 'true', 'cross-targeting project is missing TargetFrameworks'),
            (tool_project, 'HexalithVerifyPublishedPackage', 'false', 'Manifest project.*must set HexalithVerifyPublishedPackage=true'),
            (tool_project, 'IsPackable', 'yes', 'invalid MSBuild boolean'),
            (tool_project, 'IsPackable', 'false', 'must be a packable non-test project'),
            (tool_project, 'IsTestProject', 'true', 'must be a packable non-test project'),
            (tool_project, 'PackageId', 'Wrong.Id', 'must be a packable non-test project with PackageId=Hexalith.McpCli'),
        ):
            invalid = {**good, project: {**good[project], field: value}}
            with self.subTest(project=project, field=field, value=value), \
                    patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(invalid)), \
                    self.assertRaisesRegex(ValueError, message):
                VERIFIER.check_project_packaging(root=manifest_root)

        # TargetFrameworks implies inner evaluations even with IsCrossTargetingBuild=false.
        for cross_targeting, change, message in (
            ('true', {'IsPackable': 'true'}, 'release packaging identities differ across target frameworks'),
            ('false', {'IsPackable': 'true'}, 'release packaging identities differ across target frameworks'),
            ('true', {'HexalithVerifyPublishedPackage': 'true'}, 'HexalithVerifyPublishedPackage differs across target frameworks'),
        ):
            core = good[core_project]
            cross = {
                **good,
                core_project: {**core, 'IsCrossTargetingBuild': cross_targeting, 'TargetFrameworks': 'net10.0;net11.0'},
                (core_project, 'net10.0'): {**core, 'TargetFramework': 'net10.0'},
                (core_project, 'net11.0'): {**core, **change},
            }
            with self.subTest(cross_targeting=cross_targeting, change=change), \
                    patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(cross)), \
                    self.assertRaisesRegex(ValueError, message):
                VERIFIER.check_project_packaging(root=manifest_root)

        solution.write_text(solution.read_text(encoding='utf-8').replace(f'<Project Path="{tool_project}" />', ''),
                            encoding='utf-8')
        with patch.object(VERIFIER.subprocess, 'run') as msbuild:
            with self.assertRaisesRegex(ValueError, 'Manifest projects missing from.*Hexalith.McpCli.csproj'):
                VERIFIER.check_project_packaging(root=manifest_root)
            msbuild.assert_not_called()

    def test_check_project_packaging_normalizes_nested_solution_membership(self):
        repo = self.root / 'nested-solution-repo'
        (repo / 'tools').mkdir(parents=True)
        shutil.copyfile(ROOT / 'tools/release-packages.json', repo / 'tools/release-packages.json')
        solution = repo / 'nested/Nested.slnx'
        solution.parent.mkdir()
        for rel_proj in PROJECT_PACKAGING:
            proj_file = repo / rel_proj
            proj_file.parent.mkdir(parents=True, exist_ok=True)
            proj_file.write_text('<Project />\n', encoding='utf-8')
        memberships = [f'../{path}' for path in PROJECT_PACKAGING]

        def write_solution(paths):
            entries = ''.join(f'<Project Path="{path}" />' for path in paths)
            solution.write_text(f'<Solution>{entries}</Solution>', encoding='utf-8')

        def evaluate(_root, path, _props):
            return PROJECT_PACKAGING[path]

        relative_solution = solution.relative_to(repo).as_posix()
        write_solution(memberships)
        with patch.object(VERIFIER, '_evaluate_msbuild_properties', side_effect=evaluate):
            self.assertEqual(VERIFIER.check_project_packaging(root=repo, solution=relative_solution), PROJECT_PACKAGING)

        symlink = repo / 'escaped.csproj'
        symlink.symlink_to(self.root / 'outside.csproj')
        internal_file_link = repo / 'internal-link.csproj'
        internal_file_link.symlink_to(repo / next(iter(PROJECT_PACKAGING)))
        internal_dir_link = repo / 'link-dir'
        internal_dir_link.symlink_to((repo / next(iter(PROJECT_PACKAGING))).parent, target_is_directory=True)
        not_a_dir = repo / 'not-a-dir'
        not_a_dir.write_text('file', encoding='utf-8')
        helper_dir = repo / 'src/Helper'
        helper_dir.mkdir(parents=True, exist_ok=True)
        (helper_dir / 'Helper.fsproj').write_text('<Project />\n', encoding='utf-8')
        (helper_dir / 'Helper.CSPROJ').write_text('<Project />\n', encoding='utf-8')
        first_project = next(iter(PROJECT_PACKAGING))
        linked_target_name = Path(first_project).name
        for path, message in (
            (memberships[0].replace('../src/', '../src/./'), 'lists duplicate project'),
            ('../../outside.csproj', 'project is outside repository root'),
            (f'../../{repo.name}/{first_project}', 'project is outside repository root'),
            ('../escaped.csproj', 'project is outside repository root'),
            ('', 'empty project path'),
            ('   ', 'empty project path'),
            ('.', 'existing regular file'),
            ('../src', 'existing regular file'),
            (f'{memberships[0]}/', 'existing regular file'),
            ('../src/Missing/Missing.csproj', 'existing regular file'),
            ('../src/Helper/Helper.fsproj', 'must be a .csproj file'),
            ('../src/Helper/Helper.CSPROJ', 'must be a .csproj file'),
            ('../internal-link.csproj', 'project must not traverse symlinks'),
            (f'../link-dir/{linked_target_name}', 'project must not traverse symlinks'),
            (f'../link-dir/../{first_project}', 'project must not traverse symlinks'),
            (f'../nonexistent/../{first_project}', 'traverses non-directory path'),
            (f'../not-a-dir/../{first_project}', 'traverses non-directory path'),
        ):
            with self.subTest(path=path), patch.object(VERIFIER, '_evaluate_msbuild_properties') as msbuild:
                write_solution([*memberships, path])
                with self.assertRaisesRegex(ValueError, message):
                    VERIFIER.check_project_packaging(root=repo, solution=relative_solution)
                msbuild.assert_not_called()

    def test_check_projects_cli_refuses_external_and_symlinked_solutions(self):
        repo = self.root / 'repo'
        (repo / 'tools').mkdir(parents=True)
        shutil.copyfile(ROOT / 'tools/release-packages.json', repo / VERIFIER.MANIFEST_PATH)
        for rel_proj in PROJECT_PACKAGING:
            proj_file = repo / rel_proj
            proj_file.parent.mkdir(parents=True, exist_ok=True)
            proj_file.write_text('<Project />\n', encoding='utf-8')
        solution = repo / 'nested/Release.slnx'
        solution.parent.mkdir()
        entries = ''.join(f'<Project Path="{(repo.resolve() / path).as_posix()}" />' for path in PROJECT_PACKAGING)
        solution.write_text(f'<Solution>{entries}</Solution>', encoding='utf-8')
        outside = self.root / 'outside.slnx'
        shutil.copyfile(solution, outside)
        (repo / 'linked.slnx').symlink_to(solution)
        (repo / 'linked-dir').symlink_to(solution.parent, target_is_directory=True)

        with patch.object(VERIFIER, '_evaluate_msbuild_properties', side_effect=lambda _root, path, _props: PROJECT_PACKAGING[path]):
            for allowed in (solution.as_posix(), 'nested/Release.slnx'):
                with self.subTest(solution=allowed):
                    self.assertEqual(VERIFIER.check_project_packaging(root=repo, solution=allowed), PROJECT_PACKAGING)
            # Valid absolute solution path when root itself sits beneath a symlinked ancestor directory.
            root_parent_alias = self.root / 'symlinked-parent'
            root_parent_alias.symlink_to(repo.parent, target_is_directory=True)
            aliased_root = root_parent_alias / repo.name
            self.assertEqual(
                VERIFIER.check_project_packaging(root=aliased_root, solution=solution.resolve().as_posix()),
                PROJECT_PACKAGING,
            )

        output = self.root / 'project-packaging.json'
        check_project_packaging = VERIFIER.check_project_packaging
        for unsafe, message in (
            (outside.as_posix(), 'outside repository root'),
            ('../outside.slnx', 'outside repository root'),
            ('nested/../nested/Release.slnx', 'must not contain parent directory segments'),
            ('../repo/nested/Release.slnx', 'must not contain parent directory segments'),
            ('linked.slnx', 'must not traverse symlinks'),
            ('linked-dir/Release.slnx', 'must not traverse symlinks'),
            ('', 'non-empty regular file path'),
            ('.', 'existing regular file'),
            ('nested', 'existing regular file'),
            ('nested/Release.slnx/', 'existing regular file'),
            ('missing.slnx', 'existing regular file'),
        ):
            with self.subTest(solution=unsafe), patch.object(
                VERIFIER, 'check_project_packaging', side_effect=lambda **kwargs: check_project_packaging(root=repo, **kwargs),
            ), patch.object(VERIFIER, '_evaluate_msbuild_properties') as msbuild, contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(VERIFIER.main(['check-projects', '--solution', unsafe, '--output', str(output)]), 1)
                self.assertIn(message, error.getvalue())
                msbuild.assert_not_called()
                self.assertFalse(output.exists())

    def test_check_project_packaging_refuses_duplicate_keys_in_package_manifest(self):
        repo = self.root / 'repo'
        (repo / 'tools').mkdir(parents=True)
        manifest = (ROOT / VERIFIER.MANIFEST_PATH).read_text(encoding='utf-8')
        (repo / VERIFIER.MANIFEST_PATH).write_text('{"packages": [],' + manifest.lstrip()[1:], encoding='utf-8')
        shutil.copyfile(ROOT / 'Hexalith.McpCli.slnx', repo / 'Hexalith.McpCli.slnx')
        with patch.object(VERIFIER, '_evaluate_msbuild_properties') as msbuild:
            with self.assertRaisesRegex(ValueError, "release-packages.json.*duplicate JSON key 'packages'"):
                VERIFIER.check_project_packaging(root=repo)
            msbuild.assert_not_called()

    def test_real_solution_project_packaging_matches_manifest_pair(self):
        evaluated = VERIFIER.check_project_packaging(root=ROOT)
        packable = sorted(
            props['PackageId'] for props in evaluated.values() if props['IsPackable'] == 'true'
        )
        self.assertEqual(packable, ['Hexalith.McpCli', 'Hexalith.McpCli.Abstractions'])
        for rel_path, props in evaluated.items():
            if props['IsPackable'] == 'true':
                self.assertEqual(props['HexalithVerifyPublishedPackage'], 'true', rel_path)
            else:
                self.assertEqual(props['HexalithVerifyPublishedPackage'], 'false', rel_path)

    def test_check_project_packaging_refuses_a_project_shared_by_both_manifest_entries(self):
        repo = self.root / 'repo'
        (repo / 'tools').mkdir(parents=True)
        manifest = json.loads((ROOT / VERIFIER.MANIFEST_PATH).read_bytes())
        abstractions, tool = manifest['packages']
        abstractions['project'] = tool['project']
        (repo / VERIFIER.MANIFEST_PATH).write_text(json.dumps(manifest), encoding='utf-8')
        (repo / 'Hexalith.McpCli.slnx').write_text(
            f'<Solution><Project Path="{tool["project"]}" /></Solution>', encoding='utf-8',
        )
        with patch.object(VERIFIER, '_evaluate_msbuild_properties', return_value=PROJECT_PACKAGING[tool['project']]) as msbuild:
            with self.assertRaisesRegex(ValueError, 'release-packages.json.*distinct project'):
                VERIFIER.check_project_packaging(root=repo)
            msbuild.assert_not_called()


if __name__ == '__main__':
    unittest.main()
