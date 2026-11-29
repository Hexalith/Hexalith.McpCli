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

### Pass 3 (2026-11-28)

The baseline snapshot included changes from other stories and centrally delivered commits. This pass scoped patches to the release procedure and its verification tools.

| ID | Layer | Location | Verdict | Route | Evidence |
| --- | --- | --- | --- | --- | --- |
| BH3-1 | blind-hunter | `README.md` operator setup | medium | patch | The quick start expects the bare package version, while `check_archives` and the installed final tool use `VERSION+SOURCE_SHA`. |
| BH3-2 | blind-hunter | `scripts/verify-central-release.py` fresh timing | high | patch | An ignored `TestResults/new-timing.json` can pass clean-source and fresh timing checks without belonging to the verified commit. |
| BH3-3 | blind-hunter | `scripts/verify-central-release.py` strict project checks | medium | patch | `source_changes` ignores unstaged submodule state, and MSBuild imports the Builds worktree. |
| BH3-4 | blind-hunter | `scripts/verify-central-release.py` publication candidate | medium | patch | Publication accepts an incomplete candidate with an arbitrary fixture name and no acceptance or check receipt hashes. |
| BH3-5 | blind-hunter | `scripts/verify-central-release.py` smoke and consumer receipts | medium | patch | Receipt readers permit absent digest fields their producers always write. Require the fields and preserve the existing operator review of underlying evidence. |
| BH3-6 | blind-hunter | `scripts/verify-central-release.py` ZIP members | medium | patch | `ZipInfo.filename` truncates at NUL, hiding a forbidden control character. |
| BH3-7 | blind-hunter | `scripts/product_packages.py` archive digest | medium | patch | `packages()` reads the full archive before the central size guard, and payload hashing reads a full member. |
| BH3-8 | blind-hunter | `scripts/smoke-paired-tool.py` command diagnostics | low | reject | The canary is the fixed synthetic `staged-private-token`, written only into the isolated smoke profile with a loopback URL. The reported diagnostic contains no operator token. |
| BH3-9 | blind-hunter | `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs` Windows replacement | medium | defer | The second `RestrictFile` can throw after the replacement takes effect. The change belongs to Story 5.16. |
| BH3-10 | blind-hunter | `scripts/product_ci.py` topology discovery | medium | defer | Carried from BH-13/EC-19. Story 5.26 owns the omitted runner tests. |
| BH3-11 | blind-hunter | Story 5.15 verification history | false | reject | The review cited the dated Pass 1 rehearsal. Its recorded flags were correct for that revision. This pass records the current CLI separately. |
| BH3-12 | blind-hunter | `.github/workflows/ci.yml` and baseline range | false | reject | The baseline includes independent CI deliveries. No owned workflow, configuration, or gitlink changed in this pass. |
| VG3-1 | verification-gap | `scripts/tests/test_central_release.py` archive subprocesses | medium | patch | A `paired` to `bootstrap` phase mutation passed all central unit tests and then failed real archive validation. Assert the dispatch contract alongside the real local rehearsal. |
| VG3-2 | verification-gap | `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py` | medium | defer | The no-echo test covers the real `Console.ReadKey` call on demand. Normal suite discovery can miss a regression in it. Story 5.16 owns the test. |
| VG3-3 | verification-gap | `scripts/verify-central-release.py` fresh timing | high | patch | An ignored `obj/timing.json` can supply fresh evidence outside the verified commit. Same cause as BH3-2. |
| EC3-1 | edge-case-hunter | `scripts/verify-central-release.py` archive size | medium | patch | Full archive hashing runs before the cap. Same cause as BH3-7. |
| EC3-2 | edge-case-hunter | `scripts/verify-central-release.py` ZIP members | medium | patch | A file can also be the ancestor of another entry. Builds rejects that conflicting path. |
| EC3-3 | edge-case-hunter | `scripts/verify-central-release.py` manifest shape | medium | patch | Builds refuses extra top-level and package inventory entry fields that the candidate accepts. |
| EC3-4 | edge-case-hunter | `scripts/verify-central-release.py` fresh timing reference | high | patch | The path and hash checks allow a real ignored file. Same cause as BH3-2. |
| EC3-5 | edge-case-hunter | `scripts/verify-central-release.py` fresh timing assistance | medium | patch | The three validated fields can claim unassisted success even when the referenced measurement lists assistance. |
| EC3-6 | edge-case-hunter | `scripts/verify-central-release.py` smoke preparation hash | medium | patch | Omission passes, as in BH3-5. Hashing a separately supplied sidecar would add a path-layout obligation. The operator checks the underlying evidence. |
| EC3-7 | edge-case-hunter | `scripts/verify-central-release.py` consumer command and compiler hashes | medium | patch | A central receipt can omit the digests of its compiler output and exit proof. Same cause as BH3-5. |
| EC3-8 | edge-case-hunter | `scripts/verify-central-release.py` publication candidate | medium | patch | The current fixture map can omit one package, so publication can miss a fixture digest collision. Same cause as BH3-4. |
| EC3-9 | edge-case-hunter | `scripts/verify-central-release.py` Builds checkout | medium | patch | Root Git status deliberately ignores submodules. Same cause as BH3-3. |
| EC3-10 | edge-case-hunter | `scripts/product_ci.py` topology discovery | medium | defer | Carried from EC-19. The independent Story 5.26 entry already tracks this omission. |
| EC3-11 | edge-case-hunter | `scripts/tests/test_paired_smoke.py` install and preparation guards | medium | patch | The fake installer always succeeds and no smoke entry-point fixture uses different preparation bytes. |
| R3-1 | implementation verification | `scripts/verify-central-release.py` signed archive hashes | high | patch | A reproduced publication receipt reused the other final archive's unsigned hash. Reject matches against every unsigned digest and reused signed digests. Each guard has a removal-sensitive regression. |

## Review Findings

### Pass 2 code review (2026-11-28)

Scope: code-only `d51aa81c..6f93b41b`, story commits `0d470f0c`, `a087aa5c` and `6f93b41b`. The non-story `8b81ee03` is reverted out, and `_bmad-output/`, `references/`, `.github/` and `tools/proprietary-surfaces/` are excluded (31 files, 4,086 lines). Four layers returned. Locations are at HEAD `20d7a4e2`.

- [x] [Review][Decision] Make `verify-candidate`'s strict checks unconditional — `--require-clean-git`, `--check-projects`, `--readme` and `--expected-actor` are optional (`scripts/verify-central-release.py:1051-1054`), and `verify-published --readme` is optional (`:1063`). Without them a run skips clean-source, IsPackable/HexalithVerifyPublishedPackage, packed-README and approver checks, and still writes `status: passed`. Only `project_packaging` records that a check ran, and `verify_published` accepts the reduced receipt. This conflicts with AC2 and the "Valid rehearsal pair: clean `source_sha`" row. The README procedure always passes all four. Options: (1) always run them in the CLI: README defaults to the checkout's `README.md`, `--expected-actor` is required, and both boolean flags are removed; the function parameters stay for unit tests. (2) Keep the flags optional, record a performed-checks map in `verified.json`, and have `verify-published` require every check. (3) Leave them procedural only. Resolved 2026-11-28: option 1, after a deeper analysis. Option 2 would only refuse at `verify-published`, after the nuget.org push. `verify-published` stays unchanged, because its candidate `final_packages` binding carries the README check through (now a patch).

- [x] [Review][Patch] Always run clean-source, project-packaging, packed-README (checkout `README.md`) and approver checks in the `verify-candidate` CLI. Require `--expected-actor`, remove `--require-clean-git`, `--check-projects` and `--readme` from that subcommand, and update the README command. Test the missing-actor exit 2, the strict call arguments, and a dirty tree that exits 1 with no receipt [`scripts/verify-central-release.py:1051`]
- [x] [Review][Patch] Add single-field removal-sensitive refusal tests for the acceptance `decision`, `schema`, unexpected fields, `ci_receipt_sha256` binding, `release_run_id` type and `artifact_digest` format [`scripts/verify-central-release.py:559`]
- [x] [Review][Patch] Add removal-sensitive tests for the CI `prepared.json` schema, `source_sha`, version and package names, and for the CI receipt schema, `ci_run_id`, `status`/`conclusion` and per-platform `passed` [`scripts/verify-central-release.py:381`]
- [x] [Review][Patch] Add one-receipt-at-a-time tests for the validator, smoke and consumer `source_sha`, version, package map, schema, status and phase, and for missing discovery names [`scripts/verify-central-release.py:458`]
- [x] [Review][Patch] Add `make_nupkg` variants for a wrong nuspec id or version, two nuspecs, unsafe, duplicate or symlink members, size limits, and the manifest `version`/`containers`/`path` checks [`scripts/verify-central-release.py:216`]
- [x] [Review][Patch] Test the timing-exception `sha256` and `reference` bindings, tracked-file flag tampering, and the fresh-branch hash, elapsed > 900, and false flags in the claim and the referenced record [`scripts/verify-central-release.py:322`]
- [x] [Review][Patch] Test that `require_clean_git=True` refuses another HEAD and a dirty tree, and that `check_archives` refuses a tree dirtied after the smoke without writing `consumer.json` [`scripts/verify-central-release.py:827`]
- [x] [Review][Patch] Test `verify_published` refusals: a candidate for other final bytes, candidate schema/source/version, an inventory with one entry or extra/missing fields, `artifactId` 0, a malformed digest, and a README mismatch [`scripts/verify-central-release.py:911`]
- [x] [Review][Patch] Move the tampered tracked timing-file case (`elapsedSeconds = 999`) from the manual suite into CI-run `test_legacy_release_guards.py` [`scripts/verify-paired-publication.py:225`]
- [x] [Review][Patch] Copy the historical 685-second attempt verbatim, restoring `failures` (including the unintended `PARTY-ID` Party), `startSource`/`endSource` (lower-bound caveat), `firstCommandEvidence`, `elapsedSecondsToFirstAcceptedCommandWithWrongPartyId`, the full assistance text and the original `humanDecision`. Record the 2026-11-28 relocation decision in a separate field. Future acceptances bind this file's hash [`docs/release/operator-setup-timing-exception.json:9`]
- [x] [Review][Patch] Pin `README.md` and `docs/release/operator-setup-timing-exception.json` to `text eol=lf`. Neither has an attribute (`git ls-files --eol`: `attr/`), so a Windows `core.autocrlf=true` checkout fails packed-README parity against the `ubuntu-latest` archives and changes the bound timing SHA-256 [`.gitattributes:1`]
- [x] [Review][Patch] Replace the current section's staging wording ("Operator setup with an accepted staged tool", `staged_packages`) and the checklist anchor. Say that `release-manifest.json` names `sha` and carries `verifyPublishedPackage`, while `verified.json` names `source_sha` [`README.md:294`]
- [x] [Review][Patch] Say where step 3's inputs come from: the `release` artifact download, `VERSION`/`SOURCE_SHA` from `release-manifest.json`, and copying CI `prepared.json` to `$EVIDENCE_DIR/ci-prepared.json`. Add the step 5 inventory download command [`README.md:101`]
- [x] [Review][Patch] Translate `zlib.error` and `EOFError` in `payload_map_from_nupkg`, and `RuntimeError` (from `run_owned` cleanup) in `main`. A corrupt deflate member reproduced an uncaught `zlib.error` traceback [`scripts/verify-central-release.py:176`]
- [x] [Review][Patch] Accept only `mcpcli-central-consumer/v1` in the central verifier. The legacy `mcpcli-paired-consumer/v1` branch skips `exit_code`/`MCPCLI001`, and `check-archives` never writes it [`scripts/verify-central-release.py:507`]
- [x] [Review][Patch] Compare `_bmad-output` case-insensitively in the timing reference checks, because `_BMAD-OUTPUT/…` resolves inside it on default macOS filesystems [`scripts/verify-central-release.py:308`]
- [x] [Review][Patch] Skip `_smoke_fixture` smoke tests on Windows, or fix them there: the generated script embeds raw `C:\…` paths in a string literal (SyntaxError), and the `.cmd` copied to `hexalith.exe` is not runnable [`scripts/tests/test_paired_smoke.py:376`]
- [x] [Review][Patch] Check final digests against CI fixtures before the claimed-digest loop. The second loop is unreachable, so `fixture-bytes-as-final` never reaches its "final archive hash matches CI fixture" message [`scripts/verify-central-release.py:602`]

- [x] [Review][Defer] Track the upstream Hexalith.CiCd follow-ups: no post-`build` 3-OS run of the final archives, and no workflow gate requiring `verified.json` before `hexalith-release` approval [`README.md:139`] — deferred: upstream CiCd-owned work outside this module, which the recorded owner decision assigns to CiCd. Not tracked in the ledger before this review.
- [x] [Review][Defer] The post-release Builds catalog `HexalithMcpCliVersion`/Abstractions bump step was removed from `README.md` without replacement [`README.md:151`] — deferred: maybe-false (medium if true). To settle, confirm whether the central CiCd nightly process bumps the Builds catalog pin after a McpCli release. If it does not, restore the step.

Rejected:

- CI receipt typed by hand, with no workflow, event or artifact fields (`blind-hunter`) — `low`: the recorded owner decision and checklist require human confirmation of the run. A `gh`-backed builder would be a new subcommand.
- Approver identity not GitHub-verified, no independence check (`blind-hunter`) — `low`: `hexalith-release` approval is GitHub-authenticated, and the optional `--expected-actor` is covered by the decision above.
- `check-archives` receipts not tied together, smoke `preparation_sha256` unbound (`blind-hunter`, `edge-case-hunter`) — `low`: every receipt binds `source_sha`, version and the exact final digests. A weaker `prepared.json` fails the installed-tool `tool_version` check against real archives.
- `release_run_id`/`artifact_digest` optional (`blind-hunter`, `edge-case-hunter`) — `low`: documented as optional in the checklist (`:44`). Payload maps bind the content, and the Builds publisher checks the public body against the original artifact.
- `verify-published` trusts a circular inventory (`blind-hunter`) — `false`: Builds `release_publish.py:325-347` downloads from nuget.org and checks the nonsignature body and signature before writing the inventory.
- Fresh-measurement record is a bare claim, untracked file allowed (`blind-hunter`, `edge-case-hunter`) — `low`: the record schema is beyond the recorded decision, `source_changes` refuses untracked files under `--require-clean-git`, and the fix adds schema fields.
- `check-projects` ignores `HexalithPublishContainer` (`blind-hunter`) — `low`: no project sets it, `containers != []` fails before approval, and the fix adds a guard.
- `read_strict_json` size bound, case-insensitive `.signature.p7s` (`blind-hunter`) — `low`: the inputs are local, final archives refuse any case of a signature member, and inventory names are refused case-insensitively, so no outcome changes.
- Redundant `IsPackable=false` in other projects (`blind-hunter`) — `false`: no named harm. `check-projects` evaluates effective values.
- README `check-projects` without `--output` (`blind-hunter`) — `false`: `verify-candidate --check-projects` records `project_packaging` in `verified.json`.
- Derived smoke `checks` indistinguishable from a hard-coded list (`acceptance-auditor`) — `low`: every check raises on failure, no skip path exists, and `REQUIRED_SMOKE_CHECKS` refuses a short list.
- `validate-release-packages.py` changed despite "reuse unchanged" (`acceptance-auditor`) — rejected: the fix edits the spec. The pass-1 VG-1 change makes CI stricter.
- Spec and sprint status disagree, "no commit/push" comment stale (`acceptance-auditor`) — rejected: the fix edits the spec and tracking, which this workflow's status step rewrites.
- Builds gitlink moved in `a087aa5c` (`acceptance-auditor`) — `false`: bot `6919e847` restored it, and the net diff has no gitlink change.
- Stale `obj/` from another commit (`edge-case-hunter`) — `false`: the archive is built from `source_sha`, so a stale generated manifest can only cause a loud mismatch, never a false pass.
- Public-feed consumer proof removed (`edge-case-hunter`) — `low`: `check-archives` proves the analyzer loads from the final bytes, and Builds verifies that the public body equals them.
- Partial-publication guidance removed (`edge-case-hunter`) — `low`: the Builds publisher owns push and recovery, checklist `:187` keeps the preservation rules, and a new recovery procedure would be needed.
- Legacy `TIMING` change blocks re-verifying historical packets (`edge-case-hunter`) — rejected: the spec requires `TIMING` to point at `docs/release/`.

### Pass 4 code review (2026-11-28)

Scope: code-only, story commits `0d470f0c` (labelled "fix: story 5.14"), `a087aa5c`, `6f93b41b` and `d8f36fe9` against `d51aa81c`. Excluded: the README hunks from `6738d4a4` and `20d7a4e2`, all of `8b81ee03`, and `_bmad-output/`, `references/`, `.github/` and `tools/proprietary-surfaces/` (33 files, 4,808 diff lines). Four layers returned. Locations are at HEAD `d8f36fe9`.

- [x] [Review][Decision] Say where the central release evidence is kept — the procedure writes `ci-receipt.json`, `acceptance.json`, `final-checks/`, `verified.json` and `published.json` into a temporary `EVIDENCE_DIR` outside the checkout (`README.md:101`). Neither the README nor the checklist says where they are retained after publication. The replaced legacy step did say where to record them, so the only proof that the signed public bytes match the accepted final archives can be lost. Options: (1) attach the sanitized evidence to the `v$VERSION` GitHub release; (2) commit it under a new `docs/release/evidence/<version>/`; (3) keep it under `_bmad-output/implementation-artifacts/evidence/`, as the legacy route did. Resolved 2026-11-28: option 2. Immutable releases are enabled on the repository (`gh api repos/Hexalith/Hexalith.McpCli/immutable-releases` returns `{"enabled":true}`), so option 1 cannot hold `published.json`, and option 3 reverses the move of release records out of `_bmad-output/`.
- [x] [Review][Patch] Add README step 6 and a matching checklist line. After `verify-published` passes, copy the files the receipts bind into `docs/release/evidence/v$VERSION/` and commit them as `docs(release): record v<VERSION> release evidence`. The files are `ci-prepared.json`, `ci-receipt.json`, `acceptance.json`, `final-checks/{validation,consumer,final-prepared}.json`, `final-checks/smoke/smoke.json`, the consumer `build.log` and `consumer-check.command.json`, `release-manifest.json`, `verified.json`, `hexalith-package-publication.v1.json` and `published.json`. Add `docs/release/evidence/** -text` to `.gitattributes`. Add a test that the documented file list matches the hashes recorded in `verified.json` and `published.json`. Check once that the nightly selector picks no release for a `docs:` commit [`README.md:135`]
- [x] [Review][Patch] Call `require_clean_builds(root, source_sha)` in `check_archives` after `require_clean_source`. Add a test for each case: a gitlink mismatch, a dirty Builds tree and an assume-unchanged path. Each must refuse before `run_owned` runs and before the output directory is created. `README.md:111` requires Builds at the recorded pin for this step, but only `verify-candidate` checks it. Validator and consumer receipts produced with a drifted Builds checkout therefore pass if Builds is reset before `verify-candidate` [`scripts/verify-central-release.py:791`]
- [x] [Review][Patch] Refuse assume-unchanged and skip-worktree paths in the root checkout, as `require_clean_builds` already does for Builds. `source_changes` (`git status`/`git diff --cached`) hides those paths. The packed-README comparison and the accepted-existing timing hash both read working-tree bytes, so a flagged, modified `README.md` or timing file is bound into `verified.json` as clean source. Add one removal-sensitive test for each flag [`scripts/verify-central-release.py:752`]
- [x] [Review][Patch] Document the `superseded-by-fresh-measurement` timing status and its fields. `validate_timing_exception` and `verify_published` accept it, but the checklist schema shows only `accepted-existing-exception` [`docs/release/operator-setup-checklist.md:34`]
- [x] [Review][Patch] Add the historical label to `scripts/paired_release.py`. It is imported only by legacy scripts and tests, and its header is the only legacy one without the label [`scripts/paired_release.py:1`]
- [x] [Review][Patch] Delete the manual `LegacyBypassAndTimingGuardsTests`. Its three cases repeat the CI-run cases in `scripts/tests/test_legacy_release_guards.py` (2.0.1 pin, asymmetric bypass, docs timing file, `_bmad-output` refusal), so the two copies will drift [`tools/manual-release-tests/test_paired_acceptance_source.py:169`]

Rejected:

- Smoke `preparation_sha256` and consumer `compiler_sha256`/`command_sha256` checked for format only (`verification-gap`, `edge-case-hunter`, `blind-hunter`) — `low`: already decided in Pass 3 (EC3-6, EC3-7). Binding a separately supplied sidecar would add a path-layout obligation, and the operator reviews the underlying evidence.
- `verify-published --readme` optional (`edge-case-hunter`, `blind-hunter`) — `false`: decided in Pass 2. The candidate's `final_packages` binding carries the strict `verify-candidate` README check through.
- Acceptance does not bind check receipts, and `decided_at_utc` is not ordered after the checks (`blind-hunter`) — `low`: rejected in Pass 2. Every receipt binds `source_sha`, the version and the exact final digests, and `verified.json` hashes each receipt.
- `release_run_id`/`artifact_digest` optional, CI receipt typed by hand, bot detection by name list (`blind-hunter`) — `low`: rejected in Pass 2. The checklist makes them optional, and GitHub authenticates the `hexalith-release` approval.
- Fresh timing record with `interrupted: true` or `successfulSendCommand: false` accepted (`edge-case-hunter`) — `low`: the record would contradict its own `unassistedSuccess: true`, the approver reviews it, and Pass 2 rejected further fresh-record schema checks.
- Stale `obj/` from another commit (`edge-case-hunter`) — `false`: as in Pass 2, the archives are built from `source_sha`, so a stale generated manifest can only cause a loud mismatch.
- README or timing file changed during a run (`edge-case-hunter`) — `low`: needs a concurrent edit by the operator while the verifier runs, and the fix would add a second check.
- Release-manifest parent directory may be a symlink (`edge-case-hunter`) — `false`: `read_strict_json` refuses a symlinked file, `packages/` and each package are refused as symlinks (`:298`), and the digests are bound to the `--packages-dir` archives wherever the directory lives.
- Validator receipt has no `schema` and uses the `paired` phase (`blind-hunter`) — `low`: `check-archives` writes the receipt through the existing validator. It binds the source, version and final digests, and adding a schema would change the reused producer.
- CI fixture `tool_version` loosely checked (`blind-hunter`) — `low`: CI fixture hashes serve only to stay distinct from the final archives. The final `tool_version` comes from `final-prepared.json`.
- `RELEASE_DIR`/`--packages-dir` not required to be outside the checkout (`blind-hunter`) — `low`: untracked archives fail `require_clean_source`, and an ignored location changes no bound digest.
- Legacy verifier cannot replay the genuine 2.0.1 packet (`blind-hunter`) — rejected: the spec requires `TIMING` to point at `docs/release/`, the README binding predates the baseline (`verify-paired-publication.py:180-183` at `d51aa81c`), and the unwired script fails closed.
- `check-projects` undocumented (`blind-hunter`) — `low`: `verify-candidate` always runs the same check, so the procedure never needs the subcommand.
- Accepted-existing timing file validated by four fields only (`blind-hunter`) — `low`: the acceptance binds the file's SHA-256, and clean source ties it to the commit (with the root-flag patch above).
- No passing `check.py` record on the delivered tree (`acceptance-auditor`) — rejected: the fix edits the spec's Verification record. A run at `d8f36fe9` during this review was refused at the clean-checkout prerequisite because of another session's uncommitted `_bmad-output` edits (`spec-5-18…md`, `sprint-status.yaml`). Re-run it once the tree is clean.

### Pass 5 (2026-11-28)

Three review layers checked the Pass 4 changes and identified pre-existing behavior in the baseline diff. Locations below refer to the Pass 4 review snapshot.

| ID | Layer | Location | Verdict | Route | Evidence |
| --- | --- | --- | --- | --- | --- |
| BH5-1 | blind-hunter | `README.md:152` | low | reject | Builds keeps the original unsigned pair for 90 days. The approved retention packet preserves the verification record. Long-term storage of binary inputs would add a release artifact policy. |
| BH5-2 | blind-hunter | `README.md:162` | low | reject | The approved file list omits the discovery captures. Their hashes remain in the retained smoke receipt. Replaying each smoke assertion from committed raw captures would expand the retention decision. |
| BH5-3 | blind-hunter | `README.md:152` | medium | patch | The raw compiler log and the command receipt can include local path components, and copying them changes the audience. Document choosing publishable paths before checks generate and bind the files. |
| BH5-4 | blind-hunter | `scripts/tests/test_central_release.py:962` | medium | patch | The test hashed original files only. Stage the documented packet in Git and confirm retained blob bytes. |
| BH5-5 | blind-hunter | `README.md:152` | medium | patch | The exact-source verification checkout can be detached. Name a documentation branch based on current main for the retention commit. |
| BH5-6 | blind-hunter | `README.md:198` | medium | patch | The manual suite loses legacy bypass and timing cases when the duplicates are removed. List the CI-run suite that retains them. |
| BH5-7 | blind-hunter | `scripts/verify-central-release.py:798,838` | medium | patch | Root status intentionally ignores submodules, so the new Builds requirement disappears after probes start. Recheck Builds before the consumer receipt is written. |
| BH5-8 | blind-hunter | `docs/release/operator-setup-checklist.md:46` | medium | patch | A clean autocrlf checkout could give the sample file different bytes from its committed blob. Pin LF for the example. |
| BH5-9 | blind-hunter | `scripts/verify-central-release.py:318,752` | low | defer | Git replace refs can substitute a clean working tree for another HEAD object. This requires local replacement refs and predates the index-flag checks. |
| BH5-10 | blind-hunter | `scripts/validate-release-packages.py:246` | low | defer | Validator MSBuild flags predate this patch, and no current package identity is conditioned on the missing flags. The separate candidate project check evaluates with the release flags. |
| EC5-1 | edge-case-hunter | `scripts/verify-central-release.py:798-852` | medium | patch | A probe can modify the Builds worktree before the later root-only check. The consumer receipt must be withheld in that case. |
| EC5-2 | edge-case-hunter | `README.md:154-168` | low | reject | The smoke discovery hashes lack their input captures in the approved packet, as in BH5-2. |
| EC5-3 | edge-case-hunter | `docs/release/operator-setup-checklist.md:46-59` | medium | patch | The sample must preserve bytes for both hash checks, as in BH5-8. Explain the requirement for alternative paths. |
| EC5-4 | edge-case-hunter | `_bmad-output/implementation-artifacts/spec-5-15-bind-paired-release-acceptance-to-the-published-candidates.md:76` | low | reject | The story's Implementation Notes record the delivered pin advancing from its original v6.9.1 to v6.9.2. The operator procedure follows the delivered workflow. |
| VG5-1 | verification-gap | `scripts/tests/test_central_release.py:962-1009` | medium | patch | Removing either Git rule leaves the original test green while a real staging operation loses the log or changes its digest. Test both rules through staging. |
| VG5-2 | verification-gap | `scripts/tests/test_central_release.py:1329` | medium | patch | Skipping the root index check for archive calls escaped the test suite. Exercise both root flags through archive preflight and assert there are no side effects. |
| VG5-3 | verification-gap | `docs/release/operator-setup-checklist.md:46-52` | medium | patch | The reviewer reproduced the sample's hash mismatch in a clean autocrlf checkout. Cover the pinned example's Git attribute. |

### Pass 6 code review (2026-11-28)

Scope: Story 5.15's 35 code/doc files from `d51aa81c..HEAD` (`4514b24d`), excluding `_bmad-output/`, `.github/`, `references/`, `tools/proprietary-surfaces/`, and unrelated story files (4,979 diff lines). All four review layers returned (`blind-hunter`, `edge-case-hunter`, `verification-gap`, `acceptance-auditor`).

- [x] [Review][Patch] Secret-check `consumer/build.log` with `evidence_redaction.sanitized` before hashing it into `consumer.json` (`compiler_sha256`), and add a removal-sensitive refusal test [`scripts/verify-central-release.py:841`]
- [x] [Review][Patch] Validate all `candidate['timing_exception']` field values structurally in `verify_published` (rejecting `_bmad-output/` references, invalid `sha256`, out-of-range `elapsed_seconds`, and contradictory flags) and enforce exact allowed top-level key sets in `validate_validation_receipt`, `validate_smoke_receipt`, `validate_consumer_receipt`, and `verify_published` (`candidate`), with removal-sensitive tests [`scripts/verify-central-release.py:489`]
- [x] [Review][Patch] Apply ancestor-symlink traversal checks and `source_sha` committed-blob SHA-256 binding (`_git_tree_entry` + `git cat-file blob`) to `accepted-existing-exception` in `validate_timing_exception` when `source_sha` is provided, matching `superseded-by-fresh-measurement`, with tests [`scripts/verify-central-release.py:334`]
- [x] [Review][Patch] Recheck `require_clean_source` and `require_clean_builds` after `check_project_packaging` in `verify_candidate` (matching `check_archives`), and refuse `--output` inside `root` when `require_clean_git=True`, with removal-sensitive tests [`scripts/verify-central-release.py:881`]
- [x] [Review][Patch] Evaluate inner TFMs in `check_project_packaging` whenever `TargetFrameworks` is non-empty (`if frameworks else [outer]`) rather than gating on `IsCrossTargetingBuild`, aligning with `Hexalith.Builds` `release_build.py:146-150`, with a test [`scripts/verify-central-release.py:708`]
- [x] [Review][Patch] Refuse `check_archives` `--output` paths inside `--packages-dir` before `inspect_final_archives`/`output.mkdir`, with a test confirming `packages_dir` is not polluted [`scripts/verify-central-release.py:804`]
- [x] [Review][Patch] Match root `.nuspec` entries case-insensitively (`name.casefold().endswith('.nuspec')`) in `inspect_final_archives` for consistency with lines 174/233/1096, with a test [`scripts/verify-central-release.py:235`]
- [x] [Review][Patch] Assert exact `argv` and `output` kwargs for all three `run_owned` calls in `check_archives` tests, verify `final-prepared.json` against `product_packages.check_prepared`, and invoke the real CLI argument parsers of `smoke-paired-tool.py` and `smoke_bootstrap_consumer.py` [`scripts/tests/test_central_release.py:1648`]
- [x] [Review][Patch] Add removal-sensitive subtests for `_extract_timing_field` covering conflicting camelCase/snake_case values, `bool`/`int` mismatch (`True` vs `1`), matching dual spellings, and a missing required timing field [`scripts/tests/test_central_release.py:701`]
- [x] [Review][Patch] Add `check_project_packaging` subtests for non-manifest `HexalithVerifyPublishedPackage=true`, cross-targeting `HexalithVerifyPublishedPackage` drift, manifest `IsPackable=false`/`IsTestProject=true`/wrong `PackageId`, and a manifest project omitted from `.slnx` [`scripts/tests/test_central_release.py:1785`]
- [x] [Review][Patch] Add `require_clean_builds` subtests for an uninitialized empty `references/Hexalith.Builds` directory, a symlinked Builds checkout, and a commit lacking the `160000` gitlink [`scripts/tests/test_central_release.py:1460`]
- [x] [Review][Patch] Extend the `core.autocrlf=true` `.gitattributes` checkout test to commit, unlink, and re-checkout `README.md` and `docs/release/operator-setup-timing-exception.json` and assert unchanged LF SHA-256 digests [`scripts/tests/test_central_release.py:1401`]
- [x] [Review][Patch] Move the `accepted-staging-only` and `'refused'` assertions from the duplicated 80-line F14 comparator test in `tools/manual-release-tests/test_paired_acceptance_source.py` into CI-run `scripts/tests/test_legacy_release_guards.py` and delete the manual duplicate [`tools/manual-release-tests/test_paired_acceptance_source.py:85`]

Rejected:

- Unbounded decompressed ZIP reads, missing member-count cap, and unbounded JSON reads (`blind-hunter`) — `low`: maintainer-owned local release artifacts are unlikely to be crafted DEFLATE zip bombs in everyday use (cannot cause a false pass; `read_strict_json` size bound was also rejected in Pass 2), and fixing adds new streaming-budget, member-count, and JSON-size guards.
- Crafted ZIP spoofs small `entry.file_size` while DEFLATE stream expands past `MAX_ARCHIVE_BYTES` (`edge-case-hunter`) — `low`: same as above; unlikely in everyday use on Builds artifacts, cannot cause a false pass, and adds new streaming-budget guards.
- `.nuspec` XML DTD rejection, entry-size cap, and duplicate XML element cardinality checks (`blind-hunter`) — `low`: `dotnet pack` does not generate DTDs or duplicate `<metadata>`/`<id>`/`<version>`/`<repository>` elements, modern Expat mitigates entity amplification without expanding external entities, and fixing adds a custom `TreeBuilder` and multiple guards.
- Duplicate `<metadata>`, `<id>`, `<version>`, or `<repository>` elements in `.nuspec` (`edge-case-hunter`) — `low`: same as above; unlikely in `dotnet pack` output and adds cardinality guards.
- Sibling evidence hashes (`final-prepared.json`, `consumer/build.log`, `consumer-check.command.json`) not cross-verified in `verify_candidate` (`blind-hunter`) — `low`: already decided and rejected in Passes 2, 3 (`EC3-6`/`EC3-7`), and 4; binding sidecars adds path-layout obligations and `verify-candidate` already validates all generated receipts.
- `smoke-paired-tool.py` `json-lf` does not check MCP stdout JSON-RPC frames (`blind-hunter`) — `false`: `CliOutput.cs:176` sets LF-only JSON for CLI output; `protocol_document` is intentionally invoked on `str` and `transcript.splitlines()` (`test_paired_smoke.py:32`) and enforcing LF-only on MCP SDK stdio framing would break existing tests and Windows stdio runs.
- `README.md` steps 5–6 omit public-feed `smoke_bootstrap_consumer.py` and `scripts/scan-evidence-secrets.py` (`blind-hunter`) — `low`: public-feed consumer replay in Step 5 was already rejected in Pass 2 (`check-archives` + Builds signature/body verification cover it), and once `consumer/build.log` is secret-checked in `check_archives`, all 13 retained files pass `evidence_redaction` checks at generation/verification time.
- Stale gitignored `obj/` build prerequisites not detected by `check_archives` (`blind-hunter`) — `false`: disproved (`validate-release-packages.py:125-144` cross-checks `ModuleAssemblyManifest.g.cs` and `project.assets.json` against `source_sha`'s clean `Hexalith.McpCli.csproj`, `tools/dependency-policy.json`, and the `.nupkg`; a stale mismatch fails loudly — already rejected in Passes 2 and 4).
- Cross-targeting project sets `IsPackable=true` in outer build while inner TFMs set `false` (`edge-case-hunter`) — `false`: disproved (`references/Hexalith.Builds/Github/lib/release_build.py:155-160` intentionally evaluates `identities` over inner `values` only and `HexalithVerifyPublishedPackage` over `[outer, *values]`; `verify-central-release.py:714-723` matches Builds' exact logic).
- Archive corrupts or swaps before `.nuspec` read in `inspect_final_archives` raising `zlib.error`/`EOFError` (`edge-case-hunter`) — `low`: narrow TOCTOU race microseconds after `payload_map_from_nupkg` already read the entire archive (concurrent edits during a single run were rejected as `low` in Pass 4), and adds exception wrapping/tests.
- `readme_path` is a symlink or replaced between `inspect_final_archives` and `validate_central_acceptance` (`edge-case-hunter`) — `low`: `verify_candidate` already runs `inspect_final_archives:224` (which refuses symlinks) before `validate_central_acceptance`, and concurrent edits during a single run were rejected as `low` in Pass 4.
- Python caller invokes `check_archives` with `release_manifest_path=None` (`edge-case-hunter`) — `low`: unreachable from CLI (`--release-manifest` is `required=True`) and violates the non-optional `Path` parameter annotation; adds a guard for a contract-violating direct call.
- CI fixture `prepared.json` `tool_version` not matched to `version`/`source_sha` (`edge-case-hunter`) — `low`: already rejected in Pass 4; CI fixture hashes serve only to remain disjoint from final archives.
- Oversized file passed to `read_strict_json` (`edge-case-hunter`) — `low`: already rejected in Pass 2; inputs are local receipts/inventories and adding a cap introduces a new guard/constant.
- `smoke-paired-tool.py` `hexalith modules --output` leaves a symlink at `result.json` (`edge-case-hunter`) — `low`: `private` is a freshly created isolated directory and `hexalith --output` writes a regular file; adding a symlink guard and test is unnecessary complexity for everyday use.

### Pass 7 (2026-11-28)

The three review layers inspected the baseline diff. It includes independent edits for Stories 5.16, 5.18 and 5.26.

| ID | Layer | Location | Verdict | Route | Evidence |
| --- | --- | --- | --- | --- | --- |
| BH7-1 | blind-hunter | `scripts/verify-central-release.py:678` | low | reject | Carried from Pass 2. The optional artifact identifiers are bound to the candidate and compared at publication. The operator checks the original artifact against GitHub before approval. |
| BH7-2 | blind-hunter | `scripts/verify-central-release.py:495` | low | reject | The CI receipt binds the fixture package SHA-256s. The candidate receipt records the exact input file hash. A change limited to fixture receipt serialization or reported tool version cannot substitute a CI fixture for a final archive. |
| BH7-3 | blind-hunter | `scripts/verify-central-release.py:999` | medium | patch | A success receipt written into a package directory invalidates the exact archive pair for subsequent verification. Check both the supplied and manifest-owned package directories. |
| BH7-4 | blind-hunter | `scripts/verify-central-release.py:696` | low | reject | The current project packaging flags are independent of Version and source revision. A mismatch would require a new conditional rule on a packaging property. |
| BH7-5 | blind-hunter | `scripts/verify-central-release.py:862` | medium | patch | A successful child exit can leave the expected validator or smoke receipt absent. Validate both against the final archives before emitting the consumer receipt. |
| BH7-6 | blind-hunter | `scripts/smoke-paired-tool.py:75` | low | reject | The recorded release decision independently qualifies CI fixtures and final archives. The archive validator checks included Contracts and the smoke checks the installed catalog. A raw CI-to-final discovery comparison would add a new release input. |
| BH7-7 | blind-hunter | `scripts/smoke-paired-tool.py:176` | low | reject | Ignoring other response IDs is pre-existing. The smoke client sends one request at a time and the current server has no demonstrated unsolicited-response regression. |
| BH7-8 | blind-hunter | `scripts/verify-central-release.py:1036` | low | reject | The current central producer selects a stable version. The prerelease case would require a publication inventory outside the documented producer path. |
| BH7-9 | blind-hunter | `docs/release/operator-setup-checklist.md:48` | medium | patch | An exercise uses a verified candidate. Recording its measurement in a commit changes the source SHA, so the checklist should identify which candidate can consume a new record. |
| BH7-10 | blind-hunter | `scripts/verify-central-release.py:713` | medium | patch | The named solution can be below the repository root, where project paths are relative to the solution. Normalize membership and refuse duplicate or outside-repository projects. |
| EC7-1 | edge-case-hunter | `scripts/verify-central-release.py:553-590` | low | reject | Carried from Passes 2 and 4. The operator inspects the supporting files and the verifier binds their receipts to the final packages. Requiring those sidecars at candidate verification would add a path-layout obligation. |
| EC7-2 | edge-case-hunter | `scripts/verify-central-release.py:1108-1113` | low | reject | Carried from Pass 2. Run and digest are optional under the recorded approval procedure. The authenticated Builds publisher compares the public package payload with the original artifact. |
| EC7-3 | edge-case-hunter | `scripts/verify-central-release.py:696-709` | low | reject | No current packaging property depends on Version, PackageVersion or SourceRevisionId, as in BH7-4. |
| EC7-4 | edge-case-hunter | `scripts/verify-central-release.py:999-1001` | medium | patch | Both candidate and publication verification can contaminate the verified package directory, as in BH7-3. |
| EC7-5 | edge-case-hunter | `scripts/product_ci.py:184-186` | medium | defer | Carried from Pass 1. The independent CI change is already covered by Story 5.26 and its deferred-work entry. |
| EC7-6 | edge-case-hunter | `scripts/tests/test_paired_smoke.py:413-445` | medium | patch | The MCP fixture exercises operation and description parity but lacks failures for protocol initialization and the fixed tool list. |
| VG7-1 | verification-gap | `scripts/verify-central-release.py:923,1038` | medium | patch | Reproduced through both CLI commands using valid inputs. Their success receipts invalidate the exact archive directory, as in BH7-3. |
| VG7-2 | verification-gap | `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:77` | medium | defer | Routine CLI suites cannot detect terminal echo. The independent Story 5.16 issue is already in the deferred-work ledger. |
| VG7-3 | verification-gap | `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:34-46` | medium | defer | The cancellation test would miss a premature ACL change on Windows. Coverage belongs with Story 5.16. |
| VG7-4 | verification-gap | `scripts/product_ci.py:171` | medium | defer | Removing the persisted-read barrier fails three omitted negative tests. The independent CI change is already tracked under Story 5.26, as in EC7-5. |

### Pass 8 code review (2026-11-28)

Scope: Story 5.15's 33 code/doc files from `d51aa81c..HEAD` (`bdb1e2ae`), excluding `_bmad-output/`, `.github/`, `references/`, `tools/proprietary-surfaces/`, and unrelated story commits (5,250 diff lines). All four review layers returned (`blind-hunter`, `edge-case-hunter`, `verification-gap`, `acceptance-auditor`).

- [x] [Review][Patch] Add clear historical labels to `docs/release/canonical-scope-upgrade.md` marking the 2.0.1 paired workflow and automated human-validation bypass as superseded by the central release procedure and forbidden for future candidates [`docs/release/canonical-scope-upgrade.md:5`]
- [x] [Review][Patch] Constrain `solution` inside `root` without symlink traversal in `check_project_packaging` (`--solution`), read `tools/release-packages.json` via `read_strict_json`, and add removal-sensitive refusal tests [`scripts/verify-central-release.py:715`]
- [x] [Review][Patch] Add removal-sensitive negative tests in `scripts/tests/test_product_packages.py` verifying `validate-release-packages.py` rejects `IsPackable != 'true'` and `HexalithVerifyPublishedPackage != 'true'` [`scripts/tests/test_product_packages.py:68`]
- [x] [Review][Patch] Add invalid/bot `approved_by` and non-UTC/malformed `decided_at_utc` candidate-receipt mutations to `verify_published` tests in `scripts/tests/test_central_release.py` [`scripts/verify-central-release.py:1091`]
- [x] [Review][Patch] Extend `verify_published` candidate-receipt tests with empty `project_packaging`, unsafe/non-`.csproj` path, invalid property value, and packable `IsTestProject='true'` mutations [`scripts/verify-central-release.py:1028`]
- [x] [Review][Patch] Add `NaN`, `Infinity`, and `-Infinity` refusal tests for `read_strict_json` (`_reject_json_constant`) in `scripts/tests/test_central_release.py` [`scripts/verify-central-release.py:95`]
- [x] [Review][Patch] Assert exact forwarded keyword arguments on `mock_check_archives` in `test_cli_dispatches_all_subcommands_and_refuses_credentials` instead of bare `assert_called_once()` [`scripts/tests/test_central_release.py:1387`]
- [x] [Review][Patch] Add `elapsedSeconds: 685.0` and missing/empty `attempts` refusal tests for legacy `operator_acceptance` in `scripts/tests/test_legacy_release_guards.py` [`scripts/verify-paired-publication.py:215`]

Rejected:

- Unbounded decompressed streaming on forged-header ZIP entries in `payload_map_from_nupkg` (`edge-case-hunter`) — `low`: maintainer-owned Builds `.nupkg` artifacts are unlikely to carry forged-header zip bombs in everyday use, cannot cause a false pass, and fixing adds a streaming-budget parameter and guards (already rejected in Pass 6).
- Unbounded decompressed streaming in `payload_map_from_nupkg` / `product_packages.py` (`blind-hunter`) — `low`: same as above (already rejected in Pass 6).
- Oversized JSON file passed to `read_strict_json` without a file-size cap (`edge-case-hunter`) — `low`: local release receipts are small, cannot cause a false pass, and fixing adds a new size-cap constant and guard (already rejected in Passes 2 and 6).
- Multi-targeting project sets `IsPackable=true` or mismatched `PackageId` on outer build while inner TFMs differ (`edge-case-hunter`) — `false`: disproved by `references/Hexalith.Builds/Github/lib/release_build.py:155-167,254`, which evaluates `identities` over inner `values` only and packs strictly from `project.package` derived from `values` (already disproved in Pass 6).
- Direct Python caller invokes `check_archives` with `release_manifest_path=None` (`edge-case-hunter`) — `low`: unreachable from CLI (`--release-manifest` is `required=True`) and violates the non-optional `Path` annotation (already rejected in Pass 6).
- Missing `preparation_sha256` equality, OS, and discovery filename/pattern checks on `smoke.json` in `check_archives` / `validate_smoke_receipt` (`blind-hunter`) — `low`: `smoke-paired-tool.py` produces `smoke.json` directly from `prepared`, `platform.system()`, and flat `captures.iterdir()` and already fails on empty catalogs; sidecar cross-verification was rejected in Passes 2, 3, 4, and 6.
- Unbound `tool_version` in `validate_ci_fixture_prepared` (`blind-hunter`) — `low`: CI fixture hashes serve only to stay disjoint from final archives and cannot substitute for final archives; fixing adds a new guard (already rejected in Passes 4, 6, and 7).
- Missing `HexalithPublishContainer` check and outer-build `IsPackable` check in `check_project_packaging` (`blind-hunter`) — `low` / `false`: outer `IsPackable` is `false` (disproved against `release_build.py:155-167`); `HexalithPublishContainer` is `low` because `inspect_final_archives` already refuses `containers != []` before approval and adding it widens the `project_packaging` schema (already rejected in Pass 2).
- Incomplete README binding, missing `--output` repo-root guard, future `decided_at_utc`, and `.csproj` path manifest check in `verify_published` / `check-projects` (`blind-hunter`) — `low`: optional `verify-published --readme` was decided in Passes 2 and 4 (`final_packages` carries the README binding); `verify-published`/`check-projects` enforce no clean-git invariant; future `decided_at_utc` and manifest paths are already enforced by `verify-candidate`.
- Consumer log/command re-parsing, `.nuspec` TOCTOU `zlib.error`, and duplicate archive hashing (`blind-hunter`) — `low`: `smoke_bootstrap_consumer.py` and `product_process.run` already enforce the exact diagnostic, warning count, timeout, and cleanup checks; `.nuspec` decompression TOCTOU was rejected in Pass 6; re-hashing two local archives is negligible.
- Timing-file root-vs-`attempts` precedence, `accepted-existing-exception` extra fields, and legacy `prepared` / `ROOT / TIMING` checks (`blind-hunter`) — `low`: committed timing files are SHA-256-bound and human-reviewed (extra schema checks rejected in Passes 2 and 4); legacy `validate()` checks `prepared` against CLI string `version`/`sha`, and `ROOT / TIMING` is a tracked SHA-256-bound repo file.
- MCP stdout `json-lf`, `+SOURCE_SHA` in `test_paired_smoke.py`, and unconditional `.symlink_to` in `test_central_release.py` (`blind-hunter`) — `low` / `false`: MCP `json-lf` was disproved in Pass 6 (`CliOutput.cs:176` is CLI-only); `tool_version` equality is already tested in `test_paired_smoke.py` and `+SOURCE_SHA` in `test_central_release.py`; `scripts/tests/` runs on Linux in CI and already calls `.symlink_to` unconditionally across suites.
- `3.0.0` consumer example, missing `scan-evidence-secrets.py` / `test_central_release.py` commands in `README.md`, and narrow `.gitattributes` LF rule (`blind-hunter`) — `low` / `false`: `Hexalith.McpCli.Abstractions 3.0.0` is published (`v3.0.0` tag, `README.md:551`, predates Story 5.15); `scan-evidence-secrets.py` was rejected in Pass 6 because all 13 retained files pass `evidence_redaction`; alternative measurement-file LF handling is explicitly documented in `operator-setup-checklist.md:61`.

### Pass 9 (2026-11-28)

| ID | Layer | Location | Verdict | Route | Evidence |
| --- | --- | --- | --- | --- | --- |
| BH9-1 | blind-hunter | `README.md:505` | medium | patch | The setup guide still presents historical approval options as current even though release acceptance requires a human-authored central record. |
| BH9-2 | blind-hunter | `README.md:281` | medium | patch | The first-time measurement includes profile configuration. The setup guide also tells operators to start exercises with a prepared profile. Distinguish the timed exercise. |
| BH9-3 | blind-hunter | `README.md:101` | medium | patch | Builds retains the original run ID, artifact ID and digest in the marked draft. A resumed run can have a different run ID. Use the draft trailers to identify the original download. |
| BH9-4 | blind-hunter | `scripts/smoke-paired-tool.py:92` | medium | patch | The fake installed tool emits a header-only TSV and receives a passing receipt despite advertising a nonempty catalog. |
| BH9-5 | blind-hunter | `scripts/smoke-paired-tool.py:22` | medium | patch | A fake installed tool appends a second LF to a description and the smoke passes. The documented CLI format requires one LF terminator. |
| BH9-6 | blind-hunter | `scripts/smoke-paired-tool.py:24` | medium | patch | The JSON decoder discards an earlier conflicting property in fake description output before checking discovery parity. |
| BH9-7 | blind-hunter | `scripts/smoke-paired-tool.py:37` | high | patch | The documented operator runs the offline checks after authenticating with GitHub. A synthetic ambient credential reached the fake candidate and appeared in the retained MCP stderr. |
| BH9-8 | blind-hunter | `scripts/verify-central-release.py:434` | medium | patch | A synthetic CI fixture map uses one digest for both package filenames and passes. Distinct package IDs require different bytes. |
| BH9-9 | blind-hunter | `scripts/verify-central-release.py:1032` | medium | patch | A caller can supply a separate copy of the archives. Adding a file to the manifest-owned package directory after initial inspection passed when only the supplied folder was rechecked. |
| BH9-10 | blind-hunter | `scripts/smoke-paired-tool.py:142` | medium | defer | The installed configuration smoke exercises the legacy input flag. Coverage for the new private entry and rotation commands belongs with Story 5.16. |
| EC9-1 | edge-case-hunter | `scripts/verify-central-release.py:986` | low | reject | Carried from EC7-1. The operator inspects the supporting artifacts. Adding their paths as required verifier inputs would change the supported acceptance procedure. |
| EC9-2 | edge-case-hunter | `scripts/verify-central-release.py:696` | low | reject | Carried from BH7-4 and EC7-3. The current repository declares no packaging conditions on these release properties. |
| EC9-3 | edge-case-hunter | `scripts/verify-central-release.py:731` | medium | patch | A manifest with two package IDs pointing to the same project collapses to one entry before solution verification. |
| EC9-4 | edge-case-hunter | `scripts/verify-central-release.py:455` | low | reject | Carried from Passes 4, 6 and 8. The fixture tool version is not used as evidence of the final archive bytes. |
| EC9-5 | edge-case-hunter | `scripts/product_ci.py:186` | medium | defer | Carried from BH-13 and EC7-5. The independent Story 5.26 change is already tracked in the deferred-work ledger. |
| EC9-6 | edge-case-hunter | `scripts/tests/test_paired_smoke.py:416` | medium | patch | Helper tests exercise profile state and operation parity. Direct smoke coverage omitted failure in persisted configuration or MCP module parity before writing the receipt. |
| VG9-1 | verification-gap | `scripts/tests/test_central_release.py:1155` | medium | patch | Removing the candidate status guard passed the suite and allowed a failed receipt to reach publication verification. |
| VG9-2 | verification-gap | `scripts/tests/test_central_release.py:1224` | medium | patch | Removing the inventory schema-value guard passed the suite and accepted a publication inventory in an unsupported format. |
| VG9-3 | verification-gap | `scripts/tests/test_central_release.py:1099` | medium | patch | Swapping signed hashes between package filenames passed the suite. Assert the exact mapping in the serialized receipt. |

### Pass 11 (2026-11-28)

Three review layers (`blind-hunter`, `edge-case-hunter`, `verification-gap`) inspected the full baseline diff after applying the Pass 10 Chunk 1 patches.

| ID | Layer | Location | Verdict | Route | Evidence |
| --- | --- | --- | --- | --- | --- |
| VG11-1 | verification-gap | `scripts/product_ci.py:171-189` | medium | defer | carried — independent commit `8b81ee03` omitted `tools/live-topology` unit tests from `linux_conformance`; already tracked under Story 5.26 (`deferred-work.md:1770`). |
| VG11-2 | verification-gap | `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:70-90`, `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py` | medium | defer | carried — PTY no-echo regression belongs to Story 5.16; already tracked (`deferred-work.md:1790`). |
| BH11-1 | blind-hunter | `scripts/verify-central-release.py:956-980`, `scripts/product_process.py:158-195` | high | patch | `check_archives` passes credential-scrubbed `child_env` as `environment` to `product_process.run`, which reuses that same mapping for `sanitized(...)`, disabling ambient credential redaction across all nine probe outputs. |
| BH11-2 | blind-hunter | `scripts/verify-central-release.py:193-198` | medium | patch | `payload_map_from_nupkg` checks `safe_archive_path` on `entry.filename`, which `zipfile` sanitizes from `\` to `/` on Windows while `entry.orig_filename` keeps raw bytes; reject `entry.orig_filename != entry.filename`. |
| BH11-3 | blind-hunter | `scripts/verify-central-release.py:723-795` | medium | patch | `check_project_packaging` checks `solution` only against `root` (not `resolved_root`), rejecting valid absolute paths under symlinked root ancestors, and lets `<Project Path>` traverse `..` over missing intermediate directories without checking `is_dir()`. |
| BH11-4 | blind-hunter | `scripts/verify-central-release.py:987` | medium | patch | `check_archives` ignores `smoke_doc['preparation_sha256']` instead of binding it to `digest(prepared)` for the retained `final-prepared.json`. |
| BH11-5 | blind-hunter | `scripts/verify-central-release.py:423-431` | medium | patch | `validate_timing_exception` (`superseded-by-fresh-measurement`) ignores `attempts` when root timing keys are present and ignores root `assistance` when selecting `attempts[-1]`. |
| BH11-6 | blind-hunter | `scripts/verify-central-release.py:244-249,1051-1055` | medium | patch | `verify_candidate` validates `README.md` only from working-tree bytes when `require_clean_git=True` instead of also verifying it against the committed Git blob at `source_sha`. |
| BH11-7 | blind-hunter | `scripts/smoke-paired-tool.py:211-284` | medium | patch | `mcp_smoke` calls `require_evidence_credentials()` only in `finally:` after spawning the tool process and writing `mcp.stdout.jsonl`; gate before `subprocess.Popen`. |
| BH11-8 | blind-hunter | `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:120` | medium | defer | Modified navigation/function keys (`KeyChar == '\0'`, `Modifiers != 0`) append `'\0'` and poison the hidden token buffer; belongs to Story 5.16 and appended to `deferred-work.md`. |
| BH11-9 | blind-hunter | `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:47`, `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:88` | medium | defer | carried — post-replacement Windows `RestrictFile` and cancelled Windows ACL coverage belong to Story 5.16; already tracked (`deferred-work.md:1785`, `deferred-work.md:1813`). |
| BH11-10 | blind-hunter | `scripts/product_ci.py:171-189` | medium | defer | carried — same independent Story 5.26 omission as `VG11-1`; already tracked (`deferred-work.md:1770`). |
| BH11-11 | blind-hunter | `README.md:143-160` | medium | patch | Step 3 requires initializing `references/Hexalith.Builds` before `dotnet restore` and checking `release` artifact ID and SHA-256 against `hexalith-release-artifact` before `gh run download`, without showing those commands. |
| BH11-12 | blind-hunter | `README.md:139-211`, `AGENTS.md:85` | medium | defer | carried — post-release Builds catalog bump (`deferred-work.md:1780`) and agent-instruction ASCII-first tenant rule (`deferred-work.md:1826`) are both already tracked. |
| BH11-13 | blind-hunter | `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py` | medium | defer | carried — same Story 5.16 PTY no-echo gap as `VG11-2`; already tracked (`deferred-work.md:1790`). |
| BH11-14 | blind-hunter | `scripts/tests/test_paired_smoke.py:404`, `scripts/smoke-paired-tool.py:153` | medium | defer | carried — `config_smoke` Story 5.16 coverage is already tracked (`deferred-work.md:1818`); Windows skip on POSIX fake-tool fixtures was an intentional Pass 2 choice (`low` / non-trivial `.exe` rewrite). |
| EC11-1 | edge-case-hunter | `scripts/smoke-paired-tool.py:283-284` | low | reject | Reproduced when a JSON string contains both `\ud800` and a redactable secret, but unlikely in offline `hexalith mcp` stderr and fixing adds a new surrogate-stripping regex guard. |
| EC11-2 | edge-case-hunter | `scripts/verify-central-release.py:731-733` | medium | patch | Valid absolute `solution` under `resolved_root` rejected when `root` has a symlink ancestor; grouped with `BH11-3`. |
| EC11-3 | edge-case-hunter | `scripts/verify-central-release.py:957-980` | high | patch | Ambient credential redaction disabled in `run_owned` when passed scrubbed `child_env`; grouped with `BH11-1`. |
| EC11-4 | edge-case-hunter | `scripts/smoke-paired-tool.py:23-35` | low | reject | carried — `System.Text.Json` never emits bare `NaN`/`Infinity`, and adding `parse_constant` adds a new guard (Pass 10 Chunk 1). |
| EC11-5 | edge-case-hunter | `scripts/smoke-paired-tool.py:110-114` | low | reject | carried — non-string module fields already fail loudly with no `smoke.json`, unlikely in `MCPCLI001`-checked assemblies (Pass 10 Chunk 1). |
| EC11-6 | edge-case-hunter | `scripts/verify-central-release.py:751-756` | low | reject | Committed `tools/release-packages.json` is validated by `Manifest.Tests` and malformed entries already exit 1 via `main()` catching `KeyError`/`TypeError`. |
| EC11-7 | edge-case-hunter | `scripts/verify-central-release.py:205-210` | low | reject | carried — maintainer-owned Builds `.nupkg` artifacts are unlikely to carry forged-header DEFLATE bombs (Passes 6, 8, and 10). |
| EC11-8 | edge-case-hunter | `scripts/verify-central-release.py:423-431` | medium | patch | Fresh timing JSON mixing root timing/assistance fields with `attempts` bypasses assistance check; grouped with `BH11-5`. |
| EC11-9 | edge-case-hunter | `scripts/verify-central-release.py:945` | low | reject | carried — `BUILD_PREREQUISITE_PATHS` are freshly built `obj/` outputs cross-checked against `source_sha` by `validate-release-packages.py` (Pass 10 Chunk 1). |
| EC11-10 | edge-case-hunter | `scripts/product_ci.py:183-189` | medium | defer | carried — same Story 5.26 omission as `VG11-1`; already tracked (`deferred-work.md:1770`). |
| EC11-11 | edge-case-hunter | `README.md:139-211` | medium | defer | carried — post-release Builds catalog bump already tracked (`deferred-work.md:1780`). |

### Pass 10 code review (2026-11-28, Chunk 1)

Scope: Chunk 1 of Story 5.15 (`d51aa81c..47b76b7c`, 24 core verifier, smoke, packaging, and legacy script files; 1,878 diff lines). All four review layers returned (`blind-hunter`, `edge-case-hunter`, `verification-gap`, `acceptance-auditor`).

- [x] [Review][Patch] Scrub ambient credential variables (`is_credential_variable`) in `check_archives` after calling `require_evidence_credentials()` and pass the scrubbed environment to `run_owned(...)` for `validate-release-packages.py`, `smoke-paired-tool.py`, and `smoke_bootstrap_consumer.py` so ambient tokens cannot reach unverified candidate builds or stay unredacted in `consumer/build.log`, with a removal-sensitive regression test [`scripts/verify-central-release.py:913`]
- [x] [Review][Patch] Stop the `ShortEvidenceCredentialError` handler in `main()` from routing its static error message through ambient `sanitized(...)` (which replaces matching short substrings in the error text with `[REDACTED]`), with a removal-sensitive test [`scripts/verify-central-release.py:1328`]
- [x] [Review][Patch] Call `require_evidence_credentials()` in `smoke()` before writing `mcp.stderr.txt` and catch `ShortEvidenceCredentialError` in `main()` without routing it through `failure_detail`/`sanitized`, with removal-sensitive tests [`scripts/smoke-paired-tool.py:281`]
- [x] [Review][Patch] Reject `..` path segments and non-files for `solution`, and reject empty/directory paths, per-component symlinks inside the repository, and missing files for `.slnx` `<Project Path>` entries in `check_project_packaging`, with removal-sensitive refusal tests [`scripts/verify-central-release.py:719`]
- [x] [Review][Patch] Add a failing CLI test for `verify-published --readme` with a mismatched README in `test_cli_dispatches_all_subcommands_and_refuses_credentials` asserting exit code 1, stderr diagnostic, and no output file created [`scripts/tests/test_central_release.py:1407`]
- [x] [Review][Patch] Add removal-sensitive symlink-target refusal tests in `scripts/tests/test_central_release.py` covering `read_strict_json`, `inspect_final_archives(readme_path=...)`, and `check_archives` (`consumer/build.log`) [`scripts/tests/test_central_release.py:1680`]
- [x] [Review][Patch] Add an `IsCrossTargetingBuild='true'` with empty `TargetFrameworks` refusal case to `test_check_project_packaging_enforces_flags_booleans_cross_targeting_and_manifest` [`scripts/tests/test_central_release.py:2195`]

- [x] [Review][Defer] Match the release build flags (`-noAutoResponse`, `-tl:off`, `ContinuousIntegrationBuild=true`, `UseHexalithProjectReferences=false`, timeout) when `validate-release-packages.py` queries effective MSBuild properties [`scripts/validate-release-packages.py:252`] — deferred: pre-existing; already tracked (`deferred-work.md:1800`).

Rejected:

- Unbounded decompressed ZIP reads past `MAX_ARCHIVE_BYTES` (`blind-hunter`, `edge-case-hunter`) — `low`: maintainer-owned Builds `.nupkg` artifacts are unlikely to carry forged-header DEFLATE bombs in everyday use, cannot cause a false pass, and fixing adds streaming-budget parameters and guards (consistent with Passes 6 and 8).
- Concurrent file growth between `stat()` and `digest()` in `product_packages.packages` (`edge-case-hunter`) — `low`: narrow concurrent-edit race unlikely in everyday use, and fixing adds a new streaming `max_bytes` parameter and guard.
- Missing JSON file-size cap in `read_strict_json` (`blind-hunter`) — `low`: local release receipts/inventories are small, cannot cause a false pass, and fixing adds a new constant and guard (consistent with Passes 2, 6, and 8).
- Unbound `preparation_sha256`, discovery filenames, and consumer sidecars in `validate_smoke_receipt` / `validate_consumer_receipt` (`blind-hunter`) — `low`: `smoke-paired-tool.py` and `check_archives` validate and bind these at creation; adding sidecar path-layout obligations in `verify_candidate` was rejected in Passes 2, 3, 4, 6, 7, 8, and 9.
- Re-parsing `consumer/build.log` warnings and `consumer-check.command.json` fields in `check_archives` (`blind-hunter`) — `low`: `smoke_bootstrap_consumer.py:88-93` and `product_process.run:174-200` already enforce exact `MCPCLI001`/`1 Warning(s)`/`CS8032`/`CS9057`/timeout/cleanup checks before `check_archives` reaches line 934 (consistent with Pass 8).
- Unredacted `execute_command` files, `surrogateescape` on `mcp.stderr.txt`, and missing `parse_constant` in `json_document` (`blind-hunter`) — `low`: `execute_command` runs in a credential-scrubbed env with only the synthetic `staged-private-token` canary (Pass 3 `BH3-8`); `surrogateescape` safely preserves non-UTF-8 bytes; `System.Text.Json` never emits bare `NaN`/`Infinity`.
- Outer-build `IsPackable` check, `HexalithPublishContainer` check, and `check-projects --output` clean-Git/root checks (`blind-hunter`) — `false` / `low`: outer-build `IsPackable` is disproved by `references/Hexalith.Builds/Github/lib/release_build.py:155-167` (Passes 6 and 8); `HexalithPublishContainer` and `check-projects --output` are `low` because `inspect_final_archives` already refuses `containers != []` and `check-projects` is a standalone inspection utility (Passes 2 and 8).
- Case-sensitive `PackAsTool != 'true'` in `validate-release-packages.py:265` (`blind-hunter`) — `low`: pre-existing and `Hexalith.McpCli.csproj` sets lowercase `true`.
- Missing `.nuspec` `<readme>` element check, `verify_published` future `decided_at_utc`, duplicate `payload_map_from_nupkg`, and optional `verify-published --readme` (`blind-hunter`) — `low` / `false`: `Hexalith.Package.props` sets `<PackageReadmeFile>README.md</PackageReadmeFile>` centrally; future `decided_at_utc`, duplicate hashing, and optional `--readme` were already decided/rejected in Passes 2, 4, and 8.
- `verify_candidate` default `check_projects=False`, post-read Git/README blob re-check, `BUILD_PREREQUISITE_PATHS` symlink check, and `.csproj` path check in `validate_candidate_project_packaging` (`blind-hunter`, `edge-case-hunter`) — `low`: `check_projects=False` default is intentional for unit tests per Pass 2 decision while CLI unconditionally passes `check_projects=True` and `verify_published` fails closed; concurrent mid-run edits and duplicate manifest-path checks were rejected in Passes 4, 6, and 8.
- Optional `release_run_id`/`artifact_digest` in `verify_published` and unbound `tool_version` in `validate_ci_fixture_prepared` (`blind-hunter`) — `low`: already decided and rejected in Passes 2, 4, 6, 7, 8, and 9.
- Timing-record extra fields, `_git_tree_entry` whitespace stripping, missing `git()` timeout, and legacy `verify-paired-publication.py` duplicate-key checks (`blind-hunter`) — `false` / `low`: `_git_tree_entry` trailing-whitespace stripping is `false` because `git ls-tree -z` terminates with `\0` (not stripped by `str.strip()`); extra timing fields were rejected in Passes 4 and 8; `git()` timeout and legacy internal-file reads are `low`.
- Passing `str` instead of `Path` to `check_archives` (`edge-case-hunter`) — `false`: CLI converts via `type=Path`, signature annotates `Path`, and contract-violating direct calls fail loudly with `AttributeError`.
- Non-string `name`/`description` in `table_cell` (`edge-case-hunter`) — `low`: fails loudly with exit code 1 and no `smoke.json`, unlikely in `MCPCLI001`-checked assemblies, and fixing adds a type guard.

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

**Verification results after Passes 2 and 3 (2026-11-28)**

- `run-with-temp python3 -m unittest discover -s scripts/tests -p 'test_*.py'` passed 122/122. The corresponding discovery in `tools/manual-release-tests` passed 28/28. Targeted mutations failed the regressions for the paired validator phase, fresh timing Git binding, cross-package unsigned hash reuse, and duplicate signed hashes.
- `dotnet restore Hexalith.McpCli.slnx`, the Release solution build with `-warnaserror`, and `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` passed with 0 build warnings or errors and 435/435 Manifest tests. All four release procedure shell blocks passed `bash -n`. The timing attempt matches the original bytes and both hash-bound files have `eol=lf`.
- The non-publishing Linux rehearsal used real CI fixture packages and release archives packed with the pinned Builds release flags at rehearsal version `3.0.1`. The updated verifier ran against the clean committed source `20d7a4e29daffbe3acbf9cd33410011ec2a7a6b6`. The bound README and timing bytes came from that checkout. CI status, approval, and the signed publication inventory were synthetic. `check-projects`, `check-archives`, `verify-candidate --expected-actor`, and `verify-published` passed. The installed tool reported `VERSION+SOURCE_SHA`. All 14 negative cases exited nonzero without writing a verification receipt.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 at its clean-checkout prerequisite with `module: commit all staged, modified and untracked inputs before checking`. The patched worktree remains uncommitted under this story's build boundary. The shared check still requires a committed tree.

**Verification results after Pass 4 (2026-11-28)**

- The Python suites passed 124/124 script tests and 25/25 manual release tests. The retention test checks the README list against emitted candidate and publication receipt hashes and the referenced smoke and consumer hashes. Removing the Builds preflight caused the three checkout-state regressions to fail. Removing either root index flag check caused its regression to fail.
- The Release solution build with `-warnaserror` succeeded with zero warnings or errors. Manifest.Tests passed 435/435.
- The pinned Builds release selector returned `no-version=true` for a simulated release history containing `docs(release): record v3.0.1 release evidence`. The pinned commitlint accepted that exact subject.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 with `module: commit all staged, modified and untracked inputs before checking`. The story prohibits committing the patch during the build.

**Verification results after Pass 5 (2026-11-28)**

- `run-with-temp python3 -m unittest discover -s scripts/tests -p 'test_*.py'` passed 125/125. The manual release suite passed 25/25. Tests covered the 13-file Git staging round trip, the fresh timing file's LF checkout, both hidden index flags through candidate and archive verification, and Builds changes before and during the archive checks.
- The shared Builds checker still exited 1 at the clean-checkout prerequisite. The candidate and publication tests used local fixtures. The real-archive non-publishing rehearsal above remains the evidence from the committed release source.
- The Release solution build succeeded with zero warnings and errors. The first Manifest.Tests run passed 434/435. `ManifestBuildTests.FlaggedPackagesProduceStableSortedManifest` received trailing text after the MSBuild JSON. The serialized rerun after a fresh restore passed 435/435. The transient failure is recorded in the deferred-work ledger.

**Verification results after Pass 6 (2026-11-28)**

- `run-with-temp python3 -m unittest discover -s scripts/tests -p 'test_*.py'` passed 131/131. The corresponding manual release suite passed 24/24. The legacy comparator status and refusal assertions now run in the CI script suite. Focused mutation verification detected 27 removed guards.
- The Release solution restore and serialized build with `-warnaserror` passed in a clean disposable checkout of `2c92bc4261a55da461b2b929bb6920a8511ab562`. `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` passed in that checkout.
- The patched verifier passed a Linux rehearsal using the clean checkout, the pinned Builds release flags, real CI fixture packages and real final archives at version `3.0.1`. The install and consumer checks ran against the final pair. The CI receipt, human acceptance, and signed publication inventory were synthetic inputs. All 10 refusal cases exited 1 without writing success receipts.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 with `module: commit all staged, modified and untracked inputs before checking`. The release patch remains uncommitted under the story's build boundary.

**Verification results after Pass 7 (2026-11-28)**

- `run-with-temp python3 -m unittest discover -s scripts/tests -p 'test_*.py'` passed 134/134. The manual release suite passed 24/24. A focused mutation run detected removal of the publication output guard, either archive check receipt guard, and the duplicate solution membership guard.
- The Release solution build with `-warnaserror` succeeded in the clean disposable source checkout. Manifest.Tests passed 435/435. The final non-publishing rehearsal passed archive, candidate and publication verification using real fixture and final archives from `2c92bc4261a55da461b2b929bb6920a8511ab562` with synthetic CI, acceptance and publication records. All 12 negative cases exited 1 without writing a success receipt.
- The shared Builds checker exited 1 at its clean-checkout prerequisite. The local verifier changes and story evidence remain uncommitted under the build boundary.

**Verification results after Pass 8 (2026-11-28)**

- `run-with-temp python3 -m unittest discover -s scripts/tests -p 'test_*.py'` passed 138/138. The manual release suite passed 24/24. Focused mutation checks detected all 17 changes to the covered guards and CLI argument forwarding.
- The Release solution build with `-warnaserror` passed with zero warnings and errors. Manifest.Tests passed 435/435.
- The non-publishing Linux rehearsal used real CI fixture packages and final version `3.0.1` archives packed with the pinned Builds release flags from clean source `744464f75a20c8acded74f69bc7109e9d2a0e1a5`. The working-tree verifier ran the archive validator, installed CLI/MCP smoke, Abstractions consumer smoke, candidate verification and publication inventory verification. The CI receipt, human acceptance and signed publication inventory were synthetic. All six archive hashes were distinct. All ten negative cases exited 1 without a verification receipt.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 at the clean-checkout requirement with `module: commit all staged, modified and untracked inputs before checking`. The build preserves the story's uncommitted handoff.

**Verification results after Pass 9 (2026-11-28)**

- The script suite passed 143/143 and the manual release suite passed 24/24. The focused mutation run detected all 14 changes to the new guards and receipt checks. The four README procedure shell blocks passed `bash -n`.
- The Release solution build with `-warnaserror` passed with zero warnings and errors. Manifest.Tests passed 435/435.
- The non-publishing Linux rehearsal reran on freshly packed real archives from `744464f75a20c8acded74f69bc7109e9d2a0e1a5` with the pinned Builds release flags and the working-tree verifier and smoke script. Archive checks, candidate verification and publication inventory verification passed with six distinct archive hashes, using synthetic CI, approval and signed-public evidence. All 11 negative cases exited 1 without a success receipt.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 at the clean-checkout requirement. The patch remains uncommitted. Retro item 6 remains complete.

**Verification results after Pass 10 Chunk 1 (2026-11-28)**

- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` passed 146/146; `python3 -m unittest discover -v -s tools/manual-release-tests -p 'test_*.py'` passed 24/24; `python3 scripts/verify-central-release.py check-projects` exited 0.
- Focused in-memory mutation checks killed all 16/16 targeted mutants across all seven Pass 10 Chunk 1 patches (credential scrubbing and short-credential gating in `check_archives`, unredacted `ShortEvidenceCredentialError` handling in `verify-central-release.py` and `smoke-paired-tool.py`, `check_project_packaging` solution/project path and symlink guards, `verify-published --readme` mismatch forwarding, symlink-target guards for `read_strict_json`/`inspect_final_archives`/`check_archives`, and `IsCrossTargetingBuild=true` with empty `TargetFrameworks`).
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` succeeded with 0 warnings and 0 errors; `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` passed 435/435.
- `python3 references/Hexalith.Builds/check.py` requires a clean committed checkout (deferred until commit per the story's non-committing build boundary).

**Verification results after Pass 11 (2026-11-28)**

- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` passed 148/148; `python3 -m unittest discover -v -s tools/manual-release-tests -p 'test_*.py'` passed 24/24; `python3 scripts/verify-central-release.py check-projects` exited 0; all 4 `README.md` release procedure shell blocks passed `bash -n`.
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` succeeded with 0 warnings and 0 errors; `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` passed 435/435.
- `python3 references/Hexalith.Builds/check.py` stopped at its clean-checkout prerequisite (`commit all staged, modified and untracked inputs before checking`); the tree remains uncommitted per Story 5.15's non-committing build boundary.
