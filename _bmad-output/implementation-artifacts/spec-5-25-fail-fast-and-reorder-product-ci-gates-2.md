---
title: '5.25 Close the fail-fast CI review findings'
type: 'bugfix'
created: '2026-11-27'
status: 'in-progress'
baseline_commit: '4aa663a9ed7a1c1b8066a7c26c857914a90d033f'
story_key: '5-25-fail-fast-and-reorder-product-ci-gates'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/spec-5-25-fail-fast-and-reorder-product-ci-gates.md'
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
- [ ] Close sprint tracking after the full Builds checker runs against a clean commit. The original Story 5.25 review checklist records all eight applied patches.

Given one clean checkout and complete passing evidence, when boundary, conformance, and remaining execute in order, then only the final report grants full live acceptance. Given the invalid evidence or startup conditions above, when the corresponding entry point runs, then it reports failure with the expected diagnostic and side effects.

## Implementation Notes

- Bound split conformance with `--live-preparation` and kept its standalone invocation. Included staged gitlink changes in the clean-root check while permitting independently qualified submodule worktrees.
- Verified the Release restore and build with zero warnings and errors. The six ordinary .NET projects passed with 2,232 successes and 15 skips, including all 435 Manifest.Tests. Product Python (74 tests), the vector runner (26 tests), 12 focused live CI checks, live-vector preflight, and exact discovery of all 24 integration cases passed.
- `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 with `module: commit all staged, modified and untracked inputs before checking`. Its pinned custom-action and audit checks passed directly. The full live Python suite and native Aspire execution remain unverified. Sprint status stays at `review`.
- Applied all 13 open code-review patches (standalone `ci.py run` root-SHA binding, `finally` diagnostics/redaction isolation and `BaseException` preservation across `run`/`run_boundary`/`run_remaining`, atomic non-following `save_boundary_receipt`, single-read boundary verification with `RecursionError` handling, hardened `read_json_with_digest` + `sealed_live_source`, hardened `classify_immediate_fail_fast`, and 5 regression-test groups) plus all 9 pass-2 build-review patches (`save_boundary_receipt`/`run_boundary` rollback, pre-resolve `O_NOFOLLOW` fixes, sealed ownership re-validation, `verify_boundary_receipt` containment order, standalone `run()` `preparation.json` exit digest check, `read_json_with_digest` `ENOTDIR`/`ENXIO`/Windows directory `EACCES` normalization, `_read_regular_capped` adoption across `run-vectors.py`, daemon-thread FIFO tests, and unit tests for `save_boundary_receipt`, `require_owned`, `require_independent_case`, and `run_boundary` single-read sealing). Deferred pre-existing `product_packages.check_prepared` hardening to `deferred-work.md`.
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
| BH-R2-7 | medium | Verified at `scripts/product_packages.py:108-119` — `check_prepared` uses TOCTOU `is_file()`/`is_symlink()` + uncapped `read_text`, pre-existing and untouched by Story 5.25. Defer to `deferred-work.md`. |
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

The six patches are applied. The product Python suite, vector runner, focused live-CI regressions, vector preflight and 11-case integration discovery passed. The pre-patch clean commit passed the Builds checker. On the patched worktree, `run-with-temp python3 references/Hexalith.Builds/check.py` exited 1 because it requires committed inputs. No native live run was performed. Sprint closure remains pending the clean-commit check.

#### Rejected

- **Low** Boundary sealing reads the runtime receipt and namespace proof before repeating the containment check [tools/live-topology/ci.py:1805]. The independent case has already validated the path, the reads are bounded and non-following at the leaf, and an intervening parent swap still fails before any seal or acceptance is written. Closing the parent-directory race would add complexity beyond the already declined parent-link guard. (Blind Hunter)
- **Low** The boundary inventory is sampled before redaction [tools/live-topology/ci.py:1795]. An externally added runtime after the only declared child finishes can make the boundary seal stale, but the boundary never grants full acceptance and the remaining phase rejects the extra inventory. No normal late writer was identified. (Blind Hunter)
- **Low** The follow-up spec says `done` while sprint tracking says `review`. This is a story bookkeeping issue, not a patch to the code under review. The workflow updates status only after the open findings are resolved or left as action items. (Blind Hunter)
