---
title: '5.26 Remove CI-Script Self-Tests and Cold-Cache Rebuilds from Product CI'
type: feature
created: '2026-11-29'
status: done
review: quick
review_source: pinned
lenses_ran: [quick]
baseline_commit: '3a39e29fbea174936690fe05d9de1e37daeec49c'
story_key: '5-26-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md'
ticket: 26
baseline_revision: 3a39e29fbea174936690fe05d9de1e37daeec49c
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
- Mutate repo-root `bin/` or `obj/` during loopback, fixture, enrolled, or standalone artifact runs, or weaken dependency audits, SHA-512 checks, or loopback parity for any approved vector.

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
- [x] `tools/conformance-vectors/v1/verify_artifact.py` -- Add collision-safe warm NuGet overlay helper, drop `-m:1` on build, check restored bytes via `restored_package`, and extract snapshot/host-check helpers -- eliminates cold restores while keeping candidate verification byte-safe.
- [x] `tools/conformance-vectors/v1/check_enrolled.py` -- Verify enrolled packages against pre-built `ConformanceHost.dll` + `project.assets.json`, run `production_replay` once, and seal child `passed`/`artifact.sha512` post-replay -- eliminates 3 CI and 5 fixture isolated builds without weakening checks.
- [x] `tools/conformance-vectors/v1/run-sample-loopback.sh` & `run_packaged_process_fixture.py` -- Apply warm-cache overlay, drop `-m:1` builds, and check `productionReplay`/`production-observations` -- cuts sample-loopback time with repo `bin/`/`obj/` untouched.
- [x] `tools/live-topology/test_ci.py` & `tools/live-topology/msbuild_evaluation_tests.py` -- Move 8 real-MSBuild tests to opt-in `msbuild_evaluation_tests.py` via `_CiHooksBase` and add fast XML checks in `test_ci.py` -- removes the real MSBuild evaluations from default discovery.
- [x] `tools/conformance-vectors/v1/test_enrolled.py` & `test_process_fixture.py` -- Test every I/O Matrix case and guard removal -- protects warm-cache collision and fail-closed receipt invariants.
- [x] `tools/conformance-vectors/v1/README.md` & `tools/live-topology/README.md` -- Document new behavior and opt-in MSBuild command -- keeps docs accurate.

**Acceptance Criteria:**
- Given a clean Release build and warm NuGet cache, when `scripts/product_ci.py linux` (or `linux-conformance`) runs, then packaging, sample-validation, sample-loopback, enrolled-coverage (the full approved vector set), and live-preflight pass without mutating repo `bin/`/`obj/` or warm NuGet cache, within the ~4–6 min target.
- Given `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, then all tests pass quickly with 0 skipped, and `python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py` passes all 8 real-MSBuild tests.
- Given standalone `verify_artifact.py` with a candidate `.nupkg` (including a byte-mismatching warm-cache collision), then it restores from `frozen_feed` into a private cache and verifies or rejects with exact diagnostics.

### Review Findings (2026-12-02)

Reviewed the story changes through `904d9fa7`, checked the findings on `8520565e`, and applied all five selected patches.

- [x] [Review][Patch] **High** — Protect the build trees before writing or invalidating evidence [`tools/conformance-vectors/v1/verify_artifact.py:194`]. Both verifiers reject destinations in repository build trees. Enrollment checks linked evidence directories before invalidation, and receipt writes replace files atomically without writing through leaf links.
- [x] [Review][Patch] **High** — Bind the bytes verified and the bytes sealed to the same enrollment run [`tools/conformance-vectors/v1/check_enrolled.py:425`]. Run locks prevent shared-destination interference. Enrollment uses per-run inputs, checks the same vector bytes in validation, Core preflight and replay, and rechecks every retained input before sealing.
- [x] [Review][Patch] **Medium** — Exclude a warm package when its archive cannot be read [`tools/conformance-vectors/v1/verify_artifact.py:170`]. An unreadable or evicted archive excludes its package ID without blocking private restore.
- [x] [Review][Patch] **Medium** — Test atomic message-ID registration under replay contention [`tools/conformance-vectors/v1/test_loopback.py:1104`]. The regression forces two workers to contend and fails when the lock is removed.
- [x] [Review][Patch] **Low** — Correct the sample-validation restore claim [`tools/conformance-vectors/v1/README.md:55`]. The pack reuses existing outputs, but the default POSIX test suite performs two isolated NuGet restores from local feeds.
- [x] [Review][Defer] **Medium, unverified** — Confirm the integrated runtime target on the final revision [`_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md:68`] — deferred: the recorded integrated run took 13m 18s. Later in-range timings include separately timed phases and do not establish that the exact named entry point on the final revision meets the target. Default topology discovery recorded 18m 21s with no skips and was not timed again here.
- [x] [Review][Defer] **Medium** — Bind standalone replay reads to the retained vector digests [`tools/conformance-vectors/v1/verify_artifact.py:411`] — deferred: standalone replay already reopened vectors without expected hashes before this story. The enrollment fix does not require extending the standalone interface.
- [x] [Review][Defer] **Medium** — Recheck the standalone supporting-package closure after the build [`tools/conformance-vectors/v1/verify_artifact.py:399`] — deferred: recording the support inventory before build was pre-existing. Replay independently rechecks the flagged artifact, not every recorded supporting archive.

Before patching, 231 conformance tests, 26 product CI tests, and all 8 opt-in MSBuild tests passed. After patching, sample validation passed all 241 conformance tests and all three sample vector checks. All 173 product script tests passed. Sample loopback passed its sample, combined-package, and negative fixtures. Real production enrollment passed all 25 vectors with complete per-head observations and three sealed child receipts. Live topology preflight and the message-ID lock-removal regression passed. The integrated Linux runtime on the final revision remains unmeasured.

#### Rejected

- **Undeclared sibling dependency in the combined graph** — present in the story diff, resolved on current `main` by `b10fb9ee` and `08dc255d` (already tracked in `deferred-work.md:1899`).
- **Loss of real MSBuild coverage from default discovery** — the approved story explicitly makes those eight checks opt-in. All eight passed, and the product runner already omitted the default topology discovery.
- **Combined fixture verifies observation presence rather than full file content** — low. The fixture checks that each required observation exists while the actual replay asserts parity and requests before it passes. Expanding the fixture into a second replay validator is not needed for this change.

## Implementation Notes

- Enrollment uses the shared Release ConformanceHost for package verification and combined replay. Child seals follow replay and scope validation. The standalone verifier performs its isolated candidate build and retains independent replay evidence.
- Sample packs direct the generated nuspecs into task scratch. The fixtures use private NuGet write caches with the configured global package directory available as a fallback after collision filtering.
- Loopback replay preflights the entire selection before starting any Gateway. Six to twelve workers, depending on CPU count, use separate Gateway scripts and evidence. A failed worker stops the queue from refilling. The message ID check covers the entire selection, and the PASS lines follow input order.
- At the story baseline and verification revision, the full approved set binds 7 Parties, 4 Projects and 14 Tenants vectors. The Catalog contains 26 operations and all 8 Operation Shapes have approved coverage.

## Spec Change Log

- On 2026-11-29, recorded the implemented tasks and measured results. The acceptance check remains open for the frozen vector count and runtime criteria.
- On 2026-11-29, the user approved expressing acceptance in terms of the full approved vector set. The same vector approvals continue to bind the replay inputs.

## Review Triage Log

| Finding | Verdict | Disposition | Evidence |
| --- | --- | --- | --- |
| Blind Hunter, stale Release host | False under the stated precondition | Rejected | The gate explicitly consumes a fresh Release build supplied by its caller. The measured runs restored and built the same checkout before invoking enrollment. |
| Blind Hunter, retained vector changes before a worker reads it | High | Patched | `check_enrolled.py` passes the approved digests to `run_catalog`, which hashes the actual bytes consumed by each worker. The regression changes retained bytes after Core preflight. |
| Blind Hunter, invalid neighboring archive | Medium | Patched | An adjacent archive with an unreadable identity forces a private fallback. The selected candidate still has to match its restored archive. |
| Blind Hunter, closed prompt stderr | Medium | Deferred | The PTY probe reproduced a silently dropped prompt in `ProfileTokenInput.cs:83` from Story 5.16. |
| Blind Hunter, later package error attributed to earlier packages | Medium | Patched | An earlier package keeps its completed checks and pending seal. A failure during combined replay invalidates every unsealed child. |
| Blind Hunter, evidence destination overlaps shared build outputs | High | Patched | Enrollment refuses direct and symlink-resolved destinations inside the ConformanceHost output trees before writing evidence. |
| Blind Hunter, incomplete packaged observations | Medium | Patched | The fixture derives each required observation name from the retained vector inputs. The omission regression removes one head's error evidence for the second vector. |
| Blind Hunter, cross-vector freshness and worker cleanup | Medium | Patched | The two-vector regression rejects an ID reused across workers. The executor context waits for active workers before the profile context closes. |
| Blind Hunter, stale enrollment and sample fixture documentation | Medium | Patched | The root README now names the ConformanceHost's actual restore assets. The synchronized agent instructions are deferred separately. |
| Blind Hunter, timing evidence lacks exact invocation | Medium | Patched | Retained the measured phase arguments, the source revision and the applied conformance patch fingerprint in follow-up verification. |
| Blind Hunter, review diff omitted the Builds gitlink | Low | Corrected review artifact | The committed gitlink matches Builds v6.11.3. The refreshed snapshot explicitly renders the central gitlink diff in short format. |
| Edge Case Hunter, replay reopens an approved vector | High | Patched | The batch worker validates the bytes it parses, including when an input changes after preflight. |
| Edge Case Hunter, enrollment writes into shared outputs before rejecting | High | Patched | The evidence location guard precedes creation and invalidation of receipts. |
| Edge Case Hunter, non-string restore hash escapes as AttributeError | Medium | Patched | Restore and cache metadata hash type errors now carry the offending source and a structured verification failure. |
| Edge Case Hunter, combined dependency resolution can mask a package's undeclared reference | Medium | Deferred | Per-package Catalog selection uses the combined Release host's dependency graph. Independent candidate verification remains available for package admission. |
| Verification Gap, cross-vector duplicate ID survived a guard removal | Medium | Patched | The two-vector test fails if the seen-message set is scoped to a worker. |
| Verification Gap, warm fallback can disappear without failing checks | Medium | Patched | The real restore fixture provides a dependency only through the fallback and checks that the private cache contains only the candidate. The shell fixture also checks the configured fallback at the sample entry point. |
| Verification Gap, packing can write a nuspec into shared `obj` | Medium | Patched | The shell entry-point test checks both pack gates, and a disposable guard-removal run showed it catches the shared write. |
| Verification Gap, cancellation plus terminal cleanup failure has manual coverage only | Medium | Deferred | This concerns Story 5.16's credential entry. Its manual fault-injection evidence remains recorded. |
| Verification Gap, symlink spelling above a test checkout | Low | Patched | The fingerprint uses the canonical checkout root and still rejects symlinks inside its output trees. |
| Verification Gap, synchronized agent guidance still requires a post-loopback restore | Low | Deferred | The sample loopback uses a private source copy and leaves the original build graph intact. |
| Quick, linked output leaves stale enrollment success | High | Patched | On a rejected rerun, replace the parent report and invalidate regular child seals before returning the linked-directory error. Do not write through links or remove evidence owned by a different run. |
| Quick, an early pack failure leaves its sibling working under the cleanup trap | Medium | Patched | The shell joins both pack jobs before propagating the first failure and removing scratch. The failure fixture checks that the sibling still sees its feed. |
| Quick, ordered eager replay hides a worker failure while starting more vectors | Medium | Patched | Refill the bounded worker window only after checking completed futures. Join active workers on error and print success messages in input order. |
| Quick, profile cleanup assertion looked in the wrong directory | Medium | Patched | The test checks the actual profile path passed to the subprocess, both during the session and after a mid-session error. |
| Quick, fast default topology discovery has no current evidence | Medium | Acceptance open | The full default suite passed all 415 tests with zero skips, but ran for 29m 04.88s even with the eight real-MSBuild tests excluded. The on-demand speed criterion is not met on this checkout. |
| Quick, the split conformance timing does not cover the legacy combined command | Medium | Verification | A clean combined run passed package staging and smoke but stopped at the proprietary-surface census before conformance. The split timing still measures the shipped conformance gate. |
| Quick, enrollment and standalone verification share child receipt files without a shared lock | High | Patched | Both writers now hold the same child lock through receipt publication. Regressions cover a stale child already locked by standalone verification and a fresh child being replayed by enrollment. |
| Quick, standalone replay exits before the retained archive is rechecked | Medium | Patched | The candidate verifier now rehashes the retained archive before sealing. A regression changes the archive after replay reports success and requires `failed` without `artifact.sha512`. |
| Quick, signalled sample packing can clean scratch before both jobs exit | Medium | Patched | `INT` and `TERM` preserve their exit codes and trigger cleanup that signals and joins both active pack jobs before deleting scratch. The subprocess regression signals only the shell and checks both workers still see the feed during shutdown. |
| Verification, the collision regression could report an unrelated worker failure first | Medium | Patched | The successful registration worker now waits until the scheduler observes the colliding worker's error before ending its fixture. This changes test synchronization only. |
| Quick, default topology discovery is still not fast | Medium | Deferred performance follow-up | Carried. The previously checked 29m 04.88s excludes all eight real-MSBuild checks. The product gate omits the suite and the independent synthetic-hook cost remains open. |
| Quick, combined Linux acceptance needs a clean source with the approved census amendment | Medium | Verified | The exact combined command passed in 227.12 seconds on a clean disposable validation commit containing the amendment and review fixes. |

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

**Results, 2026-11-29**

- In a disposable checkout, candidate `c35131d0a3dcbff811409a3414b0e1a9b41f7f2f` on `0a6711ef286fb812fb4df27e990f5930937d7186` passed Release restore and build, Linux packaging, and `scripts/product_ci.py linux-conformance`. The conformance lane passed sample validation, sample loopback, enrollment and live preflight in 13m 09s. The approved 25-vector replay returned `fullV1Accepted: true` across 3 packages, 26 Catalog operations and 8 Operation Shapes. The `src` and `tests` build-output fingerprints matched before and after conformance. The whole-cache comparison was inconclusive because concurrent FrontComposer package installs changed the shared cache.
- The Python conformance suite passed 219 tests and the product script suite passed 153. Default live-topology discovery passed 318 tests with zero skips in 28m 39s. The 8 opt-in MSBuild tests passed in 2m 55s. The local timings leave the speed criteria open.
- The real standalone candidate collision check passed and preserved the conflicting warm archive byte for byte. Guard-removal checks failed as expected for collision exclusion, restored archive matching, lint scoping, build immutability and sealing after replay.
- `python3 references/Hexalith.Builds/check.py` passed in the aligned disposable checkout, including the CI/CD guard and all six ordinary .NET test projects.

**Follow-up verification, 2026-11-29**

- On committed `c85cf691e9be065a9505f328387ebe74bf59c90f`, Linux packaging passed in 18.49s and `scripts/product_ci.py linux-conformance` passed in 13m 18s. The conformance gate preserved the Release build outputs and the warm package cache fingerprints.
- The three-vector batches passed all five conformance phases in 6m 59s while a separate product benchmark and topology checks were running. The build output and warm package cache fingerprints matched. Enrollment passed all 25 approved vectors, 26 Catalog operations and eight Operation Shapes. Live preflight and Integration.Tests discovery agreed on 22 plan-backed vectors. Discovery also found the independent smoke and boundary cases.
- A repeat with one product benchmark running passed the five conformance phases in 5m 41s. The 7,198 Release output and warm package cache files had identical before-and-after SHA-256 fingerprints. All three enrolled child receipts sealed after production replay returned full-v1 acceptance.
- Standalone verification restored an exact sample candidate and replayed its three vectors with a byte-mismatching archive cached under the same identity. The conflicting warm archive retained its SHA-512. The shared Builds checker passed all six ordinary .NET test projects on the committed revision. The opt-in MSBuild suite passed all eight tests in 2m 44s.
- Default topology discovery passed 318 tests with zero skips in 18m 21s, down from the previously recorded 28m 39s. The shell-hook fixtures reuse preparations across independent execution refusals and avoid redundant interpreter starts for unchanged synthetic executables.
- The post-review run on `c85cf691e9be065a9505f328387ebe74bf59c90f` applied the conformance patch with SHA-256 `d21c94aaa65ec5b81af1386351a4413482f7a2fb2e3468a07e134b76f0b3499a`. Release restore and build passed. The five `linux-conformance` phase commands ran individually in order from the updated worktree and took 5m 25s in total. All 7,198 build output and warm package cache fingerprints matched. The run passed 153 product script tests, 228 conformance tests, all real sample and candidate checks, 25-vector production replay, and live preflight for 22 approved selections. All 14 enrolled coverage tests and the 105 affected live-topology checks also passed.
- Disposable guard removals triggered the new tests for evidence destinations, retained vector hashes, cross-vector message IDs, fallback-only dependencies, private pack outputs, and complete replay observations.

**Integrated verification, 2026-12-02**

- On `383a7e9f6583539d9239a0fdf8a411923ec01531`, the exact `scripts/product_ci.py linux-conformance` command passed in 7m 09s after a fresh Release restore and build with a private warm NuGet cache. SHA-256 fingerprints matched for all 3,145 build-output and 4,408 cache files. The run passed 173 product script tests, 241 conformance tests, the real sample and combined-package fixtures, full enrollment of all 25 approved vectors (26 operations, eight shapes and three sealed receipts), and live preflight for all eight plans. The runtime target remains open. Sample loopback took 209s and enrollment took 120s, together accounting for 77% of the run.
- The aligned Hexalith.Builds v6.13.0 checker passed its ownership guard, Release build and all six ordinary unit suites on the same revision.

**Follow-up optimization & verification, 2026-12-06**

- Added workspace-safe execution speedups without touching `src/**` or weakening any integrity, isolation, or parity check:
  - `tools/conformance-vectors/v1/run_loopback.py`: scaled `REPLAY_WORKERS` (`min(12, max(6, cpu_count * 2))`), removed the per-chunk `workers.map` barrier, cached `--manifest-catalog` per `HeadProcess` instance (`_manifest_catalog`), and reused persistent MCP stdio sessions (`_mcp_session`) across sequential vector steps when `diagnostics is None and type(head) is HeadProcess`.
  - `tools/conformance-vectors/v1/run_packaged_process_fixture.py`: parallelized `sdk_response_cases` across shape-complete vector batches (`ThreadPoolExecutor`) and parallelized the 15 `--validate-vectors` mutation checks.
  - `tools/conformance-vectors/v1/verify_artifact.py`: parallelized `describe <op> --lint --strict` subprocesses in `check_host` while preserving exact `operations` ordering in checks/findings and JSON-safe stringified commands.
  - `tools/conformance-vectors/v1/validate.py`: memoized compiled JSON Schema validators via `@lru_cache` (`_compiled_vector_validator`).
  - `tools/conformance-vectors/v1/run-sample-loopback.sh` & `run-sample-validation.sh`: removed `-m:1` from `dotnet pack` and ran `Abstractions` and `Sample.Contracts` packs concurrently in `run-sample-loopback.sh` with separate `NuspecOutputPath` directories.
  - `tools/live-topology/live_plans.py`: parallelized `validate_call` selection validation in `preflight` across workers.
- Added targeted regression tests in `test_loopback.py`, `test_enrolled.py`, `test_validate.py`, and `test_live_plans.py`.
- Post-edit sequential timed run of all five `linux-conformance` child steps against uncommitted `d9fea1af` finished in **205.33s (3m 25.33s)** vs baseline **370.66s (6m 11s)** (including `catalog_benchmark`): `scripts/tests` (207 tests, 8 Windows-only skipped) `54.30s`, `sample-validation` (256 tests + sample pack/validation) `10.42s`, `sample-loopback` `95.10s`, `check_enrolled` (`full-v1 acceptance: True`, 3 packages, 8 shapes, 25 vectors) `34.00s`, and `live-preflight` `11.51s`.
- All 6,332 repo `src/**/bin|obj` and `tests/**/bin|obj` files kept identical SHA-256 fingerprints before and after execution. Focused post-edit checks also passed `test_live_plans.py` (51 tests), `EnrolledModuleCoverageTests` (14/14), `scripts/check-agent-instructions-sync.sh`, and `git diff --check`. (`scripts/product_ci.py linux-conformance` and `references/Hexalith.Builds/check.py` both refuse uncommitted working trees and await commit to verify the integrated entry point on a clean checkout.)

**Build review follow-up, 2026-12-06**

- The [integrated split-gate verification](../../../../implementation-artifacts/spec-deferred-integrated-linux-timing.md#integrated-verification-on-2026-12-06) recorded 182.19 seconds on clean `7b2346496db02cb196c9dbd743a59a81f3eb9399`. This measures `python3 scripts/product_ci.py linux-conformance`, not the legacy combined command.
- On the same clean revision, `HEXALITH_CI_PYTHON="$(command -v python3)" python3 scripts/product_ci.py linux` passed production package staging, installed-tool smoke and bootstrap-consumer smoke. It exited 1 in 54.44 seconds at `tools/proprietary-surfaces/v1/check.py`, before reaching conformance. The census rejected the unapproved `Github/split-publication/tests/fixtures/protected-publisher-v4.json` publication signal and six exclusions at the new Hexalith.Builds pin `53afd9e9f88fc6c18533769b4c80dd6028d38feb`. Subsequent comparison confirmed that all six existing files match their previously approved bytes. No gate was bypassed or changed.
- After the four review fixes, Release restore and build and all six conformance phases passed in a disposable copy of that revision with the review patch applied (SHA-256 `4688784a15d7d41434d62f7776a8845324a0a1b67f5ce72763676f8f003227e1`). The phases took 235.13 seconds together. The strict Catalog benchmark passed, the product script suite had 199 passes and eight platform skips, and sample validation passed 258 tests and three vectors. Sample loopback, the packaged and negative fixtures, all 25 enrolled vectors (three packages, eight shapes, full-v1 acceptance) and live preflight passed. All 3,172 build-output and 4,409 private warm NuGet package files kept identical content fingerprints. This is phase-level evidence on the uncommitted review patch, not a clean-SHA integrated timing.
- Disposable reversions showed that the four focused regressions catch early pack cleanup, stale success at a rejected destination, eager replay scheduling and omitted profile cleanup.
- The pinned Hexalith.Builds checker passed on clean `7b2346496db02cb196c9dbd743a59a81f3eb9399`, including the CI/CD ownership guard and all six ordinary Release test projects (2,912 passes, 28 conditional skips).
- Default live-topology unittest discovery passed all 415 tests with no skips in 29m 04.88s. It does not include the eight opt-in real-MSBuild tests and is not part of blocking product CI. All eight opt-in tests passed in 123.15 seconds.
- The maintainer approved [census amendment 1.0.27](../../../../../tools/proprietary-surfaces/v1/amendments/1.0.27-approval.json). The direct census passed with the candidate amendment against all 18 committed root pins from `07dedf7f649f4188438d355dcd808a9bb58ef6cc`. All 590 reported observations were approved and all 234 census self-tests passed. The report SHA-256 is `f345bee74a4c7a0bad9e81c88f152e2378404286669cb02808764c16ee14c3ee`. The combined Linux command still needs a clean revision containing the amendment.

**Resumed build review, 2026-12-07**

- Patched concurrent enrollment and standalone child receipt writes, the standalone artifact hash check after replay, and cancellation cleanup for both sample packs. All 261 conformance tests passed in isolation. Disposable guard removals made the focused regressions fail for all three changes.
- The first clean disposable `python3 scripts/product_ci.py linux` run, on `8c431cebd07094a27ba85e9243991ff036d5b7fa`, passed packaging, the census, the Catalog benchmark, and the product script suite. It exited 1 in 107.00 seconds in sample validation, where the winner's fixture error could race the expected message-ID rejection. The fixture now synchronizes with the scheduler. The corrected test passed 100 consecutive runs.
- After a fresh Release restore and build, the exact `python3 scripts/product_ci.py linux` command passed in **227.12 seconds (3m 47.12s)** on clean disposable `dc031269656bce7efee37f87a2d745ac9526415d` with approved amendment 1.0.27. All package, census, Catalog benchmark, product script, sample validation, sample loopback, enrollment and live-preflight checks exited 0. Enrollment passed all 25 approved vectors across three packages, 26 operations and eight shapes, with `fullV1Accepted: true` and three sealed child receipts. Before and after the entire gate, SHA-256 fingerprints were identical for all 3,172 build-output files and 4,409 private warm NuGet files. Restore and build time is excluded from the gate timing. The validation commit was made only in the disposable checkout.
- Standalone candidate verification passed all three sample vectors with `--expected-hash` and a different archive under the same package identity in the warm cache. The conflicting archive's SHA-512 was unchanged. All eight opt-in MSBuild evaluations passed in 109.51 seconds.
- The pinned `python3 references/Hexalith.Builds/check.py` passed on the same clean validation commit, including the CI/CD ownership guard and all six ordinary Release test projects (2,912 passed, 28 conditional skips).
- Three targeted default-topology cases passed in 37.92 seconds. Two synthetic-hook cases accounted for 37.90 seconds, with no real MSBuild. This supports a separate profiling follow-up without changing which local tests run by default or restoring them to product CI.

### Product Owner acceptance, 2026-12-07

The owner accepted this story with local topology discovery speed deferred to the [existing profiling follow-up](../../../deferred-work.md#L1947). Default discovery passed 415 tests with zero skips, and the eight opt-in MSBuild evaluations passed separately. The local suite remains outside blocking product CI and keeps its coverage.

The [hosted CI run](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/47787129247) on merge commit `4470b49f87168b66a030c43a337ed8315291e6d9` passed. Its preparation receipt binds that SHA, and its full live receipt records eight vectors and all three independent cases passed, with no failed or skipped vectors. This is separate from the 227.12-second disposable combined Linux run above.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R11 (FR-20), R16 (NFR-7).

As a McpCli maintainer, I need `scripts/product_ci.py linux` to finish in ~4–6 minutes instead of ~55 minutes by stopping CI-script self-tests in the blocking product gate and eliminating redundant empty-cache NuGet downloads and single-threaded rebuilds. McpCli owns `scripts/product_ci.py` and the conformance-vector scripts. [AD-16, NFR-7, AGENTS.md CI policy](../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md)

- Remove the `tools/live-topology` Python `unittest` suite (~29.5 min) from `scripts/product_ci.py linux` so blocking product CI checks product behavior rather than CI scripts themselves (per `AGENTS.md` / `hexalith-llm-instructions.md`). Refactor the slow `dotnet msbuild` subprocess cases in `tools/live-topology/test_ci.py` to mock MSBuild or separate into an opt-in local suite so on-demand execution runs quickly.
- Eliminate empty temporary `NUGET_PACKAGES` cold restores and redundant `-m:1` rebuilds in `tools/conformance-vectors/v1/run-sample-loopback.sh`, `run_packaged_process_fixture.py`, and `check_enrolled.py` / `verify_artifact.py`: reuse the warm runner NuGet package cache (read-only / isolated feed overlay for local sample packages) and the already-built Release outputs without mutating shared `bin/` or `obj/` assets.
- Avoid redundant per-module isolated host rebuilds in `check_enrolled.py` where restored-package integrity (`project.assets.json` + archive SHA-512), inventory coverage, shape coverage, and `production_replay` already verify the exact restored production graph, while keeping `verify_artifact.py` available for standalone candidate-package verification.
- Verify `scripts/product_ci.py linux` completes with all package, sample-validation, sample-loopback, enrolled-coverage, and live-preflight checks passing and records its wall-clock reduction.
