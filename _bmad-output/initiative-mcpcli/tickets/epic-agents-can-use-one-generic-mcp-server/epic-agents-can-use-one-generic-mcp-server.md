---
type: epic
title: Agents Can Use One Generic MCP Server
parent: initiative-mcpcli
covers:
- R9
- R10
- R11
- R12
- R19
- R24
- R26
- R29
sources:
- _bmad-output/initiative-mcpcli/archive-v6/epics.md
companions:
- _bmad-output/initiative-mcpcli/spec-epic-3-output-contract-remediation/SPEC.md
- _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
risk: medium
status: done
after:
- epic-operators-can-configure-and-run-operations-from-the-terminal
---

# Agents Can Use One Generic MCP Server

## Description

An MCP-capable agent can discover and execute every available Operation through five fixed tools over stdio, with the same behavior and documents as the CLI; a Read-only session exposes only four tools.

## Outcome

The fixed generic stdio surface exposes the agreed tools and result/error schemas with CLI parity and read-only filtering. Historical remediation remains evidenced.

## Requirements

- R1 (parent R9): An agent can call the five Generic Tools and no others; their arguments are the addendum §E table and their results the addendum §G documents, which both Heads implement.
- R2 (parent R10): The MCP Server runs as a local process over stdio; stdout carries JSON-RPC only and all logging goes to stderr.
- R3 (parent R11): Once input binding succeeds, every tool returns structured content with a declared output schema. Tool failures return a structured error. MCP input-binding failures use a JSON-RPC error (addendum §E). Both Heads serialize the same result and error record types. Addendum §G is the exhaustive contract for their field names, nesting, required and optional members, and omission rules; declared schemas and architecture records must conform to it.
- R4 (parent R12): A shell user can run `modules`, `operations <module> [--kind]`, `describe <operation> [--lint]`, `send <operation>`, `query <operation>`, `mcp`, and `config`.
- R5 (parent R14): Handled CLI outcomes use the codes below. If Ctrl+C or SIGTERM exceeds the command parser’s termination timeout, the process can exit 130 or 143 respectively.
- R6 (parent R19): When the tool starts with `--read-only` or `EVENTSTORE_READ_ONLY` (FR-13), write submission is refused with `code: read_only`.
- R7 (parent R24): Tool budget.** The five Generic Tool names, descriptions, and input schemas together stay under 8,000 characters, so the server fits a client's tool budget alongside other servers; a snapshot test measures that figure and, separately, the output schemas. `[ASSUMPTION: roughly 2,000 tokens; characters are tokenizer-independent.]`
- R8 (parent R26): Channel discipline.** See FR-10; logs use source-generated `LoggerMessage` methods.
- R9 (parent R29): Testability.** The executor is testable with a substituted Gateway client. Out-of-process parity tests drive both Heads through a reset loopback Gateway, while a blocking Aspire test runs each Module's approved companion-plan live vectors (covering every declared Operation kind, distinct Operation Shape, and mandatory Module live proofs) once against EventStore and asserts accepted Commands or returned Query documents plus semantic effects, not only status codes (spine AD-16). Story 5.13 requires a verifiable dependency audit and a passing full Linux lane on the candidate SHA, including every active approved live plan and both independent cases. Windows and macOS product checks must pass on that SHA. Preflight counts identify cases to run. Blocking product CI checks product behavior only (excluding CI-script self-tests), reuses verified pre-prepared fixtures and warm caches, and fails fast on infrastructure, crashed-host, or repeated vector failures (Stories 5.25–5.27). Story 5.20 requires Linux checks to reap their own descendants on timeout or refuse launch if safe supervision is unavailable.

## Constraints

- **Dependency allowlist.** Direct production package references are limited to the first-party Decoration Package, `Hexalith.EventStore.Client`, the exposed Modules' `*.Contracts` packages, and the named pinned Stack packages. The allowed transitive baseline is the exact locked closure of the pinned EventStore client, `Hexalith.EventStore.Contracts`, and Stack packages; it includes the client's Dapr and Microsoft dependencies and the Contracts closure's `Hexalith.Commons.UniqueIds` and `ByteAether.Ulid`. An exposed Contracts Library may add its own identity and reference the dependency-free Decoration Package, but may add no other package identity outside that baseline. A CI test over restored assets enforces the direct references, approved baseline identities and versions, Module Contracts closure, no additional Module or Hexalith package, and no framework reference beyond `Microsoft.NETCore.App` (FR-20). Adding an external package outside this policy is a PRD change. The tool package never references an aggregate, projection, handler, client, or server project of any Module. Test projects may add the EventStore testing and Aspire composition packages the architecture names, plus one synthetic sample Contracts Library (the sample Module) never referenced by the tool package.
- **Zero module-specific code.** Production source types, branches, hand-authored scan lists and runtime configuration must stay module-independent. Test fixtures may name Modules. Pinned Contracts `PackageReference` entries and scan metadata generated from the restored dependency graph are permitted because they are the declarative enrollment mechanism (FR-5, FR-20).
- **Identity in v1.** The stdio server acts as whoever owns the configured token; the audit trail says "the tool", not the human. The Actor an Operation records is an operator setting (Profile, flag, environment), never chosen by the agent per call, and the extension keys a call may carry are limited to an operator allowlist (FR-16, FR-18). This limitation is accepted for development and test use, and it is why HTTP transport is the next release.
- **Read-only.** Enforced in the executor, never by hints alone (FR-19).

## Done when

- The fixed generic stdio surface exposes the agreed tools and result/error schemas with CLI parity and read-only filtering. Historical remediation remains evidenced.

## References

- parent — _bmad-output/initiative-mcpcli/initiative-mcpcli.md
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
- original v6 Epic 3 — _bmad-output/initiative-mcpcli/archive-v6/epics.md

## Notes

Retrospective: _bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/epic-agents-can-use-one-generic-mcp-server-retrospective.md
