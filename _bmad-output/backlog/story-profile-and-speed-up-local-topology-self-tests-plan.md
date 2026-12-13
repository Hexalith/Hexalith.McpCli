---
title: 'Profile and Speed Up Local Live-Topology Self-Tests'
type: refactor
ticket: '4'
created: '2026-12-12'
status: built
baseline_revision: '9b6b37d4ad6518dcf862d3d0ae5354c7417d315a'
route: full
route_source: auto
risk: low
review: quick
review_source: pinned
lenses_ran:
  - quick
review_loop_iteration: 0
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md
  - tools/live-topology/README.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** REQ-01, REQ-02, REQ-03, REQ-04, REQ-05, REQ-06, REQ-07, REQ-08

**Problem:** Default local discovery (`python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, 424 tests) takes ~25–29 minutes serially because `test_ci.py` spawns ~50k–55k CPython stub subprocesses across ~498 hook runs, `live_plans.py` and its tests repeat unbatched `dotnet` startups, and one cancellation test sleeps an unscaled 17s.

**Approach:** Record the 11-module baseline profile, dispatch unmodified fixture stubs in-process and cache base fixtures in `test_ci.py` while keeping real shell/venv/PATH/SIGTERM coverage, batch/parallelize read-only `dotnet` host calls in `live_plans.py` and its tests, keep the 8 opt-in MSBuild checks intact, run negative guard-removal checks, and update the guide and deferred-work ledger.

## Boundaries & Constraints

**Always:**
- Preserve all live-topology safety contracts (isolation, teardown, redaction, symlink/FIFO guards, provenance/drift refusal, receipt sealing, Operation Shape/kind gating) without weakening assertions.
- Pass >= 424 default tests with 0 skips within 180s wall clock, and pass all 8 opt-in MSBuild checks separately with 0 skips.
- Keep live-topology self-tests outside `scripts/product_ci.py` Linux conformance.

**Never:**
- Edit `src/`, approved conformance vectors, live companion plans, or `Hexalith.CiCd`-owned files.
- Mock out real `ci.py` / `live_plans.py` safety guards or reach into Backlog 5 (`story-reconcile-split-live-ci-contracts-and-retire-monolithic-action.md`) or Backlog 6 (`spike-requalify-concurrent-native-live-vectors.md`).

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| REQ-01 | Baseline capture | Unmodified `test_*.py` (424 tests) | Per-module and slowest-test timings recorded | 0 failures/skips |
| REQ-02 | Optimized default run | `unittest discover -v -s tools/live-topology -p 'test_*.py'` | Exit 0 in <= 180s wall clock | >180s or nonzero fails |
| REQ-03 | Test count & skips | Default `test_*.py` discovery | >= 424 tests pass, 0 skipped | Any skip/drop fails |
| REQ-04 | Opt-in MSBuild suite | `unittest -v tools/live-topology/msbuild_evaluation_tests.py` | All 8 checks pass, 0 skipped | Stays outside `test_*.py` |
| REQ-05 | Guard-removal check | Disable a guard in `ci.py` and `live_plans.py` temporarily | Guarding tests fail loudly; revert cleanly | Passing fails verification |
| REQ-06 | Product CI exclusion | `unittest discover -v -s scripts/tests -p 'test_*.py'` | Linux conformance omits live-topology self-tests | Any regression fails |
| REQ-07 | Guide update | `tools/live-topology/README.md` | Exact default/opt-in commands + measured speedup | Matches measured run |
| REQ-08 | Ledger closure | `_bmad-output/initiative-mcpcli/deferred-work.md:1947` | Story 5.26 local-speed entry `status: done` + timings | Sibling entries untouched |

</frozen-after-approval>

## Code Map

- `tools/live-topology/test_ci.py` -- `_CiHooksBase` (`L390-678`), `TOOL` (`L47-377`), `CiHooksTests` (188 tests), `IndependentCaseTests` (9 tests). Keep real `bash`/subprocess on shell/PATH/venv/SIGTERM tests (`L734`, `L2555`, `L3189`, `L3217`, `L3319`, `L3517`, `L3601`, `L3665`, `L3758`); scale unscaled 17s wait (`L3665-3756`) and tighten `L3758-3877`.
- `tools/live-topology/fixtures/ci_runners.py` -- Stub `run-vectors.py`/`run-isolated.py` (`L1-228`); run in-process when unmodified and not `cancel-vectors`.
- `tools/live-topology/live_plans.py` -- `load_plan` (`L117-190`), `validate_call` (`L193-214`), `shared_runtime_assemblies` (`L239-250`), `preflight` (`L445-585`).
- `tools/live-topology/test_live_plans.py` -- `PlanTests` (`L355-365`, 25 serial `validate_call`), `LiveKindCoverageTests` (`L395-449`, uncached `inventory_reports`/`expected_reports`).
- `tools/live-topology/test_live_runner.py` -- `ExecutionTests` (`L658-687`, 23 serial `validate_call`).
- `tools/live-topology/test_lane.py` -- `LaneTests` (`L1034-1052`, 8 serial `dotnet -list tests`).
- `tools/live-topology/test_native_sources.py` -- `NativeSourceTests` (`L13-36`, rebuilds 3 git repos 5×).
- `tools/live-topology/msbuild_evaluation_tests.py` -- 8 opt-in MSBuild checks inheriting `_CiHooksBase`.
- `tools/live-topology/README.md` (`L62-75`) & `_bmad-output/initiative-mcpcli/deferred-work.md` (`L1947-1949`).

## Tasks & Acceptance

**Execution:**
- [x] `tools/live-topology/test_ci.py` -- Cache base fixture template in `_CiHooksBase.setUpClass` (copy + patch paths in `setUp`), run `ci.main()` + unmodified-stub dispatcher in-process for `invoke()`/`invoke_ci()` with transparent fallback to real `subprocess` for modified/missing/non-stub tools or `cancel-vectors`, keep real `bash` on dedicated shell/PATH/venv/SIGTERM tests, and proportionally scale waits at `L3665-3756` and `L3758-3877` -- cuts `test_ci.py` from ~25m to ~15–25s.
- [x] `tools/live-topology/live_plans.py` -- Cache `PlanValidator` and `shared_runtime_assemblies`, reuse `head._manifest_catalog()` (`L481`), add batched `validate_calls()` (falling back to `validate_call` when monkeypatched), and parallelize `--inventory` and `operations --strict` in `ThreadPoolExecutor` -- removes redundant CLR startups.
- [x] `tools/live-topology/test_live_plans.py` -- Cache `inventory_reports()` and `expected_reports()` in `LiveKindCoverageTests.setUpClass` and batch `test_changed_companion_observations_pass_actual_core_validation` (`L355-365`) -- cuts `test_live_plans.py` from 107.6s to ~15–25s.
- [x] `tools/live-topology/test_live_runner.py` -- Batch Core validation of collected resolved calls in `L658-687` while keeping per-call refusal check at `L689-706` -- cuts `test_live_runner.py` from 18.6s to ~7–9s.
- [x] `tools/live-topology/test_lane.py` & `tools/live-topology/test_native_sources.py` -- Parallelize 8 `dotnet -list tests` calls (`test_lane.py:1034-1052`) and share 3 clean git repos via `NativeSourceTests.setUpClass` -- trims remaining avoidable serial work.
- [x] `tools/live-topology/msbuild_evaluation_tests.py` -- Keep `_CiHooksBase` template compatibility and parallelize independent `dotnet msbuild` loops so all 8 opt-in checks pass cleanly with 0 skips.
- [x] `tools/live-topology/README.md` & `_bmad-output/initiative-mcpcli/deferred-work.md` -- Record default/opt-in commands and measured runtime improvement; mark `deferred-work.md:1947` `status: done` with measured evidence.

**Acceptance Criteria:**
- REQ-01..REQ-08: WHEN all verification commands and the REQ-05 guard-removal spot check run, the default suite passes >= 424 tests (0 skips) in <= 180s, opt-in MSBuild passes 8/8 (0 skips), `scripts/tests` confirms product CI exclusion, guard removal fails loudly, and `README.md` plus `deferred-work.md:1947` reflect measured timings.

## Implementation Notes

- First implementation pass hit 203.97s on an uncontended full run because in-process `test_ci.py` still leaked `/sbin/ldconfig -p` (from `ctypes.util.find_library`), `timeout ... shared-venv/bin/python --version`, and `fixtures/ci_runners.py:69`'s nested `python3 -c` probe, and `scripts/evidence_redaction.py:_text` ran full regex/JSON scans on plain strings.
- Follow-up optimization added cached `ctypes.util.find_library` inside `_install_stub_dispatcher()` (overridden cleanly by tests patching `module.ctypes.util.find_library`), in-process matching for unmodified `shared-venv` `--version` and nested probe calls (keeping `run-ci.sh` on `real_subprocess=True` in `test_nested_python_uses_prepared_venv_and_its_installed_modules`), monkeypatch guard on `_installed_runtime_assemblies()` in `tools/live-topology/live_plans.py`, and literal-precondition fast paths plus `is_credential_variable` caching in `scripts/evidence_redaction.py`.
- Final verified timings (after Pass 3 Quick review patches): default discovery **104.11s** (1m 44.29s real, 431 tests, 0 skips — ~76s under the 180s ceiling); opt-in MSBuild **20.13s** (8 tests, 0 skips); `run-vectors.py --preflight-only` exit 0; `scripts/tests` **47.34s** (208 tests, 8 expected Windows-only skips on Linux); REQ-05 guard-removal checks on `ci.py` and `live_plans.py` failed loudly (exit 1) and passed (exit 0) upon clean restore.

## Plan Change Log

## Review Triage Log

### Pass 1 (`quick`, 2026-12-12) — Verdicts: 1 high, 2 medium, 0 low, 0 false, 0 maybe-false

| # | Location | Verdict | Route | Evidence & Action |
|---|---|---|---|---|
| 1 | `scripts/evidence_redaction.py:309-340` | `high` | `patch` | Confirmed real: gating the JSON field/argv redaction loop on `'key' in text.lower()` skips `\uXXXX`-escaped private keys (e.g. `{"Private\u004bey":"synthetic-secret"}`) before `json.loads(match[0])` decodes them, leaking the value. Fix: gate on `'key' in lower or '\\u' in text` and add regression tests for Unicode-escaped keys/argv in `scripts/tests/test_evidence_redaction.py`. |
| 2 | `tools/live-topology/test_ci.py:92, 775-787` | `medium` | `patch` | Confirmed real: `TOOL` compares resolved `pathlib.Path(executable).resolve().parent` against unresolved `root / 'stub-bin'`; under a symlinked `TMPDIR`, in-process `timeout ... <tool>` execution falls into `os.execvp` inside the unittest runner process. Fix: resolve `(root / 'stub-bin').resolve()` in `TOOL` line 92 (and verify `FIXTURE_ROOT` resolves cleanly) plus add a symlinked-`FIXTURE_ROOT` unit test. |
| 3 | `tools/live-topology/live_plans.py:228-265`, `tools/live-topology/test_live_plans.py:268-314, 369-385` | `medium` | `patch` | Confirmed real: `validate_calls()` duplicates `validate_call()`'s malformed/non-dict/exit/length/redaction guards and has no tests covering malformed JSON, non-dict JSON, truncated `requests` (`len != len(calls)`), or diagnostic secret redaction on multi-call batches. Fix: extract shared `_run_validate_calls(head, calls)` helper used by both `validate_call` and `validate_calls`, and add multi-call guard & redaction tests in `tools/live-topology/test_live_plans.py`. |

### Pass 2 (`quick`, 2026-12-12) — Verdicts: 0 high, 2 medium, 2 low, 1 false, 0 maybe-false

| # | Location | Verdict | Route | Evidence & Action |
|---|---|---|---|---|
| 1 | `.github/hexalith-ci.json:5`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `references/Hexalith.Builds` | `false` | `reject` | Disproved via `git log 9b6b37d4..HEAD`: those four paths came exclusively from `github-actions[bot]`'s upstream `Hexalith.CiCd` delivery commit `972b9af01ec13fd9b86211e092baa3311c9daf65` on `main` after the plan's `baseline_revision`; `git diff --stat 972b9af0..HEAD` confirms this story touched zero `Hexalith.CiCd`-owned files. |
| 2 | `tools/live-topology/test_ci.py:868-878, 899-903, 912-915` | `low` | `patch` | Confirmed real: `_match_in_process_stub` matched `'timeout-python-version'` and `'timeout-python'` without checking `'FIXTURE_ROOT' in env_map`, so `_exec_stub_in_process` raised an unhandled `KeyError` outside `try/except` when `FIXTURE_ROOT` was absent. Fix: require `'FIXTURE_ROOT' in env_map` in `_match_in_process_stub` so missing `FIXTURE_ROOT` falls back cleanly to real `subprocess`, with regression test coverage. |
| 3 | `tools/live-topology/test_ci.py:431-452` | `low` | `patch` | Confirmed real: `_swap_environ` only saved keys removed or differing from `target` on entry, leaking any newly added key or mutation to an unchanged-on-entry key into the unittest process `os.environ`. Fix: snapshot `original = dict(os.environ)` and restore all added/removed/changed keys in `finally`, with regression test coverage. |
| 4 | `tools/live-topology/test_ci.py:996-1046` | `medium` | `patch` | Confirmed real: `dispatch_run` dropped uncaptured `stdout`/`stderr` when `None`, and `dispatch_check_output` dropped `stderr` instead of forwarding to `sys.stderr` or a supplied file handle (diverging from `dispatch_popen` and real `subprocess`). Fix: share `_forward_stream()` across `dispatch_popen`, `dispatch_run`, and `dispatch_check_output`, with regression test coverage. |
| 5 | `tools/live-topology/test_ci.py:901-902, 913-914` | `medium` | `patch` | Confirmed real: `_exec_stub_in_process` logged unresolved `str(work_dir)` into `calls.jsonl` for `'timeout-python-version'` and `'timeout-python'` instead of `TOOL`'s resolved `os.getcwd()`. Fix: log `str(work_dir.resolve())` (and `str(self.root.resolve())` in `_run_ci_in_process`), with symlinked-`cwd` regression test coverage. |

### Pass 3 (`quick`, 2026-12-13) — Verdicts: 0 high, 4 medium, 0 low, 0 false, 0 maybe-false

| # | Location | Verdict | Route | Evidence & Action |
|---|---|---|---|---|
| 1 | `tools/live-topology/test_ci.py:865-892, 1072-1083` | `medium` | `patch` | Confirmed real: `timeout-python`, direct `python` fixture dispatch, and `_can_invoke_ci_in_process` checked only `shutil.which(...) is not None` instead of `Path(...).resolve() == _SYS_EXECUTABLE_RESOLVED`, bypassing custom/failing Python wrappers; `_can_invoke_ci_in_process` also skipped checking `'FIXTURE_ROOT' in self.env` and `(Path(self.env['FIXTURE_ROOT']) / 'stub-bin').resolve() == self._bin_resolved`. Fix: enforce `_SYS_EXECUTABLE_RESOLVED` on all three paths and check `FIXTURE_ROOT` in `_can_invoke_ci_in_process`, with regression tests. |
| 2 | `tools/live-topology/test_ci.py:880-887, 902-905` | `medium` | `patch` | Confirmed real: `nested-venv-probe` shortcut checked only `site_marker.is_file()` and returned hardcoded `'prepared-venv-only'` without checking `(venv_prefix / 'pyvenv.cfg').is_file()` or `site_marker.read_bytes()`. Fix: verify both `pyvenv.cfg` existence and exact `ci_prepared_only.py` bytes before short-circuiting, falling back to real `subprocess` otherwise, with regression tests. |
| 3 | `tools/live-topology/test_ci.py:963-982, 1005-1055` | `medium` | `patch` | Confirmed real: `dispatch_run` and `dispatch_check_output` omitted `kwargs.get('stdin') not in (None, subprocess.DEVNULL)` fallback, and `_forward_stream` crashed with `AttributeError` on integer file descriptor `stdout`/`stderr` targets. Fix: add `stdin` fallback to `dispatch_run`/`dispatch_check_output` and fall back to real `subprocess` for integer fd stream targets outside `(PIPE, DEVNULL, STDOUT)`, with regression tests. |
| 4 | `tools/live-topology/live_plans.py:504-518` | `medium` | `patch` | Confirmed real: `_enrolled_packages` cache key omitted tracked root `Directory.Packages.props` and `src/Hexalith.McpCli/Build/ModuleAssemblyManifest.targets` (explicitly imported by `Hexalith.McpCli.csproj:33`). Fix: include both files in `inputs` and add cache-invalidation regression tests in `tools/live-topology/test_live_plans.py`. |

## Design Notes

### Baseline Profile (REQ-01, 2026-12-12 on `9b6b37d4`)

424/424 default tests passed (0 skips). Non-`test_ci.py` modules ran serially (136.42s); `test_ci.py` ran across 8 shards (368.51s wall, 2111.43s cumulative) calibrated against 15 serial anchors (1.33×–1.86× contention → ~23–27m serial, matching the recorded 29m 04.88s full run):

| Module | Tests | Baseline | Slowest Tests |
|---|---:|---:|---|
| `test_ci` | 197 | ~23–27m serial (2111.4s 8-shard) | `test_finally_isolates_diagnostics_and_redaction_and_preserves_errors_across_all_run_modes` (115.8s sharded), `test_vector_nonacceptance_and_nonzero_exits_still_run_smoke` (71.3s), `test_after_vector_source_and_selection_drift_refuse_before_independent_smoke` (31.01s serial), `test_archive_extracted_deployed_and_configuration_mutations_refuse_before_runners` (30.73s serial), `test_cancellation_waits_for_real_vector_runner_detached_child_cleanup` (17s unscaled wait) |
| `test_live_plans` | 55 | 107.59s | `test_parallel_preflight_propagates_worker_validation_error` (12.03s), `test_actual_preflight_delegates_artifact_inventory_and_core_rejections` (10.75s), `test_changed_companion_observations_pass_actual_core_validation` (10.33s) |
| `test_live_runner` | 35 | 18.59s | `test_dynamic_cursor_and_audit_windows_reach_cli_and_actual_core_validation` (10.91s), `test_resolved_core_refusal_prevents_that_phase_from_reaching_cli` (5.90s) |
| `test_runtime` | 26 | 5.91s | `test_optimized_wrapper_preserves_safety_guards` (2.13s) — keep untouched |
| `test_lane` | 55 | 3.55s | `test_child_selector_lists_exactly_its_operation_case_from_built_tests` (1.10s) |
| `test_native_sources` | 5 | 0.55s | 3× real `git init`/`commit` per test |
| Remaining 5 modules | 51 | 0.23s | Sub-second (`test_native_audit`, `test_native_cohort`, `test_capture_heads`, `test_current_cohort`, `test_current_runtime_profile`) |

### In-Process Stub Dispatch Contract (`test_ci.py`)

In-process `invoke()` / `invoke_ci()` runs `ci.main()` directly and intercepts `subprocess.{run,check_output,Popen}` **only** when the resolved executable is an unmodified executable fixture stub (`stub-bin/*` byte-equal to `TOOL`, or `tools/live-topology/{bootstrap-runtime,capture_heads,run-vectors,run-isolated}.py` byte-equal to fixture text) and `FIXTURE_MODE != 'cancel-vectors'`. Missing tools, modified stubs, non-executable files, and external binaries (`openssl`, FIFOs) fall through to real `subprocess`. Dedicated shell/PATH/venv/SIGTERM tests still invoke real `bash`/`subprocess`.

## Verification

**Commands:**
- `time python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` -- exit 0, >= 424 tests, 0 skips, <= 180s
- `python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py` -- exit 0, 8 tests, 0 skips
- `python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'` -- exit 0, Linux conformance excludes live-topology self-tests
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` -- exit 0

**Manual checks (if no CLI):**
- REQ-05: Temporarily disable a guard in `tools/live-topology/ci.py` and in `tools/live-topology/live_plans.py`, confirm affected tests fail, then revert cleanly.
- Inspect `tools/live-topology/README.md` and `_bmad-output/initiative-mcpcli/deferred-work.md:1947` against REQ-07/REQ-08.
