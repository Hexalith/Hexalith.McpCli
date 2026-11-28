"""Removal-sensitive unit tests for scripts/verify-central-release.py."""

import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from product_packages import ROOT, digest

VERIFIER = importlib.import_module('verify-central-release')
SHA = 'a' * 40
OTHER_SHA = 'b' * 40
VERSION = '3.0.1'
TIMING_FILE = ROOT / 'docs/release/operator-setup-timing-exception.json'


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
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr(f'{package_id}.nuspec', nuspec)
        if readme is not None:
            archive.writestr('README.md', readme)
        archive.writestr('content/marker.bin', extra_payload)
    return digest(path)


class CentralReleaseVerifierTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = datetime.now(timezone.utc)
        self.ci_completed = self.now - timedelta(minutes=15)
        self.decided_at = self.now - timedelta(minutes=5)

    def build_valid_fixture(self, name: str = 'valid'):
        base = self.root / name
        packages_dir = base / 'release/packages'
        packages_dir.mkdir(parents=True)
        ci_dir = base / 'ci/packages'
        ci_dir.mkdir(parents=True)
        readme = base / 'README.md'
        readme_bytes = b'# Hexalith.McpCli\n'
        readme.write_bytes(readme_bytes)

        final_packages = {}
        ci_packages = {}
        for pkg_id in ('Hexalith.McpCli.Abstractions', 'Hexalith.McpCli'):
            fname = f'{pkg_id}.{VERSION}.nupkg'
            final_packages[fname] = make_nupkg(packages_dir / fname, pkg_id, VERSION, SHA, readme_bytes, b'final-ci-build')
            ci_fname = f'{pkg_id}.3.0.0.nupkg'
            ci_packages[ci_fname] = make_nupkg(ci_dir / ci_fname, pkg_id, '3.0.0', SHA, readme_bytes, b'ci-fixture-only')

        manifest_path = base / 'release/release-manifest.json'
        manifest_path.write_text(json.dumps({
            'sha': SHA,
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
            'source_sha': SHA,
            'version': '3.0.0',
            'tool_version': '3.0.0',
            'packages': ci_packages,
        }), encoding='utf-8')

        ci_receipt = base / 'ci-receipt.json'
        ci_receipt.write_text(json.dumps({
            'schema': 'mcpcli-central-ci-receipt/v1',
            'repository': 'Hexalith/Hexalith.McpCli',
            'source_sha': SHA,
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
            'source_sha': SHA,
            'version': VERSION,
            'packages': final_packages,
        }), encoding='utf-8')

        smoke = base / 'smoke.json'
        smoke.write_text(json.dumps({
            'schema': 'mcpcli-paired-smoke/v1',
            'status': 'passed',
            'os': 'Linux',
            'source_sha': SHA,
            'version': VERSION,
            'packages': final_packages,
            'preparation_sha256': '4' * 64,
            'checks': sorted(VERIFIER.REQUIRED_SMOKE_CHECKS),
            'discovery': {
                'modules.json': '1' * 64,
                'mcp-tools.json': '2' * 64,
                'mcp-modules.json': '3' * 64,
            },
        }), encoding='utf-8')

        consumer = base / 'consumer.json'
        consumer.write_text(json.dumps({
            'schema': 'mcpcli-central-consumer/v1',
            'status': 'passed',
            'source_sha': SHA,
            'version': VERSION,
            'packages': final_packages,
            'exit_code': 0,
            'warning_code': 'MCPCLI001',
            'compiler_sha256': '5' * 64,
            'command_sha256': '6' * 64,
        }), encoding='utf-8')

        acceptance = base / 'acceptance.json'
        acceptance.write_text(json.dumps({
            'schema': 'mcpcli-central-release-acceptance/v1',
            'decision': 'approved',
            'version': VERSION,
            'source_sha': SHA,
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
            'consumer': consumer,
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
        target = fx['packages_dir'] / f'Hexalith.McpCli.{VERSION}.nupkg'
        make_nupkg(target, 'Hexalith.McpCli', VERSION, SHA, fx['readme'].read_bytes(), b'tampered-bytes')
        output = fx['base'] / 'verified.json'
        with self.assertRaisesRegex(ValueError, rf'Hexalith\.McpCli\.{VERSION}\.nupkg'):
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
        with self.assertRaisesRegex(ValueError, 'Fixture hash rejected'):
            self.run_verify(fx2, fx2['base'] / 'out.json')

    def test_invalid_or_missing_acceptance_and_bypass_attempts_are_rejected(self):
        fx = self.build_valid_fixture('missing-acc')
        fx['acceptance'].unlink()
        with self.assertRaisesRegex(ValueError, 'central acceptance'):
            self.run_verify(fx, fx['base'] / 'out.json')

        for actor in ('github-actions[bot]', 'dependabot[bot]', 'github-actions', 'release-bot', 'release_bot', 'copilot', 'copilot-swe'):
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

        # Reject float 685.0, int 0 (for False), extra keys, and tampered tracked file.
        for label, bad in (
            ('float-elapsed', {**valid_accepted, 'elapsed_seconds': 685.0}),
            ('int-zero-first', {**valid_accepted, 'first_time_operator': 0}),
            ('int-zero-unassisted', {**valid_accepted, 'unassisted_success': 0}),
            ('extra-key', {**valid_accepted, 'extra': True}),
            ('bmad-ref', {**valid_accepted, 'reference': '_bmad-output/implementation-artifacts/evidence/story-4-17/timing-attempts.json'}),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                VERIFIER.validate_timing_exception(bad, root=repo)

        tampered_doc = json.loads(tracked.read_text(encoding='utf-8'))
        tampered_doc['attempts'][0]['elapsedSeconds'] = 685.0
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

    def test_smoke_ci_prepared_and_ci_receipt_strict_schema_and_types(self):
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

    def test_readme_parity_and_missing_readme_path_and_manifest_none_and_recursion(self):
        # acceptance with readme_sha256 fails closed when readme_path is omitted.
        fx = self.build_valid_fixture('readme-omitted')
        with self.assertRaisesRegex(ValueError, 'requires --readme'):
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

        with patch.object(VERIFIER, 'validate_central_acceptance', side_effect=mutate_during_acceptance):
            with self.assertRaisesRegex(
                ValueError,
                rf'candidate archives: final package digest mismatch.*expected {original_digest}, found {mutated_digest!r}',
            ):
                self.run_verify(fx_mut, fx_mut['base'] / 'out.json')

    def test_verify_published_separates_signed_hashes_and_enforces_payload_and_candidate_guards(self):
        fx = self.build_valid_fixture('pub-valid')
        acceptance = json.loads(fx['acceptance'].read_text())
        acceptance.update(release_run_id=99999, artifact_digest='sha256:' + 'd' * 64)
        fx['acceptance'].write_text(json.dumps(acceptance), encoding='utf-8')
        cand_out = fx['base'] / 'candidate.json'
        self.run_verify(fx, cand_out)

        pub_doc = {
            'schema': 'hexalith.package-publication.v1',
            'repository': 'Hexalith/Hexalith.McpCli',
            'sha': SHA,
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
                for pkg_id in ('Hexalith.McpCli', 'Hexalith.McpCli.Abstractions')
            ],
        }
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
        self.assertEqual(set(receipt['signed_public_packages']), set(fx['final_packages']))
        self.assertNotEqual(receipt['signed_public_packages'], receipt['final_packages'])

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

        # Reject signed archiveSha256 equal to unsigned final_packages or CI fixture hash.
        for label, bad_sha, pattern in (
            ('equals-final', fx['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg'], 'equals the unsigned final archive hash'),
            ('equals-fixture', fx['ci_packages']['Hexalith.McpCli.3.0.0.nupkg'], 'matches a CI fixture hash'),
        ):
            inv = json.loads(json.dumps(pub_doc))
            inv['packages'][0]['archiveSha256'] = bad_sha
            pub_path.write_text(json.dumps(inv), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=fx['base'] / f'pub-{label}.json', candidate_receipt_path=cand_out,
                )

        # Candidate receipt guards: non_publishing, signed_public_packages, ci_fixture_packages, release_run_id=True.
        cand_orig = json.loads(cand_out.read_text(encoding='utf-8'))
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        for label, mutate_cand, pub_override, pattern in (
            ('non-publishing-false', lambda c: c.__setitem__('non_publishing', False), {}, 'non_publishing=true'),
            ('non-empty-signed', lambda c: c.__setitem__('signed_public_packages', {'a': '1' * 64}), {}, 'empty signed_public_packages'),
            ('missing-ci-fixtures', lambda c: c.pop('ci_fixture_packages'), {}, 'non-empty ci_fixture_packages'),
            ('overlapping-ci-fixtures', lambda c: c['ci_fixture_packages'].__setitem__('Hexalith.McpCli.3.0.0.nupkg', fx['final_packages'][f'Hexalith.McpCli.{VERSION}.nupkg']), {}, 'overlaps final_packages'),
            ('bool-release-run-id', lambda c: c.__setitem__('release_run_id', True), {'artifactRun': 1}, 'artifactRun differs'),
        ):
            bad_cand = fx['base'] / f'cand-{label}.json'
            c = json.loads(json.dumps(cand_orig))
            mutate_cand(c)
            bad_cand.write_text(json.dumps(c), encoding='utf-8')
            pub_path.write_text(json.dumps({**pub_doc, **pub_override}), encoding='utf-8')
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, pattern):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=fx['base'] / f'pub-cand-{label}.json', candidate_receipt_path=bad_cand,
                )

        # Inventory identity/metadata mismatches.
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        for field, value in (
            ('repository', 'Other/Repository'),
            ('artifactRun', 1),
            ('artifactDigest', 'sha256:' + '1' * 64),
            ('sha', OTHER_SHA),
            ('version', '9.9.9'),
        ):
            pub_path.write_text(json.dumps({**pub_doc, field: value}), encoding='utf-8')
            bad_out = fx['base'] / f'pub-bad-{field}.json'
            with self.subTest(field=field), self.assertRaises(ValueError):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=bad_out, candidate_receipt_path=cand_out,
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

        with patch.object(VERIFIER, 'payload_map_from_nupkg', side_effect=mutate_on_last_payload):
            with self.assertRaisesRegex(ValueError, 'published verification archives: final package digest mismatch'):
                VERIFIER.verify_published(
                    publication_path=pub_path, packages_dir=fx['packages_dir'], source_sha=SHA,
                    version=VERSION, output=fx['base'] / 'pub-post-mutate.json', candidate_receipt_path=cand_out,
                )

    def test_cli_dispatches_all_subcommands_and_refuses_credentials(self):
        fx = self.build_valid_fixture('cli')
        out_ok = fx['base'] / 'cli-ok.json'
        code = VERIFIER.main([
            'verify-candidate',
            '--packages-dir', str(fx['packages_dir']),
            '--version', VERSION,
            '--source-sha', SHA,
            '--validation', str(fx['validation']),
            '--smoke', str(fx['smoke']),
            '--consumer', str(fx['consumer']),
            '--ci-receipt', str(fx['ci_receipt']),
            '--acceptance', str(fx['acceptance']),
            '--release-manifest', str(fx['manifest']),
            '--ci-prepared', str(fx['ci_prepared']),
            '--readme', str(fx['readme']),
            '--output', str(out_ok),
        ])
        self.assertEqual(code, 0)
        self.assertTrue(out_ok.is_file())

        # verify-candidate with --require-clean-git and --check-projects flags.
        out_flags = fx['base'] / 'cli-flags.json'
        with patch.object(VERIFIER, 'git_source_sha', return_value=SHA), \
                patch.object(VERIFIER, 'source_changes', return_value=''), \
                patch.object(VERIFIER, 'check_project_packaging', return_value={'p': {'IsPackable': 'true'}}):
            code_flags = VERIFIER.main([
                'verify-candidate',
                '--packages-dir', str(fx['packages_dir']),
                '--version', VERSION,
                '--source-sha', SHA,
                '--validation', str(fx['validation']),
                '--smoke', str(fx['smoke']),
                '--consumer', str(fx['consumer']),
                '--ci-receipt', str(fx['ci_receipt']),
                '--acceptance', str(fx['acceptance']),
                '--release-manifest', str(fx['manifest']),
                '--ci-prepared', str(fx['ci_prepared']),
                '--readme', str(fx['readme']),
                '--require-clean-git',
                '--check-projects',
                '--output', str(out_flags),
            ])
        self.assertEqual(code_flags, 0)
        self.assertIn('project_packaging', json.loads(out_flags.read_text(encoding='utf-8')))

        # verify-candidate failure path.
        out_bad = fx['base'] / 'cli-bad.json'
        with contextlib.redirect_stderr(io.StringIO()):
            code_bad = VERIFIER.main([
                'verify-candidate',
                '--packages-dir', str(fx['packages_dir']),
                '--version', VERSION,
                '--source-sha', OTHER_SHA,
                '--validation', str(fx['validation']),
                '--smoke', str(fx['smoke']),
                '--consumer', str(fx['consumer']),
                '--ci-receipt', str(fx['ci_receipt']),
                '--acceptance', str(fx['acceptance']),
                '--release-manifest', str(fx['manifest']),
                '--ci-prepared', str(fx['ci_prepared']),
                '--output', str(out_bad),
            ])
        self.assertEqual(code_bad, 1)
        self.assertFalse(out_bad.exists())

        # verify-published CLI pass and fail.
        pub_doc = {
            'schema': 'hexalith.package-publication.v1',
            'repository': 'Hexalith/Hexalith.McpCli',
            'sha': SHA,
            'version': VERSION,
            'artifactRun': 99999,
            'artifactId': 88888,
            'artifactDigest': 'sha256:' + 'd' * 64,
            'packages': [
                {
                    'id': pkg_id,
                    'archiveSha256': hashlib.sha256(f'cli-signed-{pkg_id}'.encode()).hexdigest(),
                    'files': VERIFIER.payload_map_from_nupkg(fx['packages_dir'] / f'{pkg_id}.{VERSION}.nupkg'),
                }
                for pkg_id in ('Hexalith.McpCli', 'Hexalith.McpCli.Abstractions')
            ],
        }
        pub_path = fx['base'] / 'pub.json'
        pub_path.write_text(json.dumps(pub_doc), encoding='utf-8')
        pub_out = fx['base'] / 'cli-pub-ok.json'
        self.assertEqual(VERIFIER.main([
            'verify-published', '--publication', str(pub_path), '--packages-dir', str(fx['packages_dir']),
            '--version', VERSION, '--source-sha', SHA, '--candidate-receipt', str(out_ok),
            '--readme', str(fx['readme']), '--output', str(pub_out),
        ]), 0)
        self.assertTrue(pub_out.is_file())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(VERIFIER.main([
                'verify-published', '--publication', str(pub_path), '--packages-dir', str(fx['packages_dir']),
                '--version', VERSION, '--source-sha', OTHER_SHA, '--candidate-receipt', str(out_ok),
                '--output', str(fx['base'] / 'cli-pub-bad.json'),
            ]), 1)

        # check-projects CLI refuses existing output BEFORE calling check_project_packaging.
        existing = fx['base'] / 'existing-proj.json'
        existing.write_text('{}', encoding='utf-8')
        with patch.object(VERIFIER, 'check_project_packaging') as check_proj, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(VERIFIER.main(['check-projects', '--output', str(existing)]), 1)
            check_proj.assert_not_called()

        new_proj_out = fx['base'] / 'proj-out.json'
        with patch.object(VERIFIER, 'check_project_packaging', return_value={'a': {'IsPackable': 'true'}}):
            self.assertEqual(VERIFIER.main(['check-projects', '--output', str(new_proj_out)]), 0)
        self.assertEqual(json.loads(new_proj_out.read_text(encoding='utf-8'))['status'], 'passed')

        # check-archives CLI dispatch.
        with patch.object(VERIFIER, 'check_archives') as mock_check_archives:
            self.assertEqual(VERIFIER.main([
                'check-archives', '--packages-dir', str(fx['packages_dir']), '--version', VERSION,
                '--source-sha', SHA, '--release-manifest', str(fx['manifest']), '--output', str(fx['base'] / 'ca-out'),
            ]), 0)
            mock_check_archives.assert_called_once()

        # Credential inside JSON refused; short ambient credential refused without echoing token.
        leaked = fx['base'] / 'leaked.json'
        leaked.write_text(json.dumps({'token': 'Bearer secret-canary-value-123456'}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'contains a credential'):
            VERIFIER.read_strict_json(leaked, 'leaked')

        short_out = fx['base'] / 'short-cred-out.json'
        with patch.dict(os.environ, {'MCPCLI_LIVE_TOKEN': 'abc1234'}), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(VERIFIER.main(['check-projects', '--output', str(short_out)]), 1)
        self.assertIn('at least eight characters', err.getvalue())
        self.assertNotIn('abc1234', err.getvalue())
        self.assertFalse(short_out.exists())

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

    def test_consumer_receipt_supports_central_and_paired_schemas(self):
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

        # Valid mcpcli-paired-consumer/v1 schema and missing hash refusals.
        fx = self.build_valid_fixture('paired-consumer')
        paired_doc = {
            'schema': 'mcpcli-paired-consumer/v1',
            'status': 'passed',
            'source_sha': SHA,
            'version': VERSION,
            'packages': fx['final_packages'],
            'compiler_sha256': 'a' * 64,
            'command_sha256': 'b' * 64,
        }
        fx['consumer'].write_text(json.dumps(paired_doc), encoding='utf-8')
        self.run_verify(fx, fx['base'] / 'paired-ok.json')

        for missing_key in ('compiler_sha256', 'command_sha256'):
            bad = {k: v for k, v in paired_doc.items() if k != missing_key}
            fx['consumer'].write_text(json.dumps(bad), encoding='utf-8')
            with self.subTest(missing_key=missing_key), self.assertRaisesRegex(ValueError, missing_key):
                self.run_verify(fx, fx['base'] / f'paired-bad-{missing_key}.json')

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

    def test_check_archives_guards_prerequisites_output_location_and_consumer_evidence(self):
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

        def write_consumer_outputs(command, **kwargs):
            if command[1].name == 'smoke_bootstrap_consumer.py':
                cdir = Path(command[4])
                cdir.mkdir(parents=True, exist_ok=True)
                (cdir / 'build.log').write_text('MissingDescriptionQuery.cs(2,1): warning MCPCLI001: blank\n', encoding='utf-8')
                Path(kwargs['output']).with_suffix('.command.json').write_text(json.dumps({'exitCode': 0}), encoding='utf-8')

        with patch.object(VERIFIER, 'git_source_sha', return_value=SHA), patch.object(
                VERIFIER, 'source_changes', return_value=''), patch.object(
                VERIFIER, 'run_owned', side_effect=write_consumer_outputs) as run:
            VERIFIER.check_archives(**options)
        self.assertEqual([call.args[0][1].name for call in run.call_args_list],
                         ['validate-release-packages.py', 'smoke-paired-tool.py', 'smoke_bootstrap_consumer.py'])
        for call in run.call_args_list:
            self.assertIn(fx['packages_dir'], call.args[0])
        consumer = json.loads((output / 'consumer.json').read_text())
        prepared = json.loads((output / 'final-prepared.json').read_text())
        self.assertEqual(consumer['packages'], fx['final_packages'])
        self.assertEqual(consumer['compiler_sha256'], digest(output / 'consumer/build.log'))
        self.assertEqual(consumer['command_sha256'], digest(output / 'consumer-check.command.json'))
        self.assertEqual(prepared['packages'], fx['final_packages'])
        self.assertEqual(prepared['tool_version'], VERSION + '+' + SHA)

        # Refuse missing build.log, build.log without MCPCLI001, missing command receipt, or non-zero exitCode.
        for mode, pattern in (
            ('missing-log', 'build log is missing'),
            ('no-warning', 'does not contain MCPCLI001'),
            ('missing-cmd', 'consumer command receipt'),
            ('nonzero-cmd', 'exitCode=0'),
        ):
            out_case = fx['base'] / f'consumer-case-{mode}'
            def fake_consumer(command, **kwargs):
                if command[1].name == 'smoke_bootstrap_consumer.py':
                    cdir = Path(command[4])
                    cdir.mkdir(parents=True, exist_ok=True)
                    if mode != 'missing-log':
                        (cdir / 'build.log').write_text('0 Warning(s)\n' if mode == 'no-warning' else 'warning MCPCLI001\n', encoding='utf-8')
                    if mode != 'missing-cmd':
                        Path(kwargs['output']).with_suffix('.command.json').write_text(
                            json.dumps({'exitCode': 1 if mode == 'nonzero-cmd' else 0}), encoding='utf-8'
                        )
            with self.subTest(mode=mode), patch.object(VERIFIER, 'require_clean_source'), patch.object(
                    VERIFIER, 'run_owned', side_effect=fake_consumer):
                with self.assertRaisesRegex(ValueError, pattern):
                    VERIFIER.check_archives(**{**options, 'output': out_case})
            self.assertFalse((out_case / 'consumer.json').exists())

    def test_check_archives_refuses_mutation_after_consumer_or_failed_check(self):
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

    def test_check_project_packaging_enforces_flags_booleans_cross_targeting_and_manifest(self):
        manifest_root = self.root / 'proj-check'
        (manifest_root / 'tools').mkdir(parents=True)
        (manifest_root / 'tools/release-packages.json').write_text(
            (ROOT / 'tools/release-packages.json').read_text(encoding='utf-8'), encoding='utf-8'
        )
        (manifest_root / 'Hexalith.McpCli.slnx').write_text(
            '<Solution>'
            '<Project Path="src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj" />'
            '<Project Path="src/Hexalith.McpCli/Hexalith.McpCli.csproj" />'
            '<Project Path="src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj" />'
            '</Solution>',
            encoding='utf-8',
        )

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

        bad_non_manifest = json.loads(json.dumps(good))
        bad_non_manifest['src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj']['IsPackable'] = 'true'
        with patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(bad_non_manifest)):
            with self.assertRaisesRegex(ValueError, 'Non-manifest project.*IsPackable=false'):
                VERIFIER.check_project_packaging(root=manifest_root)

        bad_verify = json.loads(json.dumps(good))
        bad_verify['src/Hexalith.McpCli/Hexalith.McpCli.csproj']['HexalithVerifyPublishedPackage'] = 'false'
        with patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(bad_verify)):
            with self.assertRaisesRegex(ValueError, 'HexalithVerifyPublishedPackage=true'):
                VERIFIER.check_project_packaging(root=manifest_root)

        bad_bool = json.loads(json.dumps(good))
        bad_bool['src/Hexalith.McpCli/Hexalith.McpCli.csproj']['IsPackable'] = 'yes'
        with patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(bad_bool)):
            with self.assertRaisesRegex(ValueError, 'invalid MSBuild boolean'):
                VERIFIER.check_project_packaging(root=manifest_root)

        # Cross-targeting mismatch across inner TFMs is rejected.
        cross = dict(good)
        proj = 'src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj'
        cross[proj] = {**good[proj], 'IsCrossTargetingBuild': 'true', 'TargetFrameworks': 'net10.0;net11.0'}
        cross[(proj, 'net10.0')] = {**good[proj], 'TargetFramework': 'net10.0', 'IsPackable': 'false'}
        cross[(proj, 'net11.0')] = {**good[proj], 'TargetFramework': 'net11.0', 'IsPackable': 'true'}
        with patch.object(VERIFIER.subprocess, 'run', side_effect=fake_msbuild(cross)):
            with self.assertRaisesRegex(ValueError, 'differ across target frameworks'):
                VERIFIER.check_project_packaging(root=manifest_root)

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


if __name__ == '__main__':
    unittest.main()
