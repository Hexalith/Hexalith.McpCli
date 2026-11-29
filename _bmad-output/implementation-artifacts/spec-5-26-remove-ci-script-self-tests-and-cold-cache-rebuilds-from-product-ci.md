---
title: '5.26 Remove CI-Script Self-Tests and Cold-Cache Rebuilds from Product CI'
type: 'feature'
created: '2026-11-29'
status: 'in-progress'
baseline_commit: '3a39e29fbea174936690fe05d9de1e37daeec49c'
story_key: '5-26-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-5-context.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `scripts/product_ci.py linux` historically took ~55m 42s due to `tools/live-topology` real-MSBuild self-tests (~29m 23s, already removed from `product_ci.py` in `8b81ee03` but still slow on demand), cold `NUGET_PACKAGES` restores with `-m:1` rebuilds in `run-sample-loopback.sh`, `run_packaged_process_fixture.py`, and `verify_artifact.py` (~13m 36s), and 3 redundant per-module isolated host rebuilds inside `check_enrolled.py` (~9m 11s).

**Approach:** Move the 8 real-MSBuild tests (174 calls) from `tools/live-topology/test_ci.py` into an opt-in local module with fast XML checks retained in `test_ci.py`; reuse the warm NuGet cache read-only via a collision-safe fallback overlay and parallel `dotnet build` (no `-m:1`); and verify enrolled packages in `check_enrolled.py` directly against the pre-built Release `ConformanceHost.dll` + `obj/project.assets.json` before `production_replay`, keeping `verify_artifact.py` intact for standalone candidates.

## Boundaries & Constraints

**Always:**
- Keep `scripts/product_ci.py` free of `tools/live-topology` unittest discovery while preserving `scripts/tests`, conformance gates, and Story 5.25-2 `--live-preparation` SHA/receipt sealing.
- Confine isolated restore writes to a private temp `NUGET_PACKAGES` so sample/candidate `.nupkg`s never pollute the warm cache; exclude any warm-cache package colliding with different SHA-512 bytes.
- Preserve every `check_enrolled.py` check: restored-package integrity (`project.assets.json` + `.nupkg.metadata` + `.nupkg.sha512`), single-read TOCTOU input snapshots, empty `--full-catalog` diagnostics, strict discovery, per-module `describe --lint --strict`, Operation Shapes (`--manifest-catalog`), `--inventory`, non-failing `reported: …`, `v1-scope.json`/`--local`, shared `ConformanceHost` output immutability, and fail-closed `artifact.sha512` + child `result: passed` sealed only after `production_replay` succeeds.
- Keep standalone `verify_artifact.py` (`--expected-hash`, `--inventory`, `--accepted-lint`, `align_candidate_dependencies=True`) and helper signatures imported by `live_plans.py` / `run_loopback.py` intact, and keep `references/Hexalith.Builds/check.py` passing.

**Never:**
- Edit `src/**`, `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/**`), `scripts/smoke_bootstrap_consumer.py`, or `tests/Hexalith.McpCli.AppHost/NativeCatalogTool.cs`.
- Mutate repo-root `bin/` or `obj/` during loopback, fixture, enrolled, or standalone artifact runs, or weaken dependency audits, SHA-512 checks, or 26-vector loopback parity.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Warm fallback, clean | Warm cache has transitives; feed has `Sample.Contracts@1.0.0` | Restores transitives read-only; unpacks feed `.nupkg` only into private `NUGET_PACKAGES` | Missing warm cache falls back to private restore |
| Warm fallback, same bytes | Warm cache has enrolled `.nupkg` matching feed SHA-512 | Fallback allowed; `restored_package` verifies across `assets['packageFolders']` | Any content/sidecar/archive hash mismatch fails closed |
| Warm fallback, byte mismatch | Candidate `.nupkg` collides with different warm-cache bytes | Excludes colliding package ID (filtered POSIX symlink dir or cold fallback) so candidate restores from `frozen_feed` | Archive SHA-512 mismatch fails closed |
| Production-host enrolled check | Pre-built Release `ConformanceHost.dll` + `project.assets.json` + enrolled packages | 0 isolated builds; checks catalog/discovery/lint/shapes/inventory per package, runs `production_replay`, then writes `artifact.sha512` and `passed` | Missing/symlinked host, mutated `bin/`/`obj/`, or any check/replay failure leaves no `artifact.sha512` |
| Multi-module lint isolation | Combined host with >=2 modules; module B has unapproved lint | Per-package `describe --lint --strict` scopes to `manifest_shapes(..., package_id)` operations | Module B fails `check_lint` without affecting module A |
| Opt-in real-MSBuild tests | `unittest discover -s tools/live-topology -p 'test_*.py'` vs `msbuild_evaluation_tests.py` | Default runs fast (0 skipped) with XML checks; opt-in runs all 8 real-MSBuild tests (174 calls) | XML or MSBuild drift fails its suite |

</frozen-after-approval>

## Code Map

- `tools/conformance-vectors/v1/verify_artifact.py` (L92–121, L212–316) -- Add collision-safe warm-cache overlay helper (plus CLI helper for bash), drop `-m:1` on `dotnet build`, verify restored artifact via `restored_package` across `assets['packageFolders']`, and extract reusable snapshot/check helpers.
- `tools/conformance-vectors/v1/check_enrolled.py` (L94–249) -- Replace per-package `verify(...)` builds (L213–216) with pre-built `ConformanceHost.dll` checks + `before`/`after` immutability hashing; run `production_replay` once; seal child `verification.json` (`passed`) and `artifact.sha512` only after replay passes. Keep `live_plans.py` helper signatures unchanged.
- `tools/conformance-vectors/v1/run-sample-loopback.sh` (L18–25) & `run_packaged_process_fixture.py` (L214–282, L318–337) -- Use warm-cache overlay without blanking warm HTTP cache, drop `-m:1` on `dotnet build`, and assert `productionReplay` / `production-observations` alongside `verified` receipt fields.
- `tools/live-topology/test_ci.py` (L960–1072, L1386–1553) & `msbuild_evaluation_tests.py` (new) -- Extract non-`TestCase` `_CiHooksBase`; move 8 real-MSBuild tests + `assert_current_source_project_graphs` to opt-in `msbuild_evaluation_tests.py`; add fast XML checks in `test_ci.py`.
- `tools/conformance-vectors/v1/test_enrolled.py` (L361–764, L1045–1160) & `test_process_fixture.py` -- Update mocks for warm fallback & production-host checks; add guard-removal tests for collision exclusion, lint scoping, immutability, and fail-closed `artifact.sha512`.
- `scripts/product_ci.py` (L171–190) & `scripts/tests/test_product_ci.py` (L226–262) -- Already omit `tools/live-topology` unittests (`8b81ee03`); verify untouched.
- `tools/conformance-vectors/v1/README.md` & `tools/live-topology/README.md` -- Document production-host enrolled checks, warm-cache overlay, standalone `verify_artifact.py`, and `msbuild_evaluation_tests.py`.

## Tasks & Acceptance

**Execution:**
- [ ] `tools/conformance-vectors/v1/verify_artifact.py` -- Add collision-safe warm NuGet overlay helper, drop `-m:1` on build, check restored bytes via `restored_package`, and extract snapshot/host-check helpers -- eliminates cold restores while keeping candidate verification byte-safe.
- [ ] `tools/conformance-vectors/v1/check_enrolled.py` -- Verify enrolled packages against pre-built `ConformanceHost.dll` + `project.assets.json`, run `production_replay` once, and seal child `passed`/`artifact.sha512` post-replay -- eliminates 3 CI and 5 fixture isolated builds without weakening checks.
- [ ] `tools/conformance-vectors/v1/run-sample-loopback.sh` & `run_packaged_process_fixture.py` -- Apply warm-cache overlay, drop `-m:1` builds, and check `productionReplay`/`production-observations` -- cuts sample-loopback time with repo `bin/`/`obj/` untouched.
- [ ] `tools/live-topology/test_ci.py` & `tools/live-topology/msbuild_evaluation_tests.py` -- Move 8 real-MSBuild tests to opt-in `msbuild_evaluation_tests.py` via `_CiHooksBase` and add fast XML checks in `test_ci.py` -- makes default `unittest discover` run in seconds.
- [ ] `tools/conformance-vectors/v1/test_enrolled.py` & `test_process_fixture.py` -- Test every I/O Matrix case and guard removal -- protects warm-cache collision and fail-closed receipt invariants.
- [ ] `tools/conformance-vectors/v1/README.md` & `tools/live-topology/README.md` -- Document new behavior and opt-in MSBuild command -- keeps docs accurate.

**Acceptance Criteria:**
- Given a clean Release build and warm NuGet cache, when `scripts/product_ci.py linux` (or `linux-conformance`) runs, then packaging, sample-validation, sample-loopback, enrolled-coverage (all 26 vectors), and live-preflight pass without mutating repo `bin/`/`obj/` or warm NuGet cache, within the ~4–6 min target.
- Given `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, then all tests pass quickly with 0 skipped, and `python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py` passes all 8 real-MSBuild tests.
- Given standalone `verify_artifact.py` with a candidate `.nupkg` (including a byte-mismatching warm-cache collision), then it restores from `frozen_feed` into a private cache and verifies or rejects with exact diagnostics.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- expected: exit 0.
- `python3 -m unittest discover -v -s tools/conformance-vectors/v1 -p 'test_*.py'` & `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` -- expected: all pass.
- `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` -- expected: fast pass, 0 skipped.
- `python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py` -- expected: all 8 pass.
- `bash tools/conformance-vectors/v1/run-sample-validation.sh Release && time bash tools/conformance-vectors/v1/run-sample-loopback.sh` -- expected: exit 0, repo `bin/`/`obj/` unchanged.
- `time python3 tools/conformance-vectors/v1/check_enrolled.py --output /tmp/mcpcli-526-enrolled` -- expected: exit 0, `fullV1Accepted: true`.
- `time env HEXALITH_CI_PYTHON="$(which python3)" python3 scripts/product_ci.py linux` -- expected: exit 0 (~4–6 min target).
- `python3 references/Hexalith.Builds/check.py` -- expected: exit 0.
