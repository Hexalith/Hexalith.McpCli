---
type: epic
title: Migrate and Retire Proprietary Hexalith MCP and CLI Surfaces
parent: initiative-mcpcli
covers:
- R20
- R21
- R22
- R27
- R28
- R29
sources:
- _bmad-output/initiative-mcpcli/archive-v6/epics.md
companions:
- _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
risk: high
status: done
after:
- epic-maintainers-can-verify-and-release-v1-coverage
---

# Migrate and Retire Proprietary Hexalith MCP and CLI Surfaces

## Description

Operators and agents lose no supported capability while proprietary Hexalith MCP and CLI surfaces give way to McpCli. Every legacy operation carries a current owner-approved disposition; Parties, the only Module with gateway-ready `replace` rows, is the committed first retirement; each non-gateway class keeps its adopted AD-23 disposition; and every surface that cannot yet retire stays a labeled, versioned compatibility binary with a named removal gate. McpCli remains generic, and a legacy surface is retired only after the selected-environment authorization, parity, release, and rollback gates pass.

## Outcome

Replacement parity and authorization, approved dispositions, and eligible retirements are verified or explicitly deferred with owner gates. Existing exceptions and the conditional SM-3 deadline remain in force.

## Requirements

- R1 (parent R1): A Module author can apply the command or query Decoration Attribute to a class or record in a Contracts Library with a required description and the members above.
- R2 (parent R2): For each Routing Value, the Catalog uses the contract interface when the interface defines that field, else the attribute member, else the marker's `wireTypeConvention` for the Wire Type.
- R3 (parent R6): Every decorated type or Module the Catalog cannot expose as declared is reported once on stderr with its name, a category, and a severity, and the tool continues. Diagnostics never change an exit code (FR-14) unless `--strict` is set, in which case any diagnostic, warnings included, ends the verbs that build the Catalog with exit 2 and `code: catalog_invalid` before any result.
- R4 (parent R11): Once input binding succeeds, every tool returns structured content with a declared output schema. Tool failures return a structured error. MCP input-binding failures use a JSON-RPC error (addendum §E). Both Heads serialize the same result and error record types. Addendum §G is the exhaustive contract for their field names, nesting, required and optional members, and omission rules; declared schemas and architecture records must conform to it.
- R5 (parent R13): Every verb accepts `--url`, `--token`, `--tenant`, `--actor`, `--allow-tenant-override`, `--profile`, `--format json|table`, `--output <file>`, `--read-only`, and `--strict`. Resolve `--profile` first, in this order: flag, environment variable, then active Profile. Resolve every other option in this order: flag, environment variable, selected Profile, then default. Use only the sources listed for that option in addendum §E. For `mcp --transport stdio`, the adopted AD-13 policy ignores valid inherited format settings, accepts explicit `--format json`, and rejects explicit `--format table` or any `--output` before Catalog/transport startup with one stderr `invalid_arguments` document (`argument: format` or `output`, format first if both), zero stdout bytes, exit 2, and no output file opened. Malformed inherited settings still fail validation. These are session settings; the CLI has no per-call tenant. Only the MCP tools carry a per-call `tenant` argument, governed by FR-16.
- R6 (parent R14): Handled CLI outcomes use the codes below. If Ctrl+C or SIGTERM exceeds the command parser’s termination timeout, the process can exit 130 or 143 respectively.
- R7 (parent R15): The executor validates every Payload against the Schema and refuses to submit an invalid one; all violations are reported together. It also pre-validates every Envelope field against the Gateway's published rules, so a Gateway 400 is never the first signal of a tool-side mistake.
- R8 (parent R16): The executor generates a message identifier per call, passes through a caller-supplied idempotency key without inventing one, resolves the Tenant, the Actor, and the aggregate identifier, and for Commands passes a caller-supplied correlation identifier and allowed extensions through. When the caller omits the optional command correlation identifier, the resolved correlation identifier is the generated message identifier; the executor never generates a second identifier for correlation.
- R9 (parent R17): The executor submits through the `Hexalith.EventStore.Client` gateway client, returns the Gateway's result as JSON, and never retries.
- R10 (parent R18): Profile creation accepts private terminal or redirected stdin input with `--token-input prompt|stdin`. `config profile rotate-token NAME` accepts the same modes and updates only the credential in the locked transaction. Both Heads require HTTPS for bearer tokens unless the Gateway URL uses a loopback IP address.
- R11 (parent R20): The tool pins only Contracts Libraries that satisfy the dependency allowlist (§4) and exposes every valid decorated Operation in those packages. Tenants and Parties are the required v1 Modules. Section 8.1 records subsequent enrollments. V1 is done when the tool is released and Tenants and Parties are covered end to end. Versioned, maintainer-approved conformance vectors in the owning Module repository cover every Operation Shape in `list_operations`: the combination of kind, Identifier Kind, Wire Type convention, tenant source (exact `platformScope`, Module `fixedTenant`, or public), aggregate-identifier source (property, constant, or none), query projection selector (`projectionType`, `projectionActorType`, or none), and required idempotency key that the Catalog derives from the decorations (AD-16). Per-Operation handler semantics are tested in the owning Module repository. v1 coverage evidence produced under the earlier one-vector-per-Operation rule remains valid. Both Heads execute every vector against the same reset loopback Gateway script and produce equal canonical documents and captured Gateway requests after masking only generated message and correlation identifiers (SM-4); each request also matches the vector's expected inputs. Separately, a blocking Aspire test executes each approved live vector (every approved vector carrying a companion live plan) once against a running EventStore and asserts Gateway acceptance or a returned Query document plus the vector's semantic checks (NFR-7). Every enrolled Module maintains at least one live vector per Operation kind it declares and covers its distinct Operation Shapes and any Module-specific live proofs below (such as Tenants audit filtering and envelope paging), while all approved vectors without companion plans remain covered by out-of-process loopback parity; for a Command live vector, the scenario creates an aggregate in a prerequisite, then submits a second Command to it with a caller-supplied idempotency key and reads the effect back with a postcondition Query. A live Command is not submitted twice merely to compare documents. A follow-on Module must meet the same dependency, parity and live-evidence gates before its coverage is qualified.
- R12 (parent R21): A Legacy Server or Frozen CLI is retired only when each supported operation has an owner-approved McpCli replacement or explicit product withdrawal, with authorization and behavior proven on the selected environment. Gateway-ready Command and Query operations use decorated Contracts; adopted AD-23 assigns confidential UI, explicit withdrawal, named retained local-tooling exemptions or deferral to other classes. Confidential UI, withdrawal and the named exemptions require no new McpCli transport; their independent evidence and retirement gates remain binding. The first versioned migration inventory is a v1 deliverable owned by the McpCli maintainers; ecosystem retirement continues in a successor epic.
- R13 (parent R22): The Hexalith agent instructions (`hexalith-llm-instructions.md` in Hexalith.AI.Tools) state that no new proprietary per-module MCP server, plug-in, or CLI is created; Hexalith.McpCli owns new Hexalith MCP/CLI presentation. Existing proprietary module MCP/CLI implementations are migration compatibility, limited to fixes needed for safety and continuity and listed in the migration plan. Gateway-ready agent Operations are declared in decorated Contracts; other capability classes follow adopted AD-23: confidential UI, explicit withdrawal, named retained local-tooling exemptions or deferral. Confidential UI, withdrawal and those exemptions need no invented McpCli extension; their independent owner and retirement gates remain binding.
- R14 (parent R27): Secrets.** See FR-18.
- R15 (parent R28): Portability.** A .NET 11 global tool for Linux, Windows, and macOS with no native dependencies. The EventStore client package carries the Dapr SDK; its size is accepted unless the EventStore owner publishes a gateway-only client package.
- R16 (parent R29): Testability.** The executor is testable with a substituted Gateway client. Out-of-process parity tests drive both Heads through a reset loopback Gateway, while a blocking Aspire test runs each Module's approved companion-plan live vectors (covering every declared Operation kind, distinct Operation Shape, and mandatory Module live proofs) once against EventStore and asserts accepted Commands or returned Query documents plus semantic effects, not only status codes (spine AD-16). Story 5.13 requires a verifiable dependency audit and a passing full Linux lane on the candidate SHA, including every active approved live plan and both independent cases. Windows and macOS product checks must pass on that SHA. Preflight counts identify cases to run. Blocking product CI checks product behavior only (excluding CI-script self-tests), reuses verified pre-prepared fixtures and warm caches, and fails fast on infrastructure, crashed-host, or repeated vector failures (Stories 5.25–5.27). Story 5.20 requires Linux checks to reap their own descendants on timeout or refuse launch if safe supervision is unavailable.

## Constraints

- **Dependency allowlist.** Direct production package references are limited to the first-party Decoration Package, `Hexalith.EventStore.Client`, the exposed Modules' `*.Contracts` packages, and the named pinned Stack packages. The allowed transitive baseline is the exact locked closure of the pinned EventStore client, `Hexalith.EventStore.Contracts`, and Stack packages; it includes the client's Dapr and Microsoft dependencies and the Contracts closure's `Hexalith.Commons.UniqueIds` and `ByteAether.Ulid`. An exposed Contracts Library may add its own identity and reference the dependency-free Decoration Package, but may add no other package identity outside that baseline. A CI test over restored assets enforces the direct references, approved baseline identities and versions, Module Contracts closure, no additional Module or Hexalith package, and no framework reference beyond `Microsoft.NETCore.App` (FR-20). Adding an external package outside this policy is a PRD change. The tool package never references an aggregate, projection, handler, client, or server project of any Module. Test projects may add the EventStore testing and Aspire composition packages the architecture names, plus one synthetic sample Contracts Library (the sample Module) never referenced by the tool package.
- **Zero module-specific code.** Production source types, branches, hand-authored scan lists and runtime configuration must stay module-independent. Test fixtures may name Modules. Pinned Contracts `PackageReference` entries and scan metadata generated from the restored dependency graph are permitted because they are the declarative enrollment mechanism (FR-5, FR-20).
- **Identity in v1.** The stdio server acts as whoever owns the configured token; the audit trail says "the tool", not the human. The Actor an Operation records is an operator setting (Profile, flag, environment), never chosen by the agent per call, and the extension keys a call may carry are limited to an operator allowlist (FR-16, FR-18). This limitation is accepted for development and test use, and it is why HTTP transport is the next release.

## Done when

- Replacement parity and authorization, approved dispositions, and eligible retirements are verified or explicitly deferred with owner gates. Existing exceptions and the conditional SM-3 deadline remain in force.

## References

- parent — _bmad-output/initiative-mcpcli/initiative-mcpcli.md
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
- original v6 Epic 5 — _bmad-output/initiative-mcpcli/archive-v6/epics.md

## Notes

**Story numbering (refinement 2026-11-08):** Stories 5.2–5.5 keep the subjects that the approved Story 5.1 inventories and verification handoffs cite. Technical inventory G5's CI rejection ("Story 5.5") is Story 5.6; the G3 companion re-pins and PS14 inventory that `evidence/story-5-1/verification.md:1461-1464` hands to "Story 5.3" are Stories 5.8–5.10; the FV04 and FV08 parity clarifications handed to "Story 5.4" apply wherever Story 5.9 re-dispositions a FrontComposer row to `replace`; reconciliation, formerly Story 5.6, is Story 5.11.

**Decision (2026-12-07):** The owner accepted Story 5.26 with the tracked local topology self-test speed follow-up and closed Epic 5 as `accepted-with-open-items`. The [retrospective](epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces-retrospective.md) records the evidence and remaining owner gates. [Hosted CI on `4470b49f`](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/47787129247) passed the full live lane and both platform lanes. All legacy removal gates and local exemptions remain unchanged. Retain the approved “Labels + slip” disposition and reassess SM-3 on 2027-02-05. Closure authorizes no legacy removal.
