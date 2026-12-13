---
title: 'Reconcile Split Live CI Contracts and Retire Inactive Monolithic Action'
type: chore
ticket: '5'
created: '2026-12-13'
status: built
baseline_revision: 'd80ed97bb1724738df89d7653b288119d921c1d6'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md
  - tools/live-topology/README.md
  - tools/proprietary-surfaces/v1/README.md
  - README.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** REQ-01, REQ-02, REQ-03, REQ-04, REQ-05, REQ-06

**Problem:** The delivered six-job split CI workflow passed cleanly on hosted Linux (`d9fea1af` run `47671777075`, `4470b49f` run `47787129247`), leaving inactive `.github/actions/after-unit-tests/`, unused `--live-preparation` in `scripts/product_ci.py`, inconsistent two-vs-three independent-case and pending-retirement wording in docs, and seven open `deferred-work.md` rows whose fixes or reconciliations are complete.

**Approach:** Remove `.github/actions/after-unit-tests/`, drop `sealed_live_source` and `--live-preparation` from `scripts/product_ci.py` while keeping clean-`HEAD` SHA verification and benchmark gating intact, update product-CI and live-topology tests for the split contract and all three independent cases, align `README.md` and both tooling guides, and close the seven targeted `deferred-work.md` entries with commit/PR evidence.

## Boundaries & Constraints

**Always:**
- Preserve clean-`HEAD` SHA entry/exit checks (`source_sha(cwd=ROOT)`, `require_source`), `run_catalog_benchmark`, and all five `linux_conformance` steps in `scripts/product_ci.py`.
- Preserve all three independent live cases (`boundary`, `projects-qualification`, `smoke`) and their exports in `tools/live-topology/ci.py`, each with an isolated runtime.
- Keep `canonical_digest` and `read_json_with_digest` in `scripts/product_packages.py` for remaining callers (`ci.py`, `verify-central-release.py`, `test_product_ci.py`).
- Guard every changed contract with tests asserting exit code, stdout, and stderr.

**Never:**
- Edit `src/`, approved conformance vectors, approved live plans (`tools/live-topology/plans-current/`), active actions (`.github/actions/{linux-packages,linux-conformance,linux-live,windows-product,macos-product}/`), or `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/Hexalith.Builds`).
- Touch Backlog Spike 6 (`spike-requalify-concurrent-native-live-vectors.md`, `deferred-work.md:2171`) or close `deferred-work.md:2201` (hosted macOS fixture check).

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| REQ-01 | Monolithic action removed | Repo tree & grep | `.github/actions/after-unit-tests/` absent; no active caller/guide uses it | Remaining active reference fails check |
| REQ-02 | Clean-`HEAD` conformance | `product_ci.py linux-conformance` | Captures `source_sha`, checks clean entry, runs benchmark + 5 steps, checks exit SHA/tree, exits 0 | Dirty entry refuses before benchmark/steps; mid-run drift fails on exit |
| REQ-03 | Retired flag rejected | `product_ci.py <phase> --live-preparation <path>` (all 6 phases) | Exits 2, stderr includes `unrecognized arguments: --live-preparation`, empty stdout, 0 commands executed | Standard `argparse` error |
| REQ-04 | Split live 3-case lane | `ci.py run-boundary` -> `ci.py run-remaining` | `fullLiveAccepted: true`; vectors + `boundary`, `projects-qualification`, `smoke` pass with distinct runtimes | Missing/skipped case or drift fails closed |
| REQ-05 | Guide alignment | `README.md`, `tools/live-topology/README.md`, `tools/proprietary-surfaces/v1/README.md` | Consistent 6-job split, retired `after-unit-tests` / `--live-preparation`, 8-plan + 3-independent-case contract | Contradictory 2-case or pending wording fails review |
| REQ-06 | Ledger closure | `_bmad-output/initiative-mcpcli/deferred-work.md` | Seven rows (`L1013`, `L2175`, `L2179`, `L2183`, `L2187`, `L2191`, `L2195`) marked `status: done` with commit/PR evidence | `L2171` and `L2201` stay open |

</frozen-after-approval>

## Code Map

- `.github/actions/after-unit-tests/action.yml` -- Sole file (L1-49); delete directory. Zero active `.github/actions/*` or workflow callers.
- `scripts/product_ci.py` -- Drop unused imports `canonical_digest`/`read_json_with_digest` (L19-20), remove `sealed_live_source` (L161-189), simplify `linux_conformance()` (L243-262) to unconditional clean-`HEAD`, remove `--live-preparation` arg/guard (L365-368) and call arg (L388). Keep `require_source`, `run_catalog_benchmark`, and 5 `execute` steps.
- `scripts/tests/test_product_ci.py` -- Replace L692-864 (`--live-preparation` tests) with all-6-phase parser-rejection tests and expanded clean-`HEAD` drift tests (dirty entry blocks benchmark+execute, mid-run `source_sha` drift fails on exit, clean run exits 0 with empty stderr). Keep L866-985.
- `tools/live-topology/ci.py` -- Reconcile two stale 2-case strings at L918 (`smoke/boundary`) and L2052 (`remaining live vectors and smoke`); zero tests assert old wording.
- `tools/live-topology/test_ci.py` -- Remove unused `import product_ci` (L32) and obsolete `--live-preparation` block (L4752-4762) inside `test_split_run_boundary_and_run_remaining_completes_full_live_acceptance` (L4724-4789). Keep L5192 drift case (no `product_ci` call).
- `README.md` -- `## Live topology and semantic vectors`: update L745, L749 (3 independent cases), L755 (remove stale `v6.15.3` pin), L769 (mark step 3 completed).
- `tools/live-topology/README.md` -- Fix 2-case wording (L81-82, L103-104, L146, L224-225, L581) and retire monolithic `after-unit-tests`/`--live-preparation` prose (L486-502, L512-543).
- `tools/proprietary-surfaces/v1/README.md` -- `## Versioned changes`: mark L578 historical past-tense and update L602 to retired.
- `_bmad-output/initiative-mcpcli/deferred-work.md` -- Close `L1013` and `L2175`/`L2179`/`L2183`/`L2187`/`L2191`/`L2195` (Story 4 shifted Story 5.27 rows +2 lines); keep `L2171` (Spike 6) and `L2201` open.

## Tasks & Acceptance

**Execution:**
- [x] `.github/actions/after-unit-tests/action.yml` -- Delete file and directory -- Retires inactive monolithic action (REQ-01).
- [x] `scripts/product_ci.py` -- Remove unused imports, `sealed_live_source`, `live_preparation` parameter/branches, and `--live-preparation` CLI flag; preserve clean-`HEAD` checks, benchmark, and 5 steps -- Implements REQ-02 and REQ-03.
- [x] `scripts/tests/test_product_ci.py` -- Replace `--live-preparation` tests with all-phase parser-error tests (exit 2, exact stderr, empty stdout, zero side effects) and clean-`HEAD` entry-dirty/mid-run-drift/clean-run tests -- Guards REQ-02 and REQ-03.
- [x] `tools/live-topology/ci.py` & `tools/live-topology/test_ci.py` -- Update 2-case wording at `ci.py:918,2052`; remove `import product_ci` and L4752-4762 `--live-preparation` call in `test_ci.py` while retaining split `run-boundary`->`run-remaining` and 3-case checks -- Guards REQ-04.
- [x] `README.md`, `tools/live-topology/README.md`, `tools/proprietary-surfaces/v1/README.md` -- Align all three on the active 6-job split, retired monolithic action/`--live-preparation`, and 8-plan + 3-independent-case lane -- Implements REQ-05.
- [x] `_bmad-output/initiative-mcpcli/deferred-work.md` -- Mark `L1013` (`9b30527f`/`4d467f39`/PR #11 `f37b3054`), `L2175`/`L2187`/`L2191` (PR #14 `9d82fbfb`), `L2195` (`d9fea1af` + Backlog 5), and `L2179`/`L2183` (Backlog 5 + hosted runs `47671777075`/`47787129247`) `status: done` -- Implements REQ-06.

**Acceptance Criteria:**
- REQ-01: WHEN inspecting the repo outside `_bmad-output/` and `references/`, `.github/actions/after-unit-tests/` shall be absent and no active script, action, or guide shall instruct using it or `--live-preparation`.
- REQ-02 & REQ-03: WHEN `scripts/tests` runs, `linux-conformance` shall verify clean-`HEAD` SHA on entry/exit without a preparation receipt, and `--live-preparation` shall exit 2 on all 6 phases.
- REQ-04: WHEN `tools/live-topology` tests and `--preflight-only` run, all 3 independent cases and 8 companion plans plus `projects.describe` proof shall pass with 0 skips.
- REQ-05 & REQ-06: WHEN inspecting all three docs and `deferred-work.md`, docs shall match the active split + 3-case contract and exactly the 7 targeted rows shall record `status: done` while `L2171` and `L2201` stay open.

## Implementation Notes

- Retired `.github/actions/after-unit-tests/action.yml` and removed `sealed_live_source` and `--live-preparation` from `scripts/product_ci.py` while keeping clean-`HEAD` checks, `run_catalog_benchmark`, and all five conformance steps intact.
- Updated `scripts/tests/test_product_ci.py`, `tools/live-topology/ci.py`, and `tools/live-topology/test_ci.py` (including full exit-code, stdout, and stderr assertions after `quick` review triage).
- Aligned `README.md`, `tools/live-topology/README.md`, and `tools/proprietary-surfaces/v1/README.md` on the active 6-job split, retired monolithic action/`--live-preparation`, and 8-plan + 3-independent-case contract, and marked the 7 targeted rows in `deferred-work.md` `status: done 2026-12-13` (keeping `L2171`/now `L2173` and `L2201`/now `L2215` open).
- Verified with `scripts/tests` (207 tests, 0 failures, 8 Windows-only skips), `tools/live-topology` (431 tests, 0 failures, 0 skips), `--preflight-only` (exit 0), `test ! -e .github/actions/after-unit-tests` (exit 0), empty forbidden-path diff, and repo grep. Pre-existing dirty `references/Hexalith.Builds` submodule checkout was left untouched.

## Plan Change Log

## Review Triage Log

| Finding | Verdict | Route | Evidence |
|---|---|---|---|
| `references/Hexalith.Builds` modified (`fd265f67..16662436`) in diff; plan verification command omits it | `false` | reject | Pre-existing dirty submodule checkout observed in `git status` before implementation began; untouched by this change and preserved per `AGENTS.md` and the plan's Never boundary. Plan-only omission names no code defect. |
| `tools/live-topology/test_ci.py:1438-1450,4726-4728,4754-4756` missing `stdout` assertions on changed contract tests | `medium` | `patch` | Verified against `test_ci.py`: discovery refusal test asserts returncode/stderr without stdout, and split `run-boundary`/`run-remaining` test asserts returncode/stderr without stdout, violating the plan's Always constraint and `AGENTS.md` channel-assertion rule. |
| `tools/live-topology/README.md:230-232,366-367,405-406,591-594` contradict active 6-job split and 3-independent-case contract | `medium` | `patch` | Verified against `.github/hexalith-ci.json`, `.github/actions/linux-live/action.yml`, and `tools/live-topology/ci.py:1804,1835,2176,2228`: those paragraphs still cite retired `aspire-continue-on-error: false`, `aspire-hook-evidence`, and 2-case (`smoke`-only) provenance/XML wording, violating REQ-05. |

## Design Notes

- **Ledger line shift:** Story 4 appended resolution lines at `L1947`, shifting Story 5.27 rows from `L2173..2193` to `L2175..2195`; `L2171` belongs to Backlog Spike 6 and must stay open.
- **Keep shared helpers:** Leave `canonical_digest`/`read_json_with_digest` in `scripts/product_packages.py` and keep `test_ci.py:5192` (`post-conformance-drift`) intact.

## Verification

**Commands:**
- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` -- exit 0, 0 failures
- `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` -- exit 0, >= 431 tests, 0 skips
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` -- exit 0
- `test ! -e .github/actions/after-unit-tests` -- exit 0
- `git diff --stat -- src/ .github/workflows/ .github/hexalith-ci.json .github/dependabot.yml .github/actions/linux-packages/ .github/actions/linux-conformance/ .github/actions/linux-live/ .github/actions/windows-product/ .github/actions/macos-product/ tools/live-topology/plans-current/ tools/conformance-vectors/v1/current/` -- empty output

**Manual checks (if no CLI):**
- Grep outside `_bmad-output/` and `references/` for `after-unit-tests` and `live[-_]preparation`.
- Verify all three docs and the 7 closed + 2 open rows in `_bmad-output/initiative-mcpcli/deferred-work.md`.
