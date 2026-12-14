---
title: Unblock Live CI Preparation on GHSA-jhxf-6qff-p2jg
type: bugfix
ticket: 7
created: '2026-12-13'
status: built
baseline_revision: eed23fde6cbe1a166cd1927dc9148434afcb34be
route: oneshot
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - _bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md
  - tools/live-topology/README.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces** REQ-01, REQ-02, REQ-03, REQ-04, REQ-05, REQ-06, REQ-07, REQ-08.

Strict native preparation fails when Projects EventStoreExtensions restores the vulnerable `Microsoft.Bcl.Cryptography` 10.0.2. Promote the package to a private direct reference for that adapter through the existing sealed fixture hook, using 11.0.1 from the pinned Builds catalog.

- REQ-01 — When the pinned Projects Server restores, its adapter assets shall resolve `Microsoft.Bcl.Cryptography` 11.0.1 without NU1903.
- REQ-02 — When `prepare-ci.sh` succeeds from a clean candidate HEAD, it shall seal `sourceAdvisories.classification` as `match`.
- REQ-03 — When source fixtures restore, the effective audit shall cover all dependencies from low severity upward, with warnings fatal and zero audit exemptions.
- REQ-04 — If a fixture restores with a vulnerable dependency or suppressed audit warning, preparation shall refuse it and emit a structured advisory diagnostic.
- REQ-05 — When the prepared runtime executes the Projects live checks, `projects.list` and `projects-qualification` shall pass with zero skips and clean teardown.
- REQ-06 — If the private reference or audit guard is removed, an automated regression check shall fail.
- REQ-07 — When the remediation lands, the guide shall identify the conditional reference and the pinned Projects commit.
- REQ-08 — When verification completes, the Spike 6 advisory entry shall record `status: done` and a verified commit ID.

Keep production code and the Projects Contracts 2.2.0 pin, the exact Projects source pin, source checkout checks, CiCd-owned files, approved vectors and plans, and unrelated ledger entries intact.

</frozen-after-approval>

## Implementation Notes

The focused change fits the oneshot route. `tools/live-topology/ci.py` already generates and hashes the source-only `.targets` hook and reuses it during SDK and Aspire rebuilds. Use an exact project-name condition. Add adapter assets from the Server restore to the existing `native_audit.require_policy` loop so a suppression local to the adapter is checked. `test_ci.py` supplies fake restore assets and checks the hook, restore flags and refusal diagnostics. `msbuild_evaluation_tests.py` evaluates the reference and the central version on the adapter and a sibling project. `tools/live-topology/README.md` documents the hook and qualifier for removal. After live verification, update the existing ledger row with the candidate commit evidence.

The MSBuild suite passed all eight tests. The vector preflight passed. Removing the generated reference and removing the adapter audit check each caused the corresponding regression test to fail. The clean candidate `d3740b06f71a32aad40f85513d6e714cac94569a` built in Release with zero warnings. The first preparation attempt stopped before restore because the local Aspire setup passed the parent of the authenticated bundle. The retry uses the bundle directory itself, as the shared setup does.

The full solution restore and Release build supplied all required test host assets. Native preparation completed and sealed an advisory `match` on the candidate. Its adapter assets confirmed version 11.0.1 and strict audit policy. The first live boundary attempt used the system .NET 10 host because the prepared Python directory was `/usr/bin`. The current run uses a private Python environment ahead of the pinned .NET 11 host. The 432 live-topology unit tests passed after correcting the suppression test to accept preparation progress on stdout.

The final `prepare-ci.sh` and `run-ci.sh` both exited 0 on the clean candidate. Preparation sealed advisory `match` under SHA-256 `63e59df0ccd99a21b76531104f22252ba4e0515416a6cbbda409ebaabd14a7a7`. Live run `f716e2b33bd047d0b4b47265f137b0b6` passed eight vectors and three independent checks with zero skips. All 11 isolated runs reported clean teardown. The candidate bundle, receipts and test logs are retained under the local `TestResults/backlog-7.lnkiPY` evidence directory.

## Plan Change Log

## Review Triage Log

- Medium, patched. The initial suppression test expected empty stdout, while preparation emits bounded-command progress. The test now checks the progress channel and the exact stderr failure.
- False for REQ-01 and REQ-03. Before and after native owner preparation, the Projects adapter assets had SHA-256 `39d9dae931e137bd2340656df2d51d4be2d90ce6d1ebf41d3fd3b6ad6bdb9e7e` with the same patched version and strict policy. REQ-02 binds the matched advisory snapshot in the receipt. Extending the fixture seal to more build artifacts falls outside that requirement.
- Medium, deferred as existing SDK restore behavior. The SDK owner build inherits the preparation environment and can implicitly restore after the explicit audit. A caller-supplied policy may affect that restore, and a child restore failure bypasses the explicit restore's advisory classifier. Both paths were present at the baseline. The pinned Projects adapter evaluates to all-dependency audit at low severity with warnings fatal and zero audit exemptions under the standard fixture environment. The recorded live run confirms identical adapter assets before and after the SDK build. The follow-up is in the deferred-work ledger.
- Medium, carried. The independent quick review confirmed the existing SDK restore behavior and its implications for REQ-03 and REQ-04. The existing follow-up remains at `_bmad-output/initiative-mcpcli/deferred-work.md:2231`.
- Low, patched. The Backlog 7 follow-up now uses `source_spec` and points to the actual restore and catalog preparation calls.
- Medium, carried. Implicit SDK restores during catalog preparation can inherit weaker audit settings and leave the explicit restore's `match` diagnostic in place after a child audit failure. This pre-existing REQ-03 and REQ-04 gap is already tracked (`deferred-work.md:2231`).

## Verification

The resumed review passed four focused restore and audit tests, eight MSBuild tests and vector preflight. Only the plan and ledger differed from the last live candidate. The reviewer rechecked the retained preparation and live report hashes, all 11 passing test results and all 11 clean teardowns.

- `run-with-temp python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` should pass.
- `run-with-temp python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py` should pass.
- `run-with-temp bash -c 'python3 tools/live-topology/run-vectors.py --output "$TMPDIR/preflight" --preflight-only'` should pass against Release outputs.
- Run `ASPIRE_EVIDENCE_PATH=TestResults/live-ci bash tools/live-topology/prepare-ci.sh` in a disposable clean candidate checkout with the exact source cohort and qualified tools. Keep the candidate revision, advisory classification, adapter package version and audit settings as evidence.
- Run `ASPIRE_EVIDENCE_PATH=TestResults/live-ci bash tools/live-topology/run-ci.sh` against that receipt. Check the Projects vector and qualification, skips and teardown.
- Verify regression tests fail with the reference and adapter audit check removed independently in disposable copies.

On 2026-12-14, the review reran all 432 live-topology unit tests, all eight MSBuild evaluation tests, and vector preflight successfully. It recovered the clean candidate from the retained Git bundle and compared its tree with `4fdb67829f0aea5879bc44f2f9a16e8623c59c1f`. The differences consist of the plan, the ledger closure, and the suppression test's stdout assertion. The preparation and live report hashes match the recorded evidence, and all 11 teardown receipts report zero exit codes for the isolated command and its four owned services.

A fresh clean checkout of `d03b8459230a20bdc11f92a1d43df08b53b6a7da` passed the Release build and both live hooks. Preparation recorded advisory `match` in receipt SHA-256 `7b4653498b71f24d59febf8f416ab0e78e97f33a50f2e16c53578478daeb653e`. The adapter resolved `Microsoft.Bcl.Cryptography` 11.0.1 with zero `NU1903` errors and identical restore assets before and after the SDK owner build. Live run `bf464cd278924ed69cb78bd96193dd2e` passed all eight vectors and three independent checks, including `projects.list` and `projects-qualification`, with zero skips and 11 clean teardowns. Both guard-removal checks failed their expected regression tests. The fresh evidence is in `TestResults/backlog-7-final.kXb9ZQ`.
