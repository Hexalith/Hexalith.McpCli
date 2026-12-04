---
type: epic
title: Maintainers Can Verify and Release v1 Coverage
parent: initiative-mcpcli
covers:
- R20
- R21
- R22
- R23
- R25
- R28
- R29
- R30
sources:
- _bmad-output/initiative-mcpcli/archive-v6/epics.md
companions:
- _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
risk: high
status: done
after:
- epic-agents-can-use-one-generic-mcp-server
---

# Maintainers Can Verify and Release v1 Coverage

## Description

Maintainers can demonstrate that approved Tenants and Parties Operations work through both Heads, have the required first-increment migration inventory and conformance evidence, and release the generic tool with an authoritative rule against new proprietary per-Module MCP servers, plug-ins, and CLIs. Epic 5 owns ecosystem retirement.

## Outcome

First-increment inventories, dependency policy, loopback and live parity proofs, the authoritative freeze rule and the paired v1 release are traceable. Retrospective findings remain visible.

## Requirements

- R1 (parent R1): A Module author can apply the command or query Decoration Attribute to a class or record in a Contracts Library with a required description and the members above.
- R2 (parent R3): A Module author can mark a Contracts Library assembly with the Module marker (members in §5.1).
- R3 (parent R11): Once input binding succeeds, every tool returns structured content with a declared output schema. Tool failures return a structured error. MCP input-binding failures use a JSON-RPC error (addendum §E). Both Heads serialize the same result and error record types. Addendum §G is the exhaustive contract for their field names, nesting, required and optional members, and omission rules; declared schemas and architecture records must conform to it.
- R4 (parent R20): The tool pins only Contracts Libraries that satisfy the dependency allowlist (§4) and exposes every valid decorated Operation in those packages. Tenants and Parties are the required v1 Modules. Section 8.1 records subsequent enrollments. V1 is done when the tool is released and Tenants and Parties are covered end to end. Versioned, maintainer-approved conformance vectors in the owning Module repository cover every Operation Shape in `list_operations`: the combination of kind, Identifier Kind, Wire Type convention, tenant source (exact `platformScope`, Module `fixedTenant`, or public), aggregate-identifier source (property, constant, or none), query projection selector (`projectionType`, `projectionActorType`, or none), and required idempotency key that the Catalog derives from the decorations (AD-16). Per-Operation handler semantics are tested in the owning Module repository. v1 coverage evidence produced under the earlier one-vector-per-Operation rule remains valid. Both Heads execute every vector against the same reset loopback Gateway script and produce equal canonical documents and captured Gateway requests after masking only generated message and correlation identifiers (SM-4); each request also matches the vector's expected inputs. Separately, a blocking Aspire test executes each approved live vector (every approved vector carrying a companion live plan) once against a running EventStore and asserts Gateway acceptance or a returned Query document plus the vector's semantic checks (NFR-7). Every enrolled Module maintains at least one live vector per Operation kind it declares and covers its distinct Operation Shapes and any Module-specific live proofs below (such as Tenants audit filtering and envelope paging), while all approved vectors without companion plans remain covered by out-of-process loopback parity; for a Command live vector, the scenario creates an aggregate in a prerequisite, then submits a second Command to it with a caller-supplied idempotency key and reads the effect back with a postcondition Query. A live Command is not submitted twice merely to compare documents. A follow-on Module must meet the same dependency, parity and live-evidence gates before its coverage is qualified.
- R5 (parent R21): A Legacy Server or Frozen CLI is retired only when each supported operation has an owner-approved McpCli replacement or explicit product withdrawal, with authorization and behavior proven on the selected environment. Gateway-ready Command and Query operations use decorated Contracts; adopted AD-23 assigns confidential UI, explicit withdrawal, named retained local-tooling exemptions or deferral to other classes. Confidential UI, withdrawal and the named exemptions require no new McpCli transport; their independent evidence and retirement gates remain binding. The first versioned migration inventory is a v1 deliverable owned by the McpCli maintainers; ecosystem retirement continues in a successor epic.
- R6 (parent R22): The Hexalith agent instructions (`hexalith-llm-instructions.md` in Hexalith.AI.Tools) state that no new proprietary per-module MCP server, plug-in, or CLI is created; Hexalith.McpCli owns new Hexalith MCP/CLI presentation. Existing proprietary module MCP/CLI implementations are migration compatibility, limited to fixes needed for safety and continuity and listed in the migration plan. Gateway-ready agent Operations are declared in decorated Contracts; other capability classes follow adopted AD-23: confidential UI, explicit withdrawal, named retained local-tooling exemptions or deferral. Confidential UI, withdrawal and those exemptions need no invented McpCli extension; their independent owner and retirement gates remain binding.
- R7 (parent R23): Startup.** On `ubuntu-latest`, the first `CatalogBuilder.Build` in a fresh process must take **500 ms or less**. Load every assembly in the restored production manifest (currently Tenants, Parties and Projects) plus exactly one synthetic `Ulid` sample before starting the clock. Tenants and Parties are the required v1 minimum. The measurement excludes process startup and top-level assembly loading. Cover the alternate Identifier Kind in isolation. `[ASSUMPTION: the 500 ms Catalog budget leaves enough time for client initialization.]`
- R8 (parent R25): Determinism.** See FR-5.
- R9 (parent R28): Portability.** A .NET 11 global tool for Linux, Windows, and macOS with no native dependencies. The EventStore client package carries the Dapr SDK; its size is accepted unless the EventStore owner publishes a gateway-only client package.
- R10 (parent R29): Testability.** The executor is testable with a substituted Gateway client. Out-of-process parity tests drive both Heads through a reset loopback Gateway, while a blocking Aspire test runs each Module's approved companion-plan live vectors (covering every declared Operation kind, distinct Operation Shape, and mandatory Module live proofs) once against EventStore and asserts accepted Commands or returned Query documents plus semantic effects, not only status codes (spine AD-16). Story 5.13 requires a verifiable dependency audit and a passing full Linux lane on the candidate SHA, including every active approved live plan and both independent cases. Windows and macOS product checks must pass on that SHA. Preflight counts identify cases to run. Blocking product CI checks product behavior only (excluding CI-script self-tests), reuses verified pre-prepared fixtures and warm caches, and fails fast on infrastructure, crashed-host, or repeated vector failures (Stories 5.25–5.27). Story 5.20 requires Linux checks to reap their own descendants on timeout or refuse launch if safe supervision is unavailable.
- R11 (parent R30): Description quality.** Every exposed description is understandable by someone who has never seen the code, verified by review of the Catalog dump (SM-5); a lint rejects a description equal to the humanized type name (SM-C4).

## Constraints

- **Dependency allowlist.** Direct production package references are limited to the first-party Decoration Package, `Hexalith.EventStore.Client`, the exposed Modules' `*.Contracts` packages, and the named pinned Stack packages. The allowed transitive baseline is the exact locked closure of the pinned EventStore client, `Hexalith.EventStore.Contracts`, and Stack packages; it includes the client's Dapr and Microsoft dependencies and the Contracts closure's `Hexalith.Commons.UniqueIds` and `ByteAether.Ulid`. An exposed Contracts Library may add its own identity and reference the dependency-free Decoration Package, but may add no other package identity outside that baseline. A CI test over restored assets enforces the direct references, approved baseline identities and versions, Module Contracts closure, no additional Module or Hexalith package, and no framework reference beyond `Microsoft.NETCore.App` (FR-20). Adding an external package outside this policy is a PRD change. The tool package never references an aggregate, projection, handler, client, or server project of any Module. Test projects may add the EventStore testing and Aspire composition packages the architecture names, plus one synthetic sample Contracts Library (the sample Module) never referenced by the tool package.
- **Zero module-specific code.** Production source types, branches, hand-authored scan lists and runtime configuration must stay module-independent. Test fixtures may name Modules. Pinned Contracts `PackageReference` entries and scan metadata generated from the restored dependency graph are permitted because they are the declarative enrollment mechanism (FR-5, FR-20).
- **Cost.** No hosted infrastructure in v1.

## Done when

- First-increment inventories, dependency policy, loopback and live parity proofs, the authoritative freeze rule and the paired v1 release are traceable. Retrospective findings remain visible.

## References

- parent — _bmad-output/initiative-mcpcli/initiative-mcpcli.md
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
- original v6 Epic 4 — _bmad-output/initiative-mcpcli/archive-v6/epics.md

## Notes

Retrospective: _bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/epic-maintainers-can-verify-and-release-v1-coverage-retrospective.md

For Stories 4.1–4.5, each inventory row has the ecosystem disposition `replace`, `withdraw`, or `defer`. The existing first-increment coverage field remains `include` or `exclude`: `include` requires a gateway-ready `replace` row, and `exclude` requires an approved `withdraw` or `defer` row. Exclusion from v1 never means automatic retirement.
