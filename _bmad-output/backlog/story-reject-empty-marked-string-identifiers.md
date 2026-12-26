---
id: 9
type: story
title: "Reject Empty Marked String Identifiers"
okrs: []
invariants: []
context:
  - docs/decisions/decision-record-string-identifier-emptiness.md
  - _bmad-output/initiative-mcpcli/initiative-mcpcli.md
  - _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
  - _bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md
  - README.md
after: []
refined: true
hitl: false
risk: medium
---

# Reject Empty Marked String Identifiers

## Description

Enforce non-empty strings (`"minLength": 1`) on all non-envelope, non-CLR-`Ulid` marked `IdentifierKind.String` payload properties across derived JSON Schemas, pre-Gateway validation, public Abstractions XML documentation, and operator documentation, implementing Option 2 from the accepted `2026-12-26` decision record.

- **Contract alignment:** Core Schema derivation currently permits `""` on non-routing marked `IdentifierKind.String` properties even though `IdentifierKind.String` documents non-empty strings.
- **Preserved semantics:** Nullable identifiers continue accepting `null`, optional nullable identifiers remain omittable, non-envelope `[JsonRequired]` non-nullable Query string identifiers retain nonblank enforcement, envelope-filled roles follow envelope rules, CLR `Ulid` properties keep the 26-character ULID pattern, and `AD-19` routing checks stay unchanged.

## Requirements

- **REQ-01 — Emit non-empty schema constraint:** WHEN the Catalog derives a JSON Schema for an Operation in an `IdentifierKind.String` Module, the Schema deriver shall emit `"minLength": 1` on every non-envelope, non-CLR-`Ulid` marked identifier property across Commands, Queries, nested objects, and string-writing converter-backed value objects.
- **REQ-02 — Reject empty marked identifiers locally:** IF a Command or Query payload supplies `""` for any non-envelope, non-CLR-`Ulid` marked `IdentifierKind.String` identifier property, THEN the executor shall return `validation_failed` at that member's JSON Pointer with zero Gateway requests.
- **REQ-03 — Preserve null on nullable identifiers:** WHEN a non-envelope, non-CLR-`Ulid` marked `IdentifierKind.String` identifier property is nullable, the derived Schema shall accept `null`.
- **REQ-04 — Preserve omission on optional nullable identifiers:** WHEN a non-envelope, non-CLR-`Ulid` marked `IdentifierKind.String` identifier property is optional and nullable, the derived Schema shall accept payloads omitting that member.
- **REQ-05 — Keep non-required string schemas pattern-free:** WHEN a non-envelope, non-CLR-`Ulid` marked `IdentifierKind.String` identifier property is not a top-level non-nullable `[JsonRequired]` Query identifier, the derived Schema shall omit `"pattern"` so non-empty whitespace strings pass local Schema validation.
- **REQ-06 — Retain required Query object root:** WHEN a Query declares a non-envelope, top-level non-nullable `string` property carrying both `[HexalithIdentifier]` and `[JsonRequired]`, the Schema deriver shall retain `"type": "object"` on the root Schema.
- **REQ-07 — Retain required Query nonblank pattern:** WHEN a Query declares a non-envelope, top-level non-nullable `string` property carrying both `[HexalithIdentifier]` and `[JsonRequired]`, the Schema deriver shall emit the nonblank `"pattern"` alongside `"minLength": 1` on that property.
- **REQ-08 — Exclude envelope-filled roles:** WHEN a marked `IdentifierKind.String` property is bound to an envelope role (`TenantProperty`, `ActorProperty`, `CorrelationProperty`, or `IdempotencyKeyProperty`), the Schema deriver shall apply envelope-role constraints without adding the payload `"minLength": 1` constraint.
- **REQ-09 — Maintain CLI and MCP parity:** WHEN both Heads validate empty marked non-routing `IdentifierKind.String` identifiers on a Command and an optional Query property, the CLI and MCP Server shall emit identical `validation_failed` documents with zero Gateway requests.
- **REQ-10 — Preserve public enum summary:** WHEN the change lands, `IdentifierKind.String` XML documentation shall retain `"Identifiers are non-empty strings."` as its summary.
- **REQ-11 — Document identifier contract remarks:** WHEN the change lands, XML `<remarks>` on `IdentifierKind` and `HexalithIdentifierAttribute` shall document the `"minLength": 1`, nullable, routing aggregate, `[JsonRequired]` Query nonblank, and envelope-role rules.
- **REQ-12 — Update operator documentation:** WHEN the change lands, `README.md` shall state that `[HexalithIdentifier]` properties under `IdentifierKind.String` require non-empty strings (`minLength: 1`), nullable properties still accept `null`, and `[JsonRequired]` non-nullable Query identifiers also reject whitespace-only strings.
- **REQ-13 — Guard behavior with automated tests:** IF `"minLength": 1` emission or envelope-role exclusion is removed, THEN the automated Core, CLI, and MCP test suites shall fail.
- **REQ-14 — Pass enrolled and sample conformance:** WHEN enrolled module coverage and sample/enrolled conformance checks run against the updated Schema, every coverage, validation, and loopback parity gate shall pass.

## Invariants & Boundaries

- Must not change: Gateway `ContractDigest` computation (`RouteCatalogDeclarationSourceAttribute`), `AD-19` routing aggregate identifier validation, `IdentifierKind.Ulid` and CLR `ByteAether.Ulid.Ulid` 26-character canonical ULID schemas and validation (regardless of Module `IdentifierKind`), or unmarked `*Id` property schemas.
- Must not change: `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/Hexalith.Builds`), approved conformance vectors, approved live companion plans, or completed Epic 1 / Story 1.3 files.
- Must not change: PRD (`prd-mcpcli-2026-09-21.md`) or Architecture Spine (`architecture-mcpcli-2026-09-22.md`); `FR-7` and `AD-8` wording sync is routed separately to John and Winston.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01, REQ-05 | Derived Schemas for enrolled and fixture `IdentifierKind.String` Commands, Queries, nested types, and converter-backed identifiers (excluding CLR `Ulid`) | Non-envelope marked string identifiers emit `"minLength": 1` and omit `"pattern"` unless opted into `[JsonRequired]` Query nonblank validation; CLR `Ulid` keeps 26-char ULID pattern | Core schema and catalog unit tests + `hexalith describe` check |
| REQ-02 | Command or Query payload with `""` on a required, optional, nested, or converter-backed marked `IdentifierKind.String` property | `validation_failed` at exact member JSON Pointer (`["/", "/Key"]` on pre-fill Query accessor empty-string case); zero Gateway requests | Core schema and query validation unit tests |
| REQ-03, REQ-04 | Nullable marked `IdentifierKind.String` property given `null`; optional nullable property omitted; required nullable property omitted | `null` accepted on both; omission accepted on optional nullable and rejected on required nullable | Core schema unit tests |
| REQ-05 | Non-`[JsonRequired]` marked `IdentifierKind.String` property with `" "` | Local Schema validation succeeds; routing aggregate whitespace still rejected under `AD-19` | Core schema and query validation unit tests |
| REQ-06, REQ-07 | Non-envelope top-level non-nullable `[HexalithIdentifier]` + `[JsonRequired]` Query string with `""`, `"   "`, or `null` root | Root `"type": "object"`, `"minLength": 1`, and nonblank `"pattern"` emitted; `{"subject":""}` reports both `minLength` and `pattern` violations on `/subject`; all rejected locally with zero Gateway requests | Core schema tests + CLI/MCP query parity tests |
| REQ-08 | Marked `IdentifierKind.String` property bound to an envelope role (`TenantProperty`, `ActorProperty`, `CorrelationProperty`, `IdempotencyKeyProperty`) | Envelope-role schema preserved with `readOnly: true` and no payload `"minLength": 1` override or required-Query root tightening | Core schema unit tests |
| REQ-09 | Empty marked non-routing `IdentifierKind.String` identifier submitted through CLI and MCP for a Command and an optional Query property | Identical `validation_failed` documents on both Heads; zero Gateway requests | CLI and MCP parity tests |
| REQ-10, REQ-11, REQ-12 | XML docs on `IdentifierKind` and `HexalithIdentifierAttribute` and `# Hexalith.McpCli` intro in `README.md` | `IdentifierKind.String` summary preserved; `<remarks>` and README document `minLength: 1`, nullable, routing, `[JsonRequired]` Query, and envelope-role rules; Release build compiles with zero XML-doc warnings | Doc review + Release `-warnaserror` build |
| REQ-13 | Mutating/removing `"minLength": 1` emission or the envelope-role exclusion guard | Relevant Core, CLI, and MCP tests fail | Guard-removal check during implementation |
| REQ-14 | Enrolled coverage, sample validation/loopback, and enrolled conformance gates | All gates exit 0 | `EnrolledModuleCoverageTests`, `run-sample-validation.sh`, `run-sample-loopback.sh`, `check_enrolled.py` |

Verify: Run `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror`; run Release test suites individually for `Hexalith.McpCli.Abstractions.Tests`, `Hexalith.McpCli.Core.Tests` (including `EnrolledModuleCoverageTests`), `Hexalith.McpCli.Cli.Tests`, and `Hexalith.McpCli.Mcp.Tests`; run `bash tools/conformance-vectors/v1/run-sample-validation.sh Release`, `bash tools/conformance-vectors/v1/run-sample-loopback.sh`, and `python3 tools/conformance-vectors/v1/check_enrolled.py --output /tmp/mcpcli-backlog-9-enrolled-evidence`; and with an isolated `MCPCLI_HOME`, inspect `hexalith describe` for `tenants.add-user-to-tenant`, `parties.create-party`, `tenants.get-user-tenants`, `projects.trace-conversation`, and `projects.trace-attachments` to confirm `"minLength": 1` appears on marked non-routing identifiers while `"pattern"` remains absent unless opted into `[JsonRequired]` Query nonblank enforcement.

## References

- decision-record — docs/decisions/decision-record-string-identifier-emptiness.md, Decision and Required reconciliation
- initiative — _bmad-output/initiative-mcpcli/initiative-mcpcli.md, Notes (Decision 2026-12-26)
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md, AD-8 (pending companion wording sync to Winston) and AD-19
- prd — _bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md, FR-7 (pending companion wording sync to John)
- operator-docs — README.md, # Hexalith.McpCli (intro paragraphs on identifier kinds and String-kind Query opt-in)

## Notes

- Risk rationale: Medium — changes Core payload Schema derivation and local validation across every enrolled `IdentifierKind.String` module (`tenants`, `parties`, `projects`) and flips pinned empty-string test expectations, requiring full CLI/MCP parity and conformance verification.
- Authority note: `docs/decisions/decision-record-string-identifier-emptiness.md` (Accepted `2026-12-26`, adopted onto `_bmad-output/initiative-mcpcli/initiative-mcpcli.md`) is the governing contract for this story and supersedes Story 1.3's rejected-finding note (`story-derive-the-operation-s-json-schema-plan.md:85`) while `FR-7` and `AD-8` wording sync proceeds separately with John and Winston.
- Open question: Decide during implementation whether to also tighten `IdentifierKind.Ulid`'s XML summary from `"ULID strings"` to `"canonical uppercase 26-character ULID strings"` (decision record Open Question 1; non-blocking).
- Release note: Core, CLI, and MCP validation takes effect immediately on `main`; updated XML documentation in `Hexalith.McpCli.Abstractions` publishes to NuGet on the next paired release under the AD-17 / Platform AD-11 hold.
- Starting locations: `src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs` (`Transform`, `envelopeBinding is null` guard), `src/Hexalith.McpCli.Abstractions/IdentifierKind.cs`, `src/Hexalith.McpCli.Abstractions/HexalithIdentifierAttribute.cs`, `README.md` (lines 36–38), `tests/Hexalith.McpCli.Core.Tests/SchemaTests.cs`, `tests/Hexalith.McpCli.Core.Tests/CatalogTests.cs`, `tests/Hexalith.McpCli.Core.Tests/QueryValidationTests.cs`, `tests/Hexalith.McpCli.Cli.Tests/CliMcpQueryParityTests.cs`, and `tests/fixtures/Catalog.String.Contracts/RequiredSubjectQuery.cs`.
