---
epic: 1
date: 2026-09-27
verdict: rejected
criteria: declared
headless: false
---

# Epic 1 retrospective — Module Authors Can Publish Discoverable Operations

## Epic summary

- Sprint status reports all eight stories, 1.1–1.8, `done` and no pending stories; `epic-1-retrospective` was `optional` when this review began. Source: `_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml:39-47`; `sprint_status.py detect-epic --epic 1`.
- Declared goal and acceptance criteria: `_bmad-output/initiative-mcpcli/archive-v6/epics.md:218-500`; implementation context: `_bmad-output/initiative-mcpcli/archive-v6/epic-1-context.md`. Eight story specifications exist at `_bmad-output/implementation-artifacts/spec-1-*.md`, each marked `done`.
- Git range: `0a7079c^..6359ecf`, inclusive of Story 1.1's first implementation commit. `git_evidence.py` reports 34 non-merge commits and 336 paths touched across commits; the final diff has 312 changed paths. Its subject-based story attribution found none because commit subjects do not contain story IDs. Story frontmatter records baseline commits (`spec-1-1-*.md:6` through `spec-1-8-*.md:6`). The range also includes cross-epic scaffolding and submodule pointer updates, so findings cite specific paths rather than treating all churn as Epic 1 work.
- Architecture and PRD context: `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` and `_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md`.
- No prior epic retrospective exists. No story session conversation logs were found; story review triage and verification notes exist in the story specifications. Process-cause conclusions are limited accordingly.
- The focused code review covered 5,547 diff lines in decoration, catalog, schema, manifest, analyzer, vector validator, and related tests. Concurrent CLI/MCP/settings/executor changes were checked only where reached by the aggregate and behavior checks; they did not receive a full diff review.

## Findings

### Aggregate architecture and spec reconciliation

1. **Blocking: valid Query payloads cannot all be represented by v1 vectors.** The built `sample.get-item` Catalog schema accepts JSON `null` (compiled Catalog and `PayloadValidator` probe). `SchemaDeriver` normalizes only Command roots (`src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:78-89`), and the executor can forward a null Query Payload (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:227-230`). The vector schema requires an object at every step (`tools/conformance-vectors/v1/schema.json:92-100`), and the validator also requires an object in the expected request (`tools/conformance-vectors/v1/validate.py:134-135`). This contradicts the declared compatible Payload-input contract (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:484-492`). **Disposition:** fix now. Make Query vector shape follow its Catalog schema while retaining the Command object rule. Prevent recurrence by testing every accepted Query root shape against the author validator.

2. **Blocking: Query projection routing is absent from the sample's approved request.** The validator requires `domain`, `aggregateId`, and `queryType`, but not `projectionType` (`tools/conformance-vectors/v1/validate.py:129-135`). The sample Query omits it (`tools/conformance-vectors/v1/sample-query.json:18-25`) and still passes its validator test (`tools/conformance-vectors/v1/test_validate.py:63-66`). Loopback compares only the keys supplied in the expectation (`tools/conformance-vectors/v1/run_loopback.py:96-105,418-427`), so both Heads can use one wrong projection and still pass. The Core test covers only the synthetic sample's projection (`tests/Hexalith.McpCli.Core.Tests/OperationExecutorTests.cs:169-175`). **Disposition:** fix now. Require nonblank `projectionType` for every Query step, and test missing and wrong values in each step position. Prevent recurrence by deriving the required expectation fields from the Gateway request contract.

3. **Blocking: offline approval accepts impossible Gateway request fields.** `expectedGateway.body` is open in the schema (`tools/conformance-vectors/v1/schema.json:48-56`), and the validator denies only selected wrong-kind or unsent fields (`tools/conformance-vectors/v1/validate.py:111-128`). A direct validator probe accepted an invented `body.bogus` field, which Core's fixed `SubmitCommandRequest` and `SubmitQueryRequest` construction cannot emit (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:217-234`). Story 1.8 declares a closed expected-request format (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:484-487`). **Disposition:** fix now with finding 2. Close Gateway-owned fields while leaving Module Payload JSON open; add a negative unknown-field fixture.

4. **Invalid tenant syntax can pass author validation but fail execution.** A direct validator probe accepted envelope and expected-body tenant `" bad tenant "` (`tools/conformance-vectors/v1/schema.json:29-36`; `tools/conformance-vectors/v1/validate.py:129-130`). Core rejects it before Gateway submission (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:112-121`). This was already deferred at `_bmad-output/implementation-artifacts/deferred-work.md:120-122`. **Disposition:** propose fixing now with the Gateway expectation work in finding 2, using the existing ledger entry rather than creating another. Prevention: share the pinned Gateway grammar between author validation and runtime tests.

5. **Guidance drift: the project allowlist omits an accepted dependency.** `AGENTS.md:82` permits the EventStore client, Contracts libraries, and the EventStore.Contracts closure. Core directly references `JsonSchema.Net` (`src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj:11`), and the tracked dependency policy permits 9.4.0 (`tools/dependency-policy.json:7,32`); Story 1.3 requires it (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:300-305`). The mismatch is already logged at `_bmad-output/implementation-artifacts/deferred-work.md:13`. **Disposition:** fix now as guidance reconciliation, keeping the dependency decision. Prevention: compare managed project context with executable dependency policy on each allowlist change.

6. **Contract wording drift: String identifiers have two definitions.** `IdentifierKind.String` documents non-empty strings (`src/Hexalith.McpCli.Abstractions/IdentifierKind.cs:11`), while Story 1.3 explicitly decided String kind admits any string (`_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md:83`). `SchemaDeriver` adds no `minLength` for marked String identifiers (`src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:299-310`); a compiled probe accepted an empty marked, non-routing identifier. Aggregate identifiers have a separate non-empty check (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:202-214`). **Disposition:** defer a product/architecture decision and reconcile the text or schema accordingly; this contradiction alone does not establish a runtime failure.

The project reference graph follows the architecture's Abstractions → Core → adapters direction (`src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj:7-13`; `src/Hexalith.McpCli.Mcp/Hexalith.McpCli.Mcp.csproj:7-8`; `src/Hexalith.McpCli/Hexalith.McpCli.csproj:20-28`; architecture spine AD-1/AD-2 at lines 44-68). The 530-line `SchemaDeriver.cs` was inspected as the largest relevant production file; its exporter, transform, and converter checks are closely related, so size alone is not a god-class finding. No separately evidenced duplication or architecture cycle was found in this scope. The production Catalog 500 ms CI gate belongs to Story 4.11 (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:1393,1414-1416`), so it is not counted as an Epic 1 failure.

### Diff review and verification lens

The adversarial, edge-case, and verification-gap lenses independently surfaced findings 1 and 2; the adversarial lens also reproduced findings 3 and 4. Findings were rechecked against current source and compiled or validator probes before routing. A separate behavior check found that loopback uses Python equality for `equals` assertions (`tools/conformance-vectors/v1/run_loopback.py:52-69`) and document/request parity (`:414-427`). A direct `_assert_result({"flag": True}, {"path":"/flag","operator":"equals","value":1}, ...)` probe returned successfully, although JSON boolean and number values differ. **Disposition:** fix now before relying on this CI gate; use type-preserving JSON comparison and add a `true` versus `1` negative case. The runner was examined outside the staged code-review diff.

## Behavior verification

- `bash tools/conformance-vectors/v1/run-sample-validation.sh Release` exited 0: 49 Python tests passed and three sample vectors validated against a newly packed exact-ID/version synthetic Contracts artifact.
- `bash tools/conformance-vectors/v1/run-sample-loopback.sh` exited 0: the host built with zero warnings/errors; 49 Python tests passed; `sample.create-item`, `sample.get-item`, and `sample.rename-item` passed out-of-process CLI/MCP discovery, reset loopback Gateway requests, documents, and error parity. This is scripted Gateway behavior, not a live EventStore semantic effect; Story 4.13 owns the live lane (`tools/conformance-vectors/v1/README.md:79`).
- `dotnet test tests/Hexalith.McpCli.Core.Tests/Hexalith.McpCli.Core.Tests.csproj --configuration Release` passed 173/173. The Analyzer and Manifest project commands with the same configuration passed 19/19 and 8/8. These tests do not cover the vector gaps above.
- Direct probes reproduced omitted `projectionType`, invented request fields, and malformed tenant syntax passing the author validator; a valid null Query vector failing it; and a wrong-type loopback assertion passing. No live Aspire topology was run: Story 1.8 explicitly does not require it (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:478-480`).

## Previous-retro follow-through

No previous epic retrospective exists, so there is no previous-retro item to transition. Sprint status has older readiness actions for Epic 1 (`_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml:91-105`). Structural seed files exist, and the Builds reference now pins `JsonSchema.Net` 9.4.0 (`references/Hexalith.Builds/Props/Directory.Packages.props:183`); the combined Builds action also asks for the later `HexalithMcpCliVersion` addition, for which no current pin was found. Those legacy statuses remain unchanged without a human transition decision.

## Action items

These are proposals for the normal development loop; this retrospective does not apply code or spec fixes.

1. **McpCli maintainer — remediation:** support every Catalog-valid Query JSON root shape, including `null`, in v1 vectors and add validator/loopback regression cases (finding 1).
2. **McpCli maintainer — remediation:** require complete and valid Gateway request expectations, including Query `projectionType`; reject unknown Gateway-owned fields and invalid tenant syntax; cover each call position (findings 2–4).
3. **McpCli maintainer — remediation:** compare JSON values by type in loopback assertions and CLI/MCP parity, with boolean-versus-number negative coverage (runner behavior check).
4. **McpCli maintainer — guidance reconciliation:** align the managed project allowlist with the accepted `JsonSchema.Net` pin and dependency policy, keeping shared entry points synchronized through their managed workflow (finding 5).
5. **Product/architecture owner — contract decision:** decide whether marked, non-routing String identifiers may be empty, then reconcile `IdentifierKind` documentation and Story 1.3's schema decision (finding 6).

## Acceptance verdict

**Rejected (machine verdict; declared criteria).** All stories are marked done and the Catalog, analyzer, manifest, and sample loopback evidence is substantial. Yet Story 1.8 calls for a versioned, closed contract fixing compatible Payload inputs and expected Gateway requests (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:482-497`). The current format rejects a Query Payload its built Catalog accepts (finding 1), while offline approval accepts request expectations missing projection routing or containing impossible fields (findings 2–3). These are open blocking criteria failures. A human acceptance decision can override the machine verdict; none was supplied during this run.

## Open questions

- Should String-kind marked identifiers allow empty strings outside the aggregate-identifier role? The story decision and public enum comment disagree (finding 6).
- After findings 1–3 are remedied, should v1 be tightened in place under its compatibility policy, or should maintainers publish a new format directory? `tools/conformance-vectors/v1/README.md:3` permits tightening malformed v1 inputs but calls for a new directory for incompatible formats.
