---
title: '5.21 Qualify populated Projects reads and access denial'
type: feature
created: '2026-12-01'
status: done
baseline_commit: 'dc0bb3c5fee0db6372f64c9dffa8bdf23cbff20f'
route: 'dispatch'
review_loop_iteration: 0
story_key: '5-21-qualify-populated-projects-reads-and-access-denial'
context: []
ticket: 21
baseline_revision: dc0bb3c5fee0db6372f64c9dffa8bdf23cbff20f
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Enrolled `Hexalith.Projects.Contracts` (`2.1.0`, `ListProjectsV2Query` Envelope paging) only has live proof for an empty `Unavailable` `projects.list` response; populated paged reads, authorized detail reads, and insufficient-permission denials across CLI and MCP remain unqualified under DW-82, while docs and the deferred ledger still cite the superseded v1 Payload paging conflict.

**Approach:** Extend the isolated native live harness to seed controlled synthetic Projects records via EventStore commands, prove populated ordered paging, authorized detail reads, and insufficient-permission denials with zero protected-data leakage through both CLI and stdio MCP while keeping the existing empty/`Unavailable` vector unchanged, and record redacted DW-82 evidence and AD-20 reconciliation.

## Boundaries & Constraints

**Always:**
- Execute every read and denial through the generic `hexalith` CLI and stdio MCP server against the real EventStore Gateway (`POST /api/v1/queries`) with head parity.
- Record the exact Projects host revision, enrolled Contracts version (`2.1.0`), test identity roles/claims, synthetic seed IDs, and redacted live evidence under DW-82.
- Retain `list.vector.json` and `plans-current/projects.list.json` as the existing empty/`Unavailable` live case.
- Keep DW-82 read qualification distinct from legacy `PS08`/`PS09` retirement gates.

**Never:**
- Add Projects-specific code to `src/` or bypass the EventStore Gateway.
- Edit immutable `projects-migration-inventory-v2.1.0.md` or `Hexalith.CiCd`-owned `.github/workflows/**` / `.github/hexalith-ci.json`.
- Claim `PS08`/`PS09` retirement or record an unapproved owner verdict.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Empty / Unavailable baseline | Unpopulated `tenant-a`; `projects.list` (`pageSize: 50`) via `plans-current/projects.list.json` | HTTP 200; `items: []`, `snapshot.responseState: "Unavailable"`, `Enumeration: Unavailable`, `paging.pageSize: 50`; CLI == MCP | N/A |
| Populated list page 1 | Seeded folder-bound `project-a`, `project-b` in `tenant-a`; `projects.list` (`--page-size 1`) | HTTP 200; `items` = `["project-a"]`, `snapshot.responseState: "Complete"`, `Enumeration: Current`, `paging: { pageSize: 1, nextCursor: <nonempty>, hasMore: true }`; CLI == MCP | N/A |
| Populated cursor page | Same state; `projects.list` (`--page-size 1 --cursor <nextCursor>`) | HTTP 200; `items` = `["project-b"]`, `snapshot.responseState: "Complete"`, `paging: { pageSize: 1, hasMore: false }` (no `nextCursor`); CLI == MCP | N/A |
| Authorized detail read | Seeded `project-a`; `projects.describe` (`--aggregate-id project-a`) with `{}` and `{"inspectDescriptiveMetadata": true}` | HTTP 200; `projectId: "project-a"`, `lifecycleState: "Active"`, `Project`/`Setup`/`Authorization` `Current`; `{}` omits `name`/`description`; inspected returns synthetic `name`/`description`; CLI == MCP | N/A |
| Gateway permission denial | Caller on `tenant-a`/`projects` missing `query:read` calling `projects.list` and `projects.describe` | CLI exit 2, MCP `isError: true`; 1 Gateway call; zero protected IDs/names/descriptions in any channel | `gateway_error`, `status: 403`, `reason: "insufficient_permission"` |
| Owner permission / safe denial | Caller with `query:read`+`projects:list` missing `projects:read` (on `describe`), missing `projects:inspect_descriptive_metadata` (on inspection), or nonmember | CLI exit 2, MCP `isError: true`; zero protected fields leaked | `gateway_error`, `status: 404`, `reason: "projection_missing"` |

## Decisions

- **Host pin & Folders scope:** Qualify against the currently pinned `Hexalith.Projects` host `e2490842fffba312e1d6caf13cc883ce4e828bde` (`v2.1.0`) in the existing 5-resource native AppHost (`eventstore`, `tenants`, `parties`, `projects`, `projects-workers`). Accept `Folder: Unavailable` on per-project detail snapshots while proving `Project`/`Setup`/`Authorization: Current` on `projects.describe` and `Enumeration: Current` (`Complete`) on `projects.list`.
- **Live-lane placement:** Register `ProjectsReadQualificationTests.QualifiesPopulatedReadsAndAccessDenial` as a dedicated isolated `POST_VECTOR_CASES` entry (`projects-qualification`) in `tools/live-topology/ci.py` so it runs with fresh Redis in `ci.py run-remaining` and `ci.py run` without touching `run-boundary`'s budget or Parties namespace.
- **DW-82 verdict & reconciliation:** Write redacted live qualification evidence to `_bmad-output/implementation-artifacts/evidence/story-5-21/dw-82-qualification.json`, close `deferred-work.md:1359`, and update `docs/release/migration-status.md:29` and `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:208` for adopted `2.1.0` Envelope paging. Record the owners' DW-82 verdict as **Qualified (non-retirement)** once the live run passes and the human confirms at review, keeping `PS08`/`PS09` retirement gates separate and open.

</frozen-after-approval>

## Code Map

- `tests/Hexalith.McpCli.AppHost/Program.cs:163-166` -- Add `Authentication__QueryAuthority__RequiredQueries__projects__1 = "Hexalith.Projects.Queries.GetProject.v1"` beside `__0` (`ListProjects.v2`).
- `tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs:107-122` -- Extend `CreateProjectsListIdentity()` with scoped Projects JWT helpers (UI seeder, list+describe+inspect reader, Gateway-denied, owner-denied).
- `tests/Hexalith.McpCli.Integration.Tests/NativeProjectsListSetup.cs:17-82` -- Reuse tenant + `TenantReader` setup pattern for seeding `project-a` and `project-b`.
- `tests/Hexalith.McpCli.Integration.Tests/BoundaryHeads.cs:15-146`, `LiveGatewayForwarder.cs` -- Reuse CLI/MCP dual-head invocation and parity/refusal assertions.
- `tools/live-topology/ci.py:760-780,1292-1299,1499-1511`, `fixtures/ci_runners.py`, `test_ci.py`, `README.md` -- Register and test the `projects-qualification` `POST_VECTOR_CASES` entry.
- `tools/conformance-vectors/v1/current/modules/Hexalith.Projects.Contracts/list.vector.json`, `tools/live-topology/plans-current/projects.list.json` -- **Do not modify** (keeps empty/`Unavailable` baseline and 8-plan set).
- `_bmad-output/implementation-artifacts/deferred-work.md:1359-1369`, `docs/release/migration-status.md:29`, `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:208` -- Reconcile adopted `2.1.0` Envelope paging and DW-82 state.

## Tasks & Acceptance

**Execution:**
- [x] `tests/Hexalith.McpCli.AppHost/Program.cs` -- Add `GetProject.v1` to `Authentication__QueryAuthority__RequiredQueries__projects` -- Enables Gateway signed `QueryCallerAuthority` for `projects.describe`.
- [x] `tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs` -- Add least-privilege Projects JWT builders (UI seeder, authorized reader, Gateway-denied, owner-denied) -- Makes tested roles/permissions explicit.
- [x] `tests/Hexalith.McpCli.Integration.Tests/NativeProjectsQualificationSetup.cs` -- Seed `tenant-a`, reader membership, and folder-bound `project-a` + `project-b` via UI-surface `CreateProject` + `SetProjectFolder` commands, then wait for `project-reads` projection -- Produces non-quarantined synthetic state without Folders.
- [x] `tests/Hexalith.McpCli.Integration.Tests/ProjectsReadQualificationTests.cs` -- Exercise all populated list/cursor, detail, and 403/404 denial scenarios across CLI and stdio MCP via `LiveGatewayForwarder` + `BoundaryHeads`, asserting parity and zero protected-data leakage -- Proves the I/O Matrix end-to-end.
- [x] `tools/live-topology/ci.py`, `tools/live-topology/fixtures/ci_runners.py`, `tools/live-topology/test_ci.py`, `tools/live-topology/README.md` -- Register `projects-qualification` (`ProjectsReadQualificationTests.QualifiesPopulatedReadsAndAccessDenial`) in `POST_VECTOR_CASES` and update runner/discovery tests and docs -- Keeps `integration-discovery`, budgets, and CI runner tests green.
- [x] `_bmad-output/implementation-artifacts/evidence/story-5-21/dw-82-qualification.json`, `_bmad-output/initiative-mcpcli/deferred-work.md`, `docs/release/migration-status.md`, `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` -- Record redacted DW-82 evidence and **Qualified (non-retirement)** verdict (pending human review confirmation), close the Story 5.9 paging deferral at `deferred-work.md:1359`, and update `migration-status.md:29` and `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:208` -- Reconciles AD-20 and DW-82 records.

**Acceptance Criteria:**
- Given the isolated native topology with `Hexalith.Projects.Contracts` `2.1.0`, when the qualification suite runs through CLI and stdio MCP, then every I/O Matrix row passes with identical canonical CLI/MCP results and zero protected project fields in denial outputs.
- Given the untouched `projects.list` companion plan, when `run-vectors.py` runs `projects.list`, then the empty/`Unavailable` baseline still passes.
- Given completed live evidence, when inspecting DW-82 artifacts and `docs/release/migration-status.md`, then host revision, Contracts `2.1.0`, roles, synthetic IDs, AD-20 Envelope paging resolution, and non-retirement status of `PS08`/`PS09` are accurately recorded with no unredacted tokens.

## Implementation Notes

- **Command status scope header:** `NativeProjectsQualificationSetup` polls `GET /api/v1/commands/status/{messageId}` with a dedicated `HttpClient` carrying `X-Hexalith-Tenant: tenant-a` (as required by EventStore `5.7.1` `CommandStatusController.TryResolveExplicitStatusScope`) so `CreateProject` completes before `SetProjectFolder` is submitted for each synthetic aggregate (`project-a`, `project-b`).
- **Owner safe-denial wire literal:** EventStore `5.7.1` `QueryProblemReasonCodes.ProjectionMissing` emits the exact wire literal `"query_projection_missing"` on HTTP `404` owner safe-denial responses (`ProjectReadQueryExecutor.DenyAsync` -> `HandlerAwareQueryRouter` -> `QueryNotFoundExceptionHandler`). `ProjectsReadQualificationTests` asserts `QueryProblemReasonCodes.ProjectionMissing` directly.
- **`POST_VECTOR_CASES` ordering & budget:** Registered `projects-qualification` ahead of `smoke` in `tools/live-topology/ci.py` `POST_VECTOR_CASES`. `RUN_TIMEOUT_SECONDS` (13800s) and `RUN_REMAINING_TIMEOUT_SECONDS` (12840s) remain balanced (`10320s` vector budget in both standalone `run` and split `run-remaining`), and `run-boundary` is untouched.
- **Immutable artifacts preserved:** `tools/conformance-vectors/v1/current/modules/Hexalith.Projects.Contracts/list.vector.json`, `tools/live-topology/plans-current/projects.list.json`, `_bmad-output/implementation-artifacts/projects-migration-inventory-v2.1.0.md`, `.github/workflows/**`, and `.github/hexalith-ci.json` were not modified.

## Spec Change Log

## Review Triage Log

- [VG-1] `high` (patch) — Confirmed via `python3 scripts/scan-evidence-secrets.py _bmad-output/implementation-artifacts/evidence/story-5-21`: exit code 1 (`secrets-detected`, `redaction-required`) because `"bearer credentials"` in `dw-82-qualification.json:77` matches `_BEARER` in `scripts/evidence_redaction.py:37`.
- [BH-1] `false` (reject) — Disproved by approved spec Decision 3 and Task 6: the human explicitly approved recording `Qualified (non-retirement)` marked `pending-human-review` / `pending human review confirmation` ahead of final review confirmation.
- [BH-2] `medium` (patch) — Confirmed in `ProjectsReadQualificationTests.cs` (`InvokeSingleQueryAsync`): outgoing `forwarder.Requests[^1].Body` is never inspected despite `dw-82-qualification.json` claiming `envelopeOnlyVerified: true`.
- [BH-3] `medium` (patch) — Confirmed in `_bmad-output/implementation-artifacts/evidence/story-5-21/`: no `scripts/scan-evidence-secrets.py` receipt binds the committed evidence packet under `mcpcli-evidence-redaction/v1`.
- [BH-4] `medium` (patch) — Confirmed in `dw-82-qualification.json` and `ProjectsReadQualificationTests.cs:183-267`: committed JSON omits `responseState` on describe cases, `tenantMembershipRole` on member denial identities, and live-run receipt/XML digests, while `ProjectsReadQualificationTests` hardcodes `contractsVersion = "2.1.0"` and uses divergent keys (`parties.packageVersion` omission is accurate because Parties is source-built in `native-runtime-current.json`).
- [BH-5] `medium` (patch) — Confirmed in `ProjectsReadQualificationTests.cs:183-186`: silently skips writing `projects-qualification-result.json` when `MCPCLI_LIVE_OUTPUT` is unset/blank unlike `SharedHeadBoundaryTests.cs:151` (`ci.py` `redact_generation` excluding `*.json` is pre-existing and shared with `boundary-result.json`).
- [BH-6] `medium` (patch) — Confirmed at `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:423` (contradicts line 208 by still calling DW-82 open) and `README.md:584` (still says native live qualification remains DW-82); `migration-status.md:10` is the historical 2026-11-22 plan-1.3.0 assessment and `../../../archive-v6/sprint-status.yaml` syncs to `done` at Step 5.
- [BH-7] `medium` (patch) — Confirmed in `NativeProjectsQualificationSetup.cs`: `IsProjectDetailReady` omits component freshness (`Project`/`Setup`/`Authorization: Current`, `Folder: Unavailable`), `IsPopulatedListReady` omits `Enumeration: Current`, and `WaitForQueryAsync` discards the last observed status/error on timeout.
- [BH-8] `medium` (patch) — Confirmed in `tests/Hexalith.McpCli.Manifest.Tests/`: no fast non-live test protects `Authentication__QueryAuthority__RequiredQueries__projects__1`, the six new Projects JWT builders in `AspireTopologyFixture`, or `ProjectsReadQualificationTests` in `TopologyFixtureLaunchTests`.
- [BH-9] `medium` (patch) — Confirmed in `ProjectsReadQualificationTests.cs`: `IsError.ShouldNotBe(true)` permits `null` instead of `ShouldBe(false)`, `root.tenant`/`paging.offset` absence/`projects.describe` `paging` absence & `snapshot.responseState` & non-empty denial `detail` are unchecked, and raw `forwarder.Responses[^1].Body` is not scanned for `ProtectedValues`.
- [BH-10] `medium` (patch) — Confirmed in `ProjectsReadQualificationTests.cs`: missing positive controls proving `listOnlyToken` succeeds on `projects.list` (`{}`) and `readWithoutInspectToken` succeeds on `projects.describe` (`{}`), and `projects.describe` for `project-a` does not assert absence of `project-b` markers.
- [BH-11] `medium` (patch) — Confirmed in `AspireTopologyFixture.cs:157` and `ProjectsReadQualificationTests.cs:54-58`: all five JWTs are minted once up front with 300s expiry across 22+ sequential subprocesses inside a 960s case budget.
- [BH-12] `medium` (patch) — Confirmed in `tools/live-topology/ci.py:1748,1803` (`not report.get('smoke')` misattributes post-vector failures when `projects-qualification` throws) and `tools/live-topology/test_ci.py` (missing `run-remaining` split-phase test for `projects-qualification` failures).
- [BH-13] `false` (reject) — EventStore `5.7.1` `QueryProblemReasonCodes.ProjectionMissing` genuinely emits `"query_projection_missing"` on the wire (verified live); the code correctly asserts the constant, the exact wire literal is documented in `Implementation Notes` and `dw-82-qualification.json`, and findings whose fix edits the build spec are rejected.
- [ECH-1] `medium` (patch) — Confirmed (same root cause as BH-11): 300s up-front JWT lifetime across 22+ sequential subprocesses risks mid-test 401 expiry.
- [ECH-2] `medium` (patch) — Confirmed (same root cause as BH-7): `IsProjectDetailReady` does not check `Project`/`Setup`/`Authorization: Current`.
- [ECH-3] `low` (patch) — Confirmed in `NativeProjectsQualificationSetup.cs:178-199`: readiness predicates do not check `JsonValueKind` before `TryGetProperty`/`GetProperty`/`GetString`.
- [ECH-4] `medium` (patch) — Confirmed in `ProjectsReadQualificationTests.cs:322-323` and `LiveGatewayForwarder.cs:64-66`: `InvokeSingleQueryAsync` reads `forwarder.Responses[^1]` without asserting `forwarder.Responses.Count == beforeResponses + 1`.
- [ECH-5] `low` (patch) — Confirmed in `ProjectsReadQualificationTests.cs:470-476`: `AssertDenialDocument` copies `retryable`/`clientAction`/`retryAfter` without excluding JSON `null`, whereas `OperationError` omits null fields.
- [ECH-6] `low` (patch) — Confirmed in `ProjectsReadQualificationTests.cs:183-186`: missing `Directory.CreateDirectory(output)` before writing `projects-qualification-result.json`.
- [ECH-7] `medium` (patch) — Confirmed (same root cause as BH-12): `ci.py:1748,1803` misattributes post-vector failure to `independent smoke failed` if `projects-qualification` raises after vector failure.

## Design Notes

- **Folder-bound seeding without Folders:** `ProjectReadQueryExecutor.IsQuarantined` hides `Active` projects lacking `{ ReferenceState: Included, FolderId != null }`. `ProjectsDomainProcessor.ProcessSetProjectFolder` is a pure aggregate handler (no Folders HTTP call), so UI-surface `CreateProject` + `SetProjectFolder` seeds non-quarantined projects yielding `Enumeration: Current` (`Complete`) on `projects.list` and populated HTTP 200 detail on `projects.describe`.
- **Two denial layers:** Missing `query:read` triggers Gateway `ClaimsRbacValidator` HTTP `403` (`insufficient_permission`). Missing Projects-level `projects:read`, `projects:inspect_descriptive_metadata`, or tenant membership triggers `ProjectReadQueryExecutor.DenyAsync` safe denial (Gateway HTTP `404`, `projection_missing`).

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- expected: 0 warnings, 0 errors.
- `dotnet build tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj --configuration Release -warnaserror` -- expected: clean build.
- `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` -- expected: all pass.
- `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only` -- expected: preflight passes (8 plans unchanged).
- `ASPIRE_EVIDENCE_PATH=/tmp/mcpcli-story-5-21 bash tools/live-topology/prepare-ci.sh` + isolated live execution of `ProjectsReadQualificationTests` and `projects.list` -- expected: all scenarios pass with clean redacted receipts.
- `python3 references/Hexalith.Builds/check.py` -- expected: passes.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R11 (FR-20), R12 (FR-21).

As the Projects owner, I need evidence for the data and access behavior of the enrolled read surface. Track native host qualification through DW-82. The Projects and environment owners supply a suitable host and controlled seed data. McpCli supplies the two heads and generic harness.

- Record the host revision, enrolled Contracts version (2.0.0 at baseline), test identity roles and synthetic seed IDs. Resolve the Payload versus Envelope paging contract with Projects and EventStore under AD-20 and the Story 5.9 deferral. Test against the agreed contract.
- Prove a populated list and a subsequent cursor page through CLI and MCP, checking expected IDs, order and page boundaries. Exercise an authorized populated detail read, the insufficient-permission response with no protected data, and the existing empty or Unavailable case.
- Record live evidence and the owners' verdict under DW-82. Keep qualification and any later decision to retire a legacy Projects surface distinct. Use the existing generic execution path.
