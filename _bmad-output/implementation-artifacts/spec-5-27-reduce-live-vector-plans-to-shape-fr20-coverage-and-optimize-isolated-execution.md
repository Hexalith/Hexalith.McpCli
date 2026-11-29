---
title: '5.27 Reduce Live Vector Plans to Shape/FR-20 Coverage and Optimize Isolated Execution'
type: 'feature'
created: '2026-11-29'
status: 'ready-for-dev'
story_key: '5-27-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-5-context.md'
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
- `tools/live-topology/README.md`, `tools/conformance-vectors/v1/README.md`, `README.md`, `AGENTS.md` (+ `CLAUDE.md`, `.github/copilot-instructions.md`), `_bmad-output/implementation-artifacts/deferred-work.md` (L1152–1158) -- Update docs, verify sync, close Story 5.12 keying deferral.

## Tasks & Acceptance

**Execution:**
- [ ] `plans-current/` & `current/modules/` -- Trim 22→8 plans, add ULID `idempotencyKey` to `update-tenant`/`update-party`, rebind `approval.json`/`vectorSha256` -- cuts live vectors while closing Story 5.12 keying deferral and keeping 25 loopback vectors.
- [ ] `tests/Hexalith.McpCli.AppHost/{Program.cs,NativeCatalogRuntime.cs}` -- Implement one-shot bundle prep and fail-closed verified bundle loading -- eliminates 2× `dotnet build` + `CatalogBuilder` per run.
- [ ] `tools/live-topology/ci.py` -- Produce, hash-bind, verify, and export `nativeCatalogBundle` via `preparation.json` -- prepares metadata once in `prepare-ci.sh`.
- [ ] `tools/live-topology/{run-isolated.py,run-vectors.py}` -- Isolate per-run `TMPDIR` and add `--max-workers` with atomic receipts, fail-fast, and `SIGTERM` cleanup -- runs 8 vectors in 4 waves without lock stalls.
- [ ] `tools/live-topology/test_*.py` & `NativeCatalogRuntimeTests.cs` -- Update fixtures and add I/O Matrix & guard-removal tests -- blocks regressions.
- [ ] Docs, synced agent instructions, & `deferred-work.md` -- Document 8-plan set, bundle prep, `--max-workers`; run sync check; close Story 5.12 keying entry.

**Acceptance Criteria:**
- Given a clean Release build, when `check_enrolled.py`, `run-vectors.py --preflight-only`, and `Integration.Tests -preEnumerateTheories -list tests` run, then all 25 vectors (26 ops, 8/8 shapes) pass with `fullV1Accepted: true` and live discovery selects exact 8 plans + `boundary` + `smoke`.
- Given `prepare-ci.sh` followed by `run-ci.sh` (or split `run-boundary`/`run-remaining`), when isolated tests execute, then `preparation.json` seals `nativeCatalogBundle`, each isolated run loads verified owners with 0 per-run builds, and `run-vectors.py` runs up to 2 isolated workers concurrently without lock stalls or receipt races.
- Given the completed candidate change, when all unit/conformance/topology suites, `check-agent-instructions-sync.sh`, `Hexalith.Builds/check.py`, and the 8+2 live lane run, then every gate passes (~12–18 min live target).

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- exit 0.
- `dotnet tests/Hexalith.McpCli.Core.Tests/bin/Release/net11.0/Hexalith.McpCli.Core.Tests.dll -class Hexalith.McpCli.Core.Tests.EnrolledModuleCoverageTests` -- 26 ops, 8/8 shapes pass.
- `python3 tools/conformance-vectors/v1/check_enrolled.py --output /tmp/mcpcli-527-enrolled` -- `fullV1Accepted: true`, 25 vectors.
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-527-preflight --preflight-only` & `Integration.Tests.dll -preEnumerateTheories -list tests` -- 8 plans + `boundary` + `smoke`.
- `python3 -m unittest discover -v` across `tools/conformance-vectors/v1`, `tools/live-topology`, `scripts/tests` -- all pass, 0 skipped.
- `sh scripts/check-agent-instructions-sync.sh && python3 references/Hexalith.Builds/check.py` -- exit 0.
- Full live lane (`prepare-ci.sh` + `run-ci.sh` or CI on candidate SHA) -- green 8+2 run.
