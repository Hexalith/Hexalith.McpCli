---
id: 6
type: spike
title: "Can Qualified Live CI Safely Run Two Concurrent Native Vector Workers?"
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - tools/live-topology/README.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md
after: [4, 5]
refined: true
hitl: true
risk: medium
---

# Can Qualified Live CI Safely Run Two Concurrent Native Vector Workers?

## Description

Qualified live CI currently forces serial vector execution (`--max-workers 1`, ~36–45 minutes) to protect five-host Aspire/Dapr startup headroom, while direct runs default to two workers. Before Epic 6 Story 6.1 (Enroll the Folders Contracts Release) adds Folders live vectors to the lane, determine whether qualified native runs can safely raise concurrency to two workers within the five-host startup budget—or formally keep serial execution as the qualified default. The repository maintainer reviews the measured two-worker startup margins and signs off on the go/no-go decision before any CI worker-count change lands.

## Approach

1. Inspect current serial live timing, fixture startup deadlines, and host CPU/memory limits across the eight active plans.
2. Prepare a fresh isolated native topology and record a baseline serial (`--max-workers 1`) wall-clock and startup-latency run.
3. Run the identical eight-plan qualified vector sweep with `--max-workers 2` at least twice, measuring startup times and failures.
4. Compare serial vs. two-worker latency, peak startup margin against the fixture timeout, failure rate, and teardown reliability.
5. Time-box the spike to 4 hours; require zero timeouts and >= 25% startup headroom to adopt two workers.
6. Record the recommendation and obtain maintainer sign-off before changing the qualified worker flag or keeping serial execution.

## Acceptance Criteria

1. **Candidate comparison:** Compare `--max-workers 1` and `--max-workers 2` across wall-clock duration, per-vector five-host startup margin, peak resource contention, and teardown reliability.
   Verify: Comparison table recorded in the spike plan (`_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md`).
2. **Working prototype:** Execute real isolated native topology runs for the eight active companion plans under `--max-workers 2` with private per-run temp directories and namespace isolation verified.
   Verify: Retained `live-lane.json` summary metrics (redacted, non-committed scratch or cited run receipts) documented in the spike plan.
3. **Recorded decision:** Document whether qualified CI keeps `--max-workers 1` or moves to `--max-workers 2` (and any follow-up ticket needed), and update the Story 5.27 ledger entry accordingly.
   Verify: Decision recorded in `tools/live-topology/README.md` (if policy/rationale updates) and the Story 5.27 concurrent-native-vectors entry in `_bmad-output/initiative-mcpcli/deferred-work.md`.
4. **Owner sign-off:** Confirm the go/no-go concurrency decision with the repository maintainer before any CI worker-count change lands.
   Verify: Maintainer sign-off recorded as a dated `Decision:` line in this ticket's Notes or the spike plan.

## References

- deferred-work — _bmad-output/initiative-mcpcli/deferred-work.md, section Deferred from: quick review of Story 5.27 live topology (2026-12-05)
- story-5-27 — _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md, section Review Triage Log
- guide — tools/live-topology/README.md, section Complete semantic lane

## Notes

- Risk rationale: Medium — raising qualified live CI to two concurrent five-host topologies without proven startup headroom could introduce intermittent Aspire/Dapr timeouts on 4-vCPU hosted Linux runners.
- Human-in-the-loop step (`hitl: true`): Maintainer reviews the measured two-worker startup margins and signs off on either keeping serial `--max-workers 1` or authorizing a follow-up change to `--max-workers 2`.
- Sequencing (`after: [4, 5]`): Runs after Backlog 4 speeds up local topology verification and Backlog 5 settles the split-lane CI documentation and contracts.
- Starting locations: `tools/live-topology/ci.py` (lines 1844–1845 `--max-workers 1`), `tools/live-topology/run-vectors.py`, `tools/live-topology/run-isolated.py`, `tools/live-topology/README.md`, and `_bmad-output/initiative-mcpcli/deferred-work.md` (baseline line 2169).
- Decision (2026-12-12): Approved as standalone Backlog 6 (`type: spike`, `risk: medium`, `hitl: true`, `after: [4, 5]`) with a 4-hour time box and an exit bar of zero timeouts and >= 25% five-host startup headroom across repeated two-worker runs before changing `ci.py` or spinning off a follow-up story.
