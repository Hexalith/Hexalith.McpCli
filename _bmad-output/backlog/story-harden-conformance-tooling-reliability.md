---
id: 1
type: story
title: "Harden Conformance Tooling Reliability"
okrs: []
invariants: []
context:
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md
after: []
refined: true
hitl: false
risk: medium
---

# Harden Conformance Tooling Reliability

## Description

Eliminate receipt-invalidation lock leakage, persistent MCP session cleanup gaps, and truncated diagnostic reporting in the v1 conformance verifier and loopback harness so upcoming Epic 6 enrollment runs fail cleanly and deterministically.

## Requirements

- **REQ-01 — Invalidate unlocked siblings on lock contention:** IF one child evidence directory holds a busy lock during preflight invalidation, THEN the enrollment verifier shall invalidate every unrelated unlocked sibling receipt before raising.
- **REQ-02 — Guarantee persistent MCP session cleanup:** WHEN no-diagnostics loopback replay ends with multiple open MCP sessions, the loopback runner shall close every session even if one close raises.
- **REQ-03 — Reuse matching persistent MCP sessions:** WHEN no-diagnostics loopback replay runs steps for the same tenant-actor pair, the loopback runner shall reuse the existing open MCP session.
- **REQ-04 — Isolate distinct persistent MCP identities:** WHEN no-diagnostics loopback replay runs steps for different tenant-actor pairs, the loopback runner shall open a separate MCP session per identity.
- **REQ-05 — Preserve completed parallel describe diagnostics:** IF one parallel operation-describe check fails during artifact verification, THEN the artifact verifier shall record all completed operation diagnostics before raising.
- **REQ-06 — Verify full fixture SDK batching:** WHEN the packaged-process fixture batches scripted query cases, automated tests shall verify every scripted case executes exactly once, including the final partial batch.

## Invariants & Boundaries

- Must not change: Production code under `src/`, approved conformance vector bytes, or standalone vs. enrollment output directory isolation.
- Must not change: Production evidence replay continues using fresh per-step processes when diagnostics capture is enabled.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01 | Mixed locked and unlocked child evidence directories | Unlocked sibling seals/receipts invalidated; enrollment verifier exits nonzero on locked child | Conformance unit test |
| REQ-02 | Multi-session no-diagnostics replay where one session exit raises | All remaining opened MCP sessions still close; cleanup error propagates | Loopback unit test |
| REQ-03 | Consecutive no-diagnostics replay steps with identical tenant and actor | One persistent MCP session serves all matching steps | Loopback unit test |
| REQ-04 | No-diagnostics replay steps spanning distinct tenant-actor pairs | Each distinct pair uses its own isolated MCP session | Loopback unit test |
| REQ-05 | Parallel operation-describe run with one failing and several succeeding operations | Completed diagnostics written to evidence before verifier raises failure | Artifact verifier unit test |
| REQ-06 | Packaged-process fixture with non-multiple query case count | Every scripted case runs once with no dropped or repeated tail case | Conformance unit test |

Verify: Run the conformance tooling unit suite (`python3 -m unittest discover -v -s tools/conformance-vectors/v1 -p 'test_*.py'`) and confirm all existing and new regression cases pass.

## References

- retrospective — _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md, section Focused diff review

## Notes

- Risk rationale: Medium — defects in conformance receipt invalidation or replay session isolation could leave stale receipts or mask cross-identity bugs during Epic 6 Folders enrollment.
- Starting locations from Epic 5 retrospective: `tools/conformance-vectors/v1/check_enrolled.py` (`invalidate_previous_receipts`), `tools/conformance-vectors/v1/run_loopback.py` (no-diagnostics replay dispatch — use a single `ExitStack`), `tools/conformance-vectors/v1/verify_artifact.py` (parallel `describe` lint loop), and `tools/conformance-vectors/v1/run_packaged_process_fixture.py` (SDK batching).
- Decision (2026-12-07): Scoped as a standalone hardening story in `_bmad-output/backlog/` while Epic 6 waits on upstream `Hexalith.Folders` release prerequisites.
