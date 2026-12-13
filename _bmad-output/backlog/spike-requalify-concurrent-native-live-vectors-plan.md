---
title: 'Can Qualified Live CI Safely Run Two Concurrent Native Vector Workers?'
type: chore
ticket: '6'
created: '2026-12-13'
status: built
baseline_revision: '76a56a041bdd7f64086058470e18176cc12597b2'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran:
  - quick
review_loop_iteration: 0
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - tools/live-topology/README.md
  - _bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Qualified live CI hardcodes `--max-workers 1` (`tools/live-topology/ci.py:1845`, ~30.6m hosted 8-vector sweep / ~50m total `custom-linux-live` job on 4-vCPU `ubuntu-latest`) to protect five-host Aspire/Dapr startup headroom, while direct `run-vectors.py` defaults to two workers. Before Epic 6 Story 6.1 enrolls Folders live vectors, we need 4-vCPU evidence to decide whether qualified CI can safely move to `--max-workers 2` or must formally keep `--max-workers 1`.

**Approach:** Prepare one sealed native topology matching `native-runtime-current.json` and `runtime-profile-current.json` in a disposable `/tmp` clone with private Aspire 17.0.1 `$HOME`, run the eight active companion plans under 4-vCPU pinning (`taskset -c 0-3`) once serially and twice with `--max-workers 2`, compare latency, startup headroom, contention, and teardown against the 4-hour box and exit bar (zero timeouts, >= 25% five-host startup headroom), obtain maintainer sign-off before changing `ci.py`, and record the decision in this plan, `tools/live-topology/README.md`, and `_bmad-output/initiative-mcpcli/deferred-work.md`.

## Boundaries & Constraints

**Always:**
- Enforce the exit bar before recommending two workers: zero timeouts/failures/skips, clean namespace/temp-dir/daemon teardown, and >= 25% five-host startup headroom (`<= 270.0s` against `IsolatedTopologyLifecycle`'s 360s timeout, with no 120s readiness/aliveness or 30s sidecar `/v1.0/healthz` breaches) across repeated `--max-workers 2` sweeps.
- Match hosted `ubuntu-latest` CPU limits via `taskset -c 0-3` (4 CPUs) and calibrate against hosted green run `48130775945` (`055c6a7c`, 4-vCPU serial: 30.59m sweep, 180.6–190.8s startup, 47.0% min margin).
- Leave the working tree's `references/` submodules and host `~/.aspire` untouched using a disposable `/tmp` clone, private `$HOME`, and short `RUNNER_TEMP`.
- Pause for maintainer go/no-go sign-off (`hitl: true`) before editing `tools/live-topology/ci.py`.
- Keep redacted, non-committed run receipts and `live-lane.json` summaries in the conversation scratch directory.

**Never:**
- Edit `src/`, approved vectors, `tools/live-topology/plans-current/`, `Hexalith.CiCd`-owned files, or `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors.md`.
- Change `--max-workers 1` in `tools/live-topology/ci.py` prior to sign-off, reach into Epic 6 Story 6.1, or exceed the 4-hour time box.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| AC-1 | Serial vs. 2-worker comparison | Hosted `48130775945` + local 4-vCPU (`taskset -c 0-3`) 1× serial and 2× `--max-workers 2` sweeps over all 8 plans | Comparison table recorded in this plan (wall-clock, per-vector startup/headroom, peak CPU/RAM/load, teardown) | Any timeout or startup > 270.0s fails exit bar (no-go) |
| AC-2 | Isolated 2-worker prototype | All 8 plans via `run-vectors.py --max-workers 2` using sealed `preparation.json` context | Distinct `run_dir/tmp`, 4 private namespaces, `fullLiveAccepted: true`, 0 `cleanupErrors`, 4 daemons stopped; redacted receipts in scratch | Fail-fast or teardown error fails trial and is recorded verbatim |
| AC-3 | Policy & ledger update | Post-sign-off decision | Update `tools/live-topology/README.md` (`L96-105`) and `deferred-work.md:2173` (plus `ci.py`/`test_ci.py` only if approved) | Unrelated ledger rows stay untouched |
| AC-4 | Maintainer sign-off | Measured comparison + recommendation at HITL gate | Dated `Decision:` line recorded in this plan before any `ci.py` change | Keep `--max-workers 1` if rejected or no-go |

</frozen-after-approval>

## Code Map

- `tools/live-topology/ci.py` -- Hardcodes `--max-workers 1` (`L1844-1847`); `load_prepared_context()` (`L1730-1783`) returns verified `python` + native env; `prepare()` (`L940-1395`) requires Aspire `17.0.1` + `HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE`, Dapr CLI `1.19.1` / `daprd` `1.19.3` (matched on host), .NET `11.0.0`, and `native-runtime-current.json` commits. Do not edit before AC-4.
- `tools/live-topology/run-vectors.py` -- `default_workers()` (`L116-123`: `2` on Linux with `>= 4` affine CPUs), `--max-workers` (`L385`), `ThreadPoolExecutor` (`L559-598`), `live-lane.json` (`L618-657`), fail-fast/teardown (`L158-312`). Reuse directly.
- `tools/live-topology/run-isolated.py` -- Private `run_dir/tmp` (`L117-123`), `GOMAXPROCS=2` / `DOTNET_PROCESSOR_COUNT=2` (`L126-127`), 4 namespaces (`L89-95`), `commandElapsedSeconds` (`L246`), `ownedInfrastructureStopped` / `cleanupErrors` (`L41-60`, `L261-287`). Reuse directly.
- `tests/Hexalith.McpCli.Integration.Tests/{IsolatedTopologyLifecycle,AspireTopologyFixture}.cs` -- 360s fixture startup CTS (`IsolatedTopologyLifecycle.cs:60-61`), 120s per-resource readiness/aliveness (`AspireTopologyFixture.cs:26-32`), 30s sidecar `/v1.0/healthz` (`AspireTopologyFixture.cs:77-80`), temp lock (`IsolatedTopologyLifecycle.cs:49`). Read-only.
- `tools/live-topology/plans-current/` -- Exact 8 active plans (`parties.{get-party,list-parties,update-party}`, `projects.list`, `tenants.{get-tenant-audit,get-tenant,list-tenants,update-tenant}`). Read-only.
- `tools/live-topology/README.md` (`L96-105`) & `_bmad-output/initiative-mcpcli/deferred-work.md` (`L2173-2175`) -- Updated after AC-4 sign-off.

## Tasks & Acceptance

**Execution:**
- [x] `scratch/spike6/` -- Create disposable clean clone of `76a56a04` at `native-runtime-current.json` source commits, private `$HOME` with verified Aspire `17.0.1` + `HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE` (per `references/Hexalith.Builds/Github/lib/ci_environment.py:314-340`), copied host `daprd 1.19.3`, short `RUNNER_TEMP`, and run `prepare-ci.sh` once -- builds sealed native topology without touching workspace or host `~/.aspire`.
- [x] `scratch/spike6/measure.py` -- Run `run-vectors.py` via `ci.load_prepared_context` under `taskset -c 0-3` for 1× `--max-workers 1` and 2× `--max-workers 2` sweeps while sampling CPU/load/RAM, parse `tests.xml` (`test_start - assembly_start` startup, `test/@time` body, `assembly_finish - test_finish` teardown) + `result.json` + `live-lane.json`, verify distinct `TMPDIR` and 4 namespaces per run, and save redacted summaries -- satisfies AC-1 and AC-2.
- [x] `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md` -- Record the comparison table, cited scratch receipts, and go/no-go recommendation, then pause for maintainer sign-off -- satisfies AC-1, AC-2, and AC-4 HITL gate.
- [x] `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md`, `tools/live-topology/README.md`, & `_bmad-output/initiative-mcpcli/deferred-work.md` -- After sign-off, record dated `Decision:` line, update `README.md` (`L96-105`) and `deferred-work.md:2173` (and edit `ci.py`/`test_ci.py` only if explicitly approved) -- satisfies AC-3 and AC-4.

**Acceptance Criteria:**
- AC-1: WHEN comparing `--max-workers 1` and `--max-workers 2` across all 8 plans, this plan shall record wall-clock duration, per-vector startup latency and headroom % vs. 360s, peak resource contention, and teardown reliability.
- AC-2: WHEN the two `--max-workers 2` sweeps run against the prepared native topology, every vector shall verify distinct private `TMPDIR` and 4 namespaces with redacted `live-lane.json` and timing receipts cited from scratch.
- AC-3: WHEN the maintainer signs off, `tools/live-topology/README.md` and `deferred-work.md:2173` shall record the decision and measured rationale without modifying unrelated rows.
- AC-4: WHEN presenting the recommendation, no `tools/live-topology/ci.py` edit shall occur before explicit maintainer sign-off, and the signed decision shall appear as a dated `Decision:` line in this plan.

## Implementation Notes

### Measurement Environment & Disposable `GHSA-jhxf-6qff-p2jg` Override (2026-12-13)

- **Disposable topology:** Cloned `76a56a041bdd7f64086058470e18176cc12597b2` into `/tmp/s6/r` with exact `native-runtime-current.json` source commits (`Hexalith.EventStore` `c1faa0bf`, `Hexalith.Tenants` `793d805d`, `Hexalith.Parties` `11f8a6cb`, `Hexalith.Projects` `d4c5d47a`, `Hexalith.Platform` `a3eb5d2f`) and `Hexalith.Builds` (`fd265f67`), private `$HOME=/tmp/s6/h` (verified Aspire `17.0.1` + 222-file qualified bundle, verified `daprd 1.19.3`), short `RUNNER_TEMP=/tmp/s6/t`, and venv Python with `jsonschema==4.26.0`. Host `~/.aspire` and workspace `references/` were untouched.
- **Disposable-only `GHSA-jhxf-6qff-p2jg` unblock (Option 1, maintainer-approved):** Unmodified `prepare-ci.sh` on `76a56a04` failed closed on `Hexalith.Projects.Server` restore with `NU1903` (`Microsoft.Bcl.Cryptography` `10.0.2`, `https://github.com/advisories/GHSA-jhxf-6qff-p2jg`) because `Hexalith.Projects.EventStoreExtensions.csproj` at `d4c5d47a` sets `<CentralPackageTransitivePinningEnabled>false</CentralPackageTransitivePinningEnabled>`, bypassing `Hexalith.Builds/Props/Directory.Packages.props:406` (`11.0.1`). Upstream `Hexalith.Projects` fixed this in `750f59a7bbcfdf11443ed2fe022b6f92eb75fb5c` (`2026-12-12`). Keeping `d4c5d47a` and strict `NuGetAudit=true / NuGetAuditMode=all / NuGetAuditLevel=low / -warnaserror`, a disposable-only commit (`4dfc63f0` inside `/tmp/s6/r` only; zero workspace changes) added `<PackageReference Include="Microsoft.Bcl.Cryptography" PrivateAssets="all" />` conditionally for `Hexalith.Projects.EventStoreExtensions` in `/tmp/s6/r/tools/live-topology/ci.py`'s `source-runtime-overrides.targets`. `prepare-ci.sh` then passed in `163.61s` (`preparation.json` SHA-256 `71c77c377a49…`, `nativeCatalogBundle` SHA-256 `2016a1a2dbcb…`, `sourceAdvisories: match`).
- **4-vCPU pinning & host load note:** All three sweeps ran sequentially via `ci.load_prepared_context()` under `taskset -c 0-3` (4 CPUs) against the single sealed preparation. Concurrent unrelated background workloads ran on this shared 28-CPU dev host (`hostLoad1m` mean `27.75` / peak `55.98` during `serial-w1`, mean `27.22` / peak `45.64` during `parallel-w2-run1`, and mean `17.19` / peak `41.63` during `parallel-w2-run2`). The `/proc/stat` `cpu0..cpu3` column reports **host-wide** utilization across cores 0–3 (including competing host processes on those cores), whereas sweep-tree RSS (`sweepTreeRssMiB`) and process counts measure only the `run-vectors.py` descendant tree and are unaffected by external host load.

### Serial vs. 2-Worker Sweep Comparison (AC-1 & AC-2)

| Sweep | Workers | Wall Clock | Passed / Skipped / Failed | Startup Range (Mean) vs. 360s | Min Headroom % (Bar >= 25%) | Readiness / `/v1.0/healthz` Breaches | Host-Wide `cpu0..cpu3` (`/proc/stat`) Mean / p95 / Peak | Sweep-Tree RSS Mean / p95 / Peak (Procs) | Host Load1m Mean / Peak | Isolation (`TMPDIR`, 4 NS, Overlaps / Collisions) | Teardown (`cleanupErrors`, Daemons) | Exit Bar |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Hosted `48130775945` (`055c6a7c`) | 1 | 30.59m | 8 / 0 / 0 | 180.6–190.8s | 47.0% | 0 | n/a (4-vCPU `ubuntu-latest`) | n/a (16 GiB runner) | n/a | 8/8 isolated | Clean | Calibration |
| `serial-w1` (local `taskset -c 0-3`) | 1 | 33.91m (2034.4s) | 8 / 0 / 0 (`fullLiveAccepted: true`) | 175.1–290.2s (212.0s) | 19.39% (6/8 >= 41.1%) | 0 | 75.0% / 98.7% / 100.0% | 3.22 / 5.20 / **5.44 GiB** (47) | 27.75 / 55.98 | 8/8 `TMPDIR`, 8/8 private 4 NS, 0 / 0 | 0 errs, 32/32 exit `0` | Baseline |
| `parallel-w2-run1` (local `taskset -c 0-3`) | 2 | 19.90m (1193.7s) | 8 / 0 / 0 (`fullLiveAccepted: true`) | 223.2–280.7s (248.3s) | **22.04%** (2/8 < 25%) | 0 | 88.4% / 99.9% / 100.0% | 6.48 / 10.28 / **10.67 GiB** (89) | 27.22 / 45.64 | 8/8 `TMPDIR`, 8/8 private 4 NS, 7 / 0 | 0 errs, 32/32 exit `0` | **FAIL** |
| `parallel-w2-run2` (local `taskset -c 0-3`) | 2 | 17.14m (1028.2s) | 8 / 0 / 0 (`fullLiveAccepted: true`) | 193.3–228.2s (216.0s) | 36.62% (8/8 >= 36.6%) | 0 | 81.6% / 100.0% / 100.0% | 6.43 / 10.22 / **10.54 GiB** (89) | 17.19 / 41.63 | 8/8 `TMPDIR`, 8/8 private 4 NS, 7 / 0 | 0 errs, 32/32 exit `0` | PASS |

### Per-Vector Startup Latency, Headroom, Body, and Teardown

| Operation | `serial-w1` Startup (Headroom) / Body / Teardown | `parallel-w2-run1` Startup (Headroom) / Body / Teardown | `parallel-w2-run2` Startup (Headroom) / Body / Teardown |
|---|---|---|---|
| `projects.list` | 188.89s (47.53%) / 12.04s / 9.43s | 246.76s (31.46%) / 13.21s / 16.44s | 225.45s (37.38%) / 14.29s / 8.45s |
| `parties.get-party` | 175.10s (51.36%) / 15.53s / 8.43s | 240.76s (33.12%) / 17.77s / 10.46s | 220.21s (38.83%) / 18.00s / 11.44s |
| `parties.list-parties` | 260.33s (27.69%) / 26.42s / 11.60s | **277.15s (23.02%)** / 38.75s / 11.49s | 220.79s (38.67%) / 25.72s / 11.43s |
| `parties.update-party` | 188.70s (47.58%) / 19.06s / 11.40s | **280.66s (22.04%)** / 30.57s / 11.57s | 217.21s (39.66%) / 22.26s / 11.41s |
| `tenants.get-tenant-audit` | 201.72s (43.97%) / 48.45s / 11.47s | 245.98s (31.67%) / 55.49s / 11.46s | 193.32s (46.30%) / 46.73s / 10.46s |
| `tenants.get-tenant` | 178.79s (50.34%) / 33.83s / 14.54s | 241.54s (32.90%) / 30.49s / 11.38s | 199.46s (44.59%) / 21.98s / 13.40s |
| `tenants.list-tenants` | 290.21s (19.39%) / 48.87s / 11.40s | 223.18s (38.01%) / 41.01s / 11.59s | 228.17s (36.62%) / 31.99s / 16.37s |
| `tenants.update-tenant` | 212.04s (41.10%) / 31.36s / 9.58s | 230.45s (35.99%) / 34.57s / 10.55s | 223.12s (38.02%) / 22.80s / 14.44s |

### Recommendation & Maintainer Decision (AC-4)

**Recommendation: NO-GO — formally keep `--max-workers 1` in qualified live CI (`tools/live-topology/ci.py:1845`).**

1. **Startup headroom exit bar breached on repeated sweep:** `parallel-w2-run1` missed the `>= 25.0%` (`<= 270.0s`) five-host startup bar on two vectors (`parties.list-parties` at `277.15s` / `23.02%` and `parties.update-party` at `280.66s` / `22.04%`). Although background dev-host contention contributed to run 1 (and spiked `serial-w1`'s `tenants.list-tenants` to `290.21s` / `19.39%`), quieter `parallel-w2-run2` still saw mean startup rise from hosted serial's `180.6–190.8s` to `216.0s` (max `228.2s`, `36.62%` min headroom; host-wide `/proc/stat` `cpu0..cpu3` p95 reached `100.0%` on the shared dev host), leaving tight margin against Azure `ubuntu-latest` virtualized CPU/I/O jitter.
2. **Memory footprint risk on 16 GiB hosted `ubuntu-latest` (independent of external host load):** Two concurrent topologies doubled active sweep-tree RSS from `5.44 GiB` peak (`5.20 GiB` p95, 47 procs) in serial to **`10.54–10.67 GiB` peak** (`10.22–10.28 GiB` p95, 89 procs). On a 16 GiB hosted runner (after OS, Docker daemon, GitHub Actions runner, and page cache), ~10.7 GiB active RSS risks page-cache thrashing, GC pauses, or OOM kills—especially before Epic 6 Story 6.1 expands the topology with Folders.
3. **Concurrent isolation mechanics verified (AC-2):** Across all 16 parallel vector runs (and 8 serial runs), `run-vectors.py` / `run-isolated.py` achieved `100%` pass rate (`fullLiveAccepted: true`), `0` timeouts/failures/skips, `0` 120s readiness or 30s `/v1.0/healthz` breaches, `8/8` distinct private `TMPDIR`s per sweep, `4/4` private namespaces distinct from outside with `0` collisions across all `14` concurrent overlap pairs (sequential non-overlapping runs reuse freed Linux `nsfs` inode numbers after teardown), `0` `cleanupErrors`, and `96/96` owned daemons exiting `0`. Direct local `run-vectors.py` (whose `default_workers()` defaults to 2 workers on Linux with `>= 4` available CPUs without probing RAM; pass `--max-workers 1` on memory-constrained 16 GiB hosts) remains safe on high-RAM dev hosts and cuts sweep wall-clock ~1.7–2.0× (~17–20m vs. ~31–34m).
4. **Follow-up CI finding outside Spike 6 scope:** Unmodified `main` (`76a56a04`) currently fails `prepare-ci.sh` on `Hexalith.Projects.EventStoreExtensions` (`d4c5d47a`) with `NU1903` (`GHSA-jhxf-6qff-p2jg`). Tracked at [deferred-work.md](../initiative-mcpcli/deferred-work.md) (`L2223`) for a dedicated PR advancing `Hexalith.Projects` to `>= 750f59a7` or adding the conditional private `PackageReference` override so hosted `custom-linux-live` remains green.

### Redacted Scratch Receipts

- Consolidated comparison: `scratch/spike6/comparison.json` (conversation scratch `6a3226d5-9d1a-4ac7-b6ae-220325c1cffd/scratch/spike6/comparison.json`)
- Sealed preparation summary: `scratch/spike6/preparation-summary.json`
- Initial `GHSA-jhxf-6qff-p2jg` blocker diagnostics: `scratch/spike6/source-advisories-diagnostic.json` & `scratch/spike6/Hexalith.Projects-restore.stdout.txt`
- Per-sweep redacted `live-lane.json` & timing summaries:
  - `scratch/spike6/serial-w1/{live-lane.json,summary.json}`
  - `scratch/spike6/parallel-w2-run1/{live-lane.json,summary.json}`
  - `scratch/spike6/parallel-w2-run2/{live-lane.json,summary.json}`
- Harness scripts: `scratch/spike6/{setup_and_prepare.py,run_prepare_disposable.py,measure.py}`

Decision: 2026-12-13 — Maintainer HITL sign-off (AC-4): **NO-GO — formally retain `--max-workers 1` in qualified live CI (`tools/live-topology/ci.py:1845`) with zero changes to `ci.py`.** Updated [README.md](../../tools/live-topology/README.md) (`L96-120`) and closed the Story 5.27 concurrent-native-vectors deferral in [deferred-work.md](../initiative-mcpcli/deferred-work.md) (`L2173`). Tracked the unrelated `GHSA-jhxf-6qff-p2jg` (`NU1903` on `Hexalith.Projects.EventStoreExtensions` at `d4c5d47a`) live-preparation failure at [deferred-work.md](../initiative-mcpcli/deferred-work.md) (`L2223`) as a separate CI follow-up outside Spike 6 scope.

## Plan Change Log

## Review Triage Log

### Pass 1 (`quick`, 2026-12-13) — Verdicts: 0 high, 3 medium, 2 low, 0 false, 0 maybe-false

| # | Location | Verdict | Route | Evidence & Action |
|---|---|---|---|---|
| 1 | `tools/live-topology/README.md:107-109` | `medium` | `patch` | Confirmed against `tools/live-topology/run-vectors.py:116-123` (`default_workers()`): code checks only `sys.platform == 'linux'` and CPU count/affinity `>= 4`, with no RAM probe. Patched `tools/live-topology/README.md:96-120` to state exact `default_workers()` behavior and advise `--max-workers 1` on memory-constrained 16 GiB Linux hosts. |
| 2 | `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md:114,127` | `medium` | `patch` | Confirmed: `Decision:` claimed `GHSA-jhxf-6qff-p2jg` (`NU1903` on `Hexalith.Projects.EventStoreExtensions` at `d4c5d47a`) was tracked as a separate follow-up without any ledger entry or ticket. Appended a dedicated entry under `## Deferred from: Spike 6 live topology qualification (2026-12-13)` in `_bmad-output/initiative-mcpcli/deferred-work.md:2223` and cited `L2223` in the plan. |
| 3 | `tools/live-topology/README.md:99-106`, `_bmad-output/initiative-mcpcli/deferred-work.md:2177`, `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md:90-92,111` | `medium` | `patch` | Confirmed against `scratch/spike6/measure.py:51-66` (`/proc/stat` `cpu0..cpu3` is host-wide) and `comparison.json`: external load spiked `serial-w1` to `290.21s` (`19.39%` headroom) while quieter `parallel-w2-run2` achieved `193.3–228.2s` (`36.62%` headroom). Patched `README.md`, `deferred-work.md:2177`, and plan prose/table to label `/proc/stat` `cpu0..cpu3` as host-wide, state shared-host load confounding explicitly, and foreground the unconfounded 2× active sweep-tree RSS (`10.54–10.67 GiB` vs. `5.44 GiB`) on 16 GiB hosted runners. |
| 4 | `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md:67,113,118-125` & `scratch/spike6/measure.py` | `low` | `patch` | Confirmed: `scratch/spike6/measure.py:392,410,434-448` emitted `distinctPrivateNamespaces: false` on sequential `nsfs` inode reuse while post-processed summaries set `meetsExitBar: true` on `parallel-w2-run2` with added overlap/readiness fields. Updated `measure.py` (`--reconcile-existing`) to emit `sequentialNamespaceInodesUnique`, `concurrentNamespacesIsolated`, overlap, and readiness fields directly and deterministically regenerated all 4 scratch JSON receipts. |
| 5 | `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md:59,127,148` | `low` | `patch` | Confirmed: Code Map `L59` cited `AspireResource.cs:10-11` (record parameters only) instead of `AspireTopologyFixture.cs:26-32` (`TimeSpan.FromMinutes(2)`), and `L127`/`L148` cited pre-edit `README.md` `L96-105`. Updated anchors to `AspireTopologyFixture.cs:26-32` and `README.md` `L96-120` (plus `deferred-work.md` `L2223`). |

## Design Notes

- **Startup headroom formula:** `IsolatedTopologyLifecycle.InitializeAsync` enforces a 360s CTS (`L60-61`). xUnit v3 `tests.xml` emits 100ns UTC timestamps (`assembly/@start-rtf`, `test/@start-rtf`, `test/@finish-rtf`, `assembly/@finish-rtf`), giving `startup_s = test_start - assembly_start` (conservatively including ~1–3s of pre-fixture probes), `headroom_pct = (360 - startup_s) / 360 * 100` (exit bar >= 25% requires `startup_s <= 270.0s`), `body_s = test/@time`, and `teardown_s = assembly_finish - test_finish`.
- **Single prepared runtime:** `run-isolated.py:301-303` creates a fresh `case-*` dir, namespaces, daemons, and `TMPDIR` per vector; `run-vectors.py` creates a fresh `<output>/<runId>/` per sweep without requiring empty `<runtime>/runs/`. Reusing one `preparation.json` across the 3 sweeps keeps total runtime ~60–75m (well inside 4h) while keeping per-vector isolation intact.
- **4-vCPU fidelity:** Local host has 28 CPUs / 90 GiB RAM vs. 4 vCPUs / 16 GiB RAM on GitHub-hosted `ubuntu-latest`. Pinning with `taskset -c 0-3` reproduces 4-vCPU scheduling contention; faster local RAM/NVMe makes any observed contention a lower bound on hosted risk.

## Verification

**Commands:**
- `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` -- expected: exit 0, >= 431 tests, 0 skips
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` -- expected: exit 0
- `git diff --stat -- src/ .github/workflows/ .github/hexalith-ci.json .github/dependabot.yml tools/live-topology/plans-current/ tools/conformance-vectors/v1/current/` -- expected: empty output

**Manual checks (if no CLI):**
- Verify comparison table, cited scratch receipts, and dated `Decision:` line in `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md`.
- Verify `tools/live-topology/README.md` (`L96-120`) and `deferred-work.md` (`L2173`, `L2223`) match the signed decision and host `~/.aspire` plus workspace submodules remain untouched.
