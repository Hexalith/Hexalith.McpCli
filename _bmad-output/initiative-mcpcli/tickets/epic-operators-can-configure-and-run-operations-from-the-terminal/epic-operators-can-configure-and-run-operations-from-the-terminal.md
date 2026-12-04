---
type: epic
title: Operators Can Configure and Run Operations from the Terminal
parent: initiative-mcpcli
covers:
- R11
- R12
- R13
- R14
- R15
- R16
- R17
- R18
- R19
- R26
- R27
sources:
- _bmad-output/initiative-mcpcli/archive-v6/epics.md
companions:
- _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
risk: medium
status: done
after:
- epic-module-authors-can-publish-discoverable-operations
---

# Operators Can Configure and Run Operations from the Terminal

## Description

An operator or script can select a Profile, discover Operations, submit valid Commands and Queries through the EventStore Gateway, inspect canonical results and errors, and enforce Read-only Mode from one `hexalith` CLI.

## Outcome

Operators can configure the CLI, discover operations, execute safely through the Gateway, and observe the documented profiles, output, error and read-only behavior.

## Requirements

- R1 (parent R4): Every property carrying `System.ComponentModel.Description` gets a `description` in the Schema, and `describe --lint` on the CLI reports the description and property gaps of one Operation.
- R2 (parent R5): The tool builds the Catalog at startup from the Contracts Libraries compiled into it; the assembly list is generated at build time from the package references flagged `HexalithContracts="true"` and never hand-maintained, and assemblies are never loaded from a folder.
- R3 (parent R6): Every decorated type or Module the Catalog cannot expose as declared is reported once on stderr with its name, a category, and a severity, and the tool continues. Diagnostics never change an exit code (FR-14) unless `--strict` is set, in which case any diagnostic, warnings included, ends the verbs that build the Catalog with exit 2 and `code: catalog_invalid` before any result.
- R4 (parent R11): Once input binding succeeds, every tool returns structured content with a declared output schema. Tool failures return a structured error. MCP input-binding failures use a JSON-RPC error (addendum §E). Both Heads serialize the same result and error record types. Addendum §G is the exhaustive contract for their field names, nesting, required and optional members, and omission rules; declared schemas and architecture records must conform to it.
- R5 (parent R12): A shell user can run `modules`, `operations <module> [--kind]`, `describe <operation> [--lint]`, `send <operation>`, `query <operation>`, `mcp`, and `config`.
- R6 (parent R13): Every verb accepts `--url`, `--token`, `--tenant`, `--actor`, `--allow-tenant-override`, `--profile`, `--format json|table`, `--output <file>`, `--read-only`, and `--strict`. Resolve `--profile` first, in this order: flag, environment variable, then active Profile. Resolve every other option in this order: flag, environment variable, selected Profile, then default. Use only the sources listed for that option in addendum §E. For `mcp --transport stdio`, the adopted AD-13 policy ignores valid inherited format settings, accepts explicit `--format json`, and rejects explicit `--format table` or any `--output` before Catalog/transport startup with one stderr `invalid_arguments` document (`argument: format` or `output`, format first if both), zero stdout bytes, exit 2, and no output file opened. Malformed inherited settings still fail validation. These are session settings; the CLI has no per-call tenant. Only the MCP tools carry a per-call `tenant` argument, governed by FR-16.
- R7 (parent R14): Handled CLI outcomes use the codes below. If Ctrl+C or SIGTERM exceeds the command parser’s termination timeout, the process can exit 130 or 143 respectively.
- R8 (parent R15): The executor validates every Payload against the Schema and refuses to submit an invalid one; all violations are reported together. It also pre-validates every Envelope field against the Gateway's published rules, so a Gateway 400 is never the first signal of a tool-side mistake.
- R9 (parent R16): The executor generates a message identifier per call, passes through a caller-supplied idempotency key without inventing one, resolves the Tenant, the Actor, and the aggregate identifier, and for Commands passes a caller-supplied correlation identifier and allowed extensions through. When the caller omits the optional command correlation identifier, the resolved correlation identifier is the generated message identifier; the executor never generates a second identifier for correlation.
- R10 (parent R17): The executor submits through the `Hexalith.EventStore.Client` gateway client, returns the Gateway's result as JSON, and never retries.
- R11 (parent R18): Profile creation accepts private terminal or redirected stdin input with `--token-input prompt|stdin`. `config profile rotate-token NAME` accepts the same modes and updates only the credential in the locked transaction. Both Heads require HTTPS for bearer tokens unless the Gateway URL uses a loopback IP address.
- R12 (parent R19): When the tool starts with `--read-only` or `EVENTSTORE_READ_ONLY` (FR-13), write submission is refused with `code: read_only`.
- R13 (parent R26): Channel discipline.** See FR-10; logs use source-generated `LoggerMessage` methods.
- R14 (parent R27): Secrets.** See FR-18.

## Constraints

- **Dependency allowlist.** Direct production package references are limited to the first-party Decoration Package, `Hexalith.EventStore.Client`, the exposed Modules' `*.Contracts` packages, and the named pinned Stack packages. The allowed transitive baseline is the exact locked closure of the pinned EventStore client, `Hexalith.EventStore.Contracts`, and Stack packages; it includes the client's Dapr and Microsoft dependencies and the Contracts closure's `Hexalith.Commons.UniqueIds` and `ByteAether.Ulid`. An exposed Contracts Library may add its own identity and reference the dependency-free Decoration Package, but may add no other package identity outside that baseline. A CI test over restored assets enforces the direct references, approved baseline identities and versions, Module Contracts closure, no additional Module or Hexalith package, and no framework reference beyond `Microsoft.NETCore.App` (FR-20). Adding an external package outside this policy is a PRD change. The tool package never references an aggregate, projection, handler, client, or server project of any Module. Test projects may add the EventStore testing and Aspire composition packages the architecture names, plus one synthetic sample Contracts Library (the sample Module) never referenced by the tool package.
- **Tenant.** Envelope-only, resolved by the executor (FR-16); never read from the Payload. A declared platform scope or fixed tenant cannot be overridden. Public variable-scope input is lowercased without trimming before the operator-gated session/per-call comparison; public `system` is reserved. A scope declaration grants no Gateway authority.
- **Identity in v1.** The stdio server acts as whoever owns the configured token; the audit trail says "the tool", not the human. The Actor an Operation records is an operator setting (Profile, flag, environment), never chosen by the agent per call, and the extension keys a call may carry are limited to an operator allowlist (FR-16, FR-18). This limitation is accepted for development and test use, and it is why HTTP transport is the next release.
- **Identifiers.** Message IDs, correlation IDs and idempotency keys must be canonical uppercase ULIDs (FR-16). Payload Identifiers and the aggregate identifier are typed by explicit marking and validated by the Module's Identifier Kind, never guessed from a name (FR-3, FR-7, FR-15). The Tenant is a non-empty string and is never ULID-validated. Every Envelope field is pre-validated against the Gateway's published patterns before submission (FR-15).
- **Idempotency.** One generated message identifier per call. An idempotency key is optional and caller-supplied only: the tool never invents one, never retries, and never claims generic deduplication because Gateway support depends on a trusted adapter registered for that Command type. When supplied, the key is passed through and echoed in the result (FR-16, FR-17).
- **Read-only.** Enforced in the executor, never by hints alone (FR-19).

## Done when

- Operators can configure the CLI, discover operations, execute safely through the Gateway, and observe the documented profiles, output, error and read-only behavior.

## References

- parent — _bmad-output/initiative-mcpcli/initiative-mcpcli.md
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
- original v6 Epic 2 — _bmad-output/initiative-mcpcli/archive-v6/epics.md

## Notes

Retrospective: _bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/epic-operators-can-configure-and-run-operations-from-the-terminal-retrospective.md
