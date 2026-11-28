---
title: 'Bind paired release acceptance to the published candidates'
type: 'feature'
created: '2026-11-28'
status: 'done'
route: 'dispatch'
baseline_commit: 'd51aa81c069b779a29c99b558ebd1cf3e8e3563c'
review_loop_iteration: 0
context:
  - '{project-root}/docs/release/operator-setup-checklist.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `README.md` and legacy release scripts still describe the removed `stage-paired`/`paired` workflow, while delivered `.github/workflows/release.yml` runs central `Hexalith.Builds@v6.9.1` (`delivered-sha`) and packs final `.nupkg`s on `ubuntu-latest` separately from CI fixture `.nupkg`s. Retro item 6 (F5, F14, F15) remains open: `smoke()` hard-codes `checks` without refusal tests, `verify-paired-publication.py` allows an unscoped human-validation bypass and reads the 685 s timing exception from `_bmad-output/`, and `compare-paired-evidence.py` writes stale Story 4.17–4.18 text.

**Approach:** Document the delivered central route (`delivered-sha`/nightly → exact-commit 3-OS CI → `Hexalith.Builds` build/draft → `hexalith-release` → publish), harden packaging/smoke/legacy F5–F15 scripts, add `scripts/verify-central-release.py` separating CI fixture hashes from final archive hashes, and run a non-publishing rehearsal.

## Boundaries & Constraints

**Recorded Owner Decisions (2026-11-28):**
- **Platform checks:** Exact-commit 3-OS CI (`ci.yml`) validates CI fixture packages; McpCli's local final-archive verifier/rehearsal gate validates final `ContinuousIntegrationBuild=true` `.nupkg`s (manifest, validator, tool smoke, consumer smoke, per-archive SHA-256s, exact-commit 3-OS CI receipt), and both packable projects set `HexalithVerifyPublishedPackage=true`. Supersedes historical `stage-paired` 3-OS final-archive staging (any central post-`build` 3-OS hook is an upstream `Hexalith.CiCd` follow-up).
- **Acceptance & bypass:** Adopt a hash-bound central acceptance record (`version`, 40-hex `source_sha`, final per-archive SHA-256s, exact-commit 3-OS CI receipt, non-bot human `approved_by`, timing-exception status; supersedes mandatory 3-client sessions) checked before `hexalith-release` approval; forbid `user-requested-human-validation-bypass` on future candidates. Move the 685 s timing exception to `docs/release/operator-setup-timing-exception.json`.
- **Legacy scripts:** Retain unwired `stage-paired`/`paired` scripts labeled historical; in `verify-paired-publication.py` pin bypass strictly to historical `2.0.1` (`aa2845edbea23444a1d362060b8d0f5dc05a132e`) and point `TIMING` to `docs/release/operator-setup-timing-exception.json`; fix stale `"stories 4.17–4.18"` text in `compare-paired-evidence.py`.
- **AD-17 hold:** Preserve the AD-17 / Platform AD-11 stable-tool promotion hold in `README.md` and `docs/release/` until Platform, McpCli, and CiCd owners record the joint release track.

**Always:**
- Preserve `Hexalith.CiCd` ownership: never edit `.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, or `references/**`, and never assert workflow YAML text in tests.
- Keep CI fixture `.nupkg` hashes (`prepared.json`) separate from final `.nupkg` hashes (`release-manifest.json` / `hexalith-package-publication.v1.json`) and signed nuget.org hashes.
- Derive `smoke.json` `checks` from executed checks and cover every `smoke()`, F5/F14, and central-verifier refusal with removal-sensitive tests.
- Preserve `_bmad-output/implementation-artifacts/evidence/**` and `scripts/bootstrap-history.json`; keep rehearsal strictly non-publishing.

**Never:**
- Treat CI fixture hashes, a workflow bundle digest alone, or prior-version acceptance as proof of final `.nupkg` bytes.
- Weaken `scripts/product_ci.py` CI interfaces, redaction/secret scanning, or `NuGetAudit`, or commit/push during this build.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Valid rehearsal pair | Clean `source_sha`, packed `ContinuousIntegrationBuild=true` pair, validator/smoke/consumer + 3-OS CI receipts, valid central acceptance | Passes; emits receipt separating CI fixture vs final archive hashes | N/A |
| Changed package digest | Final `.nupkg` byte modified or differs from acceptance | Stops promotion | Non-zero exit naming package & digest |
| Wrong source SHA | `.nuspec` commit, CI receipt, or acceptance disagrees | Stops promotion | Non-zero exit naming source mismatch |
| Missing/invalid acceptance | Absent file, bot actor, bad timestamp, wrong version/pair, or bypass attempt | Stops promotion | Non-zero exit naming acceptance error |
| Fixture substituted for final | Acceptance binds CI `prepared.json` hash instead of final `.nupkg` hash | Stops promotion | Non-zero exit rejecting fixture hash |
| Legacy F5 bypass/timing | `verify-paired-publication.py` bypass for non-`2.0.1`/non-`aa2845ed...`, or invalid timing exception | Refuses future bypass; validates `docs/release/operator-setup-timing-exception.json` | Raises `ValueError` |
| `smoke()` refusals (F15) | Fake tool: bad version, stderr, CRLF/BOM JSON, empty catalog, `--output`/table/invalid-`MCPCLI_HOME` mismatch, post-smoke mutation | Fails before `smoke.json`; `checks` built from executed checks only | Raises `ValueError`; no `smoke.json` |

</frozen-after-approval>

## Code Map

- `tools/release-packages.json:1-12` -- Manifest pair (`Hexalith.McpCli.Abstractions`, `Hexalith.McpCli`).
- `Directory.Build.props:43-45`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj:6-16`, `src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj:2-6` -- Default `IsPackable=false`; opt in only the two manifest projects and set `HexalithVerifyPublishedPackage=true`.
- `scripts/smoke-paired-tool.py:22-91` & `scripts/tests/test_paired_smoke.py:1-188` -- Dynamic `checks`; direct fake-tool `smoke()` refusal tests.
- `scripts/product_packages.py:1-118`, `scripts/validate-release-packages.py:1-270`, `scripts/smoke_bootstrap_consumer.py:1-107`, `scripts/run-paired-platform-tests.py:1-117`, `scripts/evidence_redaction.py:1-414` -- Reuse unchanged; keep `.github/actions/*` contracts intact.
- `scripts/verify-central-release.py` & `scripts/tests/test_central_release.py` (new) -- Central-route candidate & post-publish (`hexalith-package-publication.v1.json`) verifier.
- `docs/release/operator-setup-timing-exception.json` (new), `scripts/verify-paired-publication.py:35,174-258`, `scripts/compare-paired-evidence.py:123`, `tools/manual-release-tests/test_paired_acceptance_source.py` -- F5/F14 fixes, historical labels, and unit tests.
- `README.md:91-174,243,298,320,684`, `docs/release/operator-setup-checklist.md:1-111`, `docs/release/bootstrap-history.md:28` -- Central route, exact `delivered-sha` dispatch input, decisions, AD-17 hold, historical labels.
- `_bmad-output/implementation-artifacts/sprint-status.yaml:108,306-313` -- Record Story 5.15 and retro item 6 results.
- **Do not change:** `.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/**`, `_bmad-output/implementation-artifacts/evidence/**`, `scripts/bootstrap-history.json`.

## Tasks & Acceptance

**Execution:**
- [x] `Directory.Build.props`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj`, `src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj` -- Default `IsPackable=false`, opt in only the two manifest projects, enable `HexalithVerifyPublishedPackage=true` -- aligns `release_build.py` with manifest and enables nuget.org signature checks.
- [x] `scripts/smoke-paired-tool.py` & `scripts/tests/test_paired_smoke.py` -- Derive `checks` dynamically and test every `smoke()` refusal path -- closes F15.
- [x] `docs/release/operator-setup-timing-exception.json`, `scripts/verify-paired-publication.py`, `scripts/compare-paired-evidence.py`, `tools/manual-release-tests/test_paired_acceptance_source.py` -- Move timing exception off `_bmad-output/`, pin legacy bypass to `2.0.1`/`aa2845ed...`, fix F14 literal, label historical, unit-test F5/F14 guards -- closes F5/F14.
- [x] `scripts/verify-central-release.py` & `scripts/tests/test_central_release.py` -- Implement and test central candidate & post-publish verifier -- enforces AC2/AC3.
- [x] `README.md`, `docs/release/operator-setup-checklist.md`, `docs/release/bootstrap-history.md` -- Document central nightly/`delivered-sha` route, dispatch input, recorded decisions, AD-17 hold, and historical labels -- satisfies AC1/AC2.
- [x] Rehearsal & `_bmad-output/implementation-artifacts/sprint-status.yaml` -- Run positive + negative non-publishing rehearsal, verify `Manifest.Tests` and `check.py`, record results for 5.15 and retro item 6 -- satisfies AC3.

**Acceptance Criteria:**
- Given `.github/workflows/release.yml` (`delivered-sha`) and `Hexalith.Builds@v6.9.1`, when reading `README.md` and `docs/release/`, then one procedure traces exact-commit CI → packaging → approval → publication, dispatch parameters match `release.yml`, owner decisions and AD-17 hold are recorded, and historical material is clearly labeled.
- Given recorded owner decisions, when building/verifying candidates, then CI fixture and final archive hashes stay separate, `IsPackable=true` matches `tools/release-packages.json`, and both projects set `HexalithVerifyPublishedPackage=true`.
- Given a non-publishing rehearsal, when verified against manifest, validator/smoke/consumer, 3-OS CI receipt, and central acceptance, then valid archives pass, tamper/source/fixture/acceptance violations fail non-zero, and retro item 6 is closed and recorded.

## Implementation Notes

- The delivered workflow pin advanced to Builds `v6.9.2` during the build. The operator procedure follows the delivered pin and requires confirmation of the CI run, original release artifact and approver identity before environment approval.
- `check-archives` runs the existing validator, tool smoke and consumer smoke against the same final archives. Candidate verification requires the release manifest and CI fixture preparation receipt. Post-publication checks require the candidate receipt.
- Retro item 6 is complete. Direct smoke tests cover the refusal matrix, the legacy approval bypass is pinned to the historical pair and the 685-second timing exception now lives under `docs/release/`. The legacy comparator identifies its receipt as staging-only.

## Spec Change Log

## Review Triage Log

### Pass 1 (2026-11-28)

| ID | Layer | Location | Verdict | Route | Evidence |
|----|-------|----------|---------|-------|----------|
| BH-1 | blind-hunter | `scripts/verify-central-release.py:584-628`, `README.md:111-132` | high | patch | `validate-release-packages.py:119-136` requires `src/Hexalith.McpCli/obj/Release/net11.0/ModuleAssemblyManifest.g.cs` and `obj/project.assets.json`, which do not exist on a clean checkout after `check-projects`; documented step 3 fails verbatim. |
| BH-2 | blind-hunter | `scripts/verify-central-release.py:252-299` | high | patch | `validate_timing_exception` resolves symlinks before calling `ref_path.is_symlink()` (always `False`), permits extra/nested keys and unparsed non-timing files in `superseded-by-fresh-measurement`, and lacks branch tests. |
| BH-3 | blind-hunter | `scripts/verify-central-release.py:725-826` | high | patch | `verify_published` does not reject `archiveSha256` matching unsigned final or CI fixture hashes, checks `.signature.p7s` case-sensitively, copies `candidate['ci_fixture_packages']` unvalidated without checking `non_publishing`/`signed_public_packages`, and omits post-read archive re-check. |
| BH-4 | blind-hunter | `scripts/verify-central-release.py:406-426,619-628` | medium | patch | `check_archives` writes hardcoded `exit_code: 0`/`warning_code: 'MCPCLI001'` into `consumer.json` without hashing `consumer/build.log` or `consumer-check.command.json`, and `mcpcli-paired-consumer/v1` has no unit test. |
| BH-5 | blind-hunter | `scripts/verify-central-release.py:507-510,631-722,840-855`, `README.md:118-132` | medium | patch | `validate_central_acceptance` silently skips verifying `readme_sha256` when `--readme` is omitted, and `README.md` step 3 omits `--check-projects` on `verify-candidate`. |
| BH-6 | blind-hunter | `scripts/verify-central-release.py:380-403` | medium | patch | `validate_smoke_receipt` allows duplicate `checks` entries, raises uncaught `TypeError` on unhashable items, and does not validate `os` or `preparation_sha256` when present. |
| BH-7 | blind-hunter | `scripts/verify-central-release.py:522-573,912-916` | medium | patch | `check_project_packaging` omits `-noAutoResponse`, `-p:ContinuousIntegrationBuild=true`, `-p:UseHexalithProjectReferences=false`, `timeout`, strict MSBuild boolean checks, and `TargetFrameworks` cross-targeting check; `check-projects --output` checks overwrite only after MSBuild runs. |
| BH-8 | blind-hunter | `scripts/verify-central-release.py:159-249` | medium | patch | `inspect_final_archives` ignores `.nuspec` `repository/@type` and `repository/@url`, and does not verify `release-manifest.json`'s `packages/` directory contains no extra files when separate from `--packages-dir`. |
| BH-9 | blind-hunter | `scripts/verify-central-release.py:108-117,302-350` | medium | patch | `validate_human_actor` accepts non-GitHub-login characters and `*_bot`/`copilot` names; `validate_ci_receipt` and `validate_ci_fixture_prepared` allow unexpected keys and `validate_ci_receipt` does not reject future `completed_at_utc`. |
| BH-10 | blind-hunter | `scripts/smoke-paired-tool.py:48-113,153`, `scripts/tests/test_paired_smoke.py:194-426` | medium | patch | `_smoke_fixture` writes POSIX-only shebang wrappers without `.exe` on Windows, `config_smoke` calls `json_document` directly instead of `checked_json`, and `smoke()` refusal tests omit `operations` stderr and `config_smoke` token/stderr/CRLF failures. |
| BH-11 | blind-hunter | `scripts/verify-paired-publication.py:177-218`, `tools/manual-release-tests/test_paired_acceptance_source.py:200-281` | medium | patch | `LegacyBypassAndTimingGuardsTests` has no positive test for `docs/release/operator-setup-timing-exception.json` and no asymmetric `prepared=2.0.1` / `decision!=2.0.1` bypass test; `operator_acceptance` uses `read_json` without duplicate-key check. |
| BH-12 | blind-hunter | `docs/release/operator-setup-history.md:3`, `docs/release/operator-setup-timing-exception.json:11`, `README.md:83,168`, `scripts/` | medium | patch | `operator-setup-history.md:3` still states Story 4.18 permits automated bypass; `README.md:83` still references paired-release staging; `operator-setup-timing-exception.json:11` has a broken relative `sessionEvidence` path; 9 unwired legacy scripts lack historical header labels. |
| BH-13 | blind-hunter | `scripts/product_ci.py:183-187`, `scripts/tests/test_product_ci.py:225-232,465-474` | medium | defer | Real CI coverage gap from independent commit `8b81ee03` (outside Story 5.15; tracked under Story 5.26 in `sprint-status.yaml:119`). |
| BH-14 | blind-hunter | `.github/*`, `references/Hexalith.Builds`, `spec-5-14`, `spec-5-18`, `tools/proprietary-surfaces/v1/` | false | reject | Story 5.15 did not edit those files; they come from other `main` commits after `baseline_commit` (`d51aa81c`) or an unrelated untracked draft preserved untouched, and spec-self-edit findings are rejected per review rules. |
| VG-1 | verification-gap | `Directory.Build.props:43`, `src/Hexalith.McpCli*/Hexalith.McpCli*.csproj`, `scripts/validate-release-packages.py:246-267` | high | patch | Pre-verified gap: no CI test evaluates real `IsPackable` and `HexalithVerifyPublishedPackage` across `Hexalith.McpCli.slnx`; `test_central_release.py` mocks MSBuild on a synthetic `.slnx` and `validate-release-packages.py` omits both properties. |
| VG-2 | verification-gap | `scripts/product_ci.py:183-186` | medium | defer | Pre-verified gap: `tools/live-topology` unit tests were omitted by independent commit `8b81ee03` outside Story 5.15 (tracked by Story 5.26; same root cause as BH-13). |
| VG-3 | verification-gap | `scripts/verify-central-release.py:252-299` | high | patch | Pre-verified gap: `validate_timing_exception` `superseded-by-fresh-measurement` branch and `accepted-existing-exception` field/tamper checks have zero unit tests (grouped with BH-2). |
| VG-4 | verification-gap | `scripts/verify-central-release.py:725-808` | high | patch | Pre-verified gap: `verify_published` candidate-receipt validation, publication-inventory identity/path checks, overwrite refusal, and CLI dispatch are untested (grouped with BH-3). |
| VG-5 | verification-gap | `scripts/verify-central-release.py:78-80,205-211,507-510,657-660,876-920` | medium | patch | Pre-verified gap: credential/short-credential refusal, packed README and `readme_sha256` parity, `--require-clean-git`/`--check-projects`, and `check-archives`/`verify-published`/`check-projects` CLI dispatch lack tests. |
| VG-6 | verification-gap | `scripts/verify-paired-publication.py:35-38,185-191,208-217`, `tools/manual-release-tests/test_paired_acceptance_source.py:88-281` | medium | patch | Pre-verified gap: `tools/manual-release-tests` is excluded from CI and `verify-paired-publication.py` lacks a positive timing-exception test (grouped with BH-11). |
| VG-O1 | verification-gap | `scripts/verify-central-release.py:287-289` | high | patch | `ref_path.is_symlink()` runs after `.resolve()` so symlinks bypass refusal and `_bmad-output/` check (grouped with BH-2). |
| VG-O2 | verification-gap | `README.md:101-107`, `scripts/verify-central-release.py:609-613` | high | patch | Documented clean-checkout `check-archives` fails because `validate-release-packages.py` requires pre-built `obj/` artifacts (grouped with BH-1). |
| EC-1 | edge-case-hunter | `scripts/verify-central-release.py:287-290` | high | patch | Symlink inside root pointing into `_bmad-output/` bypasses `.is_symlink()` after `.resolve()` (grouped with BH-2). |
| EC-2 | edge-case-hunter | `scripts/verify-central-release.py:282-298` | high | patch | `superseded-by-fresh-measurement` accepts any arbitrary tracked file such as `README.md` with its SHA-256 (grouped with BH-2). |
| EC-3 | edge-case-hunter | `scripts/verify-central-release.py:282-298` | medium | patch | `superseded-by-fresh-measurement` allows unexpected/nested keys such as bypass fields (grouped with BH-2). |
| EC-4 | edge-case-hunter | `scripts/verify-central-release.py:507-510` | medium | patch | Acceptance `readme_sha256` silently passes unchecked when `--readme` is omitted (grouped with BH-5). |
| EC-5 | edge-case-hunter | `scripts/verify-central-release.py:624,719` | low | patch | `_check_package_map(packages(packages_dir, version), final_packages, ...)` passes mutated disk digest as `expected` and original `final_packages` as `found`; trivial argument-order fix. |
| EC-6 | edge-case-hunter | `scripts/verify-central-release.py:786-808` | high | patch | `verify_published` accepts unsigned final archive hash or CI fixture hash as `archiveSha256` (grouped with BH-3). |
| EC-7 | edge-case-hunter | `scripts/verify-central-release.py:743-754,818` | high | patch | Missing/malformed/overlapping `ci_fixture_packages` in candidate receipt raises `KeyError` or leaks into passing publication receipt (grouped with BH-3). |
| EC-8 | edge-case-hunter | `scripts/verify-central-release.py:741,802-825` | medium | patch | Local final archive mutation between `inspect_final_archives` and `payload_map_from_nupkg` in `verify_published` is not caught (grouped with BH-3). |
| EC-9 | edge-case-hunter | `scripts/verify-central-release.py:776-778` | low | patch | Boolean `True` in candidate `release_run_id` matches integer `artifactRun: 1` via Python `bool`/`int` equality; trivial 1-line `type(...) is not type(...)` fix. |
| EC-10 | edge-case-hunter | `scripts/verify-central-release.py:266,277` | low | patch | `0` for booleans or `685.0` float passes Python equality in `validate_timing_exception` `accepted-existing-exception`; trivial strict type check. |
| EC-11 | edge-case-hunter | `scripts/verify-paired-publication.py:213-216` | low | patch | `0` for booleans or `685.0` float passes Python equality in legacy `operator_acceptance` timing check; trivial strict type check. |
| EC-12 | edge-case-hunter | `scripts/verify-central-release.py:393-397` | medium | patch | Unhashable element in `smoke.json` `checks` raises uncaught `TypeError` and duplicates pass (grouped with BH-6). |
| EC-13 | edge-case-hunter | `scripts/verify-paired-publication.py:185-187` | low | patch | Non-string JSON array/object for `version`/`source_sha` in legacy bypass packet raises `TypeError` instead of `ValueError`; trivial 1-line `isinstance` guard. |
| EC-14 | edge-case-hunter | `scripts/verify-central-release.py:543-573` | medium | patch | `check_project_packaging` omits strict boolean check, CI flags, and cross-targeting check (grouped with BH-7). |
| EC-15 | edge-case-hunter | `scripts/verify-central-release.py:593-623` | medium | patch | `check-archives --output` inside repository root creates untracked files before failing late `require_clean_source`. |
| EC-16 | edge-case-hunter | `scripts/verify-central-release.py:214,662,704` | low | patch | Calling `verify_candidate(..., release_manifest_path=None)` from Python crashes with `TypeError` at line 704 after running all checks; trivial upfront guard. |
| EC-17 | edge-case-hunter | `scripts/verify-central-release.py:237-246` | medium | patch | Extra unmanifested files in `release-manifest.json`'s `packages/` directory go undetected when `--packages-dir` points elsewhere (grouped with BH-8). |
| EC-18 | edge-case-hunter | `scripts/verify-central-release.py:63-81,921` | low | patch | Deeply nested JSON raises unhandled `RecursionError` instead of `ValueError`/exit 1; trivial `except` addition. |
| EC-19 | edge-case-hunter | `scripts/product_ci.py:186-188` | medium | defer | `linux_conformance` omitted `tools/live-topology` unit tests in independent commit `8b81ee03` outside Story 5.15 (tracked by Story 5.26; grouped with BH-13). |
| EC-20 | edge-case-hunter | `README.md:111-121` | high | patch | Documented clean-checkout `check-archives` procedure fails without prior restore/Release build (grouped with BH-1). |

## Verification

**Commands:**
- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` -- all unit tests pass.
- `python3 -m unittest discover -v -s tools/manual-release-tests -p 'test_*.py'` -- all manual release tests pass.
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror && dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` -- 0 warnings, all Manifest tests pass.
- Non-publishing rehearsal via `scripts/verify-central-release.py` on packed `ContinuousIntegrationBuild=true` pair + tamper/source/fixture/acceptance negatives -- valid passes, all negatives exit non-zero.
- `python3 references/Hexalith.Builds/check.py` -- exit 0.

**Verification results (2026-11-28, post-review-patch over HEAD `8b81ee03026f31f45ae4d07b72e69984e4baaca2`):**

- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` passed 107/107 (including real-solution `check_project_packaging()`, CI-executed F5/F14 legacy guards, full `smoke()` F15 refusals, and central candidate/post-publish refusal matrices); `python3 -m unittest discover -v -s tools/manual-release-tests -p 'test_*.py'` passed 28/28 (including positive `docs/release/operator-setup-timing-exception.json` acceptance, asymmetric bypass, and `verify-central-release.py` short-credential refusal).
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror && dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` passed with 0 warnings/errors and 435/435 Manifest tests; `python3 scripts/verify-central-release.py check-projects` exited 0.
- `python3 references/Hexalith.Builds/check.py` exited 0 on a clean disposable snapshot of the patched Story 5.15 tree with the five required submodules at their committed pins (`references/Hexalith.Builds` `bb38c3e42f48f37de76c77983e4de83d99f619b7` / `v6.9.2`), passing the CI/CD guard, documentation check, Release build, and all six ordinary unit test projects (2,232 succeeded, 0 failed, 15 platform/opt-in skipped). (Re-run `check.py` in the main workspace after committing.)
- Full non-publishing rehearsal on the clean patched snapshot followed `README.md` step 3 verbatim (`dotnet restore` + `dotnet build Release`, real CI fixtures via `product_ci.stage_packages()`, real `ContinuousIntegrationBuild=true` release archives at rehearsal `3.0.1`). `check-projects`, `check-archives`, `verify-candidate --require-clean-git --check-projects`, and `verify-published` exited 0 with strictly separate CI fixture, final unsigned, and synthetic signed public archive hashes. All 10 negative CLI cases (`wrong-source-sha`, `missing-acceptance`, `acceptance-digest-mismatch`, `fixture-substitution`, `bot-actor`, `bypass-attempt`, `tampered-archive`, `published-unsigned-hash-collision`, `output-inside-checkout`, `missing-readme-flag`) exited 1 and wrote no receipt. CI run results, human acceptance, and post-publish inventory were synthetic local inputs for rehearsal.
- Retro item 6 (`epic-4-retro-item-6-bind-release-acceptance`) is `done` in `_bmad-output/implementation-artifacts/sprint-status.yaml`.
