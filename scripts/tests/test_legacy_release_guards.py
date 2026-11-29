"""Fast CI-executed F5/F14 regression tests for legacy paired release guards."""

from datetime import datetime, timedelta, timezone
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_redaction import is_credential_variable
from paired_release import ROOT, digest, module

PUBLICATION = module('verify-paired-publication')
COMPARATOR = module('compare-paired-evidence')
VERIFIER = module('verify-release-source')
PREREQUISITES = module('verify-paired-prerequisites')
SHA = 'a' * 40
HISTORICAL_201_SHA = 'aa2845edbea23444a1d362060b8d0f5dc05a132e'


class LegacyReleaseGuardsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if not is_credential_variable(k)}, clear=True)
        )

    def _context(self, directory: Path, version: str, sha: str):
        prepared = {
            'source_sha': sha,
            'version': version,
            'packages': {
                f'Hexalith.McpCli.Abstractions.{version}.nupkg': '1' * 64,
                f'Hexalith.McpCli.{version}.nupkg': '2' * 64,
            },
        }
        accepted_path = directory / 'accepted-pair.json'
        accepted_path.write_text(json.dumps({'preparation_sha256': '3' * 64}), encoding='utf-8')
        completed = datetime.now(timezone.utc) - timedelta(minutes=10)
        decided = datetime.now(timezone.utc) - timedelta(minutes=2)
        origin = {'staging_run_id': 42080077255, 'completed_at': completed.strftime('%Y-%m-%dT%H:%M:%SZ')}
        bindings = {
            'source_sha': sha,
            'version': version,
            'packages': prepared['packages'],
            'staging_run_id': origin['staging_run_id'],
            'preparation_sha256': '3' * 64,
            'acceptance_sha256': digest(accepted_path),
            'readme_sha256': digest(ROOT / 'README.md'),
        }
        return prepared, accepted_path, origin, bindings, decided.strftime('%Y-%m-%dT%H:%M:%SZ')

    def test_f5_timing_constant_points_outside_bmad_output(self):
        self.assertEqual(PUBLICATION.TIMING, 'docs/release/operator-setup-timing-exception.json')
        self.assertFalse(PUBLICATION.TIMING.startswith('_bmad-output/'))
        timing_file = ROOT / PUBLICATION.TIMING
        self.assertTrue(timing_file.is_file())
        doc = json.loads(timing_file.read_text(encoding='utf-8'))
        historical = ROOT / doc['historicalSource']
        self.assertEqual(digest(historical), doc['historicalSourceSha256'])
        original_attempts = json.loads(historical.read_text(encoding='utf-8'))['attempts']
        self.assertEqual(doc['attempts'], original_attempts)
        self.assertTrue((historical.parent / doc['attempts'][0]['sessionEvidence']).is_file())

        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / 'autocrlf-repo'
            repo.mkdir()
            def run_git(*args):
                subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True, text=True)
            run_git('init', '-q')
            run_git('config', 'core.autocrlf', 'true')
            run_git('config', 'user.name', 'Release Test')
            run_git('config', 'user.email', 'release@example.test')
            run_git('config', 'commit.gpgsign', 'false')
            shutil.copyfile(ROOT / '.gitattributes', repo / '.gitattributes')
            rel_hist = doc['historicalSource']
            dest = repo / rel_hist
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(historical, dest)
            run_git('add', '.gitattributes', rel_hist)
            run_git('commit', '-qm', 'test: bind historical timing attributes')
            dest.unlink()
            run_git('checkout', '--', rel_hist)
            self.assertEqual(digest(dest), doc['historicalSourceSha256'])

    def test_f5_bypass_pinned_to_historical_201_and_refuses_asymmetric_or_non_string(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepared, accepted, origin, bindings, decided = self._context(root, '2.0.1', HISTORICAL_201_SHA)
            packet = root / 'ok-201.json'
            packet.write_text(json.dumps({
                'schema': 'mcpcli-paired-automated-acceptance/v1',
                'decision': 'approved',
                'authorization': 'user-requested-human-validation-bypass',
                'approved_by': 'jpiquot',
                'decided_at_utc': decided,
                **bindings,
            }), encoding='utf-8')
            self.assertEqual(PUBLICATION.operator_acceptance(packet, prepared, accepted, origin, 'jpiquot')['version'], '2.0.1')

            for label, prep_pair, dec_overrides in (
                ('future-version', ('3.0.1', SHA), {}),
                ('same-version-new-sha', ('2.0.1', SHA), {}),
                ('asymmetric-version', ('2.0.1', HISTORICAL_201_SHA), {'version': '3.0.1'}),
                ('asymmetric-sha', ('2.0.1', HISTORICAL_201_SHA), {'source_sha': SHA}),
                ('unhashable-version', ('2.0.1', HISTORICAL_201_SHA), {'version': ['2.0.1']}),
                ('unhashable-sha', ('2.0.1', HISTORICAL_201_SHA), {'source_sha': {'sha': HISTORICAL_201_SHA}}),
            ):
                p, a, o, b, d = self._context(root, *prep_pair)
                bad = root / f'{label}.json'
                bad.write_text(json.dumps({
                    'schema': 'mcpcli-paired-automated-acceptance/v1',
                    'decision': 'approved',
                    'authorization': 'user-requested-human-validation-bypass',
                    'approved_by': 'jpiquot',
                    'decided_at_utc': d,
                    **b,
                    **dec_overrides,
                }), encoding='utf-8')
                with self.subTest(label=label), self.assertRaisesRegex(ValueError, 'restricted to historical release 2.0.1'):
                    PUBLICATION.operator_acceptance(bad, p, a, o, 'jpiquot')

            dup = root / 'dup.json'
            raw = packet.read_text(encoding='utf-8')
            dup.write_text('{"decision":"rejected",' + raw[1:], encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'duplicate JSON keys'):
                PUBLICATION.operator_acceptance(dup, prepared, accepted, origin, 'jpiquot')

    def test_f5_timing_validation_accepts_docs_file_and_rejects_float_zero_or_bmad(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepared, accepted, origin, bindings, decided = self._context(root, '3.0.1', SHA)
            base_timing = {
                'reference': PUBLICATION.TIMING,
                'sha256': digest(ROOT / PUBLICATION.TIMING),
                'elapsed_seconds': 685,
                'first_time_operator': False,
                'unassisted_success': False,
                'decision': 'accepted-existing-exception',
            }
            valid_path = root / 'valid.json'
            valid_path.write_text(json.dumps({
                'schema': 'mcpcli-paired-operator-acceptance/v1',
                'decision': 'approved',
                'approved_by': 'jpiquot',
                'decided_at_utc': decided,
                **bindings,
                'timing_exception': base_timing,
                'sessions': [],
            }), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Three fresh actual client sessions are required'):
                PUBLICATION.operator_acceptance(valid_path, prepared, accepted, origin, 'jpiquot')

            for label, changes in (
                ('float-685', {'elapsed_seconds': 685.0}),
                ('zero-bool-first', {'first_time_operator': 0}),
                ('zero-bool-unassisted', {'unassisted_success': 0}),
                ('bmad-ref', {'reference': '_bmad-output/implementation-artifacts/evidence/story-4-17/timing-attempts.json'}),
            ):
                bad = root / f'timing-{label}.json'
                bad.write_text(json.dumps({
                    'schema': 'mcpcli-paired-operator-acceptance/v1',
                    'decision': 'approved',
                    'approved_by': 'jpiquot',
                    'decided_at_utc': decided,
                    **bindings,
                    'timing_exception': {**base_timing, **changes},
                    'sessions': [],
                }), encoding='utf-8')
                with self.subTest(label=label), self.assertRaisesRegex(ValueError, '685-second timing exception'):
                    PUBLICATION.operator_acceptance(bad, prepared, accepted, origin, 'jpiquot')

            fake_repo = root / 'repo'
            timing_path = fake_repo / PUBLICATION.TIMING
            timing_path.parent.mkdir(parents=True)
            (fake_repo / 'README.md').write_bytes((ROOT / 'README.md').read_bytes())
            timing_record = json.loads((ROOT / PUBLICATION.TIMING).read_text(encoding='utf-8'))
            first_attempt = timing_record['attempts'][0]
            packet = json.loads(valid_path.read_text(encoding='utf-8'))
            for label, attempts in (
                ('wrong-recorded-duration', [{**first_attempt, 'elapsedSeconds': 999}]),
                ('float-recorded-duration', [{**first_attempt, 'elapsedSeconds': 685.0}]),
                ('missing-attempts', None),
                ('empty-attempts', []),
            ):
                recorded = {key: value for key, value in timing_record.items() if key != 'attempts'}
                if attempts is not None:
                    recorded['attempts'] = attempts
                timing_path.write_text(json.dumps(recorded), encoding='utf-8')
                # Bind the changed file so refusal comes from its measurements.
                packet['timing_exception']['sha256'] = digest(timing_path)
                valid_path.write_text(json.dumps(packet), encoding='utf-8')
                with self.subTest(label=label), patch.object(PUBLICATION, 'ROOT', fake_repo), \
                        self.assertRaisesRegex(ValueError, '685-second timing exception'):
                    PUBLICATION.operator_acceptance(valid_path, prepared, accepted, origin, 'jpiquot')

    def test_f14_compare_paired_evidence_emits_no_stale_story_417_418_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = root / 'evidence'
            evidence.mkdir()
            completed = {'status': 'completed', 'conclusion': 'success'}
            gates = {}
            for name, required in (('ci.yml', VERIFIER.STAGING_JOBS), ('commitlint.yml', VERIFIER.STAGING_COMMITLINT_JOBS)):
                jobs = [{'name': job, **completed, 'steps': [{'name': step, **completed} for step in steps]}
                        for job, steps in required.items()]
                gates[name] = {'source_sha': SHA, **completed, 'run_id': 12345, 'run_attempt': 1, 'jobs': jobs}
            source = {
                'schema': 'mcpcli-paired-source/v1', 'source_sha': SHA, 'current_main': SHA,
                'source_clean': True, 'gates': gates,
                'fr22': {
                    'source_sha': SHA, 'source_clean': True, 'baseline_revision': 'b' * 40,
                    'upstream_main': 'c' * 40, 'required_revision': PREREQUISITES.REQUIRED,
                    'synchronization': dict.fromkeys(('AGENTS.md', 'CLAUDE.md', '.github/copilot-instructions.md'), 'd' * 64),
                },
            }
            version = '3.0.1'
            pkgs = {f'Hexalith.McpCli.Abstractions.{version}.nupkg': '1' * 64, f'Hexalith.McpCli.{version}.nupkg': '2' * 64}
            (evidence / 'source-before.json').write_text(json.dumps(source), encoding='utf-8')
            (evidence / 'source-after.json').write_text(json.dumps(source), encoding='utf-8')
            (evidence / 'validation.json').write_text(json.dumps({'phase': 'paired', 'source_sha': SHA, 'version': version, 'packages': pkgs}), encoding='utf-8')
            (evidence / 'consumer.command.json').write_text(json.dumps({'exit_code': 0, 'argv': ['bash', 'scripts/smoke-bootstrap-consumer.sh', version]}), encoding='utf-8')
            (evidence / 'consumer.stdout.txt').write_text('', encoding='utf-8')
            (evidence / 'consumer.stderr.txt').write_text('', encoding='utf-8')
            (evidence / 'consumer-build.log').write_text('MissingDescriptionQuery.cs(2,1): warning MCPCLI001: blank\n    1 Warning(s)\n', encoding='utf-8')
            (evidence / 'consumer.json').write_text(json.dumps({
                'schema': 'mcpcli-paired-consumer/v1', 'status': 'passed',
                'source_sha': SHA, 'version': version, 'packages': pkgs,
                'compiler_sha256': digest(evidence / 'consumer-build.log'),
                'command_sha256': digest(evidence / 'consumer.command.json'),
            }), encoding='utf-8')
            prepared_path = root / 'prepared.json'
            prepared = {
                'schema': 'mcpcli-paired-preparation/v1',
                'eligibility': 'current-main', 'source_clean': True,
                'source_sha': SHA, 'version': version, 'packages': pkgs,
                'evidence': {p.name: digest(p) for p in sorted(evidence.iterdir())},
            }
            prepared_path.write_text(json.dumps(prepared), encoding='utf-8')
            accepted_source = root / 'acceptance-source.json'
            accepted_source.write_text(json.dumps(source), encoding='utf-8')
            runner = module('run-paired-platform-tests')
            consumers = []
            for system, suites in (('Linux', []), ('Windows', ['Core', 'Cli']), ('Darwin', ['Cli'])):
                cdir = root / f'consumer-{system}'
                disc = cdir / 'smoke/discovery'
                disc.mkdir(parents=True)
                files = {
                    'modules.json': b'{"modules":[{"name":"alpha"}]}\n',
                    'operations-alpha.json': b'{"operations":[{"name":"alpha.one"}]}\n',
                    'describe-alpha.one.json': b'{"name":"alpha.one"}\n',
                    'mcp-tools.json': b'{"tools":[]}\n',
                    'mcp-modules.json': b'{"modules":[{"name":"alpha"}]}\n',
                    'mcp-operations-alpha.json': b'{"operations":[{"name":"alpha.one"}]}\n',
                    'mcp-describe-alpha.one.json': b'{"name":"alpha.one"}\n',
                }
                for name, raw in files.items():
                    (disc / name).write_bytes(raw)
                (cdir / 'smoke/smoke.json').write_text(json.dumps({
                    'schema': 'mcpcli-paired-smoke/v1', 'status': 'passed', 'os': system,
                    'source_sha': SHA, 'version': version, 'packages': pkgs,
                    'preparation_sha256': digest(prepared_path),
                    'checks': ['version', 'offline-discovery', 'config', 'json-lf', 'errors', 'mcp-protocol', 'output-file', 'table'],
                    'discovery': {name: digest(disc / name) for name in sorted(files)},
                }), encoding='utf-8')
                tdir = cdir / 'tests'
                tdir.mkdir(parents=True)
                xml_map = {}
                for suite in suites:
                    xname = f'Hexalith.McpCli.{suite}.Tests.xml'
                    tests_xml = ''.join(f'<test name="{t}" result="Pass" />' for t in (runner.WINDOWS_REQUIRED if system == 'Windows' else ['Sample.Pass']))
                    (tdir / xname).write_text(f'<assemblies><assembly failed="0" errors="0">{tests_xml}</assembly></assemblies>', encoding='utf-8')
                    xml_map[xname] = digest(tdir / xname)
                (tdir / 'tests.json').write_text(json.dumps({
                    'schema': 'mcpcli-paired-platform-tests/v1', 'status': 'passed', 'os': system,
                    'source_sha': SHA, 'version': version, 'packages': pkgs, 'suites': suites, 'xml': xml_map,
                }), encoding='utf-8')
                consumers.append(cdir)
            output = root / 'accepted-pair.json'
            with patch.object(COMPARATOR, 'check_prepared', return_value=prepared):
                COMPARATOR.compare(root / 'packages', prepared_path, consumers, output, acceptance_source=accepted_source)
            receipt = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(receipt['status'], 'accepted-staging-only')
            self.assertNotIn('4.17', receipt['publication'])
            self.assertNotIn('4.18', receipt['publication'])
            self.assertIn('central release verification', receipt['publication'])
            self.assertIn('refused', receipt['publication'])


if __name__ == '__main__':
    unittest.main()
