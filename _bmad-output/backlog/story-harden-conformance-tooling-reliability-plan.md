---
title: 'Harden Conformance Tooling Reliability'
type: bugfix
ticket: 1
created: '2026-12-07'
status: built
baseline_revision: '67123cdd91954efde03a3c8e9f2a6451c014c068'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran:
  - quick
review_loop_iteration: 0
context:
  - _bmad-output/backlog/story-harden-conformance-tooling-reliability.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** REQ-01, REQ-02, REQ-03, REQ-04, REQ-05, REQ-06

**Problem:** The v1 conformance verifier and loopback harness can leave stale sibling receipts when one child lock is busy, leak persistent MCP sessions if a close raises, drop later parallel `describe` diagnostics after an earlier failure, and lack automated verification that fixture SDK batching executes every scripted case including a partial tail batch.

**Approach:** Harden child receipt invalidation in `check_enrolled.py`, manage no-diagnostics persistent MCP sessions via a single `ExitStack` in `run_loopback.py`, record all completed parallel `describe` outcomes before raising in `verify_artifact.py`, and add unit regressions across all six requirements.

## Boundaries & Constraints

**Always:**
- Preserve standalone vs. enrollment output directory isolation and lock ordering (`require_evidence_directory` before locking any child directory so symlinked targets are never written).
- Keep fresh per-step MCP processes when diagnostics capture is enabled (`evidence_dir is not None`).
- Keep deterministic sorted operation order in `verify_artifact.py` `receipt['checks']` and preserve failure receipt/exit semantics.
- Keep `type(head) is HeadProcess` in `run_loopback.py` so existing `Mock`-based `run_catalog` tests continue passing.

**Never:**
- Never modify production code under `src/` or approved conformance vector bytes (`sample-*.json`, `current/modules/**`).
- Never suppress lock contention, session close, or `describe` failures—record/cleanup first, then raise.
- Never alter `run_packaged_process_fixture.py` batching behavior unless a defect is found; REQ-06 adds test coverage for the existing partition.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| REQ-01 | Mixed locked/unlocked children | Unlocked siblings before and after a child locked via `evidence_run` | Unlocked siblings lose `artifact.sha512` and get `invalidated` `verification.json`; locked child untouched | First lock/dir error propagates; exit 1, `enrolled.json` `failed`, `fullV1Accepted: false` |
| REQ-02 | Multi-session exit failure | 2+ `(tenant, actor)` sessions open (`evidence_dir=None`); one `__exit__` raises | Remaining open sessions still close LIFO via `ExitStack` | Cleanup exception propagates after all closes |
| REQ-03 | Matching identity reuse | Multiple steps with identical `(tenant, actor)` (`evidence_dir=None`) | One `_mcp_session` serves all matching steps | No error expected |
| REQ-04 | Distinct identity isolation | Steps with distinct `(tenant, actor)` pairs (`evidence_dir=None`) | Separate `_mcp_session` per pair; each step routes to its own session | No error expected |
| REQ-05 | Parallel `describe` failure | 3+ operations where an earlier op exits nonzero or raises while later ops complete | Every completed op writes `<op>.stdout.txt`, `<op>.stderr.txt`, and `receipt['checks']` in sorted order | First error raises after recording all completed ops; `verification.json` `failed`, no `artifact.sha512`, no `validate_vectors` |
| REQ-06 | Fixture SDK partial-tail batching | `sdk_response_cases` with 41 scripted query steps (`batch_size=10`) | 5 batches `[10, 10, 10, 10, 1]` launch; all 41 steps execute once in order (tail has `prerequisites == []`) | No error expected |

</frozen-after-approval>

## Code Map

- `tools/conformance-vectors/v1/check_enrolled.py` -- `invalidate_previous_receipts` (L99–118) calls `lock_child(parent)` in `else:` outside `try:`, aborting before later siblings and `invalidate_children` (L120–126). `_check_enrollment` (L389, L461–473) handles failure recording.
- `tools/conformance-vectors/v1/run_loopback.py` -- `contextlib` import (L10); `replay_vector` (L1204–1236) manually tracks `(ctx, caller)` and loops `ctx.__exit__(None, None, None)` in `finally:` (L1228–1230). `use_session` (L1209) guards `label == "MCP" and diagnostics is None and type(head) is HeadProcess`.
- `tools/conformance-vectors/v1/verify_artifact.py` -- `check_host` parallel `describe` (L433–442) uses `list(pool.map(...))` and unguarded `record._record_result` (L305–322) + `json.loads`, aborting before later outcomes are written. `_verify` (L577–579) calls `record.fail(error)`.
- `tools/conformance-vectors/v1/run_packaged_process_fixture.py` -- `sdk_response_cases` (L70–224) builds 41 query steps (`all_query_steps`, L173), chunks by `batch_size = 10` (L174–189), dispatches `run_loopback.py` via `ThreadPoolExecutor` (L191–200).
- `tools/conformance-vectors/v1/test_enrolled.py` -- `EnrolledPreflightTests` (L648–1438; locks L1103–1176) and `VerificationReportTests` (L1556–1676; parallel describe L1644–1675). Reuse `seed_successful_child`, `assert_invalidated_child`, `invoke`, `evidence_run`, `execute`.
- `tools/conformance-vectors/v1/test_loopback.py` -- `McpInvocationBudgetTests` (L1961–1997); `run_catalog` patch pattern at L1459–1560 and L1883–1946. Use a real `HeadProcess` instance with patched methods so `type(head) is HeadProcess` holds.
- `tools/conformance-vectors/v1/test_process_fixture.py` -- fixture unit tests; repo root is `Path(__file__).resolve().parents[3]`.

## Tasks & Acceptance

**Execution:**
- [x] `tools/conformance-vectors/v1/check_enrolled.py` -- Move `lock_child(parent)` inside `try:` after `require_evidence_directory(parent)`, catch `(RuntimeError, OSError)` keeping `first_error`, call `invalidate_children` on `valid_parents`, then raise `first_error` -- Satisfies REQ-01.
- [x] `tools/conformance-vectors/v1/run_loopback.py` -- Import `ExitStack` and replace manual `__enter__`/`__exit__` tracking in `replay_vector` with `with ExitStack() as mcp_stack:` entering `head._mcp_session(gateway.url, *session_key)` inside the `try:` block -- Satisfies REQ-02, REQ-03, REQ-04.
- [x] `tools/conformance-vectors/v1/verify_artifact.py` -- Submit `describe_operation` via `pool.submit`, iterate `(operation, future)` in sorted order catching `Exception` to record every completed operation's diagnostics/`receipt['checks']`, then raise `first_error` before `check_lint` -- Satisfies REQ-05.
- [x] `tools/conformance-vectors/v1/test_enrolled.py` -- Add unit tests for REQ-01 (locked child flanked by unlocked siblings) and REQ-05 (parallel `describe` failure preserving earlier and later completed diagnostics, plus worker exception) -- Guards REQ-01 and REQ-05.
- [x] `tools/conformance-vectors/v1/test_loopback.py` -- Add replay-level `run_catalog` tests with a real `HeadProcess` for REQ-02, REQ-03, REQ-04, and diagnostics-enabled fresh-process fallback -- Guards REQ-02, REQ-03, REQ-04, and diagnostics invariant.
- [x] `tools/conformance-vectors/v1/test_process_fixture.py` -- Add unit test invoking `sdk_response_cases` with patched `run` and trailing loopback calls to verify all 41 scripted query steps run once across 5 batches (`[10, 10, 10, 10, 1]`) -- Satisfies REQ-06.

**Acceptance Criteria:**
- REQ-01..REQ-06: WHEN `python3 -m unittest discover -v -s tools/conformance-vectors/v1 -p 'test_*.py'` runs, the suite shall pass all existing and new regression cases covering every row in the I/O & Edge-Case Matrix with zero production `src/` or approved vector modifications.
- Diagnostics invariant: WHEN `evidence_dir` is provided to `run_catalog`, `run_loopback.py` shall continue executing MCP steps via fresh per-step `head.mcp` calls without entering `_mcp_session`.

## Implementation Notes

- Implemented all six requirements across `check_enrolled.py`, `run_loopback.py`, `verify_artifact.py`, `test_enrolled.py`, `test_loopback.py`, and `test_process_fixture.py` with zero changes to `src/` or approved vector files.
- Verified with `python3 -m unittest discover -v -s tools/conformance-vectors/v1 -p 'test_*.py'` (269 tests, OK); matrix audit confirmed all 8 new tests covering REQ-01..REQ-06 and the diagnostics invariant ran and passed.
- Patched both `quick` review findings (`_mcp_session` `session_error` scoping + real-session `ExitStack` regression tests, and exact 41-step ordering assertion in `test_process_fixture.py`); re-verified all 271 tests pass with zero `src/` or approved vector diffs.

## Plan Change Log

## Review Triage Log

### Pass 1 (`quick`) — counts: high=1, medium=1, low=0, false=0, maybe-false=0

- **`tools/conformance-vectors/v1/run_loopback.py:536-565,1211-1228` (`high`, `patch`)** — Verified against `validate.py:57` (`VectorError(ValueError)`) and `run_loopback.py:544-565`: `ExitStack.enter_context` throws active loop or sibling-close exceptions into every open `_mcp_session`'s `yield invoke`, where `except (KeyError, ValueError, OSError)` catches and re-wraps them once per open session with unrelated stderr. Action: patch `_mcp_session` to only wrap exceptions raised by that session's own operations (`Popen`, init, `invoke`, `_stop_mcp_process`) and add real-`_mcp_session` + `ExitStack` regression tests in `test_loopback.py`.
- **`tools/conformance-vectors/v1/test_process_fixture.py:448-468` (`medium`, `patch`)** — Verified: `test_sdk_response_cases_executes_all_41_query_steps_once_across_five_batches` checks batch sizes, total count, set uniqueness, and batch 4's tail, but not exact ordering of steps 0–39 (swapping batches 0–3 or `batch_steps[:-1]`/`batch_steps[-1]` would pass). Action: patch test in `test_process_fixture.py` to assert the exact ordered sequence of all 41 scripted query steps across batches 0–4.

## Verification

**Commands:**
- `python3 -m unittest discover -v -s tools/conformance-vectors/v1 -p 'test_*.py'` -- expected: 0 failures, 0 errors across `test_enrolled.py`, `test_loopback.py`, `test_process_fixture.py`, and `test_validate.py`.
- `git diff --stat -- src/ tools/conformance-vectors/v1/sample-*.json tools/conformance-vectors/v1/current/` -- expected: empty output.
