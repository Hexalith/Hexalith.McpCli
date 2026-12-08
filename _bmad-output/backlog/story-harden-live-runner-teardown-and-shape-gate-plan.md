---
title: 'Harden Live Runner Teardown and Shape Gate'
type: bugfix
ticket: 2
created: '2026-12-08'
status: built
baseline_revision: '2c01354f3c9ee0d17238ad38b361abddbd08a905'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran:
  - quick
review_loop_iteration: 0
context:
  - _bmad-output/backlog/story-harden-live-runner-teardown-and-shape-gate.md
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - tools/live-topology/README.md
  - tools/conformance-vectors/v1/README.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** REQ-01, REQ-02, REQ-03, REQ-04, REQ-05

**Problem:** Three Story 5.27 live-topology gaps remain: unconfirmed vector process-group teardown loses the child exit code and falls back to artifact inspection (allowing later vectors to launch after passing artifacts were written), `run-vectors.py`'s 25s teardown grace matches `ci.py`'s 25s TERM wait with zero cancellation-sealing headroom, and `live_plans.py` checks only Operation `kind` rather than per-Operation-Shape live coverage and verified independent live proof bindings.

**Approach:** Propagate structured teardown errors as immediate infrastructure fail-fast in `run-vectors.py`, reserve 4s cancellation-sealing headroom inside `ci.py`'s 25s cleanup grace and 30s outer `--kill-after`, enforce per-Operation-Shape live coverage in `live_plans.py` with a declarative independent-proof manifest outside `plans-current/`, and align both topology/conformance READMEs.

## Boundaries & Constraints

**Always:**
- Preserve all three independent live cases (`boundary`, `projects-qualification`, `smoke`) and their `ci.PRE_VECTOR_CASES` / `ci.POST_VECTOR_CASES` / `ci.INDEPENDENT_CASES` exports.
- Keep `live_plans.py` and `run-vectors.py` strictly generic: treat Operation Shapes as opaque strings from `_manifest_shapes`, never hardcode shape strings, module names, or shape counts; keep independent-proof bindings declarative.
- Keep `stop_child_group(child)` raising `subprocess.TimeoutExpired(child.args, KILL_GROUP_GRACE_SECONDS)` on surviving group members.
- Keep `tools/live-topology/plans-current/` containing ONLY the 8 approved companion plan `*.json` files (place the independent-proof manifest directly under `tools/live-topology/`) and keep `bindings.json` format unchanged.
- Keep `run-vectors.py --preflight-only` passing on the current Tenants, Parties, and Projects cohort, and preserve final-vector non-fail-fast semantics and `--max-failures 0` behavior for ordinary child failures.

**Never:**
- Never modify production code under `src/`, approved live plan hashes (`plans-current/*.json`), approved vectors, or `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `references/Hexalith.Builds/**`).
- Never write unit tests asserting workflow YAML text.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| REQ-01 | Teardown fault after passing artifacts | `stop_child_group` raises `TimeoutExpired` or `OSError` after child exits 0 with valid passing artifacts | Scheduler triggers immediate fail-fast (`failFastTriggered: true`), preserves attempted `exitCode`, marks remaining vectors `skipped-fail-fast`, launches 0 further vectors (including under `--max-failures 0`) | `ProcessGroupTeardownError` recorded on failed vector; final-vector fault fails run without `failFastTriggered` |
| REQ-02 | Full TERM+KILL teardown under outer SIGTERM | Child group consumes full `STOP_GROUP_GRACE_SECONDS + KILL_GROUP_GRACE_SECONDS` (17+4=21s) inside `ci.py`'s 25s cleanup grace (`--kill-after=30s`) | `ci.py` waits past teardown grace; `run-vectors.py` seals `live-lane.json` cleanly before `SIGKILL`; cross-file budget inequalities hold strictly | `ci.py` still escalates to `SIGKILL` + 1s reap after 25s if child exceeds grace |
| REQ-03 | Uncovered live Operation Shape | Cohort missing the sole companion plan for a declared Operation Shape (e.g. `parties.get-party`) while another plan for that kind exists | `live_plans.preflight` fails naming the module, uncovered Operation Shape key, and its operations | Raises `VectorError` |
| REQ-04 (pass) | Verified independent live proof | Current cohort with `independent-live-proofs-current.json` binding `projects.describe` -> `projects-qualification` and matching `vectorSha256` | `run-vectors.py --preflight-only` passes with all 8 companion plans and `projects.describe` shape accounted | No error expected |
| REQ-04 (fail) | Missing or invalid independent proof | Missing binding file, missing entry for uncovered shape, unknown CI case/class/method, wrong `vectorSha256`, duplicate/orphan entry, or overlap with `plans-current/` | `live_plans.preflight` rejects binding and never waives an uncovered Operation Shape | Raises `VectorError` |
| REQ-05 | Policy guide alignment | `tools/live-topology/README.md` and `tools/conformance-vectors/v1/README.md` | Both guides document per-Operation-Shape live enforcement, declarative independent-proof verification, and aligned teardown/sealing headroom | Manual doc inspection |

</frozen-after-approval>

## Code Map

- `tools/live-topology/run-vectors.py` -- `STOP_GROUP_GRACE_SECONDS` / `KILL_GROUP_GRACE_SECONDS` (L29–30, currently 20/5 -> change to 17/4 = 21s, leaving 2s above `run-isolated.py`'s 10+5=15s and 4s below `ci.py`'s 25s); `stop_child_group` (L150–172); `bounded_child` (L175–195) loses `code` when `finally:` raises; `run_vector` (L291–343) catches `Exception` without teardown marker; `collect_completed` (L486–515) falls back to `classify_immediate_fail_fast(output, None)`.
- `tools/live-topology/ci.py` -- `bounded()` (L353–418) hardcodes `--kill-after=30s`, `cleanup_deadline = +25`, `child.wait(timeout=25)`, reap `timeout=1`; extract `BOUNDED_KILL_AFTER_SECONDS = 30`, `BOUNDED_CLEANUP_GRACE_SECONDS = 25`, `BOUNDED_KILL_REAP_SECONDS = 1` and update L379 comment. `INDEPENDENT_CASES` (L1513–1520) defines `boundary`, `projects-qualification`, `smoke`.
- `tools/live-topology/independent-live-proofs-current.json` -- New closed-schema manifest (`schemaVersion: 1`, `proofs: [{operation, case, class, method, vectorSha256}]`) binding `projects.describe` to `projects-qualification` (`Hexalith.McpCli.Integration.Tests.ProjectsReadQualificationTests.QualifiesPopulatedReadsAndAccessDenial`, `vectorSha256: 678161829cbc9a9f4aa84bcc4b719206f857e5558261d8f5f26a3691dafe4aba`). Must NOT live inside `plans-current/`.
- `tools/live-topology/live_plans.py` -- `preflight` (L367–486) discards `_manifest_shapes(head, package)` (L418) and checks only `require_live_kinds` (L449). Reuse `validate.shape_coverage` (`tools/conformance-vectors/v1/validate.py:356–368`), freeze `independent-live-proofs-current.json` under `output / 'inputs'`, validate against `ci.INDEPENDENT_CASES`, frozen approved vector hashes, and non-overlap with `plans-current/`.
- `tools/live-topology/test_lane.py` -- `LaneTests` (L22+): passing-artifact helpers at L123–128, L353–402, L1067–1080; fail-fast scheduler tests at L653–683, L1151–1229, L1268.
- `tools/live-topology/test_ci.py` -- `_CiHooksBase` (L390+): subprocess cancellation test at L3665–3756, escalation test at L3794–3819, budget invariants at L5646–5665.
- `tools/live-topology/test_live_plans.py` -- `test_vector_without_a_plan_stays_loopback_only` (L467–477) currently drops `parties.get-party` (sole plan for its shape); update to drop redundant-shape `tenants.get-tenant-audit` and add REQ-03/REQ-04 tests.
- `tools/live-topology/README.md` (L80–101, L161–170, L492–560) & `tools/conformance-vectors/v1/README.md` (L66–72, L123–125) -- Update live-shape policy, independent-proof binding, and teardown timing prose.

## Tasks & Acceptance

**Execution:**
- [x] `tools/live-topology/run-vectors.py` -- Add `ProcessGroupTeardownError(RuntimeError)` carrying `exit_code`, wrap `stop_child_group` failures in `bounded_child` preserving attempted `code`, mark teardown/direct `bounded_child` failures in `run_vector`, pop internal marker in `collect_completed` to trigger immediate fail-fast before `--max-failures 0` (preserving final-vector non-fail-fast and `live-lane.json` schema), and set `STOP_GROUP_GRACE_SECONDS = 17`, `KILL_GROUP_GRACE_SECONDS = 4` -- Satisfies REQ-01 and REQ-02.
- [x] `tools/live-topology/ci.py` -- Define `BOUNDED_KILL_AFTER_SECONDS = 30`, `BOUNDED_CLEANUP_GRACE_SECONDS = 25`, `BOUNDED_KILL_REAP_SECONDS = 1` in `bounded()` and update its grace comment to match `run-vectors.py`'s 21s teardown budget -- Satisfies REQ-02.
- [x] `tools/live-topology/independent-live-proofs-current.json` -- Create declarative independent live proof binding for `projects.describe` -> `projects-qualification` with its exact `vectorSha256` -- Satisfies REQ-04.
- [x] `tools/live-topology/live_plans.py` -- Add `load_independent_proofs` (freezing and validating closed schema, `ci.INDEPENDENT_CASES`, no duplicates, no plan overlap, approved-vector hash binding, no orphans) and `require_live_shapes` using `validate.shape_coverage` over `planned | module_independent_proofs` inside `preflight` -- Satisfies REQ-03 and REQ-04.
- [x] `tools/live-topology/test_lane.py` -- Add unit tests proving `stop_child_group` timeout/`OSError` after passing artifacts preserves `exitCode` and triggers immediate fail-fast with 0 subsequent launches (including `--max-failures 0`), while a final-vector teardown failure fails cleanly without `failFastTriggered` -- Guards REQ-01.
- [x] `tools/live-topology/test_ci.py` -- Add budget inequality assertions (`run-isolated` < `run-vectors STOP`, `run-vectors STOP+KILL` < `ci BOUNDED_CLEANUP_GRACE_SECONDS`, `BOUNDED_CLEANUP_GRACE_SECONDS + BOUNDED_KILL_REAP_SECONDS` < `BOUNDED_KILL_AFTER_SECONDS`) and a scaled real-subprocess test proving a child consuming full `STOP+KILL` grace still lets `run-vectors.py` seal `live-lane.json` cleanly before `SIGKILL` -- Guards REQ-02.
- [x] `tools/live-topology/test_live_plans.py` -- Update `test_vector_without_a_plan_stays_loopback_only` to drop redundant-shape `tenants.get-tenant-audit`, and add tests for REQ-03 (dropping `parties.get-party` fails naming uncovered shape) and REQ-04 (missing file/entry, unknown independent case, mismatched `vectorSha256`, plan overlap, duplicate/orphan entry) -- Guards REQ-03 and REQ-04.
- [x] `tools/live-topology/README.md` & `tools/conformance-vectors/v1/README.md` -- Align live per-Operation-Shape enforcement, declarative `independent-live-proofs-current.json` accounting, and 21s-within-25s-within-30s shutdown headroom -- Satisfies REQ-05.

**Acceptance Criteria:**
- REQ-01..REQ-04: WHEN `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` (or targeted `test_live_plans.py`, `test_lane.py`, `test_ci.py`) and `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` run, all existing and new tests and preflight pass with zero `src/` or approved plan/vector diffs.
- REQ-05: Both guides state the exact per-Operation-Shape live policy, declarative independent-proof verification, and shutdown headroom consistently.

## Implementation Notes

- Implemented REQ-01 through REQ-05 across `run-vectors.py`, `ci.py`, `independent-live-proofs-current.json`, `live_plans.py`, `test_lane.py`, `test_ci.py`, `test_live_plans.py`, `tools/live-topology/README.md`, and `tools/conformance-vectors/v1/README.md` with zero changes to `src/`, `plans-current/`, or approved vectors.
- Verified `PYTHONPATH=tools/live-topology python3 -m unittest -v test_live_plans test_lane test_ci` (306 tests, OK) and `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` (exited 0).
- Patched all four `quick` review findings (removed unused `approved_digests` param and dead `except ProcessGroupTeardownError:` branch, added guard tests for 5 schema checks and `SystemExit` non-masking, aligned `--max-failures` CLI help text, and distinguished outer hook vs. inner `BOUNDED_KILL_AFTER_SECONDS` 30s grace in `tools/live-topology/README.md`); re-verified `test_live_plans test_lane test_ci` (307 tests, OK) and `run-vectors.py --preflight-only` (exited 0).

## Plan Change Log

## Review Triage Log

### Pass 1 (`quick`) — counts: high=0, medium=2, low=2, false=0, maybe-false=0

- **`tools/live-topology/live_plans.py:370,409-416` & `tools/live-topology/test_live_plans.py:534-594` (`medium`, `patch`)** — Verified: `load_independent_proofs` has an unused/duplicated `approved_digests` parameter and untested schema guards (`not isinstance(document, dict)`, `not isinstance(entries, list)`, `not isinstance(entry, dict)`, empty string `""`, non-string field), violating `AGENTS.md:124`. Action: remove unused `approved_digests` param/block from `load_independent_proofs` and add failing-if-removed subtests for every remaining guard in `test_live_plans.py`.
- **`tools/live-topology/run-vectors.py:207-221` & `tools/live-topology/test_lane.py:1671-1811` (`medium`, `patch`)** — Verified: `bounded_child`'s separate `except ProcessGroupTeardownError:` branch is dead (and would drop `exit_code` if `None`), and the `non_exception` guard preventing teardown `Exception` from masking `SystemExit`/`KeyboardInterrupt` has no unit test. Action: remove dead `except ProcessGroupTeardownError:` branch in `bounded_child` and add a `test_lane.py` test verifying `SystemExit` is not masked when `stop_child_group` raises.
- **`tools/live-topology/run-vectors.py:390-391` (`low`, `patch`)** — Verified: `--max-failures` CLI help still says `(0 disables fail-fast)` despite teardown/worker/child-launch failures aborting under `--max-failures 0`. Action: align CLI help text with updated behavior.
- **`tools/live-topology/README.md:546` (`low`, `patch`)** — Verified: README conflates the outer hook 30-second kill grace (`action.yml`, `run-ci.sh`, `prepare-ci.sh`) with `ci.py`'s inner `BOUNDED_KILL_AFTER_SECONDS = 30`. Action: distinguish outer hook 30s kill grace from `ci.py:bounded()`'s inner `BOUNDED_KILL_AFTER_SECONDS = 30`.

## Verification

**Commands:**
- `PYTHONPATH=tools/live-topology python3 -m unittest -v test_live_plans test_lane test_ci` -- expected: 0 failures, 0 errors across all existing and new tests.
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` -- expected: exits 0 with `preflight-only` covering all 8 active plans and `projects.describe` independent proof.
- `git diff --stat -- src/ tools/live-topology/plans-current/ tools/conformance-vectors/v1/current/` -- expected: empty output.
