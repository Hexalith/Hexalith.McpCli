---
title: '5.27 Reduce Live Vector Plans to Shape/FR-20 Coverage and Optimize Isolated Execution'
type: feature
created: '2026-11-29'
status: built
review: quick
review_source: pinned
lenses_ran: [quick]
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

### Review Findings

#### Patch
- [x] [Review][Patch] Sequential `stop_owned` starves owned daemons when `child` consumes `STOP_GRACE_SECONDS` (`blind-hunter+edge-case-hunter`, `high`) [tools/live-topology/run-isolated.py:27]
- [x] [Review][Patch] `run-isolated.py` `finally` raises `KeyError` on `result['commandExitCode']` if interrupted before `child.wait()` with cleanup errors (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-isolated.py:263]
- [x] [Review][Patch] Passing runtime-receipt validators fail to reject `cleanupErrors` (and `error`) — `run-vectors.py:run_vector` already fixed on `HEAD`; `ci.py:require_owned` still lacks guard (`verification-gap+edge-case-hunter`, `medium`) [tools/live-topology/ci.py:1401]
- [x] [Review][Patch] `run-vectors.py:bounded_child` does not wait for `SIGKILL`-ed surviving group members and checks `cancel`/`remaining` before `child.poll()` (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:102]
- [x] [Review][Patch] `run-vectors.py` triggers nondeterministic `failFastTriggered` when final concurrent workers finish together (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:348]
- [x] [Review][Patch] `run-vectors.py` swallows abnormal worker future exceptions and omits `exitCode: 143` on interrupted `running` outcomes (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:407]
- [x] [Review][Patch] `run-vectors.py` `except BaseException` overwrites prior `failFastReason` and mislabels scheduler exceptions as interruptions (`blind-hunter`, `medium`) [tools/live-topology/run-vectors.py:401]
- [x] [Review][Patch] `run-vectors.py` `finally` calls `save()` unconditionally when `args.output.mkdir` fails, masking the original error (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:288]
- [x] [Review][Patch] `run-vectors.py` can swallow `SIGTERM` arriving between the final `if terminating` check and restoring `previous_handler` (`edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:438]
- [x] [Review][Patch] `NativeCatalogBundle.PrepareAsync` leaves a partial read-only (`0400`) bundle directory on mid-preparation failure (`blind-hunter+edge-case-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundle.cs:54]
- [x] [Review][Patch] `NativeCatalogBundle.PrepareAsync` mishandles trailing directory separators and filesystem root paths (`blind-hunter+edge-case-hunter`, `low`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundle.cs:45]
- [x] [Review][Patch] `NativeCatalogBundle.Verify` reads `manifest.json` without a size cap and throws non-`InvalidDataException` on malformed schema (`blind-hunter+edge-case-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundle.cs:150]
- [x] [Review][Patch] `NativeCatalogBundle.LoadConfigured` uses null-forgiving `JsonObject.Create(...)!` and unguarded `GetProperty` on `evidence.json` (`edge-case-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundle.cs:128]
- [x] [Review][Patch] Empty regular file contract mismatch between `ci.py:native_catalog_bundle_receipt` (`S_ISREG` allows 0-byte) and `NativeCatalogBundle.Verify` (`Length == 0` rejects) (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/ci.py:214]
- [x] [Review][Patch] `ci.py:native_catalog_bundle_receipt` opens bundle files without `O_NOFOLLOW | O_NONBLOCK` + `fstat` and misreports JSON `null` digests as extra files (`blind-hunter`, `medium`) [tools/live-topology/ci.py:217]
- [x] [Review][Patch] `ci.py:require_prepared_provenance` does not re-verify `nativeCatalogBundle` between live phases (`blind-hunter`, `low`) [tools/live-topology/ci.py:765]
- [x] [Review][Patch] `AppHost` `Program.cs` omits `builder.Environment.IsDevelopment()` check in `prepareNativeCatalog` guard (`blind-hunter+edge-case-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/Program.cs:60]
- [x] [Review][Patch] `AppHost` `Program.cs` checks `Topology:NativeCatalogBundlePath` (without rejecting whitespace) and runs `PrepareAsync` outside the exit-2 `try/catch` (`verification-gap+blind-hunter+edge-case-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/Program.cs:85]
- [x] [Review][Patch] `NativeCatalogEvidence.RequireAsync` does not validate 64-char hex format on non-null `expectedBundleSha256` (`edge-case-hunter`, `low`) [tests/Hexalith.McpCli.Integration.Tests/NativeCatalogEvidence.cs:32]
- [x] [Review][Patch] Add test covering 1-argument `NativeCatalogEvidence.RequireAsync(CancellationToken)` env-var forwarding (`verification-gap`, `medium`) [tests/Hexalith.McpCli.Integration.Tests/NativeCatalogEvidence.cs:12]
- [x] [Review][Patch] Add test covering `run-isolated.py` exit-code flip from `0` to `1` on wrapper cleanup errors (`verification-gap`, `medium`) [tools/live-topology/run-isolated.py:261]
- [x] [Review][Patch] Add unit tests for `NativeCatalogBundleLoadContext` (`requireJsonContracts: true`, `SharedFrameworkRoot`, snapshot `FullName` mismatch) and untested `NativeCatalogBundle` guard branches (`verification-gap+blind-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundleLoadContext.cs:37]
- [x] [Review][Patch] Add executable `TopologyLaunchTests` covering `Topology:PrepareNativeCatalog` invalid boolean and mode-combination refusals (`verification-gap`, `medium`) [tests/Hexalith.McpCli.AppHost/Program.cs:60]
- [x] [Review][Patch] Exercise `catalog-bundle-preparation-failure` stub branch and untested `native_catalog_bundle_receipt` guards in `test_ci.py` (`verification-gap+blind-hunter`, `low`) [tools/live-topology/test_ci.py:101]
- [x] [Review][Patch] Remove four unused Tenants permissions (`tenants:disable`, `tenants:enable`, `tenants:remove-user`, `tenants:remove-configuration`) from `NativeFixtureIdentity.cs` (`blind-hunter`, `low`) [tests/Hexalith.McpCli.Integration.Tests/NativeFixtureIdentity.cs:22]
- [x] [Review][Patch] Update outdated `README.md` reference to `test_live_plans.py` counting `v1-scope.json` `requiredModules` (`acceptance-auditor`, `medium`) [README.md:565]
- [x] [Review][Patch] Update `tools/live-topology/README.md` reference from `plans/*.json` to `plans-current/*.json` (`blind-hunter`, `low`) [tools/live-topology/README.md:161]

#### Rejected
- `acceptance-auditor`: In-place mutation of `approval.json` vs. `epic-5-context.md` immutability — **rejected (user decision)**: Story 5.27's frozen spec authorized in-place rebinding, `authorization.json` remains immutable, and `test_current_cohort.py` enforces the exact 2-vector ULID `idempotencyKey` delta against `<frozen-after-approval>`.
- `acceptance-auditor`: Measured local live-lane duration (28m 43s) vs. ~12–18 min target — **rejected (user decision)**: accepted the ~5.3× speedup (2h 33m → 28m 43s local) while preserving strict per-vector isolation (`len(runtime/runs) == len(expected) + 2`).
- `edge-case-hunter`: `NativeCatalogBundleLoadContext.cs:48` `SingleOrDefault` on `Default.Assemblies` — **false**: `AssemblyLoadContext.Default` binds at most one assembly per simple name for `Hexalith.EventStore.*` and JSON contracts in AppHost; failing loudly on duplicates is safer than picking arbitrarily with `FirstOrDefault`.
- `acceptance-auditor`: Spec frontmatter `status: 'done'` vs `sprint-status.yaml` `review` — **rejected (spec-edit rule)**: fix would edit the spec under review (and was already reconciled to `status: in-review` in the v7 migration).
- `blind-hunter`: Spec frontmatter `status: 'done'` vs `sprint-status.yaml` `review` — **rejected (spec-edit rule)**: same as above; already reconciled to `status: in-review` in the v7 migration.

#### Review Round 2 (2026-12-05, commit `5e0e0e2c`)

##### Patch
- [x] [Review][Patch] Re-run full local verification gates (`dotnet restore`/`build` Release `-warnaserror`, all 6 unit suites, `EnrolledModuleCoverageTests`, `check_enrolled.py`, full Python topology/conformance/script suites, `check-agent-instructions-sync.sh`, and `Hexalith.Builds/check.py`) on the final patched candidate (hosted CI runs on push/PR) (`acceptance-auditor`, `medium`, resolved from Decision D2) [_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md:174]
- [x] [Review][Patch] `stop_owned` starves post-`SIGKILL` reaping when an earlier process consumes `term_deadline + 5` (`blind-hunter+edge-case-hunter`, `high`) [tools/live-topology/run-isolated.py:35]
- [x] [Review][Patch] `group_has_live_members` crashes `stop_child_group` on unreadable (`PermissionError`) or truncated `/proc/<pid>/stat` (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:127]
- [x] [Review][Patch] `run-vectors.py` sets `receipt_ready = True` before the initial `save()`, crashing in `finally` if `args.output` is unwritable (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:387]
- [x] [Review][Patch] `run-vectors.py` falsely sets `failFastTriggered` and mislabels a final worker `BaseException` as a scheduler failure when no work remains (`blind-hunter+edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:463]
- [x] [Review][Patch] `run-vectors.py:seal_interrupted()` unconditionally overwrites an earlier `failFastReason` (`blind-hunter`, `medium`) [tools/live-topology/run-vectors.py:557]
- [x] [Review][Patch] `run-vectors.py` retries failing `seal_interrupted()` in inner `finally` if `save()` raises before `interrupted_sealed = True` (`edge-case-hunter`, `medium`) [tools/live-topology/run-vectors.py:574]
- [x] [Review][Patch] `NativeCatalogBundle.Verify` and `LoadConfigured` omit trailing-separator normalization before `RequireUnlinkedAncestors` (POSIX `lstat` follows `link/`), and new `Verify` schema/digest guards lack negative tests (`blind-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundle.cs:174]
- [x] [Review][Patch] `ci.py:require_prepared_provenance` calls `.resolve()` on `privateDirectory` before `native_catalog_bundle_receipt` symlink checks and lacks missing/non-string key validation (`blind-hunter`, `medium`) [tools/live-topology/ci.py:803]
- [x] [Review][Patch] `NativeCatalogEvidenceTests` mutates process-global env vars without `[Collection("TopologyFixtureEnvironment")]` and omits positive matching-digest forwarding check (`blind-hunter`, `medium`) [tests/Hexalith.McpCli.Manifest.Tests/NativeCatalogEvidenceTests.cs:12]
- [x] [Review][Patch] AppHost `Topology:PrepareNativeCatalog` execution path and expanded exit-2 `catch` filter have no executable test coverage (`verification-gap+blind-hunter`, `medium`) [tests/Hexalith.McpCli.AppHost/Program.cs:74]
- [x] [Review][Patch] `run-vectors.py` `finally` teardown for abnormal in-flight sibling worker futures and interrupted `running` outcomes is unverified (`verification-gap`, `medium`) [tools/live-topology/run-vectors.py:530]
- [x] [Review][Patch] `NativeCatalogEvidence.RequireAsync` 64-char digest length and uppercase-hex checks are unprotected by tests (`verification-gap+blind-hunter`, `medium`) [tests/Hexalith.McpCli.Integration.Tests/NativeCatalogEvidence.cs:26]
- [x] [Review][Patch] `stop_child_group` post-`SIGKILL` `TimeoutExpired` guard is unverified (`verification-gap`, `medium`) [tools/live-topology/run-vectors.py:159]
- [x] [Review][Patch] `NativeCatalogBundle.WritePreparedBundleAsync` dangling-symlink occupancy guard is unverified (`verification-gap`, `medium`) [tests/Hexalith.McpCli.AppHost/NativeCatalogBundle.cs:109]
- [x] [Review][Patch] `test_wrapper_stops_command_and_daemons_with_one_cleanup_deadline` does not assert `signum == signal.SIGTERM` (`blind-hunter`, `low`) [tools/live-topology/test_runtime.py:604]
- [x] [Review][Patch] `SharedHeadBoundaryTests` `forged-token` branch leaves `scenario.Reason` unused, omits `Responses.Count` increment assertion, and labels any non-empty body `"problem+json"` without parsing (`blind-hunter`, `low`) [tests/Hexalith.McpCli.Integration.Tests/SharedHeadBoundaryTests.cs:80]
- [x] [Review][Patch] `tools/live-topology/README.md` narrows `<HexalithFoldersVersion>2.3.2</HexalithFoldersVersion>` description to only two Folders packages (`blind-hunter`, `low`) [tools/live-topology/README.md:282]

##### Defer
- [x] [Review][Defer] Qualified live CI lane runs serially (`--max-workers 1`, 44m 53s) while transitioning Story 5.27 to `built` (`acceptance-auditor`, `medium`) [tools/live-topology/ci.py:1834] — deferred (user decision): keep `--max-workers 1` from `558a6074` to avoid 5-host startup contention on 4-vCPU runners; already tracked (`_bmad-output/initiative-mcpcli/deferred-work.md:2164`).
- [x] [Review][Defer] Live preflight gates Operation kind coverage but not distinct Operation Shape coverage on selected live plans (`acceptance-auditor`, `medium`) [tools/live-topology/live_plans.py:448] — deferred: pre-existing from initial Story 5.27 implementation (`bb1cf41b`), not caused by `5e0e0e2c`; already tracked (`_bmad-output/initiative-mcpcli/deferred-work.md:2168`).
- [x] [Review][Defer] Split hosted `linux-conformance` action does not pass `--live-preparation` to `product_ci.py` (`acceptance-auditor`, `medium`) [.github/actions/linux-conformance/action.yml:11] — deferred: pre-existing from Story 5.28 split actions, not caused by `5e0e0e2c`; already tracked (`_bmad-output/initiative-mcpcli/deferred-work.md:2176`).

##### Rejected
- `blind-hunter`: `NativeCatalogBundle.LoadConfigured` TOCTOU re-read of `evidence.json` (`NativeCatalogBundle.cs:136-137`) — **low (rejected)**: requires a concurrent writer in the task-owned read-only bundle tree (already rejected as out-of-scope trust boundary in prior triage Blind 7 / Edge 6) and requires restructuring `Verify`'s return contract.
- `edge-case-hunter+blind-hunter`: `NativeCatalogBundle.ReadJsonFile` throws `EndOfStreamException` on file shrink (`NativeCatalogBundle.cs:225-230`) — **low (rejected)**: only reachable under concurrent truncation of a read-only bundle file by an out-of-scope writer and requires adding a `try/catch` guard.
- `blind-hunter`: Stale `UniqueIds 3.0.4` note in Story 5.27 verification text (`story-...-plan.md:177,182`) — **low (rejected, spec-edit rule)**: fix would edit the spec under review (and was accurate on `5e0e0e2c`'s parent prior to merge `97535990`).
- `blind-hunter`: `ci.py:require_owned` uses plain `json.loads` without duplicate-key rejection (`tools/live-topology/ci.py:1403`) — **low (rejected)**: pre-existing parser reading `json.dumps(dict)` receipts written by `run-isolated.py` (never duplicate keys in everyday use) and fix adds a guard.
- `acceptance-auditor`: Frozen `8+2` / `len(expected) + 2` text vs actual `8+3` (11-run) live lane (`story-...-plan.md:32,72,74`) — **low (rejected, spec-edit rule)**: Story 5.21 legitimately added `ProjectsReadQualificationTests` as the third independent case; reconciling the wording would only edit the spec under review (already noted at `_bmad-output/initiative-mcpcli/deferred-work.md:2172`).
- `blind-hunter` (disproved sub-claims on surviving items): (a) `run-isolated.py:28` skipping `killpg` for exited children is mitigated by PID-1 namespace teardown on `inside()` exit; (b) `run-vectors.py:160` raising `TimeoutExpired` before `child.wait` does not leave exited children unreaped because `wait_for_group` calls `child.poll()` on every iteration up to deadline; (c) `run-vectors.py:549` treating `SystemExit(143)` as interruption is the intentional sentinel exercised by `test_lane.py:404-406`; (d) `ci.py:1050` silent bypass of `HexalithFoldersVersion` is already prevented by Projects restore (`NU1109`) and package-graph audit.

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

| Quick — Qualified worker count and timing | medium | defer | `tools/live-topology/ci.py:1834` inherited serial execution from `558a60740c1c88a71b960a2a6c5df561accef90b` to preserve the qualified startup budget. The fixed candidate passed serially in 44m 53s, which does not requalify the original parallel timing target. |
| Quick — Live shape gate | medium | defer | `tools/live-topology/live_plans.py:417` checks shapes across all vectors, and `tools/live-topology/live_plans.py:448` checks kinds after plan selection. `tools/live-topology/test_live_plans.py:467` demonstrates that removing the only live Parties property-ID Query plan can pass preflight. The current plan remains present and passed. |
| Quick — Third independent case | low | defer | `tools/live-topology/ci.py:1508` and the candidate receipt confirm that Story 5.21 added Projects qualification to the two original independent cases. All original cases still passed. Reconcile the historical exact count without dropping the additional required proof. |
| Quick — Boundary request counting | false | reject | `tests/Hexalith.McpCli.Integration.Tests/SharedHeadBoundaryTests.cs:368` invokes `HeadDiagnostics.AssertGatewayOnly`, which requires the exact metadata GET and submission POST diagnostics independently. The receipt counts the request that performed each refusal, and the complete error distinguishes metadata refusal from submission refusal. |
| Quick — Split conformance preparation binding | medium | defer | `.github/actions/linux-conformance/action.yml:11` is the inherited Story 5.28 split action and does not receive live preparation. The original shared path still supports the binding. Hosted cross-job qualification remains outside the local result. |
| Quick — Broad pinned revision diff | false | reject | The pinned baseline spans unrelated delivered history. `final/candidate.diff` isolates the actual workspace patch, and neither production `src/` nor centrally owned files are changed by this candidate. |

| Quick — Interrupted accepting receipt survives failed refusal publication | medium | patch | The final save can publish acceptance before the signal handler flips the state. If the single refusal save then raises, the runner must still exit 143 and remove the accepting receipt from this run. The regression proves rollback without removing a published refusal, another file, or an in-place replacement. |
| Quick — Unconfirmed vector process-group cleanup can permit refill | medium | defer | The inherited path stores teardown exceptions without an exit code, then consults the child artifacts. When those are complete, the classifier can allow another vector even though the runner could not prove process-group shutdown. |
| Quick — Outer CI shutdown can exhaust the vector runner's grace | medium | defer | The inherited outer 25-second shutdown can expire before an inner cancellation poll, 20-second TERM wait, five-second KILL wait, and receipt publication all finish. Acceptance still fails, but the terminal receipt can be lost. |
| Quick — Active lane documentation conflicts with the split workflow | low | defer | The inherited README sequence omits Projects qualification, and the topology README describes the retained monolithic hook as active in one paragraph and inactive in another. Keep the existing independent-case reconciliation entry and separately reconcile the split-workflow description. |

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx` and `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` passed with zero warnings. The 21 catalog runtime tests and four fixture identity tests passed, including the runtime tests through a linked temp path. [Release build and focused tests](../../../../../TestResults/story-5-27-implementation/review-candidate/live-candidate.log)
- `EnrolledModuleCoverageTests` passed all 14 tests. `check_enrolled.py` reported `fullV1Accepted: true` after replaying 25 vectors for 26 cataloged Operations and all eight Operation Shapes. [Enrollment receipt](../../../../../TestResults/story-5-27-implementation/review-enrolled/enrolled.json)
- `run-vectors.py --preflight-only` and `Integration.Tests.dll -preEnumerateTheories -list tests` selected the exact eight plans, boundary and smoke. [Discovery receipt](../../../../../TestResults/story-5-27-implementation/review-candidate/discovery/integration-discovery.json)
- Python conformance passed 228 tests, script tests passed 153, and MSBuild evaluation passed eight. All 332 topology tests passed across five discovery shards, with zero skips. The three new cancellation tests each failed with their safeguard removed.
- `sh scripts/check-agent-instructions-sync.sh` and `git diff --check` passed.
- `python3 references/Hexalith.Builds/check.py` exited 0 on clean candidate `92f9af9f95360029095dce2706dc8e2c974f9147`. All six .NET unit projects passed with 15 existing conditional skips. Earlier overlapping local runs exceeded the 500 ms first-construction benchmark. Both the full native run and the Builds guard passed on the reviewed candidate. [Builds guard and unit test log](../../../../../TestResults/story-5-27-implementation/review-candidate/builds-candidate.log)
- `prepare-ci.sh` and `run-ci.sh` passed on clean candidate `92f9af9f95360029095dce2706dc8e2c974f9147`. The receipt proves all eight vectors and both independent cases passed. All ten runs used distinct temp directories and recorded genesis Redis backups and five matching participant readbacks. Each confirmed the exact prepared manifest SHA-256. Preparation took 3m 05s and the vector sweep took 20m 29s with two concurrent workers. Full execution took 28m 43s on this host, above the 12–18 minute target. [Full live receipt](../../../../../TestResults/story-5-27-implementation/review-candidate/live-ci/ci-live.json) [Case timings](../../../../../TestResults/story-5-27-implementation/review-candidate/runtime-timings.json)


### Review patch verification (2026-12-05)

- Applied all 27 tracked patches. The wrapper signals all owned process groups before waiting, preserves interruption outcomes and rejects passing receipts with cleanup errors. Bundle preparation publishes atomically, verification rejects malformed or tampered inputs, and CI rechecks the bundle between live phases. The live plan and loopback vector files are unchanged. [Candidate diff](../../../../../TestResults/story-5-27-review-20261204/candidate.diff)
- Disposable candidate `11b2c1037affec93b931ac181285ae4a6d93f689` passed `python3 references/Hexalith.Builds/check.py`, all six Release unit test projects (2,893 passed, 28 conditional skips), a fresh Release restore/build, and instruction sync. [Builds and unit tests](../../../../../TestResults/story-5-27-review-20261204/builds-guard.log)
- `EnrolledModuleCoverageTests` and `check_enrolled.py` passed. Enrollment replayed all 25 approved vectors across eight shapes with `fullV1Accepted: true`. Preflight and xUnit discovery selected eight live vector cases plus the boundary, Projects qualification and smoke cases. The qualified lane retains the existing serial execution setting. Standalone two-worker execution remains covered by the runner tests. [Enrollment receipt](../../../../../TestResults/story-5-27-review-20261204/enrolled/enrolled.json) · [Integration discovery](../../../../../TestResults/story-5-27-review-20261204/topology-discovery.log)
- The Python topology suite passed all 404 tests. It exercised the exact approved plan set and kind/shape refusals, updated key bindings, one-time bundle preparation and tamper refusal, private temp directories, worker limits, fail-fast and SIGTERM handling. The 252 conformance tests and the script suite also passed (207 collected, eight conditional skips). [Topology suite](../../../../../TestResults/story-5-27-review-20261204/topology-tests.log) · [Conformance suite](../../../../../TestResults/story-5-27-review-20261204/conformance-tests.log) · [Script suite](../../../../../TestResults/story-5-27-review-20261204/script-tests.log)
- **Previous native restore blocker.** `bash tools/live-topology/prepare-ci.sh` reached the exact Projects Server restore after validating the pinned Aspire and Dapr binaries and namespaces. The restore exited 1 with `NU1109`. The inherited `Hexalith.Folders.Client` 2.5.0 requires `Hexalith.Commons.UniqueIds` ≥ 3.0.5 and `Hexalith.McpCli.Abstractions` ≥ 5.0.3. The native fixture pins 3.0.4 and 4.0.2 respectively. The same command reproduced both errors on unchanged baseline `1b3776b6f56062794cf282f3d6607274c8a0d27d` before bundle creation or any live case. No pins or audits were changed during that comparison. The follow-up below resolves the local blocker. [Candidate restore](../../../../../TestResults/story-5-27-review-20261204/live-ci/Hexalith.Projects-restore.stdout.txt) · [Baseline restore](../../../../../TestResults/story-5-27-review-20261204/live-baseline/live-ci/Hexalith.Projects-restore.stdout.txt)


### Native fixture follow-up (2026-12-05)

- The private overlay pins the previously qualified Folders Client and Contracts pair at 2.3.2 before importing the shared catalog. The Projects Server audit verified the effective package graph against native EventStore 5.7.1, UniqueIds 3.0.4 and McpCli Abstractions 4.0.2. Production pins and online audit policy are unchanged. [Audited Projects closure](../../../../../TestResults/story-5-27-folders-pin-20261205/final/projects-closure.log)
- The shared-head boundary now checks that a forged bearer gets a 401 at routing-catalog lookup and makes zero submission POSTs. It still checks that rejection leaves persisted state unchanged. The separate Projects qualification now supplies the full v2 connection tuple and retains its exact populated-read, paging and denial checks. [Focused Projects qualification](../../../../../TestResults/story-5-27-folders-pin-20261205/final/focused-projects.log)
- A fresh Release restore/build, instruction sync and the two focused Python preparation tests passed. `prepare-ci.sh` and `run-ci.sh` passed on the same clean disposable candidate `a86ae8bc29086f724ec2147b1c935bdf335cc311`. The local receipt records `fullLiveAccepted: true` for all eight approved vectors and boundary, Projects qualification and smoke. All 11 isolated runs verified the prepared bundle digest, kept separate temp directories and recorded genesis Redis backups with no cleanup error. Hosted CI was not run. [Full local receipt](../../../../../TestResults/story-5-27-folders-pin-20261205/final/live-ci/ci-live.json) · [Candidate workspace patch](../../../../../TestResults/story-5-27-folders-pin-20261205/final/candidate.diff)

### Round 2 verification (2026-12-05)

- Disposable candidate `d29b43a97103ffca095e3db8101a87395c97016f` passed a fresh Release restore/build with warnings as errors, the shared Builds guard and all six unit projects (2,912 passed, 28 conditional skips), instruction sync, and whitespace checks. A linked temporary directory reproduced three AppHost test failures before the test fixture was made portable. All four executable preparation cases passed through the same linked path after the fix. [Candidate diff](../../../../../TestResults/story-5-27-round2-final/candidate.diff) · [Builds guard](../../../../../TestResults/story-5-27-round2-final/builds-guard.log) · [Linked-temp check](../../../../../TestResults/story-5-27-round2-final/symlink-temp-regression.log)
- Enrollment replayed all 25 approved vectors across eight shapes with `fullV1Accepted: true`. Preflight selected exactly eight plans, and xUnit discovery matched all 11 live cases. The topology suite passed 412 tests, Python conformance passed 252, and the script suite passed with 207 collected and eight conditional skips. The matrix audit checked plan selection and kind/shape refusals, both caller keys, prepared and fallback configuration, independent worker temp directories, and fail-fast and SIGTERM outcomes. [Enrollment](../../../../../TestResults/story-5-27-round2-final/enrolled/enrolled.json) · [Live discovery](../../../../../TestResults/story-5-27-round2-final/integration-discovery.json) · [Topology tests](../../../../../TestResults/story-5-27-round2-final/topology-tests.log)
- The initial live preparation stopped when the disposable Projects checkout's `git status --porcelain --untracked-files=normal --ignore-submodules=all` exceeded 10 seconds (exit 124). The retry on the same candidate passed without changing the product timeout, audit policy, or worker count. The 12–18 minute target remains deferred. Preparation took 3m and serial execution took 39m 21s with `fullLiveAccepted: true`. All eight vectors and the independent boundary, Projects qualification, and smoke cases passed. Each isolated case verified the exact sealed manifest, used a distinct private temporary directory, recorded a genesis Redis backup, and proved owned cleanup. Hosted CI was not run. [Initial preparation log](../../../../../TestResults/story-5-27-round2-final/prepare-live.log) · [Live receipt](../../../../../TestResults/story-5-27-round2-live-retry/live-ci/ci-live.json)

### Quick review closeout (2026-12-05)

- Disposable candidate `d7b40d75c24416f4fe58256abfbe39ce60e51241` passed the Release restore/build, shared Builds guard and six unit projects, linked-temp AppHost cases, 25-vector enrollment, topology discovery, instruction sync, and all Python suites. All 413 topology tests ran across five shards, including the reproduced late-SIGTERM acceptance-publication fault. [Check results](../../../../../TestResults/story-5-27-closeout/all-checks.tsv) · [Topology tests](../../../../../TestResults/story-5-27-closeout/topology-tests.log)
- Live preparation passed in 3m 09s and serial execution passed in 36m 39s on that same candidate. All eight vectors and all three independent cases verified the exact sealed manifest, distinct private temporary directories, genesis Redis backups, five matching participant readbacks, and owned cleanup. No hosted CI or performance requalification was performed. [Live receipt](../../../../../TestResults/story-5-27-closeout/live-ci/ci-live.json)

## Migration status reconciliation

The v6 sprint tracker recorded `review` while the source build file said `done`. The approved migration preserves `in-review` without inferring completion. The original build text and tracker remain in the v6 archive.


## Migrated v6 epic acceptance and intent

Epic requirement trace: R11 (FR-20), R16 (NFR-7).

As a McpCli maintainer, I need the blocking live Aspire lane to run in ~12–18 minutes instead of 2h 33m while keeping 100% of Operation Shapes, declared Operation kinds, FR-20 Tenants audit/paging proofs, and all 26 loopback parity vectors covered. McpCli owns `tools/live-topology/` and `tests/Hexalith.McpCli.{AppHost,Integration.Tests}`. [FR-20, NFR-7, AD-16](../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md)

- Trim `tools/live-topology/plans-current/` from 22 plans to the 8 shape- and FR-20-covering plans: Tenants (`tenants.update-tenant`, `tenants.get-tenant-audit`, `tenants.list-tenants`, `tenants.get-tenant`), Parties (`parties.update-party`, `parties.get-party`, `parties.list-parties`), and Projects (`projects.list`). Retain all 26 conformance vectors unchanged in `tools/conformance-vectors/v1/current/modules/` so the 14 de-planned operations continue running in loopback parity. Upgrade `tenants.update-tenant` and `parties.update-party` live vectors/plans to include a caller-supplied idempotency key per AD-16/P6 (closing the Story 5.12 deferred keying follow-up).
- Pre-prepare `PrepareEventStoreDevelopmentOwnerAsync` owner metadata (`tenants` and `projects`) and Platform `CatalogBuilder` output **once** during `tools/live-topology/prepare-ci.sh`, hash-bind the prepared bundle in `preparation.json`, and consume it in `NativeCatalogRuntime.cs` instead of running 2× `dotnet build` + CatalogBuilder inside every isolated test run.
- Add bounded parallel isolated-namespace execution (`--max-workers 2`, default 2 on ≥4-vCPU Linux runners, configurable to 1) in `tools/live-topology/run-vectors.py` — leveraging `run-isolated.py`'s existing `unshare --user --net --pid --mount` isolation — and/or reuse a verified clean isolated topology per module when private state reset and owned cleanup receipts remain verified.
- Update `tools/live-topology/README.md`, `tools/conformance-vectors/v1/README.md`, `README.md`, and `AGENTS.md` (+ byte-identical `CLAUDE.md` and `.github/copilot-instructions.md` via `scripts/check-agent-instructions-sync.sh`). Verify `topology-vector-discovery`, `check_enrolled.py`, preflight, and a full green live CI run on the candidate SHA.
