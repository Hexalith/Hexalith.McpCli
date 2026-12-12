---
id: 5
type: story
title: "Reconcile Split Live CI Contracts and Retire Inactive Monolithic Action"
okrs: []
invariants: []
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md
  - tools/live-topology/README.md
  - tools/proprietary-surfaces/v1/README.md
  - README.md
after: [4]
refined: true
hitl: false
risk: medium
---

# Reconcile Split Live CI Contracts and Retire Inactive Monolithic Action

## Description

Now that the six-job split CI workflow has passed cleanly on hosted Linux, retire the inactive monolithic composite action, reconcile the split conformance and three-independent-case acceptance records, and close five already-resolved deferred-work entries.

## Requirements

- **REQ-01 — Retire inactive monolithic action:** WHEN the split CI cleanup lands, the repository shall remove the inactive monolithic composite action directory.
- **REQ-02 — Reconcile split conformance binding:** WHEN the Linux conformance gate runs in split CI, the runner shall bind checked-out source without a live-preparation receipt.
- **REQ-03 — Reject unsupported live-preparation flags:** IF a caller passes a retired live-preparation flag to the product runner, THEN the runner shall exit nonzero with a parser error.
- **REQ-04 — Preserve all three independent live cases:** WHEN the live CI runner executes, the runner shall preserve boundary, Projects qualification, and smoke as independent cases.
- **REQ-05 — Reconcile independent-case acceptance documentation:** WHEN documentation describes live CI acceptance, the guides and README shall state the active three-independent-case and split-job contract consistently.
- **REQ-06 — Close resolved ledger entries:** WHEN the cleanup finishes, the deferred-work ledger shall mark the two reconciled Story 5.27 entries and five previously fixed entries done with commit evidence.

## Invariants & Boundaries

- Must not change: Production code under `src/`, `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/Hexalith.Builds`), approved conformance vectors, or approved live companion plans.
- Must not change: Active composite actions under `.github/actions/linux-packages/`, `.github/actions/linux-conformance/`, `.github/actions/linux-live/`, `.github/actions/windows-product/`, and `.github/actions/macos-product/`.
- Must not change: Clean-checkout SHA verification, cold Catalog benchmark gating, or live boundary/vector/post-case provenance sealing.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01 | Repository inspection after cleanup | `.github/actions/after-unit-tests/` removed; no active script or guide instructs using it | File & grep check |
| REQ-02 | Product CI script tests for `linux-conformance` | Split clean-`HEAD` conformance binds source SHA cleanly with zero broken references | Script unit suite |
| REQ-03 | Invalid CLI argument invocation against `product_ci.py` | Runner exits nonzero with explicit parser error | Script unit suite |
| REQ-04 | Live-topology CI unit tests and preflight | Boundary, Projects qualification, and smoke remain enforced with distinct isolated runtimes | Live-topology unit suite & preflight |
| REQ-05 | Cross-check of README, live-topology guide, and census guide | All three docs consistently describe the six-job split and 8-plan + 3-independent-case live lane | Doc inspection |
| REQ-06 | Inspection of `deferred-work.md` | Both reconciled Story 5.27 entries (independent-case count and live-preparation split) and the five previously fixed entries (Story 5.3 profile identity inheritance; Story 5.27 per-shape live proof, teardown fail-fast, cancellation headroom, and split README path) record `status: done` with exact commit/PR evidence | Ledger inspection |

Verify: Run `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'`, `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, and `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only`; confirm all pass and `.github/actions/after-unit-tests/` is absent.

## References

- deferred-work — _bmad-output/initiative-mcpcli/deferred-work.md, section Deferred from: quick review of Story 5.27 live topology (2026-12-05)
- deferred-work-settings — _bmad-output/initiative-mcpcli/deferred-work.md, section Deferred from: implementation of spec-5-3-enroll-replacement-contracts-and-profiles.md (2026-11-08)
- retrospective — _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md, section Behavior verification
- readme — README.md, section Live topology and semantic vectors
- guide — tools/live-topology/README.md, section Required CI lane
- guide-semantic — tools/live-topology/README.md, section Complete semantic lane
- census-guide — tools/proprietary-surfaces/v1/README.md, section Versioned changes

## Notes

- Risk rationale: Medium — modifies `scripts/product_ci.py` and removes a composite action under `.github/actions/`, where a missed caller or weakened source-SHA check could break hosted Linux conformance.
- Sequencing (`after: [4]`): Touches `tools/live-topology/test_ci.py` and `tools/live-topology/README.md`, which Backlog 4 optimizes; running after Backlog 4 prevents merge collisions and speeds up verification.
- Starting locations: `.github/actions/after-unit-tests/action.yml` (retire), `scripts/product_ci.py` (`--live-preparation`), `scripts/tests/test_product_ci.py`, `tools/live-topology/test_ci.py`, `tools/live-topology/README.md`, `tools/proprietary-surfaces/v1/README.md`, `README.md`, and `_bmad-output/initiative-mcpcli/deferred-work.md` (L1013, L2173, L2177, L2181, L2185, L2189, L2193).
- Decision (2026-12-12): Approved as standalone Backlog 5 (`risk: medium`, `hitl: false`, `after: [4]`). Retire `.github/actions/after-unit-tests/`, remove the unused `--live-preparation` flag from `scripts/product_ci.py`, preserve all three independent live cases (boundary, Projects qualification, smoke), and fold closure of the five already-resolved `deferred-work.md` entries (L1013, L2173, L2185, L2189, L2193) alongside L2177 and L2181 into this story.
