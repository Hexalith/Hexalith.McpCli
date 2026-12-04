---
type: epic
title: Module Authors Can Publish Discoverable Operations
parent: initiative-mcpcli
covers:
- R1
- R2
- R3
- R4
- R5
- R6
- R7
- R8
- R20
- R25
- R29
- R30
sources:
- _bmad-output/initiative-mcpcli/archive-v6/epics.md
companions:
- _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
risk: medium
status: done
---

# Module Authors Can Publish Discoverable Operations

## Description

A Module author can ship a decorated Contracts Library and verify that its Commands and Queries enter a deterministic Catalog with accurate routing, Schemas, descriptions, and diagnostics.

## Outcome

Module authors can declare and diagnose operations, deterministic discovery and schema work, and the vector authoring contract is proven.

## Requirements

- R1 (parent R1): A Module author can apply the command or query Decoration Attribute to a class or record in a Contracts Library with a required description and the members above.
- R2 (parent R2): For each Routing Value, the Catalog uses the contract interface when the interface defines that field, else the attribute member, else the marker's `wireTypeConvention` for the Wire Type.
- R3 (parent R3): A Module author can mark a Contracts Library assembly with the Module marker (members in §5.1).
- R4 (parent R4): Every property carrying `System.ComponentModel.Description` gets a `description` in the Schema, and `describe --lint` on the CLI reports the description and property gaps of one Operation.
- R5 (parent R5): The tool builds the Catalog at startup from the Contracts Libraries compiled into it; the assembly list is generated at build time from the package references flagged `HexalithContracts="true"` and never hand-maintained, and assemblies are never loaded from a folder.
- R6 (parent R6): Every decorated type or Module the Catalog cannot expose as declared is reported once on stderr with its name, a category, and a severity, and the tool continues. Diagnostics never change an exit code (FR-14) unless `--strict` is set, in which case any diagnostic, warnings included, ends the verbs that build the Catalog with exit 2 and `code: catalog_invalid` before any result.
- R7 (parent R7): The Catalog derives from the Operation type a Schema that includes every settable or constructor-bound property and rejects unknown properties.
- R8 (parent R8): Each Operation's name part is the type name in kebab-case with a trailing `Command` or `Query` removed, unless the attribute `name` member overrides it.
- R9 (parent R20): The tool pins only Contracts Libraries that satisfy the dependency allowlist (§4) and exposes every valid decorated Operation in those packages. Tenants and Parties are the required v1 Modules. Section 8.1 records subsequent enrollments. V1 is done when the tool is released and Tenants and Parties are covered end to end. Versioned, maintainer-approved conformance vectors in the owning Module repository cover every Operation Shape in `list_operations`: the combination of kind, Identifier Kind, Wire Type convention, tenant source (exact `platformScope`, Module `fixedTenant`, or public), aggregate-identifier source (property, constant, or none), query projection selector (`projectionType`, `projectionActorType`, or none), and required idempotency key that the Catalog derives from the decorations (AD-16). Per-Operation handler semantics are tested in the owning Module repository. v1 coverage evidence produced under the earlier one-vector-per-Operation rule remains valid. Both Heads execute every vector against the same reset loopback Gateway script and produce equal canonical documents and captured Gateway requests after masking only generated message and correlation identifiers (SM-4); each request also matches the vector's expected inputs. Separately, a blocking Aspire test executes each approved live vector (every approved vector carrying a companion live plan) once against a running EventStore and asserts Gateway acceptance or a returned Query document plus the vector's semantic checks (NFR-7). Every enrolled Module maintains at least one live vector per Operation kind it declares and covers its distinct Operation Shapes and any Module-specific live proofs below (such as Tenants audit filtering and envelope paging), while all approved vectors without companion plans remain covered by out-of-process loopback parity; for a Command live vector, the scenario creates an aggregate in a prerequisite, then submits a second Command to it with a caller-supplied idempotency key and reads the effect back with a postcondition Query. A live Command is not submitted twice merely to compare documents. A follow-on Module must meet the same dependency, parity and live-evidence gates before its coverage is qualified.
- R10 (parent R25): Determinism.** See FR-5.
- R11 (parent R29): Testability.** The executor is testable with a substituted Gateway client. Out-of-process parity tests drive both Heads through a reset loopback Gateway, while a blocking Aspire test runs each Module's approved companion-plan live vectors (covering every declared Operation kind, distinct Operation Shape, and mandatory Module live proofs) once against EventStore and asserts accepted Commands or returned Query documents plus semantic effects, not only status codes (spine AD-16). Story 5.13 requires a verifiable dependency audit and a passing full Linux lane on the candidate SHA, including every active approved live plan and both independent cases. Windows and macOS product checks must pass on that SHA. Preflight counts identify cases to run. Blocking product CI checks product behavior only (excluding CI-script self-tests), reuses verified pre-prepared fixtures and warm caches, and fails fast on infrastructure, crashed-host, or repeated vector failures (Stories 5.25–5.27). Story 5.20 requires Linux checks to reap their own descendants on timeout or refuse launch if safe supervision is unavailable.
- R12 (parent R30): Description quality.** Every exposed description is understandable by someone who has never seen the code, verified by review of the Catalog dump (SM-5); a lint rejects a description equal to the humanized type name (SM-C4).

## Constraints

- **Dependency allowlist.** Direct production package references are limited to the first-party Decoration Package, `Hexalith.EventStore.Client`, the exposed Modules' `*.Contracts` packages, and the named pinned Stack packages. The allowed transitive baseline is the exact locked closure of the pinned EventStore client, `Hexalith.EventStore.Contracts`, and Stack packages; it includes the client's Dapr and Microsoft dependencies and the Contracts closure's `Hexalith.Commons.UniqueIds` and `ByteAether.Ulid`. An exposed Contracts Library may add its own identity and reference the dependency-free Decoration Package, but may add no other package identity outside that baseline. A CI test over restored assets enforces the direct references, approved baseline identities and versions, Module Contracts closure, no additional Module or Hexalith package, and no framework reference beyond `Microsoft.NETCore.App` (FR-20). Adding an external package outside this policy is a PRD change. The tool package never references an aggregate, projection, handler, client, or server project of any Module. Test projects may add the EventStore testing and Aspire composition packages the architecture names, plus one synthetic sample Contracts Library (the sample Module) never referenced by the tool package.
- **Zero module-specific code.** Production source types, branches, hand-authored scan lists and runtime configuration must stay module-independent. Test fixtures may name Modules. Pinned Contracts `PackageReference` entries and scan metadata generated from the restored dependency graph are permitted because they are the declarative enrollment mechanism (FR-5, FR-20).
- **Identifiers.** Message IDs, correlation IDs and idempotency keys must be canonical uppercase ULIDs (FR-16). Payload Identifiers and the aggregate identifier are typed by explicit marking and validated by the Module's Identifier Kind, never guessed from a name (FR-3, FR-7, FR-15). The Tenant is a non-empty string and is never ULID-validated. Every Envelope field is pre-validated against the Gateway's published patterns before submission (FR-15).

## Done when

- Module authors can declare and diagnose operations, deterministic discovery and schema work, and the vector authoring contract is proven.

## References

- parent — _bmad-output/initiative-mcpcli/initiative-mcpcli.md
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
- original v6 Epic 1 — _bmad-output/initiative-mcpcli/archive-v6/epics.md

## Notes

Retrospective: _bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/epic-module-authors-can-publish-discoverable-operations-retrospective.md
