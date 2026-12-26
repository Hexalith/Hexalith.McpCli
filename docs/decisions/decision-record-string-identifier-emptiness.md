---
title: "Empty-string policy for marked non-routing IdentifierKind.String identifiers"
template: decision-record
version: 1.4.0
category: decisions
status: final
created: "2026-12-26"
updated: "2026-12-26"
sources:
  - src/Hexalith.McpCli.Abstractions/IdentifierKind.cs
  - src/Hexalith.McpCli.Abstractions/HexalithIdentifierAttribute.cs
  - src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs
  - src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs
  - src/Hexalith.McpCli.Core/Catalog/RoutingResolver.cs
  - src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs
  - README.md
  - tests/Hexalith.McpCli.Core.Tests/SchemaTests.cs
  - tests/Hexalith.McpCli.Core.Tests/CatalogTests.cs
  - tests/Hexalith.McpCli.Core.Tests/QueryValidationTests.cs
  - tests/Hexalith.McpCli.Cli.Tests/CliMcpQueryParityTests.cs
  - tests/fixtures/Catalog.String.Contracts/RequiredSubjectQuery.cs
  - _bmad-output/initiative-mcpcli/initiative-mcpcli.md
  - _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
  - _bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md
  - _bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md
  - _bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/epic-module-authors-can-publish-discoverable-operations-retrospective.md
  - _bmad-output/implementation-artifacts/deferred-work.md
---

# Empty-string policy for marked non-routing IdentifierKind.String identifiers

## Status

- **State:** Accepted
- **Decider:** Product/architecture owner
- **Date:** 2026-12-26

## Context

`Hexalith.McpCli` currently carries two conflicting definitions for marked non-routing `IdentifierKind.String` payload properties, flagged as Finding 6 in the [Epic 1 retrospective](../../_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/epic-module-authors-can-publish-discoverable-operations-retrospective.md) and held open on the [initiative board](../../_bmad-output/initiative-mcpcli/initiative-mcpcli.md):

1. **Published public enum documentation promises non-empty strings.** [IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs) documents `IdentifierKind.String` as `"Identifiers are non-empty strings."` [HexalithIdentifierAttribute.cs](../../src/Hexalith.McpCli.Abstractions/HexalithIdentifierAttribute.cs) states that `[HexalithIdentifier]` governs payload properties by their Module's Identifier Kind (`FR-3` / `R3`).
2. **Routing aggregate identifiers already reject empty strings separately.** Under [aggregate identifier resolution (AD-19)](../../_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md#ad-19--aggregate-identifier-resolution), [OperationExecutor.cs](../../src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs) and [CatalogBuilder.cs](../../src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs) check every aggregate identifier through [RoutingResolver.IsAggregateId](../../src/Hexalith.McpCli.Core/Catalog/RoutingResolver.cs) (1–256 ASCII letters, digits, `.`, `_`, or `-`, starting and ending with a letter or digit). Routing `IdentifierKind.String` identifiers cannot be empty.
3. **General Schema derivation admits empty strings.** Under [Schema derivation (FR-7 / R7)](../../_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md#fr-7-derive-a-json-schema-per-operation) and [marked identifiers (AD-8)](../../_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md#ad-8--identifiers-are-marked-never-guessed), [SchemaDeriver.cs](../../src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs) emits `{ "type": "string" }` (or `["string", "null"]`) without `minLength` or `pattern` for marked `IdentifierKind.String` properties. Story 1.3 ([story-derive-the-operation-s-json-schema-plan.md](../../_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md)) rejected a review finding to tighten them, noting `"String kind admits any string by definition."`
4. **A narrower Query rule added nonblank validation for one shape.** Commit `dd801f37` (supporting Tenants `GetUserTenantsQuery.UserId`) added `ConstrainRequiredQueryStringIdentifiers` in [SchemaDeriver.cs](../../src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs) and documented the rule in [README.md](../../README.md). Only top-level, non-nullable `string` Query properties marked with both `[HexalithIdentifier]` and `[JsonRequired]` (and not envelope-filled) currently reject empty and Unicode-whitespace-only values via `NonblankStringPattern` and force root `"type": "object"`.
5. **All enrolled and candidate production Modules declare `IdentifierKind.String`.** Tenants (`AddUserToTenant.UserId`, `ChangeUserRole.UserId`, `RemoveUserFromTenant.UserId`), Parties (`AddContactChannel.ContactChannelId`, `AddIdentifier.IdentifierId`, `UpdateContactChannel.ContactChannelId`), Projects (`ResolveProjectFromConversationQuery.ConversationId`, nested `ProjectAdvisoryAttachment.ReferenceId`), and pending Folders (`CreateFolder.ParentFolderId`, `PrepareWorkspace.*`, nested `FileMutationRequest.OperationId` and `OwnerFileId`) all expose marked non-routing `IdentifierKind.String` properties that currently pass `""` through local validation (`FR-15` / `R15`). None of these Modules accept `""` as a valid identifier. Meanwhile [SchemaTests.cs](../../tests/Hexalith.McpCli.Core.Tests/SchemaTests.cs) pins `"OptionalKey":""` as valid on `RequiredSubjectQuery` and asserts `pattern` is null for Commands and envelope-filled members.
6. **Gateway contract digests do not depend on `SchemaDeriver`.** [CatalogBuilder.cs](../../src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs) computes local contract digests from `RouteCatalogDeclarationSourceAttribute` (`RouteOperationContract`), not from `SchemaDeriver.Derive`.

## Decision drivers

1. **Contract truth across published Abstractions, derived Schema, and runtime validation (`FR-3`, `FR-7`, `FR-15`, `AD-8`).** Public XML docs in `Hexalith.McpCli.Abstractions`, `describe_operation` JSON Schemas, and pre-submission validation must state and enforce one rule without weakening shipped NuGet guarantees.
2. **Pragmatic minimalism without over-engineering.** Solve the real empty-string gap using standard JSON Schema keywords and minimal Core logic, adding no new attributes, enum values, or configuration toggles.
3. **Pre-Gateway error prevention across both Heads (`FR-15`, `SM-4`).** Reject empty marked identifiers locally at their exact JSON Pointer before contacting the Gateway.
4. **Optional nullable ergonomics and readable Schemas.** Preserve `null` and omission for nullable optional identifiers (`string?`), preserve envelope-role schemas for envelope-filled properties, and keep `describe_operation` schemas concise for agents.

## Options considered

### Option 1 — Allow empty strings by default; narrow `IdentifierKind.String` docs
Keep `SchemaDeriver` unchanged: marked non-routing `IdentifierKind.String` properties remain unconstrained JSON strings (`{ "type": "string" }` or `["string", "null"]`), admitting `""` unless a top-level non-nullable Query property opts into nonblank validation with `[HexalithIdentifier]` and `[JsonRequired]`. Rewrite [IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs) XML doc to state that `String` imposes no length or format constraint beyond JSON string serialization.

- **Pros:** Zero derived-Schema change; zero existing test breakage; preserves Story 1.3 verbatim; never rejects a hypothetical legacy contract that uses `""` as an unset sentinel.
- **Cons:** Weakens a shipped NuGet public API doc (`IdentifierKind.cs` already promises `"non-empty strings"`); keeps the Command-vs-Query and `[JsonRequired]`-vs-`required` split where `GetUserTenantsQuery.UserId` fails locally on `""` while `AddUserToTenant.UserId`, Parties `ContactChannelId`, Projects `ConversationId`, and Folders `ParentFolderId` leak `""` to the Gateway.

### Option 2 — Reject empty strings (`minLength: 1`) on all marked non-routing `IdentifierKind.String` identifiers
Emit `"minLength": 1` in `SchemaDeriver.Transform` for every `declaredIdentifier` property under `IdentifierKind.String` when `envelopeBinding is null`, covering Commands and Queries, top-level and nested properties, required and nullable properties, and string-writing converter-backed value objects. Because JSON Schema 2020-12 applies `minLength` only to string instances, nullable properties (`["string", "null"]`) still accept `null` and optional members remain omittable. Retain `ConstrainRequiredQueryStringIdentifiers` (`NonblankStringPattern` + root `"type": "object"`) for top-level non-nullable `[HexalithIdentifier]` + `[JsonRequired]` Query strings.

- **Pros:** Matches published [IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs) (`"Identifiers are non-empty strings."`) without weakening a shipped NuGet contract; requires only 3 lines in `SchemaDeriver.Transform`; blocks `""` locally across all four `IdentifierKind.String` Modules (`FR-15`); emits one clean standard JSON Schema keyword (`"minLength": 1`) instead of an 86-character regex on every property; preserves `null`, omission, envelope-role schemas, and Gateway `ContractDigest` parity.
- **Cons:** Leaves a secondary whitespace split (`"   "` fails locally on `[JsonRequired]` non-nullable Query identifiers via `NonblankStringPattern`, while Module/Gateway validators reject `"   "` downstream on Commands, nested properties, and optional Query identifiers); flips `SchemaTests.cs:126` (`"OptionalKey":""`), updates `QueryValidationTests.cs:175` and `CliMcpQueryParityTests.cs:81`, and supersedes Story 1.3's rejected-finding note; disallows using `""` as an unset sentinel on marked `[HexalithIdentifier]` properties.

### Option 3 — Reject empty and Unicode-whitespace-only strings (`NonblankStringPattern`) on all marked non-routing `IdentifierKind.String` identifiers
Emit `"pattern": NonblankStringPattern` (optionally paired with `"minLength": 1`) in `SchemaDeriver.Transform` on every non-envelope `declaredIdentifier` under `IdentifierKind.String` (Commands and Queries, top-level and nested, required and nullable, string and string-writing value objects). Reduce `ConstrainRequiredQueryStringIdentifiers` to root `"type": "object"` enforcement for Queries with top-level non-nullable `[JsonRequired]` identifiers. Tighten [IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs) XML doc from `"non-empty strings"` to `"nonblank strings"`.

- **Pros:** Eliminates every Command-vs-Query, `[JsonRequired]`-vs-`required`, and empty-vs-whitespace asymmetry; simplifies `ConstrainRequiredQueryStringIdentifiers` and `README.md`; matches downstream `IsNullOrWhiteSpace` and regex checks across Tenants, Parties, Projects, and Folders.
- **Cons:** Emits the 86-character escaped `NonblankStringPattern` regex on every marked `IdentifierKind.String` property in `describe_operation` schemas, degrading agent readability and producing generic regex-mismatch errors on `""` unless `minLength: 1` is also duplicated; tightens the shipped `IdentifierKind.cs` doc beyond literal `"non-empty"`; requires flipping 7 existing `pattern == null` test sites plus `QueryValidationTests`.

### Comparison and reconciliation matrix

| Dimension | Option 1 (Allow `""`) | Option 2 (Reject `""` via `minLength: 1`) | Option 3 (Reject `""` and whitespace) |
| --- | --- | --- | --- |
| **Marked non-routing `""`** | Allowed (except `[JsonRequired]` Query) | Rejected everywhere at member pointer | Rejected everywhere at member pointer |
| **Marked non-routing `"   "`** | Allowed (except `[JsonRequired]` Query) | Allowed (except `[JsonRequired]` Query) | Rejected everywhere at member pointer |
| **Nullable `null` / omitted** | Allowed | Allowed | Allowed |
| **Envelope-filled role** | Envelope rules (`readOnly`, no `NonblankStringPattern`) | Envelope rules (`envelopeBinding is null` guard) | Envelope rules (`envelopeBinding is null` guard) |
| **Public enum doc (`IdentifierKind.cs`)** | Edit required: weaken `String` summary to arbitrary JSON strings + note routing & Query opt-in | Keep `String` summary (`"non-empty strings"`); add `<remarks>` for nullable, routing, and Query nonblank rules | Edit required: tighten `String` summary to `"nonblank strings"` |
| **Schema (`SchemaDeriver.cs`)** | No code change | Add `node["minLength"] = 1` when `declaredIdentifier && !clrUlid && identifierKind == IdentifierKind.String && envelopeBinding is null` | Add `NonblankStringPattern` (plus optional `minLength: 1`) when `envelopeBinding is null`; shrink Query helper to root `"type": "object"` |
| **Docs & specs (`AD-8`, `FR-7`, `README.md`, Story 1.3)** | Clarify routing vs. non-routing in `AD-8` and `README.md`; close board Note | Amend `AD-8`, `FR-7`, `README.md`; supersede Story 1.3 `:83`; close board Note | Amend `AD-8`, `FR-7`, simplify `README.md`; supersede Story 1.3 `:83`; close board Note |
| **Tests (`Core`, `Cli`, `Mcp`)** | Add positive `""` regression tests for Command, nested, and nullable `IdentifierKind.String` properties | Flip `SchemaTests.cs:126`; update `QueryValidationTests.cs:171-180` (`""` row) and `CliMcpQueryParityTests.cs:81`; add `minLength: 1` and Command/nested/nullable/converter/envelope/parity tests | Flip `SchemaTests.cs:85,110,126,140,154,232,476`, `CatalogTests.cs:232`, and `QueryValidationTests.cs:171-180` (`""` and `" "` rows); add full nonblank parity tests |

## Decision

**`Hexalith.McpCli` will reject empty strings (`""`) on all non-envelope marked `IdentifierKind.String` payload properties by emitting `"minLength": 1` in the derived JSON Schema (Option 2).**

Option 2 aligns Core's derived Schema with the published `Hexalith.McpCli.Abstractions` contract (`IdentifierKind.String`: `"Identifiers are non-empty strings."`), blocks empty-string mistakes locally across Commands, Queries, nested types, converter-backed value objects, and nullable properties before Gateway submission (`FR-15`, `SM-4`), requires only three lines of Core code, and keeps `describe_operation` JSON Schemas clean without adding an 86-character Unicode regex to every string identifier property.

### Required reconciliation

1. **Public enum documentation ([IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs) and [HexalithIdentifierAttribute.cs](../../src/Hexalith.McpCli.Abstractions/HexalithIdentifierAttribute.cs)):**
   - Retain `IdentifierKind.String`'s `<summary>` (`"Identifiers are non-empty strings."`).
   - Add `<remarks>` stating that: (a) marked non-routing `String` identifiers enforce `"minLength": 1` in derived JSON Schemas while nullable properties (`string?`) continue to permit `null` and omission; (b) routing aggregate identifiers also obey the Gateway identifier grammar (`AD-19`); (c) top-level non-nullable `[JsonRequired]` Query identifiers also reject Unicode whitespace-only strings; and (d) envelope-filled roles (`TenantProperty`, `ActorProperty`, `CorrelationProperty`, `IdempotencyKeyProperty`) follow envelope validation rules rather than payload identifier rules.
2. **Schema derivation ([SchemaDeriver.cs](../../src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs)):**
   - In `Transform`, inside the `IdentifierKind.String` branch (`else` of `if (identifierKind == IdentifierKind.Ulid && declaredIdentifier || clrUlid)`), keep `node.Remove("pattern")` and add `if (envelopeBinding is null) { node["minLength"] = 1; }`.
   - Keep `ConstrainRequiredQueryStringIdentifiers` unchanged for top-level non-nullable `string` Query properties carrying both `[HexalithIdentifier]` and `[JsonRequired]` (`root["type"] = "object"`, `memberSchema["pattern"] = NonblankStringPattern`, keeping `"minLength": 1` on the property for uniform schema emission).
   - Keep `OperationExecutor.IsAggregateIdForModule` and `RoutingResolver.IsAggregateId` unchanged (`AD-19`).
3. **Architecture, PRD, README, and initiative tracking:**
   - Amend [AD-8](../../_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md#ad-8--identifiers-are-marked-never-guessed) and [FR-7](../../_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md#fr-7-derive-a-json-schema-per-operation) to specify `"minLength": 1` on non-envelope marked `IdentifierKind.String` properties while preserving `null` and omission for nullable optional properties.
   - Update [README.md](../../README.md) (lines 36–38) in the same implementation commit to state that `[HexalithIdentifier]` properties under `IdentifierKind.String` require non-empty strings (`minLength: 1`), nullable properties still accept `null`, and `[JsonRequired]` non-nullable Query identifiers also reject whitespace-only strings.
   - Link this decision record as superseding Story 1.3's rejected-finding note ([story-derive-the-operation-s-json-schema-plan.md](../../_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md), line 83), and close the open Epic 1 `IdentifierKind.String` action item in [initiative-mcpcli.md](../../_bmad-output/initiative-mcpcli/initiative-mcpcli.md).
4. **Tests (`Core`, `Cli`, `Mcp`, and conformance):**
   - Update [SchemaTests.cs](../../tests/Hexalith.McpCli.Core.Tests/SchemaTests.cs):
     - Flip line 126 (`RequiredStringQueryIdentifierRejectsMissingNullAndBlankValues`): assert `{"subject":" 研究/abc ","OptionalKey":""}` fails at `/OptionalKey` while `{"subject":" 研究/abc ","OptionalKey":"k"}` and `{"subject":"index","OptionalKey":null}` pass.
     - Extend `IdentifiersFollowDeclaredKind`, `NullableDeclaredIdentifiersAcceptNull`, and `QueryIdentifierRefinementLeavesOptionalAndEnvelopeRequirementsUnchanged`, and add nested-object and string-writing converter tests asserting `minLength == 1`, rejection of `""` at the exact member pointer (Command and Query), acceptance of `null` on nullable properties, acceptance of `" "` on non-`[JsonRequired]` properties, and omission of `minLength` on envelope-filled roles (`envelopeBinding is not null`).
   - Update [CatalogTests.cs](../../tests/Hexalith.McpCli.Core.Tests/CatalogTests.cs) (`StringIdentifierKindDoesNotApplyUlidPattern`) to assert `Key["minLength"] == 1` alongside `Key["pattern"] == null`.
   - Update [QueryValidationTests.cs](../../tests/Hexalith.McpCli.Core.Tests/QueryValidationTests.cs) (`InvalidStringPayloadAccessorMakesZeroCallsAsync`, lines 171–180): handle the `""` row as a pre-fill schema violation (`["/", "/Key"]`, matching `IdentifierKind.Ulid`), while whitespace and syntax-invalid values continue to fail at `ValidateAggregateId` with `["/Key"]`.
   - Update [CliMcpQueryParityTests.cs](../../tests/Hexalith.McpCli.Cli.Tests/CliMcpQueryParityTests.cs) (`RequiredStringIdentifierRefusalsMatchWithoutGatewayCallsAsync`, line 81) for the `minLength` and `pattern` violations on `{"subject":""}`, and add CLI/MCP parity tests verifying both Heads emit identical `validation_failed` documents with zero Gateway calls for empty marked non-routing `IdentifierKind.String` identifiers on a Command and an optional Query property (`SM-4`).
   - Verify all enrolled Contracts examples and conformance vectors pass `EnrolledModuleCoverageTests`, `run-sample-validation.sh`, `run-sample-loopback.sh`, and `check_enrolled.py`.

## Consequences

- **Easier:** Module authors, operators, and agents read one consistent non-empty rule across `Hexalith.McpCli.Abstractions` XML docs, `describe_operation` JSON Schemas, and pre-Gateway validation. Accidental `""` inputs on optional nullable identifiers (such as Folders `ParentFolderId` or `OwnerFileId`) fail locally at the exact member pointer instead of round-tripping to the Gateway.
- **Harder / Costs:**
  - Contracts marking a property `[HexalithIdentifier]` under `IdentifierKind.String` cannot use `""` as an unset sentinel; optional identifiers must use nullable `string?` with `null` or omission.
  - Whitespace-only strings (`"   "`) remain split between `[JsonRequired]` non-nullable Query identifiers (rejected locally) and other marked `IdentifierKind.String` identifiers (rejected downstream by the Module or Gateway).
  - Reconciliation requires one follow-up code change touching `SchemaDeriver.cs`, `IdentifierKind.cs`, `README.md`, `AD-8`/`FR-7`, and `Core`/`Cli`/`Mcp` tests; updated XML docs in `Hexalith.McpCli.Abstractions` ship to NuGet on the next paired release.
- **Unchanged:** Gateway `ContractDigest` verification stays unchanged because `CatalogBuilder` hashes `RouteCatalogDeclarationSource`, not `SchemaDeriver` output. Routing aggregate identifiers keep full Gateway grammar enforcement (`AD-19`).

## Confirmation

Confirm the decision after the reconciliation implementation lands by passing all four gates:

1. `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror`
2. Individual Release test runs for `Hexalith.McpCli.Abstractions.Tests`, `Hexalith.McpCli.Core.Tests` (`SchemaTests`, `CatalogTests`, `QueryValidationTests`, `EnrolledModuleCoverageTests`), `Hexalith.McpCli.Cli.Tests` (`CliMcpQueryParityTests` and new Command/Query empty-string parity tests), and `Hexalith.McpCli.Mcp.Tests`.
3. Conformance gates: `bash tools/conformance-vectors/v1/run-sample-validation.sh Release`, `bash tools/conformance-vectors/v1/run-sample-loopback.sh`, and `python3 tools/conformance-vectors/v1/check_enrolled.py --output <evidence-dir>`.
4. Output check of `hexalith describe` on enrolled `IdentifierKind.String` Commands (`tenants.add-user-to-tenant`, `parties.add-contact-channel`) and Queries (`tenants.get-user-tenants`, `projects.resolve-project-from-conversation`) confirming `"minLength": 1` appears on marked non-routing identifiers and `"pattern"` stays absent unless opted into `[JsonRequired]` Query nonblank enforcement.

## Links

- Public enum and attribute: [IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs), [HexalithIdentifierAttribute.cs](../../src/Hexalith.McpCli.Abstractions/HexalithIdentifierAttribute.cs)
- Core schema and execution: [SchemaDeriver.cs](../../src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs), [OperationExecutor.cs](../../src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs), [RoutingResolver.cs](../../src/Hexalith.McpCli.Core/Catalog/RoutingResolver.cs), [CatalogBuilder.cs](../../src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs)
- User documentation: [README.md](../../README.md)
- Pinned tests and fixture: [SchemaTests.cs](../../tests/Hexalith.McpCli.Core.Tests/SchemaTests.cs), [CatalogTests.cs](../../tests/Hexalith.McpCli.Core.Tests/CatalogTests.cs), [QueryValidationTests.cs](../../tests/Hexalith.McpCli.Core.Tests/QueryValidationTests.cs), [CliMcpQueryParityTests.cs](../../tests/Hexalith.McpCli.Cli.Tests/CliMcpQueryParityTests.cs), [RequiredSubjectQuery.cs](../../tests/fixtures/Catalog.String.Contracts/RequiredSubjectQuery.cs)
- Governing planning and retrospective records: [Architecture spine (AD-7, AD-8, AD-19)](../../_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md), [PRD (FR-3, FR-7, FR-15)](../../_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md), [Story 1.3 plan](../../_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md), [Epic 1 retrospective (Finding 6)](../../_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/epic-module-authors-can-publish-discoverable-operations-retrospective.md), [Initiative board](../../_bmad-output/initiative-mcpcli/initiative-mcpcli.md)

## Open questions

1. **Optional `IdentifierKind.Ulid` XML doc polish (non-blocking):** When editing [IdentifierKind.cs](../../src/Hexalith.McpCli.Abstractions/IdentifierKind.cs), decide whether to also tighten `IdentifierKind.Ulid`'s summary from `"ULID strings"` to `"canonical uppercase 26-character ULID strings"`. *(Owner: McpCli maintainer; revisit: during the reconciliation implementation PR.)*
2. **Implementation scheduling (non-blocking):** Confirm whether the reconciliation change stays parked under the December 26 board hold ([initiative-mcpcli.md](../../_bmad-output/initiative-mcpcli/initiative-mcpcli.md)) until Story 6.1 unblocks, or whether Sofia should queue a follow-up ticket now. *(Owner: Product owner; revisit: at next board review or Story 6.1 unblock.)*
