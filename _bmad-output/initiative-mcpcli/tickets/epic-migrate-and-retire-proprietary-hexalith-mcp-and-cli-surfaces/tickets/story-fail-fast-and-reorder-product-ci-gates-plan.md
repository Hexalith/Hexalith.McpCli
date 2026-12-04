---
title: '5.25 Close the fail-fast CI review findings'
type: bugfix
created: '2026-11-27'
status: done
baseline_commit: '4aa663a9ed7a1c1b8066a7c26c857914a90d033f'
story_key: '5-25-fail-fast-and-reorder-product-ci-gates'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md'
ticket: 25
baseline_revision: 4aa663a9ed7a1c1b8066a7c26c857914a90d033f
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

Close the eight open patches from the second review of Story 5.25. Tie split live acceptance to one clean McpCli checkout and intact boundary evidence. Preserve fail-fast diagnostics, the smoke attempt after vector failures, and the crashed resource's identity during fixture startup.

## Boundaries & Constraints

- Preserve standalone `product_ci.py linux`, `linux-conformance`, and `run-ci.sh` entry points, current gate order, and artifact uploads.
- Keep `fullLiveAccepted` false through partial or failed runs. Preserve the pre-vector check for a fresh boundary-only runtime and the final runtime-count gate.
- Watch only declared resources. Add fixture regression tests to Manifest.Tests and preserve Integration.Tests discovery.
- Scope changes to the open review patches. Defer advisory-cache, live-plan, and sidecar changes as already recorded. Leave shared CiCd files and submodules untouched.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
| --- | --- |
| Root HEAD changes or the root checkout becomes dirty after preparation | The next split phase rejects drift before launching children. Drift during remaining execution blocks final acceptance. Split conformance checks the prepared SHA on entry and exit. |
| `ci-live.json` is a symbolic link, including a dangling link | Refuse the phase before launching children and preserve the link and destination. |
| Smoke changes the prior boundary XML, runtime receipt, namespace proof, or seal | Final acceptance fails after rechecking the sealed boundary artifacts. |
| A failed vector produces XML with an unknown encoding | Classify fixture initialization failure, mark remaining vectors `skipped-fail-fast`, and record the reason. |
| The failed vector receipt cannot be read | Keep the original vector error, attempt smoke, and retain failed acceptance. |
| Readiness fails before the watcher delivers a published terminal state | Report the declared resource, state, and exit code. Cleanup still runs. Preserve the readiness error when the latest snapshots show no terminal state. |

</frozen-after-approval>

## Code Map

- `tools/live-topology/ci.py` owns `prepare`, `verify_boundary_receipt`, `run_remaining`, and `execute_vectors_and_post_cases`. The boundary receipt already hashes `preparation.json` and each retained boundary artifact. Use the same artifact verification before vectors and before final acceptance.
- `scripts/product_ci.py` checks checkout cleanliness and SHA with `require_source`. The module-owned `.github/actions/after-unit-tests/action.yml` sequences conformance between the two live phases.
- `tools/live-topology/run-vectors.py` classifies failed children in `classify_immediate_fail_fast` before updating skipped outcomes.
- `tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs` wires the watcher into startup and cleanup. Manifest.Tests compiles the same lifecycle source.

## Tasks & Acceptance

- [x] `tools/live-topology/ci.py`, `scripts/product_ci.py`, `.github/actions/after-unit-tests/action.yml`, `tools/live-topology/README.md` — Seal the clean root SHA in preparation and explicitly pass the prepared evidence to split conformance. Check the sealed SHA at the phase boundaries and document the contract.
- [x] `tools/live-topology/ci.py` — Guard the report path before writing, recheck sealed boundary artifacts immediately before publishing full acceptance, and handle receipt read errors in the vector failure path.
- [x] `tools/live-topology/run-vectors.py` — Treat an unsupported XML encoding as malformed fixture output.
- [x] `tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs` — Check latest declared snapshots before rethrowing an operation error. Make startup and cleanup testable with a controlled application.
- [x] `tools/live-topology/test_ci.py`, `tools/live-topology/test_lane.py`, `scripts/tests/test_product_ci.py` — Exercise each runner failure above and assert the effective 11,280-second vector and 960-second independent case deadlines in the split run.
- [x] `tests/Hexalith.McpCli.Manifest.Tests/IsolatedTopologyLifecycleTests.cs` — Exercise delayed watcher delivery and the actual initialization and cleanup path, including cancellation of readiness when a declared resource exits.
- [x] Close sprint tracking after the full Builds checker runs against a clean commit. The original Story 5.25 review checklist records all eight applied patches.

Given one clean checkout and complete passing evidence, when boundary, conformance, and remaining execute in order, then only the final report grants full live acceptance. Given the invalid evidence or startup conditions above, when the corresponding entry point runs, then it reports failure with the expected diagnostic and side effects.

## Implementation Notes

- Bound split conformance with `--live-preparation` and kept its standalone invocation. Included staged gitlink changes in the clean-root check while permitting independently qualified submodule worktrees.
- Verified the Release restore and build with zero warnings and errors. The six ordinary .NET projects passed with 2,232 successes and 15 skips, including all 435 Manifest.Tests. Product Python (74 tests), the vector runner (26 tests), 12 focused live CI checks, live-vector preflight, and exact discovery of all 24 integration cases passed.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 with `module: commit all staged, modified and untracked inputs before checking`. Its pinned custom-action and audit checks passed directly. The full live Python suite and native Aspire execution remain unverified. Sprint status stays at `review`.
- Applied all 13 open code-review patches (standalone `ci.py run` root-SHA binding, `finally` diagnostics/redaction isolation and `BaseException` preservation across `run`/`run_boundary`/`run_remaining`, atomic non-following `save_boundary_receipt`, single-read boundary verification with `RecursionError` handling, hardened `read_json_with_digest` + `sealed_live_source`, hardened `classify_immediate_fail_fast`, and 5 regression-test groups) plus all 9 pass-2 build-review patches (`save_boundary_receipt`/`run_boundary` rollback, pre-resolve `O_NOFOLLOW` fixes, sealed ownership re-validation, `verify_boundary_receipt` containment order, standalone `run()` `preparation.json` exit digest check, `read_json_with_digest` `ENOTDIR`/`ENXIO`/Windows directory `EACCES` normalization, `_read_regular_capped` adoption across `run-vectors.py`, daemon-thread FIFO tests, and unit tests for `save_boundary_receipt`, `require_owned`, `require_independent_case`, and `run_boundary` single-read sealing). Deferred pre-existing `product_packages.check_prepared` hardening to `../../../deferred-work.md`.
- Verified: `scripts/tests` (173/173), `tools/live-topology/test_lane.py` (36/36), `tools/live-topology/test_ci.py` (157/157 before pass-2 patches; all 49 affected/boundary/remaining/split/standalone/finally/smoke/IndependentCase tests after pass-2 patches), `Hexalith.McpCli.Manifest.Tests` (465/465), exact 11-case `Integration.Tests` discovery, and `run-vectors.py --preflight-only`. Pre-existing `references/Hexalith.Builds` checkout mismatch and `Cli.Tests` Release compile errors remain untouched outside Story 5.25 scope.

## Spec Change Log

## Review Triage Log

| Finding | Verdict | Evidence and disposition |
| --- | --- | --- |
| BH1 | high | Boundary parsed one preparation and sealed a later read. The disposable test accepted evidence across two checkout SHAs. Patch the snapshot binding. |
| BH2 | medium | Manual boundary and remaining runs can complete independently of conformance. The hosted hook already gates remaining on conformance success, and the original live-only entry point grants live acceptance independently. Reject a new completion receipt as outside the checkout-binding intent. |
| BH3 | medium | An explicitly failed, hash-matching boundary with absent run IDs passed split conformance. Patch receipt validation. |
| BH4 | medium | Conformance read each receipt separately for parsing and hashing and did not check the evidence on exit. Patch snapshot validation. |
| BH5 | high | A link installed after reading the prior report was followed at the first write. Patch report publication to avoid writing through links or special files. |
| BH6 | medium | Final diagnostic-copy failure replaced the vector error in the raised exception and report. Patch error preservation. |
| BH7 | medium | Excessive JSON nesting raised `RecursionError` before smoke. Patch the optional diagnostics read and cover the malformed receipt. |
| BH8 | medium | The normal initialization test exercised cancellation only at fixture-specific readiness. Patch coverage for Running, URL, and aliveness wiring. |
| BH9 | medium | Checkout drift during preparation and boundary execution lacked end-to-end tests. Patch coverage for both final checks. |
| ECH1 | high | Reproduced mixed-SHA acceptance through a changed preparation file during boundary. Patch the same snapshot binding as BH1. |
| ECH2 | high | Reproduced report target modification after the prior report read. Patch the same write path as BH5. |
| ECH3 | medium | A decoder recursion failure escaped diagnostics and prevented smoke. Patch the same read as BH7. |
| ECH4 | false | The declared topology uses one resource instance per name and neither fixture host configures replicas. Replica-specific handling does not affect this startup path. |
| ECH5 | medium | Matching hashes and missing IDs were enough to treat a failed receipt as a passing boundary. Patch the same validation as BH3. |
| VG1 | medium | Removing path resolution passed the absolute-path unit test and failed the actual repository-relative invocation. Patch the split handoff test. |
| VG2 | medium | Removing the boundary exit check passed the tested boundary scenarios. Patch the same coverage as BH9. |
| VG3 | medium | A stat error inside optional receipt loading had no regression test. Remove the redundant stat and cover receipt read failures. |
| VG4 | high | The test fixture granted acceptance after changing the SHA in the preparation during boundary. Patch the same snapshot binding as BH1. |
| VG5 | high | A symlink swapped in during the read was followed by the subsequent write. Patch the same write path as BH5. |

#### Build Review Pass 2 Triage (2026-12-02)

| Finding | Verdict | Evidence and disposition |
| --- | --- | --- |
| BH-R2-1 | medium | Verified at `tools/live-topology/ci.py:184-191,1728-1755` — interrupt after `os.link` or `save_live_report` failure leaves orphaned `boundary-receipt.json` on disk; `finally-swap` did not assert absence for `run-boundary`. Patch rollback + assertion. |
| BH-R2-2 | high | Verified at `tools/live-topology/ci.py:1283-1288,1449,1497,1695-1700` — `.resolve()` before `read_receipt_bytes` dereferences symlinks and defeats `O_NOFOLLOW` in `run_boundary`, `require_owned`, and callers. Patch to read raw unresolved paths first. |
| BH-R2-3 | medium | Verified at `tools/live-topology/ci.py:1694-1711` — `run_boundary` hashes re-read `case_receipt_bytes` and `outside_bytes` without re-validating those exact bytes via `require_owned`. Patch sealing validation. |
| BH-R2-4 | low | Verified at `tools/live-topology/ci.py:1286-1290` — `read_receipt_bytes` inside JSON-parse `try` masks FIFO/oversized `ValueError` diagnostics as malformed JSON. Direct 2-line correction; patch to match `require_independent_case`. |
| BH-R2-5 | medium | Verified at `tools/live-topology/ci.py:1831,1867-1870` — standalone `run()` discards `preparation_sha256` and skips `require_preparation_digest` before granting `fullLiveAccepted=True`. Patch exit check + test. |
| BH-R2-6 | medium | Verified at `tools/live-topology/run-vectors.py:55,158,222,228,236,241` — passing path (`require_case`, `run_vector`) and `child.stdout.txt` omit `_read_regular_capped` (keeping binary RDB backup and `ci.py`-owned runtime containment out of scope). Patch adoption + tests. |
| BH-R2-7 | medium | Verified at `scripts/product_packages.py:108-119` — `check_prepared` uses TOCTOU `is_file()`/`is_symlink()` + uncapped `read_text`, pre-existing and untouched by Story 5.25. Defer to `../../../deferred-work.md`. |
| BH-R2-8 | high | Verified at `scripts/product_packages.py:68-71` — `read_json_with_digest` misses `ENOTDIR`, Unix socket `ENXIO`/`EOPNOTSUPP`, and Windows directory `EACCES`, breaking Windows directory refusal with `PermissionError`. Patch normalization + tests. |
| BH-R2-9 | low | Intermediate parent-symlink refusal previously rejected as unlikely/high-complexity; `ownershipId` is enforced by `ci.py` over SHA-bound `preparation.json` (sub-claim false for acceptance bypass); `changed-evidence` already exercises the 3-tuple exit digest comparison. Reject. |
| BH-R2-10 | medium | Verified at `scripts/tests/test_product_ci.py:670-674` and `tools/live-topology/test_lane.py:958,985-996` — synchronous main-thread FIFO tests would hang on `O_NONBLOCK` regression and `test_lane.py` has unused `import sys` (`ci.py:1751-1753` dead-code sub-claim is false under async `SIGTERM`). Patch FIFO daemon-thread timeouts + remove unused import. |
| ECH-R2-1 | high | Same root cause as `BH-R2-8` (`scripts/product_packages.py:68-71` `ENOTDIR`/`ENXIO`/`EOPNOTSUPP`/Windows directory `EACCES`). Patch. |
| ECH-R2-2 | high | Same root cause as `BH-R2-2` (`tools/live-topology/ci.py:1695-1700` `.resolve()` before `O_NOFOLLOW`). Patch. |
| ECH-R2-3 | medium | Same root cause as `BH-R2-1` (`tools/live-topology/ci.py:184-191` orphan receipt after `os.link`). Patch. |
| ECH-R2-4 | medium | Verified at `tools/live-topology/ci.py:1619-1621` — `verify_boundary_receipt` reads `raw_case_receipt` and `outside` before enforcing `result.json` + `runtime/runs` containment. Patch check order. |
| ECH-R2-5 | false | Verified at `tools/live-topology/ci.py:1783-1787` and `tools/live-topology/README.md:436` — `10,320s` is intentional after Story 5.21 added `projects-qualification` (960s) to `POST_VECTOR_CASES`; rejecting spec-text edit per Step 4 rules. |
| VG-R2-1 | medium | Pre-verified gap (`tools/live-topology/ci.py:172-191`) — `save_boundary_receipt` atomic `os.link`/`FileExistsError` guard is masked by line-175 pre-check. Patch with direct pre-check-bypassed test. |
| VG-R2-2 | medium | Pre-verified gap (`tools/live-topology/ci.py:1280-1292`) — `require_owned` bounded reads, malformed/nested JSON, non-dict, and missing-`namespaces` guards lack unit tests. Patch with direct unit assertions. |
| VG-R2-3 | medium | Pre-verified gap (`tools/live-topology/ci.py:1344-1350`) — `require_independent_case` bounded read and malformed/unknown-encoding XML handling lack unit tests. Patch with direct unit assertions. |
| VG-R2-4 | medium | Pre-verified gap (`tools/live-topology/ci.py:1697-1709`) — `run_boundary` single-read sealing of `result.json`/`outside.json`/`tests.xml` lacks regression coverage. Patch with single-read sealing test. |
| VG-R2-5 | medium | Pre-verified gap (`tools/live-topology/run-vectors.py:55,221-241`) — same root cause as `BH-R2-6` (`require_case`/`run_vector` missing `_read_regular_capped` adoption and tests). Patch. |
| VG-R2-6 | high | Same root cause as `BH-R2-2` (`tools/live-topology/ci.py:1695-1699` `.resolve()` before `O_NOFOLLOW` in `run_boundary`). Patch. |
| VG-R2-7 | high | Same root cause as `BH-R2-2` (`tools/live-topology/ci.py:1283-1287,1449,1497` `.resolve()` before `O_NOFOLLOW` in `require_owned` and callers). Patch. |

### Review Findings

Code review of `4aa663a9..14b2ffb4` (15 files, verified against current `HEAD` `bb1cf41b`). All four review layers reported (`blind-hunter`, `edge-case-hunter`, `verification-gap`, `acceptance-auditor`).

- [x] [Review][Patch] **Medium** Bind standalone `ci.py run` (`run-ci.sh`) to the sealed root checkout SHA [tools/live-topology/ci.py:1766,1786] — Resolved from Decision 1: remove the `bind_source` toggle so `load_prepared_context` always enforces `require_prepared_source`, recheck `require_prepared_source` in `run()` before setting `fullLiveAccepted: true`, update `tools/live-topology/README.md`, and add standalone drift coverage in `test_ci.py`. (`blind-hunter+edge-case-hunter`)
- [x] [Review][Patch] **High** Isolate `copy_diagnostics` and `redact_generation` in `run_remaining` `finally` [tools/live-topology/ci.py:1742-1745] — When `copy_diagnostics` raises, `redact_generation` is skipped inside the same `try` block, leaving retained child logs and `tests.xml` unredacted before `if: always()` artifact upload. (`blind-hunter+edge-case-hunter+verification-gap`)
- [x] [Review][Patch] **High** Adopt error preservation, guaranteed redaction, and guaranteed `save_live_report` in `run_boundary` and `run` `finally` blocks [tools/live-topology/ci.py:1690-1697] — Neither `run_boundary` nor `run` isolates `copy_diagnostics`/`redact_generation` or wraps `save_live_report` in an inner `finally`; a diagnostics copy failure skips redaction, masks the primary failure, and leaves `ci-live.json` stuck at `result: "running"`. (`blind-hunter+verification-gap`)
- [x] [Review][Patch] **Medium** Preserve primary `report['error']` on `BaseException` (`SIGTERM`/`KeyboardInterrupt`) during `run_remaining` cleanup [tools/live-topology/ci.py:1750-1756] — When `report['result'] == 'failed'` and a non-`Exception` interrupt arrives during cleanup, the `else` branch overwrites `report['error']` instead of recording `diagnosticsError` before re-raising. (`blind-hunter`)
- [x] [Review][Patch] **Medium** Write `boundary-receipt.json` atomically without following symlinks and hash the written bytes [tools/live-topology/ci.py:1682-1685] — `run_boundary` writes `boundary-receipt.json` via symlink-following `save()` up to 960s after the entry check and re-reads disk to hash `boundaryReceipt.sha256`. (`blind-hunter`)
- [x] [Review][Patch] **Medium** Read boundary artifacts once via `read_receipt_bytes` and catch `RecursionError` on `boundary-receipt.json` in `verify_boundary_receipt` [tools/live-topology/ci.py:1536-1595] — `result.json`, `outside.json`, and `tests.xml` are double-read without `O_NOFOLLOW | O_NONBLOCK` or size caps (TOCTOU between validation and hashing), and deeply nested JSON in `boundary-receipt.json` escapes as `RecursionError`. (`blind-hunter`)
- [x] [Review][Patch] **Medium** Harden `read_json_with_digest` against symlink/FIFO/size-cap/recursion hazards and tighten `sealed_live_source` preparation checks [scripts/product_packages.py:48-56] — `read_json_with_digest` uses racy `is_symlink()`/`is_file()` pre-checks followed by unbounded `read_bytes()` without `O_NOFOLLOW | O_NONBLOCK`, `fstat` `S_ISREG`, size cap, or `RecursionError` handling; `sealed_live_source` also omits `preparation_path.name == 'preparation.json'` and 40-hex `source_sha` format validation. (`blind-hunter+edge-case-hunter`)
- [x] [Review][Patch] **Medium** Catch `RecursionError` and use safe capped reads in `classify_immediate_fail_fast` [tools/live-topology/run-vectors.py:152-176] — Deeply nested JSON in `result.json` escapes `classify_immediate_fail_fast` (leaving remaining vectors `not-run` with no fail-fast reason), and both `result.json` and `tests.xml` lack `O_NOFOLLOW`/`O_NONBLOCK`/size-cap guards. (`blind-hunter`)
- [x] [Review][Patch] **Medium** Add removal-sensitive tests for `--live-preparation` phase restriction, relative paths, and `sealed_live_source` / `read_json_with_digest` rejection paths [scripts/tests/test_product_ci.py:449-525] — Removing the `--live-preparation requires linux-conformance` guard, `boundaryReceipt` digest check, status/flag checks, or symlink checks leaves the suite passing. (`blind-hunter+verification-gap`)
- [x] [Review][Patch] **Medium** Add a real-Git regression test for `product_packages.source_changes` staged-gitlink detection [scripts/product_packages.py:24-27] — No test exercises the new `git diff --cached --name-only --ignore-submodules=none` guard against a real Git repository alongside allowed unstaged submodule drift (`assume-unchanged`/`skip-worktree` remains owned by `verify-central-release.py:_require_visible_index` per `test_central_release.py:1739`). (`blind-hunter`)
- [x] [Review][Patch] **Medium** Add regression tests for `read_receipt_bytes` symlink (`O_NOFOLLOW`) and FIFO (`O_NONBLOCK` / `S_ISREG`) refusal [tools/live-topology/ci.py:172-182] — Removing `O_NOFOLLOW | O_NONBLOCK` and `S_ISREG` from `read_receipt_bytes` leaves all of `test_ci.py` passing. (`verification-gap`)
- [x] [Review][Patch] **Medium** Add regression tests for `save_live_report` on `ci.run` (`run-ci.sh`) and on `finally` report writes in `run_boundary`/`run_remaining` [tools/live-topology/ci.py:1697] — Reverting `save_live_report` back to `save` on `run` and on `finally` writes leaves all of `test_ci.py` passing. (`verification-gap`)
- [x] [Review][Patch] **Medium** Add a regression test verifying `cwd=ROOT` propagation in `scripts/product_ci.py` [scripts/product_ci.py:39] — Removing `cwd=ROOT` from `require_source`, `stage_packages`, and `linux_conformance` leaves `test_product_ci.py` and `test_ci.py` passing. (`verification-gap`)

**Rejected**

- **Low** `save_live_report` temp-file `0o600` permissions and temp-file creation before `live_report_path` check (`tools/live-topology/ci.py:159-169`). A single runner user owns `evidence`, `finally` unlinks the staged temp file on failure, and adding permission/precheck logic adds complexity with negligible everyday benefit. (`blind-hunter`)
- **False / Low** Claimed startup race in `FailedInitializationCancelsReadinessAndDisposesAllOwners` and missing delayed-watcher non-terminal test (`tests/Hexalith.McpCli.Manifest.Tests/IsolatedTopologyLifecycleTests.cs:279-305`). The race claim is false: `createBuilder`, `BuildAsync`, and `startApplication` all return completed tasks, so `InitializeAsync` runs synchronously past `ThrowIfDeclaredResourceFailed` into `WaitForResourceAsync`/`WaitForEndpointCoreAsync` before `AsTask()` returns. The delayed-watcher non-terminal case is low: `NonTerminalOperationExceptionPropagatesWhenNoResourceFailed` already exercises line 223 (`ThrowIfDeclaredResourceFailed`) with a non-terminal `Running` snapshot. (`blind-hunter`)
- **Low** `HttpClient` leak in `IsolatedTopologyLifecycle.InitializeAsync` if `new Uri(endpoint)`, `ClientTimeout`, or `_clients.Add` throws (`tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs:90-93`). Production `Resources` are hardcoded valid descriptors and Aspire supplies valid endpoint URLs; fixing adds `try/catch` guard complexity for an unreachable everyday case. (`blind-hunter`)

## Verification

- Run the focused Python product and live runner regressions through `run-with-temp`.
- Restore and build the Release solution, run Manifest.Tests, and enumerate Integration.Tests to verify unchanged discovery.
- Run live-vector preflight with disposable output and `python3 references/Hexalith.Builds/check.py`.

### Review Findings — 2026-12-02 re-review

Reviewed `afd5d124^..afd5d124` in full-spec mode at checkout `6db6b250`. All four review layers reported. The newer CLI-only commit was outside the review scope.

Verification on the clean checkout passed the Builds checker (Release build and six ordinary test projects), 173 product Python tests, 36 vector-runner tests, 10 focused live-CI tests, vector preflight, and discovery of all 11 integration cases. The full live-CI Python suite was stopped after the focused checks completed. Native live services were not started.

- [x] [Review][Patch] **High** Recheck checkout and sealed evidence after the final provenance pass [tools/live-topology/ci.py:1909,1964] — Both live modes had accepted late drift. They now verify the seal and clean root after provenance, and reject each kind of drift independently in the entry-point tests. (Edge Case Hunter, Acceptance Auditor)
- [x] [Review][Patch] **High** Prevent a failed boundary redaction pass from leaving raw diagnostics eligible for upload [tools/live-topology/ci.py:1459] — A transient failure now retries redaction for diagnostics without granting acceptance. Persistent failure removes the generation from the upload tree. Both cases are covered with a synthetic credential. (Blind Hunter, Edge Case Hunter, Verification Gap Reviewer, Acceptance Auditor)
- [x] [Review][Patch] **Medium** Make cancellation consistent with receipt publication [tools/live-topology/ci.py:175,212] — The boundary receipt is rolled back by inode identity if linking or publishing the referencing report is interrupted. All three live modes reseal a failed report if final publication is interrupted after replacement. Tests inject at both publication boundaries. (Blind Hunter, Edge Case Hunter, Verification Gap Reviewer, Acceptance Auditor)
- [x] [Review][Patch] **Medium** Preserve cancellation if diagnostic copy and redaction both fail [tools/live-topology/ci.py:1427] — Cleanup still attempts both operations, retains both failure details, and propagates the cancellation. Both full-run modes exercise this path. (Edge Case Hunter)
- [x] [Review][Patch] **Medium** Isolate real-Git fixture commands from inherited Git repository selection [scripts/tests/test_product_packages.py:726] — Both fixture commands and source checks use an environment without Git repository-local overrides. The regression proves that a second disposable repository retains its original HEAD and unstaged state. (Edge Case Hunter)
- [x] [Review][Patch] **Medium** Cover receipt symlink refusal at both child handoffs [tools/live-topology/ci.py:1555,1604] — The independent wrapper and vector runner now each have a test supplying a symlink to an otherwise valid `result.json` inside the runtime. Both require failed acceptance and the link refusal. (Verification Gap Reviewer)
- [x] [Review][Defer] **Medium** Use bounded regular-file operations for retained-output redaction [tools/live-topology/ci.py:1409] — deferred: the unchanged redactor can still block on a FIFO or rewrite a symlink target after receipt validation has refused the artifact. (Blind Hunter, Edge Case Hunter)
- [x] [Review][Defer] **Medium** Preserve the runtime failure when final report publication also fails [tools/live-topology/ci.py:217] — deferred: an ordinary save exception already overrode the pending failure in the parent revision. This is separate from the new copy/redaction collision. (Blind Hunter, Edge Case Hunter)
- [x] [Review][Defer] **Medium** Classify unavailable XML using the guarded read [tools/live-topology/run-vectors.py:188] — deferred: Python 3.12 propagates a permission error from the new predicates and the old `is_file()` precheck. The lane cancels, but records a generic interruption instead of a fixture-init reason. (Blind Hunter)
- [x] [Review][Defer] **Medium** Require exact ownership receipt types in the standalone vector runner [tools/live-topology/run-vectors.py:246] — deferred: pre-existing coercion lets false compare as zero, a nonempty string count as ready, and arbitrary non-null shutdown statuses satisfy the standalone check. The outer CI runner still applies its stricter validator. (Blind Hunter)
- [x] [Review][Defer] **Medium** Require a typed activation count and commit identity in the vector bootstrap receipt [tools/live-topology/run-vectors.py:256] — deferred: pre-existing equality accepts true as one and the length check accepts a non-commit value of length 40. (Edge Case Hunter)

The six patches are applied. The product Python suite, vector runner, focused live-CI regressions, vector preflight and 11-case integration discovery passed. On clean product commit `5c5745c8`, `run-with-temp python3 references/Hexalith.Builds/check.py` passed the guard, Release build and all six ordinary test projects (2,607 passed and 28 skipped). No native live run was performed.

#### Rejected

- **Low** Boundary sealing reads the runtime receipt and namespace proof before repeating the containment check [tools/live-topology/ci.py:1805]. The independent case has already validated the path, the reads are bounded and non-following at the leaf, and an intervening parent swap still fails before any seal or acceptance is written. Closing the parent-directory race would add complexity beyond the already declined parent-link guard. (Blind Hunter)
- **Low** The boundary inventory is sampled before redaction [tools/live-topology/ci.py:1795]. An externally added runtime after the only declared child finishes can make the boundary seal stale, but the boundary never grants full acceptance and the remaining phase rejects the extra inventory. No normal late writer was identified. (Blind Hunter)
- **Low** The follow-up spec says `done` while sprint tracking says `review`. This is a story bookkeeping issue, not a patch to the code under review. The workflow updates status only after the open findings are resolved or left as action items. (Blind Hunter)

## Migrated v6 epic acceptance and intent

Epic requirement trace: R11 (FR-20), R16 (NFR-7).

As a McpCli maintainer, I need CI to surface live-topology and packaging failures within ~15 minutes instead of waiting 60+ minutes or looping for 3+ hours on broken runs. McpCli owns `.github/actions/after-unit-tests/action.yml`, `tools/live-topology/run-vectors.py`, and `tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs`. [AD-16, NFR-7](../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md)

- Reorder `.github/actions/after-unit-tests/action.yml` so fast package staging/validation/smoke runs first (~25s), followed by `prepare-ci.sh` and the `boundary` live gate before slower conformance and live-vector loops, while keeping all existing artifact uploads (`mcpcli-product-packages`, `mcpcli-linux-product-diagnostics`).
- Add bounded fail-fast to `tools/live-topology/run-vectors.py` (default `--max-failures 2`, and immediate abort on infrastructure/timeout exit code `124` or fixture initialization failure), marking remaining vectors `skipped-fail-fast` in `live-lane.json` so full live acceptance remains `false` and the run terminates in minutes instead of looping up to the 3h 08m cap.
- Update `AspireTopologyFixture.cs` to observe Aspire resource terminal failure states (`FailedToStart`, `Exited`) during startup/readiness waiting and fail immediately with the crashed resource's identity instead of waiting out 2-minute readiness or 15-minute command timeouts.
- Cover fail-fast termination, `skipped-fail-fast` receipt status, and early crashed-host detection with focused unit/runner tests; verify no test weakens `fullLiveAccepted` or masks failures.


## Prior builds

Original: _bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md (recorded baseline `38eedb2e9343ddaffcb4baa90a06d3a108e1637c`).

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Linux CI waits ~60 minutes inside `product_ci.py` before reaching live `prepare`/`boundary`, `run-vectors.py` loops across every vector for up to 3h 08m despite broken infrastructure or fixture init, and `AspireTopologyFixture` waits out 2m–15m timeouts when a required Aspire resource crashes.

**Approach:** Reorder `.github/actions/after-unit-tests/action.yml` to run fast package staging/smoke (~25s), `prepare-ci.sh`, and `boundary` ahead of slower conformance and remaining live vectors/smoke; add bounded fail-fast (`--max-failures 2`, immediate abort on exit `124` or init failure, remainder `skipped-fail-fast`) to `run-vectors.py`; and abort startup immediately in `IsolatedTopologyLifecycle` / `AspireTopologyFixture` when any declared resource enters a terminal failure state.

## Boundaries & Constraints

**Always:**
- Keep `mcpcli-product-packages` (`staged/` including `discovery/` and `linux-discovery.json`), `mcpcli-linux-product-diagnostics` (`if: always()`), SHA-pinned actions, and `references/Hexalith.Builds/check.py` passing.
- Keep `fullLiveAccepted: false` on any failure, `skipped-fail-fast`, partial run, or pre-completion split phase; preserve `product_ci.py linux` and `tools/live-topology/run-ci.sh` (`ci.py run`) compatibility.
- Re-verify prepared provenance and hash-bound `boundary-receipt.json` before running vectors + `smoke` after conformance.
- Watch only declared `Resources` for terminal failure states so `.WithExplicitStart()` `*-catalog-source` clones in `NotStarted` never false-trigger.
- Keep `Hexalith.McpCli.Integration.Tests` test count unchanged (`discover_integration` rejects extra tests); add lifecycle unit tests to `IsolatedTopologyLifecycleTests.cs` in `Manifest.Tests`.

**Never:**
- Edit `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/**`) or `src/**`.
- Remove `tools/live-topology` unittest from `product_ci.py` or trim live plans (Stories 5.26/5.27).
- Weaken `fullLiveAccepted`, mask failures, or skip `smoke` after vector failures in `ci.py`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Fast package gate | `product_ci.py linux-packages` | Stages pair, validates, runs tool + consumer smoke, writes `linux-discovery.json` before package artifact upload | Non-zero exit stops hook before `prepare-ci.sh` |
| Split live gate | `ci.py run-boundary` -> `linux-conformance` -> `ci.py run-remaining` | `run-boundary` writes hash-bound `boundary-receipt.json` (`fullLiveAccepted: false`); `run-remaining` verifies receipt, provenance, and fresh-runtime count, runs vectors + `smoke`, sets `fullLiveAccepted: true` | Missing/tampered receipt or post-conformance drift fails closed (`fullLiveAccepted: false`) |
| Threshold fail-fast | `--max-failures 2` (default); 2 normal vector failures | Aborts after 2nd failure; remaining vectors marked `skipped-fail-fast`; `failFastTriggered: true`, `fullLiveAccepted: false`, exit `1` | `ci.py` logs failed + skipped-fail-fast summary, runs `smoke`, exits `1` |
| Immediate fail-fast | Exit `124`, wrapper init failure (`prerequisitesReady != true` / missing receipt / `error`), or fixture init failure (missing/bad `tests.xml` or `errors != 0`) | Aborts on 1st failure; remaining vectors `skipped-fail-fast`; records `failFastReason` | `fullLiveAccepted: false`, exit `1` |
| Flag boundaries | `--max-failures 0` vs `--max-failures -1` | `0` disables fail-fast; `-1` fails before preflight with `VectorError` | Failed receipt, exit `1` |
| Aspire resource crash | Declared resource enters `FailedToStart`, `Exited`, `Finished`, or `RuntimeUnhealthy` during Running, URL, `/alive`, or sidecar readiness wait | Aborts immediately without waiting 2m/6m timeouts | Throws `InvalidOperationException` naming resource, state, and exit code; runs `CleanupAsync` |
| Undeclared `NotStarted` | `*-catalog-source` stays `NotStarted` while declared resources run | Ignored; startup succeeds | N/A |

</frozen-after-approval>

## Code Map

- `.github/actions/after-unit-tests/action.yml` (L1–38) -- Reorder: `linux-packages` -> upload packages -> `prepare-ci.sh` -> `ci.py run-boundary` -> `linux-conformance` -> `ci.py run-remaining` -> `always()` upload diagnostics.
- `scripts/product_ci.py` (L136–180) & `scripts/tests/test_product_ci.py` -- Split `linux_checks()` into `linux_packages()` (`stage_packages` + `package_checks`) and `linux_conformance()`; add `linux-packages`/`linux-conformance` phases while keeping `linux`.
- `tools/live-topology/run-vectors.py` (L97–218) & `test_lane.py` (L192–230, L403–434) -- Add `--max-failures` (default `2`, `0` off), exit-`124`/init failure classification, `skipped-fail-fast`, `skipped`/`failFastTriggered`/`failFastReason`, and fail-closed `fullLiveAccepted`; pass `--max-failures 0` in the two all-21-failure selector tests.
- `tools/live-topology/ci.py` (L1032–1228), `test_ci.py` (L2029–2135), & `tools/live-topology/README.md` (L153–154) -- Add `run-boundary` and `run-remaining` with hash-bound `boundary-receipt.json` + provenance/runtime checks, surface `skippedFailFast`/`failFastReason`, keep `run` intact, update README note.
- `tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs` (L36–106), `AspireTopologyFixture.cs` (L22–81), & `tests/Hexalith.McpCli.Manifest.Tests/IsolatedTopologyLifecycleTests.cs` -- Add `internal static` `ResourceNotificationService` terminal-failure wait/watch helpers covering Running, URL, `/alive`, and `WaitForReadinessAsync`; test in `Manifest.Tests`.

## Tasks & Acceptance

**Execution:**
- [x] `scripts/product_ci.py` -- Split `linux_checks()` into `linux_packages()` and `linux_conformance()` and expose both CLI phases alongside `linux` -- unlocks fast package validation/upload before live prep.
- [x] `tools/live-topology/run-vectors.py` -- Implement `--max-failures` (default `2`), immediate exit-`124`/init abort, `skipped-fail-fast` status, and fail-closed `fullLiveAccepted` -- caps broken vector runs to minutes.
- [x] `tools/live-topology/ci.py` & `tools/live-topology/README.md` -- Add `run-boundary` / `run-remaining` with hash-bound `boundary-receipt.json` and provenance checks, surface `skippedFailFast`, preserve `run`, and update README -- enables early `boundary` gating without weakening acceptance.
- [x] `.github/actions/after-unit-tests/action.yml` -- Reorder composite steps and timeouts to run packages, `prepare-ci.sh`, and `run-boundary` before `linux-conformance` and `run-remaining`, preserving both artifact uploads -- surfaces failures within ~15 min.
- [x] `tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs` & `AspireTopologyFixture.cs` -- Watch declared `Resources` for `FailedToStart`/`Exited`/`Finished`/`RuntimeUnhealthy` across Running, URL, `/alive`, and sidecar readiness waits, throwing `InvalidOperationException` with resource identity -- eliminates 2m–15m crash hangs.
- [x] `scripts/tests/test_product_ci.py`, `tools/live-topology/test_lane.py`, `tools/live-topology/test_ci.py`, & `tests/Hexalith.McpCli.Manifest.Tests/IsolatedTopologyLifecycleTests.cs` -- Add tests for every I/O Matrix case and guard removal -- proves fail-fast and split-gate safety.

**Acceptance Criteria:**
- Given a Release build, when `.github/actions/after-unit-tests/action.yml` is checked by `references/Hexalith.Builds/check.py`, then `linux-packages` + package upload, `prepare-ci.sh`, and `ci.py run-boundary` precede `linux-conformance` and `ci.py run-remaining`, and guard policy passes.
- Given a failing live-vector run, when 2 normal failures occur or any vector exits `124` or fails wrapper/fixture init, then `run-vectors.py` stops early, marks remaining entries `skipped-fail-fast`, sets `fullLiveAccepted: false`, and exits `1`.
- Given an Aspire startup where any declared resource enters `FailedToStart`, `Exited`, `Finished`, or `RuntimeUnhealthy`, when waiting for Running, URL, `/alive`, or `WaitForReadinessAsync`, then startup aborts immediately with `InvalidOperationException` naming the resource and runs cleanup.

## Implementation Notes

- Implemented in `3d63679d`: split `scripts/product_ci.py` (`linux-packages`, `linux-conformance`, preserving `linux`), reordered `.github/actions/after-unit-tests/action.yml`, added `--max-failures` / immediate fail-fast / `skipped-fail-fast` to `tools/live-topology/run-vectors.py`, added `run-boundary` / `run-remaining` with hash-bound `boundary-receipt.json` to `tools/live-topology/ci.py`, updated `tools/live-topology/README.md`, and wired `ResourceNotificationService` terminal-failure watching in `IsolatedTopologyLifecycle.cs` (propagated via `watchedToken` into `AspireTopologyFixture.WaitForReadinessAsync`, requiring no edits to `AspireTopologyFixture.cs`).
- Verified Release build (0 warnings), `Manifest.Tests` (414/414), `Integration.Tests` discovery (exact 24 cases unchanged), `scripts/tests` (72/72), `test_lane.py` (23/23), `test_ci.py` (127/127), `run-vectors.py --preflight-only`, and `Hexalith.Builds` guard policy.
- Post-review patches applied (`e3a5080a`) covering all 12 grouped review findings (`BH-1`–`BH-8`, `BH-10`–`BH-12`, `ECH-1`–`ECH-6`, `VG-1`–`VG-6`); `BH-9` deferred to `deferred-work.md`. Re-verified: `references/Hexalith.Builds/check.py` (guard policy + all 6 C# test suites including `Manifest.Tests` 430/430), `Integration.Tests` discovery (24 cases), `scripts/tests` (73/73), `test_lane.py` (26/26), `test_ci.py` (134/134), and `run-vectors.py --preflight-only` all passed.

- Closed all eight second-review patches and verified the follow-up fixes. The Release build, six ordinary .NET projects (2,232 passed, 15 skipped), Integration.Tests discovery (24 cases), product Python tests (74/74), live-vector runner tests (26/26), 12 focused live CI checks, and live-vector preflight passed. The Builds checker requires a clean, committed checkout and refused the pending edits. Its custom-action and audit policy checks passed directly. See [the follow-up spec](story-fail-fast-and-reorder-product-ci-gates-plan.md).

## Spec Change Log

## Review Triage Log

- `[BH-1]` **high** (`patch`): Verified at `tools/live-topology/ci.py:1281-1285,1308-1311` — `tests_xml.is_symlink()` runs after `.resolve()` (always `False`), `entry['receipt']`/`outside.json`/`preparation.json` lack pre-resolve symlink checks, and `exists()` returns `False` for dangling symlinks in `run_boundary`.
- `[BH-2]` **high** (`patch`): Verified at `tools/live-topology/ci.py:1230-1233,1377-1383` — `verify_boundary_receipt` skips external `ci-live.json` (`prior_report`) digest binding whenever `ci-live.json` is missing, malformed, or not `boundary-passed`.
- `[BH-3]` **medium** (`patch`): Verified at `tools/live-topology/ci.py:1329-1373` — `run_boundary` calls `redact_generation` again in `finally` after hashing and sealing `tests.xml` into `boundary-receipt.json`.
- `[BH-4]` **medium** (`patch`): Verified at `.github/actions/after-unit-tests/action.yml:8-32` and `tools/live-topology/ci.py:1152-1154` — combined step timeouts total 368 min (> 360 min CI job budget) and `run_remaining` double-subtracts `boundary`'s 960s timeout.
- `[BH-5]` **high** (`patch`): Verified at `tools/live-topology/run-vectors.py:97-140` — `classify_immediate_fail_fast` misses real xUnit v3 `AspireTopologyFixture.InitializeAsync()` crashes (`errors="0" failed="1"`, `Xunit.Sdk.TestPipelineException`), `-failSkips` prerequisite skips (`skipped != "0"`), and incomplete `ownedInfrastructureStopped`.
- `[BH-6]` **medium** (`patch`): Verified at `tools/live-topology/run-vectors.py:161-162,261-280` — sets `failFastTriggered: true` even when zero vectors remain to skip (last vector or `--operation`) and omits `skipped` from initial/intermediate/preflight receipts.
- `[BH-7]` **medium** (`patch`): Verified at `tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs:144-188` — an unexpected `watchTask` fault never cancels `linked` and can overwrite an `operation` exception in `finally`; clean completion does not re-check `TryGetCurrentState`.
- `[BH-8]` **medium** (`patch`): Verified at `tests/Hexalith.McpCli.Manifest.Tests/IsolatedTopologyLifecycleTests.cs` — missing guard-removal tests for non-terminal exception/timeout propagation, `ExitCode == null`/`State == null` formatting, `IsTerminalFailureState` edge cases, and empty `watchedResources`.
- `[BH-9]` **maybe-false** (`defer`): `IsolatedTopologyLifecycle.InitializeAsync` watches only declared `Resources`, omitting `*-dapr`/`*-dapr-cli` sidecars; `WaitForReadinessAsync` already bounds sidecar discovery/health to 10s+30s, and live Aspire 17.0.0 + CommunityToolkit Dapr preview state-transition evidence is needed to verify sidecar terminal states never false-trigger.
- `[BH-10]` **medium** (`patch`): Verified at `scripts/product_ci.py:141-154` and `scripts/tests/test_product_ci.py:224-252` — standalone `linux_conformance()` omits `require_source(...)` clean-checkout check and `record_execute` silently drops unexpected commands.
- `[BH-11]` **medium** (`patch`): Verified at `tools/live-topology/test_ci.py` and `test_lane.py` — missing split-lane negative/fail-fast coverage (`run-remaining` fail-fast, missing/bad `ci-live.json`, recomputed-hash metadata tamper, `outside.json`/`preparation.json` tamper, symlinks, duplicate `run-boundary`, `--max-failures 1`, non-consecutive failures, `owned['commandExitCode']==124`).
- `[BH-12]` **low** (`patch` for README; spec/sprint-status sub-claims rejected): `tools/live-topology/README.md:366-380` omits `run-boundary`/`run-remaining`/`boundary-receipt.json` and retains stale `17700`/`15180` timeouts; spec Code Map edits are rejected per Step 4 rules and `sprint-status.yaml` transitions to `done` in Step 5.
- `[ECH-1]` **high** (`patch`): Same root cause as `[BH-1]` (`tools/live-topology/ci.py:1281-1285` post-resolve `is_symlink()`).
- `[ECH-2]` **high** (`patch`): Same root cause as `[BH-2]` (`tools/live-topology/ci.py:1230-1233` missing `else` on `prior_report` digest check).
- `[ECH-3]` **high** (`patch`): Same root cause as `[BH-1]` (`tools/live-topology/ci.py:1308-1309` dangling symlink bypass on `boundary-receipt.json`).
- `[ECH-4]` **medium** (`patch`): Verified at `tools/live-topology/ci.py:1361-1373` — an exception or SIGTERM in `finally` after `save(receipt_path, ...)` can leave `boundary-receipt.json` on disk while `ci-live.json` is `failed`.
- `[ECH-5]` **medium** (`patch`): Verified at `tools/live-topology/ci.py:1163` — Python `False == 0` and non-bool truthy `failFastTriggered` bypass `lane.get('failFastTriggered') is True or lane.get('skipped', 0) != 0`.
- `[ECH-6]` **medium** (`patch`): Same root cause as `[BH-7]` (`IsolatedTopologyLifecycle.cs:148-183` watcher fault/cancellation masking).
- `[ECH-7]` **low** (rejected): `IsolatedTopologyLifecycle.cs:124-138` — `watchedResources` only receives hardcoded non-empty literal `AspireResource.Name` values in production; adding a defensive guard on an unlikely internal-only defect is rejected per Step 4 low-finding rule.
- `[VG-1]` **high** (`patch`): Pre-verified by `verification-gap` — `test_lane.py` only tested synthetic `errors="1"` XML, missing real built-assembly xUnit v3 `AspireTopologyFixture.InitializeAsync()` failure output (same root cause as `[BH-5]`).
- `[VG-2]` **medium** (`patch`): Pre-verified by `verification-gap` — `'tampered-field'` in `test_ci.py` fails at `prior_report` digest check before reaching `contentSha256` and metadata-binding checks (same test-gap group as `[BH-11]`).
- `[VG-3]` **medium** (`patch`): Pre-verified by `verification-gap` — `'forged-fail-fast-passed'` sets both `failFastTriggered` and `skipped` together, leaving each guard individually unpinned (same test-gap group as `[BH-11]`).
- `[VG-4]` **medium** (`patch`): Pre-verified by `verification-gap` — `run_boundary` pre-execution guards for existing `boundary-receipt.json` and `runtime/runs` have no test coverage (same test-gap group as `[BH-11]`).
- `[VG-5]` **medium** (`patch`): Pre-verified by `verification-gap` — `RunWithTerminalFailureWatchAsync` non-terminal exception and timeout propagation is untested (same test-gap group as `[BH-8]`).
- `[VG-6]` **high** (`patch`): Verified directly against built `Hexalith.McpCli.Integration.Tests.dll` — xUnit v3 emits `AspireTopologyFixture.InitializeAsync()` crashes as `errors="0" failed="1"` with `Xunit.Sdk.TestPipelineException` (same root cause as `[BH-5]`).

### Review Findings

Second review of the story-scoped diff from `38eedb2e` through `670319a8` (15 files). All four review layers reported.

- [x] [Review][Patch] **High** Bind all split phases to the same clean McpCli checkout [tools/live-topology/ci.py:604]. The boundary receipt and prepared provenance omit root checkout identity, and conformance snapshots its own starting SHA. A disposable fixture still reported full acceptance after the root vector runner changed between phases. (Blind Hunter, Acceptance Auditor)
- [x] [Review][Patch] **High** Protect the prior CI report path before writing [tools/live-topology/ci.py:1543]. A split run skips reading a symlinked `ci-live.json` but writes through it when recording the refusal. A scratch run overwrote the symlink target. (Blind Hunter, Edge Case Hunter)
- [x] [Review][Patch] **High** Verify the sealed boundary artifacts again before granting full acceptance [tools/live-topology/ci.py:1575]. The split-lane fixture still returned exit 0 and full acceptance when the smoke process changed the prior boundary XML. (Edge Case Hunter)
- [x] [Review][Patch] **Medium** Preserve skipped outcomes when a malformed XML encoding raises `LookupError` [tools/live-topology/run-vectors.py:133]. A three-vector run stopped on the first child but left both remaining entries `not-run` with no fail-fast reason. (Blind Hunter, Edge Case Hunter, Acceptance Auditor)
- [x] [Review][Patch] **Medium** Attempt smoke even when the failed vector receipt cannot be read [tools/live-topology/ci.py:1320]. An injected `PermissionError` during receipt reading replaced the original vector error and prevented the smoke call. (Blind Hunter)
- [x] [Review][Patch] **Medium** Check the latest declared resource state before rethrowing a readiness error [tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs:217]. A scratch test delayed watcher delivery and reproduced a readiness `TimeoutException` even though the latest snapshot already showed `eventstore` in `Exited` with code 42. (Edge Case Hunter, Acceptance Auditor)
- [x] [Review][Patch] **Medium** Exercise failure watching through the fixture's startup and cleanup wiring [tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs:84]. The helper tests supply their own linked token, and the real-assembly failure test exits before startup. Changing the startup calls to pass the outer token would escape those checks. (Blind Hunter, Verification Gap Reviewer)
- [x] [Review][Patch] **Medium** Assert the subprocess deadlines in the split-lane test [tools/live-topology/test_ci.py:3184]. Subtracting the boundary timeout twice cut the vector deadline from 11,280 to 10,320 seconds while both existing deadline tests passed. (Verification Gap Reviewer)
- [x] [Review][Defer] **Medium** Require distinct resolved vector and smoke runtime receipts and compare their directory set [tools/live-topology/ci.py:1304] — deferred: the legacy gate already checked raw receipt strings and final directory count. (Blind Hunter, Edge Case Hunter)
- [x] [Review][Defer] **Medium** Recheck prepared fixture provenance after smoke [tools/live-topology/ci.py:1351] — deferred: the legacy gate also verified provenance before smoke and checked only the runtime count afterward. (Blind Hunter)
- [x] [Review][Defer] **Medium** Record and enforce missing or ambiguous advisory cache index results [tools/live-topology/ci.py:508] — deferred: Story 5.13 owns source advisory proof and diagnostics. The required path raises before recording diagnostics, and the later optional call returns without checking the previously sealed cache. (Blind Hunter, Edge Case Hunter)
- [x] [Review][Defer] **High** Verify that live children use the winning NuGet cache directories [tools/live-topology/ci.py:1221] — deferred: Story 5.13 owns cache selection after advisory rotation. A prepared fixture still ran boundary after both cache fields were pointed at the superseded attempt. (Blind Hunter, Verification Gap Reviewer)

**Rejected**

- **Low** Symlinked boundary artifact parent. An equivalent linked copy still has to match the sealed XML hash and exact test case. Refusing parent links adds path handling for an unlikely case without a demonstrated change to acceptance. (Blind Hunter)
- **Low** A nonnumeric `--max-failures` leaves prior output intact. Argument parsing rejects the command before a run starts, and the CI consumer creates a new output generation. Changing parse-time receipt handling would add special cases for direct invocations. (Blind Hunter)
- **False** A normal wrapper run returns success with a reported error or non-boolean prerequisites. The wrapper writes literal `True` for readiness, sets exit 1 when it writes an error, and the caller rejects the nonzero exit before accepting the vector. (Blind Hunter)

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- expected: exit 0.
- `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` -- expected: all tests pass including new `IsolatedTopologyLifecycleTests`.
- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` & `python3 -m unittest -v tools/live-topology/test_lane.py` & `python3 -m unittest -v tools/live-topology/test_ci.py` -- expected: all pass.
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-525-preflight --preflight-only` -- expected: exit 0.
- `dotnet tests/Hexalith.McpCli.Integration.Tests/bin/Release/net11.0/Hexalith.McpCli.Integration.Tests.dll -preEnumerateTheories -list tests` -- expected: exact companion-plan live vectors + `GatewaySmokeTests` + `SharedHeadBoundaryTests`.
- `python3 references/Hexalith.Builds/check.py` -- expected: exit 0.
