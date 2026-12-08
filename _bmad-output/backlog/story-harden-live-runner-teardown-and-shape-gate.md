---
id: 2
type: story
title: "Harden Live Runner Teardown and Shape Gate"
okrs: []
invariants: []
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - tools/live-topology/README.md
  - tools/conformance-vectors/v1/README.md
after: []
refined: true
hitl: false
risk: medium
---

# Harden Live Runner Teardown and Shape Gate

## Description

Close the selected Story 5.27 live-topology deferrals so process-group teardown faults abort remaining runs immediately, outer CI preserves cancellation-sealing grace within the action kill budget, and live preflight enforces per-shape coverage on selected companion plans.

## Requirements

- **REQ-01 — Abort immediately on unconfirmed teardown:** IF vector process-group teardown fails or times out, THEN the vector runner shall classify an immediate infrastructure failure with no subsequent vector launch.
- **REQ-02 — Preserve cancellation-sealing headroom:** WHEN the outer live CI supervisor sends `SIGTERM` to a vector runner, the supervisor shall grant teardown plus cancellation-sealing headroom before `SIGKILL`.
- **REQ-03 — Enforce selected live shape coverage:** WHEN live preflight validates selected companion plans for an enrolled module, the planner shall fail if any required Operation Shape lacks coverage.
- **REQ-04 — Verify independent live proof bindings:** WHEN an enrolled module covers a live Operation Shape via an independent proof, live preflight shall verify that explicit binding.
- **REQ-05 — Keep live-shape policy docs aligned:** WHEN live preflight enforces per-shape companion-plan coverage, the live-topology and conformance-vector guides shall state that policy consistently.

## Invariants & Boundaries

- Must not change: Production code under `src/`, approved live plan hashes, or the three independent live cases (boundary, Projects qualification, smoke).
- Must not change: Generic runner policy — never hardcode shape strings, module names, or shape counts in the live planner; keep independent-proof bindings declarative.
- Must not change: Existing non-live topology preflight pass on the current Tenants, Parties, and Projects cohort.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01 | Simulated teardown exception/timeout after child wrote passing artifacts | Vector runner triggers immediate fail-fast and launches zero further vectors | Live-topology unit test |
| REQ-02 | Simulated child consuming full `SIGTERM` + `SIGKILL` grace before sealing cancellation | Outer CI supervisor waits past teardown grace so cancellation report seals cleanly | Live-topology unit test |
| REQ-03 | Cohort missing the only companion plan for a declared Operation Shape | Live preflight fails naming the uncovered Operation Shape | Live-topology unit test |
| REQ-04 (pass) | Current cohort with Projects independent qualification binding intact | Live preflight passes with all active plans and explicit independent proof accounted | `run-vectors.py --preflight-only` |
| REQ-04 (fail) | Cohort with missing or mismatched independent-proof binding for a shape lacking a companion plan | Live preflight fails rather than waiving the uncovered shape | Live-topology unit test |
| REQ-05 | Review of live-topology and conformance-vector guides | Both guides document per-shape companion-plan enforcement and independent-proof accounting | Doc inspection |

Verify: Run `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` (or the targeted `test_live_plans.py`, `test_lane.py`, and `test_ci.py` modules) and `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only`.

## References

- deferred-work — _bmad-output/initiative-mcpcli/deferred-work.md, section Deferred from: quick review of Story 5.27 live topology (2026-12-05)
- guide — tools/live-topology/README.md, section Required CI lane
- conformance-guide — tools/conformance-vectors/v1/README.md, section Module author approval

## Notes

- Risk rationale: Medium — a missed live Operation Shape or silent teardown failure could either under-qualify upcoming Folders live plans or leave orphaned Aspire/Dapr processes in CI.
- Starting locations from Story 5.27 deferred-work entries: `tools/live-topology/run-vectors.py` (teardown failure classification & scheduler), `tools/live-topology/ci.py` (outer `SIGTERM` cleanup deadline), `tools/live-topology/live_plans.py` (shape check on selected plans), `tools/live-topology/test_live_plans.py`, `tools/live-topology/test_lane.py`, `tools/live-topology/test_ci.py`, `tools/live-topology/README.md`, and `tools/conformance-vectors/v1/README.md`.
- Outer kill ceiling for `REQ-02`: `.github/actions/linux-live/action.yml` enforces `--kill-after=30s` on `ci.py`, while `ci.py` waits 25s and `run-vectors.py` currently allocates 20s `SIGTERM` + 5s `SIGKILL` = 25s. Keep the combined teardown + cancellation-sealing window inside the outer action ceiling (or move the action/local hook `--kill-after` and guide together).
- Decision (2026-12-07): Scoped as a standalone hardening story in `_bmad-output/backlog/` while Epic 6 waits on upstream `Hexalith.Folders` release prerequisites. The older Story 5.27 README split-workflow contradiction was already resolved on `main` by Story 5.28 (`d9fea1af`), so it is dropped from this story. Concurrent multi-worker requalification, the 29-minute full-suite profiling, and the two Story 5.27 acceptance-record reconciliations (historical independent-case count and live-preparation/split-conformance binding) remain out of scope here.
