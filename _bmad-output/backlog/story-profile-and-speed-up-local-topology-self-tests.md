---
id: 4
type: story
title: "Profile and Speed Up Local Live-Topology Self-Tests"
okrs: []
invariants: []
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md
  - tools/live-topology/README.md
after: []
refined: true
hitl: false
risk: low
---

# Profile and Speed Up Local Live-Topology Self-Tests

## Description

Profile and optimize the default local live-topology Python self-test suite so local verification drops from ~29 minutes to a rapid feedback loop ahead of Epic 6 Folders live-plan work, without dropping coverage or re-entering product CI.

## Requirements

- **REQ-01 — Capture baseline timing profile:** WHEN the baseline topology self-test suite runs, the profiling check shall record per-module and slowest-test runtimes.
- **REQ-02 — Meet local suite runtime target:** WHEN the default local live-topology self-test command runs, the full suite shall complete within 180 seconds.
- **REQ-03 — Preserve default test count:** WHEN the default local live-topology self-test command runs, the suite shall pass all existing tests with zero skips.
- **REQ-04 — Preserve opt-in MSBuild suite:** WHEN the opt-in MSBuild evaluation suite runs, the suite shall pass all eight checks with zero skips.
- **REQ-05 — Reject removed topology safety guards:** IF a live-topology safety guard is disabled during verification, THEN the optimized self-test suite shall fail.
- **REQ-06 — Keep self-tests outside product CI:** WHEN the Linux conformance product gate runs, the runner shall omit local live-topology self-test discovery.
- **REQ-07 — Update local verification docs:** WHEN optimization finishes, the live-topology guide shall document the default command and measured runtime improvement.
- **REQ-08 — Close the local-speed deferral:** WHEN verification completes, the deferred-work ledger shall mark the Story 5.26 local-speed entry done with measured evidence.

## Invariants & Boundaries

- Must not change: Production code under `src/`, approved conformance vectors, live companion plans, or `Hexalith.CiCd`-owned files.
- Must not change: Existing live-topology safety contracts (isolation, teardown, redaction, provenance, receipt sealing, and shape gating) — optimize test fixture setup and wait bounds rather than weakening assertions.
- Must not change: Separation between default local discovery and the eight opt-in real-MSBuild evaluation checks.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01 | Baseline run of default live-topology self-tests | Per-module timings and slowest test cases recorded in build plan | Timed unittest run |
| REQ-02 | Default local discovery command after optimization | Exit 0 with wall-clock duration <= 180 seconds | Timed unittest run |
| REQ-03 | Full default discovery across all `test_*.py` modules | All existing tests (at least 424) pass with zero skips | Live-topology unit suite |
| REQ-04 | Opt-in MSBuild evaluation module invocation | All eight MSBuild evaluation tests pass with zero skips | MSBuild evaluation suite |
| REQ-05 | Temporary guard-removal spot check on optimized fixture tests | Affected tests fail loudly rather than passing via over-mocked stubs | Negative regression check |
| REQ-06 | Product CI script unit suite | Linux conformance phase excludes live-topology self-test discovery | Script unit suite |
| REQ-07 | Review of live-topology guide | Exact default and opt-in commands match measured local behavior | Doc inspection |
| REQ-08 | Review of deferred-work ledger | Story 5.26 local-speed entry carries `status: done` and measured timings | Ledger inspection |

Verify: Run `time python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, `python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py`, and `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'`; confirm all pass with zero skips and default discovery completes within 180 seconds.

## References

- deferred-work — _bmad-output/initiative-mcpcli/deferred-work.md, section Deferred from: code review of spec-5-26-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci.md (2026-12-02)
- retrospective — _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md, section Aggregate views and criteria
- guide — tools/live-topology/README.md, section Disposable live topology runtime

## Notes

- Risk rationale: Low — changes are confined to local Python test harnesses and documentation under `tools/live-topology/`, with zero production `src/` or product CI contract changes.
- Starting locations from Story 5.26 review and Epic 5 retrospective: `tools/live-topology/test_ci.py` (197 tests — repeated synthetic git repo and bash hook setup), `tools/live-topology/test_lane.py` (55 tests), `tools/live-topology/test_live_plans.py` (55 tests), `tools/live-topology/test_runtime.py` (26 tests), `tools/live-topology/test_live_runner.py` (35 tests), `tools/live-topology/msbuild_evaluation_tests.py` (8 opt-in checks), `tools/live-topology/README.md`, and `_bmad-output/initiative-mcpcli/deferred-work.md` (line 1947).
- Decision (2026-12-12): Approved as standalone Backlog 4 (`risk: low`, `hitl: false`, `after: []`) with a 180-second (3-minute) target for the default local topology self-test suite, keeping all existing tests passing with zero skips and keeping the suite outside product CI.
