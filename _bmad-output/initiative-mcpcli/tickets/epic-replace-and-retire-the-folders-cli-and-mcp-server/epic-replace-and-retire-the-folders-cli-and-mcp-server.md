---
type: epic
title: Replace and Retire the Folders CLI and MCP Server
parent: initiative-mcpcli
covers:
- R20
- R21
- R26
- R27
- R29
sources:
- _bmad-output/initiative-mcpcli/archive-v6/epics.md
companions:
- _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
risk: high
---

# Replace and Retire the Folders CLI and MCP Server

## Description

Operators and agents reach owner-approved eligible Folders operations through McpCli's two heads; restricted K12 behavior remains confidential UI and deferred behavior retains its gates. The frozen `Hexalith.Folders.Cli` and `Hexalith.Folders.Mcp` retire with verified replacement evidence. McpCli enrolls the exact decorated Folders Contracts release, proves shared-head parity and safety on a selected environment, verifies the deletion that Folders performs, and records it in the migration plan.

## Outcome

Folders enrollment and dual-head parity qualify, owner retirement is verified, and the migration plan records the outcome with upstream and Epic 5 prerequisites visible.

## Requirements

- R1 (parent R5): The tool builds the Catalog at startup from the Contracts Libraries compiled into it; the assembly list is generated at build time from the package references flagged `HexalithContracts="true"` and never hand-maintained, and assemblies are never loaded from a folder.
- R2 (parent R16): The executor generates a message identifier per call, passes through a caller-supplied idempotency key without inventing one, resolves the Tenant, the Actor, and the aggregate identifier, and for Commands passes a caller-supplied correlation identifier and allowed extensions through. When the caller omits the optional command correlation identifier, the resolved correlation identifier is the generated message identifier; the executor never generates a second identifier for correlation.
- R3 (parent R18): Profile creation accepts private terminal or redirected stdin input with `--token-input prompt|stdin`. `config profile rotate-token NAME` accepts the same modes and updates only the credential in the locked transaction. Both Heads require HTTPS for bearer tokens unless the Gateway URL uses a loopback IP address.
- R4 (parent R20): The tool pins only Contracts Libraries that satisfy the dependency allowlist (§4) and exposes every valid decorated Operation in those packages. Tenants and Parties are the required v1 Modules. Section 8.1 records subsequent enrollments. V1 is done when the tool is released and Tenants and Parties are covered end to end. Versioned, maintainer-approved conformance vectors in the owning Module repository cover every Operation Shape in `list_operations`: the combination of kind, Identifier Kind, Wire Type convention, tenant source (exact `platformScope`, Module `fixedTenant`, or public), aggregate-identifier source (property, constant, or none), query projection selector (`projectionType`, `projectionActorType`, or none), and required idempotency key that the Catalog derives from the decorations (AD-16). Per-Operation handler semantics are tested in the owning Module repository. v1 coverage evidence produced under the earlier one-vector-per-Operation rule remains valid. Both Heads execute every vector against the same reset loopback Gateway script and produce equal canonical documents and captured Gateway requests after masking only generated message and correlation identifiers (SM-4); each request also matches the vector's expected inputs. Separately, a blocking Aspire test executes each approved live vector (every approved vector carrying a companion live plan) once against a running EventStore and asserts Gateway acceptance or a returned Query document plus the vector's semantic checks (NFR-7). Every enrolled Module maintains at least one live vector per Operation kind it declares and covers its distinct Operation Shapes and any Module-specific live proofs below (such as Tenants audit filtering and envelope paging), while all approved vectors without companion plans remain covered by out-of-process loopback parity; for a Command live vector, the scenario creates an aggregate in a prerequisite, then submits a second Command to it with a caller-supplied idempotency key and reads the effect back with a postcondition Query. A live Command is not submitted twice merely to compare documents. A follow-on Module must meet the same dependency, parity and live-evidence gates before its coverage is qualified.
- R5 (parent R21): A Legacy Server or Frozen CLI is retired only when each supported operation has an owner-approved McpCli replacement or explicit product withdrawal, with authorization and behavior proven on the selected environment. Gateway-ready Command and Query operations use decorated Contracts; adopted AD-23 assigns confidential UI, explicit withdrawal, named retained local-tooling exemptions or deferral to other classes. Confidential UI, withdrawal and the named exemptions require no new McpCli transport; their independent evidence and retirement gates remain binding. The first versioned migration inventory is a v1 deliverable owned by the McpCli maintainers; ecosystem retirement continues in a successor epic.
- R6 (parent R22): The Hexalith agent instructions (`hexalith-llm-instructions.md` in Hexalith.AI.Tools) state that no new proprietary per-module MCP server, plug-in, or CLI is created; Hexalith.McpCli owns new Hexalith MCP/CLI presentation. Existing proprietary module MCP/CLI implementations are migration compatibility, limited to fixes needed for safety and continuity and listed in the migration plan. Gateway-ready agent Operations are declared in decorated Contracts; other capability classes follow adopted AD-23: confidential UI, explicit withdrawal, named retained local-tooling exemptions or deferral. Confidential UI, withdrawal and those exemptions need no invented McpCli extension; their independent owner and retirement gates remain binding.
- R7 (parent R26): Channel discipline.** See FR-10; logs use source-generated `LoggerMessage` methods.
- R8 (parent R27): Secrets.** See FR-18.
- R9 (parent R29): Testability.** The executor is testable with a substituted Gateway client. Out-of-process parity tests drive both Heads through a reset loopback Gateway, while a blocking Aspire test runs each Module's approved companion-plan live vectors (covering every declared Operation kind, distinct Operation Shape, and mandatory Module live proofs) once against EventStore and asserts accepted Commands or returned Query documents plus semantic effects, not only status codes (spine AD-16). Story 5.13 requires a verifiable dependency audit and a passing full Linux lane on the candidate SHA, including every active approved live plan and both independent cases. Windows and macOS product checks must pass on that SHA. Preflight counts identify cases to run. Blocking product CI checks product behavior only (excluding CI-script self-tests), reuses verified pre-prepared fixtures and warm caches, and fails fast on infrastructure, crashed-host, or repeated vector failures (Stories 5.25–5.27). Story 5.20 requires Linux checks to reap their own descendants on timeout or refuse launch if safe supervision is unavailable.

## Constraints

- **Dependency allowlist.** Direct production package references are limited to the first-party Decoration Package, `Hexalith.EventStore.Client`, the exposed Modules' `*.Contracts` packages, and the named pinned Stack packages. The allowed transitive baseline is the exact locked closure of the pinned EventStore client, `Hexalith.EventStore.Contracts`, and Stack packages; it includes the client's Dapr and Microsoft dependencies and the Contracts closure's `Hexalith.Commons.UniqueIds` and `ByteAether.Ulid`. An exposed Contracts Library may add its own identity and reference the dependency-free Decoration Package, but may add no other package identity outside that baseline. A CI test over restored assets enforces the direct references, approved baseline identities and versions, Module Contracts closure, no additional Module or Hexalith package, and no framework reference beyond `Microsoft.NETCore.App` (FR-20). Adding an external package outside this policy is a PRD change. The tool package never references an aggregate, projection, handler, client, or server project of any Module. Test projects may add the EventStore testing and Aspire composition packages the architecture names, plus one synthetic sample Contracts Library (the sample Module) never referenced by the tool package.
- **Zero module-specific code.** Production source types, branches, hand-authored scan lists and runtime configuration must stay module-independent. Test fixtures may name Modules. Pinned Contracts `PackageReference` entries and scan metadata generated from the restored dependency graph are permitted because they are the declarative enrollment mechanism (FR-5, FR-20).

## Done when

- Folders enrollment and dual-head parity qualify, owner retirement is verified, and the migration plan records the outcome with upstream and Epic 5 prerequisites visible.

## References

- parent — _bmad-output/initiative-mcpcli/initiative-mcpcli.md
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
- original v6 Epic 6 — _bmad-output/initiative-mcpcli/archive-v6/epics.md

## Notes

- Decision (2026-12-07): Keep Story 6.1 blocked after the 2026-12-07 `Hexalith.Folders` upstream recheck (`v2.6.2` aligns on `Hexalith.EventStore.Contracts 6.0.0`, removes K12 command decorations, and adds a container helper, but Folders Stories 5.13–5.14 remain `built` and unreleased past `v2.6.2`, and `mcpcli-folders-upstream-handoff.md` remains `No-go` on connected K12 discovery, C04/C05/C13/Q13/Q35 and 11 Queries, selected Gateway/container startup proof, and `testPackages` closure review). Hold new feature epics while Folders clears upstream blockers, and queue two standalone hardening tickets in `_bmad-output/backlog/` to protect upcoming Epic 6 conformance and live runs.
- Decision (2026-12-08): Keep Story 6.1 blocked after the 2026-12-08 `Hexalith.Folders` upstream recheck (`main` `b437781c` merged Story 5.13/5.14 hardening PRs `#27`–`#28`, but `v2.6.2` remains the latest GitHub and NuGet release, Stories 5.13–5.14 remain `built`, and `docs/operations/mcpcli-folders-upstream-handoff.md` remains `No-go` since 2026-12-04). Mark both merged backlog hardening stories done.
- Decision (2026-12-12): Keep Story 6.1 blocked after the 2026-12-12 `Hexalith.Folders` upstream recheck (`main` `976c8abc` merged Story 12.7 PRs `#29`–`#31` and two `Hexalith.CiCd` updates, but `v2.6.2` (2026-12-06) remains the latest GitHub release, Stories 5.13–5.14 remain unreleased, and `docs/operations/mcpcli-folders-upstream-handoff.md` remains `No-go` unchanged since `636cb972` on 2026-12-04). Mark merged Backlog 3 (`story-amend-proprietary-surfaces-census-for-synced-submodules.md`, PR `#15` / `70bb11fe`) done.
- Decision (2026-12-13): Keep Story 6.1 blocked after the 2026-12-13 `Hexalith.Folders` upstream recheck (`main` `98bd1bed` merged Story 12.6, Dependabot `hexalith.builds.module.cli-6.16.0`, and two `Hexalith.CiCd` updates with zero open PRs, but `v2.6.2` (2026-12-06) remains the latest GitHub and NuGet release for `Hexalith.Folders.Contracts` and `Hexalith.Folders.Aspire`, Stories 5.13–5.14 remain unreleased, and `docs/operations/mcpcli-folders-upstream-handoff.md` remains `No-go` unchanged since `636cb972` on 2026-12-04). Mark merged Backlog 4 (`c5e716d2`/`2814add1`), Backlog 5 (PR `#16` / `76a56a04`), and Backlog 6 (PR `#17` / `930581b5`) done.
