---
title: '5.27 Reduce Live Vector Plans to Shape/FR-20 Coverage and Optimize Isolated Execution'
type: feature
created: '2026-11-29'
status: in-review
baseline_commit: 'b82657a2d4323428c529a09dd959e34fbb2f4539'
story_key: '5-27-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md'
ticket: 27
baseline_revision: b82657a2d4323428c529a09dd959e34fbb2f4539
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The blocking live Aspire lane runs 22 sequential vectors and repeats 2× `PrepareEventStoreDevelopmentOwnerAsync` (`dotnet build`/`msbuild`/probe) plus Platform `CatalogBuilder` restore/build inside every isolated run (~2h 33m).

**Approach:** Trim `tools/live-topology/plans-current/` from 22 to the 8 shape/kind/FR-20 plans while keeping all 25 approved conformance vectors (26 catalog ops, 8/8 Operation Shapes) in loopback parity and adding caller-supplied canonical ULID idempotency keys to `tenants.update-tenant` and `parties.update-party`; pre-prepare owner metadata and `CatalogBuilder` output once during `prepare-ci.sh` into a hash-bound bundle loaded by `NativeCatalogRuntime.cs`; and execute isolated vectors with bounded parallelism (`--max-workers`, default 2 on ≥4-vCPU Linux, else 1) using per-run private temp directories to avoid `/tmp/hexalith-dapr-test-fixture.lock` stalls.

## Boundaries & Constraints

**Always:**
- Keep exact 8 plans in `plans-current/`: `tenants.{update-tenant,get-tenant-audit,list-tenants,get-tenant}`, `parties.{update-party,get-party,list-parties}`, `projects.list` (all declared kinds, 6/6 v1 shapes, Projects list, keyed second-Command + postcondition Query, Tenants FR-20 audit/paging).
- Retain all 25 vectors in `current/modules/`; amend only `update-tenant.vector.json` and `update-party.vector.json` with caller ULID `idempotencyKey` (envelope, `expectedGateway.body`, `/idempotencyKey` assertion), rebinding `approval.json` `vectorFilesSha256` and plan `vectorSha256`.
- Preserve per-run genesis Redis RDB backup, random 32-byte custody keys, per-run `AddEventStoreDevelopmentRouteCatalog`, `len(runtime/runs) == len(expected) + 2`, Story 5.25 fail-fast, atomic locked `live-lane.json` writes, multi-worker `SIGTERM` cleanup, `product_ci.py --live-preparation` digest binding, `Hexalith.Builds/check.py`, and synced `AGENTS.md`/`CLAUDE.md`/`.github/copilot-instructions.md`.
- Fail closed on missing/tampered bundle manifest, file hash mismatch, symlinked/extra bundle files, SDK mismatch, or partial `MCPCLI_NATIVE_CATALOG_BUNDLE_*` env vars; fall back to live prep only when both env vars are unset.

**Never:**
- Edit `src/**`, historical `v1/modules/**`, historical `plans/**`, `evidence/release-maintenance-20261112/**`, or `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/**`, `<!-- hexalith-cicd:begin -->`…`<!-- hexalith-cicd:end -->`).
- Share mutable state across vectors, relax SDK byte-equality checks, or pin shape/module/plan counts in gate code.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Trimmed live set | 8 plans in `plans-current/`, 25 vectors | Discovery/preflight select exact 8 plans; `check_enrolled.py` replays 25 (8/8 shapes) | Orphan plan or missing kind fails preflight |
| Keyed Command | `update-tenant`/`update-party` with caller ULID | Both heads send key and assert `/idempotencyKey` | Bad ULID or hash drift fails validation |
| Prepared bundle | `MCPCLI_NATIVE_CATALOG_BUNDLE_{PATH,SHA256}` set | Verifies manifest + all file SHA-256 + SDK bytes; 0 per-run builds | Tampered/extra/symlink file or half-set env fails closed |
| Local fallback | Both bundle env vars unset | Existing in-process owner prep & `CatalogBuilder` runs | Existing SDK/audit guards apply |
| Parallel workers | `--max-workers 2` (default on ≥4 vCPUs) | 2 concurrent `run-isolated.py` runs use `run_dir/tmp` (`TMPDIR`/`TEMP`/`TMP`), atomic receipts | No lock stall; `<1` workers exits non-zero |
| Fail-fast / SIGTERM | Immediate fail-fast, `--max-failures`, or `SIGTERM` | Stop scheduling, mark unstarted `skipped-fail-fast`, kill active process groups, seal `live-lane.json` | `fullLiveAccepted: false`; exit 1 (143 on `SIGTERM`) |

</frozen-after-approval>

## Code Map

- `tools/live-topology/plans-current/` & `tools/conformance-vectors/v1/current/modules/Hexalith.{Tenants,Parties}.Contracts/` -- Delete 14 plans; keep 8; add caller ULID `idempotencyKey` to `update-tenant`/`update-party`; rebind `approval.json` & `vectorSha256`.
- `tests/Hexalith.McpCli.AppHost/{Program.cs,NativeCatalogRuntime.cs}` (L30–36, L284–291; L40–237) -- Add `Topology:PrepareNativeCatalog` bundle producer (`manifest.json` + file hashes) and fail-closed collectible-ALC bundle loader verifying SDK byte equality.
- `tools/live-topology/ci.py` (L746–1191, L1270–1330) -- Run `AppHost.dll --Topology:PrepareNativeCatalog=true` in `prepare`, seal `nativeCatalogBundle: {path, sha256}` in `preparation.json`, verify & export `MCPCLI_NATIVE_CATALOG_BUNDLE_{PATH,SHA256}` in `load_prepared_context`.
- `tools/live-topology/{run-isolated.py,run-vectors.py}` (L86–99; L80–319) -- Export private `run_dir/tmp` (`TMPDIR`/`TEMP`/`TMP`) isolating `IsolatedTopologyLifecycle.cs:49` lock; add `--max-workers` `ThreadPoolExecutor`, atomic locked `save()`, coordinated fail-fast, multi-worker `SIGTERM` cleanup.
- `tools/live-topology/test_{live_plans,live_runner,current_cohort,lane,runtime,ci}.py` & `tests/Hexalith.McpCli.Manifest.Tests/NativeCatalogRuntimeTests.cs` -- Update surviving-plan fixtures, pin exact `idempotencyKey` delta, add bundle/TMPDIR/parallelism guard-removal tests.
- `tools/live-topology/README.md`, `tools/conformance-vectors/v1/README.md`, `README.md`, `AGENTS.md` (+ `CLAUDE.md`, `.github/copilot-instructions.md`), `_bmad-output/initiative-mcpcli/deferred-work.md` (L1152–1158) -- Update docs, verify sync, close Story 5.12 keying deferral.

## Tasks & Acceptance

**Execution:**
- [x] `plans-current/` & `current/modules/` -- Trim 22→8 plans, add ULID `idempotencyKey` to `update-tenant`/`update-party`, rebind `approval.json`/`vectorSha256` -- cuts live vectors while closing Story 5.12 keying deferral and keeping 25 loopback vectors.
- [x] `tests/Hexalith.McpCli.AppHost/{Program.cs,NativeCatalogRuntime.cs}` -- Implement one-shot bundle prep and fail-closed verified bundle loading -- eliminates 2× `dotnet build` + `CatalogBuilder` per run.
- [x] `tools/live-topology/ci.py` -- Produce, hash-bind, verify, and export `nativeCatalogBundle` via `preparation.json` -- prepares metadata once in `prepare-ci.sh`.
- [x] `tools/live-topology/{run-isolated.py,run-vectors.py}` -- Isolate per-run `TMPDIR` and add `--max-workers` with atomic receipts, fail-fast, and `SIGTERM` cleanup -- runs 8 vectors in 4 waves without lock stalls.
- [x] `tools/live-topology/test_*.py` & `NativeCatalogRuntimeTests.cs` -- Update fixtures and add I/O Matrix & guard-removal tests -- blocks regressions.
- [x] Docs, synced agent instructions, & `../../../deferred-work.md` -- Document 8-plan set, bundle prep, `--max-workers`; run sync check; close Story 5.12 keying entry.

**Acceptance Criteria:**
- Given a clean Release build, when `check_enrolled.py`, `run-vectors.py --preflight-only`, and `Integration.Tests -preEnumerateTheories -list tests` run, then all 25 vectors (26 ops, 8/8 shapes) pass with `fullV1Accepted: true` and live discovery selects exact 8 plans + `boundary` + `smoke`.
- Given `prepare-ci.sh` followed by `run-ci.sh` (or split `run-boundary`/`run-remaining`), when isolated tests execute, then `preparation.json` seals `nativeCatalogBundle`, each isolated run loads verified owners with 0 per-run builds, and `run-vectors.py` runs up to 2 isolated workers concurrently without lock stalls or receipt races.
- Given the completed candidate change, when all unit/conformance/topology suites, `check-agent-instructions-sync.sh`, `Hexalith.Builds/check.py`, and the 8+2 live lane run, then every gate passes (~12–18 min live target).

## Implementation Notes

- Preparation seals the Tenants and Projects SDK exports and the Platform reader output for Parties. At startup the AppHost verifies the complete file inventory, loads the owner artifacts by their full assembly identities in collectible contexts, and checks shared SDK images against the running AppHost.
- The live fixture grants the normal tenant scopes used by its active plans and vectors plus the scope for the independent persisted-administrator challenge. Script tests that exercise repeated deactivation and search paging read their frozen historical vector and plan pairs.
- A fail-fast or SIGTERM request cancels pending work and stops the active process groups. The final lane receipt records the outcome of each started case and marks unstarted cases `skipped-fail-fast`.
- The shorter runtime and case directory names leave space for Aspire's logging socket under the private temp directory. The local run created the socket at a 100-byte path.

## Spec Change Log

## Review Triage Log

| Finding | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| Blind 1. Exited launcher with a surviving group | medium | patch | The launcher exited 55 and its detached supervisor survived because the finalizer gated cleanup on the launcher's status. |
| Blind 2. Outer grace can expire during sequential cleanup | medium | patch | The wrapper could wait up to 15 seconds separately for the test and each service inside the vector runner's 20-second grace. |
| Blind 3. SIGTERM outside the receipt publication window | medium | patch | The handler was installed after the first write and restored before cancellation sealing. A second TERM could strand an accepting receipt. |
| Blind 4. CI omits interrupted operations | medium | patch | The CI collector only recognized `running` rows. Active workers could already be sealed as failed with exit 143. |
| Blind 5. Inconsistent terminal counts | medium | patch | An output directory failure could mark rows skipped while leaving the summary count at zero. |
| Blind 6. AppHost blocks while hashing a FIFO | medium | patch | A FIFO at a manifest-listed path yields ordinary .NET file attributes. Its zero length can be refused before opening the nonempty metadata payload. |
| Blind 7. Artifact can change between verification and loading | low | reject | Replacing verified files requires another writer in the task-owned tree. Preparation completes before children start, and both the manifest and files are checked before load. A second copy in the same trust boundary adds I/O and would still be writable by that actor. |
| Blind 8. A customized longer temp root can exceed the socket budget | low | patch | The normal local path is 100 bytes. The README now calls for a short `RUNNER_TEMP` override when needed. |
| Blind 9. CPU quota can differ from visible CPUs | low | reject | The hosted lane's vCPU threshold is expressed as process-visible CPUs and affinity. Inspecting nested cgroup quotas adds platform-specific handling for a separate constrained environment. |
| Blind 10. Historical authorization omits the keyed amendments | low | patch | The initial owner approval remains traceable. The current receipts also link the approved Story 5.27 scope that authorizes the keyed amendments. |
| Blind 11. Full local timing exceeds the target | low | reject | The 24m 53s full execution and 15m 46s sweep are both recorded. The proposed correction only changes this spec's acceptance report. |
| Blind 12. Evidence paths refer to local artifacts | low | reject | The spec records the canonical disposable snapshot identity and a compact result summary. Publishing or committing the diagnostic packet falls outside the requested workspace build. |
| Edge 1. Repeated TERM during the refusal write | medium | patch | The second signal could use the restored default handler after an accepting receipt was written. |
| Edge 2. Scheduling ahead of a completed immediate failure | medium | patch | A worker could finish with exit 124 during another outcome's save. Refilling before processing the completed failure started an unnecessary case. |
| Edge 3. Launcher status hides surviving group | medium | patch | A launcher can exit independently of its namespace supervisor. The owned group needs its own liveness check. |
| Edge 4. Interrupted identities lost in CI | medium | patch | The vector receipt can contain a failed result with exit 143 before CI collects the interrupted operations. |
| Edge 5. Listed FIFO blocks an AppHost read | medium | patch | The installed .NET verifier blocked when hashing a FIFO in place of an owner binary. |
| Edge 6. Concurrent bundle mutation after verification | low | reject | The current CI tree is task-owned and prepared before execution, with no in-scope concurrent writer. A second mutable copy does not extend the trust boundary. |
| Edge 7. Baseline assertions prevent future enrollment | medium | patch | The exact-set test counted all modules. Its exact assertions now apply to this cohort, while every discovered plan still resolves to its approved vector. |
| Verification 1. Live success could hide fallback builds | medium | patch | The native evidence now requires the digest from a successfully loaded bundle whenever CI configures it. |
| Verification 2. Direct verifier tests miss configured load | medium | patch | A configured load with tampered bytes needs to refuse before assembly binding. |
| Verification 3. No descendant evidence assertion after launcher exit | medium | patch | A direct-child-only mutation passed the former tests and returned before a surviving group member wrote its receipt. |
| Verification 4. Cleanup error missing from the fail-fast matrix | medium | patch | Removing the `cleanupErrors` branch passed the earlier matrix. A complete daemon receipt with an error now exercises immediate fail-fast. |
| Verification 5. Special file blocks direct configured loading | medium | patch | A disposable harness invoking the actual Release verifier timed out on a FIFO. |

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx` and `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` passed with zero warnings. The 21 catalog runtime tests and four fixture identity tests passed, including the runtime tests through a linked temp path. [Release build and focused tests](../../../../../TestResults/story-5-27-implementation/review-candidate/live-candidate.log)
- `EnrolledModuleCoverageTests` passed all 14 tests. `check_enrolled.py` reported `fullV1Accepted: true` after replaying 25 vectors for 26 cataloged Operations and all eight Operation Shapes. [Enrollment receipt](../../../../../TestResults/story-5-27-implementation/review-enrolled/enrolled.json)
- `run-vectors.py --preflight-only` and `Integration.Tests.dll -preEnumerateTheories -list tests` selected the exact eight plans, boundary and smoke. [Discovery receipt](../../../../../TestResults/story-5-27-implementation/review-candidate/discovery/integration-discovery.json)
- Python conformance passed 228 tests, script tests passed 153, and MSBuild evaluation passed eight. All 332 topology tests passed across five discovery shards, with zero skips. The three new cancellation tests each failed with their safeguard removed.
- `sh scripts/check-agent-instructions-sync.sh` and `git diff --check` passed.
- `python3 references/Hexalith.Builds/check.py` exited 0 on clean candidate `92f9af9f95360029095dce2706dc8e2c974f9147`. All six .NET unit projects passed with 15 existing conditional skips. Earlier overlapping local runs exceeded the 500 ms first-construction benchmark. Both the full native run and the Builds guard passed on the reviewed candidate. [Builds guard and unit test log](../../../../../TestResults/story-5-27-implementation/review-candidate/builds-candidate.log)
- `prepare-ci.sh` and `run-ci.sh` passed on clean candidate `92f9af9f95360029095dce2706dc8e2c974f9147`. The receipt proves all eight vectors and both independent cases passed. All ten runs used distinct temp directories and recorded genesis Redis backups and five matching participant readbacks. Each confirmed the exact prepared manifest SHA-256. Preparation took 3m 05s and the vector sweep took 20m 29s with two concurrent workers. Full execution took 28m 43s on this host, above the 12–18 minute target. [Full live receipt](../../../../../TestResults/story-5-27-implementation/review-candidate/live-ci/ci-live.json) [Case timings](../../../../../TestResults/story-5-27-implementation/review-candidate/runtime-timings.json)

## Migration status reconciliation

The v6 sprint tracker recorded `review` while the source build file said `done`. The approved migration preserves `in-review` without inferring completion. The original build text and tracker remain in the v6 archive.


## Migrated v6 epic acceptance and intent

Epic requirement trace: R11 (FR-20), R16 (NFR-7).

As a McpCli maintainer, I need the blocking live Aspire lane to run in ~12–18 minutes instead of 2h 33m while keeping 100% of Operation Shapes, declared Operation kinds, FR-20 Tenants audit/paging proofs, and all 26 loopback parity vectors covered. McpCli owns `tools/live-topology/` and `tests/Hexalith.McpCli.{AppHost,Integration.Tests}`. [FR-20, NFR-7, AD-16](../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md)

- Trim `tools/live-topology/plans-current/` from 22 plans to the 8 shape- and FR-20-covering plans: Tenants (`tenants.update-tenant`, `tenants.get-tenant-audit`, `tenants.list-tenants`, `tenants.get-tenant`), Parties (`parties.update-party`, `parties.get-party`, `parties.list-parties`), and Projects (`projects.list`). Retain all 26 conformance vectors unchanged in `tools/conformance-vectors/v1/current/modules/` so the 14 de-planned operations continue running in loopback parity. Upgrade `tenants.update-tenant` and `parties.update-party` live vectors/plans to include a caller-supplied idempotency key per AD-16/P6 (closing the Story 5.12 deferred keying follow-up).
- Pre-prepare `PrepareEventStoreDevelopmentOwnerAsync` owner metadata (`tenants` and `projects`) and Platform `CatalogBuilder` output **once** during `tools/live-topology/prepare-ci.sh`, hash-bind the prepared bundle in `preparation.json`, and consume it in `NativeCatalogRuntime.cs` instead of running 2× `dotnet build` + CatalogBuilder inside every isolated test run.
- Add bounded parallel isolated-namespace execution (`--max-workers 2`, default 2 on ≥4-vCPU Linux runners, configurable to 1) in `tools/live-topology/run-vectors.py` — leveraging `run-isolated.py`'s existing `unshare --user --net --pid --mount` isolation — and/or reuse a verified clean isolated topology per module when private state reset and owned cleanup receipts remain verified.
- Update `tools/live-topology/README.md`, `tools/conformance-vectors/v1/README.md`, `README.md`, and `AGENTS.md` (+ byte-identical `CLAUDE.md` and `.github/copilot-instructions.md` via `scripts/check-agent-instructions-sync.sh`). Verify `topology-vector-discovery`, `check_enrolled.py`, preflight, and a full green live CI run on the candidate SHA.
