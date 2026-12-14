# Deferred Work

## Deferred from: code review of spec-1-1-declare-a-module-and-its-operations.md (2026-09-23)

- **The `KebabCase` helper cannot be shared with the `netstandard2.0` analyzer.** `src/Hexalith.McpCli.Abstractions/KebabCase.cs:17` uses `ArgumentException.ThrowIfNullOrWhiteSpace` and range slicing (`[..^n]`). The architecture requires one helper shared by the Catalog and the analyzer. The analyzer is `netstandard2.0`, and the Abstractions package is `net10.0` only. Story 1.7 must choose between linked source and multi-targeting, and add a `netstandard2.0` compile check so the naming rule cannot fork.
  status: resolved before this batch. The analyzer links the catalog’s KebabCase source and compiles it under netstandard2.0.
- **Bootstrap releases remain possible after paired releases start.** `scripts/release-request.py:12` (`validate_request`) and `scripts/verify-release-source.py:39` accept `bootstrap` without checking whether `Hexalith.McpCli` has already been published. That cannot happen yet because `paired` always fails. The paired-release story must make bootstrap fail once the tool package exists, or it could split the AD-17 single version line.
  status: resolved before this batch. Central publication superseded the former module bootstrap and paired release scripts.
- **StyleCop header rule vs practice.** The Code style row in the architecture spine requires a StyleCop header. No new `.cs` file has one, and sibling Tenants does not use them either. Either amend the spine or adopt headers (with `StyleCop.Analyzers`) across the repo.
  status: done 2026-11-24
  resolution: The architecture spine records the conventions enforced in this repository and drops the unused StyleCop header requirement.
- **No rule for non-canonical names.** `HexalithModuleAttribute.Name` and the `Name` override on `HexalithCommand` and `HexalithQuery` are taken as written. A value such as `Inventory`, `tls_config` or `a.b` would break the `<module>.<operation>` split or produce non-canonical Operation Names. The PRD and architecture define no diagnostic category for this. Stories 1.4 and 1.5 should add one, possibly with an `IsCanonical` helper next to `KebabCase`.
  status: resolved before this batch. CatalogTests covers invalid module and operation names.
- **No diagnostic for a type with both operation attributes.** A type can carry both `[HexalithCommand]` and `[HexalithQuery]`, which makes its kind (write or read) ambiguous and would defeat the read-only filter. No Catalog diagnostic category covers this case. Stories 1.4 and 1.5 should add one.
  status: resolved before this batch. The Catalog rejects the declaration with conflicting_operation_kinds, covered by CatalogTests.

## Deferred from: code review of spec-1-3-derive-the-operation-s-json-schema.md (2026-09-25)

- **The CLAUDE.md dependency allowlist omits `JsonSchema.Net`.** `src/Hexalith.McpCli.Core/Hexalith.McpCli.Core.csproj` references `JsonSchema.Net`, which is outside the transitive closure of `Hexalith.EventStore.Contracts`. The story spec and the architecture spine approve it as a pinned Stack package, so update the shared `AGENTS.md` baseline (and its synced copies) to name it.
  status: done 2026-10-10
  resolution: The bmad-project-context refresh made the `AGENTS.md` policy line (and its synced copies) name `tools/dependency-policy.json`, which lists `JsonSchema.Net`, as the allowlist.
- **`PayloadValidator` may fail open.** `PayloadValidator.Validate` previously built violations only from nodes that carry `Errors`, and `IsValid` is `Violations.Count == 0`. An invalid `List` evaluation without an error message would therefore pass.
  status: resolved (2026-11-23). An invalid evaluation always produces a violation. `SchemaTests.InvalidSchemaEvaluationWithoutErrorsReportsRootViolation` exercises the production List evaluation path with a test keyword that reports failure without a message. See [verification](../implementation-artifacts/spec-harden-request-validation.md#verification).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md`
  summary: `/pushall` step 3 commits submodule changes on a detached HEAD with `git add -A`, so step 4's checkout orphans the commit and untracked files can be staged.
  evidence: `.claude/skills/pushall/SKILL.md` (and its three copies) runs `add -A && commit` in step 3 before `checkout <default-branch>` in step 4; root-declared submodules are normally checked out detached.
  status: done 2026-11-24
  resolution: The four repository workflow copies require a recovery branch before committing detached work, stage only reviewed paths, and preserve unrelated changes. A disposable Git case verified recovery and explicit staging.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md`
  summary: `/pushall` uses fixed commit messages without commitlint validation, and `allowed-tools: Bash(git *)` blocks both commitlint and the validation step 7 requires.
  evidence: CLAUDE.md requires validating every assistant-used commit message with the pinned commitlint CLI; `build: merge <ref> into <default-branch> via /pushall` is never validated and may exceed header length for long ref names.
  status: done 2026-11-24
  resolution: All repository workflow copies require validating the exact commit file for ordinary, gitlink, and merge commits. The procedure documents the pinned Builds guard, retained evidence, and cleanup of uncommitted merges. The guard accepted the valid fixture and rejected the invalid one.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-derive-the-operation-s-json-schema-plan.md`
  summary: Story 1.5 must report free-form Payload members (`object`, `JsonElement`, `JsonNode`, and collections of them) as a "free-form member" declaration diagnostic rather than the generic "opaque" wording; the resolved review decision keeps rejecting them so every Payload has a closed Schema.
  evidence: `SchemaDeriver.Transform` throws `NotSupportedException` ("Opaque serialized member Data…" / "Opaque element type System.Object…") for these types at src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:182 and :308.
  status: resolved before this batch. CatalogTests exercises the free-form member wording directly.

## Deferred from: code review of spec-1-4-discover-valid-operations-in-one-catalog.md (2026-09-26)

- **Diagnostic categories are chosen by matching exception message text.** `CatalogBuilder.Classify` (`src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs:234`) substring-matches `SchemaDeriver` and `RoutingResolver` messages, so the interface-routing read failure is reported as `invalid_schema`. `IsDeclarationFailure` catches broad BCL exceptions, which can hide internal McpCli bugs as operation exclusions. Several emitted categories (`invalid_module_declaration`, `conflicting_operation_kinds`, `invalid_operation_declaration`, `invalid_operation_name`, `invalid_schema`) are outside the spine taxonomy. Story 1.5 should throw and catch a coded declaration-failure exception and align the categories with the spine.
  status: resolved before this batch. CatalogBuilder and the declaration validators use coded ContractDeclarationException failures.
- **Catalog diagnostic messages drop the failure detail.** `CatalogBuilder.cs:229` and similar sites emit generic messages and discard `exception.Message`, so authors cannot see which member or value failed. Story 1.5's "actionable message" AC should carry the detail.
  status: resolved before this batch. CatalogTests checks the failure detail for rejected declarations.
- **Routing resolution discards which source won.** `RoutingResolver.Resolve` (`src/Hexalith.McpCli.Core/Catalog/RoutingResolver.cs:21`) overwrites attribute values with interface values, so `redundant_value` and `conflicting_value` (a Story 1.5 AC and the spine's "Routing per field" convention) cannot be emitted. `CompetingRouteCommand` and `InterfaceItemQuery` already conflict silently.
  status: resolved before this batch. RoutingResolver returns the selected route and per-field conflicting_value and redundant_value warnings.

## Deferred from: review of story 1.7 while concurrent CLI, settings, and executor work was present (2026-09-27)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Bare boolean CLI switches can be ignored, including the read-only safety flag.
  evidence: `GlobalOptionsBinding.ExplicitFlag` requires a value token, while a bare System.CommandLine boolean option has none; this belongs to concurrent CLI work.
  status: resolved before this batch. ConfigCommandTests.CurrentBindsBareFlagsAndEmitsAllValuesAndSourcesAsync verifies the current binding.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: The settings resolver rejects documented boolean environment values `1` and `0`.
  evidence: PRD addendum §E accepts both, but `SettingsResolver.SelectBoolean` calls only `bool.TryParse`; this belongs to concurrent settings work.
  status: resolved before this batch. SettingsResolver accepts 1 and 0 alongside true and false.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Table format can replace required JSON for describe, send, and query.
  evidence: `CliOutput.WriteAsync` formats every successful document as a table, while PRD FR-12 requires JSON for those verbs; this belongs to concurrent CLI work.
  status: resolved before this batch. The current CLI output contract and tests require JSON for describe, send and query under table format.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Invalid profile paths can be silently treated as absent profiles.
  evidence: `ProfileStore.Read` returns defaults when `File.Exists` is false, which includes a directory or dangling symlink; this belongs to concurrent settings work.
  status: resolved before this batch. ProfileFileTransaction checks the selected destination and refuses directories and symbolic links before reading.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: A profile with more than 32 valid allowed extension keys is rejected.
  evidence: `SettingsResolver` passes the allowlist to `ExtensionValidator.Validate`, whose 32-entry limit is for one submitted command; this belongs to concurrent settings work.
  status: resolved before this batch. A profile can store and resolve 40 valid keys; the 32-entry limit applies to one command. See the "Resolved in the profile and settings follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Executor cancellation is reported as an internal error.
  evidence: `OperationExecutor.ExecuteAsync` catches `OperationCanceledException` in its blanket catch; this belongs to concurrent executor work.
  status: done 2026-11-24
  resolution: The shared executor propagates caller cancellation before or during dispatch and retains sanitized failures for unrelated dependency cancellation. Non-MCP CLI actions exit 130 without error output; MCP lets the session handle cancellation. Core and both heads have regression tests.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Malformed Gateway response identifiers can enter a successful command result.
  evidence: `OperationExecutor` copies response IDs without the ULID validation required by PRD addendum §G. Story 2.9 review loop 3 deferred successful-response hardening under its frozen decision.
  status: done 2026-11-24
  resolution: Core requires a present acknowledgment message ID to be canonical. Both heads preserve HTTP 200 and 202 and the submitted correlation ID in the error. Omitted or null IDs still fall back to the submitted message ID. Tests assert output schemas and one request per invocation.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Malformed Gateway paging metadata can enter a successful query result.
  evidence: `OperationExecutor` copies paging values without checking a nonempty cursor or numeric constraints. Story 2.9 review loop 3 deferred successful-response hardening under its frozen decision.
  status: done 2026-11-24
  resolution: Core checks positive page size, nonnegative offset and count, and a nonempty continuation cursor after SDK decoding. The shared error keeps the actual HTTP status. CLI and both MCP protocol revisions test valid and malformed paging against the advertised result schema.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Concurrent CLI and settings paths lack focused behavior tests.
  evidence: No current test covers settings precedence, bare boolean switches, boolean environment values, or the format behavior described in PRD FR-12.
  status: resolved before this batch. `SettingsAndRegistrationTests` covers settings precedence and the documented boolean environment values, `ConfigCommandTests.CurrentBindsBareFlagsAndEmitsAllValuesAndSourcesAsync` covers bare switches, and `CliOutputContractTests` covers the FR-12 format rules.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: A null or blank executor operation can become an internal error instead of input validation.
  evidence: Executor lookup calls `CatalogService.Describe`, which throws for a blank operation and is caught as `internal_error`; this belongs to concurrent executor work.
  status: resolved before this batch. Both heads refuse a missing or blank operation before the executor: the MCP request filter returns JSON-RPC `InvalidParams` for `send_command` and `run_query`, and the CLI returns `invalid_arguments`. `McpExecutionTests.BlankExecutionOperationsUseInvalidParametersAsync` (added 2026-11-24) covers both tools and protocol revisions with zero Gateway calls.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: An explicit Query aggregate ID can override the Operation's declared constant.
  evidence: `call.AggregateId ?? accessorId ?? operation.AggregateIdConstant` prefers the caller value without checking conflict; this belongs to concurrent executor work.
  status: resolved (2026-11-23). See [the query follow-up](#resolved-in-the-query-contract-follow-up-2026-11-23).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: A whitespace query cursor can be sent with an offset.
  evidence: `ValidateQueryArguments` checks cursor length and a nonblank cursor with offset, but does not reject a supplied blank cursor; this belongs to executor work.
  status: resolved (2026-11-23). See [the query follow-up](#resolved-in-the-query-contract-follow-up-2026-11-23).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Config output reveals the full value of tokens four characters or shorter.
  evidence: `ProfileStore.MaskToken` preserves the first four characters regardless of token length; this belongs to profile work.
  status: resolved (2026-11-23). See the "Resolved in the profile and settings follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: The conformance runner accepts unexpected fields in captured Gateway requests.
  evidence: `run_loopback.py:_expect_fields` checks only expected dictionary keys, leaving extra envelope or routing fields unchecked; this belongs to conformance work.
  status: resolved (2026-11-23). `_expect_fields` now rejects unexpected keys recursively for each head. The loopback tests cover extra envelope and Payload fields, wrong paging types and escaped error pointers. See [the loopback evidence follow-up](../implementation-artifacts/spec-close-loopback-evidence-deferrals.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Conformance vectors can pass when both Heads omit a required public result field.
  evidence: The runner compares CLI and MCP documents and executes vector-specific assertions without an unconditional check of the command and query result shape; this belongs to conformance work.
  status: resolved (2026-11-23). `_run_step` now checks the required result contract independently for each head before vector assertions. Existing tests remove each required Command and Query field and verify that matching incomplete results still fail. See [the loopback evidence follow-up](../implementation-artifacts/spec-close-loopback-evidence-deferrals.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: The unsupported HTTP transport error omits the promised release timing.
  evidence: `CliRunner.RunMcpAsync` says only that stdio is available, while the PRD requires a message naming the next release; this belongs to CLI work.
  status: resolved (2026-11-23). See the "Resolved in the operator help follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Bearer authentication is not checked at the Gateway request boundary.
  evidence: The CLI command parity test uses a null token and has no Authorization header assertion; removing `StaticBearerTokenHandler` would leave it passing. This belongs to hosting and CLI work.
  status: resolved (2026-11-23). `ConfigCommandTests.OneSourceGatewayUrlAndTokenReachOnlyThatGatewayAsync` checks the exact Bearer header at the loopback Gateway for CLI send/query and MCP. It also covers the no-token case and ensures only the selected Gateway receives the request. See [the loopback evidence follow-up](../implementation-artifacts/spec-close-loopback-evidence-deferrals.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: Returned paging cursors are not verified in CLI and MCP query documents.
  evidence: Query parity uses a Gateway response without paging, while the Core test inspects only the in-memory result; this belongs to query work.
  status: resolved (2026-11-23). See the "Resolved in the CLI and MCP execution follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-warn-on-missing-operation-descriptions-at-build-time-plan.md`
  summary: MCP operation-kind filtering is not verified through the handler.
  evidence: Core filtering is tested, but MCP parity calls `list_operations` without `kind`; this belongs to MCP work.
  status: resolved in Story 3.1 (2026-10-11); `McpProtocolTests.DiscoversAndCallsWithTheCoreDocumentAsync` lists `sample` operations through the SDK with no `kind`, `read`, and `write`, and pins the `invalid_arguments` document for `kind: "Read"`.

## Deferred from: resumed review of story 1.8 (2026-09-27)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance offset validation lacks the runtime Int32 maximum.
  evidence: Medium; both baseline 9b3b099bf117eac880b9b6e12422990a168519eb and the reviewed schema accept offset 2147483648, while RunQueryArguments.Offset is int?. Align this existing range gap before downstream runner compatibility acceptance.
  status: resolved in Story 1.8 (2026-09-27); the schema enforces 2147483647, with boundary and every-call-position regression coverage.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Integral floating-point paging accepted by JSON Schema is rendered as an invalid CLI integer.
  evidence: Medium; both validator versions accept pageSize 1.0; run_loopback.py _call_args uses str(value), yielding --page-size 1.0. Story 4.11 should normalize accepted integral numeric values or settle an explicit representation rule.
  status: resolved in Story 1.8 (2026-09-27); all contract integer fields require integer JSON tokens through the shared validator's strict type checker.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance paging comparisons equate booleans with integers.
  evidence: Medium; both validator versions accept expectedGateway.body.paging.pageSize true for envelope.pageSize 1 because validate.py _check_step uses Python dictionary equality. Distinguish JSON boolean and number types before downstream request-consistency acceptance.
  status: resolved in Story 1.8 (2026-09-27); expected paging must match supplied keys, types, and values at every call position.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance cursor limits count Unicode code points while Core counts UTF-16 units.
  evidence: Medium; both validator versions accept 3000 emoji, while OperationExecutor.ValidateQueryArguments rejects their 6000 UTF-16 units. Align the pre-existing schema/runtime limit before downstream compatibility acceptance.
  status: resolved (2026-11-22). Offline validation counts UTF-16 units at every call position and tests the 4096/4097 boundary with supplementary characters. Replay preserves cursor strings that look like CLI options.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance extension inputs omit fixed runtime restrictions.
  evidence: Medium; both validator versions accept 33 matching extensions. ExtensionValidator also checks key grammar, 100-character keys, 1000-character values, forbidden content and 4096 total UTF-8 bytes; these restrictions are absent from the existing contract tooling independently of the deployment allowlist.
  status: resolved (2026-11-22). The shared offline validator now checks the fixed Core rules at every call position, including exact count, length and UTF-8 byte boundaries.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Expected Gateway fields can contradict absent optional envelope inputs.
  evidence: Medium; both validator versions accept invented expected extensions with no supplied extensions and expected paging with no supplied paging. Core maps these fields directly from the missing inputs; extend the existing presence-only consistency checks before downstream acceptance.
  status: resolved in Story 1.8 (2026-09-27); absent extensions and paging must remain absent in request expectations, including empty and null expectations.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance expected requests can contain known fields belonging to the other operation kind.
  evidence: Medium; both validator versions accept idempotencyKey in a query expectedGateway.body although query request construction has no such field. Preserve open Module data while checking incompatible known request fields before downstream compatibility acceptance.
  status: resolved in Story 1.8 (2026-09-27); known Command-only and Query-only request fields are rejected on the opposite kind while arbitrary Module data remains open.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance routing inputs omit unconditional Gateway identifier syntax and length restrictions.
  evidence: Medium; both validator versions accept entityId / in the envelope and expected request, while RoutingResolver.IsAggregateId rejects it. Apply common routing constraints independently of Module payload identifier kinds before downstream compatibility acceptance.
  status: resolved (2026-11-22). `schema.json` applies the Gateway identifier definition to aggregate and entity identifiers in both the envelope and expected request. The all-position grammar regression passed.

## Deferred from: Story 1.8 follow-up review (2026-09-27)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Conformance envelope ULIDs require uppercase while the pinned runtime parser also accepts lowercase.
  evidence: Medium; both baseline 9b3b099bf117eac880b9b6e12422990a168519eb and current schema reject 01j9mzhxt3rkm0vwxrxgsjdatk; the review's ByteAether.Ulid 1.4.1 probe accepts it. Resolve the existing v1 representation rule during downstream compatibility work.
  status: resolved (2026-11-23). Core compares the supplied value with the parsed identifier’s canonical uppercase form. Offline tests reject lowercase and mixed-case correlation and idempotency IDs at every call position. See [verification](../implementation-artifacts/spec-preserve-conformance-replay-evidence.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Python parsing can silently underflow Module-owned numeric tokens before conformance execution.
  evidence: Medium; baseline and current validator accept raw 1e-400 as 0.0. The unchanged runner also uses json.loads and json.dumps, losing the original value; settle supported numeric representation or precision preservation in runner work.
  status: resolved (2026-11-23). Validation, replay and retained observations preserve `1e-400` as a nonzero JSON Number. See [verification](../implementation-artifacts/spec-preserve-conformance-replay-evidence.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-module-authors-can-publish-discoverable-operations/tickets/story-define-and-validate-the-conformance-vector-contract-plan.md`
  summary: Offline vector validation accepts Payload nesting deeper than the execution parser supports.
  evidence: Medium; baseline and current validator accept 65 nested arrays, while OperationExecutor uses JsonDocument.Parse with the default depth limit. The review reproduced the runtime rejection; add Payload depth compatibility to Story 4.11 acceptance.
  status: resolved (2026-11-22). `validate.py` measures Payload depth independently of vector framing. Array depths 64 and 65 are tested at every call position, with a separate 500-level object case.
- source_spec: `_bmad-output/implementation-artifacts/spec-remediate-epic-1-conformance-gaps.md`
  summary: Conformance Number comparison may lose distinctions beyond binary floating-point precision.
  evidence: Unverified medium; Python rounds some finite decimal/exponent tokens before comparison and execution, but the approved intent does not define arbitrary-precision Number semantics. An explicit representation and precision decision would settle whether lossless parsing is required.
  status: resolved (2026-11-23). Assertions and request comparisons distinguish accepted decimal values at full precision and accept equivalent numeric encodings. See [verification](../implementation-artifacts/spec-preserve-conformance-replay-evidence.md).
- source_spec: `_bmad-output/implementation-artifacts/spec-remediate-epic-1-conformance-gaps.md`
  summary: Conformance extension inputs do not mirror all fixed runtime extension restrictions.
  evidence: Medium; the unchanged vector schema accepts keys and sizes that ExtensionValidator rejects, including path-like keys, count, per-value, injection, and total UTF-8 limits. This behavior predates the remediation and needs a separate compatibility change.
  status: duplicate of the resolved fixed-runtime-extension entry under the resumed review of Story 1.8 (2026-09-27).
- source_spec: `_bmad-output/implementation-artifacts/spec-remediate-epic-1-conformance-gaps.md`
  summary: Migration planning artifacts disagree on inventory dispositions, v1 scope, retirement claims, and the no-new-proprietary-surface rule.
  audit: On 2026-11-22, the owner approved the exact Story 5.11 reconciliation and audit, and upstream integration was verified. Closure of this audited gate awaits a separate owner resolution.
  evidence: Medium; the concurrent planning-history advance left AD-21 and Story 4.5 on include/exclude-only semantics, conflicts over EventStore Admin timing and temporary exceptions, and stale PRD wording and metrics. Reconcile the architecture, PRD, epics, and authoritative agent baseline together.
  status: done 2026-11-24
  resolution: The current README, release status, architecture, PRD, epics and Epic 5 context agree with the pinned owner-approved AI.Tools migration plan 1.3.0, published inventories and outstanding removal and release-note gates.

## Deferred from: code review of spec-2-1-inspect-effective-session-settings.md (2026-09-28)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-inspect-effective-session-settings-plan.md`
  summary: Profile-management verbs can read or mutate a second profile snapshot after invocation settings were resolved.
  evidence: This predates Story 2.1: `config profile list|add|remove`, `config use`, and `config set` operate on `ProfileStore` inside the action after `RunAsync` resolved format/output from an earlier snapshot, so a concurrent writer can make the displayed or mutated state inconsistent with those invocation settings; profile-management transaction and snapshot semantics belong to Stories 2.2 and 2.3.
  status: resolved before this batch. `config profile`, `config use` and `config set` resolve only presentation settings, never read the profile store before their action, and read or mutate one snapshot inside it.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-inspect-effective-session-settings-plan.md`
  summary: Profile-management verbs cannot repair the configuration that blocks them.
  evidence: Pre-existing: `config profile add/remove/use/set` run through `CliRunner.RunAsync` settings resolution, so a missing `EVENTSTORE_PROFILE` or a corrupt `mcpcli.json` blocks the very verbs that would repair it; address with Stories 2.2/2.3.
  status: resolved before this batch. Profile-management verbs ignore `--profile` and `EVENTSTORE_PROFILE`, so a missing selected profile no longer blocks them. A malformed, unsupported or linked store is still refused without rewriting, by design.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-inspect-effective-session-settings-plan.md`
  summary: A nonblank output path can fail only after a Gateway action has completed.
  evidence: Pre-existing: `--output` is not validated before execution, so `send` can reach the Gateway and then fail writing the result file in `CliOutput.WriteAsync`; output-file preflight and retained-handle semantics belong to Story 2.11 output routing, and the frozen Story 2.1 intent excludes execution behavior changes.
  status: resolved in Story 2.11 (2026-10-10); predictable output failures are preflighted before the Gateway call. Runtime write failures remain tracked in this ledger under the Story 2.11 accepted-send entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-inspect-effective-session-settings-plan.md`
  summary: Cancellation during MCP host startup is mapped through the generic startup-error path.
  evidence: Pre-existing: cancellation while `host.RunAsync` is starting in `RunMcpHostAsync` falls into the generic catch and reports `internal_error` exit 2 instead of a clean exit; clean stdio lifecycle cancellation belongs to Epic 3.
  status: resolved (2026-11-23). See the "Resolved in the CLI and MCP execution follow-up (2026-11-23)" table.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-inspect-effective-session-settings-plan.md`
  summary: Offline CLI actions can still depend on unrelated application configuration loaded by the default Host builder.
  evidence: Pre-existing: `HostFactory.CreateHost` uses `Host.CreateApplicationBuilder()`, which loads content-root `appsettings*.json` and every environment variable (including `EVENTSTORE_ADMIN_*`) into an unused `IConfiguration`; consider `Host.CreateEmptyApplicationBuilder` in a separate hosting hardening change.
  status: done 2026-11-24
  resolution: The CLI and MCP host start from an empty host builder, so content-root `appsettings*.json` files and unrelated environment variables never enter host configuration. CLI tests run discovery, profile listing, `config current` and MCP startup beside malformed `appsettings*.json` files and check that the MCP host configuration has no entries.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-inspect-effective-session-settings-plan.md`
  summary: Verb-action I/O failures are reported as configuration errors with raw exception text.
  evidence: Pre-existing: `CliRunner.RunAsync`'s outer catch maps any `IOException`/`UnauthorizedAccessException`/`InvalidDataException` thrown by a verb action (for example an output-file write) to `configuration_invalid` with the raw exception message, which can include absolute home paths; the baseline catch wrapped the action too. Address with Story 2.9 stable failure documents.
  status: resolved in Story 2.9 (2026-10-05); host setup failures and action I/O return a fixed `internal_error`, only profile validation raised inside a `config` action stays `configuration_invalid`, and a missing or unreadable `@file` is `invalid_arguments`. `ExecutionFailureCommandTests` and `ConfigCommandTests.MalformedApplicationConfigurationUsesSafeInternalErrorAsync` cover payload files, profile action I/O, failed result writes, and malformed host configuration without leaking paths.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-add-and-select-a-private-profile-plan.md`
  summary: Blank or empty names for `config profile remove` and `config set` fail as `invalid_arguments`, while `add` and `use` report them as `configuration_invalid`.
  evidence: `CliRunner` `remove`/`set` still guard with `string.IsNullOrWhiteSpace`, whereas Story 2.2 routes a supplied invalid `add` name to `ProfileStore.ValidateName`; Story 2.2's frozen intent excluded `set`/`remove` semantic changes, so align them in Story 2.3.
  status: resolved in Story 2.3 (2026-09-29); `remove` and `set` report `invalid_arguments` only for absent arguments and send every supplied value to `ProfileStore` validation (`configuration_invalid`).

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-add-and-select-a-private-profile-plan.md`
  summary: `config profile add` silently ignores `--tenant`, `--actor`, and `--allow-tenant-override` instead of storing or rejecting them.
  evidence: Pre-existing: `add` builds `ConnectionProfile(input.Url, input.Token, input.Format)` per AD-14, so global operator flags succeed without effect; decide in Story 2.3 whether to store them or reject them as `invalid_arguments`.
  status: resolved in Story 2.3 (2026-09-29); an explicit `--tenant`, `--actor`, or `--allow-tenant-override` on `add` fails as `invalid_arguments` naming the first offending flag, points to `config set`, and writes nothing.

## Deferred from: implementation of spec-2-3-update-and-remove-profiles-safely.md (2026-09-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: No run has executed Story 2.3's Windows evidence. The Core ACL tests (`WindowsProfileFilesHavePrivateAcls`, `WindowsTemporaryFileHasPrivateAclBeforeTokenBytesAreWritten`) skip off Windows, and the CLI process tests `ConcurrentSetProcessesPreserveBothValuesAsync` and `VerbsNeverOpenAdminProfilesAsync` skip on Windows, so AD-14's Windows ACL, cross-process locking and admin-isolation guarantees have no executed Windows evidence.
  evidence: `.github/workflows/ci.yml` runs only on `ubuntu-latest`; on Linux the Core tests show 2 skipped (the ACL tests), confirmed by the second-pass verification-gap review. A `windows-latest` job alone is not enough: the process tests redirect HOME/USERPROFILE, which `Environment.GetFolderPath(SpecialFolder.UserProfile)` ignores on Windows (known-folder API), so the CLI also needs a home override that Windows honors before those tests can run there. The pre-existing read-only `CurrentExecutableReadsProcessEnvironmentAsync` likewise reads the developer's real `~/.eventstore/mcpcli.json` on Windows (the mutating `ExecutableStoresAtPrefixedTokenVerbatimAsync` case is the entry below). Adding the Windows job and the home override is shared CI and hosting infrastructure outside a profile story, and Story 4.16 owns it: its Windows installation check now also runs the Core and CLI test suites with a Windows-honored home override (seventh-pass review decision, 2026-09-29), so the Story 2.3 Linux/Windows ACL criterion gets executed evidence before v1 release. This entry also traces the second-pass review's "no run has executed the Windows ACL tests" deferral.
  status: resolved by Story 4.16 staging run 40869271473 at source `00680e93423521053b7e7d4a2c39fdcaf3345cc1`; actual Windows Core and CLI suites passed, including both ACL tests, the new inheritance regression, concurrency/admin-isolation processes and output preflight cases. Source/hash-bound XML and captures are retained in `evidence/story-4-16/hosted-20261029/accepted-00680e9/`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: System.CommandLine parse errors on config verbs and query numeric options print help to stdout, echo the unmatched token on stderr, and exit 1 instead of a single error document with exit 2.
  evidence: Reproduced on the Release build: `config set dev tenant a b` prints the `set` help on stdout and `Unrecognized command or argument 'b'.` on stderr with exit 1. Pre-existing default ParseErrorAction; it breaks the epic's "stdout holds only the result document, exit 2 when no result" rule and can echo a mistyped positional secret. The same parse failure also bypasses the `config profile add` operator-flag refusal, so these cases never report `invalid_arguments` with exit 2: `add dev --url U --tenant` (no value; help on stdout, exit 1; second-pass acceptance audit), `add dev --url U --allow-tenant-override yes` (`Unrecognized command or argument 'yes'.`, help on stdout, exit 1) and `add dev --url U --tenant=` (`Required argument missing`, exit 1), the last two reproduced on the Release build in the fifth-pass review. Story 2.6's query paging options fail the same way: `--offset 2147483648` and `--page-size abc` on `query string-fixture.list-items --payload '{}'` print usage on stdout and a parse error on stderr with exit 1, before any executor call (Story 2.6 implementation review and code review, 2026-10-02). Test these through `QueryCliHarness` over the fixture catalog: the production CLI enrolls no Contracts, so once parsing is fixed the same command there exits 2 with `catalog_empty` and could pass for a fix. Owned by Story 2.11 (predictable output and exit codes); include every case above in that story's tests.
  status: resolved in Story 2.11 (2026-10-10); `CliOutputContractTests.ParserFailuresUseSafeDocumentsAsync` and `QueryCliHarness` cases verify one safe `invalid_arguments` document at exit 2, with no usage or token echo.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: Pre-existing process-level CLI tests redirect HOME/USERPROFILE, which Windows ignores, so running them on Windows mutates the developer's real `~/.eventstore/mcpcli.json`.
  evidence: `Environment.GetFolderPath(SpecialFolder.UserProfile)` uses the known-folder API on Windows, not USERPROFILE; `ExecutableStoresAtPrefixedTokenVerbatimAsync` (ConfigCommandTests) adds a `dev` profile to the real store there. Story 2.3's new process tests skip on Windows; the pre-existing one predates this story.
  status: resolved by Story 4.16; child processes use `MCPCLI_HOME` and the complete Windows CLI suite passed in staging run 40869271473. The preceding evidence entry retains the exact source and actual runner XML.

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md, third pass (2026-09-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: A stored `tenant` or `actor` cannot be cleared. `config set dev tenant ""` fails validation, and the only way back is `config profile add`, which replaces the whole record and drops the token, format and allowed extensions.
  evidence: `ProfileStore.Set` assigns the value as given, and `ValidateProfile` rejects a blank tenant or actor. Story 2.3's frozen Never forbids a field-unset verb, and the new `add` operator-flag error sends users to `config set`. By design for v1, but no story owns the clearing path yet.
  status: done 2026-11-25
  resolution: `config set PROFILE tenant --clear` and `config set PROFILE actor --clear` remove the named setting through the existing locked mutation and output preflight. Tests verify preservation of the other settings and active profile, and full refusal documents. See [implementation](../implementation-artifacts/spec-clear-stored-profile-identity.md).

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md, fifth pass (2026-09-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: Profile-management success documents serialize `"activeProfile": null`, although addendum §G and the Epic 2 output rule require absent optional members to be omitted.
  evidence: `McpCliJson.Result` has no `WhenWritingNull`. Story 2.2's matrix specifies `use --clear → null`, and `ConfigCommandTests.ListUseAndClearMaskEveryTokenAsync`, `RemoveClearsOnlyItsOwnSelectionAsync`, and `AddAcceptsOtherGlobalOptionsAsync` assert `JsonValueKind.Null`; the last test also pins the exact result members `name` and `activeProfile`. The planning artifacts need to agree on null or omission before any code changes; Story 2.11 (predictable output) is the natural owner.
  status: resolved (2026-11-23). See the "CLI result output follow-up (2026-11-23)" table.
  prior_status: preserved by Story 2.11 (2026-10-10); its frozen Never rule keeps Story 2.2's explicit `activeProfile: null` clear result. Planning reconciliation remains open.

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md, sixth pass (2026-09-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: `config profile add`, `config set`, and `config profile remove` with an unwritable `--output` path report `internal_error` (exit 2) even though `mcpcli.json` was already changed.
  evidence: `CliRunner` commits through `ProfileStore` before `CliOutput.WriteAsync` writes the success document to `settings.Output`; a missing output directory raises `DirectoryNotFoundException`, which `RunManagementAsync` now maps to `internal_error`; the profile change still precedes the failed output. Pre-existing at baseline `6fe785e`; a retried `remove` then fails as "does not exist". Found in the sixth-pass review of Story 2.3; Story 2.11 (predictable output and exit codes) is the natural owner.
  status: resolved in Story 2.11 (2026-10-10); `CliOutputContractTests` verifies a missing result directory returns the preflight error before `config set` changes the profile.

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md, ninth pass (2026-09-30)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: Profile names still accept a trailing newline, because their validation regex ends in `$`, which in .NET also matches before a final `\n`.
  evidence: `ProfileStore.ProfileNamePattern` (`^[a-zA-Z0-9_-]{1,64}$`, `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:298`) ends in `$`. The ninth-pass blind-hunter reproduced this on the Release build: `config profile add $'dev\n' --url …` exits 0 and stores a separate `"dev\n"` profile; profile load also accepts it (`:63`, `:241`). This name rule predates Story 2.3 (Story 2.2). Fix the remaining profile-name rule with the absolute `\z` anchor and newline rows in the Core and CLI invalid-input theories. Story 2.8 resolved the allowed-extension-key portion of this finding: `ExtensionValidator.KeyPattern` now uses `\z` (`src/Hexalith.McpCli.Core/Execution/ExtensionValidator.cs:89`), with rejection coverage in `ExtensionKeyWithFinalNewlineMakesZeroCallsAsync` (`tests/Hexalith.McpCli.Core.Tests/OperationExecutorTests.cs:501`) and the `ProfileStoreTests` `task-id\n` row (`tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:350`).
  status: resolved in Story 5.3 (2026-11-08); `ProfileStore.ProfileNamePattern` now ends in `\z` (`src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:397`), closing `epic-2-retro-item-2-anchor-profile-names`.
  resolution: `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:529` and `:566` reject `dev\n` at every store entry point and as a stored key without changing profile bytes, and `tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:2530` pins the complete `configuration_invalid` CLI document for `config profile add`, `config use`, `config set` and `config profile remove`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: `config set` stores invalid nonblank profile tenants that cause `send`/`query` to fail when they become the resolved tenant.
  evidence: `ProfileStore.ValidateProfile` (`src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:263`) rejects only blank tenant values. `OperationExecutor` (l.118) checks the resolved tenant with `RoutingResolver.IsTenantDomain`: lowercase ASCII, digits and `-`, 1–64 characters. So `config set dev tenant ACME` or `tenant 'acme corp'` exits 0, and execution fails with "The tenant does not match the Gateway tenant pattern" when that profile tenant becomes the resolved tenant. Fixed-tenant modules use their declared tenant instead of the profile tenant, and this grammar check does not apply to actor values. This is pre-existing Story 2.2 validation. Moving the tenant rule into the store also means deciding whether `--tenant` and `EVENTSTORE_TENANT` are checked at resolution time, so it needs an owning settings or execution story.
  status: resolved (2026-11-23). See the "Resolved in the profile and settings follow-up (2026-11-23)" table.

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md, eleventh pass (2026-09-30)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: The rules for `config set` values and `config profile remove` are documented nowhere a user looks: neither `--help` nor the README gives them.
  evidence: `config set --help` shows bare `<profile> <field> <value>`: the `profile`, `field` and `value` arguments (`src/Hexalith.McpCli/Cli/CliRunner.cs:393-395`) and the `add`/`remove` `name` arguments (l.305, l.318) have no `Description`, unlike the `module` argument of `operations` (l.97). `README.md` never gives the `allowedExtensions` syntax (comma-separated, not trimmed, `""` stores `[]`) or the accepted `allowTenantOverride` values (`true`, `false`, `1`, `0`). It also never says that `tenant` and `actor` cannot be cleared, or that `remove` clears the active selection only when it names the removed profile. Pre-existing: the argument definitions and README coverage predate baseline `6fe785e`. Found by the eleventh-pass blind-hunter; no owning story yet.
  status: resolved (2026-11-23). See the "Resolved in the operator help follow-up (2026-11-23)" table.

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md, thirteenth pass (2026-09-30)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: Result and error documents escape `'`, `<`, `>`, `&` and `+` as `\u00XX`, so raw OS messages and values with those characters reach the terminal escaped.
  evidence: `McpCliJson.CreateResult` (`src/Hexalith.McpCli.Core/Serialization/McpCliJson.cs:103-113`) sets no `Encoder`, so the default HTML-safe `JavaScriptEncoder` applies. Reproduced on the Release build: `config profile list --output /missing/dir/f` prints `"Could not find a part of the path \u0027/missing/dir/f\u0027."`. The thirteenth-pass blind-hunter also reproduced it for `config set` while the lock is held. The ninth-pass patch removed these characters from the new `add` refusal message only. Pre-existing: the encoder predates baseline `6fe785e` and is shared with execution and MCP output, which Story 2.3's Never excludes. Suggested owner: Story 2.11 (predictable CLI output). Fix: set `Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping` (or an equivalent) on the result options, and add focused checks for the specific HTML escapes (`\u0027`, `\u003C`, `\u003E`, `\u0026`, `\u002B`) or the expected decoded message content. Valid JSON control-character escapes must remain permitted.
  status: done 2026-11-24
  resolution: Both heads emit result and error text through `McpCliJson.SerializeText`, which uses the relaxed encoder and then escapes every non-ASCII character. Text stays ASCII for any console code page, while `'`, `<`, `>`, `&` and `+` appear as written. Structured MCP content keeps the shared result options. Core, CLI and MCP tests pin the exact text for both protocol revisions. Story 2.11 had declined the change only within its own frozen scope.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: The README documents no error codes, so a script that branches on `error.code` has no documented contract.
  evidence: `README.md` never mentions `invalid_arguments`, `configuration_invalid`, or the exit codes of any verb. Story 2.3 made a missing positional argument `invalid_arguments` and a supplied but invalid name, field or value `configuration_invalid`, both exit 2; these rules appear only in the spec and tests. Pre-existing: no verb's error codes were documented at baseline `6fe785e`. Story 2.11 owns the exit-code and addendum §G error-document contract. This entry is related to the eleventh-pass documentation entry above.
  status: resolved in Story 2.11 (2026-10-10); `README.md` now lists the public error codes and exits 0, 1 and 2 with their output channels.

## Deferred from: code review of spec-2-3-update-and-remove-profiles-safely.md (2026-10-01)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-update-and-remove-profiles-safely-plan.md`
  summary: A token can be stored in a profile only by passing it as `--token` on the command line, so the secret ends up in shell history and, while the process runs, in `/proc/<pid>/cmdline`.
  evidence: `config profile add` builds the record from parsed flags only (`new ConnectionProfile(input.Url, input.Token, input.Format)`, `src/Hexalith.McpCli/Cli/CliRunner.cs:356`). It ignores `EVENTSTORE_TOKEN` (pinned by `AddIgnoresEnvironmentOperatorSettingsAsync`), response files are disabled (`CliRunner.cs:67`), and `@`-prefixed values are stored verbatim, so there is no stdin, file or prompt source. The README says `add` stores `--token` and "never environment values", but does not mention the argv exposure or that the token is kept as plaintext in `mcpcli.json`, protected only by mode 0600 or the ACL. Pre-existing: this is the Story 2.2 / AD-14 `add` input rule at baseline `6fe785e`. A secret-safe input such as `--token -` or a prompt adds public surface and needs an owning settings story. Found by the final-HEAD blind-hunter review of Story 2.3; no owning story yet.
  status: done 2026-11-25
  resolution: Story 5.16 adds private prompt and redirected stdin entry, locked token rotation, and shared rejection of unsafe HTTP bearer settings. Loopback IP connections bypass HTTP proxies. Tests verify the input, transport, cancellation and concurrent profile update boundaries.

## Deferred from: code review of spec-2-4-browse-the-catalog-from-the-cli.md (2026-10-01)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-browse-the-catalog-from-the-cli-plan.md`
  summary: An empty `--format table` list prints the header followed by a blank row, which a line-oriented script reads as an empty record.
  evidence: `CliOutput.FormatTable` (`src/Hexalith.McpCli/Cli/CliOutput.cs:66-69`) returns `header + Environment.NewLine + string.Join(...)` and `WriteAsync` then writes it with a trailing newline, so `operations marked-empty --format table` (or a `--kind` filter with no matches) prints `NAME\tKIND\tDESCRIPTION`, then an empty line. Pre-existing: the baseline `edc459e` used the same concatenation, and Story 2.4's frozen intent preserves existing rows; `DiscoveryCommandTests.TablesPreserveModuleOperationAndEmptyRowsAsync` now pins `header + NewLine + NewLine`. Suggested owner: Story 2.11 (table rendering AC). Fix: append the separator only when rows exist and update that assertion.
  status: resolved in Story 2.11 (2026-10-10); `DiscoveryCommandTests` verifies an empty table prints only its header and one newline.

## Deferred from: code review of spec-2-5-run-a-valid-query-through-the-gateway.md (2026-10-01)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-run-a-valid-query-through-the-gateway-plan.md`
  summary: The Story 2.5 acceptance criteria in epics.md and epic-2-context.md still require the live query proof to run on the existing EventStore AppHost and root-declared checkouts and to record "the local startup path". The delivered proof was a user-authorized reuse of the running topology.
  evidence: `_bmad-output/initiative-mcpcli/archive-v6/epics.md:665` and the epic-2-context.md "Cross-Story Dependencies" paragraph describe the original plan. The spec's Spec Change Log (2026-10-01) records the user's authorization to reuse the running Tenants AppHost from `/home/administrator/projects/hexalith/tenants` (runtime Tenants `78e0918`, EventStore `19dc1f8`), and `query-spike-2-5.md` records the substitution, with no startup performed. A retrospective (bmad-retrospective) that reads epics.md would check the story against the outdated criterion. Fix: annotate the Story 2.5 AC in epics.md (and regenerate or edit epic-2-context.md) to accept the authorized running-topology proof, or carry the mismatch into the Story 4.8 handoff.
  status: done 2026-11-24
  resolution: The Story 2.5 acceptance criteria in `archive-v6/epics.md` and the epic 2 context accept the original local startup or, as an explicitly authorized exception, a running local EventStore Gateway and Tenants topology. A reuse records the authorization, the running revisions and proof that the relied-on routing and validation sources match the root-declared checkouts. They cite the 2026-10-01 Spec Change Log for the delivered proof.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-run-a-valid-query-through-the-gateway-plan.md`
  summary: The AGENTS.md/CLAUDE.md policy line allows a per-call MCP tenant "only under the operator gate", which is stricter than the approved tenant rule.
  evidence: `AGENTS.md:84` (byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`). epics.md (Story 2.5 tenant AC), epic-2-context.md, the Story 2.5 frozen spec and `OperationExecutor.ResolveTenant` (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:297`) all honor a per-call tenant when no session tenant exists *or* override is enabled. `QueryExecutionTests` pins the no-session case. An agent that follows the policy line could "fix" the executor against the architecture. Pre-existing wording. Fix: edit `AGENTS.md`, copy it to the other two entry points, and run `scripts/check-agent-instructions-sync.sh`.
  status: done 2026-10-10
  resolution: The bmad-project-context refresh rewrote the tenant policy line in `AGENTS.md` and its synced copies to the approved rule, including the per-call tenant used as supplied when no session tenant exists.

## Deferred from: code review of spec-2-6-validate-and-page-query-calls.md (2026-10-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-validate-and-page-query-calls-plan.md`
  summary: A String-kind payload accessor failure points at `/aggregateId`, a member the caller never supplied, while a ULID accessor fails at its payload member; reconcile the pointer for derived identifiers in Story 2.9.
  evidence: `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:216-220` checks the Gateway syntax of the resolved aggregate after accessor extraction and reports `/aggregateId`; ULID identifiers fail earlier through the schema pattern at `/ItemId`. `QueryValidationTests.InvalidStringPayloadAccessorMakesZeroCallsAsync` pins `/aggregateId` for an invalid `LookupQuery.Key`. The frozen Story 2.6 matrix allows `/aggregateId`, but the spec's Code Map says "accessor failures use payload pointers". Pre-existing executor behavior.
  status: resolved in Story 2.9 (2026-10-04); invalid accessor values use the mapped payload pointer, pinned at `/Key` and escaped `/key~1~0` by `QueryValidationTests` and `ExecutionFailureTests`; explicit sources still use `/aggregateId`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-validate-and-page-query-calls-plan.md`
  summary: Envelope violation messages name the path, not the failed rule, so a missing tenant reads as a pattern mismatch and both cursor rules share one message; give each rule its own text in Story 2.9.
  evidence: `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:120` reports "The tenant does not match the Gateway tenant pattern." when no tenant resolved (`IsTenantDomain(null)`); `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:314` reports "Cursor must be at most 4096 characters and cannot be combined with offset." for both an over-long cursor and a cursor-plus-offset conflict. `QueryValidationCommandTests.MissingTenantMakesNoRequestsAsync` and the cursor rows pin both texts and must change with them. Pre-existing executor messages.
  status: resolved in Story 2.9 (2026-10-04); missing tenant, invalid tenant syntax, overlong cursor, and cursor/offset conflict have distinct messages with zero-call coverage in `ExecutionFailureTests` and `QueryValidationCommandTests`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-validate-and-page-query-calls-plan.md`
  summary: Lowercase ULID text reaches the Gateway unchanged and addresses a different aggregate than its canonical uppercase form. Story 2.8 owns the fix; intended rule (user decision, 2026-10-02): reject non-canonical (lowercase) ULID text for aggregate arguments and marked identifiers.
  evidence: `SchemaDeriver.UlidPattern` (`src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:18`) and `Ulid.TryParse` in `OperationExecutor.IsUlid` accept lowercase Crockford text, and the executor forwards it as given. EventStore's `AggregateIdentity` lowercases tenant and domain but keeps `AggregateId` case-sensitive (`ActorId` is `{tenant}:{domain}:{aggregateId}`), so a lowercase query reads an empty or missing projection and a lowercase command would start a split stream. Story 2.6 tests pin the current pass-through and must flip with the fix: the ULID row of `QueryValidationTests.ValidIdentifierBoundariesArePreservedAsync` and `QueryPagingCommandTests.EntityAndTenantBoundaryValuesArePreservedAsync`. Deferred because Story 2.8 owns identifier validation, nothing ships before Epic 4, and Story 2.6 stays test-only; the change renegotiates the frozen `Ulid.TryParse` rule.
  status: resolved in Story 2.8 (2026-10-03); Core rejects non-canonical aggregate and marked ULID text, caller correlation IDs, and idempotency keys before Gateway submission. `ValidIdentifierBoundariesArePreservedAsync` and `EntityAndTenantBoundaryValuesArePreservedAsync` now use canonical uppercase IDs and still assert pass-through. Rejection is covered by `InvalidUlidAggregateArgumentsUseEnvelopePathAsync`, `LowercaseAggregateUlidIsRejectedBeforeGatewayAsync`, `LowercaseAggregateUlidMakesZeroCallsAsync`, and `InvalidEnvelopeUlidFailsBeforeGatewayAsync`.

## Deferred from: code review of spec-2-7-submit-a-command-once.md (2026-10-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-submit-a-command-once-plan.md`
  summary: Decide how to handle a successful Gateway response with an empty or whitespace command message ID.
  evidence: `SubmitCommandResponse.MessageId` is nullable and the EventStore client validates only `CorrelationId` in a successful response. The pre-existing `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:229` expression uses `response.MessageId ?? messageId`, so an empty or whitespace value reaches the accepted document and cannot be used to track the command. Decide whether to fall back to the submitted ID or reject the malformed response before changing the mapping.
  status: duplicate of the resolved Story 1.7 malformed Gateway response identifier entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-submit-a-command-once-plan.md`
  summary: An uncertain command failure (Gateway timeout or unreachable) returns no identifier the caller can use to check the outcome.
  evidence: `EventStoreGatewayClient.CreateTransportException` sets no correlation, `OperationError.FromGateway` copies only `exception.CorrelationId` (`src/Hexalith.McpCli.Core/Execution/OperationError.cs:52`), and the executor's catch (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:34`) drops the message and correlation IDs it generated at `:147-148`. The Gateway status endpoint is keyed by message ID (`CommandStatusController.cs:58`), and callers never supply one, so after the README's "may have reached the Gateway" warning nothing can be polled, even with `--correlation-id`. Story 2.9 froze the decision to add no generated tracking fields to errors and documents the retry warning in README; this remains deferred. Under a caller idempotency key the Gateway tracks status by its own execution message ID (`CommandsController.cs:193`), which can differ from the submitted one.

## Deferred from: build review resumption of spec-2-8-protect-command-identity-and-extensions.md (2026-10-03)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: Extension validation still sorts and visits every entry after a submitted map exceeds the 32-entry limit.
  evidence: `ExtensionValidator.Validate` (`src/Hexalith.McpCli.Core/Execution/ExtensionValidator.cs:22`) adds a count violation but still sorts and visits every entry at `:29`, taking O(n log n) work and building more violations for a request already known to be invalid. This behavior predates Story 2.8; a later cleanup can return after the count failure while preserving the refusal.
  status: resolved (2026-11-23). Core bounds the extension snapshot to 33 entries and returns the count violation before sorting or checking members. `OperationExecutorTests.OversizedExtensionMapStopsBeforeMemberValidationAsync` verifies bounded enumeration, the exact error, and zero Gateway calls with an oversized map containing an invalid value. See [verification](../implementation-artifacts/spec-harden-request-validation.md#verification).

## Deferred from: code review of spec-2-8-protect-command-identity-and-extensions.md (2026-10-03, third pass)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: Planning documents and architecture decisions still prescribe acceptance when `Ulid.TryParse` succeeds, but Story 2.8 renegotiated the rule (Spec Change Log 2026-10-03). Core now also requires canonical uppercase text for ULID aggregates, marked identifiers, CLR `Ulid` properties, and caller correlation and idempotency keys.
  evidence: `_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:103` and `:348`, `_bmad-output/initiative-mcpcli/archive-v6/epics.md:711`, `_bmad-output/initiative-mcpcli/archive-v6/epic-2-context.md:32` and `:34`, and `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:106` (AD-8 aggregate validation) and `:200` (identifier convention) prescribe ULID parsing without the canonical-text requirement enforced by `OperationExecutor.IsCanonicalUlid` (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:361`) and `SchemaDeriver.UlidPattern` (`src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:18`). Reconcile the planning and architecture documents through a correct-course note or epic-context regeneration.
  status: done 2026-11-24
  resolution: `archive-v6/epics.md`, the epic 2 context, the PRD command-identity consequences and spine AD-9 now require canonical uppercase ULID text for `Ulid`-kind identifiers and caller correlation and idempotency keys, matching `OperationExecutor.IsCanonicalUlid` and `SchemaDeriver.UlidPattern`. The PRD Identifiers rule and the spine identifier convention already stated it.

## Deferred from: final build review of spec-2-8-protect-command-identity-and-extensions.md (2026-10-03)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: The pre-existing reachable SQL extension sanitizer alternatives lack independent negative execution tests.
  evidence: `ExtensionValidator.SqlPattern` rejects `UNION SELECT` and a trailing SQL comment through `UNION\s+SELECT` and `--\s*$`. The original `OperationExecutorTests` cases exercised other checks. The `';\s*(DROP|ALTER|DELETE|INSERT|UPDATE|EXEC)` alternative cannot fire alone because the dangerous-character check refuses the apostrophe in values and `KeyPattern` refuses it in keys.
  status: resolved (2026-11-23). Separate SQL cases in `OperationExecutorTests.DangerousExtensionValuesMakeZeroCallsAsync` cover both reachable alternatives. See [verification](../implementation-artifacts/spec-harden-request-validation.md#verification).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: The pre-existing reachable LDAP extension sanitizer alternatives lack independent negative execution tests.
  evidence: `ExtensionValidator.LdapPattern` rejects `)(` (also covering `*)(`) and `|(`. The original `OperationExecutorTests` cases exercised other checks. The `&(` alternative cannot fire alone because the dangerous-character check refuses the ampersand in values and `KeyPattern` refuses it in keys.
  status: resolved (2026-11-23). Separate LDAP cases in `OperationExecutorTests.DangerousExtensionValuesMakeZeroCallsAsync` cover both reachable alternatives. See [verification](../implementation-artifacts/spec-harden-request-validation.md#verification).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: The pre-existing XSS event-handler extension sanitizer alternative lacks an independent negative execution test.
  evidence: `ExtensionValidator.XssPattern` rejects event-handler assignments through `on\w+\s*=`. The original `OperationExecutorTests` cases did not exercise that alternative independently. The `<\s*script`, `<\s*iframe`, `<\s*object`, and `<\s*embed` alternatives cannot fire alone because the dangerous-character check refuses `<` in values and `KeyPattern` refuses it in keys.
  status: resolved (2026-11-23). `OperationExecutorTests.DangerousExtensionValuesMakeZeroCallsAsync` covers an allowlisted event-handler assignment. See [verification](../implementation-artifacts/spec-harden-request-validation.md#verification).

## Deferred from: code review of spec-2-8-protect-command-identity-and-extensions.md (2026-10-03, post-completion pass)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: A ULID-kind query whose declared aggregate constant is not canonical ULID text is advertised as callable without `--aggregate-id`, but calls using that noncanonical constant fail.
  evidence: `CatalogBuilder` checks a query's `AggregateId` constant only with `RoutingResolver.IsAggregateId` (`src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs:193`), never against the module's Identifier Kind. `tests/fixtures/Catalog.Routing.Contracts/ListItemsQuery.cs:7` declares `AggregateId = "routing-list"` in the ULID-kind routing fixture, and `tests/Hexalith.McpCli.Core.Tests/CatalogTests.cs:143` pins `AggregateIdRequired` false, yet `OperationExecutor` rejects that constant at `/aggregateId` (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:216-220`). Passing the same noncanonical constant explicitly also fails; a canonical explicit aggregate overrides the constant at `OperationExecutor.cs:215` and succeeds when the remaining inputs are valid. This behavior predates Story 2.8, which also makes lowercase ULID constants fail. Decide whether Identifier Kind governs query constants (exempt them, or refuse them at catalog build) before Epic 4 declares module queries.
  status: resolved (2026-11-23). See [the query follow-up](#resolved-in-the-query-contract-follow-up-2026-11-23).

## Deferred from: post-completion build review of spec-2-8-protect-command-identity-and-extensions.md (2026-10-03)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: Discovery does not expose a module's Identifier Kind, so callers cannot determine the aggregate format from discovery when an operation has no mapped aggregate property.
  evidence: `src/Hexalith.McpCli.Core/Catalog/ModuleSummary.cs:7` exposes only name, description, and operation count; `src/Hexalith.McpCli.Core/Catalog/OperationEnvelopeDocument.cs:10` exposes only fixed tenant, requirements, and argument names. Both omit Identifier Kind at baseline `1554a84d792a0178a342d62367259999fd45e0b9`, before Story 2.8, even though execution already distinguished ULID-kind and String-kind aggregates. Decide how the public discovery documents and MCP schemas should advertise identifier rules in a later change.
  status: done 2026-11-25
  resolution: CLI and MCP operation descriptions report the declared `envelope.identifierKind` as `ulid` or `string`. The MCP result schema and PRD addendum specify both values. Tests cover operations with no mapped aggregate property. See [implementation](../implementation-artifacts/spec-show-discovery-identifier-kind.md).

## Deferred from: code review of spec-2-8-protect-command-identity-and-extensions.md (2026-10-03, follow-up pass)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: The executor validates caller envelope ULIDs and command extensions before filling and revalidating the payload, while the architecture orders them after fill, revalidation, and the aggregate accessor.
  evidence: AD-9 (`_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:112`) and `_bmad-output/initiative-mcpcli/archive-v6/epic-2-context.md:40` put identifier and extension validation after "fill and revalidate". `OperationExecutor` checks the correlation ID and idempotency key at `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:150-158` and extensions at `:178`, before `Fill` (`:195-198`), final validation (`:202`), and the aggregate check (`:216-220`). Every refusal still makes zero Gateway calls; the visible effect is which violation a multi-fault call reports (a bad extension hides a payload or aggregate violation). Pre-existing at baseline `1554a84` (`:149`, `:172`), and Story 2.8's task kept the ordering. Either reorder the executor or amend AD-9 and the epic context so conformance and error-precedence tests have one rule.
  status: done 2026-11-24
  resolution: The architecture keeps the implemented order: spine AD-9 already checks Command identifiers and extensions or Query arguments before filling, revalidation and the aggregate check. The epic 2 context pipeline now states the same order and its effect on multi-fault reports. No executor change was needed.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: `query --help` describes `--aggregate-id` but not `--entity-id`, `--page-size`, `--offset`, or `--cursor`.
  evidence: `src/Hexalith.McpCli/Cli/CliRunner.cs:205-208` creates those options without a `Description`, and `RunQueryArguments.EntityId` (`src/Hexalith.McpCli.Core/Execution/RunQueryArguments.cs:8`) says only "The optional entity identifier." Since Story 2.8 the aggregate help states the canonical uppercase ULID rule, but nothing tells a caller that entity identifiers follow Gateway syntax and accept lowercase, or gives the paging ranges and the cursor/offset exclusion that README documents. Pre-existing since Stories 2.5 and 2.6.
  status: resolved (2026-11-23). See the "Resolved in the operator help follow-up (2026-11-23)" table.

## Deferred from: code review of spec-2-8-protect-command-identity-and-extensions.md (2026-10-04, boundary-closure pass)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-protect-command-identity-and-extensions-plan.md`
  summary: Conformance vectors cannot express a successful command call with extensions, because the loopback runner never supplies an extension allowlist.
  evidence: `tools/conformance-vectors/v1/schema.json:64` accepts `envelope.extensions`, and `tools/conformance-vectors/v1/run_loopback.py:345-347` forwards them to both heads. But `run_loopback.py:222` points each head at an empty `MCPCLI_CONFORMANCE_PROFILE_PATH` profile and never writes one, the vector schema has no allowlist input, and the allowlist comes only from the selected Profile (`src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:103`). Every vector that supplies extensions is therefore refused by both heads with `validation_failed` at `/extensions/<key>` ("The extension key is not allowlisted.", `src/Hexalith.McpCli.Core/Execution/ExtensionValidator.cs:39`), although `tools/conformance-vectors/v1/README.md:15` says supplied extensions must match the expected request exactly. No sample vector uses extensions. Pre-existing: the runner and schema predate baseline `1554a84`, and allowlist enforcement predates Story 2.8. Add an allowlist input that the runner writes into the temporary Profile, plus a sample vector that sends a mixed-case approved key through both heads, before Epic 4 modules write extension vectors.
  status: resolved (2026-11-22). The loopback runner writes a temporary profile and deduplicates its allowlist without regard to case. Both heads replayed create-item and rename-item and preserved the original `Trace-Id` and `trace-id` spellings and values at the Gateway.

## Deferred from: review of spec-2-9-explain-execution-failures-with-stable-documents.md (2026-10-05)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-explain-execution-failures-with-stable-documents-plan.md`
  summary: MCP protocol coverage does not exercise a Gateway failure, including a 2xx client exception status.
  evidence: `McpProtocolTests` covers unknown operation errors but no Gateway rejection; review loop 1 deferred this pre-existing protocol test gap to MCP execution work.
  status: resolved (2026-11-23). See [the query follow-up](#resolved-in-the-query-contract-follow-up-2026-11-23).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-explain-execution-failures-with-stable-documents-plan.md`
  summary: Unknown CLI verbs use parser help and exit 1 instead of a stable error document.
  evidence: System.CommandLine rejects unknown verbs before a verb action; review loop 1 deferred this pre-existing parser behavior to Story 2.11.
  status: resolved in Story 2.11 (2026-10-10); `CliOutputContractTests.ParserFailuresUseSafeDocumentsAsync` verifies unknown verbs return `invalid_arguments` at exit 2 without usage or stderr token echo.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-explain-execution-failures-with-stable-documents-plan.md`
  summary: Writing CLI output to a FIFO with no reader can block before cancellation takes effect.
  evidence: `CliOutput.WriteResultFileAsync` opens an existing FIFO synchronously before checking `CanSeek`; the baseline `File.WriteAllTextAsync` likewise opened the FIFO before a reader arrived. A nonblocking FIFO open and error policy are needed to bound this pre-existing behavior.
  status: resolved (2026-11-23). See the "CLI result output follow-up (2026-11-23)" table.

## Deferred from: code review of spec-2-9-explain-execution-failures-with-stable-documents.md (2026-10-05, pass 2)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-explain-execution-failures-with-stable-documents-plan.md`
  summary: Windows `--output NUL` or `CON` may fail, or may create a literal file, instead of writing to the device.
  evidence: Unverified; would be medium if confirmed. `CliOutput.IsSpecialDevicePath` (`src/Hexalith.McpCli/Cli/CliOutput.cs:161`) is always false on Windows. `ResolveFinalSymlink` combines a relative device name with the working directory without calling `Path.GetFullPath`, so the result goes through `File.Exists` and the staged `File.Move`. The baseline `File.WriteAllTextAsync("NUL")` opened `\\.\NUL`. Settle it by running `hexalith config current --output NUL` on Windows 10 and Windows 11 and checking the exit code and whether a file named `NUL` is created; if it reproduces, detect reserved device names or character-device handles on Windows and write to them directly.
  status: done 2026-11-24
  resolution: Windows reserves bare NUL and console names and their explicit device paths, then probes and writes through native device handles. Windows 11 regressions cover real NUL output and console name resolution.

## Deferred from: implementation of spec-2-10-refuse-writes-in-read-only-mode.md (2026-10-05)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-refuse-writes-in-read-only-mode-plan.md`
  summary: Reconcile the pre-existing EventStore package versions with the exact dependency policy so the Manifest acceptance gate passes.
  evidence: Story 2.10 full Manifest run exited 1 in ProductionContractsStayWithinPinnedDependencyClosure: Client and Contracts restore as 3.112.0 while tools/dependency-policy.json pins 3.110.0; current Builds declares 3.113.0. These inputs are unchanged by story 2.10. Seven other Manifest tests and all five other test suites pass. Exact command and logs are recorded in the story spec; dependency changes are outside this story.
  status: resolved by `4d39200` (2026-10-05) for 3.113.0, then by `c6cd224` (2026-10-08) for 3.117.1. The `342e072` Builds bump moved the `HexalithEventStoreVersion` default to 3.117.1 and failed CI run 37814775292. After a fresh restore, the policy pins that exact version and the full Manifest suite passes 8/8. When bumping `references/`, run the Manifest suite and align the policy in the same commit.

## Deferred from: code review of spec-2-10-refuse-writes-in-read-only-mode.md (2026-10-05)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-refuse-writes-in-read-only-mode-plan.md`
  summary: Global option help does not name environment variables or explicit boolean values; `--read-only` says only "Disable command submission".
  evidence: Pre-existing since `de67938`. `src/Hexalith.McpCli/Cli/GlobalOptionsBinding.cs:10-19` descriptions omit every `EVENTSTORE_*` variable, so `--help` does not reveal `EVENTSTORE_READ_ONLY` or that `--read-only false` overrides it. This is a CLI-wide help convention; settle it once for all global options rather than for `--read-only` alone.
  status: resolved (2026-11-23). See the "Resolved in the operator help follow-up (2026-11-23)" table.

## Deferred from: code review of spec-2-11-keep-cli-output-and-exit-codes-predictable.md (2026-10-09)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: CI never executes the CLI's native output file-type inspection on macOS, linux-arm64, or linux-arm32.
  evidence: `src/Hexalith.McpCli/Cli/OutputFileType.cs:38` uses fixed-layout Linux `statx` and platform-specific macOS `stat` symbols and `st_mode` layouts, but `.github/workflows/ci.yml:18` delegates to `Hexalith.Builds/.github/workflows/domain-ci.yml@main`, which runs only on `ubuntu-latest` x64; the conformance jobs are also `ubuntu-latest`. A Linux `statx` interop failure or a wrong macOS symbol or offset could reject existing `--output` targets while CI stays green. The Windows branch is already tracked at the Story 2.3 Windows-evidence entry (Story 4.16 owns the Windows test run); this entry covers only the macOS and ARM legs, which belong in the shared Builds workflow matrix or Story 4.16's macOS installation check.
  status: macOS portion resolved by Story 4.16 staging run 40869271473 at source `00680e93423521053b7e7d4a2c39fdcaf3345cc1`: installed smoke and complete macOS CLI suite passed (471 passed, 14 platform skips). XML and raw captures are retained in `evidence/story-4-16/hosted-20261029/accepted-00680e9/`. Linux ARM64/ARM32 qualification remains open.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: Verify output to a seekable character device located outside `/dev` before relying on preflight to protect mutations.
  evidence: `CliOutput.Preflight` (`src/Hexalith.McpCli/Cli/CliOutput.cs:17`) accepts a writable device at `:54` by native file type, while `WriteResultFileAsync` (`src/Hexalith.McpCli/Cli/CliOutput.cs:147`) writes directly only when the handle is nonseekable or the resolved path begins under `/dev/`. A privileged fixture that creates or mounts a character device outside `/dev` and confirms `FileStream.CanSeek` is true would show whether a later staged write can fail after a Gateway call or profile mutation. Such a target was not reachable in the current nonprivileged Linux test environment.
  status: resolved (2026-11-23). See the "CLI result output follow-up (2026-11-23)" table.

## Deferred from: code review of spec-2-11-keep-cli-output-and-exit-codes-predictable.md (2026-10-10)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: An accepted `send` whose runtime `--output` write fails reports only "The CLI action failed.", losing the message and generated correlation identifiers.
  evidence: Medium. `CliRunner.RunAsync`'s catch-all (`src/Hexalith.McpCli/Cli/CliRunner.cs:794`) discards the `CommandResult` when `CliOutput.WriteAsync` throws after the Gateway accepted the command; `ExecutionFailureCommandTests.AcceptedCommandDeviceWriteFailureReportsAfterOneRequestAsync` pins `internal_error` after one request via `/dev/full`. The README says not to retry, but without `messageId` or a generated `correlationId` the caller cannot check the outcome. Pre-existing: the baseline `AcceptedCommandOutputFailureReportsErrorAfterOneRequestAsync` asserted the same document. Returning the identifiers needs a new error member or a stderr channel, so it needs a contract decision.
  status: resolved (2026-11-23). See the "CLI result output follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: `--output` naming the profile file overwrites the profile store with the result document.
  evidence: Medium. Reproduced 2026-10-10 on the HEAD Debug build with an isolated `HOME`: `config profile add dev --url https://gw.example`, then `config use dev --output ~/.eventstore/mcpcli.json` exits 0 and leaves `{"activeProfile":"dev"}`; the next `config current` returns `configuration_invalid`, and every stored profile and token is lost. Preflight accepts the existing regular file (`src/Hexalith.McpCli/Cli/CliRunner.cs:645`) and the writer replaces it after `ProfileStore.Use`. Pre-existing writer behavior: Story 2.11 review loops 1–7 deferred it (B1 and carried items) without a ledger entry. A guard that compares the resolved output with `ProfileStore.ProfilePath`, its lock and temporary files, including hard links, needs an owning settings story.
  status: done 2026-11-24
  resolution: CLI output refuses the profile, lock and transient transaction paths before writes. The guard resolves links and compares file identities. Tests verify no mutation or byte changes for direct paths and link aliases.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: Verify the FreeBSD x64 native result-target inspection on an existing output file.
  evidence: Unverified, medium if wrong. `src/Hexalith.McpCli/Cli/OutputFileType.cs:51` reads `st_mode` from the FreeBSD x64 `stat` layout, but the shared CI job at `.github/workflows/ci.yml:18` invokes `domain-ci.yml@main` on Ubuntu x64. A FreeBSD x64 run of `CliOutputContractTests.MutationPreflightRemovesProbeFilesAsync` would settle whether valid existing-file output is classified correctly before a profile mutation.
  status: done 2026-11-25
  resolution: The named Release test passed on FreeBSD 14.4 amd64 with native .NET 11 RC2 and zero skips. It exercises fresh, existing and symbolic-link output targets. See [qualification](../implementation-artifacts/spec-qualify-freebsd-result-target-inspection.md).

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: No running test reaches the existing-file mode-bit preflight guard, the only preflight refusal a root process gets for a read-only or write-only result file.
  evidence: Medium. For root, `faccessat(..., AT_EACCESS)` in `OutputFileType.RequireAccess` succeeds whatever the mode bits are. That leaves the read/write mode-bit check in `CliOutput.PreflightCore` (`src/Hexalith.McpCli/Cli/CliOutput.cs:67-72`) as the only refusal of a 0400 or 0200 existing target before a Gateway request or profile mutation. As non-root, which is how CI runs, `RequireAccess` rejects such a file first. As root, `DeniedRegularAndNewFileParentPreventMutationAsync` is skipped entirely (`tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:969`), so deleting the guard keeps every run green. Without it, a root send or config mutation would complete and then fail in the writer's own mode check with "The CLI action failed." Settle with a privileged CI run that asserts the preflight document, an unchanged profile and zero Gateway calls for a 0400 target. As a cheaper partial step, split the existing-file case out of the root skip so root developer runs exercise it.
  status: resolved (2026-11-23). See the "CLI result output follow-up (2026-11-23)" table.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: The agent-instruction channel summary says CLI results and errors both go to stdout as JSON, which misstates table, file and MCP output.
  evidence: Low. `AGENTS.md:110` (synced to `CLAUDE.md:110` and `.github/copilot-instructions.md:110`): with `--format table`, `modules`, `operations` and `config` results are tab-separated tables (`src/Hexalith.McpCli/Cli/CliOutput.cs:110`); with `--output`, results go to the file and stdout stays empty; `mcp` failures use stderr. An agent following the line could "fix" table or file output. The line sits in the bmad-project-context managed block, so correct it in the next refresh.
  status: resolved (2026-11-23). See the "Resolved in the contributor guidance follow-up (2026-11-23)" table.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: The agent instructions' "Out of version one (PRD §8.2)" refusal list mixes PRD sections and omits scoped-out items.
  evidence: Low. `AGENTS.md:86` (and its synced copies) lists "any OAuth or identity server", which is a §8.3 non-goal (`_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:513`). It omits §8.2's query correlation and extensions, search, filter, order-by and freshness Query arguments, and command status lookup (`prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:506-507`), plus §8.3's rule that the tool never calls a Module's REST or Dapr API (`prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:514`). Correct it in the next bmad-project-context refresh.
  status: resolved (2026-11-23). See the "Resolved in the contributor guidance follow-up (2026-11-23)" table.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-operators-can-configure-and-run-operations-from-the-terminal/tickets/story-keep-cli-output-and-exit-codes-predictable-plan.md`
  summary: The `\z` regex pitfall in the agent instructions has no scope and could be applied to JSON Schema patterns.
  evidence: Low. `AGENTS.md:120` (and its synced copies) says to anchor validation regexes with `\z`, while `AGENTS.md:85` names `SchemaDeriver.UlidPattern` (`src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:18`, emitted at `:303` and `:390`) as the schema check. That pattern is an ECMA-262 JSON Schema `pattern`, where `\z` is not an end anchor, so applying the pitfall there would break client-side ULID validation; DW-1's planned `[GeneratedRegex]` scan would not catch it. Limit the line to .NET `Regex` and `[GeneratedRegex]` in the next bmad-project-context refresh.
  status: resolved (2026-11-23). See the "Resolved in the contributor guidance follow-up (2026-11-23)" table.

## Deferred from: bmad-project-context refresh of the agent instructions (2026-10-10)

### DW-1: Fail tests on `$`-anchored validation regexes

origin: bmad-project-context refresh of the agent instructions, 2026-10-10
location: src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:364
severity: medium
reason: Add a Core.Tests test that reflects over `[GeneratedRegex]` patterns in `src` and fails when a `^`-anchored pattern ends in `$` instead of `\z`, because .NET `$` also matches before a trailing newline and reviews reported this defect class about eight times. Fix the remaining `ProfileStore.ProfileNamePattern` instance first (the open spec-2-3 ninth-pass entry); once the test lands, a refresh deletes the `\z` pitfall line from the AGENTS.md managed block.
status: resolved (2026-11-23). The CLI test suite reflects over generated regexes in the product runtime assemblies and rejects an unescaped terminal dollar anchor on caret-anchored patterns. See [verification](../implementation-artifacts/spec-close-profile-settings-deferrals.md).

### DW-2: Fail tests when a CLI option or argument has no Description

origin: bmad-project-context refresh of the agent instructions, 2026-10-10
location: src/Hexalith.McpCli/Cli/CliRunner.cs
severity: medium
reason: Add a Cli.Tests test that walks the command tree and fails on any option or argument without a `Description`; reviews flagged missing descriptions eight times (specs 2.3, 2.8, 2.10) and about ten still lack one, overlapping the open spec-2-3 eleventh-pass and spec-2-8 follow-up-pass entries. The user chose this check over an AGENTS.md line, so no instruction covers the rule until it lands.
status: resolved (2026-11-23) in `spec-close-cli-mcp-execution-deferrals.md`.

## Deferred from: review of spec-3-1-discover-operations-through-a-fixed-mcp-surface.md (2026-10-10)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-discover-operations-through-a-fixed-mcp-surface-plan.md`
  summary: Validate each MCP output schema against actual success and error structured documents.
  evidence: Medium. `tests/Hexalith.McpCli.Mcp.Tests/McpToolRegistrationTests.cs:34` checks only the `oneOf` branch count. Story 3.3 explicitly requires closed success and error branches validated under both protocol revisions.
  status: done 2026-11-24
  resolution: Verified existing resolution. Existing McpOutputSchemaTests validate both advertised protocol revisions against successful and failed tool responses.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-discover-operations-through-a-fixed-mcp-surface-plan.md`
  summary: Verify distinct version-appropriate MCP session flows rather than varying only the requested protocol version.
  evidence: Medium. `tests/Hexalith.McpCli.Mcp.Tests/McpProtocolTests.cs:65` asserts each requested revision is negotiated, but both revisions run over in-process streams and never check handshake-free discovery. Story 3.2 owns the stdio exchange through each version-appropriate flow.
  status: resolved in Story 3.2 (2026-10-11); `McpStdioProcessTests.SdkClientDiscoversOverCleanStdioAsync` connects pinned SDK clients to the fixture process, records `initialize` as the 2025-06-18 first request and `server/discover` as the 2026-07-28 first request, then verifies discovery and normal shutdown.

## Deferred from: code review of spec-3-1-discover-operations-through-a-fixed-mcp-surface.md (2026-10-11)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-discover-operations-through-a-fixed-mcp-surface-plan.md`
  summary: The README does not say how MCP failures reach the client.
  evidence: Low. `README.md:124` documents discovery only. Error delivery as `isError: true` with `{"error": …}` in `structuredContent` and the first text item (`src/Hexalith.McpCli.Mcp/McpToolHandlers.cs:99-109`), and protocol InvalidParams for a missing or blank `module` or `operation` (`src/Hexalith.McpCli.Mcp/McpCliMcpServiceCollectionExtensions.cs:70-76`), predate baseline `12b54bd`. Story 3.3's acceptance criteria pin the MCP error contract; document both channels in the README in that change.
  status: resolved (2026-11-23). See the "Resolved in the operator help follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-discover-operations-through-a-fixed-mcp-surface-plan.md`
  summary: MCP input schemas carry no parameter descriptions or `kind` enum.
  evidence: Medium. The `McpToolHandlers` parameters (`src/Hexalith.McpCli.Mcp/McpToolHandlers.cs:20`, `:49-52`, `:62-65`) have no description attributes, so `McpServerTool.Create` advertises `kind` without its allowed values and `payload` as a bare string with no hint that it is JSON text. An agent learns either rule only from a failed call. Pre-existing at baseline `12b54bd`. Story 3.3 binds the §E arguments; add descriptions there and keep the input budget below 8,000 characters.
  status: done 2026-11-24
  resolution: All public tool arguments have SDK schema descriptions. Both protocol revisions advertise read, write or null for kind, and unsupported strings still receive the existing structured error. The input advertisement stays below the character budget.

## Deferred from: code review of spec-3-2-run-the-mcp-server-over-clean-stdio.md (2026-10-16)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-run-the-mcp-server-over-clean-stdio-plan.md`
  summary: The real SDK hosted service is never faulted, so the fault detection in `RunMcpHostAsync` is pinned only by a synthetic `BackgroundService`.
  evidence: Unverified Medium. `src/Hexalith.McpCli/Cli/CliRunner.cs:787-788` filters `OfType<BackgroundService>()`; `tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:732` uses its own `FaultingService`, and the process tests assert only exit 0. If an SDK upgrade registers the stdio server as a plain `IHostedService`, a serving fault exits 0 again. Assert that the hosted service from `HostFactory.Create(mcp: true)` is a `BackgroundService` to settle it.
  status: resolved (2026-11-23). See the "Resolved in the CLI and MCP execution follow-up (2026-11-23)" table.

## Deferred from: code review of spec-3-3-execute-calls-with-structured-mcp-results.md (2026-10-16)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-execute-calls-with-structured-mcp-results-plan.md`
  summary: The Int32 paging check reads `pageSize` and `offset` by exact name, so a differently cased key may still reach the SDK's case-insensitive binding.
  evidence: Unverified Medium. `src/Hexalith.McpCli.Mcp/McpCliMcpServiceCollectionExtensions.cs:89` loops over the two exact names. Settle it by sending `{"PageSize": 2147483648}` through the stdio fixture and checking stderr for a `JsonException`.
  status: resolved (2026-11-23). See [the query follow-up](#resolved-in-the-query-contract-follow-up-2026-11-23).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-execute-calls-with-structured-mcp-results-plan.md`
  summary: An existing `QueryCommandTests` HTTP-listener cleanup race failed the first CLI test run.
  evidence: Low. `_bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/tickets/story-execute-calls-with-structured-mcp-results-plan.md:106` records it; the affected method passed in isolation and no ledger entry tracked it.
  status: resolved (2026-11-23). See the "Resolved in the CLI and MCP execution follow-up (2026-11-23)" table.

## Deferred from: code review of spec-4-1-approve-the-parties-migration-inventory.md (2026-10-16)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-approve-the-parties-migration-inventory-plan.md`
  summary: The inventory maps no expected outcome for `delete_party` on a missing or erased party, so Stories 4.11/4.13 have no oracle for that case.
  evidence: Unverified Medium. `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:124` (C05) covers only the already-inactive case. Settle it by reading the pinned Parties `delete_party` pre-read in `src/Hexalith.Parties.Mcp/Tools/PartiesMcpTools.cs` and checking whether C05 or T07 already defines not-found and erased behavior.
  status: resolved by Story 5.3 review pass 2 (2026-11-09); the owner approved the exact 1.2.0 bytes correcting the SDK pre-read omission in 1.1.0 (`_bmad-output/implementation-artifacts/evidence/story-5-3/approval/amendment-1.2.0.json`).
  resolution: Owner-approved C05 at `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:182`. The generic head submits the Command directly; legacy `delete_party` first reads (`references/Hexalith.Parties/src/Hexalith.Parties.Mcp/Tools/PartiesMcpTools.cs:406`). Absent SDK detail returns `actor-not-found-infrastructure` (`references/Hexalith.Parties/src/Hexalith.Parties/Queries/PartySdkQueryService.cs:324-326`; pinned `4937309` has the same absent-detail failure). `references/Hexalith.EventStore/src/Hexalith.EventStore.Server/Queries/QueryRouter.cs:168-170` forwards it with `NotFound: false`; the spaced-message check in `references/Hexalith.EventStore/src/Hexalith.EventStore.Server/Pipeline/SubmitQueryHandler.cs:159-162` misses that sentinel and `:133-141` maps it to 500. Legacy maps that failed pre-read to `downstream_failed` at `PartiesMcpTools.cs:597`, without submitting a Command. Successful inactive reads return idempotent success; successful active reads permit submission and its domain rejection. The approved 1.2.0 oracles separate these paths, including the newer SDK's erased-detail suppression, and require the deployed dispatch/read-model conditions to be recorded. Approved 1.1.0 and its receipt are preserved under `_bmad-output/implementation-artifacts/evidence/story-5-3/approval/1.1.0/`.

## Deferred from: spec-4-3-approve-projects-and-frontcomposer-migration-inventories.md (2026-10-16)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-approve-projects-and-frontcomposer-migration-inventories-plan.md`
  summary: Reconcile the exact production dependency policy after the separately committed Builds bump, then verify it against a fresh restore.
  evidence: Medium; pre-existing before the approved Story 4.3 implementation. Commit `1a6d725fb89545bce56b7be1e16683461cf9cfe7` advances `references/Hexalith.Builds`; its `Props/Directory.Packages.props:242` and `:244` require Microsoft.Extensions.Hosting/Http 10.0.13, while `tools/dependency-policy.json:51` and `:53` require 10.0.12. Current `src/Hexalith.McpCli/obj/project.assets.json` still contains 10.0.12 and is stale for those pins. `tests/Hexalith.McpCli.Manifest.Tests/DependencyPolicyTests.cs:137` rejects restored versions outside the exact policy. The McpCli dependency maintainer should run `dotnet restore Hexalith.McpCli.slnx`, align every changed version in the policy, build and run Manifest.Tests; this documentation-only story neither changes those dependencies nor claims that broad gate passed.
  status: done 2026-11-24
  resolution: Verified existing resolution. The obsolete Builds bump is superseded by the current exact package closure. The normal Release restore and Manifest policy test cover it.


## Deferred from: code review of spec-4-5-gate-module-coverage-against-the-approved-inventory.md (2026-10-17)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-gate-module-coverage-against-the-approved-inventory-plan.md`
  summary: Nothing ties an enrolled module to a required coverage inventory, so a module can be enrolled without the gate ever running for it.
  evidence: Medium. The gate runs only where a test calls `InventoryCoverageGate.CheckFile` with a hand-copied artifact (`tests/Hexalith.McpCli.Core.Tests/Hexalith.McpCli.Core.Tests.csproj:15`); `tools/inventory-coverage/v1/README.md:92` hands off per-module test wiring, while enrollment is meant to be configuration only. No module is enrolled yet (`tools/dependency-policy.json` `modules: {}`). The first enrolling story (4.9/4.10) should fail CI when a `modules` entry has no approved inventory, without module-specific code.
  status: done 2026-11-24
  resolution: Verified existing resolution. EnrolledModuleCoverageTests requires coverage for every enrolled package and rejects a missing inventory.

## Deferred from: code review of spec-4-6-publish-the-bootstrap-decoration-package.md (2026-10-18)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-bootstrap-decoration-package-plan.md`
  summary: The agent instructions do not name the release script suite or the bootstrap gate that runs it.
  evidence: Low. `AGENTS.md:96` (`Running and verifying`, synced to `CLAUDE.md` and `.github/copilot-instructions.md`) lists only .NET test commands. It has no `python3 -m unittest discover -s scripts/tests` command and does not mention `.github/workflows/bootstrap-package.yml:31`, so an agent changing `scripts/release-*.sh` or the release Python scripts may skip `scripts/tests/test_bootstrap_release.py` until CI runs it. Add one line in the next bmad-project-context refresh, copy it to the other two entry points, and run `scripts/check-agent-instructions-sync.sh`.
  status: resolved before this batch. Central publication replaced the module bootstrap job and test_bootstrap_release.py. The current Linux product hook runs the maintained scripts/tests suite.

## Deferred from: code review of spec-4-7-enforce-the-production-dependency-boundary.md (2026-10-18)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-enforce-the-production-dependency-boundary-plan.md`
  summary: The production dependency gate does not inspect `Reference` (including `HintPath`) or `PackageDownload` items in `src/` projects.
  evidence: Medium; pre-existing. `tests/Hexalith.McpCli.Manifest.Tests/DependencyPolicyGate.cs:33`, `:53` and `:62` read only `ProjectReference`, `FrameworkReference` and `PackageReference`, and `RestoredDependencyGraph.cs:87` reads only `project.assets.json`, which never lists these items. A `<Reference Include="X" HintPath="../../references/.../X.dll" />` in a production project would ship another module's assembly with every gate green. Add a source-project failure for any `Reference` or `PackageDownload` item, with an exact-diagnostic test.
  status: done 2026-11-24
  resolution: The dependency gate rejects direct assembly references and package downloads in source project declarations, including analyzer projects and case variants. Tests assert exact diagnostics for both item types and nested HintPath metadata.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-enforce-the-production-dependency-boundary-plan.md`
  summary: Per-project dependency direction (Abstractions has zero package references; Core has no MCP, System.CommandLine or ASP.NET dependency) is not enforced in CI.
  evidence: Medium; pre-existing. `_bmad-output/initiative-mcpcli/archive-v6/epics.md:138` requires the hexagonal direction (AD1–AD3), but `tests/Hexalith.McpCli.Manifest.Tests/DependencyPolicyGate.cs:105` and `:218` accept any `directPackages` entry on any production project, so Abstractions adding `ModelContextProtocol` or Core adding `System.CommandLine` passes Manifest.Tests. Only `scripts/validate-release-packages.py:64` checks Abstractions, at release time. Add a reviewed per-project allowance to the policy or the gate, without module-specific code.
  status: done 2026-11-24
  resolution: The policy test checks direct package placement for Abstractions, Core and MCP in both declared source and the restored production graph. Regression cases use a globally approved package in the wrong layer.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-enforce-the-production-dependency-boundary-plan.md`
  summary: The dependency gate does not detect a stale or missing `src/Hexalith.McpCli/obj/project.assets.json`.
  evidence: Low; pre-existing (the replaced test read the same file). `tests/Hexalith.McpCli.Manifest.Tests/DependencyPolicyTests.cs:944` loads whatever assets file exists. A stale restore gives a local false pass, or misleading "Direct package X has no production reference" failures, the pitfall `CLAUDE.md` records ("a stale restore passes locally and fails in CI"). A missing file throws a bare `FileNotFoundException`. CI restores fresh. Compare `project.restore.projectPath` and the tool's evaluated `PackageReference` items with the assets file, and fail with a message to run `dotnet restore Hexalith.McpCli.slnx`.
  status: done 2026-11-24
  resolution: The production dependency gate compares the assets project path, Release framework and package metadata, and project references with a freshly evaluated NuGet restore graph. Missing or stale assets give the exact solution restore command.

## Deferred from: spec-4-8-make-tenants-gateway-ready-for-v1.md (2026-10-19)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: Release the decorated `Hexalith.Tenants.Contracts`, bump `HexalithTenantsVersion` in Hexalith.Builds, move McpCli's Builds gitlink, and enroll Tenants by flagged reference and `modules` pin.
  evidence: Split from Story 4.8 at the scope gate on 2026-10-19 (user chose "Split"). Publication is irreversible and needs an explicit go-ahead; it covers the epic AC "Given the first approved decorated Tenants Contracts release" (`_bmad-output/initiative-mcpcli/archive-v6/epics.md:1311-1314`). Today `references/Hexalith.Builds/Props/Directory.Packages.props:14` pins 5.8.0 (undecorated) and `tools/dependency-policy.json` has `modules: {}`. Re-validate the vectors against the immutable release artifact with its final version, record the description review in the Tenants pull request, then run a fresh restore and Manifest.Tests with every changed policy version updated.
  status: resolved before this batch. Tenants Contracts 8.0.2 is enrolled by a flagged reference and a `modules` pin with its approved inventory and vectors.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: Live vectors cannot feed a returned continuation cursor or run-generated audit times into a later step, so the Tenants live paging and filter proof cannot run under vector contract v1.
  status: resolved in Story 4.13 (2026-10-25); strict hash-bound companion plans capture actual cursors/timestamps and bind later Query calls without changing v1 vector bytes. `tools/live-topology/live_plans.py:90` resolves typed bindings, `tools/live-topology/run_live.py:19` checks live documents, and `_bmad-output/implementation-artifacts/evidence/story-4-13/parent-audit/live-acceptance-audit.json:1` records all 21 passing cases, including Tenants continuation and audit category/time inclusion/exclusion, with all 53 declared Command steps submitted once.
  evidence: Handed to Story 4.13 at the Story 4.8 scope gate on 2026-10-19 (user chose "Hand off to 4.13"). `tools/conformance-vectors/v1/schema.json:76` and `:92` accept only a literal `cursor`, and `tools/conformance-vectors/v1/validate.py:193-196` requires the expected Gateway paging to equal those literal envelope values. A live cursor is codec-protected and unknown in advance. `_bmad-output/initiative-mcpcli/archive-v6/epics.md:1301-1304` keeps Tenants Gateway-ready acceptance blocked until a live non-default page and its returned cursor pass, so Story 4.13 needs an approved way to capture a step output, without module-specific code.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: `tenants.get-user-tenants` called without a payload `UserId` lists a user literally named `index`, instead of the caller.
  status: done 2026-12-04
  resolution: Tenants requires the exact UserId member and preserves the generated REST route for the literal user index. Shared McpCli rejects null payloads and null, empty, or whitespace-only explicitly required String identifiers without a Gateway request. Standalone Tenants and McpCli implementations (not released): `4c412cb2ff91f4862b6c155ed9e969a20bcd6046`, `dd801f37e10bafd742c73c7fa120827de8d7362c`.
  evidence: Low; pre-existing handler rule, now reachable through McpCli. The Gateway defaults the entity id to the aggregate id, and `/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants/Queries/Handlers/GetUserTenantsQueryHandler.cs:135` targets any non-blank entity, so the target becomes `index` and the result is usually empty. The operation description tells callers to always set `UserId`. The Tenants maintainer should choose: treat an entity equal to the aggregate id as the caller (changes REST only for a real user named `index`), or make `UserId` schema-required.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: Generic gateway callers cannot select the audit owner stream, because `GetTenantAuditQuery.Stream` is read only from the REST camelCase `stream` field.
  evidence: Low; Story 4.8's boundary named only the `From`, `To` and `Category` filters. `/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants.Contracts/Queries/GetTenantAuditQuery.cs:35` describes `Stream` as having no effect for McpCli calls. The Tenants maintainer should decide whether McpCli callers may select `tenant` or `global-administrators` (system scope only) and, if so, honor the CLR `Stream` with the same selector validation.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: Any caller can add the first member, with any role including TenantOwner, to a tenant that has never had a member; that path is now reachable through McpCli.
  status: done 2026-12-04
  resolution: Only a verified global administrator can add the first member. Later additions retain verified global administrator or existing tenant-owner authority. The isolated integration regression observed empty stored membership after denial and the intended owner after approval. Standalone Tenants implementation (not released): `a683eb4a631194f525ea22d7a3a33e20071cb005`.
  evidence: Medium; pre-existing authorization rule, confirmed by the Story 4.8 NFR-8 reviewer (round 2, observation 16). `/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants.Server/Aggregates/TenantAggregate.cs:104` gates owner checks on `state.HasMembershipHistory` (`TenantState.cs:13,45`), and `tenants.add-user-to-tenant` now exposes it to agents. Story 4.8 forbade changing authorization. The Tenants maintainer should confirm it is intended, or restrict first-member creation, for example to a global administrator.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: Tenants IntegrationTests fails deterministically on `TenantsApiStructuralTests.TenantsSources_DelegateDaprRoutingHeaderOwnershipToThePlatformHandlerOnly`, which flags `src/Hexalith.Tenants/Authorization/TenantOwnerSourceGateway.cs`.
  status: resolved upstream 2026-11-25
  resolution: Tenants revision `a0dcfa24898f2d6aafdb624b8a6beb12deafa6c3` delegates outbound routing headers to the platform layer and is an ancestor of the current root and native fixture pins. The source implicated by the original structural test no longer sets either Dapr routing header.
  evidence: Medium; pre-existing, unrelated to Story 4.8. Rerun on 2026-10-20 it failed 1/1 (`/home/administrator/projects/hexalith/tenants/tests/Hexalith.Tenants.IntegrationTests/TenantsApiStructuralTests.cs:181`). The flagged file was last changed in `bbd95f95`, and Story 4.8 touches neither it nor IntegrationTests. Fix in the Tenants repository: either move that file's Dapr routing-header handling to the platform handler, or correct the structural rule.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: Enrolling the decorated Tenants Contracts forces McpCli onto EventStore 3.125.1 or later and Commons 2.30.3, which changes the tool's own gateway client and needs the conformance gates.
  evidence: Medium. The decorated Contracts depends on EventStore.Contracts 3.125.1 or later, and the Story 4.8 scratch host built only with `-p:HexalithEventStoreVersion=3.125.1 -p:HexalithCommonsVersion=2.30.3` (`_bmad-output/implementation-artifacts/evidence/story-4-8/verification.md`). Meanwhile `references/Hexalith.Builds/Props/Directory.Packages.props:6,9` and `tools/dependency-policy.json:26-27` pin 2.30.1 and 3.124.0. The enrolling story must move these pins with the Builds gitlink and update every policy version. It must also run `bash tools/conformance-vectors/v1/run-sample-validation.sh Release` and `bash tools/conformance-vectors/v1/run-sample-loopback.sh` (then `dotnet restore Hexalith.McpCli.slnx`), plus Manifest.Tests, because the gateway client changes.
  status: done 2026-11-24
  resolution: Verified existing resolution. The current Tenants enrollment has superseded the original 3.125.1 floor and uses the normal package and conformance gates.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: A Tenants release could ship from pushed commit `6b62b6b3`, whose decorated descriptions promise filtering and paging that its handlers ignore; the vector approval is bound to no vector revision.
  evidence: Medium. `6b62b6b3` on Tenants `origin/main` carries only the decoration snapshot, and `/home/administrator/projects/hexalith/tenants/.github/workflows/release.yml:8` can run from any `main` commit by manual dispatch. `_bmad-output/implementation-artifacts/evidence/story-4-8/approvals.md:37` records the vector revision as "Not yet committed". Release only from a commit that contains Story 4.8's handler migration, vectors and description fixes. Record that commit and the immutable release artifact's sha512 in the vector approval before enrollment.
  status: done 2026-11-24
  resolution: Verified existing resolution. Current release artifacts and approved live plans supersede the old unqualified decoration-only candidate.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-tenants-gateway-ready-for-v1-plan.md`
  summary: `tenants.set-tenant-configuration` accepts an empty `Key` through the gateway, because the Tenants `SubmitCommand` payload validators do not run for gateway submissions.
  evidence: Low; pre-existing, now reachable through McpCli (Story 4.8 code review, 2026-10-20). `/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants.Server/Aggregates/TenantAggregate.cs:155` rejects only keys longer than 256 characters. The `MinimumLength(1)` rule in `SetTenantConfigurationValidator` is reached only through `TenantSubmitCommandValidator`, which switches on CLR names such as `nameof(SetTenantConfiguration)` (`/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants/Validation/TenantSubmitCommandValidator.cs:20-27`). Gateway submissions carry wire types such as `set-tenant-configuration`, the validator tests build commands with `typeof(T).Name`, and the validator is registered (`Program.cs:70`) in a host that is domain-service only (`Program.cs:40`). The same mismatch skips the `AddUserToTenant`, `ChangeUserRole` and `RemoveTenantConfiguration` payload validators. REST cannot send an empty key because it is a route segment. Deferred because changing domain behavior is outside Story 4.8's boundary. The Tenants maintainer should choose: reject empty keys in the aggregate, or rewire or remove the validators that never run. The Story 4.8 code review changed the `Key` description to "at most 256 characters" (uncommitted in the Tenants working tree on 2026-10-20).

## Deferred from: code review of spec-4-9-declare-parties-commands-for-the-gateway.md (2026-10-20)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-declare-parties-commands-for-the-gateway-plan.md`
  summary: Changing a preferred contact channel's `Type` without `IsPreferred` leaves two preferred channels of the target type.
  status: done 2026-12-04
  resolution: Contact updates preserve preference when changing type, apply composite preferences in order and repair persisted duplicate preferences on explicit reselection without adding events to ordinary repeats. Standalone Parties implementation (not released): `c504ed7730ae5973ba79a7c4cad82cb0c9a8f6ba`.
  evidence: Medium; pre-existing aggregate behavior, now reachable through `parties.update-party`. `/home/administrator/projects/hexalith/parties/src/Hexalith.Parties/Domain/PartyAggregate.cs:554` emits `PreferredContactChannelChanged` only when `IsPreferred == true`, and the apply step keeps the old flag (`:1697`), so a preferred Email moved to Phone stays preferred beside the existing preferred Phone. A later `IsPreferred=true` on it emits nothing, because it is already preferred and its type no longer changes. The standalone `UpdateContactChannel` path has the same rule (`:1228`). The Story 4.9 descriptions tell callers to send `IsPreferred=true` with a type change. Story 4.9 forbade domain changes. The Parties maintainer should choose: emit the preference change whenever a preferred channel changes type, or reject type changes on preferred channels that omit `IsPreferred`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-declare-parties-commands-for-the-gateway-plan.md`
  summary: A Parties validation rejection persists one failure per invalid list item, with no cap.
  status: done 2026-12-04
  resolution: Parties persists no more than the first 512 field and rule diagnostics in validation order. The event schema is unchanged. Standalone Parties implementation (not released): `929d85479591704fcac77b18236e8a73a3bb0ea0`.
  evidence: Medium; pre-existing. `/home/administrator/projects/hexalith/parties/src/Hexalith.Parties/Domain/PartyDomainProcessor.cs:610` maps every FluentValidation error into `PartyCommandValidationRejected.Failures`, and the composite validators keep evaluating per-item rules after the sub-operation cap fails. Empty-string removal IDs already produced one failure each. Story 4.9's per-item `NotNull` rules add null items as a second route, with two failures per null removal ID because `NotEmpty` also fires. A single request carrying a long list of nulls or empty IDs therefore persists a rejection event that grows with the request. Cap the reported failures, or stop per-item rules once the cap fails, in the Parties repository.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-declare-parties-commands-for-the-gateway-plan.md`
  summary: Parties CI never builds McpCli's Catalog over `Hexalith.Parties.Contracts`, so a declaration McpCli rejects can ship with Parties CI green.
  evidence: Medium. `/home/administrator/projects/hexalith/parties/tests/Hexalith.Parties.Contracts.Tests/McpCliDecorationTests.cs:42` checks examples only with STJ deserialization, whose enum read ignores case, while `src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs:217-229` validates them against the case-sensitive derived schema. An example with `"Type":"person"` would pass Parties CI and fail McpCli discovery with `invalid_example`. The Parties `tests/conformance-vectors/mcpcli-v1/*.json` files are not run by any Parties workflow, and Story 4.9 checked the Catalog once, by hand (`_bmad-output/implementation-artifacts/evidence/story-4-9/catalog-checks.json`). Story 4.10 rebinds the vectors to the complete artifact, so add an automated Catalog, lint and vector gate there or in Parties CI.
  status: done 2026-12-04
  resolution: The existing Linux Contracts suite now runs the pinned McpCli Catalog, lint, and both-head loopback against freshly packed producer Contracts and all seven approved current Parties vectors. It also checks the historical owner vectors without changing their bytes. Release build, 11 focused xUnit tests, and two approval tests passed. Negative controls rejected the lower-case enum example, malformed historical vector, and unapproved receipt. Standalone Parties commit `2ecd1ae16967cd41a97495416168da8f0172d11d` is local. Hosted CI and live behavior were not run.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-declare-parties-commands-for-the-gateway-plan.md`
  summary: `update-party` and `deactivate-party` change a party that was never created when its stream holds only rejection events.
  status: done 2026-12-04
  resolution: Update and deactivation refuse rejection-only streams without mutation. Valid later standalone and composite creation and legacy typed states remain supported. Standalone Parties implementation (not released): `04c495a460f64fa2bf799f67db18fba64af1992c`.
  evidence: Medium; pre-existing aggregate behavior, now reachable through McpCli (Story 4.9 code review pass 3, 2026-10-20). The chain of evidence:
    - EventStore stores domain rejections as ordinary stream events (`references/Hexalith.EventStore/src/Hexalith.EventStore.Server/Actors/AggregateActor.cs:1428` and `:1710-1723`).
    - When there is no snapshot but events exist, `/home/administrator/projects/hexalith/parties/src/Hexalith.Parties/Domain/PartyDomainProcessor.cs:427` rehydrates a new `PartyState`. Replaying ignores rejection events, which have no `Apply` overload (`:518-535`).
    - `Handle(UpdatePartyComposite)` (`PartyAggregate.cs:232`) and `Handle(DeactivateParty)` (`:870`) check only `state is null`, not `HasBeenCreated`. `IsActive` defaults to true (`PartyState.cs:35`).

    The failure case: a first `update-party` on a missing or mistyped ID stores `PartyNotFound`, which is an `IRejectionEvent`. A second `update-party` then appends contact-channel or identifier events, and `deactivate-party` appends `PartyDeactivated`, all for a party that was never created. Only the create handlers check `HasBeenCreated` (`PartyAggregate.cs:59`, `:721`). Fixing this is a domain change outside Story 4.9's boundary. The Parties maintainer should reject non-create commands when `!state.HasBeenCreated`, and add a regression test in the processor or aggregate that makes two calls on a missing ID.

## Deferred from: code review of spec-4-10-add-parties-queries-and-pin-complete-coverage.md (2026-10-21)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-add-parties-queries-and-pin-complete-coverage-plan.md`
  summary: The agent instructions still describe module enrollment as only a flagged `PackageReference` plus a `modules` pin.
  evidence: Low. `AGENTS.md:83` (byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`). Since Story 4.10, CI's `enrolled-module-conformance` job also requires `tools/conformance-vectors/v1/modules/<PackageId>/approval.json` with exact artifact, inventory and vector hashes plus complete vectors (`tools/conformance-vectors/v1/check_enrolled.py:92-107`), and `EnrolledModuleCoverageTests` requires a release `tools/inventory-coverage/v1/<module>-approved.json` (`tests/Hexalith.McpCli.Core.Tests/EnrolledInventoryCoverageGate.cs:22`). An agent following the line turns CI red, and "Running and verifying" names neither `check_enrolled.py` nor the inventory. Correct both in the next bmad-project-context refresh, copy `AGENTS.md` to the other two entry points, and run `scripts/check-agent-instructions-sync.sh`.
  status: resolved (2026-10-28)
  resolution: `AGENTS.md:84` now requires release inventories, exact artifact/inventory/vector approvals, complete vectors and companion live plans; `AGENTS.md:104` names the coverage and enrolled-replay gates with prerequisites. Synced to both entry points and tracked in `spec-resolve-five-deferred-guidance-items.md`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-add-parties-queries-and-pin-complete-coverage-plan.md`
  summary: The A1 Parties inventory's eligibility rule contradicts the Story 4.10 enrollment.
  evidence: Low. `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:31-33` says `include` values "become eligible for enrollment only after the missing Contracts, authorization and behavior evidence proves readiness". `src/Hexalith.McpCli/Hexalith.McpCli.csproj:24` now enrolls `Hexalith.Parties.Contracts`, while the frozen 4.10 intent keeps C06–C08 and Stories 4.11/4.13 as downstream gates (`spec-4-10-add-parties-queries-and-pin-complete-coverage.md:51`). Agents reading the inventory as context for 4.11/4.13 meet a contradictory rule. The inventory is owner-approved A1 evidence, so the owner should reword or annotate the eligibility sentence; no code change is needed.
  status: resolved in Story 5.3 (2026-11-08); the owner approved the exact bytes of Parties inventory 1.1.0 on 2026-11-09 (`_bmad-output/implementation-artifacts/evidence/story-5-3/approval/approval.json`).
  resolution: `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:37-43` now makes a target eligible for enrollment once its decorated Contracts type, approved vectors and release inventory exist, records the Story 4.10 enrollment of `Hexalith.Parties.Contracts` 1.5.1, and keeps the C01–C08 authorization and behavior evidence as retirement gates. Amendment 1.1.0 preserves the approved 1.0.0 bytes under `_bmad-output/implementation-artifacts/evidence/story-5-3/approval/1.0.0/`.

## Deferred from: final implementation review of spec-4-11-prove-both-heads-agree-against-a-loopback-gateway.md (2026-10-22)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-prove-both-heads-agree-against-a-loopback-gateway-plan.md`
  summary: The established replay helper discards successful-process stderr instead of retaining it with operation observations.
  evidence: Low; pre-existing in baseline `fce41d05e25b8c2076cc02266608460ec86ed635`. `tools/conformance-vectors/v1/run_loopback.py:277` returns parsed CLI stdout without retaining stderr, and `:322` closes the normal MCP stderr pipe. Existing product channel-contract tests remain in place, and no current incorrect product output was demonstrated; replay receipts themselves cannot supply those channel diagnostics. A future harness improvement should retain both channels and define expected MCP startup logging separately from CLI diagnostics. Parent searched the ledger before appending and found no equivalent open entry.
  status: resolved (2026-11-23). Loopback observations include each head's redacted stderr in call order. MCP collects startup diagnostics separately from JSON-RPC stdout. See [the loopback evidence follow-up](../implementation-artifacts/spec-close-loopback-evidence-deferrals.md).

## Deferred from: code review of spec-4-11-prove-both-heads-agree-against-a-loopback-gateway.md (2026-10-22)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-prove-both-heads-agree-against-a-loopback-gateway-plan.md`
  summary: The 500 ms first-construction limit also runs in the ordinary parallel unit tier and may flake under CI CPU contention.
  evidence: Unverified (`maybe-false`); medium if true. `tests/Hexalith.McpCli.Core.Tests/CatalogPerformanceTests.cs:15` is a plain `[Fact]`. Core.Tests is in the `ci` job's unit list (`.github/workflows/ci.yml:25`). `LimitViolation` applies without `MCPCLI_BENCHMARK_REQUIRE_V1` (`CatalogPerformanceTests.cs:76`). The child therefore competes with Core.Tests' parallel classes for ubuntu-latest CPU. Two local 14-core parallel runs measured 146.3 and 124.9 ms; the dedicated Ubuntu step measured 194.5 and 242.6 ms. To settle it, record the unit-tier child's `elapsedMilliseconds` across several ubuntu-latest `ci` runs. If the margin is thin, enforce the limit only in the dedicated `enrolled-module-conformance` step, or put the class in a non-parallel collection.
  status: done 2026-12-04
  resolution: The ordinary Core suite still verifies fresh Catalog construction, complete manifest scope and diagnostics. The isolated Linux conformance job enforces the unchanged 500 ms v1 limit and requires a fresh, source-bound receipt before proceeding. The final strict product run measured 369.5565 ms and the documented manual run measured 406.0334 ms on the full cohort. [Verification](../implementation-artifacts/spec-deferred-dedicate-cold-catalog-budget.md#implementation-notes).
  prior_status: resolved before this batch. `CatalogPerformanceTests` measures in a fresh child process inside a collection with parallelization disabled.
  followup_evidence: `FirstConstructionStaysWithinFiveHundredMilliseconds` measured 762.193 ms at `8a4003f1f9e2fd353278ffb865b4fa1f8ac1c47b` despite the existing isolation. A focused rerun measured 713.2362 ms. The limit and benchmark were left unchanged.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-prove-both-heads-agree-against-a-loopback-gateway-plan.md`
  summary: The agent instructions still present the ConformanceHost as the way to reproduce isolated-module or empty-catalog behavior.
  evidence: Low. `AGENTS.md:119` is byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`. `tests/Hexalith.McpCli.ConformanceHost/Hexalith.McpCli.ConformanceHost.csproj:6` now defaults to `ConformanceProduction=true`, which loads the production manifest without the sample. Only `-p:ConformanceProduction=false` restores the isolated sample host (`tools/conformance-vectors/v1/run-sample-loopback.sh:18-20`). An agent that follows the line reproduces against Parties and Tenants instead of an isolated module. Correct this in the next bmad-project-context refresh, together with the open enrollment-wording entry under the Story 4.10 heading. Then copy `AGENTS.md` to the other two entry points and run `scripts/check-agent-instructions-sync.sh`.
  status: resolved (2026-10-28)
  resolution: `AGENTS.md:123` distinguishes the production host, fixture/empty assembly injection, and the sample script's explicit `ConformanceProduction=false` restore/build; it also requires restoring/rebuilding the production host before production checks. Synced to both entry points and tracked in `spec-resolve-five-deferred-guidance-items.md`.

## Deferred from: resumed pass 4 implementation review of spec-4-11-prove-both-heads-agree-against-a-loopback-gateway.md (2026-10-22)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-prove-both-heads-agree-against-a-loopback-gateway-plan.md`
  summary: Preserve completed package results in the root enrollment receipt when a later package fails.
  evidence: Low; inherited from baseline `fce41d05e25b8c2076cc02266608460ec86ed635`. `tools/conformance-vectors/v1/check_enrolled.py:182-190` accumulates successful child results locally and assigns root `results` only after the complete package loop. A later verification failure leaves root results empty, although the completed package's separate verification receipt remains available. Persist each completed result as progress without changing overall acceptance.
  status: resolved (2026-11-23). `check_enrolled.py` persists completed package results and shapes before starting the next package. The failure regression checks the in-progress and failed root receipts and confirms that full-v1 acceptance stays false. See [the loopback evidence follow-up](../implementation-artifacts/spec-close-loopback-evidence-deferrals.md).

## Deferred from: code review of spec-4-12-compose-the-v1-live-test-topology.md (2026-10-23)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-compose-the-v1-live-test-topology-plan.md`
  summary: The published platform topology fixture can wait indefinitely for its cross-process lock before starting its startup timeout.
  evidence: Medium; pre-existing in EventStore.Testing.Integration 3.126.1. `references/Hexalith.EventStore/src/Hexalith.EventStore.Testing.Integration/AspireTopologyFixtureBase.cs:113` calls `AcquireDaprFixtureLock` before constructing its startup CTS; `:203` retries the exclusive file open indefinitely. The platform owner should add cancellation and a finite acquisition deadline. McpCli must retain the published lifecycle rather than copy it; its supported command uses a separate outer process deadline. No equivalent ledger entry existed when checked.
  status: done 2026-11-24
  resolution: Verified existing resolution. The owned IsolatedTopologyLifecycle applies one six-minute startup budget starting before lock acquisition.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-compose-the-v1-live-test-topology-plan.md`
  summary: The agent instructions do not describe the Story 4.12 live-topology test project and tools.
  evidence: Low. `AGENTS.md:100`, which is byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`, says a test project absent from the CI test list is silently skipped. `tests/Hexalith.McpCli.Integration.Tests` is deliberately absent from `unit-test-projects` (`.github/workflows/ci.yml:22-28`), because its fixture refuses to run outside `tools/live-topology/run-isolated.py` (`tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs:35-36`). The `dotnet test tests/<Project>` command prescribed at `AGENTS.md:99` therefore fails for that project. The instructions also omit CI's `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` check (`.github/workflows/ci.yml:123`). `AGENTS.md:99` says Manifest.Tests takes about 35 s, but it took 47.2 s in CI run `40000531511`. An agent that follows the rule could add the project to the unit list and turn CI red. Correct this in the next bmad-project-context refresh, aligned with Story 4.14's live lane, then copy `AGENTS.md` to the other two entry points and run `scripts/check-agent-instructions-sync.sh`. The parent searched the ledger before appending and found no equivalent entry.
  status: resolved (2026-10-28)
  resolution: `AGENTS.md:100` limits direct test runs to ordinary projects, removes stale timings and distinguishes CI tiers; `AGENTS.md:102` documents isolated live execution and outer deadlines, and `AGENTS.md:103` supplies non-live Python checks and preflight prerequisites. Synced to both entry points and tracked in `spec-resolve-five-deferred-guidance-items.md`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-compose-the-v1-live-test-topology-plan.md`
  summary: The agent instructions' "zero module-specific code" policy does not exempt the Story 4.12 live-topology test composition.
  evidence: Low; from code review pass 4 (2026-10-24). `AGENTS.md:83` (byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`) says "Zero module-specific code in this repo. Enrolling a module is configuration only." The spec-required test AppHost composes named modules: `tests/Hexalith.McpCli.AppHost/Program.cs:82` and `:85` call `AddHexalithTenantsServer` and `AddHexalithPartiesServer`, `tests/Hexalith.McpCli.AppHost/TopologyConfiguration.cs:13` and `:16` list the three applications and checkouts, and `tests/Hexalith.McpCli.Integration.Tests/GatewaySmokeTests.cs:26` queries `ListTenantsQuery`. None of it branches per module. An agent following the rule could report the topology as a violation or refuse later live-topology work. Scope the rule to production `src/` and name the test topology as the exception in the same bmad-project-context refresh as the entry above; then copy `AGENTS.md` to the other two entry points and run `scripts/check-agent-instructions-sync.sh`. The parent searched the ledger before appending and found no equivalent entry.
  status: resolved (2026-10-28)
  resolution: `AGENTS.md:82` distinguishes production restrictions from the continuing test dependency allowlist; `AGENTS.md:83` permits the existing test-only composition and integration assertions while preserving generic runners and upstream ownership of module behavior. Synced to both entry points and tracked in `spec-resolve-five-deferred-guidance-items.md`.

## Deferred from: code review of spec-4-13-test-every-vector-against-live-gateway-semantics.md (2026-10-26)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-test-every-vector-against-live-gateway-semantics-plan.md`
  summary: RID runtime DLL bytes are compared only when the deps-relative path already exists beside the host, so a flattened copy can skip the check.
  evidence: Unverified (`maybe-false`); medium if true. `tools/live-topology/live_plans.py:283` compares bytes only when `(host.parent / asset).is_file()`. The next loop checks non-RID `runtime` assets by file name. Settle by listing `runtimeTargets` in the built `tests/Hexalith.McpCli.ConformanceHost/bin/Release/net10.0/Hexalith.McpCli.ConformanceHost.deps.json` and checking whether any of those DLLs exist beside the host under a flattened name with bytes that differ from the nupkg. Chunk A review. The ledger had no equivalent entry.
  status: done 2026-11-25
  resolution: Preflight byte-checks a flattened RID-only DLL against the hash-verified package’s declared assets for that basename, including when a nested copy is also present. The adapter tests cover approved, alternate-RID and stale flat copies, and verify the actual Release adapter.

## Deferred from: implementation review of spec-4-14-make-the-live-semantic-lane-blocking-in-ci.md (2026-10-26)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-the-live-semantic-lane-blocking-in-ci-plan.md`
  summary: Qualify the live lane on the actual hosted Ubuntu runner and resolve any namespace prerequisite restrictions.
  evidence: Originally unverified (maybe-false); medium if true. `tools/live-topology/ci.py:155` probes capability-bearing user/PID/network/mount namespaces, and the upstream Aspire job uses ubuntu-latest. Hosted run `40377962105` proves bounded hosted-only namespace setup and the real re-probe succeed; attempt 2 of `40381146665` passes all 21 vectors and the independent smoke, as recorded in the source spec's 2026-10-27 review findings. Isolation and native namespace proofs remain required.
  status: resolved (2026-10-27) by the recorded hosted namespace and full-live evidence; new Builds-pin publication/hosted qualification is tracked separately below.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-the-live-semantic-lane-blocking-in-ci-plan.md`
  summary: Publish the newly qualified Builds revision and obtain hosted CI acceptance for the updated pinned caller.
  evidence: High integration blocker for the current pin. The former `35587cfd104c5750d8ec3c0716933f386d6a0232` revision was published and passed hosted run `40381146665`, attempt 2, as recorded in the source spec. Review patch P13 now moves `.github/workflows/ci.yml:18` and the gitlink to documentation-only child `857ef02dbb4bde1bd4e678546aa41e73fb7d68b1`. `_bmad-output/implementation-artifacts/evidence/story-4-14/review-patches-20261027/verification.json:5` records this new locally qualified, unpublished revision, 323 owner workflow assertions and complete passing local hooks. Its exact owner patch and local Git bundle are retained alongside the index. This implementation stage prohibits pushes and Git remote operations, so no hosted resolution or acceptance is claimed for the new pin.
  status: resolved (2026-10-28) by hosted run `40658496696` (HEAD `dbce3b1`, pin and gitlink `3d7f49a5430294da5bcd437cbdace85c62c42027`): `ci / aspire-tests` passed, and artifact `12803579896` records `fullLiveAccepted: true` with all 21 vectors and the smoke passed. `857ef02` was superseded by the published `3d7f49a` pin. Recorded by code review pass 3 of the source spec.

## Deferred from: code review of spec-4-14-make-the-live-semantic-lane-blocking-in-ci.md (2026-10-27)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-the-live-semantic-lane-blocking-in-ci-plan.md`
  summary: The blocking hosted live lane is intermittent. A Dapr sidecar can lose its gRPC port to another process inside the private topology, and the fixture's liveness checks do not detect the dead sidecar before vectors run.
  evidence: High (verified occurrence, recurrence rate unknown).
    - Attempt 1 of hosted run `40381146665` (HEAD `f6fc9ae`) failed. Its `aspire-hook-evidence` artifact is `12681110107`, generation `5887d89d9f734931bd0391b432a64ff2`, and its runtime-diagnostics `command.stdout.txt` is for run `20261026T185945Z-d09a00de`.
    - In that run, the Parties sidecar logged `Failed to listen for gRPC server on TCP address :44173 with error: listen tcp :44173: bind: address already in use` and then `Dapr runtime stopped`. Port 44173 is inside Linux's default ephemeral range.
    - EventStore's `POST /v1.0/invoke/parties/method/process` then returned 500 (`DomainServiceException`), so `parties.create-party` failed with `gateway_error` 500 at `/invocation`.
    - Attempt 2 (artifact `12680213617`) passed all 21 vectors and the smoke.
    - The fixture (`tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs:51`) passed resource liveness before the vector ran. The CI hooks failed the attempt correctly.
    - Possible directions, not yet decided:
      - prove each sidecar's health before vectors;
      - keep the private network namespace's `net.ipv4.ip_local_port_range` away from the ports the topology allocates;
      - assign fixed ports inside each private namespace.
    - Settle the rate by running the hosted lane repeatedly and grepping each artifact for `address already in use`.
    - The ledger had no equivalent entry.
  status: done 2026-11-24
  resolution: The isolated AppHost assigns distinct internal gRPC ports below Aspire’s target-port pool. The fixture requires every sidecar’s health endpoint at its actual registered HTTP port before dispatch. Composition tests cover the effective configuration and a conflicting Gateway port.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-the-live-semantic-lane-blocking-in-ci-plan.md`
  summary: The agent instructions still say `HexalithEventStoreVersion` comes from the Builds props, but McpCli now pins it in `Directory.Build.props`.
  evidence: Low to medium.
    - `AGENTS.md:92` (byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`) says the compiled EventStore package is `HexalithEventStoreVersion` "in the Builds props".
    - `Directory.Build.props:4` now pins 3.127.0, while `references/Hexalith.Builds/Props/Directory.Packages.props:9` defaults to 3.128.0.
    - An agent that confirms members against the Builds value could use a 3.128.0-only API, which then fails to compile against the restored 3.127.0 package.
    - Fix in the next bmad-project-context refresh: point the line at `Directory.Build.props`, copy `AGENTS.md` to the other two entry points, and run `scripts/check-agent-instructions-sync.sh`.
    - The ledger had no equivalent entry.
  status: resolved (2026-10-28)
  resolution: `AGENTS.md:78`, `AGENTS.md:93`, and `AGENTS.md:99` identify root `Directory.Build.props` as the module-pin source before the central Builds import and require checking effective restored APIs. MSBuild confirms EventStore 3.128.3, Parties 1.5.1, and Tenants 5.10.0. Synced to both entry points and tracked in `spec-resolve-five-deferred-guidance-items.md`.

## Deferred from: code review pass 4 of spec-4-14-make-the-live-semantic-lane-blocking-in-ci.md (2026-10-28)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-the-live-semantic-lane-blocking-in-ci-plan.md`
  summary: The agent instructions list outdated ModelContextProtocol and System.CommandLine versions.
  evidence: Low.
    - `AGENTS.md:78` (byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`) says "ModelContextProtocol 2.2.0, System.CommandLine 2.0.12".
    - `tools/dependency-policy.json:64-66` pins ModelContextProtocol 2.3.0 and System.CommandLine 2.0.14. The story 4.14 range moved System.CommandLine from 2.0.13 to 2.0.14.
    - An agent trusting the instructions can look up APIs or release notes for the wrong package versions.
    - Fix: correct the versions in `AGENTS.md`, or drop them in favor of the central catalog and policy. Then copy `AGENTS.md` to the other two entry points and run `scripts/check-agent-instructions-sync.sh`.
    - The ledger had no equivalent entry.
  status: resolved before this batch. The synchronized instructions already name the restored ModelContextProtocol 2.4.0 and System.CommandLine 3.0.0.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-make-the-live-semantic-lane-blocking-in-ci-plan.md`
  summary: The generic-runner rule in the agent instructions does not cover the spec-required, module-specific source-build list in the CI hook.
  evidence: Low.
    - `AGENTS.md:83` (added by `3c3a0f2`) says "Keep the runners in `tools/live-topology/` generic; change module behavior upstream".
    - `tools/live-topology/ci.py:26-29` names EventStore, Tenants and Parties and carries the approved Tenants `SOURCE_EVENTSTORE` exception. Story 4.14 requires both: it builds "the three root source servers", and the exception was approved on 2026-10-28.
    - An agent or reviewer following the rule will flag or "fix" this required code, as pass-4 BH1 did.
    - Fix: state in `AGENTS.md` that the CI hook's root source-build list and its approved Tenants exception are test-only composition. Copy it to `CLAUDE.md` and `.github/copilot-instructions.md`, then run `scripts/check-agent-instructions-sync.sh`.
    - The ledger had no equivalent entry.
  status: done 2026-11-24
  resolution: The synchronized instructions distinguish owner-specific test fixture preparation from generic vector selection and invocation. The retired SOURCE_EVENTSTORE exception is absent from the current cohort.

## Deferred from: code review of spec-4-15-publish-the-no-new-server-rule.md (2026-10-28)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-no-new-server-rule-plan.md`
  summary: Four of the six approved migration inventories pin source revisions that do not exist in their upstream repositories, so nobody else can check those inventories against source.
  partial_resolution_2026_11_16: Story 5.9 adds Projects 2.1.0 and FrontComposer 1.1.0 candidates pinned to `bf9f98969efa036fd60700c627e712b4375e654a` and `33e71036c04f2b99955376e9c90cbb1fc3a81e64`. Both pins resolve from Git objects and are ancestors of the locally observed owning `origin/main` refs. This resolves the Projects/FrontComposer source-pin accessibility portion through additive successors; exact-byte owner approval, all nine covered roles and separate delivery authorization were recorded on 2026-11-16. McpCli publication `4fbe3e2c356ca6911d8387218dade9a881d8c902`, Projects README-only integration `9452fcc104c3e3a41e849037c51439673cd3e209` and FrontComposer README-only integration `f26304dabf7153c7075fa8c4a82dc8fc537c5ed0` are on their owning main branches, with both approved-completion gates passing. The historical inventories stay immutable, and this does not close the other modules' portion or assert publication, parity or retirement. Evidence: `projects-migration-inventory-v2.1.0.md:6`, `frontcomposer-migration-inventory-v1.1.0.md:6`, and `evidence/story-5-9/verification.md`.
  partial_chatbot_resolution_2026_11_16: The ChatBot 1.1.0 successor at published pin `6a4ca07b18e9b58500dc79dfede1f308da36c828` accounts for all 48 predecessor entries. The pin matched the owning `origin/main` at approval on 2026-11-16. That day the owner approved the exact bytes and all ten named roles and separately authorized delivery. McpCli published the inventories and subsequent review patches. ChatBot published the PS12/PS13 owner README labels in `523dae0f44fded0738d68f019cc5ddedfb8f0456` on 2026-11-22. Historical CI run 43957388915 reproduced the five failures tracked at `deferred-work.md:1043`. The old inventory remains immutable. Evidence: `chatbot-migration-inventory-v1.1.0.md:6`, `evidence/story-5-10/approval.json`, `evidence/story-5-10/delivery-authorization.json` and `evidence/story-5-10/verification.md`.
  evidence: Medium; pre-existing from Stories 4.2–4.4.
    - `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.md:6` (`e2252f29a2dba2b64786ee483eb59fbceaadd387`), `chatbot-migration-inventory-v1.md:6` (`acc934599cf1efff36b0643eddc6a3cc4c2978d5`), `frontcomposer-migration-inventory-v1.md:6` (`81a440a8890a17edb39924bd0cf676eb6f6b5c25`) and `projects-migration-inventory-v1.md:6` (`3d256e632a7645bc2261e668ac7c74be81155f58`) all pin unpublished revisions.
    - GitHub returns HTTP 422 "No commit found" for each one, and the sibling clones under `/home/administrator/projects/hexalith/` lack the objects.
    - The objects exist only in this checkout's `references/Hexalith.{Folders,ChatBot,FrontComposer,Projects}` clones. They were McpCli gitlinks at `cad469e` (on `origin/main`), so published McpCli history also points at commits that do not exist on GitHub.
    - Parties `49373094` and Memories `f6b60d5a` are on upstream `main`.
    - Story 4.15's published plan (`Hexalith.AI.Tools/hexalith-mcpcli-migration-instructions.md:24`, `:38-42`) calls these "source-pinned" immutable snapshots.
    - Fix, for the inventory owners: either push the four objects to a preserved upstream ref, or publish versioned inventory revisions re-pinned to published source.
    - The ledger had no equivalent entry.
  status: done 2026-11-24
  resolution: Verified existing resolution. The approved migration-plan successors replaced the original unavailable inventory bindings.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-no-new-server-rule-plan.md`
  summary: Hexalith.AI.Tools now pins a commitlint policy, but no CI job or commit hook enforces it.
  evidence: Medium; pre-existing gap in the owning repository.
    - AI.Tools `5be77fc` ships `commitlint.config.mjs`, `package.json` (`@commitlint/cli` and `config-conventional` 21.2.2) and `package-lock.json`.
    - Its tracked `.github/` has no workflows, and nothing installs a commit-msg hook.
    - The AI.Tools baseline (`references/Hexalith.AI.Tools/AGENTS.md:56`) names a hook and a blocking CI commitlint gate as its enforcement layers.
    - `references/Hexalith.Builds/.github/workflows/commitlint.yml:3-6` is the reusable gate for repositories that ship exactly these files. McpCli calls it from `.github/workflows/commitlint.yml`.
    - The only evidence the policy works is the one-time `_bmad-output/implementation-artifacts/evidence/story-4-15/parent-final/commitlint.json`. A dropped `extends`, an empty-rules regression or a non-conventional message would therefore reach AI.Tools `main` unchecked.
    - Fix upstream: add a pull-request/push caller of `Hexalith/Hexalith.Builds/.github/workflows/commitlint.yml@<pinned sha>` to AI.Tools.
    - The ledger had no equivalent entry.
  status: done 2026-12-04
  resolution: AI.Tools already has blocking shared Builds validation in CI. The standalone owner commit `191957ac2f5d05435fb6896f5d99d005801d2f8a` adds an opt-in local commit-message hook and manual validator using the committed Builds policy. Seven disposable Git tests passed, and the real v6.13.1 guard accepted a valid commit and rejected a CI-skip marker. The owner commit is local and no hook was installed in the working checkout.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-no-new-server-rule-plan.md`
  summary: Relative links in the root README break on nuget.org, which renders that README for both packages.
  status: Resolved in Story 4.18 local implementation (2026-11-01); every repository link is absolute, verified by the README local-check receipt under evidence/story-4-18/local-implementation-20261101/readme/receipt.json. Fresh packing/publication remains pending.
  evidence: Low; pre-existing pattern.
    - `src/Hexalith.McpCli/Hexalith.McpCli.csproj:14` and `:18`, and `src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj:5` and `:8`, pack `README.md` as `PackageReadmeFile`.
    - nuget.org cannot resolve relative links such as `_bmad-output/...` and `tools/...`.
    - Affected links: `README.md:46` (new in Story 4.15) and the existing `:130`, `:259`, `:261`, `:269`, `:276` and `:287`.
    - The Bootstrap section already uses absolute GitHub URLs.
    - Fix before Story 4.18 publishes: make every repository link absolute (`https://github.com/Hexalith/Hexalith.McpCli/blob/main/...`), or pin them to a revision.
    - The ledger had no equivalent entry.

## Deferred from: code review of spec-4-16-stage-and-validate-the-paired-packages.md (2026-10-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-stage-and-validate-the-paired-packages-plan.md`
  summary: The Windows ACL and process tests that guard profile safety run only in the manually dispatched staging jobs, never in routine CI.
  evidence: Medium; new in Story 4.16.
    - `.github/workflows/ci.yml` has no Windows or macOS job; `WINDOWS_REQUIRED` in `scripts/run-paired-platform-tests.py:14` is enforced only by `stage-pair` in `release.yml`.
    - A Windows ACL regression in `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:171` would merge with green Linux CI.
    - Fix: add a Windows lane for those tests to routine CI.
  status: done 2026-11-24
  resolution: Verified existing resolution. The delivered Windows product job now runs the Windows CLI and Core suites, including the profile process and ACL cases.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-stage-and-validate-the-paired-packages-plan.md`
  summary: Acceptance may not compare its re-verified source evidence with the preparation-time evidence.
  evidence: Medium, unverified.
    - `accept-staged-pair` writes `acceptance-source.json`; `scripts/compare-paired-evidence.py:15-32` reads only `source-before.json` and `source-after.json`.
    - A CI re-run or an upstream `main` move between preparation and acceptance could go unnoticed.
    - To settle it: read `accept-staged-pair` in `.github/workflows/release.yml:295` and the comparator for a cross-check.
  status: done 2026-11-25
  resolution: The retained historical comparator requires the acceptance source receipt to match the final preparation receipt and validate independently. The paired verifier supplies both artifacts before accepting recomputed results. Tests refuse a changed run attempt, a moved upstream revision and reuse of the initial preparation receipt. See [implementation](../implementation-artifacts/spec-bind-historical-acceptance-to-preparation.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-stage-and-validate-the-paired-packages-plan.md`
  summary: An invalid `MCPCLI_HOME` throws lazily from the `ProfilePath` getter, so a verb may bypass the `configuration_invalid` document.
  evidence: Medium, unverified.
    - `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:31` resolves the path on first access; tests cover only `config current`, `modules` and `mcp`.
    - To settle it: run `send`, `query`, `describe`, `operations`, `config set` and `--version` with an invalid override and compare the output.
  status: resolved (2026-11-23). See the "Resolved in the profile and settings follow-up (2026-11-23)" table.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-stage-and-validate-the-paired-packages-plan.md`
  summary: The `.eventstore` directory ACL now carries `ContainerInherit|ObjectInherit`, so sibling files created later inherit user and SYSTEM full control.
  evidence: Medium, unverified.
    - `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:171-177`; tests cover only the profile, lock and temporary files.
    - To settle it: on Windows, create a sibling file after a profile write and inspect its ACL.
  status: done 2026-11-24
  resolution: Verified existing resolution. The Windows inheritance contract is documented and ProfileStoreTests covers both new children and preservation of existing children.

## Deferred from: implementation of spec-4-17-verify-the-operator-setup-experience.md (2026-10-31)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: No genuine first-time operator has timed the README quick start; the recorded 685 s run was by the experienced user, with one observer answer.
  evidence: High; human decision 2026-10-31, no first-time operator was available.
    - `_bmad-output/implementation-artifacts/evidence/story-4-17/timing-attempts.json:11` records `firstTimeOperator: false` and `:66` `unassistedSuccess: false`, against README `b5d5fa56…`; the exception is at `docs/release/operator-setup-checklist.md:72`.
    - The README prompts were corrected afterwards (current README `ac0789f1…` after two code reviews, quick start at `README.md:123-185`); it has 18 local command assertions and Claude Code prompt-behavior checks (`_bmad-output/implementation-artifacts/evidence/story-4-17/review-pass2-20261031/`) but no timed operator run.
    - Fix: when a person new to McpCli is available, run the corrected quick start in a freshly reviewed environment with the procedure in `docs/release/operator-setup-checklist.md:72-78`, and add the attempt to `timing-attempts.json`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: The README packed into both NuGet packages now carries Story 4.17 operator material and more repository-relative links.
  status: Resolved in Story 4.18 local implementation (2026-11-01); original package/environment/session records remain in docs/release/operator-setup-history.md, the packed README retains generic setup and absolute links, and fresh candidate acceptance remains pending.
  evidence: Medium; from the Story 4.17 review.
    - `README.md:119-395` holds the staged-1.2.0 operator section, including the private Platform address `192.168.1.30` (`README.md:199`) and story environment history.
    - New relative links at `README.md:188`, `:197`, `:201` and `:394` will not resolve on nuget.org. The existing relative-link entry (`deferred-work.md:705`) lists anchors that this section moved by about 270 lines.
    - Fix before Story 4.18 publishes: move the story-specific operator material out of the packed README (or trim it to generic setup) and make the remaining links absolute.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: The README's live-CI paragraph no longer says preparation needs the domain modules' source checkouts.
  evidence: Low; introduced by commit `a3989b4` (published-profile work), not by Story 4.17.
    - `README.md:567` says preparation builds both domain hosts against the package cohort; `tools/live-topology/ci.py:383-388` still requires each `references/<module>` checkout and raises `Missing declared direct root source prerequisite` otherwise.
    - Fix: add the source-checkout prerequisite back to that paragraph.
  status: resolved before this batch. The following README paragraph already names the four root owner repositories and links the qualified source prerequisites.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: CI package provenance may omit an executable actually launched by Aspire.
  evidence: Medium, unverified; pre-existing published-profile work. `tools/live-topology/ci.py:231-233` binds only DLL/JSON outputs, while native apphost files also exist. Inspect the effective Aspire/DCP launch command to determine whether any excluded native executable runs; bind the used launch assets and add mutation coverage if so.
  status: done 2026-11-24
  resolution: The qualified Linux Gateway receipt requires the regular executable SDK apphost and rechecks its hash before execution. Regressions cover non-executable and changed apphost files.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: Frozen Memories/Tenants peers are selected by build properties without independent restored-graph assertions.
  evidence: Medium; pre-existing peer-cohort work. `tools/live-topology/ci.py:185-193` checks only EventStore identities, while `tools/live-topology/ci.py:405` passes Memories 3.0.11 and Tenants 5.11.2 properties. Verify the actual required peer identities in project.assets.json and add mutation coverage for ignored/overridden properties.
  status: done 2026-11-24
  resolution: Verified existing resolution. The current 5.5.1 live preparation no longer sets the historical build-time peer overrides.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: Package Gateway socket tests do not independently reject missing or invalid app-channel/workload credentials.
  evidence: Medium verification gap, not a demonstrated authentication bypass; pre-existing package-host work. `tests/Hexalith.McpCli.Manifest.Tests/PackageGatewayBoundaryTests.cs:183-184` sets a valid dapr-api-token and workload assertion for every proof-defect case. Add missing/wrong app-channel and missing/invalid workload-assertion probes against the actual package host.
  status: done 2026-11-24
  resolution: Actual package-host socket tests require HTTP 401 independently for missing and invalid app-channel tokens and workload assertions with valid bound signing proof.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-verify-the-operator-setup-experience-plan.md`
  summary: A clean focused Manifest.Tests build does not build the package Gateway host required by its socket tests.
  evidence: Low; pre-existing package-host work. `tests/Hexalith.McpCli.Manifest.Tests/PackageGatewayBoundaryTests.cs:41` asserts that the host DLL already exists, but `tests/Hexalith.McpCli.Manifest.Tests/Hexalith.McpCli.Manifest.Tests.csproj:12` and the referenced Integration.Tests/AppHost graph have no package-host build dependency. The documented full solution build supplies it; add a build-only project dependency for clean focused runs.
  status: done 2026-11-24
  resolution: Manifest.Tests builds the owned Gateway host through a build-only project reference. The package host is produced by a clean focused Release build before its socket tests run.

## Deferred from: implementation of spec-4-18-publish-the-validated-package-pair.md (2026-11-05)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: Shared bootstrap/public-content verification trusts the official NuGet download and accepted payload equality without an automated cryptographic signature gate.
  evidence: Medium; inherited from the baseline bootstrap verifier. `scripts/recover-bootstrap-release.py:29` excludes repository signatures and core metadata from content comparison, and `scripts/publish-paired-release.py:149` reuses that policy. Both actual 2.0.1 public signatures passed independent `dotnet nuget verify --all`; a future shared gate should define and test missing/invalid-signature handling without retrying a push.
  status: done 2026-11-25
  resolution: Both retained helpers require `dotnet nuget verify --all` on the exact downloaded archive before comparing contents. The shared helper accepted both published 2.0.1 archives and rejects missing, malformed or uncheckable signatures without retrying. See [implementation](../implementation-artifacts/spec-verify-historical-public-package-signatures.md).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: An existing local Builds Props tree can shadow a declared enclosing workspace catalog without proving local ownership.
  evidence: Medium; inherited local-copy trust. `tools/conformance-vectors/v1/verify_artifact.py:25` returns the local directory before declaration checks; the baseline already copied that local path directly. Validate the standalone-versus-superproject ownership rule and add an undeclared-local-tree regression before changing resolution. Current publication used the checked, root-declared catalog.
  status: done 2026-11-24
  resolution: The artifact gate verifies the owning root declaration and prefers the enclosing catalog over any nested tree. Standalone and private-fixture resolution have independent regression coverage.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: Tenants `GetTenantUsers` still treats a rejection-only tenant checkpoint as an existing tenant.
  evidence: Medium; pre-existing in the owning Tenants repository (code review pass 2, 2026-11-05). Story 4.18 guarded only `/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants/Queries/Handlers/GetTenantQueryHandler.cs:50` with `model is null || string.IsNullOrEmpty(model.TenantId)`. `/home/administrator/projects/hexalith/tenants/src/Hexalith.Tenants/Queries/Handlers/GetTenantUsersQueryHandler.cs:55` still checks only `model is null`. After a projected `InsufficientPermissionsRejection` for a tenant that was never created, a global administrator therefore gets success with an empty member list, while `get-tenant` returns "Tenant not found". Fix in Tenants: apply the same guard to every `TenantReadModel` reader and add a users-handler case to `GetTenantCreationEvidenceTests`. Picking up the fix needs a new Tenants release and the usual McpCli artifact/vector rebind.
  status: done 2026-11-24
  resolution: Verified existing resolution. The pinned Tenants GetTenantUsersQueryHandler already refuses read models without a tenant ID.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: The synchronized agent entry points still describe a published-helper-only live topology.
  evidence: Medium (code review pass 3, 2026-11-06); deferred because the fix edits the three agent-instruction files, which must stay byte-identical. `CLAUDE.md:82` (with `AGENTS.md` and `.github/copilot-instructions.md`) says the topology "uses published server-free Aspire helpers … never sibling source project references". After native source preparation, `tests/Hexalith.McpCli.AppHost/Program.cs:95` launches Tenants through `AddProject` from `references/Hexalith.Tenants/src/Hexalith.Tenants/Hexalith.Tenants.csproj`. An agent following the entry points could revert that launch or refuse topology changes. To fix, edit `AGENTS.md`, copy it to the other two files, and run `scripts/check-agent-instructions-sync.sh`.
  status: resolved (2026-11-23). See the "Resolved in the contributor guidance follow-up (2026-11-23)" table.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: Python CI diagnostics preserve opaque bearer credentials from child output.
  evidence: High; inherited at the original 4.18 baseline. `tools/live-topology/ci.py:43` redacts JWTs but `sanitized("Authorization: Bearer syntheticOpaqueToken123")` returns the credential unchanged. Extend the existing sanitizer and add direct/escaped child-output and retained-artifact regression cases.
  status: resolved by epic-4-retro-item-5 (2026-11-09).
  resolution: `scripts/evidence_redaction.py` is shared by CI, live Core diagnostics and release evidence handling. `scripts/tests/test_evidence_redaction.py:15` covers direct and repeated escaped Bearer values; `tools/live-topology/test_ci.py:1515` covers retained child output and `:1944` covers real SIGTERM retention. Verification is recorded in `evidence/epic-4-retro-item-5/verification.md`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: Python CI diagnostics preserve truncated PEM private-key blocks.
  evidence: High; inherited at the original 4.18 baseline. `tools/live-topology/ci.py:45` requires a closing END delimiter; a timeout-truncated BEGIN PRIVATE KEY block survives. Redact through end-of-input and verify direct, escaped and cancellation-retained diagnostics.
  status: resolved by epic-4-retro-item-5 (2026-11-09).
  resolution: The shared PEM rule redacts through a matching end delimiter or end-of-input. `scripts/tests/test_evidence_redaction.py:29` covers complete/truncated key kinds and escaped JSON structure; `tools/live-topology/test_ci.py:1515` and `:1944` verify retained child and cancellation diagnostics. See `evidence/epic-4-retro-item-5/verification.md`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: Malformed topology XML can preserve named private-key element contents.
  evidence: High; inherited at the original 4.18 baseline. `tools/live-topology/ci.py:78` falls back to the text sanitizer after ParseError; a PrivateKey element followed by an unfinished element retains its synthetic key. Add a conservative malformed-XML fallback and cancellation regression without weakening well-formed XML handling.
  status: resolved by epic-4-retro-item-5 (2026-11-09).
  resolution: The shared XML fallback removes private element bodies, attributes and named setting values, including namespaces and truncated input. `scripts/tests/test_evidence_redaction.py:53` covers direct/escaped malformed XML and idempotence; `tools/live-topology/test_ci.py:1515` and `:1944` cover retained and cancellation output. See `evidence/epic-4-retro-item-5/verification.md`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-maintainers-can-verify-and-release-v1-coverage/tickets/story-publish-the-validated-package-pair-plan.md`
  summary: CI capture may exhaust memory when a bounded command emits very large output.
  evidence: Medium, unverified; inherited at the original 4.18 baseline. `tools/live-topology/ci.py:148` reads each complete temporary channel into memory before sanitization, while vectors can run for 270 minutes. A controlled large-output invocation measuring peak memory would establish the practical limit; if needed, design bounded or streaming capture with explicit truncation evidence and credential-safe boundary handling.
  status: done 2026-11-24
  resolution: The live hook omits channels larger than 4 MiB before decoding, records their sizes, and refuses incomplete machine output. Regression tests cover both channels and preserve the real process exit code.

## Deferred from: implementation of spec-epic-4-retro-item-2-close-bootstrap-line.md (2026-11-06)

- source_spec: `_bmad-output/implementation-artifacts/spec-epic-4-retro-item-2-close-bootstrap-line.md`
  summary: Pinned Tenants startup can leave BootstrapGlobalAdmin rejected after a /process HTTP 500, preventing persisted administrator authority in the isolated live lane.
  status: resolved upstream 2026-11-25
  resolution: The current native source pin includes Tenants app-channel readiness revision `26d9a1968b5a13a0af8e187fb20b5ddabd3ed882` and its dispatch regression. The qualified Story 5.4 boundary passed the persisted administrator barrier before proving actor attribution. The historical HTTP 500 evidence remains recorded below.
  owner: Tenants maintainer and EventStore maintainer, then McpCli maintainer for an approved published cohort rebind.
  evidence: High; pre-existing runtime qualification failure, also observed at baseline main before the F2 release changes. `_bmad-output/implementation-artifacts/evidence/epic-4-retro-item-2-bootstrap/hosted-bootstrap-rejections.json:15` records the HTTP 500, `:19` the rejected bootstrap, and `:23` the startup service returning without another dispatch. Run 42230625514 attempt 1 passed 19 vectors and smoke but failed two 60-second authority checks; baseline run 42221463909 failed five on the identical upstream source cohort. First sidecar-health timing supports a startup-readiness lead, but the precise 500 body was discarded upstream and its cause remains unproven. `tools/live-topology/native_cohort.py:37` binds source to public package metadata, so an owner fix needs a new upstream release and approved artifact/vector rebind; this task forbids publication, dependency updates or weakening the gate. Preserve single bootstrap dispatch and the persisted-authority assertion; investigate an own app-channel readiness barrier before the first send and retain the original 500 detail upstream.

## Deferred from: review of spec-epic-4-retro-item-1-restore-green-main.md (2026-11-08)

- source_spec: `_bmad-output/implementation-artifacts/spec-epic-4-retro-item-1-restore-green-main.md`
  summary: Determine whether SDK-generated catalog-reader inputs under obj can bypass the private reader source seal during its first build.
  evidence: Medium if reachable, unverified; discovered while reviewing Story 5.1 against its broad historical baseline. `tests/Hexalith.McpCli.AppHost/NativeCatalogTool.cs:194` exempts obj C# inputs, but `:202` creates a fresh private directory and `:121` performs its sole build. A reviewer used a standalone .NET 10 project in `/tmp/mcpcli-blind-obj-input-hgsp8wm2`, built once, appended a ModuleInitializer to `obj/Release/net10.0/Reader.AssemblyInfo.cs`, advanced its timestamp by one hour, and rebuilt with `--no-restore`; both builds and execution exited 0 and stderr contained "unsealed obj code executed". That second-build experiment did not run GenerateAsync or establish an injection point in its fresh first-build flow. Settle this with an actual GenerateAsync reproduction showing an unaudited generated input entering compilation before the sole build, or evidence that the production preparation flow cannot admit it; add a focused control only if that path is demonstrated. No runtime change or runtime acceptance is claimed by this documentation story.
  status: done 2026-11-25
  resolution: A controlled restore in the actual GenerateAsync flow places an unexpected SDK-named C# source in obj before any compile. The reader now verifies the intermediate directory contains no C# source after restore and before the sole build. The regression asserts only restore ran, the precise refusal, and cleanup of the private reader directory.

## Deferred from: implementation of spec-5-3-enroll-replacement-contracts-and-profiles.md (2026-11-08)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-enroll-replacement-contracts-and-profiles-plan.md`
  summary: The Gateway passes a module's Query error message through as Problem Details `detail` for every status except the invalid-page 400 and 403, and both McpCli heads copy it verbatim.
  owner: EventStore Gateway maintainer, with each module maintainer for its own Query failure text.
  evidence: Medium; upstream handoff from closing Parties C06. `references/Hexalith.EventStore/src/Hexalith.EventStore/ErrorHandling/QueryExecutionFailedExceptionHandler.cs:88-94` returns `queryFailure.Detail` for every status except the invalid-page 400 and 403, including the 400 malformed-request response built from the module's `sentinel: detail` message (`references/Hexalith.EventStore/src/Hexalith.EventStore.Server/Pipeline/SubmitQueryHandler.cs:104-113`), while Command rejections are sanitized (`references/Hexalith.EventStore/src/Hexalith.EventStore/ErrorHandling/DomainCommandRejectedExceptionHandler.cs:43-58`). `src/Hexalith.McpCli.Core/Execution/OperationError.cs:47-51` copies detail or title, reason, clientAction and retryAfter as sent by design, so Query failure text is only as private as the module makes it. Parties returns only sentinel codes there (`references/Hexalith.Parties/src/Hexalith.Parties/Queries/PartySdkQueryService.cs:242`, `:248`), and Story 5.3 pins the McpCli side (`tests/Hexalith.McpCli.Cli.Tests/PartiesMigrationCompatibilityTests.cs:56`). A Gateway-side safe detail for those statuses, with a regression test proving a module message never reaches the public document, would remove the reliance. McpCli must not add module-specific error mapping. The parent searched the ledger before appending and found no equivalent entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-enroll-replacement-contracts-and-profiles-plan.md`
  summary: The Hexalith.Platform reference check runs the McpCli candidate with a `--url` flag and an `EVENTSTORE_TOKEN` environment token, which Story 5.3's single-source rule refuses as `configuration_invalid`.
  owner: Hexalith.Platform reference-check maintainer (Platform Story 4.20 executor).
  evidence: High; upstream handoff from the Story 5.3 review (EC1), kept by the user's decision "Keep rule, hand off to Platform". `references/Hexalith.Platform/checks/reference/runner.py:142` passes `--url` and `:145` sets `EVENTSTORE_TOKEN` at Platform gitlink `01e5b6530af96ad6eaa69cc1867d43def56c43ca`; `references/Hexalith.Platform/checks/reference/test_reference_suites.py:203` pins that environment. `src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:86` rejects that mix before any Gateway call, so every Platform reference run against a McpCli build with this rule exits 2. Platform's own `architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:182` requires a single source; the upstream fix passes the endpoint as `EVENTSTORE_URL` beside `EVENTSTORE_TOKEN` (or both as flags) in `runner.py` and its test, optionally noting the endpoint variable in `references/Hexalith.Builds/docs/check-suite-contract-v1.md:88`. Land it before Platform consumes a McpCli candidate built after this story; McpCli must not relax the rule for this caller.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-enroll-replacement-contracts-and-profiles-plan.md`
  summary: When the Gateway URL and token come from flags or the environment, the selected profile still supplies the session tenant, actor, `allowTenantOverride` and `allowedExtensions`, so one environment's identity settings can accompany another environment's Gateway.
  owner: McpCli maintainer.
  evidence: Medium, pre-existing; found by the Story 5.3 review (EC4). `src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:92-93` resolves tenant and actor (and `:107` `allowTenantOverride`) from the flag, then the variable, then the selected profile regardless of the URL source, and `:119` and `:132` take `allowedExtensions` only from the selected profile. With an active profile for environment A and `--url`/`--token` (or `EVENTSTORE_URL`/`EVENTSTORE_TOKEN`) for environment B, profile A's tenant, actor, override permission and extension allowlist reach B's Gateway. The Gateway still authorizes the token and tenant independently, and Story 5.3's frozen matrix keeps one-source resolution "as today", so the change needs its own decision: ignore or refuse profile identity fields when the connection does not come from that profile, with full-document tests through both heads.
  status: done 2026-12-13
  resolution: Resolved by Story 3.7 slice 1 atomic v2 profile binding (`9b30527f`, merged via `4d467f39`, hardened in PR #11 `f37b3054`). `SettingsResolver.Resolve` (`src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:123-179`) forbids mixing flag/environment connection settings with a profile selection, keeps `profile = null` without reading the profile store whenever connection settings come from flags or environment (preventing active-profile tenant, `allowTenantOverride`, or `allowedExtensions` leakage), and refuses all caller-supplied `actor`/`surface` overrides (`ValidateDisallowedOverrides`).

## Deferred from: planning of spec-5-4-prove-shared-head-parity-and-safety.md (2026-11-09)

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: Harden and consolidate the shared Python redactor and add a committed secret scan, so Story 5.4's committed live evidence can pass "the shared redactor and secret scan" before it is recorded.
  owner: McpCli maintainer.
  evidence: Split from Story 5.4 at planning by the user's decision "Split: item 5 first" (2026-11-09). The redactor half is already tracked as `epic-4-retro-item-5-harden-ci-redaction` (`_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml:272`, `epic-4-retro-2026-11-06.md:285`) and in `deferred-work.md:789`, `:795` and `:801` (opaque Bearer values, truncated PEM blocks and malformed-XML key elements at `tools/live-topology/ci.py:43-101`). Close those rows with that change, not with new entries. The new half is a committed secret scan: none exists in `tools/`, `scripts/` or `.github/workflows/`, and prior evidence used hand-written receipts such as `_bmad-output/implementation-artifacts/evidence/story-4-18/publication-2.0.1-20261105/credential-scan.json`. Epic 4 retro F13 (`epic-4-retro-2026-11-06.md:189-195`, `:294`) left secret scanning with no action item or ledger row. Story 5.4's offline and live test work does not depend on it; only its committed live run and evidence set wait for it.
  status: resolved by the separate epic-4-retro-item-5 prerequisite (2026-11-09).
  resolution: Shared redaction is in `scripts/evidence_redaction.py`; `scripts/scan-evidence-secrets.py:26` scans complete text packets with deterministic file findings and exact input/implementation hashes, returning 1 for detected secrets and 2 for incomplete scans. Regression coverage is in `scripts/tests/test_evidence_secret_scan.py:35` and `:59`; usage and policy limits are in `tools/live-topology/README.md` under "Scanning an evidence packet". The prerequisite's `evidence/epic-4-retro-item-5/secret-scan.json` is generated by this scanner. Story 5.4's dedicated live CI run and final packet scan are bound in its evidence packet; its exact-byte owner verdict is `retirement-blocked`, retaining G01–G06 as blocking; see `evidence/story-5-4-owner-approval/owner-approval.json`. No release or retirement is accepted here.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: Acceptance receipt for the F7 Kelvin alias limitation in Story 5.4, bound to `epic-4-retro-item-9-ascii-tenant-input`.
  owner: McpCli maintainer; the Parties owner accepted the limited Story 5.4 use on 2026-11-09.
  evidence: The frozen spec’s decision 1 records the user’s verbatim "accept" for the Kelvin alias in Story 5.4. Story 5.18 reverses that behavior. `F7Item9KelvinAliasIsRefusedBeforeTheGatewayAsync` in `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs` now pins the refusal through both heads. The rejection-only stream and mixed profile-identity deferrals are tracked at `deferred-work.md:674` and `deferred-work.md:996`.
  status: resolved (2026-11-28) by Story 5.18. Both heads reject non-ASCII public tenants before lowercasing, matching Hexalith.EventStore `main` at `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: Supply selected-cohort C05 execution evidence for forced stale projections and erased or processing-restricted delete/pre-read branches, or record an exact-byte owner-approved inventory disposition.
  owner: Parties maintainer and EventStore Gateway maintainer.
  status: open; retirement-blocking, retained by the Story 5.4 owner's exact-byte approval (2026-11-09); see `evidence/story-5-4-owner-approval/owner-approval.json`.
  evidence: `tests/Hexalith.McpCli.Integration.Tests/SharedHeadBoundaryTests.cs:123` covers first-missing targets and `:136` covers concurrent deactivation with persisted event counting, but neither forces a stale projection or sets an erased/restricted lifecycle state. `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:182` distinguishes those mandatory pre-read/aggregate branches. The enrolled-revision source/test audit in `_bmad-output/implementation-artifacts/evidence/story-5-4/upstream-test-audit.json` identifies repeated-inactive NoOp coverage, without claiming the omitted selected-environment cases executed. The separate rejection-only-stream defect is already tracked (`deferred-work.md:557`) and is not duplicated here.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: Prove persisted actor attribution for the configured operator credential, or record an exact-byte owner-approved inventory disposition for the actor-attribution variant.
  owner: Parties maintainer and EventStore Gateway maintainer.
  status: done 2026-11-25
  resolution: The qualified shared-head boundary verified the persisted signed subject and accepted correlation for independent CLI and MCP creations. See [the focused evidence](tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-prove-shared-head-parity-and-safety-plan.md#verification). The historical owner receipt records its original retirement verdict.
  evidence: `tests/Hexalith.McpCli.Integration.Tests/SharedHeadBoundaryTests.cs:154` proves a durable deactivation count, while `tests/Hexalith.McpCli.Integration.Tests/PersistedPartyEvents.cs:51` retains only sequence and event type. No assertion checks the persisted event/audit user against the configured signed principal. `tests/Hexalith.McpCli.Cli.Tests/CliMcpQueryParityTests.cs:37` refuses an undeclared ActorId but establishes no persisted attribution. Legacy `PartiesMcpRequestContext.cs:35` and `McpContextForwardingHandler.cs:16` at inventory revision `493730941329d1bca3b4f6b2f6a67ffe305c2443` obtain and forward user context. Signed tenant-grant refusals alone do not establish this behavior.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: Explicitly disposition the published raw-string bounds versus the legacy trimmed-input bounds in an owner-approved Parties inventory amendment, or retain the difference as blocking.
  owner: Parties maintainer.
  status: open; retirement-blocking, retained by the Story 5.4 owner's exact-byte approval (2026-11-09); see `evidence/story-5-4-owner-approval/owner-approval.json`.
  evidence: `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:180` assigns the C03 bounded policy and `:181` applies it to C04. Legacy `src/Hexalith.Parties.Mcp/Tools/PartiesMcpTools.cs:566` at `493730941329d1bca3b4f6b2f6a67ffe305c2443` trims each top-level field before the 512/4096 checks. The enrolled 1.5.1 source revision `8c88c27acd5ed3ee2d2f2b6f51f3432d536f2021` documents raw strings, whitespace and repeated IDs in `src/Hexalith.Parties.Contracts/Commands/CreatePartyComposite.cs:10`; `tests/Hexalith.Parties.Tests/Domain/PartyDomainProcessorValidationTests.cs:1419` and `:1440` pin that policy. Those upstream tests prove the stricter behavior, without themselves supplying owner approval of the difference. Exact file/test hashes are retained in `_bmad-output/implementation-artifacts/evidence/story-5-4/upstream-test-audit.json`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D1 — Redact unfinished nested escaped JSON private values through the input boundary.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the private evidence redaction follow-up (2026-11-22)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:172; A synthetic truncated nested output string containing an escaped PrivateKey value retains opaque-private-canary and scans clean. Reproduced during Story 5.4 review. The relevant implementation is byte-identical to the separately landed prerequisite at `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent explicitly excludes fixing redactor item 5 here. This is a new specific counterexample, not a reconfirmation of the older resolved generic redactor rows.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D2 — Decode malformed-XML private setting selectors before selecting their body text.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the private evidence redaction follow-up (2026-11-22)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:102; Both name="Private&#75;ey" and name="Priv&#97;teKey" bodies retain the synthetic canary when a later unfinished tag forces fallback. Reproduced during Story 5.4 review. The relevant implementation is byte-identical to the separately landed prerequisite at `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent explicitly excludes fixing redactor item 5 here. This is a new specific counterexample, not a reconfirmation of the older resolved generic redactor rows.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D3 — Use quote-aware malformed-XML tag boundaries for private attribute values containing >.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the private evidence redaction follow-up (2026-11-22)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:91; A private value first>opaque-private-canary is only partly replaced; the suffix survives and scans clean. Reproduced during Story 5.4 review. The relevant implementation is byte-identical to the separately landed prerequisite at `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent explicitly excludes fixing redactor item 5 here. This is a new specific counterexample, not a reconfirmation of the older resolved generic redactor rows.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D4 — Restore whitespace-separated and adjacent-argv private-argument redaction.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the private evidence redaction follow-up (2026-11-22)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:34; --SigningKey opaque-private-canary and --PrivateKey opaque-private-canary remain unchanged; this support existed in the pre-consolidation CI sanitizer. Reproduced during Story 5.4 review. The relevant implementation is byte-identical to the separately landed prerequisite at `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent explicitly excludes fixing redactor item 5 here. This is a new specific counterexample, not a reconfirmation of the older resolved generic redactor rows.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D5 — Refuse evidence-root symlink ancestors and parent-directory traversal substitutions.
  owner: McpCli maintainer / CI redaction maintainer.
  status: done 2026-11-24
  resolution: The scanner refuses a packet root whose absolute, unnormalized path contains a `..` step or passes through a symbolic-link ancestor with the `root-path-not-canonical` scan error. A regression test covers a linked ancestor, a parent-step substitution and an ordinary relative root. The live-topology scanning guide states the rule.
  evidence: scripts/scan-evidence-secrets.py:38; A task-owned link/packet path whose link ancestor targets real/ scans clean; O_NOFOLLOW protects only the final opened file component. Reproduced during Story 5.4 review. The relevant implementation is byte-identical to the separately landed prerequisite at `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent explicitly excludes fixing redactor item 5 here. This is a new specific counterexample, not a reconfirmation of the older resolved generic redactor rows.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D6 — Consume backslash-escaped quotes inside quoted private arguments before recognizing their terminator.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the private evidence redaction follow-up (2026-11-22)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:34; A quoted --PrivateKey containing an escaped quote retains its synthetic canary suffix after sanitization and scans clean. Reproduced during Story 5.4 review. The relevant implementation is byte-identical to the separately landed prerequisite at `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent explicitly excludes fixing redactor item 5 here. This is a new specific counterexample, not a reconfirmation of the older resolved generic redactor rows.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D7 — Sanitize quoted spans that fail JSON decoding instead of passing them through unchanged.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the quoted evidence and scanner receipt follow-up (2026-11-23)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:163; `string()` returns a `_STRINGS` match unchanged when `json.loads` fails, and the raw-span pass at `:178-183` appends every match without `_scalar`. A quoted span containing a raw tab or newline, or an invalid escape such as `"C:\Users\x"`, therefore keeps JWT, Bearer and PEM values; `sanitized('msg "token eyJabc.def.ghi\tfoo"', environment={})` returns its input. Reproduced during Story 5.4 review pass 2. Prerequisite code from `296617072ab3fb632d2bddb9189b52fd94286f83`; the frozen intent excludes fixing redactor item 5 here.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D8 — Make the redactor's protected-`<` scan linear in the number of JSON string spans.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the quoted evidence and scanner receipt follow-up (2026-11-23)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/evidence_redaction.py:131; for each `<`, `any(start <= match.start() < end ...)` scans every string span until one `<` lies outside a string. JSON-lines logs with `<` only inside strings took 0.39 s at 74 KB, 1.39 s at 148 KB and 5.15 s at 296 KB (about 4x per doubling), so multi-megabyte runtime diagnostics sanitized by `tools/live-topology/ci.py:631` can exhaust the 600-second cleanup reserve. Reproduced during Story 5.4 review pass 2. Prerequisite code from `296617072ab3fb632d2bddb9189b52fd94286f83`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D9 — Restore a minimum length for known environment credentials, or fail closed on short values, instead of rewriting substrings.
  owner: McpCli maintainer / CI redaction maintainer.
  status: done 2026-11-25
  resolution: The scanner and structured evidence entry points refuse a known credential shorter than eight characters before issuing receipts. Diagnostic logging continues to redact known values of every length. Tests cover coincidental numeric and Boolean values, refusal with untouched evidence, and diagnostic redaction. See [implementation](../implementation-artifacts/spec-refuse-short-credentials-in-structured-evidence.md).
  evidence: scripts/evidence_redaction.py:25; `known_credentials` accepts any nonblank value whose name matches `_ENVIRONMENT`, while the replaced `ci.py` rule required at least 8 characters. With `X_TOKEN_TTL=12`, `{"sha256":"ab12cd34ef"}` becomes `ab[REDACTED]cd34ef`; with `SECRET_ENABLED=true`, `{"ok": true}` becomes invalid JSON. Retained hashes such as those in `preparation.json` can be corrupted, and scan verdicts depend on ambient variables. Reproduced during Story 5.4 review pass 2. Prerequisite code from `296617072ab3fb632d2bddb9189b52fd94286f83`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D10 — Test the evidence scanner's `sensitive-path` finding for credential-bearing file names.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the quoted evidence and scanner receipt follow-up (2026-11-23)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/scan-evidence-secrets.py:70; no test in `scripts/tests/test_evidence_secret_scan.py` uses a credential-bearing file name. A clean file named `eyJabc.payload.sig.log` returns `secrets-detected`, exit 1, with `[REDACTED JWT].log`; with `:70-71` deleted it would return `clean`, exit 0, and a silently rewritten manifest path. Pre-verified gap from Story 5.4 review pass 2; add a JWT-name case and a known-environment-value case, both asserting no raw-name echo on stdout or stderr.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D11 — Test the evidence scanner's receipt-write failure exit 2.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the quoted evidence and scanner receipt follow-up (2026-11-23)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/scan-evidence-secrets.py:125; only an existing destination is tested (`scripts/tests/test_evidence_secret_scan.py:172`). Without the `OSError` handler, an unwritable receipt raises a traceback with exit 1, the secrets-detected code, contradicting `tools/live-topology/README.md:360-362`. Pre-verified gap from Story 5.4 review pass 2; use a receipt whose parent is a regular file and assert `(2, '', 'Secret scan failed: receipt could not be written.\n')`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-4-prove-shared-head-parity-and-safety.md`
  summary: R54-D12 — Remove the unused redaction wrappers from the paired-publication verifier.
  owner: McpCli maintainer / CI redaction maintainer.
  status: resolved. See the "Resolved in the quoted evidence and scanner receipt follow-up (2026-11-23)" table.
  prior_status: open; separate prerequisite follow-up, not a waiver or closure of G01–G06.
  evidence: scripts/verify-paired-publication.py:118; `redact_operator` (`:122`) and `private_operator_key` (`:134`) have no callers, and `credentials()` (`:118`) is used only by `scripts/tests/test_paired_publication.py:621-622`. Found during Story 5.4 review pass 2; delete them, or have the tests import `known_credentials` directly.

## Deferred from: planning of spec-5-5-retire-legacy-packages-and-platform-routes.md (2026-11-10)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-retire-legacy-packages-and-platform-routes-plan.md`
  summary: Retire `Parties.Mcp` through a merged upstream Parties release that no longer routes or advertises it (AppHost reference, `parties-mcp` container, startup, samples, operator documentation), with a rollback path to the last legacy version and its SM-3 date (2027-02-05), plus the retirement verifier that fails and names every remaining routing point (Story 5.5 AC1–AC2).
  owner: Parties maintainer, for the release; McpCli maintainer, for the verifier.
  status: open; blocked until G01–G06 close or receive owner-approved dispositions and a new exact-byte Story 5.4 verdict is `retirement-ready`.
  evidence: Split from Story 5.5 at planning by the user's decision "Labels + slip" (2026-11-10). `_bmad-output/implementation-artifacts/evidence/story-5-4-owner-approval/owner-approval.json` records the verdict `retirement-blocked` and retains G01–G06 with their ledger anchors. Upstream Parties `v3.1.1` still ships `src/Hexalith.Parties.Mcp/` (`src/Hexalith.Parties.Mcp/Hexalith.Parties.Mcp.csproj:1` at tag `v3.1.1`).

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-retire-legacy-packages-and-platform-routes-plan.md`
  summary: Older upstream README text still presents legacy surfaces as current features, with no pointer to the new "Legacy compatibility surfaces" section.
  owner: each owning module maintainer (Parties, Memories, ChatBot), reconciled with Story 5.11's product claims.
  status: done 2026-12-04
  resolution: The owner READMEs link older CLI and MCP references to their retained compatibility sections. The approved section bytes, Story 5.11 guidance and install commands are unchanged. Standalone Parties, ChatBot and Memories documentation commits (not pushed; Memories is on a separate local branch): `b781d295b015f45a0103115084f5896747b956e6`, `143aaa975e34ab346e59be22a16b4e06f4562e51`, `e49d357232260ff8c64b0efbf4f3b32a443d97ff`.
  prior_status: open; pre-existing text, deferred by the Story 5.5 review pass 1 (BH7).
  evidence: The sentences predate Story 5.5, and its labels add one root README section per repository (frozen Decision 4). At each repository's `origin/main` used for the label commits: Parties `README.md:28` ("Separate MCP host -- `parties-mcp` exposes …") and `:138`; Memories `README.md:47-48` and `:118-119` (`dotnet pack` / `dotnet tool install` steps for `Hexalith.Memories.Cli`); ChatBot `README.md:3` ("the production CLI adapter, the governed MCP tool surface") and `:78`. Parties pins part of that README text in `SampleOnboardingGuardrailTests`, so a rewording needs those tests updated upstream.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-retire-legacy-packages-and-platform-routes-plan.md`
  summary: Folders `main` `contract-spine-gates` is red. Its approval-bound PD10 v2 conformance set is stale: Folders' own changes drifted it first, and the Story 5.5 Description prefix also changed `src/Hexalith.Folders.Cli/Hexalith.Folders.Cli.csproj` from 1206 to 1324 bytes.
  owner: Folders maintainer (PD10 v2 requalification), with the McpCli maintainer for the label.
  status: open. The gate was already red before Story 5.5. The user decided on 2026-11-10 to keep the label and make no Folders commit; the requalification must rebind the labeled csproj as well. Not patched around (Decision 3).
  evidence: Run 42109497136 at `e88c9400` (2026-11-05, before the label) already fails the PD10 tests on `src/Hexalith.Folders.Server/FoldersDevelopmentOwnerMetadata.cs` ("3207L should be 3078L"). Two Server test files also drifted, and `tests/Hexalith.Folders.Server.Tests/OwnerSourceCompositionAssertionIssuer.cs` is unlisted. Runs 42788931487 (`f1f63909`) and 42789278621 (`a87d0a0d`) report the csproj first ("1324L should be 1206L"; `tests/Hexalith.Folders.Contracts.Tests/OpenApi/Pd10V2ContractTests.cs:309`, `Pd10ConformanceSetTests.cs:72`). A local revert of only the prefix still leaves 5 of 24 PD10 tests failing. Adding the unlisted path to `scripts/pd10-v2-story-owned-paths.txt` and regenerating `_bmad-output/implementation-artifacts/evidence/story-12-2-v2-source-requalification-pending.yaml` with `scripts/generate-pd10-v2-conformance-set.py` passes 24 of 24, but rewrites a manifest bound to `approval_status: pending-a6b`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-retire-legacy-packages-and-platform-routes-plan.md`
  summary: Push the five remaining Story 5.5 label commits to `main`: EventStore `7422ce56`, FrontComposer `01fc48e3` (README-only), Memories `1143ba17`, Projects `77067782` and ChatBot `82f20d5e`. Each is on branch `docs/mcpcli-5-5-compatibility-labels` in its owner repository.
  owner: McpCli maintainer (user credential).
  status: resolved 2026-11-10. All five were pushed with the user's credential after the user's "push all changes": EventStore `3de922e1` (rebased again), FrontComposer `01fc48e3`, Memories `1143ba17`, Projects `77067782` and ChatBot `82f20d5e`. Memories `main` is green. The red EventStore, FrontComposer, Projects and ChatBot runs match their parent commits test for test, so they are pre-existing.
  resolution: `evidence/story-5-5/delivery-outcomes.json` and `labels.json` record every merged commit and `main` run, the read-back passes 14 of 14, and the evidence is rescanned.
  evidence: `evidence/story-5-5/delivery-outcomes.json`, and the `verification.md` sections "Delivery outcome" and "Pre-push sweep". After the pushes, the delivery procedure checked `main` CI, regenerated `labels.json` with `build-labels.py`, reran `verify-labels.py` and rescanned.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-retire-legacy-packages-and-platform-routes-plan.md`
  summary: Add the PS03/PS04 package-Description compatibility labels for `Hexalith.FrontComposer.Cli` and `Hexalith.FrontComposer.Mcp` through FrontComposer's dependency-policy reseal procedure.
  owner: FrontComposer maintainer, with the McpCli maintainer for the label text.
  status: open; deferred by user decision (2026-11-10). The FrontComposer label commit is README-only, so it still meets Story 5.5 AC3, and the README label is unchanged.
  evidence: FrontComposer `eng/dependency_graph.py:353-363` folds every tracked `.csproj`, `.props`, `.targets`, `.proj`, `.slnx`, `.user` and `.rsp` file into `consumer_configuration_sha256` (`eng/dependency-graph-policy.json`). A Description change fails `dependency_graph.py diff --event push` with "consumer Compile/ProjectReference configuration changed from its sealed source projection", and the README says a reseal cannot authorize itself. Follow `eng/dependency-governance.md`: a reseal or activation push first, then the Description change. The prefix text is `labelTemplate.descriptionPrefix` in `evidence/story-5-5/labels.json`. The follow-up must also extend both Story 5.5 scripts. PS04 (`Hexalith.FrontComposer.Mcp`) has no `<Description>` yet, so it gains a new element rather than a prefix. `build-labels.py` searches only for the prefix and records `added: False`. `verify-labels.py` requires that removing the prefix restores the base file, which leaves its `('1', '0')` numstat allowance unreachable, and `DESCRIPTIONS` has no FrontComposer entry. FrontComposer packs per-package READMEs, so a PS03 or PS04 package released before this follow-up ships without a NuGet label (review pass 2, B8).

## Deferred from: implementation of spec-5-12-gate-enrolled-modules-by-operation-shape.md (2026-11-10)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-gate-enrolled-modules-by-operation-shape-plan.md`
  summary: Parties and Tenants adopt the keyed second-Command live scenario at their next vector amendment. Their live Command vector should create an aggregate in a prerequisite, submit a second Command to it with a caller-supplied idempotency key, and read the effect back with a postcondition Query.
  owner: Parties and Tenants maintainers, for the amended vectors and companion plans; McpCli maintainer, for the re-approval.
  status: resolved by Story 5.27. The current Parties and Tenants update vectors create an aggregate in setup, submit a second Command with a canonical caller ULID, and read back its effect. Both vectors assert the key in the expected Gateway request and result, and their current approvals and companion plans bind the amended bytes.
  evidence: The historical vectors in `tools/conformance-vectors/v1/modules/` carried no caller keys. The keyed admission 503 was found in a human session (`spec-4-17`, cited in `sprint-change-proposal-2026-11-10-shape-coverage.md` section 2.5). The Parties acknowledgement defect surfaced in second-Command vectors (`spec-4-13`). The current approval and companion-plan hashes cover the amended `parties.update-party` and `tenants.update-tenant` vectors.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-gate-enrolled-modules-by-operation-shape-plan.md`
  summary: `AGENTS.md` (and its byte-identical copies `CLAUDE.md` and `.github/copilot-instructions.md`) still says "`run-vectors.py` invokes that wrapper for every vector". After Story 5.12 the live lane runs only approved vectors that have a companion plan; a vector without one is loopback-only.
  owner: McpCli maintainer (agent-instruction entry points).
  status: resolved (2026-11-23). See the "Resolved in the contributor guidance follow-up (2026-11-23)" table.
  prior_status: open; deferred by the Story 5.12 code review pass 2 (D1, A3), because the fix edits the agent-context files.
  evidence: `AGENTS.md:102`. The README and `tools/live-topology/README.md` already say "every approved live vector". Edit `AGENTS.md`, copy it to the other two entry points, and run `scripts/check-agent-instructions-sync.sh`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-gate-enrolled-modules-by-operation-shape-plan.md`
  summary: No test checks that the `enrolled-module-conformance` step names in `STAGING_JOBS` match the job's `- name:` lines in `.github/workflows/ci.yml`. A rename in only one file passes every test and first fails when `verify-release-source.py` runs during a paired release, at `validate_jobs` ("Required step … was missing").
  owner: McpCli maintainer (paired-release source gate).
  status: obsolete (2026-11-24). Module tests must not assert workflow YAML text; Hexalith.CiCd owns the workflows.
  prior_status: open; pre-existing gap, deferred by the Story 5.12 code review pass 2 (D2, V2). Story 5.12 renamed the step correctly in both files. Generalize the check after the concurrent Story 5.6 edits to `scripts/tests/test_paired_publication.py` land, so the two changes do not collide.
  evidence: `scripts/verify-release-source.py:38` (`STAGING_JOBS['enrolled-module-conformance']`) and the `ci.yml` step "Validate restored-package integrity, Operation Shape coverage and both heads". Only `test_topology_discovery_required_step_matches_the_current_workflow` (`scripts/tests/test_paired_publication.py:971` at `c9a46a1`) and the `release-automation` assertions compare `STAGING_JOBS` with `ci.yml`. Extending that parser to every `STAGING_JOBS` job defined in `ci.yml` closes the gap.

## Deferred from: review of spec-5-6-reject-new-proprietary-surfaces-in-ci.md (2026-11-11)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-new-proprietary-surfaces-in-ci-plan.md`
  summary: A local MSBuild import or Compile glob in the inspected root, such as `dependencies/*/eng/*.props`, that spans a nested gitlink expands silently without that gitlink's contents. Cross-tree globs through a substituted tree already refuse that case.
  owner: McpCli maintainer (proprietary-surface census).
  status: done 2026-11-24
  resolution: Local import and Compile globs share the substituted branch's `gitlink_below` refusal: an unopened nested gitlink below a glob's literal directory fails as `unavailable-local-import` or `unsafe-or-nested-compile-source` with the glob label as `target`. A census regression covers both refusals and a glob beside a gitlink that still expands. A fresh committed-pin scan before and after the change reported the same 17 pre-existing errors and 494 surfaces.
  evidence: `tools/proprietary-surfaces/v1/check.py:841` (local branch) matches `metadata_paths` with `msbuild_glob` at line 844 and no gitlink check, while the substituted branch in `Resolver.matches` refuses a glob when a gitlink lies below its directory. The fix mirrors that refusal in the local import and Compile branches (`check.py:940`). Run a fresh committed-pin scan first, because the refusal can surface new coverage errors in root references.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-new-proprietary-surfaces-in-ci-plan.md`
  summary: Shell, PowerShell and Dockerfile continuation joining does not model comment semantics, so a following `dotnet publish` can be merged into a comment and missed. The cases are a trailing `\` inside an inline `#` comment, a `#` line after a continued line or a second joining pass, and a full-line comment inside a Dockerfile `RUN` continuation.
  owner: McpCli maintainer (proprietary-surface census).
  status: done 2026-11-25
  resolution: Publication discovery joins each script block using its language’s comment and continuation rules. Dockerfile full-line comments are discarded before joining, and YAML structure is read separately. Tests cover inline and continued shell comments, PowerShell workflow steps, Dockerfile escape directives, and quoted or escaped hashes.
  evidence: `tools/proprietary-surfaces/v1/check.py:1379` (`logical_commands`) joins `\`, backtick and `^` continuations and preserves only whole `#` lines. Reviewer probes: `dotnet build # note \` followed by `dotnet publish missing/Real.csproj` scans with exit 0 and no surface. A Dockerfile `RUN a \` / `# c` / `dotnet publish x` scans with no surface. The fix needs per-language comment stripping before joining, applied once per text.
  prior_status: open; deferred by the Story 5.6 cross-tree resolution review loop 1 (BH3, EC7, EC8). The inline-comment and Dockerfile cases predate the review range. Whether `94f5ee6` introduced the EC7 case is unverified.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-new-proprietary-surfaces-in-ci-plan.md`
  summary: Unresolved `$([MSBuild]::GetPathOfFileAbove('Directory.Build.props', …))` imports never visit or refuse the upward `Directory.Build.props` chain. Name matching explicitly skips `Directory.Build.*` candidates, so parent props and their own imports (for example Builds' `Hexalith.Build.props`) stay unread without a coverage error.
  owner: McpCli maintainer (proprietary-surface census).
  status: done 2026-11-25
  resolution: Committed upward lookups visit the nearest matching metadata and follow its imports. The census reports unresolved and opaque targets, including a match outside the readable trees. Tests cover the nearest match, its transitive import, a symlink and the parent workspace boundary.
  evidence: `tools/proprietary-surfaces/v1/check.py:1059` excludes `Directory.Build.props`/`Directory.Build.targets` from unresolved-import name matching. Commons `src/libraries/Directory.Build.props` and PolymorphicSerializations use this upward pattern. Resolve `GetPathOfFileAbove` against committed trees under the existing one-hop rules, or refuse it, and rescan the committed pins.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-new-proprietary-surfaces-in-ci-plan.md`
  summary: Census amendment 1.0.3 classifies `Hexalith.Platform.Composition` under PE03 and the Builds release-create fixture under PE05. Both go beyond the enumerated lists of those rows in the approved, hash-bound technical-tools migration inventory 1.0.2.
  owner: Platform and Builds owning maintainers; McpCli maintainer for the inventory record.
  status: open; deferred by the Story 5.6 owner-amendment review (2026-11-12). The census amendment, once approved, is the binding census record. Whether the inventory itself needs a versioned amendment is a separate owner decision.
  evidence: `_bmad-output/implementation-artifacts/technical-tools-migration-inventory-v1.md:297` (PE03 lists CatalogBuilder and three qualification executables) and `:299` (PE05 lists `.Cli.Tests`/`.Mcp.Tests` projects). The draft is `_bmad-output/implementation-artifacts/evidence/story-5-6/owner-amendment-draft-20261112/authorization.draft.json`. Corrections to approved inventory bytes follow the versioned-amendment procedure under `evidence/story-5-1/approval/`.


## Deferred from: review of spec-5-2-decide-generic-non-gateway-capability-contracts.md (2026-11-12)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-decide-generic-non-gateway-capability-contracts-plan.md`
  summary: Reconcile Parties' existing destructive classifications and enrolled Commands with AD-23's restricted capability outcome before claiming restricted discovery/submission compliance or retirement readiness.
  owner: Parties owning maintainer and McpCli product/architecture/security owners; reconcile the accepted resolution in Story 5.11.
  status: open; separate owner-approved inventory/exposure resolution required; AD-23 adoption does not authorize runtime removal or override existing approvals.
  evidence: `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.md:134` and `:153` label L03–L05 and T04/T05/T07 destructive; C03–C05 carry the corresponding creation/removal/deactivation variants at `:180`. `src/Hexalith.McpCli/Hexalith.McpCli.csproj:24` still enrolls Parties Contracts. Acceptance requires an exact-byte owner-approved inventory/architecture resolution, corresponding exposure evidence through both heads and direct/chained authorization denials with zero unauthorized persisted effects; retain the retirement gate until that evidence passes. Parent searched the ledger before appending and found no equivalent entry.

## Deferred from: code review of spec-5-2-decide-generic-non-gateway-capability-contracts.md (2026-11-15)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-decide-generic-non-gateway-capability-contracts-plan.md`
  summary: Reconcile epics MR1 with adopted AD-23. MR1 still requires approving a generic catalog/transport extension before retiring any surface that exposes infrastructure administration, MCP resources, migration diagnostics or REST/Dapr-only behavior. AD-23 binds MR1 but admits no extension and retires the Admin heads on confidential UI coverage, so later retirement specs read two conflicting rules.
  owner: McpCli product/architecture owner; reconcile MR1, and its Epic 6 "as written" application, before any Admin or diagnostic-surface retirement spec relies on it, at the latest in Story 5.11.
  status: resolved before this batch. MR1 and the Epic 6 entry both apply adopted AD-23, including confidential UI, withdrawal and local exemptions. The approved architecture bytes are preserved.
  evidence: `_bmad-output/initiative-mcpcli/archive-v6/epics.md:206` (MR1, citing the 2026-09-27 Spine Design Paradigm) and `:302` (Epic 6 applies MR1–MR9 and MR11 as written); `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md:6` binds MR1, and `:165` and `:249` retire the Admin heads on UI coverage; spec Owner Decision 1 (`spec-5-2-decide-generic-non-gateway-capability-contracts.md:47`). Story 5.2 code review pass 3 searched the ledger for MR1 and "catalog/transport extension" before appending and found no equivalent entry.

## Deferred from: code review of spec-5-7-re-disposition-eventstore-admin-and-technical-tool-inventories.md (2026-11-13)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-re-disposition-eventstore-admin-and-technical-tool-inventori-plan.md`
  summary: McpCli `main` CI is red for reasons outside Story 5.7. Restore fails NU1202 because Hexalith.Commons.UniqueIds 3.0.0 supports only net11.0 while targets remain net10.0, and the proprietary-surface census fails on Builds-pin source drift.
  owner: McpCli maintainer with the Commons and Builds owning maintainers.
  status: resolved before this batch. The repository targets net11.0, so UniqueIds 3.0.0 restores, and the proprietary-surface census is no longer a module CI job.
  prior_status: open; pre-existing and not caused by Story 5.7, which changed no dependency, census input or gitlink; still failing on `36a2d51`.
  evidence: `Directory.Build.props:23` sets `net10.0`; `references/Hexalith.Builds/Props/Directory.Packages.props:64` maps UniqueIds to `$(HexalithCommonsVersion)`; `.github/workflows/ci.yml:80` runs the census check, which reports drift in `Tools/package-version-audit.json` and three PowerShell qualification scripts. Failing runs and job details are in `_bmad-output/implementation-artifacts/evidence/story-5-7/delivery/verification.md:33` and `delivery/mcpcli-ci-jobs.json`. A grep of this ledger for NU1202, UniqueIds and package-version-audit found no earlier entry.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-re-disposition-eventstore-admin-and-technical-tool-inventori-plan.md`
  summary: The owner-approved Admin 1.0.2 (`ec388eae…`) and technical 1.0.3 (`7f281017…`) bytes still say `status: pending`, "A2 Amendment approval pending", "pending exact-byte owner approval" and "Candidate label patches remain undelivered". All 14 integrated README labels link to these pages, and unlike AD-23 the bytes never say that `approval.json` sets the effective status.
  owner: McpCli product/architecture owner with the EventStore owning maintainer (Admin) and the technical-inventory owners; deliver both the technical and Admin successors through Story 5.11, with exact-byte approval and label integration.
  status: open; the user chose "Fold into next amendment" in the 5.7 code review (2026-11-13). Correcting approved bytes needs a new version and exact-byte approval. The successors should state approved status, cite `evidence/story-5-7/approval.json`, move the labels with them, and may carry the rejected cosmetic fixes: technical 1.0.3 shares the Admin intro text; the dropped census, authority-model and cross-head headings and predecessor prose references; PE01/PE02's fallback Amendment owner should reflect the preserved Builds maintainer role; AV13's governance-only `retain / exclude` wording; and a verification footer on both successors (pass-3 B3, A3, A6 and B15).
  evidence: `_bmad-output/implementation-artifacts/eventstore-admin-migration-inventory-v1.0.2.md:3`, `:8`, `:17`, `:28`, G1 at `:187` ("A2 successor still requires exact-byte owner approval") and the Approval cells starting at `:77`; `_bmad-output/implementation-artifacts/technical-tools-migration-inventory-v1.0.3.md:3`, `:11`, `:20`, `:33`, G1 at `:185` ("A2 needs fresh exact-byte approval") and the Approval cells starting at `:82`. Every row links `[A2](#a2-amendment-approval-pending)`. `_bmad-output/implementation-artifacts/evidence/story-5-7/verify_amendments.py:87` enforces pending metadata, `APPROVAL` at `:27` and its source-cell check at `:223` enforce that link, and `PREREQUISITE_TOKENS` at `:37` and `:45` enforce the G1 language. Cosmetic successor anchors: technical PE01/PE02 at `:157`/`:158` and Admin AV13 at `:169`; approved bytes remain untouched.

## Deferred from: spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-13)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Resolve the AD-23 K12 reconciliation gap before Epic 6 catalogs Folders Contracts 1.4.0. Adopted AD-23 requires confidential UI only for C01/C10 and their restricted variants, while the pinned Folders 5.12 record decorates and declares those Commands eligible for public agent exposure.
  owner: Folders owning maintainer and McpCli product/architecture/security owners; Story 5.11 indexes the unresolved gap.
  status: open; the 2026-11-13 spec decision retains C01/C10 and M01/M02/M04/M13/L10/L24/L25/L26 as defer/exclude. A separate owner-approved architecture/inventory resolution is required; neither decoration nor the approved 1.1.0 inventory published at `f3c8f5f7c37f2a03287fc41ecf2e7ca8c5f49091` overrides AD-23 or authorizes runtime enrollment/removal.
  evidence: `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md:38` and `:157` retain restriction precedence and the restricted C10 removal variant; pinned Folders `docs/contract/mcpcli-folders-operation-declarations.md:19` records consent including archive/removal. `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:40` records the affected entry IDs and `:42`–`:43` the catalog hold. Ledger grep for Folders/K12/AD-23 reconciliation found no equivalent Folders entry before append; the separate Parties precedent remains at `deferred-work.md:1024`.

## Deferred from: code review of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-13)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: In the approved Folders 1.1.0 bytes, the K12 rationale on M01/M04/L24/L25 contradicts their adopted outcome. Those rows show class `K01` and outcome `decorated-gateway-contract`, but their rationale says "adopted confidential UI only conflicts with 5.12 owner decoration". They are deferred only because their target C10 is K12-restricted. Inventory `:42` repeats the claim for all ten entries.
  owner: Folders owning maintainer and McpCli product/architecture/security owners. Deliver through the Folders successor that resolves the AD-23 K12 reconciliation gap (the preceding 5.8 entry).
  status: open. In the 5.8 code review (2026-11-13) the user chose "Fold into K12 successor" over an immediate 1.1.1 amendment and an errata note. Reason: correcting approved bytes needs a new version, a new exact-byte approval and a PS10/PS11 relabel, and Epic 6 cannot catalog Folders until the K12 successor exists. The successor may also carry the rejected cosmetic fixes B11, B12, B14, B16, E17, A7 and A8 from that review: duplicate diagnostic anchors, the broken A2 sentence at `:28`, V04's AD-23 `:152-153` citation, duplicated V-row replacement lists, the "Above inclusive 1048576" wording, the full V09 affected-row list, and G4/G5/V05 premise source anchors.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:99`, `:102`, `:241`, `:242` and `:42`; `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md:157`; one shared K12 string in `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:245`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: In the approved Folders 1.1.0 bytes, the deferred K12 rows M01/M02/M04/M13/L10/L24–L26/C01/C10 are `defer / exclude`, yet they carry a full replace-style Exact replacement ("C10: `…MutateFiles`; owner eligible; wire …; SubmitCommandRequest(…)"). Other deferred rows say "no decorated replacement" or "None; named prerequisite remains open". The column can therefore read as an approved replacement for exactly the operations that Epic 6 must not catalog.
  owner: Folders owning maintainer and McpCli product/architecture/security owners. Deliver through the K12 reconciliation successor.
  status: open. The user chose "Fold into K12 successor" in the 5.8 code review (2026-11-13), for the same reason as the preceding entry.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:99`, `:100`, `:102`, `:111`, `:153`, `:162`, `:227` and `:241`–`:243`; `replacement()` at `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:270` checks eligibility but not K12 membership.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: In the approved Folders 1.1.0 bytes, the file-mutation drift cells on M01/M04/M13/L24–L26/C10 say only "gains ownerFileId/expectedFileVersion/expectedLockFence". At pin `7eab70e9` both fences are `Required = Newtonsoft.Json.Required.Always`, and the legacy `add-file`/`change-file` tools take them as non-optional `long` parameters. `ownerFileId` reaches the legacy tools only through the `remove-file` `RemoveFileRequest` JSON body, so M13/L26 gain it but M01/M04/L24/L25 do not.
  owner: Folders Contracts/file maintainers with the McpCli enrollment maintainers. Deliver through the K12 reconciliation successor.
  status: open. The user chose "Fold into K12 successor" in the 5.8 code review (2026-11-13), for the same reason as the preceding entries.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:99` and `:162`; pinned Folders `src/Hexalith.Folders.Client/Generated/HexalithFoldersClient.g.cs:11705`, `:11711` and `:11717`; `src/Hexalith.Folders.Mcp/Tools/FileTools.cs:37-38`, `:58-59` and `:66-78`; `drift()` at `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:308`.

## Deferred from: resumed build review of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Record the validation tightening across 23 client, server and domain source files omitted from the approved Folders 1.1.0 source-drift account. Identifier, hash-reference, media-type, UTC-date, problem-code, path, stream-name, ACL, provider-binding, audit, diagnostics and provider-readiness patterns now use absolute end anchors, so trailing-newline acceptance differs from the predecessor. Legacy heads reach server/domain validation as well as SDK validation; audit the affected surfaces across all three layers.
  owner: Folders Contracts/client/server/domain maintainers and McpCli migration-inventory owner; deliver through the K12 reconciliation successor with exact-byte approval and PS10/PS11 label integration.
  status: open; identified during resumed build review on 2026-11-14, pre-existing in the approved inventory. Determine and cite affected M/L/V rows in the successor; preserve current approved bytes and the existing catalog/retirement holds.
  evidence: Folders pin `7eab70e9332c0573b50dce5b219e425b6a2d363c`, compared with published predecessor `2236855ee181bdeed2a103537c66316a1612c792`: client `src/Hexalith.Folders.Client/Serialization/Oq2RequestValidation.cs:13` and `Oq2WireObjectConverter.cs:16`; server `src/Hexalith.Folders.Server/FoldersDomainServiceEndpoints.cs:72`, `AuditEndpoints.cs:566` and `ProviderReadinessEndpoints.cs:660`; domain `src/Hexalith.Folders/Aggregates/Folder/FolderCommandValidator.cs:964`, `WorkspacePathPolicyValidator.cs:224`, `src/Hexalith.Folders/Aggregates/StreamNameSegment.cs:22`, `src/Hexalith.Folders/Aggregates/Organization/OrganizationAclCommandValidator.cs:111` and `OrganizationProviderBindingCommandValidator.cs:151`; handlers `src/Hexalith.Folders/Queries/OpsConsole/FolderScopedDiagnosticsQueryHandler.cs:225`, `TenantScopedDiagnosticsQueryHandler.cs:187` and `src/Hexalith.Folders/Queries/ProviderReadiness/ProviderReadinessValidationService.cs:942`. `git grep -l -F '\z' 7eab70e9 -- src` lists all 23 files; the same query at `2236855e` finds none. `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:308` derives unchanged drift for other rows. Ledger grep found no existing Folders SDK-anchor entry.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Include disabled automatic redirects in the next Folders inventory's cross-cutting transport drift, alongside its existing HTTPS/loopback restriction, and identify the affected legacy endpoints and behavior gates.
  owner: Folders transport/security maintainers and McpCli migration-inventory owner; deliver through the K12 reconciliation successor with exact-byte approval and PS10/PS11 label integration.
  status: open; identified during resumed build review on 2026-11-14, pre-existing in approved 1.1.0. No parity loss is accepted and no approved inventory, receipt or delivered label is changed by this ledger entry.
  evidence: Folders pin `7eab70e9332c0573b50dce5b219e425b6a2d363c`, `src/shared/AdapterCore/BearerTransportPolicy.cs:41` sets `AllowAutoRedirect = false` and `src/Hexalith.Folders.Mcp/Composition/FoldersClientRegistration.cs:19` installs that handler; `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:76` mentions only HTTPS/loopback. Ledger grep found no existing Folders redirect-drift entry.

## Deferred from: code review pass 2 of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: In the approved Folders 1.1.0 bytes, 96 rows say `unchanged: … existing semantics retained`, but the evidence proves only that no legacy surface name was added, removed or renamed. `check_source_drift` compares tool, resource and CLI-leaf name sets plus six generated-model properties, and `check_drift` compares each cell with the builder's own `drift()` text. Between published predecessor `2236855e` and pin `7eab70e9`, 28 legacy-head and shared AdapterCore files changed, and nothing compares tool parameters, CLI options or validation/transport code. The SDK end-anchor and redirect omissions above are two instances; the rest is unaudited.
  owner: Folders MCP/CLI/AdapterCore maintainers and McpCli migration-inventory owner. Deliver through the K12 reconciliation successor, with exact-byte approval and a PS10/PS11 relabel.
  status: open. Found in 5.8 code review pass 2 (2026-11-14); this is an approved-byte defect, handled per the user's pass-1 "Fold into K12 successor" decision. The successor should audit each changed legacy-head file per surface, record every behavior change in its rows or say "no name-level change" where only names were compared, and extend its verifier to compare tool parameters and CLI options between the pins. Until then, no parity or retirement decision may rely on "existing semantics retained".
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:113` (M15, one of the 96 rows); `_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:190-192` and `:202-203`. `git diff --name-only 2236855e 7eab70e9 -- src/Hexalith.Folders.Mcp src/Hexalith.Folders.Cli src/shared` lists 28 files, including `Cli/Commands/CommandPipeline.cs`, `Cli/Commands/CommandOptions.cs`, `Cli/Commands/File/FileCommand.cs`, `Cli/Credentials/CredentialResolver.cs`, `Mcp/Tooling/ToolPipeline.cs`, `Mcp/Tooling/RequestBody.cs`, `Mcp/Tools/FileTools.cs`, `Mcp/Credentials/McpCredentialResolver.cs` and `shared/AdapterCore/{RequestBodyParser,MutationSourcing,QuerySourcing,SafeBearerTokenHandler,LoopbackBypassProxy}.cs`. Ledger grep for "semantics retained", "name-level" and "legacy-head" found no existing entry.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: The approved Folders 1.1.0 bytes still describe themselves as pending: metadata `status: pending` and `approval_ref: '#a2-amendment-approval-pending'`, the A2 heading "Amendment approval pending" with "Until then this is a pending proposal", and every Approval cell linking `#a2-amendment-approval-pending`. The delivered Folders PS10/PS11 README labels send readers straight to this file.
  owner: Folders owning maintainer and McpCli product/architecture/security owners. Deliver through the K12 reconciliation successor.
  status: open. Found in 5.8 code review pass 2 (2026-11-14); handled per pass-1 "Fold into K12 successor", matching the Admin/technical entry above. The successor should state approved status and cite `evidence/story-5-8/approval.json`. It may also carry two rejected cosmetic fixes from that pass: qualify every bare story number as Folders or McpCli (B5), and anchor N01 at `MapFolderPermissionMaintenance(` (`:17`, not the doc comment at `:16`; B13).
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:3`, `:9`, `:22` and `:27`, and the Approval column on every row; `_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:258` enforces the pending metadata. The Admin/technical equivalent is at `deferred-work.md:1048`; ledger grep found no Folders entry.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: In the approved Folders 1.1.0 bytes, every Query-target `replace` row reads `G1/G2/G4/G5 / Story 5.14` (114 occurrences). That ties G1 (Folders 5.12, done) and G2 (Folders 5.13) to Folders 5.14, while in this document "gap / Story" names the owning story (`G6 / Story 5.10`). The Command variant `G1/G2/G3/G5; command-payload-translation / Story 5.13` is ambiguous in the same way. Epic 6 planning could read G2 as closing with 5.14.
  owner: Folders owning maintainer and McpCli enrollment maintainers. Deliver through the K12 reconciliation successor.
  status: open. Found in 5.8 code review pass 2 (2026-11-14); handled per pass-1 "Fold into K12 successor". The successor should give each gap its own owning story, or drop the story suffix and refer to the G table.
  evidence: `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:259`; `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:113` (M15) and `:186` (Q16); G table rows G1–G6 in the same file. Ledger grep for Folders G2/Story 5.14 found no entry.

## Deferred from: resumed pass-2 build review of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Account for Q08 GetFolderIndexingStatus's optional Payload TaskId in the Folders task-context variant. The approved V03 target list omits Q08, while its pinned Contracts type admits optional task context and both legacy adapters explicitly send null. The successor must describe that added capability and its independent authorization treatment across M22, L38, Q08 and V03 rather than imply that existing legacy task semantics cover it.
  owner: Folders Contracts/query/security maintainers and McpCli migration-inventory owner. Deliver through the K12 reconciliation successor with exact-byte approval and a PS10/PS11 relabel.
  status: open; found in the resumed pass-2 build review on 2026-11-14. This is a pre-existing approved-byte omission, handled through the established successor decision; no runtime authority or behavior loss is accepted here.
  evidence: At Folders pin `7eab70e9332c0573b50dce5b219e425b6a2d363c`, `src/Hexalith.Folders.Contracts/Queries/GetFolderIndexingStatus.cs:19` declares optional `TaskId`; `src/Hexalith.Folders.Mcp/Tools/ContextTools.cs:115` and `src/Hexalith.Folders.Cli/Commands/Context/ContextCommand.cs:138` send null. `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:297` omits Q08 from V03; its V03 rationale at `:63` names only Q05 as optional context. Ledger grep for Q08/GetFolderIndexingStatus/task-context found no matching entry before append. Approved inventory, receipt and labels remain unchanged.

## Deferred from: code review pass 3 of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Restore the three gate requirements that the approved Folders 1.1.0 G2 dropped from 1.0.0 G2: content/search egress policy, "Envelope tenant/actor are comparison inputs, never self-authenticating authority", and "Prove denied cross-tenant reads/writes disclose no protected data and cause no mutation". 1.1.0 G2 keeps only "… deny-before-access and zero unauthorized effects remain unproved", though the pinned 5.12 record's G2/G3 still names envelope comparison and seven M rows still cite G2 for path/egress policy. Its Drift cell says "unchanged … existing semantics retained", and no decision records the narrowing, so Folders 5.13 or Epic 6 could close G2 without proving egress, envelope comparison or non-disclosure on denial.
  owner: Folders security maintainers and EventStore/Gateway admission maintainers, with the McpCli migration-inventory owner. Deliver through the K12 reconciliation successor with exact-byte approval and a PS10/PS11 relabel.
  status: open; found in 5.8 code review pass 3 (2026-11-14) and handled per pass-1 "Fold into K12 successor". Approved inventory, receipt and labels remain unchanged.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.md:88` (1.0.0 G2) and `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:89` (1.1.0 G2), generated from `GAPS['G2']` at `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:54`; G2 citations on M21, M22, M41, M44 and M46–M48 at `folders-migration-inventory-v1.1.0.md:119`, `:120`, `:139`, `:142` and `:144`–`:146`; pinned Folders `7eab70e9332c0573b50dce5b219e425b6a2d363c` `docs/contract/mcpcli-folders-operation-declarations.md:167-168`. Ledger grep for Folders egress, envelope comparison and cross-tenant found no entry.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Cite the published drift baseline in the next Folders inventory. The approved 1.1.0 prose says only "Source was refreshed from `e2252f29…`", a commit that GitHub cannot resolve. The published ancestor that the verifier compares, `2236855ee181bdeed2a103537c66316a1612c792`, is bound to `src` tree `d0f81f0f00570c2d8ba1f34af2fcdf7bccb9d7e0` and appears nowhere in the approved bytes, so a reader of the public repository cannot reproduce the drift baseline.
  owner: McpCli migration-inventory owner with the Folders owning maintainer. Deliver through the K12 reconciliation successor.
  status: open; found in 5.8 code review pass 3 (2026-11-14) and handled per pass-1 "Fold into K12 successor". The spec-4-15 entry above (`deferred-work.md:683`) tracks the unpublished 1.0.0 pin. 1.1.0 re-pins the source but not this drift-baseline citation.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:18`; `OLD_SOURCE_PIN` and `OLD_SOURCE_TREE` read by `_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:197`. Ledger grep for `2236855e` found only the SDK end-anchor entry's comparison baseline, not a citation defect.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Exercise the Story 5.8 builder's source-grammar and duplicate guards before reusing it at a new Folders pin, and add the missing duplicate checks. No test reaches `anchor()`'s pinned-source-missing guard; the duplicate-MCP-tool, damaged/duplicate CLI-root-registration, unsupported file-registration/upload-kind, duplicate-CLI-leaf, one-client-call-per-CLI-leaf, upload-helper-link or file-remove grammar guards in `surfaces()`; the helper and call guards in `client_operations()`; `upload_operations()`; or the one-section and one-label checks in `compatibility_section()`/`label_candidate()`. Resources, client calls and declaration-table entries are stored without duplicate checks; duplicate declaration IDs silently use the last row while owner evidence anchors the first. Derive or resolve the five literal header/footer prose anchors with `anchor()` when re-pinning; their current byte-equality check repeats the same literals without validating their destinations. Require each drift-field anchor hit to be unique and inside its validated model block instead of taking the first generated-client match. Both current pins are fixed, all five literal anchors resolve correctly, and each current drift field has one hit, so these hazards do not invalidate the approved bytes.
  owner: McpCli migration-inventory owner. Deliver with the K12 reconciliation successor's builder and verifier refresh.
  status: open; found in 5.8 code review pass 3 (2026-11-14). It is not reachable at the fixed `2236855e`/`7eab70e9` pins, and no approved bytes are affected.
  evidence: `_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:121` (`pinned source missing`), `:137` (unchecked last-wins declaration-table store), `:152`, `:158`, `:166` (`damaged or duplicate pinned CLI root registrations`), `:177` (`unsupported pinned file CLI registration`), `:179` (`upload kind`), `:182`, `:185`, `:188` (`duplicate pinned CLI leaf`), `:191`, `:193` and `:196` (file-remove registration and grammar), `:205` (upload grammar), `:223`, `:225` and `:229` (MCP upload kind, helper link and call grammar), `:231` (unchecked client-call store), `:351` (first-match drift-field anchoring), `:439-440` and `:478-483` (literal BearerTransportPolicy, WorkspaceNativeEndpoints, declarations, FoldersModule and OperationExecutor anchors), `:501-508` and `:519-520`; changed-source test precedents `test_new_root_group_is_not_ignored` and `test_actual_client_calls_and_upload_kinds_are_checked` in `_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py`. Ledger grep for builder guard, source-grammar and duplicate-resource found no entry. The five omitted guard sites were added during code-review pass 4 follow-up; pass 5 added the remaining grammar/store anchors and the prose/drift-anchor hazards, and pass 6 added the declaration-table store, to this same entry without a duplicate deferral.

## Deferred from: resumed pass-3 build review of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Restore the G3 and G4 gate requirements that the approved Folders 1.1.0 dropped, alongside the G2 narrowing above. 1.1.0 G4 omits 1.0.0's "McpCli v1 queries carry no extensions/freshness arguments; a Contracts payload works only if an approved handler translates its semantics". 1.1.0 G3 omits the pinned 5.12 admission rules: conditional file transport/add/change/remove combinations, duplicate detection, cross-field byte limits, and `CommitWorkspaceRequest.auditMetadataKeys` uniqueness. Compare every G1–G6 row with 1.0.0 and the 5.12 record in the K12 reconciliation successor.
  owner: Folders command/query and EventStore/Gateway admission maintainers, with the McpCli contract/transport and migration-inventory owners. Deliver through the K12 reconciliation successor with exact-byte approval and a PS10/PS11 relabel.
  status: open; found in the resumed pass-3 build review (2026-11-14). This is a pre-existing approved-byte omission; the approved inventory, receipt and labels remain unchanged.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.md:89-90` (1.0.0 G3/G4) against `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:90-91` (1.1.0 G3/G4); pinned Folders `7eab70e9332c0573b50dce5b219e425b6a2d363c` `docs/contract/mcpcli-folders-operation-declarations.md:179-182`; repository `README.md:583` still states that queries do not carry extensions.

## Deferred from: code review pass 4 of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Re-cite Folders 1.1.0 in the next technical-tools inventory successor. Technical 1.0.3 PS10 and PS11 still cite Folders inventory 1.0.0, and PS10 cites it at the unpublished `e2252f29`. Story 5.8 kept those bytes unchanged under its Never list; its Code Map says only "The next technical successor cites 1.1.0".
  owner: McpCli technical-inventory owner with the Folders owning maintainer. Deliver through the next technical successor in Story 5.11, alongside the Admin successor, with exact-byte approval and label integration.
  status: open; found in 5.8 code review pass 4 (2026-11-14). The existing technical-successor entry above covers only its pending self-description, not this re-citation. The delivered PS10/PS11 README labels already cite 1.1.0, so the inventory and label citations disagree until the successor lands.
  evidence: `_bmad-output/implementation-artifacts/technical-tools-migration-inventory-v1.0.3.md:147-148`; `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md` Code Map "Leave unchanged"; `deferred-work.md:1049`. Ledger grep for "cites 1.1.0" and "technical successor" found no re-citation entry.

## Deferred from: resumed pass-4 build review of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-14)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Restore the explicit-null admission duty in the Folders successor's G3/G4 gates. Optional nullable CLR members represent omission, not permission to send JSON null; only FileMutationRequest.byteLength admits wire null. McpCli forwards raw JSON, so Folders Stories 5.13/5.14 must reject explicit null wherever the pinned spine forbids it.
  owner: Folders command/query and EventStore/Gateway admission maintainers, with the McpCli migration-inventory owner. Deliver through the K12 reconciliation successor with exact-byte approval and a PS10/PS11 relabel.
  status: open; found during resumed pass-4 build review (2026-11-14). This is a pre-existing approved-byte omission; approved inventory, approval and labels remain unchanged.
  evidence: Folders pin `7eab70e9332c0573b50dce5b219e425b6a2d363c`, `docs/contract/mcpcli-folders-operation-declarations.md:286`–`:293`, compared with `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:90`–`:91` (G3/G4). Ledger searches for explicit-null, wire nullability and CLR omission found no existing entry before append.

## Deferred from: code review pass 8 of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-15)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Restore the readiness and retention obligations that the approved Folders 1.1.0 dropped with 1.0.0's "Readiness and retention gates" section. For each included operation, 1.0.0 required one approved execution vector with loopback request/result parity and live persisted semantic proof, plus AD-21's independent Catalog set/type match. It kept both legacy heads until an approved replacement or explicit withdrawal came with authorization, behavior and release evidence. It stated that resource replacement never authorizes a resource endpoint, and that Folders stays post-v1. 1.1.0 marks 123 rows `include` but keeps only AD-15 closure, Epic 6.1 Catalog acceptance, "G2–G6 … remain gates", "Both legacy heads remain compatibility binaries" and the closed retirement gate. Repository enrollment policy requires vectors per Operation Shape and a plan per Operation kind, not per-operation live proof, so Epic 6 could accept Folders on less evidence than 1.0.0 required.
  owner: Folders owning maintainer and McpCli migration-inventory, enrollment/parity and product/architecture owners. Deliver through the K12 reconciliation successor with exact-byte approval and a PS10/PS11 relabel.
  status: open; found in 5.8 code review pass 8 (2026-11-15). This is a pre-existing approved-byte omission; the approved inventory, receipt and labels remain unchanged.
  evidence: `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.md:316-332` (1.0.0 readiness and retention gates) against `_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:31`, `:64-65` and `:74`. Ledger grep for "execution vector", "Readiness and retention", "AD-21", "live persisted", "post-v1" and "resource endpoint" found no existing entry.

## Deferred from: resumed pass-8 build review of spec-5-8-refresh-and-re-disposition-the-folders-inventory.md (2026-11-15)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-the-folders-inventory-plan.md`
  summary: Align CI SDK installation with the exact qualified managed runtime before a later .NET 11 patch is selected. The workflow requests `11.0.x`, but topology preparation requires the highest installed Core and ASP.NET runtime to be exactly `11.0.0`; a newer patch therefore refuses preparation. Preserve the runtime qualification guard while either pinning installation or separately qualifying a newer runtime and its bound artifacts.
  owner: McpCli CI and live-topology maintenance owners.
  status: superseded 2026-11-25
  resolution: The delivered Builds v6.8.1 Linux setup reads the SDK version from the module’s `global.json`, which specifies 11.0.100. The old `11.0.x` installation is gone. The separate managed runtime inventory check still requires 11.0.0.
  evidence: `.github/workflows/ci.yml:21` supplies the SDK wildcard; `tools/live-topology/ci.py:86` implements exact runtime selection and `tools/live-topology/ci.py:504` applies it to `dotnet --list-runtimes` during preparation. `_bmad-output/implementation-artifacts/evidence/story-5-8/review-pass8-20261115/ci-runtime-maintenance-deferral.json` records the unmodified guard accepting `11.0.0` and refusing `11.0.1`. Ledger searches for `11.0.x`, `11.0.0`, `wildcard` and `highest installed` found no existing entry before append.

## Deferred from: spec-5-9-refresh-and-re-disposition-projects-and-frontcomposer-inventories.md (2026-11-16)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-projects-and-frontcomposer-invent-plan.md`
  summary: Reconcile Projects ListProjectsQuery Payload paging with adopted AD-23 K03 / AD-20 Envelope-only paging before claiming conformity, readiness or parity. The owner-approved spec's intended Envelope-paging difference has not been established by the pinned Payload-declared contract; replacement/include remains a documentary migration target only.
  owner: Projects query/Contracts, EventStore/Gateway and McpCli product/architecture maintainers.
  status: resolved 2026-12-01 (Story 5.21 / DW-82 — Qualified (non-retirement), owner-confirmed 2026-12-01; legacy `PS08`/`PS09` retirement gates remain separate and open).
  resolution: Enrolled `Hexalith.Projects.Contracts` `2.1.0` (`ListProjectsV2Query`, `Hexalith.Projects.Queries.ListProjects.v2`) adopts EventStore Envelope paging under AD-20. Story 5.21 proved populated ordered paging and cursor continuation, authorized safe and descriptive-metadata detail reads (`projects.describe`), and Gateway (`403 insufficient_permission`) plus owner (`404 query_projection_missing`) denials with CLI/MCP parity and zero protected-data leakage against pinned Projects host `e2490842fffba312e1d6caf13cc883ce4e828bde` (`v2.1.0`), while retaining the empty/`Unavailable` `projects.list` baseline. Recorded in `_bmad-output/implementation-artifacts/evidence/story-5-21/dw-82-qualification.json`.
  evidence:
    - `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md:127` requires Envelope paging and says Payload paging supplies no generic paging.
    - At Projects pin `bf9f98969efa036fd60700c627e712b4375e654a`, `src/Hexalith.Projects.Contracts/Queries/ListProjectsQuery.cs:22` and `:26` declare Payload cursor/pageSize, default 50 and maximum 200.
    - `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:270` forwards the rebuilt Payload and `:275` constructs separate Envelope Paging from call options; `tools/conformance-vectors/v1/current/modules/Hexalith.Projects.Contracts/list.vector.json:14` supplies Payload pageSize.
    - `_bmad-output/implementation-artifacts/projects-migration-inventory-v2.1.0.md:51` and G1/G3/V01 record this unresolved gap. Ledger searches for `Projects.*paging`, `K03.*Projects` and `payload.*paging` found no existing equivalent entry before appending.
    - Story 5.21 live resolution: `_bmad-output/implementation-artifacts/evidence/story-5-21/dw-82-qualification.json`, `tests/Hexalith.McpCli.Integration.Tests/ProjectsReadQualificationTests.cs`, and `tools/live-topology/ci.py` (`projects-qualification` in `POST_VECTOR_CASES`).

## Deferred from: code review of spec-5-10-refresh-and-re-disposition-chatbot-and-memories-inventories.md (2026-11-16)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: Correct the owner-approved ChatBot 1.1.0 and Memories 1.1.0 bytes, their generator and verifier, and the authorized PS14 label text in the next ChatBot/Memories successor. Code review pass 1 found eleven groups (D1a–D1k) in approved or authorization-bound bytes. The user chose "Fold into next successor", so the approved packet and prepared labels will be delivered unchanged.
  owner: McpCli migration-inventory and product/architecture owners with the ChatBot and Memories owning maintainers, plus the Memories operator-tooling/custody maintainer for D1c, D1h and D1i. Deliver through the next ChatBot/Memories successor with exact-byte approval and a PS06/PS07/PS12/PS13/PS14 relabel, before any row of either inventory advances from `defer` and before any retirement claim.
  status: open; found in 5.10 code review pass 1 (2026-11-16). The approved inventories, receipt, labels, README patches and delivery authorization remain unchanged.
  evidence:
    - D1a dropped predecessor obligations:
      - `_bmad-output/implementation-artifacts/chatbot-migration-inventory-v1.1.0.md:37` and `memories-migration-inventory-v1.1.0.md:37` say legacy columns preserve scope.
      - `_bmad-output/implementation-artifacts/evidence/story-5-10/build_candidate.py:580` rewrites ChatBot V10's handoff cell; `:584` replaces every G-row prerequisite, `:572` replaces every legacy Source evidence cell, and `:574` replaces V10's Current behavior cell.
      - Lost: ChatBot G2's status-handle decisions; V10's ban on taskId ownership proof and polling/event streaming; Memories G1's payload/envelope separation and annotations; Memories G3's "no module-specific McpCli adapters"; Memories G4's decision list.
      - The successor also drops the "Proposed generic context handoff" section (`chatbot-migration-inventory-v1.md:129-155`) and the "Approval limits and retirement gate" precondition (`:157-161`): before any included operation or legacy withdrawal, establish equivalent safe output/error behavior, build/release compatibility and differential behavior evidence. Neither successor carries that precondition despite adding 5 ChatBot and 20 Memories withdrawals.
    - D1b generic Amendment owner: `build_candidate.py:186` names "<Module> owning and Contracts/handler/admission/security maintainers" on every G row, although the legacy owners of ChatBot G2/G4 and Memories G2/G4/G5/G6 differ. Withdrawal rows also name Contracts/handler maintainers.
    - D1c missed drift:
      - T01–T04 say "source unchanged since the old pin", but Memories `src/Hexalith.Memories.Server/Migration/RedisNaturalLanguageNamespaceMigrator.cs` changed in `f6b60d5a..9d87500e`. The cited `RedisEmbeddingMigrationStore.cs:172` calls it.
      - M11/L11 omit the removal of `actorId` from ChatBot `CommandOperationTransition`.
      - L06 cites `IngestionEndpoints.cs:114` without the fence drift.
      - Both headers call the Contracts project unchanged, but 7 ChatBot and 8 Memories Contracts source files changed.
    - D1d silent anchor drop: `build_candidate.py:287-299` keeps only difflib-equal lines. Memories V08 lost `src/Hexalith.Memories.Server/Activities/Indexing/IndexGraphActivity.cs:119`; the statement is now at `:146`.
    - D1e pending self-description: both successors keep `status: pending` (`:3`) and "It is pending." (`:22`), as do ChatBot G1 (`:114`) and Memories G6 (`:115`). `evidence/story-5-10/verify_amendment.py:50` enforces it. This is the same class as the Admin/technical entry at `deferred-work.md:1048`, which does not cover these successors.
    - D1f self-certifying verifier: `verify_amendment.py:85-92` and `:104` compare against `build_candidate.py` output. The successor verifier needs independent checks. Examples: each G row's Amendment owner includes its legacy Owner, and T-row drift comes from `git diff` over every cited file and callee.
    - D1g–D1k (low):
      - D1g: ChatBot G2–G5 carry write-execution boilerplate because WRITES includes them (`build_candidate.py:59`). Separately, `drift()` (`:453`) appends a period to notes that already end in one, so 22 Drift cells end in doubled periods: ChatBot M08, L02–L05, L08–L11, V01, V03, G2–G5; Memories M01, M03, L03, V04, V05, V07, G3.
      - D1h: PS14 `DaprClient` ignores `--dapr-http`, and the localhost fallbacks are unrecorded (Memories `tools/MigrateEmbeddingVectors/Program.cs:142`, `:223-224`).
      - D1i: the K12/K14 prerequisite lists are narrower than AD-23 `:183-187` and `:219-222`.
      - D1j: L/S rows sit under "## MCP tools" (`build_candidate.py:588-591`).
      - D1k: the PS14 label repeats its 1.1.0 link and its T01–T04 statement (`evidence/story-5-10/upstream/memories/README.patch`).
    - Ledger greps for "context handoff", "IndexGraphActivity", "RedisNaturalLanguage", "MigrateEmbeddingVectors" and a ChatBot/Memories successor found no existing entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: Correct Memories PS14 dry-run exception and exit guarantees in the next approved Memories successor, without rewriting approved 1.1.0 bytes.
  owner: Memories operator-tooling/custody maintainer and McpCli migration-inventory owner; include in the next exact-byte-approved successor and relabel before retirement claims.
  evidence: Medium; pre-existing approved-byte defect R-B9. `_bmad-output/implementation-artifacts/memories-migration-inventory-v1.1.0.md:132` assigns dry-run domain-failure exit 1 and limits unmapped exceptions to bootstrap. At its pinned source, `src/Hexalith.Memories.Server/Migration/EmbeddingVectorMigrationService.cs:65` catches only cancellation around mode execution; `:149` reads configurations/counts/index information without a domain-exception mapper, and `tools/MigrateEmbeddingVectors/Program.cs:77` awaits it without an outer mapper. Redis/Dapr read failures can escape after bootstrap. Ledger searches for dry-run failures/exceptions and EmbeddingVectorMigration found no existing equivalent entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: Record Memories PS14 rollback/abort partial effects and owner recovery obligations in the next approved Memories successor, without rewriting approved 1.1.0 bytes.
  owner: Memories operator-tooling/custody maintainer and McpCli migration-inventory owner; include in the next exact-byte-approved successor and relabel before retirement claims.
  evidence: Medium; pre-existing approved-byte defect R-B10. `_bmad-output/implementation-artifacts/memories-migration-inventory-v1.1.0.md:134` and `:135` omit partial-effect windows. At the pinned source, `src/Hexalith.Memories.Server/Migration/RedisEmbeddingMigrationStore.cs:401` restores aliases/marker before persisting tenant configuration; `:451` aborts through rollback and then drops staging, changes markers and deletes the lock. Later failures can leave restored aliases with stale configuration or incomplete cleanup. Service failure messages at `EmbeddingVectorMigrationService.cs:314` and `:362` do not establish atomic rollback. Ledger searches for rollback aliases/partial effects and abort cleanup found no existing equivalent entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: Story 5.10's generator and verifier still read the unpublished ChatBot `acc934599cf1efff36b0643eddc6a3cc4c2978d5`, so the approved packet cannot be re-verified from a fresh clone. In the next ChatBot successor, bind predecessor reads to a published revision such as `839aee31e2a9be11feab3fb726006bb4c2f890b5`, which has the same `src` tree.
  owner: McpCli migration-inventory owner with the ChatBot owning maintainer; deliver with the next ChatBot successor under the pass-1 "Fold into next successor" decision.
  status: open; found in 5.10 code review pass 2 (2026-11-16). The approved receipt binds 38 `references/Hexalith.ChatBot@acc934599cf1efff36b0643eddc6a3cc4c2978d5:…` pinnedArtifacts and stays unchanged.
  evidence: Medium. `_bmad-output/implementation-artifacts/evidence/story-5-10/build_candidate.py:23` sets the old pin, and `:290` reads predecessor anchors at it. `evidence/story-5-10/verify_amendment.py:123` rev-parses `acc93459:src`. `gh api repos/Hexalith/Hexalith.ChatBot/commits/acc934599cf1efff36b0643eddc6a3cc4c2978d5` returns HTTP 422. The umbrella entry at `deferred-work.md:683` tracks the inaccessible 1.0.0 pin. Its `partial_chatbot_resolution_2026_11_16` (`:686`) covers the published successor pin, but not reproducing the verifier. Ledger greps for "fresh clone" and for the verifier's use of `acc93459` found no existing entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: ChatBot 1.1.0 L11/L12 Drift says "query handler anchors shift", but neither row's Pinned evidence has a query-handler anchor; only M11/M12 do. Correct it in the next ChatBot successor.
  owner: McpCli migration-inventory owner with the ChatBot owning maintainer; next exact-byte-approved ChatBot successor.
  status: open; found in 5.10 code review pass 2 (2026-11-16). The approved bytes stay unchanged.
  evidence: Low. `_bmad-output/implementation-artifacts/evidence/story-5-10/build_candidate.py:422` maps that text to M11, M12, L11 and L12. `chatbot-migration-inventory-v1.1.0.md:78` (L11) and `:79` (L12) cite only CLI, CLI service/formatter, OpenAPI and status-result anchors. The verifier re-derives the same text (`verify_amendment.py:92`). Ledger grep for "query handler anchors" found no existing entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: Memories 1.1.0 PS14 rows T02–T04 cite the `--dry-run` command line as their documentation evidence. Correct it in the next Memories successor.
  owner: Memories operator-tooling/custody maintainer and McpCli migration-inventory owner; next exact-byte-approved Memories successor.
  status: open; found in 5.10 code review pass 2 (2026-11-16). The approved bytes stay unchanged.
  evidence: Low. `_bmad-output/implementation-artifacts/evidence/story-5-10/build_candidate.py:412` uses the fixed needle `'--dry-run'` for every mode, so `memories-migration-inventory-v1.1.0.md:132-135` all cite `docs/operations/embedding-providers.md:214`. At pin `9d87500eaf4c39ce0cec0cb3a03e5dd62c167106`, the `--live`, `--rollback` and `--abort` commands are at `:226`, `:289` and `:300`. Ledger greps for "embedding-providers" and the dry-run needle found no existing entry.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: Story 5.10's later ledger, fixture and delivery changes invalidate Story 5.11's bound evidence. Regenerate Story 5.11's deferral audit, secret-scan receipts and Story 5.10 bindings after 5.10's last ledger edit and its label delivery.
  owner: Story 5.11 (McpCli product/architecture owner with the migration-inventory owner). Story 5.11 owns its packet and its pending explicit owner decision; Story 5.10 does not edit Story 5.11 evidence.
  status: open; found in 5.10 code review pass 3 (2026-11-16). The pass-2 build review routed the mismatch to Story 5.11 (P2-B1) without a ledger entry. `python3 -I _bmad-output/implementation-artifacts/evidence/story-5-11/verify_reconciliation.py` exits 1 at `ccbdd3e` with `deferral accounting/source/owner/gate mismatch`.
  evidence: Medium.
    - `_bmad-output/implementation-artifacts/evidence/story-5-11/build_packet.py:242-267` binds each spec-5-* entry's ledger line, block hash and text. `evidence/story-5-11/deferral-dispositions.json` holds 56 entries, but the ledger at `ccbdd3e` scopes 62.
    - Missing: the six Story 5.10 entries at `deferred-work.md:1191`, `:1218`, `:1223`, `:1228`, `:1234` and `:1240`. The re-anchored spec-5-4 and spec-5-8 entries also changed bytes; this pass-3 entry and later 5.10 anchor fixes change them again.
    - `ccbdd3e` changed `evidence/story-5-11/test_verify_reconciliation.py` from SHA-256 `a90f02d1…` to `7bac50fa…`. `evidence/story-5-11/secret-scan-final.json`, `secret-scan-final-reviewed.json` and `secret-scan-guidance-update.json` still bind the old hash.
    - `evidence/story-5-11/inputs.json` and `evidence/story-5-11/labels.json` bind the current hash of `evidence/story-5-10/labels.json`, which changes when Story 5.10 records its integrated delivery.
    - Ledger greps for "deferral-dispositions", "deferral audit" and "56-versus" found only the original migration-drift entry's audit note (`deferred-work.md:145`), which does not track this mismatch.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md`
  summary: ChatBot 1.1.0 V14 shows `withdraw / exclude` but keeps its legacy text that unsupported erasure/key-rotation variants "remain defer/exclude". Correct it in the next ChatBot successor.
  owner: McpCli migration-inventory owner with the ChatBot owning maintainer; next exact-byte-approved ChatBot successor under the pass-1 "Fold into next successor" decision.
  status: open; found in 5.10 code review pass 3 (2026-11-16). The approved bytes stay unchanged.
  evidence: Low. `_bmad-output/implementation-artifacts/chatbot-migration-inventory-v1.1.0.md:98` carries the predecessor rationale from `chatbot-migration-inventory-v1.md:126` next to the rewritten legacy Disposition cell. `evidence/story-5-10/verify_amendment.py:95-96` requires that cell to equal the amendment disposition. V14 is the only withdrawal row in either successor whose legacy text says defer. The frozen decision says V14's unsupported variants "stay absent". Ledger greps for "V14" and "key-rotation" found no existing entry.

## Deferred from: code review of spec-5-11-reconcile-product-claims-and-the-migration-plan.md (2026-11-19)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reconcile-product-claims-and-the-migration-plan-plan.md`
  summary: Epic 5 GitHub release notes do not include the committed migration status. Hexalith.CiCd owns notes generation; a module `.releaserc.json` hook is forbidden. Keep `docs/release/migration-status.md` as the status document. Append happens only if Builds `invoke_plugins.mjs` is changed upstream.
  owner: Hexalith.CiCd / Hexalith.Builds for GitHub notes composition; McpCli product owner for the committed status file and honest README claims.
  status: resolved 2026-12-01
  evidence:
    - Spec AC3 and task at `spec-5-11-reconcile-product-claims-and-the-migration-plan.md:57` and `:64`.
    - `3511afd` added the hook; `aad8894` deleted it with `.releaserc.json`.
    - `references/Hexalith.CiCd/rendered/Hexalith.McpCli.perimeter.json:13` `absent-glob` `.releaserc*`.
    - `references/Hexalith.Builds/Github/release-version/invoke_plugins.mjs` runs pinned `generateNotes` only.
    - README.md:85 still says "release notes append that committed status".
    - Ledger greps for "migration-status", "releaserc" and "notes append" found no existing equivalent entry.
  resolution: The authorized CiCd/Builds owner approved AC3 against the published [McpCli v5.0.1 release](https://github.com/Hexalith/Hexalith.McpCli/releases/tag/v5.0.1) and successful [release run 46285853838](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/46285853838). The published notes end with the exact migration status from tagged source `b82657a2d4323428c529a09dd959e34fbb2f4539`. The [approval receipt](../implementation-artifacts/evidence/story-5-11/completion/77748cf5a6cb9421.json) binds the committed captures and this ledger resolution.

## Resolved in the private evidence redaction follow-up (2026-11-22)

These resolutions supersede the corresponding open statuses in the Story 5.4 review entries. See `spec-harden-private-evidence-redaction.md` for validation and review findings.

| Finding | Resolution |
| --- | --- |
| R54-D1 | Escaped JSON redaction covers unfinished private values through the fragment boundary and preserves enclosing JSON strings. |
| R54-D2 | Malformed XML selects private body text after decoding selector values. |
| R54-D3 | XML attribute parsing honors quoted tag delimiters and preserves following diagnostics. |
| R54-D4 | Whitespace-separated and adjacent private argument values are redacted in diagnostic text, structured argv, and live command logs. |
| R54-D6 | Argument parsing respects escaped quotes and consumes the complete private value. |

## Resolved in the quoted evidence and scanner receipt follow-up (2026-11-23)

These resolutions supersede the five Story 5.4 entries below their original review heading. See `spec-harden-quoted-evidence-and-scan-receipts.md` for verification.

| Finding | Resolution |
| --- | --- |
| R54-D7 | The redactor handles raw control characters and literal backslashes in malformed quoted diagnostics. The scanner flags the original synthetic JWT, Bearer and PEM fixtures. |
| R54-D8 | The XML search advances past each quoted span once and still detects raw XML following JSON-lines diagnostics. |
| R54-D10 | Scanner CLI tests cover credentials in filenames with clean file content and check the redacted paths in findings, manifest and output. |
| R54-D11 | A scanner CLI test verifies exit 2, empty stdout and the receipt-write diagnostic when a regular file blocks the destination. |
| R54-D12 | The paired-publication verifier drops its three unused redaction wrappers and their unused imports. |

## Resolved in the operator help follow-up (2026-11-23)

See `spec-clarify-operator-help.md` for the review and verification of these five entries.

| Original entry | Resolution |
| --- | --- |
| Story 1.7, unsupported HTTP transport (line 81) | MCP help and the README now match the existing `unsupported_transport` diagnostic about the next release. |
| Story 2.3, profile update and removal rules (line 243) | Profile help and the README explain field values, clearing the extension list and the effect of removing the active profile. |
| Story 2.8, query option help (line 348) | Query help gives entity identifier syntax, paging limits and the nonblank cursor/offset rule. |
| Story 2.10, global option help (line 387) | Global help names the nine supported settings environment variables, shows false overrides and identifies the flag-only output path. |
| Story 3.1, MCP failure delivery (line 461) | The README names the discovery arguments that produce JSON-RPC `InvalidParams` and the tool error codes returned for unknown catalog names. |

## Resolved in the CLI and MCP execution follow-up (2026-11-23)

These five resolutions supersede the original entries. See `spec-close-cli-mcp-execution-deferrals.md` for the verification results.

| Original entry | Resolution |
| --- | --- |
| Story 1.7, returned query cursors (line 87) | A loopback Gateway returns an opaque continuation cursor. The CLI result and both MCP result representations preserve it and omit paging when the response contains none. |
| Story 2.1, MCP startup cancellation (line 169) | Caller cancellation during host startup exits 0. An unrelated cancellation exception still produces the structured startup error at exit 2. |
| DW-2, CLI descriptions (line 440) | The profile selection argument has help text, and a regression checks each argument and option in the production command tree. |
| Story 3.2, SDK hosted-service faults (line 470) | The CLI test faults the session run by the registered MCP hosted service and checks the serving diagnostic and exit 2. |
| Story 3.3, query listener cleanup (line 479) | All 19 query payload and routing cases use the shared disposable loopback Gateway, which binds its port once and cancels its accept loop on disposal. |

## Resolved in the contributor guidance follow-up (2026-11-23)

These resolutions supersede the original findings, whose text is retained for the story evidence. See [the verification and review](../implementation-artifacts/spec-align-cli-and-live-test-guidance.md).

| Original finding | Correction in the synchronized instructions |
| --- | --- |
| Story 2.11, CLI results and errors (line 419) | The output rules now cover tables, result files, error documents and the MCP protocol channel. |
| Story 2.11, v1 scope (line 423) | The guidance identifies deferred Query arguments and Command status lookup in PRD §8.2 and the identity-server and direct Module API exclusions in §8.3. |
| Story 2.11, regex anchors (line 427) | Whole-string .NET validation and the ECMA-262 pattern exported in ULID schemas have separate rules. |
| Story 4.18, AppHost project launches (line 792) | The test AppHost may launch a source project or a prepared host. Its build-time dependency rules still require repository-owned project references. |
| Story 5.12, live vector selection (line 993) | The full live run selects approved vectors with companion plans. The remaining approved vectors run in loopback. |

## Resolved in the query contract follow-up (2026-11-23)

See [the implementation and verification](tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-invalid-default-query-ids-at-catalog-admission-plan.md).

| Original finding | Resolution |
| --- | --- |
| Story 1.7, explicit aggregate ID overrides a Query constant | AD-19 defines the constant as a default. Both heads now test that omitting the ID uses the default and a valid explicit ID overrides it. The existing payload-accessor agreement check still applies. |
| Story 1.7, whitespace Query cursor with an offset | The documented paging contract preserves empty or whitespace cursors with offsets. Core, CLI and MCP tests check the forwarded values and keep the refusal for a nonblank cursor with an offset. |
| Story 2.8, unusable ULID query defaults | Catalog admission and execution share the aggregate identifier rule. An invalid default is excluded with `invalid_routing_value`. The dual-source declaration still reports `ambiguous_aggregate_id` first. |
| Story 2.9, MCP protocol coverage for Gateway failures | SDK session tests verify the structured and text error documents for a Gateway rejection and a 2xx client exception. The child-process test also checks that a Gateway 409 leaves the stdio session usable. |
| Story 3.3, differently cased MCP paging keys | Both supported session revisions report JSON-RPC `InvalidParams` for case variants of `pageSize`, `offset`, and `cursor`. The SDK previously dropped those keys and could run the query without the requested paging. |

## Deferred from: spec-close-loopback-evidence-deferrals.md (2026-11-23)

- source_spec: `_bmad-output/implementation-artifacts/spec-close-loopback-evidence-deferrals.md`
  summary: Bound loopback diagnostic capture while draining child stderr and retain diagnostics for discovery and malformed-Payload probes.
  evidence: `tools/conformance-vectors/v1/run_loopback.py:276` collects child output through `subprocess.run` and `:300` writes MCP stderr to a temporary file before applying the retention cap. `:820` retains operation and scripted Gateway-error observations. Discovery and the malformed-Payload probes at `:928` do not use those observation paths.
  status: resolved (2026-11-23). Both heads drain stderr with a 64 KiB retention limit and write redacted diagnostics for discovery and malformed-Payload probes. See [verification](../implementation-artifacts/spec-preserve-conformance-replay-evidence.md).
- source_spec: `_bmad-output/implementation-artifacts/spec-close-loopback-evidence-deferrals.md`
  summary: Reject duplicate JSON property names in loopback Gateway request bodies before comparing their fields.
  evidence: `tools/conformance-vectors/v1/run_loopback.py:196` parses request bytes with `json.loads`. A duplicate property is collapsed before `_expect_fields` can compare it against the approved request body. The offline vector loader has a duplicate-key guard at `tools/conformance-vectors/v1/validate.py:56`.
  status: resolved (2026-11-23). The Gateway reuses the offline decoder and rejects duplicate members, including escaped spellings of nested members, before consuming the response script. See [verification](../implementation-artifacts/spec-preserve-conformance-replay-evidence.md).

## Resolved in the profile and settings follow-up (2026-11-23)

These resolutions supersede the original ledger findings. See [verification](../implementation-artifacts/spec-close-profile-settings-deferrals.md).

| Original finding | Resolution |
| --- | --- |
| Story 1.7, profile allowlists above 32 entries | A profile can store and resolve 40 valid keys. The 32-entry limit applies to extensions sent on a single command. |
| Story 1.7, short tokens in configuration output | Short tokens are fully masked. CLI tests cover current settings and profile listings. |
| Story 2.3, invalid profile tenants | New tenant values must satisfy Gateway grammar after invariant lowercasing. Older values remain readable and can be repaired in place. |
| DW-1, dollar-anchored validation regexes | The CLI test suite checks generated regexes in the product runtime assemblies for an unescaped terminal dollar anchor on caret-anchored patterns. |
| Story 4.16, invalid profile home | Process tests cover the error document and output channel across discovery, execution, profile management, and MCP. Version reporting succeeds independently of the profile store. |

## CLI result output follow-up (2026-11-23)

See [implementation and verification](../implementation-artifacts/spec-close-cli-result-output-deferrals.md).

| Original finding | Resolution |
| --- | --- |
| Story 2.3, null active profile in management documents | The planning criteria now distinguish the explicit empty selection from an absent optional field. |
| Story 2.9, FIFO without a reader | FIFO writes use nonblocking open and write. Tests cover a draining reader, a missing reader, and a pipe that fills. |
| Story 2.11, seekable character devices outside `/dev` | Native file type selects direct output. The Linux proc-fd device test exercises a seekable device, and a separate device-node test runs where `CAP_MKNOD` is available. |
| Story 2.11, lost command identifiers after output failure | The CLI error reports the accepted message ID and submitted correlation ID when a command result cannot be written. |
| Story 2.11, mode-bit preflight test skipped as root | The existing-file test runs independently of whether the test process can bypass the new-file parent permissions. |

## Deferred from: review of spec-close-cli-result-output-deferrals.md (2026-11-23)

- source_spec: `_bmad-output/implementation-artifacts/spec-close-cli-result-output-deferrals.md`
  summary: Recheck result-target identity at open time if another process replaces the destination between inspection and opening.
  evidence: `src/Hexalith.McpCli/Cli/CliOutput.cs` still opens devices and existing regular files by path after inspecting the path. A concurrent replacement with a FIFO can affect those branches. FIFO writes themselves open nonblocking.
  status: done 2026-11-25
  resolution: The CLI compares the inspected and opened type and identity before backing up, truncating or writing an existing target. Unix opens are nonblocking, and the regular preflight repeats the handle check. Regression tests cover replacement files, FIFO swaps and protection of profile aliases.


## Priority follow-up dispositions (2026-11-24)

The ten implementation entries above carry dated closures. The selection used
explicit severity followed by original ledger order within each severity.

| Skipped finding | Disposition |
| --- | --- |
| First-time operator quick-start timing | Open. A new operator must independently run and time the approved procedure. |
| Tenants bootstrap HTTP 500 and persisted administrator authority | Open. Tenants and EventStore own the startup behavior. Closure requires an approved owner cohort and live proof. |
| Platform reference runner mixes flag URL and environment token | Open. The Platform owner must update its runner. McpCli retains the approved one-source rule. |
| FreeBSD x64 output inspection | Open. This host has Linux and Windows. An actual FreeBSD x64 runtime is needed to qualify the ABI. |
| Story 3.1 MCP output schema coverage | Already implemented. Both revisions exercise structured success and error documents in `McpOutputSchemaTests`. |
| Story 4.3 exact closure after the old Builds bump | Superseded. The current package cohort has its own exact restored policy and Manifest gate. |
| Story 4.5 enrollment could omit the inventory | Already implemented. `EnrolledModuleCoverageTests` derives the check from every enrolled package. |
| Tenants first-member policy and Tenants structural test | Open upstream. The Tenants maintainers own authorization and the failing source check. |
| Old Tenants dependency floor and decorated release candidate | Superseded. The current public Tenants Contracts, published vectors, and live plans replace the original candidate. |
| Parties contact preference, validation rejection size and absent-party mutation | Open upstream. The Parties maintainers own these domain behaviors and their regression suites. |
| Parties producer-side Catalog check | Open upstream. McpCli tests the enrolled artifact. A producer-side gate requires a Parties change. |
| Published topology fixture cross-process lock | Superseded locally. The current owned lifecycle applies its startup cancellation budget to lock acquisition. |
| RID assets flattened beside the ConformanceHost | Open pending a deployment exhibiting that layout. The current Release host has its selected RID assets at their declared paths. |
| Four inaccessible migration source pins | Superseded by the approved published inventory successors. |
| AI.Tools commitlint enforcement | Open upstream. AI.Tools owns its hooks and delivered workflow. |
| Routine Windows profile tests | Already implemented. The Windows product job runs the Windows CLI and Core suites. |
| Old paired acceptance source comparison and bootstrap signature checks | The triggering module release workflow was replaced by central Builds publication. Kept open for the owners of historical recovery and the successor release workflow. |
| Windows profile directory ACL inheritance | Already specified and tested. `ProfileStoreTests` covers inheritance for new files and preservation of existing children. |
| Frozen Memories and Tenants peer build properties | Superseded. The current EventStore 5.5.1 preparation does not use the historical build-time overrides. |
| Tenants query treats a rejection-only checkpoint as existing | Already implemented upstream. The current handler also checks the stored tenant identity. |

## Next priority follow-up dispositions (2026-11-24)

Ten implementations carry closure notes at their original entries. Existing
fixes, obsolete items and blocked findings did not count toward those ten.

| Skipped finding | Disposition |
| --- | --- |
| First-time operator timing, Tenants bootstrap, Platform reference authentication | These high-priority findings still need an independent operator or their owning team's action. |
| FreeBSD x64 and flattened ConformanceHost RID assets | An actual FreeBSD x64 runtime and a deployment with the affected asset layout are still needed. |
| Tenants first-member policy and structural test, Parties behavior and producer checks, EventStore Query error detail, AI.Tools commit validation | The upstream repositories own the changes. |
| Paired acceptance comparison and bootstrap signature verification | Central publication replaced the triggering workflows. Historical recovery and successor decisions remain with their owners. |
| First-build native catalog-reader source sealing | The original second-build evidence did not reach the qualified fresh build. The first-build question remains open. |
| Profile identity with a Gateway selected from flags or environment | The current precedence is documented. Changing it requires a decision on dropping or refusing inherited profile values. |
| Memories and ChatBot inventory corrections | These require approved versioned successors. |
| Story 5.11 evidence refresh | The approved evidence is a historical snapshot. Regenerating the bound audit for the current ledger requires approval of new bytes. |
| Existing MCP fault coverage, CLI/profile checks, Catalog checks and source guidance | The current code, regression tests, and earlier ledger tables already cover the findings. Original entries carry the verified resolutions where they were missing. |

## Deferred from: review of spec-close-next-seven-deferred-work.md (2026-11-24)

- source_spec: `_bmad-output/implementation-artifacts/spec-close-next-seven-deferred-work.md`
  summary: The evidence scanner checks its root path once and then walks and opens packet files by path, so a directory replaced by a link after the check can still redirect the scan.
  evidence: Medium if exploited, unverified. `scripts/scan-evidence-secrets.py` calls `reached_through_link_or_parent` before `os.walk`, and `os.open(..., O_NOFOLLOW)` guards only each file's final component. Opening the root with `O_DIRECTORY|O_NOFOLLOW` and walking with `os.fwalk` or `dir_fd`-relative opens would close the race. The race predates R54-D5, whose closure refuses static linked ancestors and parent steps.
  status: done 2026-11-25
  resolution: The scanner opens each root component and descendant directory without following links. It enumerates and opens files relative to the retained directory descriptors. Tests cover directory substitutions before opening and confirm a file read stays anchored after a directory rename.
- source_spec: `_bmad-output/implementation-artifacts/spec-close-next-seven-deferred-work.md`
  summary: The census refuses a local or substituted glob whenever an unopened gitlink lies below its literal directory, even when the glob's single-segment wildcards cannot reach that gitlink.
  evidence: Low; a fresh committed-pin scan shows no affected root. `gitlink_below` in `tools/proprietary-surfaces/v1/check.py` ignores pattern depth, so `eng/*.props` with a gitlink at `eng/tools/vendor`, or a root-level `*.props` beside `references/*` gitlinks, fails closed. Refuse only when the pattern has `**` or its segments can match the gitlink path or one of its parent directories.
  status: done 2026-11-25
  resolution: Local imports, local Compile items and substituted globs share a segment-aware gitlink check. Tests cover reachable gitlinks, deeper and mismatched paths, and recursive globs across the same substituted tree.

## Next seven follow-up dispositions (2026-11-24)

Seven implementations carry dated closures at their original entries: Story 2.1 host configuration, Story 2.3 HTML-safe escaping, Story 2.5 live Query proof criteria, the Story 2.8 canonical ULID text and executor order, Story 5.4 R54-D5 and the Story 5.6 local gitlink globs. The selection used explicit severity, then original ledger order. Already resolved, blocked and decision-dependent findings did not count toward those seven.

| Skipped finding | Disposition |
| --- | --- |
| High, Medium and Low findings named in the two earlier disposition tables | Unchanged. They still need an independent operator, an owning team, a qualifying runtime or deployment, an approved successor or a decision. |
| Tenants default user for `get-user-tenants`, audit stream selection and empty configuration keys (Low) | Open upstream. The Tenants maintainers own these handler and validator behaviors. |
| Story 2.3, clearing a stored tenant or actor | Needs a decision. Empty tenant and actor values are refused deliberately and tested, and the entry records the gap as by design for v1. |
| Story 2.3, token input without command-line exposure | Needs a decision on a new secret-input surface. The README's private profile script already keeps the token out of command arguments. |
| Story 2.7, identifiers for uncertain command failures | Needs a decision. Story 2.9 froze generated tracking fields out of errors, and PRD §8.2 defers Gateway Command status lookup. |
| Story 2.8, Identifier Kind in discovery | Needs a decision on the public discovery document and MCP output schema shape. |
| Story 2.11, Linux ARM output inspection in CI | Hexalith.CiCd owns the workflow matrix. |
| Story 5.4, F7 Kelvin alias acceptance | An acceptance record rather than work. Retro item 9 and Story 5.18 own the canonicalizer fix. |
| Story 5.4, C05 evidence, actor attribution and raw-string bounds | Need owner-approved inventory dispositions or new execution evidence. |
| Story 5.4, R54-D9 short known credentials | Needs a decision. A minimum length reverses the retro item 5 review's High-severity choice to redact every nonblank known value, and failing closed keeps scan verdicts dependent on ambient variables. |
| Story 5.5 retirement, upstream README, Folders gate and FrontComposer labels; Parties and Tenants keyed vectors | Owner releases, owner gates or user-deferred label work. |
| Story 5.12, STAGING_JOBS and workflow step names | Obsolete. Module tests must not assert workflow YAML text. |
| Already resolved: Story 1.7 profile allowlists, settings tests and blank operations; Story 2.1 profile snapshots and repair; Tenants enrollment; Catalog timing isolation; the net10 restore failure | The original entries now carry the verified resolutions, together with the entries earlier follow-up tables had closed. |


## Deferred-work follow-up dispositions (2026-11-25)

Selection follows recorded severity and ledger order. The seven new implementations carry dated closures at their original entries. The following entries did not count toward the seven.

| Skipped findings | Reason |
| --- | --- |
| First-time operator timing | An independent first-time operator must run the approved procedure. |
| Tenants bootstrap and handler findings, Parties behavior and producer checks, EventStore Query diagnostics, Platform reference authentication and AI.Tools commit validation | The owning repositories control the affected code, published artifacts or policy. |
| FreeBSD x64 and Linux ARM output qualification | They require the corresponding runtime or a CiCd-owned runner change. |
| Story 2.3 field clearing and secret input, Story 2.7 uncertain command failures, Story 2.8 Identifier Kind discovery, inherited profile identity, and R54-D9 short credential handling | They require decisions about the public settings and discovery contracts, generated tracking fields, or evidence redaction policy. |
| Historical acceptance comparison and NuGet signature gating | Central publication replaced the triggering workflows. The historical and successor checks remain with their respective owners. |
| Story 5.4 F7 Kelvin-alias acceptance | This entry records an acceptance. The canonicalizer change is tracked separately. |
| Story 5.4 C05, actor attribution and raw-string parity, Parties restrictions and retirement, Folders gate, FrontComposer labels, and keyed Parties/Tenants vectors | They require owner releases, approved inventory or vector successors, or qualifying execution evidence. |
| Story 5.2 MR1 and Epic 6 | The current epics already apply the adopted AD-23 dispositions. |
| The PE03/PE05 census classifications, historical inventory wording, Folders K12 successor and builder guards, Projects paging, ChatBot/Memories corrections and the Story 5.11 evidence refresh | They require their recorded architecture, inventory, or exact-byte successor approvals. |
| CI managed-runtime selection and generated migration release notes | Hexalith.CiCd owns the workflow and release configuration. |

## Six-item follow-up dispositions (2026-11-25)

Two entries had an approved implementation or a locally executable proof. Story
5.16 superseded the earlier private token entry design blocker. The qualified
boundary supplied the persisted actor proof for Story 5.4. The original entries
carry the closures. Sixty-one entries remain open, including partial closures.

| Skipped findings | Dependency or disposition |
| --- | --- |
| First-time operator quick-start timing | The approved procedure needs an independent first-time operator. |
| Tenants bootstrap, authorization, handler and source-test findings, Parties handler and producer checks, EventStore Query diagnostics, and Platform authentication | Their owners control the affected code, qualified source and published artifacts. |
| AI.Tools commit enforcement | The current pin uses Builds CI for blocking commit validation. The AI.Tools owner controls local hook installation. |
| FreeBSD and Linux ARM output qualification, CI runtime selection, and generated notes | These need the target runtime or action by Hexalith.CiCd. |
| Profile tenant and actor clearing, inherited profile identity, uncertain command tracking, Identifier Kind disclosure, and R54-D9 short credentials | These need public contract or redaction policy decisions. A submitted ID alone cannot identify every keyed Gateway command. |
| Historical paired acceptance and signature checks | Central publication replaced the old workflows. Historical recovery and successor verification belong to their release owners. |
| Story 5.4 C05 and raw-string parity, Parties restrictions and retirement, Folders gate, FrontComposer labels, and keyed Parties/Tenants vectors | These need an approved fixture or inventory, an owner release, or an approved vector change. |
| Folders K12, Projects paging, census classifications, historical inventory wording, ChatBot/Memories successors, and the Story 5.11 evidence refresh | These need the approved architecture, owner host and selected data, or exact-byte successors recorded at their entries. |

## Six deferred-work implementations (2026-11-25)

The original entries record five changes and the FreeBSD verification.
The Tenants startup and structural fixes
were already present upstream, and the old SDK installation wildcard was
superseded. Those three dispositions are excluded from the six. Fifty-two
previous entries remain open, including partial closures. The cancellation
failure found during verification adds one open entry, for a total of 53.

| Skipped findings | Reason |
| --- | --- |
| First-time operator timing, Platform reference authentication | A first-time operator must run the approved procedure. The Platform runner still mixes Gateway credential sources and its owner controls the fix. |
| Tenants authorization and handler behavior, Parties handler behavior and producer checks, EventStore Query detail, AI.Tools local hooks | The owning repositories control these changes and qualifying releases. |
| Linux ARM output qualification and generated migration release notes | Hexalith.CiCd owns runner selection and release-note generation. |
| Inherited profile identity and uncertain Command tracking | The profile precedence choice is pending. For uncertain submissions, tracking still needs a public error contract and a reliable Gateway identifier for keyed Commands. |
| Story 5.4 F7, C05 and raw-string bounds | F7 is a historical acceptance. C05 needs qualified stale projection, erasure and restriction fixtures. Raw-string differences need a Parties inventory disposition. |
| Parties retirement and restrictions, owner README and package labels, Folders gate, Parties and Tenants keyed vectors | These depend on owning module releases, resealing, qualification or exact vector re-approval. |
| Folders K12 and builder work, Projects paging, census classifications, exact inventory wording, ChatBot/Memories successors and Story 5.11 evidence | These depend on the architecture decisions, owner fixtures or approved successors named at their entries. |

## Deferred from: full product verification of the six-item batch (2026-11-25)

- source_spec: `_bmad-output/implementation-artifacts/spec-refuse-short-credentials-in-structured-evidence.md`
  summary: Investigate the intermittent detached-child cleanup assertion in the Linux topology tooling suite.
  evidence: On `b77d79973c5c206a9fb0167015361bf3cb3ba7ec`, `python scripts/product_ci.py linux` reached the 276-case topology suite and failed only `CiHooksTests.test_cancellation_waits_for_real_vector_runner_detached_child_cleanup` in `tools/live-topology/test_ci.py:2928`. The fixture's process-existence check did not raise `ProcessLookupError` after cancellation. The standalone topology suite passed, and the focused test passed under the same product process supervisor. A failing run needs process state and parent identity to distinguish a live descendant from delayed reaping. Preserve the cleanup assertion.
  status: done 2026-11-30
  resolution: The old fixture could exit during repeated cancellation while its sleeping child still existed. The regression drives the real vector runner, proves that repeat TERM arrives during cleanup, and requires child absence and the final cancellation receipt. It passed under GNU and uutils timeout. Implementation `e00dad329742d03003c6a15fc00a9075e4d90422`.

## Deferred from: code review of spec-5-11-reconcile-product-claims-and-the-migration-plan.md (2026-11-25)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reconcile-product-claims-and-the-migration-plan-plan.md`
  summary: Correct the nine ledger statuses dated 2026-12-21, a date after their recording.
  owner: McpCli maintainer.
  evidence: `deferred-work.md:259`, `:406`, `:492`, `:646`, `:863`, `:926`, `:971`, `:1094` and `:1355` carry "2026-12-21", as do the headings at `:1689` and `:1708`. The 25 November Story 5.11 code review found them, and Story 5.11 audited entries `bcf011d9603aebe0` and `a03161fe049a33d2` are among them.
  status: done 2026-11-30
  resolution: Corrected all nine status dates and the two section dates to 2026-11-25. The Git history that introduced each line confirms the recording date. Implementation `6a9b545b4512977276b5c8977e1a03df4659a993`.

## Deferred from: code review of spec-reconcile-deferred-query-contract.md (2026-11-27)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-invalid-default-query-ids-at-catalog-admission-plan.md`
  summary: Correct AD-19's obsolete description of Query default admission.
  evidence: `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:232` says catalog admission checks only Gateway syntax. `src/Hexalith.McpCli.Core/Catalog/CatalogBuilder.cs:195` checks both Gateway syntax and the Module's Identifier Kind.
  status: done 2026-11-30
  resolution: AD-19 documents the shared syntax and Identifier Kind checks at Catalog admission, plus discovery and execution behavior for a valid default. All 64 focused Catalog tests passed. Implementation `bbbcd0761d2cfb1840ee1a563b855b0ad8c767ac`.

## Deferred from: code review of spec-5-25-fail-fast-and-reorder-product-ci-gates.md (2026-11-27)

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md`
  summary: Verify whether Aspire `*-dapr` / `*-dapr-cli` sidecar resources can safely be added to `IsolatedTopologyLifecycle` terminal-failure watching without false triggers.
  evidence: Medium (unverified / `maybe-false`). `tests/Hexalith.McpCli.Integration.Tests/IsolatedTopologyLifecycle.cs:64-68` watches only the declared `AspireResource.Name` project resources (`eventstore`, `tenants`, `parties`, `projects`, `projects-workers`). `tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs:72-81` already bounds sidecar discovery and `/v1.0/healthz` checks to 10s + 30s. Settling this requires observing live Aspire 17.0.0 + CommunityToolkit Dapr preview `ResourceNotificationService` state transitions for `IDaprSidecarResource` and `*-dapr-cli` during a real isolated live run to confirm sidecar resources never emit benign `Finished`/`Exited` transitions.
  status: done 2026-11-30
  resolution: The qualified boundary on Aspire 17.0.0 and Dapr 1.19.2 passed with zero skips and owned cleanup. All five CLI resources reported Starting, Waiting and Running without a recorded terminal state through normal teardown. The hidden models emitted no text-state transitions. The live-topology README documents the scope of this observation and the evidence needed for a separate startup-failure feature. Documentation `7cdafd9abe222cca46892d7a4be9b6ee7a02e22b` records the verification.

## Deferred from: code review of spec-5-25-fail-fast-and-reorder-product-ci-gates.md (2026-11-30)

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md`
  summary: Match each passing live case to a distinct runtime directory.
  evidence: `tools/live-topology/ci.py:1304` counts unique raw vector receipt strings before resolving paths. `tools/live-topology/ci.py:1269` checks smoke reuse only against independent receipts. `tools/live-topology/ci.py:1356` compares the final directory count without matching the directory set to the verified receipts.
  status: done 2026-11-30
  resolution: Passing live cases require distinct owned runtime directories. Final acceptance requires the actual set of regular runtime directories to equal the verified set. Standalone and split lane tests cover valid completion and rejected directory substitutions. Implementation `44236d475d17cc715370c56106cd56e3bec093f3`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md`
  summary: Revalidate prepared fixture provenance after the last live test.
  evidence: `tools/live-topology/ci.py:1258` checks prepared provenance before launching smoke. `tools/live-topology/ci.py:1356` checks only the runtime count afterward, so a fixture change during smoke can survive into final acceptance.
  status: done 2026-11-30
  resolution: Both live entry points revalidate prepared fixture provenance after smoke. The regression changes the prepared audit proof during a passing smoke and requires a failed acceptance report. Implementation `5ce5518d823540d43cb7401d1eb353d3c132c8f1`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md`
  summary: Record a source advisory diagnostic and refuse cache index drift.
  evidence: `tools/live-topology/ci.py:508` raises before writing a diagnostic if the required index is missing or ambiguous. At the optional post-build check it returns without matching the cache to the sealed advisory snapshot.
  status: done 2026-11-30
  resolution: Preparation records missing and ambiguous advisory indexes. After each owner’s build group it compares the cache with the original verified snapshot and writes a separate failure diagnostic for drift. The one-time fresh-restore rotation still passes. Implementation `6c541644ad0bcf86e38bc2f80aa9aec307971b20`.

- source_spec: `_bmad-output/initiative-mcpcli/archive-v6/spec-5-25-fail-fast-and-reorder-product-ci-gates.md`
  summary: Bind the live runner's NuGet caches to the successful restore attempt.
  evidence: `tools/live-topology/ci.py:1221` takes the cache fields from preparation and validates directory containment. In a disposable advisory rotation fixture, replacing both paths with the superseded attempt's directories still allowed boundary to pass with the older HTTP cache.
  status: done 2026-11-30
  resolution: The live runner derives both cache paths from the verified source restore attempt. The rotation regression checks that the runner accepts both winning caches and refuses each superseded path independently. Implementation `a2e7c4fd0dfb6518a2004036ee9f02ca7fba2116`.

## Deferred from: code review of spec-5-13-restore-the-native-dependency-audit-and-live-ci.md (2026-11-27)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-restore-the-native-dependency-audit-and-live-ci-plan.md`
  summary: Harden Story 5.25 split-lane `ci.py` boundary and `live-lane.json` guards (symlinked `ci-live.json` refusal in `run_remaining`, pre-existing receipt check ordering in `run_boundary`, `outside.json` symlink ordering in `verify_boundary_receipt`, and strict `int` checks for `passed`/`failed`/`exitCode`).
  evidence: Surfaced during Story 5.13 code review (BH11, ECH11, ECH13) from concurrent Story 5.25 hunks in `e3a5080a` (`tools/live-topology/ci.py:1299-1307`, `:1361-1455`, `:1456-1475`, `:1541-1551`); not caused by Story 5.13.
  status: done 2026-11-30
  resolution: Duplicate boundary invocations preserve the existing report and receipt. Boundary verification checks the namespace proof file before reading ownership evidence. The accepted lane requires integer counts and exit codes, and the split phases retain their report-link refusal. Implementation `39ef864446fb41b532928da59ef10603f4a7a757`.


## Deferred from: code review of spec-5-15-bind-paired-release-acceptance-to-the-published-candidates.md (2026-11-28)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Restore bounded CI execution of `tools/live-topology` Python unit tests omitted from `linux_conformance`.
  evidence: Surfaced during Story 5.15 code review (BH-13, VG-2, EC-19) from independent commit `8b81ee03` (`scripts/product_ci.py:183-187`, `scripts/tests/test_product_ci.py:225-232,465-474`); no workflow or script in CI invokes `tools/live-topology/test_*.py`. Not caused by Story 5.15; tracked under Story 5.26 (`_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml:107,119`).
  status: obsolete 2026-11-30. Approved Story 5.26 keeps live-topology tooling self-tests in local verification and outside product CI.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Propose the upstream Hexalith.CiCd follow-ups for the central release route. The final `ContinuousIntegrationBuild=true` archives get no post-`build` Windows/macOS run, and no workflow gate requires a passing `verified.json` before `hexalith-release` approval.
  evidence: Story 5.15 pass-2 code review (`blind-hunter`). `README.md:139` records the 3-OS hook as "an upstream `Hexalith.CiCd` follow-up", and the README step 3 approval gate (`README.md:101`) is procedural only. The ledger had no entry for either. McpCli cannot edit `.github/workflows/**`.
  status: done 2026-12-03 (proposal prepared)
  resolution: The [CiCd proposal](../../docs/release/central-release-gates-proposal.md) specifies three-OS verification of the original final archives and a fail-closed verified-receipt and human-acceptance dependency before `hexalith-release`. No workflow, publication setting, or reviewer rule changed. Delivery remains with Hexalith.CiCd.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Confirm who bumps the Builds catalog `HexalithMcpCliVersion`/Abstractions pin after a central McpCli release. Restore the post-release README step if no central automation does it.
  evidence: Story 5.15 pass-2 code review (`edge-case-hunter`, maybe-false, medium if true). The Story 5.15 diff removed "Update the verified published version in `HexalithMcpCliVersion` and the Abstractions entry in the owning Hexalith.Builds catalog…" from `README.md`. `README.md:151` still says consumers take the version from that catalog (`references/Hexalith.Builds/Props/Directory.Packages.props`), and no Builds release script updates it. To settle, check the Hexalith.CiCd nightly process for an automated catalog bump.
  status: done 2026-11-30
  resolution: The release procedure identifies the Builds package-family proposal, the maintainer merge that preserves its audited revision, and subsequent delivery of the released Builds tag by CiCd. Implementation `91afb0e6eca101dd2f539391d1bbde88754b8901`, clarified in `70bc545642970c069db1d7bd8b3daa0771491c60`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Check the Windows profile transaction commit boundary in Story 5.16.
  evidence: `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:47` restricts the destination ACL before replacement and repeats the fallible ACL operation after replacement. If that second operation fails, the caller sees a failed update after the token has changed. Add a Windows regression when correcting the owning story.
  status: done 2026-11-30
  resolution: Windows replacement completes ACL restriction before committing the new token. Native Windows tests verify that rotation secures a deliberately permissive target and preserves the other profile settings. Implementation `cdb045283b320491fffe4c51d89565247b9146db`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Include the real-terminal no-echo regression in normal Linux CLI verification for Story 5.16.
  evidence: `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py:27` asserts that the credential is absent from a PTY transcript. Routine suite discovery exercises injected key input and redirected stdin, which cannot catch an echo regression in `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:83`.
  status: resolved before this batch
  resolution: The Linux CLI test project invokes the real-terminal no-echo check. Existing implementation `e7373c29db05937b0d703a9b75b8a5b94b071181`.


- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Check release-source verification with local Git replacement refs.
  evidence: In a disposable checkout, a replacement ref let `scripts/verify-central-release.py:752` accept a clean checkout whose content differed from the original HEAD object. The Git tree lookup at `scripts/verify-central-release.py:318` also inherits replacement refs. These local refs predate the Pass 4 guard changes.
  status: done 2026-11-30
  resolution: Release verification reads the original Git objects for source status, the committed README and approved timing evidence. Each original-object check has a regression. Implementation `f67b59decbd8e3db1397cfca230b382c7596d580`. Verification follow-up `ced072dfb8f7844467834723328e8c54012e1625`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Match the release build flags when the standalone archive validator queries effective MSBuild properties.
  evidence: `scripts/validate-release-packages.py:246` omits the release build's `-noAutoResponse`, `ContinuousIntegrationBuild=true` and `UseHexalithProjectReferences=false` settings. This predates Pass 4. No current project identity is conditioned on those flags, and the candidate checker separately uses the release settings.
  status: done 2026-11-30
  resolution: The standalone paired archive validator evaluates both projects with the release build flags. A focused regression and direct MSBuild evaluation passed. Implementation `e4485d4ef76b09c9c4f607a22115a440a03b4a2a`.


- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Diagnose trailing MSBuild output in the manifest fixture's JSON query.
  evidence: `tests/Hexalith.McpCli.Manifest.Tests/ManifestBuildTests.cs:60` received extra text after valid JSON on one run during Story 5.15 verification. The fixture helper joins stdout and stderr at `tests/Hexalith.McpCli.Manifest.Tests/ManifestBuildTests.cs:329`. A fresh, serialized rerun passed all 435 tests.
  status: done 2026-11-30
  resolution: Full verification reproduced the stream-mixing failure for both MSBuild property and JSON queries. The fixture parses stdout and retains both channels for failure messages. A deterministic stderr diagnostic exercises the JSON query. Separate verification fix `6bc2a864b8354d4538871593538faddf332a392f`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Assert that cancelled profile replacement preserves the original Windows ACL.
  evidence: Story 5.15 review found a Story 5.16 regression gap. `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:88` verifies target bytes and Unix mode after cancellation. On Windows the test would miss moving the ACL restriction before the cancellation check in `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:34`.
  status: resolved before this batch
  resolution: The cancellation regression compares the original Windows ACL after seeding an explicit permissive rule. Existing implementation `e7373c29db05937b0d703a9b75b8a5b94b071181`; exercised on native Windows in this batch.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Exercise private profile entry and rotation with the installed release tool.
  evidence: Story 5.15 review (BH9-10). The configuration smoke in `scripts/smoke-paired-tool.py` exercises profile creation with the legacy argument. An installed-tool regression in Story 5.16's private input or rotation could pass that smoke.
  status: done 2026-11-30
  resolution: The staged installed-tool smoke adds and rotates a token through redirected stdin. It checks exact output and persisted state and verifies that command captures omit the synthetic tokens. Implementation `5211a853c9688d535301fb83b9c331ba3f4edd02`. Verification follow-up `5a4f9828e757908d3d726255539cd444132a7a20`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Ignore modified navigation and function keys without poisoning hidden token prompt input in Story 5.16.
  evidence: Story 5.15 review (BH11-8). `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:120` ignores `KeyChar == '\0'` only when `key.Key != 0 && key.Modifiers == 0`, so modified navigation/function keys (such as Shift+Arrow or Ctrl+Arrow) fall through to `Append(value, '\0')` and fail validation on Enter. Ignore non-character navigation/function keys regardless of modifiers while continuing to reject control-NUL chords (such as Ctrl+@ / Ctrl+2 / Ctrl+Space).
  status: resolved before this batch
  resolution: Modified non-character navigation and function keys are ignored, with NUL chord refusals still tested. Existing implementation `e7373c29db05937b0d703a9b75b8a5b94b071181`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Loop `os.read` until `len(PROMPT)` bytes or EOF when reading the hidden token prompt in `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py`.
  evidence: Story 5.15 review Pass 13 (BH13-15). `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py:36` performs a single `os.read(process.stderr.fileno(), len(PROMPT))` and immediately asserts `prefix == PROMPT`, which can flake on short pipe reads when Story 5.16 wires the PTY test into automated discovery.
  status: resolved before this batch
  resolution: The PTY test reads the full prompt across pipe chunks with a deadline and handles early EOF. Existing implementation `749dae1e59612d0c9e08d85399189cbc2e5a50fe`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Renew proprietary-surface census amendments for the delivered `references/Hexalith.Builds` pin `388e2f73887dbac852fac21cd7f917ef38726eab`.
  evidence: Story 5.15 review Pass 15 (BH15-1, VG15-O1). Independent `Hexalith.CiCd` commit `f6e05606` advanced `references/Hexalith.Builds` from `bb38c3e42f48f37de76c77983e4de83d99f619b7` to `388e2f73887dbac852fac21cd7f917ef38726eab`, leaving `tools/proprietary-surfaces/v1/amendments/1.0.15.json:29-84` (`Tools/package-version-audit.json` `2ab7ed08...` vs actual `5a315926...`) and `tools/proprietary-surfaces/v1/amendments/1.0.16.json` (`Props/Directory.Packages.props` `93e52174...` vs actual `9e3c3660...`) stale so `linux-census` fails until a follow-up amendment rebinds them. Not caused by Story 5.15.
  status: resolved before this batch
  resolution: The original Builds binding was renewed in `96e01c82f1030c36c59511a02db5a3b6ac339f92`. The delivered v6.11.3 pin has its own exact-file census renewal in `f2bea1f8efa51de8f20ded272e9bcf1b0bdb8882`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Update the `README.md` `--read-only` precedence list to include the early refusals added in Stories 5.16 and 5.18 for `config profile add` and `config profile rotate-token`.
  evidence: Story 5.15 review Pass 15 (BH15-14). `src/Hexalith.McpCli/Cli/CliRunner.cs:588-630` returns early before `RunManagementAsync` / `EVENTSTORE_READ_ONLY` validation on `config profile add` non-ASCII `--tenant` and invalid `--token-input`, and on `config profile rotate-token` (`--url`, operator flags, missing `name`, missing `--token-input`/`--token` conflict, invalid `--token-input`), while `README.md:603` lists only `config profile add`'s refusal of `--tenant`, `--actor`, or `--allow-tenant-override`. Not caused by Story 5.15.
  status: resolved before this batch
  resolution: The README records the early profile add operator-flag and mode checks, and the rotate-token flag, name, source and mode checks. Existing implementation `e7373c29db05937b0d703a9b75b8a5b94b071181` and follow-up `749dae1e59612d0c9e08d85399189cbc2e5a50fe`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-bind-paired-release-acceptance-to-the-published-candidates-plan.md`
  summary: Add a required reviewer to the `hexalith-release` environment so central publication waits for the human acceptance that `README.md` and `docs/release/operator-setup-checklist.md` require.
  evidence: Story 5.15 review Pass 16 (2026-11-29, decision option 3). `gh api repos/Hexalith/Hexalith.McpCli/environments` shows `hexalith-release` with only a branch policy and no reviewers, while `production` requires `jpiquot`. The `publish` job in `.github/workflows/release.yml:27-31` uses that environment and needs only `release`. Release run 46182267674 has an empty approvals list, and its `publish` job started at 22:46:39Z, five seconds after the release job ended. Runs 46152779622, 46163026732 and 46182267674 published stable `Hexalith.McpCli` 4.0.0, 4.0.1 and 4.0.2 on 2026-11-28 without central acceptance or the AD-17 joint decision. This sharpens the existing `verified.json` gate entry under this heading, which assumed the approval step exists. McpCli cannot change the environment or the CiCd-owned workflow.
  status: open. Owner: Hexalith.CiCd and repository owners.

## Deferred from: code review of spec-5-18-reject-non-ascii-public-tenant-input-before-normalization.md (2026-11-28)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reject-non-ascii-public-tenant-input-before-normalization-plan.md`
  summary: The agent-instruction tenant policy omits the ASCII check that Story 5.18 places before lowercasing.
  owner: McpCli maintainer.
  evidence: Medium; from code review pass 2 (2026-11-28). The `AGENTS.md:85` Policy bullet is byte-identical in `CLAUDE.md` and `.github/copilot-instructions.md`. For variable-scope operations it says only to "lowercase session and MCP per-call input invariantly without trimming before selection and override comparison". `OperationExecutor.ResolveTenant` (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:346`) and `ProfileStore.ValidateTenant` now reject non-ASCII input first, matching Hexalith.EventStore `main` at `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`. An agent following the bullet could restore lowercase-first handling and the Kelvin alias. To fix, add the ASCII-first rule to `AGENTS.md`, copy the file to the other two entry points, and run `scripts/check-agent-instructions-sync.sh`. The parent searched the ledger before appending and found no equivalent entry.
  status: done 2026-11-30
  resolution: The synchronized instruction files record ASCII validation before lowercasing public tenant inputs and profile tenant writes. The sync check and focused tenant tests passed. Implementation `7eed4b6f3e729a07c673c9d1b1a68f10012186f4`.

## Deferred from: code review of spec-5-16-protect-profile-credential-entry-and-transport.md (2026-11-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-protect-profile-credential-entry-and-transport-plan.md`
  summary: Align the PRD and addendum transport wording with the shipped loopback-IP rule.
  evidence: Low; from code review (`acceptance-auditor`). `_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:335` and `:420`, and `addendum.md:329`, require HTTPS only for a "non-loopback" Gateway. `SettingsResolver.RequiresHttps` (`src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:163`) also refuses loopback hostnames such as `http://localhost`, which the 2026-11-28 review chose deliberately and `architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:186` records as "a loopback IP address". A later audit against the PRD text could read the stricter rule as a regression. To fix, say "a loopback IP address" in all three places. The ledger had no equivalent entry.
  status: done 2026-11-30
  resolution: The PRD and addendum describe the loopback-IP exception for credentialed HTTP. The existing CLI and MCP transport tests verify numeric loopback acceptance and localhost rejection. Implementation `e8cee85da8cf42fabc1ac253805ccfdbeba530f3`.

## Deferred from: code review of spec-5-26-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci.md (2026-11-29)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Detect an unavailable stderr handle before waiting for private profile token input.
  evidence: A disposable PTY probe with descriptor 2 closed reached `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:83`, waited silently, and saved a supplied synthetic token. This is Story 5.16's credential input path.
  status: done 2026-11-30
  resolution: Both profile prompt commands refuse unavailable standard error before reading keys and preserve profile state. Linux PTY tests exercise the redirected destinations and full failure output. Implementation `e505884487862588af6407de0e655cfad19f2928`. Verification follow-up `86ae787388fff99b987ef3e18b6a9b51e886074b`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Automate the credential prompt case where console restoration fails after caller cancellation.
  evidence: `src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:102` preserves cancellation on terminal I/O failure. Story 5.16 records manual combined fault injection, while its automated tests exercise cancellation and terminal failure separately.
  status: done 2026-11-30
  resolution: The production prompt path has a deterministic combined-fault regression. When console restoration fails after caller cancellation, it preserves the original cancellation token and writes the stderr newline. Implementation `84f8ce56ec7e62b5f7eae465bbcea1cdfdee634b`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Evaluate an independent dependency check for enrolled packages without rebuilding a host per package.
  evidence: `tools/conformance-vectors/v1/check_enrolled.py:217` runs each package's checks in the combined host graph. A library present only through a sibling package may satisfy an undeclared reference in that graph. `tools/conformance-vectors/v1/verify_artifact.py:351` retains isolated candidate verification.
  status: done 2026-11-30
  resolution: Enrollment checks static managed references against each Contracts package’s resolved dependency closure in the built host. It rejects sibling-only providers and records malformed dependency metadata as a failed verification. The current cohort and the active-runtime regression passed. Standalone candidate verification still uses its independent restore and build. Implementation `b10fb9eee35abaac2f35c21fee2d9b6902772e20`. Verification follow-up `08dc255d1a3a64c24f70fdc26aedf80d5b8bc387`.
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Correct the synchronized agent instructions for the sample loopback's private build tree.
  evidence: `AGENTS.md:109` and `AGENTS.md:125` still require a restore or rebuild after the sample. `tools/conformance-vectors/v1/run-sample-loopback.sh:18` prepares a private source copy and redirects restore and build outputs. Apply the guidance correction to the three synchronized entry points in an agent-context refresh.
  status: done 2026-11-30
  resolution: The synchronized agent instructions describe the loopback’s private source, output and restore tree. The complete sample run passed and the SHA-256 manifests for 100 production host build and restore files matched before and after. Implementation `7492faf3a2cf7a5427bb2984084cfe27fdf71e5c`.

## Deferred from: code review of spec-5-26-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci.md (2026-12-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Confirm the integrated Linux runtime target on the final revision.
  evidence: Medium, unverified. The spec at `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md:68` targets about 4–6 minutes. The exact integrated command took 13m 18s at an earlier revision. The later 5m 25s result sums individually invoked phases. Time `scripts/product_ci.py` via the named entry point on the final revision with a clean Release build, a warm package cache and before/after fingerprints.
  status: done 2026-12-06
  resolution: The unchanged `python3 scripts/product_ci.py linux-conformance` gate passed in 182.19 seconds on `7b2346496db02cb196c9dbd743a59a81f3eb9399`, faster than the target. All 2,790 build-output and 4,409 private warm NuGet package-cache fingerprints matched. [Timing evidence](../implementation-artifacts/spec-deferred-integrated-linux-timing.md#integrated-verification-on-2026-12-06).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Bind standalone replay reads to the retained vector digests.
  evidence: Medium, pre-existing. The standalone child launched by `tools/conformance-vectors/v1/verify_artifact.py:510` does not receive the digests captured at snapshot time, and `tools/conformance-vectors/v1/run_loopback.py:1080` parses the paths directly when no expected digests are supplied. Standalone replay already reopened vectors in the baseline.
  status: done 2026-12-03
  resolution: Standalone host validation and replay share the captured vector digests. The replay child reads digest-checked snapshots and the verifier rechecks the retained vectors before sealing. [Verification](../implementation-artifacts/spec-deferred-standalone-replay-vector-digests.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Recheck the standalone supporting-package closure after the build.
  evidence: Medium, pre-existing. `tools/conformance-vectors/v1/verify_artifact.py:498` records the restored closure before building. Replay rechecks the exact flagged artifact at `tools/conformance-vectors/v1/run_loopback.py:936`, not every supporting archive listed in the receipt. The baseline also recorded the closure before build.
  status: done 2026-12-03
  resolution: Standalone verification rereads the post-build assets and package archives, and refuses a changed closure before host checks or replay without sealing success. [Verification](../implementation-artifacts/spec-deferred-closure.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md`
  summary: Profile and reduce the default local topology self-test runtime after isolating real MSBuild checks.
  evidence: The plan's 2026-12-06 follow-up records 29m 04.88s for all 415 default tests with no skips, separate from the eight opt-in MSBuild cases. `tools/live-topology/README.md:66` documents the exact local command. Preserve the existing coverage and keep this tooling suite outside product CI when optimizing the remaining cost.
  status: done 2026-12-13
  resolution: Cached the base fixture template and dispatched unmodified CI fixture stubs in-process in `tools/live-topology/test_ci.py` (preserving real `bash`/subprocess coverage for dedicated shell, `PATH`, venv, and `SIGTERM` tests, caching `ctypes.util.find_library`, and scaling teardown waits proportionally), cached validators/runtimes/enrolled-package evaluation and batched/parallelized Core validation and discovery in `tools/live-topology/live_plans.py` and its tests (`test_live_plans.py`, `test_live_runner.py`, `test_lane.py`, `test_native_sources.py`), cached known-credential redaction regexes with literal fast paths in `scripts/evidence_redaction.py`, and parallelized independent MSBuild evaluations in `tools/live-topology/msbuild_evaluation_tests.py`. Default discovery (`python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`) dropped from 29m 04.88s to 104.11s (1m 44.29s real; 431 tests, 0 skips); the opt-in MSBuild suite passed 8/8 (0 skips, 20.13s); `scripts/tests` passed 208 tests (8 Windows-only skips on Linux, 47.34s) confirming Linux conformance exclusion; `run-vectors.py --preflight-only` exited 0; and negative guard-removal checks on `ci.py` and `live_plans.py` failed loudly before clean reversion.

## Epic 5 deferred-work batch (2026-11-30)

Seven verified items carry their implementation commits at their original entries. 72 entries remain open, including the partial Linux ARM qualification.

| Skipped finding | Disposition |
| --- | --- |
| First-time operator timing (`a580be06338d534c`) | The approved timing requires an independent first-time operator. |
| Platform reference authentication and EventStore Query diagnostics (`2fa7fa51d2273681`, `fb595c8ae94063d4`) | The respective repositories own the runner and Gateway behavior. |
| Inherited profile identity (`a5f0cd73855dc353`) | Changing inherited fields requires a product decision on profile precedence. |
| Parties retirement evidence and inventory bounds (`9f5c0d0912fee790`, `513ba6108e2ace9a`, `1906af9459e57f87`) | These require qualifying owner fixtures or approved inventory dispositions. |
| ChatBot, Memories, and Story 5.11 audit changes (`eb4717e6d29e6512`, `3fa9303e9e190e8a`, `ebebfe0124ac55cc`, `016cb26c7176c637`, `99961a60e159bdb3`) | The recorded successor or exact-byte owner approval is required. |
| Stale Builds census bindings (`0611785fffef7729`) | Existing amendments cover the original and currently delivered pins. |
| Reinstate live-tooling unit discovery in product CI (`77994111d431d829`) | The approved Story 5.26 scope keeps topology tooling self-tests outside product CI. The suite still runs during local verification. |
| Central release platform gates and required reviewers (`4a5b764ee95d97be`, `6a9480cf4f4ddfcb`) | The CI/CD and repository owners control these release gates and environment rules. |

## Epic 5 credential and release verification follow-up (2026-11-30)

Seven verified implementations carry separate commits at their original entries.
Five existing fixes were confirmed and excluded from the implementation count.
Sixty-one entries remain open, including partial Linux ARM qualification and the Windows recovery item below.

| Skipped item | Disposition |
| --- | --- |
| First-time operator timing (`a580be06338d534c`) | Requires a first-time operator to time the approved procedure. |
| Platform reference authentication (`2fa7fa51d2273681`) | The Platform maintainer owns the runner change. |
| Profile identity inheritance (`a5f0cd73855dc353`) | Requires a product decision on profile precedence. |
| Linux terminal discovery (`b8eef44c88b272b6`), cancelled Windows replacement ACL (`185f2b4b890db6cc`), modified navigation (`1a84d7814dd92649`), prompt reads (`e3808576cc22785e`), and read-only precedence (`d0b059b1c0e68b3f`) | Verified existing fixes. The original entries identify the evidence. |

## Deferred from: review of spec-5-16-protect-profile-credential-entry-and-transport.md (2026-11-30)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-protect-profile-credential-entry-and-transport-plan.md`
  summary: Verify Windows profile recovery when the native replacement fails after removing the destination.
  evidence: `src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:52` calls `File.Replace` without a backup and its cleanup at `:65` deletes the staged file. Win32 documents error 1176 as a replacement failure that can remove the destination while leaving the staged file at its original name when no backup is supplied. Confirm reachability and a recovery strategy under native fault injection that preserves the private ACL and committed profile. [ReplaceFileW return values](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew#return-value)
  status: done 2026-11-30
  resolution: Native Windows fault injection reproduced a missing destination with the previous replacement. The single-rename implementation preserves the original bytes and exact ACL on refusal and allows a successful retry. Native per-file EFS rotation and encrypted-stage creation failure passed, along with the focused Linux and Windows profile suites. Implementation `6161472ea33ae25192cbfda95e04d4fb332ec969`.

## Epic 5 deferred-work follow-up (2026-11-30)

Six verified items have separate implementation commits at their original
entries. The group ran out of items that could be completed and verified in
McpCli. The ledger has 55 open entries, including partial qualifications and
the Windows recovery finding.

| Skipped finding | Reason |
| --- | --- |
| First-time operator timing (`a580be06338d534c`) | The approved measurement needs an independent first-time operator. |
| Platform reference authentication (`2fa7fa51d2273681`), EventStore Query diagnostics (`fb595c8ae94063d4`), and outstanding Tenants and Parties handler or producer checks | The owning repositories control these changes and their qualifying releases. |
| Inherited profile identity (`a5f0cd73855dc353`) and uncertain Command tracking (`8665a4c5fcda4890`) | The public profile precedence or Gateway command-outcome contract needs a product decision. |
| Parties C05, raw-string bounds, restrictions and retirement | These require qualifying owner fixtures, inventory approval and delivered owner changes. |
| Legacy owner labels, Folders gates and K12 successor, Projects paging, and PE03/PE05 and technical-tools inventory wording | The recorded owner releases, approved successors or product decisions are prerequisites. |
| ChatBot and Memories inventory corrections and the Story 5.11 audit refresh | The existing approvals bind exact bytes. Changes need the approved successors named at the original entries. |
| Release platform gates, environment reviewers, and generated release notes | Hexalith.CiCd and the repository owners control these workflows and repository settings. |
| Restore topology tool self-tests to product CI (`77994111d431d829`) | The approved Story 5.26 scope excludes CI tooling self-tests from product CI. The topology suite ran during local verification. |
| Credential, transport and release-source fixes already delivered by the previous batch | Existing implementations and closures are recorded above. |
| Windows profile recovery (`5a2c7e642ed261e2`) | Native probes preserved the old bytes and ACL in the failure cases observed. Verification of the documented destination-removal failure remains blocked. |

## Epic 5 Windows profile recovery follow-up (2026-11-30)

Story 5.16 supplied one verified implementation. The other Epic 5 entries
required the dependencies below or had been superseded. The ledger has
53 open entries across all epics.

| Skipped finding | Disposition |
| --- | --- |
| First-time operator timing (`a580be06338d534c`) | This higher-priority candidate needs an independent first-time operator. |
| Platform reference authentication (`2fa7fa51d2273681`) | The pinned runner still mixes credential sources. The Platform maintainer owns the correction. |
| Gateway Query diagnostics (`fb595c8ae94063d4`) | EventStore commit `a318c0d8ff045ed2721a7eec3749d0af60ba3d15` passed all 47 focused regressions. The 5.7.1 and 5.8.0 Gateway packages still forward module detail. Closure needs a released fix and qualification of the new native cohort. |
| Profile identity inheritance (`a5f0cd73855dc353`) | The product owner must decide how profile identity fields apply to a connection supplied by flags or environment variables. |
| Parties C05 (`9f5c0d0912fee790`), raw-string bounds, restricted exposure and retirement | C05 needs a qualified projection hold and erased/restricted lifecycle fixture with real legacy pre-read or exact-byte owner approval. The other items need the approved owner dispositions and releases named at their entries. |
| Legacy labels, Folders source gates, census scope and Projects paging | The owning repositories or inventory owners control the required releases, qualification and scope changes. |
| Folders K12, its builder guards (`db1d1d8500dc80a8`), ChatBot and Memories, and the Story 5.11 audit | The recorded successors, source re-pins and exact-byte approvals are prerequisites. The Folders guards are future-pin checks. Both approved historical Git objects resolve. |
| Release proposal and platform gates (`4a5b764ee95d97be`), environment reviewers, and generated migration notes | These require action by Hexalith.CiCd or the release environment owners. |
| Topology tooling self-tests in product CI (`77994111d431d829`) | Obsolete under approved Story 5.26. The self-tests still run locally. |

## Deferred from: code review of spec-5-19-enforce-the-profile-size-limit-before-replacement.md (2026-11-30)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-enforce-the-profile-size-limit-before-replacement-plan.md`
  summary: Restore active Epic 5 constraints and cross-story dependencies dropped by the `archive-v6/epic-5-context.md` rewrite.
  evidence: Medium; fix edits an agent-context file. Commit `c2d214ff` rewrote `_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md:4-60` and dropped concrete specifications needed by remaining backlog stories, including safe Linux descendant reaping or refusal (Story 5.20), the 262,144-byte inline/stream limit, `allowTenantOverride`/`system`/Admin `profiles.json` rules, EventStore `TenantCanonicalizer` `cf79e5cc`, live/loopback plan counts (8 live / 26 loopback), and the story-numbered Cross-Story Dependencies map (`5.1`–`5.28`).
  status: done 2026-12-03
  resolution: Restored the active constraints and numbered prerequisite map. Verified the current cohort has 25 approved loopback vectors, eight hash-bound live plans and 26 catalog operations across eight shapes. [Verification](../implementation-artifacts/spec-deferred-epic5.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-enforce-the-profile-size-limit-before-replacement-plan.md`
  summary: Add a reader-side 1,048,577-byte boundary test and include `MaximumFileBytes` in the reader size-limit diagnostic.
  evidence: Low; pre-existing gap not caused by Story 5.19. `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:94-97` checks `information.Length > MaximumFileBytes` and throws `"The mcpcli profile file exceeds the size limit."` without stating `1,048,576 bytes`, and no test in `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs` exercises `ProfileStore.Read()` rejecting a 1,048,577-byte file.
  status: done 2026-12-03
  resolution: The profile reader reports the invariant 1,048,576-byte limit. Core and built CLI checks accepted the exact limit, rejected one more byte, and preserved the profile on disk. [Verification](../implementation-artifacts/spec-deferred-profile-read-size.md#implementation-notes).

## Deferred from: code review of spec-5-20-detect-unsupported-linux-process-supervision.md (2026-12-01)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-detect-unsupported-linux-process-supervision-plan.md`
  summary: Verify descendant identity across a successful child-list scan.
  evidence: Medium, pre-existing. `scripts/product_process.py:263` reads the descendant identity before `scripts/product_process.py:272` queues its children. The successful list read at `scripts/product_process.py:208` can observe a replacement process after PID reuse, causing cleanup to walk its children. The baseline uses the same identity-then-list order.
  status: done 2026-12-03
  resolution: Descendant scans require and revalidate the captured identity before queuing child PIDs. An exit or replacement discards the list, and unreadable identity for a live process fails closed. All 20 process tests passed, including synthetic empty and multi-task cases. [Verification](../implementation-artifacts/spec-deferred-identity.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-detect-unsupported-linux-process-supervision-plan.md`
  summary: Verify cleanup completion beyond a single empty procfs scan.
  evidence: Medium, pre-existing. `scripts/product_process.py:280` completes cleanup after the first empty ownership scan, as in the baseline. The Linux procfs documentation explains that a concurrent exit can cause the child-list read to omit a still-running child. [Linux kernel procfs documentation](https://docs.kernel.org/6.14/filesystems/proc.html#proc-pid-task-tid-children-information-about-task-children)
  status: done 2026-12-03
  resolution: Linux cleanup retains verified descendants through transient scan omissions and confirms apparent completion with non-reaping kernel wait evidence. Pre-existing children are bound to their process identities. When a pre-existing child prevents confirmation that no children remain, an independent visible-PID census corroborates repeated probes and recovers omitted direct children before the hard deadline without consuming foreign wait status. All 27 focused process tests passed. [Verification](../implementation-artifacts/spec-deferred-cleanup.md#implementation-notes).

## Deferred from: build review of spec-5-23-protect-profile-files-from-cli-result-output.md (2026-12-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-protect-profile-files-from-cli-result-output-plan.md`
  summary: Verify missing-result reservation on a Linux filesystem that folds filename case.
  evidence: Medium if confirmed. `src/Hexalith.McpCli/Cli/CliOutput.cs:132-159` uses ordinal matching on Linux. An isolated case-folding Linux mount and a differently cased missing profile or transaction filename would establish whether filesystem lookup aliases the reserved name despite that comparison.
  status: done 2026-12-03
  resolution: A private case-folding WSL 9p mount confirmed ASCII filename aliases. Linux now reserves ordinal case variants of the profile, lock, and temporary leaves under the same store-directory identity before opening the result path. Focused native and 9p regressions passed. [Verification](../implementation-artifacts/spec-deferred-casefold.md#implementation-notes).

## Deferred from: code review of spec-5-23-protect-profile-files-from-cli-result-output.md (2026-12-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-protect-profile-files-from-cli-result-output-plan.md`
  summary: Recognize `/proc/<pid>/task/<tid>/fd/<n>` and `/proc/thread-self/fd/<n>` in Linux `IsProcFdPath`.
  evidence: Medium, pre-existing. `src/Hexalith.McpCli/Cli/CliOutput.cs:657-669` checks only `/proc/<pid>/fd/<n>` (`Path.GetDirectoryName(processDirectory) == "/proc"`), so `/proc/thread-self/fd/<n>` (which resolves to `/proc/<pid>/task/<tid>/fd/<n>`) is dereferenced via `readlink` rather than kept as an fd path, breaking pipes/unlinked fds and skipping fd identity lookup for unlinked external hard links.
  status: done 2026-12-03
  resolution: Linux per-thread descriptor paths retain the open target for output and retain the filesystem identity check. Both per-thread forms passed pipe, unlinked-file, and protected-inode regressions. [Verification](../implementation-artifacts/spec-deferred-procfd.md#implementation-notes).

## Deferred from: build review of spec-5-25-fail-fast-and-reorder-product-ci-gates-2.md (2026-12-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-fail-fast-and-reorder-product-ci-gates-plan.md`
  summary: Adopt `read_json_with_digest` (O_NOFOLLOW, O_NONBLOCK, S_ISREG, size cap, and RecursionError handling) in `scripts/product_packages.py:check_prepared`.
  evidence: Medium, pre-existing. `scripts/product_packages.py:108-119` (`check_prepared`) still performs a TOCTOU `is_file()`/`is_symlink()` pre-check followed by uncapped `receipt.read_text(encoding='utf-8')` and `json.loads(...)` without catching `RecursionError`, `UnicodeDecodeError`, or `ValueError`; untouched by Story 5.25.
  status: done 2026-12-03
  resolution: Product package preparation receipts use the shared bounded regular-file JSON reader. Both receipt schemas and the existing package and source binding are preserved. All 59 package and product CI tests passed. [Verification](../implementation-artifacts/spec-deferred-prepared-receipt-read.md#implementation-notes).

## Deferred from: code review of spec-5-25-fail-fast-and-reorder-product-ci-gates-2.md (2026-12-02)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-fail-fast-and-reorder-product-ci-gates-plan.md`
  summary: Use bounded regular-file operations for retained live-output redaction.
  evidence: Medium, pre-existing. `tools/live-topology/ci.py:1409` traverses retained logs and `tests.xml` using ordinary stream open and path writes. Even after bounded receipt validation rejects the leaf, cleanup can wait on a FIFO or rewrite a symlink target. The always-run diagnostics upload reads that generation.
  status: done 2026-12-03
  resolution: Live diagnostic channels use bounded, no-follow regular-file reads and atomic publication inside the generation. Unsafe generations are withheld, and a vanished generation cannot produce a passing final result. [Verification](../implementation-artifacts/spec-deferred-live-output-redaction.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-fail-fast-and-reorder-product-ci-gates-plan.md`
  summary: Preserve the original live failure when final report publication also fails.
  evidence: Medium, pre-existing. The final save at `tools/live-topology/ci.py:217` can override an active vector or fixture exception with an ordinary publication error when reporting an already-failed phase, as in the parent revision. This is distinct from losing a cancellation between diagnostic copy and redaction.
  status: done 2026-12-03
  resolution: All three live phase callers preserve the active exception if ordinary publication of the failed report also fails. The hook retains the publication error as a sanitized secondary note and preserves cancellation and success rollback behavior. [Verification](../implementation-artifacts/spec-deferred-live-report-failure.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-fail-fast-and-reorder-product-ci-gates-plan.md`
  summary: Classify missing or inaccessible vector XML in the guarded evidence read.
  evidence: Medium, pre-existing. `tools/live-topology/run-vectors.py:188` probes the path outside the parser's error handler. Python 3.12 propagates permission failures from both current predicates and the previous `is_file()` probe, producing a generic lane-interruption reason instead of a fixture-initialization reason.
  status: done 2026-12-03
  resolution: The bounded XML read now distinguishes missing and unreadable files inside fixture initialization, while preserving malformed evidence, normal execution, and timeout verdicts. All 37 lane tests passed. [Verification](../implementation-artifacts/spec-deferred-vector-xml-classification.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-fail-fast-and-reorder-product-ci-gates-plan.md`
  summary: Require exact standalone vector ownership receipt types.
  evidence: Medium, pre-existing. `tools/live-topology/run-vectors.py:246` accepts coercible exit or readiness values and only checks that shutdown values are non-null. The outer CI gate independently uses typed checks at `tools/live-topology/ci.py:1311`, but direct live-vector execution does not.
  status: done 2026-12-03
  resolution: Standalone acceptance requires integer zero, true readiness, the exact typed shutdown map, and no failure fields or duplicate members. Fail-fast also detects typed shutdown and status disagreements while preserving real timeouts and normal nonzero assertion statuses. All 38 lane tests passed. [Verification](../implementation-artifacts/spec-deferred-vector-ownership-types.md#implementation-notes).
- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-fail-fast-and-reorder-product-ci-gates-plan.md`
  summary: Require typed writer activation and a valid commit identity in vector bootstrap evidence.
  evidence: Medium, pre-existing. `tools/live-topology/run-vectors.py:256` treats true as one activation and `tools/live-topology/run-vectors.py:258` checks source commit length without confirming its type or hexadecimal syntax.
  status: done 2026-12-03
  resolution: Standalone writer bootstrap evidence rejects duplicate members and requires exactly one integer activation and a canonical lowercase hexadecimal source commit while retaining readiness and exact genesis-backup binding. All 38 lane tests passed. [Verification](../implementation-artifacts/spec-deferred-vector-bootstrap-types.md#implementation-notes).

## Deferred from: review of spec-deferred-prepared-receipt-read.md (2026-12-03)

- source_spec: `_bmad-output/implementation-artifacts/spec-deferred-prepared-receipt-read.md`
  summary: Bind downstream product preparation receipt reads and digests to the validated bytes.
  evidence: Medium, pre-existing. `scripts/product_ci.py:97-146` and `scripts/smoke-paired-tool.py:131` reopen the receipt to hash it after validation. The platform suite also reads the path independently at `scripts/run-paired-platform-tests.py:37`. The bounded `check_prepared` read does not bind those separately opened bytes.
  status: done 2026-12-03
  resolution: Product and central release checks use the SHA-256 of the validated receipt, bind both child readers to it, and reject receipt drift before sealing discovery, smoke, platform, or consumer evidence. All 191 script tests passed. [Verification](../implementation-artifacts/spec-deferred-preparation-receipt-binding.md#implementation-notes).
- source_spec: `_bmad-output/implementation-artifacts/spec-deferred-prepared-receipt-read.md`
  summary: Qualify shared preparation receipt no-follow behavior on Windows.
  evidence: Medium, pre-existing and unverified on Windows. The fallback in `scripts/product_packages.py:57-65` checks the leaf before open but cannot use `O_NOFOLLOW` where the platform lacks that flag. Check Windows handle behavior when the leaf is replaced between these operations.
  status: done 2026-12-03
  resolution: The Windows reader opens the leaf without following reparse points, verifies the same handle before reading, and preserves the byte cap. Eight native NTFS tests passed, including a real leaf-to-symlink swap that the previous reader followed. [Verification](../implementation-artifacts/spec-deferred-windows-receipt-no-follow.md#implementation-notes).

## Deferred from: review of spec-deferred-live-output-redaction.md (2026-12-03)

- source_spec: `_bmad-output/implementation-artifacts/spec-deferred-live-output-redaction.md`
  summary: Keep raw live generations outside the upload tree until redaction succeeds.
  evidence: Medium, pre-existing boundary layout limitation. `tools/live-topology/ci.py:1510-1537` quarantines a failed generation, then attempts removal on an ordinary filesystem error. If both operations fail, the generation can remain in the always-uploaded tree. A private staging location would avoid relying on cleanup to exclude it.
  status: done 2026-12-03
  resolution: All three live entry points keep raw diagnostics in a private workspace outside upload roots and atomically publish the generation only after redaction succeeds. Focused tests cover retained evidence, sealing, cancellation, and refusal when both redaction and cleanup fail. [Verification](../implementation-artifacts/spec-deferred-private-live-generations.md#implementation-notes).

## Deferred from: review of spec-deferred-private-live-generations.md (2026-12-03)

- source_spec: `_bmad-output/implementation-artifacts/spec-deferred-private-live-generations.md`
  summary: Apply shared credential redaction to live case checkpoints before writing their bytes.
  evidence: Medium, pre-existing. `tools/live-topology/run_live.py:185-189` replaces only the current live token before writing `live-result.tmp` and replacing `live-result.json`. The receipt retains CLI and MCP response documents and diagnostics, and an interrupted rewrite can leave the temporary file. The generation redactor deliberately does not rewrite these structured leaves. Use the shared credential redactor before either path can contain the evidence.
  status: done 2026-12-03
  resolution: The producer redacts decoded snapshots before writing either receipt path and keeps opaque failure text out of retained observations. Redaction cannot silently change the semantic proof and still yield success. All 34 live runner tests passed, including completed and interrupted writes. [Verification](../implementation-artifacts/spec-deferred-live-checkpoint-redaction.md#implementation-notes).

## Deferred-work follow-up (2026-12-04)

Two new implementations carry separate owner-repository commits at their original
entries. There were 45 open ledger entries before this pass. Closing two and
reopening the existing cold Catalog benchmark finding leaves 44 open, including
the partial Linux ARM qualification. Already-implemented findings and
approval-bound rows were not counted as new implementations.

| Skipped findings | Reason |
| --- | --- |
| First-time operator timing | The approved measurement requires an independent first-time operator. |
| Platform reference credentials, Tenants blank setting keys, Folders builder guards | Existing fixes `b218fb93c2a9cd8aa2ed6b3eb4158a657e9ace06`, `6e2e2055cdd2b440d2f4452318f9fd1b178d8af5`, and `fa23449aa1b833e2f7a099e2b50b848c58af5a6e` were not counted again. The Platform fix is in the recorded gitlink. The Tenants fix is not in the McpCli pin, and Folders successor delivery remains open. |
| EventStore Query privacy | EventStore source already contains `a318c0d8ff045ed2721a7eec3749d0af60ba3d15`. The pinned Gateway 5.7.1 does not contain it. Closure needs a release with the fix and a qualified native cohort. |
| Integrated Linux conformance timing | The exact command passed in 12m 10s with identical build-output and package-cache fingerprints, but missed the 4–6 minute target. See the [timing evidence](../implementation-artifacts/spec-deferred-integrated-linux-timing.md#implementation-notes). |
| Profile identity inheritance, uncertain Command tracking, Tenants audit stream selection | These need product or owner decisions on connection precedence, the public failure contract, and which audit owner to expose. The separate Tenants global audit route is REST-only today. |
| Linux ARM output qualification and release environment reviewer | These require the qualifying CI runners or action from the release environment owners. |
| Parties C05, raw-string bounds, destructive exposure, and legacy retirement | The qualified fixture lacks the real legacy pre-read host and controlled stale-projection and lifecycle setup. The other gates need approved owner dispositions and releases. |
| Folders PD10 and K12, ChatBot and Memories successors, census and inventory amendments, and the Story 5.11 audit | The recorded owner approvals, successor releases, or exact-byte evidence bindings are still required. The published Admin and technical successors already correct the status and Folders citation wording without changing the historical ledger approvals. |
| FrontComposer PS03/PS04 package labels | The established reseal procedure requires a policy-first push and separate activation. This batch made local commits only. |

## Post-audit closures (2026-12-04)

The statuses below apply to the current backlog. The original source rows retain
the statuses that the exact-byte Story 5.11 audit recorded. Four entries no
longer need separate work, leaving 40 open. These closures do not change the
historical audit, approve a new inventory, or close independent release,
catalog, behavior, or retirement gates.

| Audit entry | Current status | Evidence |
| --- | --- | --- |
| `2fa7fa51d2273681` — Platform reference runner mixed credential sources | Closed — implemented | Platform fix `b218fb93c2a9cd8aa2ed6b3eb4158a657e9ace06` is included in the recorded gitlink `96254731bb8f13cd984e4347f37822157ae4aa4c`. The runner passes `EVENTSTORE_URL` and `EVENTSTORE_TOKEN` together and supplies neither on the command line. The 23 reference suite tests passed. |
| `c63cf08493ba97d3` — Admin and technical inventories still describe approval as pending | Closed — superseded | The [Story 5.11 approval](../implementation-artifacts/evidence/story-5-11/approval.json) binds the receipt-based Admin 1.0.3 and technical-tools 1.0.4 successors. Publication `c6a40c10fd6db19cfce4cb0592f3b82bbb853729` and the [owner integration record](../implementation-artifacts/evidence/story-5-11/integration.json) cover the successor inventories and label delivery. The immutable predecessors keep their original wording. |
| `db1d1d8500dc80a8` — Folders builder grammar, anchors, and duplicate guards | Closed — implemented | `fa23449aa1b833e2f7a099e2b50b848c58af5a6e` added the guards and passed 110 historical verifier tests without changing the approved inventory. The [builder verification](../implementation-artifacts/spec-deferred-folders-builder-guards.md#implementation-notes) records the results. Delivery with a separately approved K12 successor stays open under `d4221e20a4f7cc10`. |
| `30a956e497871885` — Technical inventory PS10 and PS11 cite the old Folders revision | Closed — superseded | Published [technical-tools inventory 1.0.4](../implementation-artifacts/technical-tools-migration-inventory-v1.0.4.md) cites Folders 1.1.0 for both current rows. The old citation remains explicitly historical. The underlying Folders K12 successor and drift-baseline findings remain open. |

## Deferred from: quick review of Story 5.27 live topology (2026-12-05)

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Requalify concurrent native vectors within the five-host startup budget.
  evidence: `tools/live-topology/ci.py:1834` deliberately limits qualified execution to one worker. The standalone two-worker tests do not establish concurrent real topology startup or the original lane timing target.
  status: done 2026-12-13
  resolution: Evaluated in Spike 6 (`_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md`) across 1× `--max-workers 1` and 2× `--max-workers 2` eight-plan native sweeps pinned to 4 CPUs (`taskset -c 0-3`), calibrated against hosted run `48130775945` (`055c6a7c`). All 24 isolated runs passed with `fullLiveAccepted: true`, 0 cleanup errors, distinct `TMPDIR`s, and 0 concurrent namespace collisions, and `--max-workers 2` breached the `>= 25%` (`<= 270.0s`) five-host startup headroom bar on run 1 (`277.15s`–`280.66s`, `22.04%` min headroom). Although shared-host background load also spiked local `serial-w1` to `290.21s` (`19.39%` headroom) while quieter `parallel-w2-run2` stayed at `193.3–228.2s` (`36.62%` min headroom), two concurrent workers unconfoundedly doubled active sweep-tree RSS from `5.44 GiB` (47 procs) to `10.54–10.67 GiB` (89 procs) against 16 GiB hosted `ubuntu-latest`. Maintainer HITL sign-off on 2026-12-13 recorded **NO-GO**: formally keep `--max-workers 1` in qualified live CI (`tools/live-topology/ci.py:1845`, zero `ci.py` edits) and retain the 2-worker Linux `>= 4`-CPU default for direct `run-vectors.py` runs (advising `--max-workers 1` on 16 GiB hosts), documented in `tools/live-topology/README.md`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Require live proof for each Operation Shape promised by the active qualification policy.
  evidence: `tools/live-topology/live_plans.py:417` checks shapes before plan selection and `tools/live-topology/live_plans.py:448` checks only kinds of selected vectors. `tools/live-topology/test_live_plans.py:467` accepts removing the only Parties property-ID Query companion plan. Account explicitly for the independent Projects proof.
  status: done 2026-12-13
  resolution: Implemented in PR #14 (`9d82fbfb`). `tools/live-topology/independent-live-proofs-current.json` declaratively binds `projects.describe` to `projects-qualification` (`ci.INDEPENDENT_CASES`), and `tools/live-topology/live_plans.py` requires every declared Operation Shape to have either a companion live plan or a verified hash-bound independent live proof (covered by `tools/live-topology/test_live_plans.py` and `--preflight-only`).

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Reconcile the historical exact independent-case count with the active Projects qualification.
  evidence: `tools/live-topology/ci.py:1508` deliberately retains boundary, Projects qualification and smoke. Story 5.27 records the original two cases. Preserve all three while reconciling the two acceptance records.
  status: done 2026-12-13
  resolution: Reconciled in Backlog 5 (`_bmad-output/backlog/story-reconcile-split-live-ci-contracts-and-retire-monolithic-action-plan.md`), confirmed by green six-job hosted runs (`d9fea1af` run `47671777075` and `4470b49f` run `47787129247`) recording `fullLiveAccepted: true` with all 8 companion-plan vectors and all 3 independent cases (`boundary`, `projects-qualification`, `smoke`). Updated stale two-case wording in `tools/live-topology/ci.py`, `tools/live-topology/test_ci.py`, `README.md`, and `tools/live-topology/README.md` while preserving all three isolated independent cases.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Reconcile the live-preparation binding with the split hosted conformance lane.
  evidence: The Story 5.28 Linux conformance action at `.github/actions/linux-conformance/action.yml:11` runs independently of live preparation. Establish the current acceptance contract or equivalent proof without weakening either gate.
  status: done 2026-12-13
  resolution: Reconciled in Backlog 5 (`_bmad-output/backlog/story-reconcile-split-live-ci-contracts-and-retire-monolithic-action-plan.md`) following green six-job hosted runs (`d9fea1af` run `47671777075` and `4470b49f` run `47787129247`). Retired inactive `.github/actions/after-unit-tests/`, removed `sealed_live_source` and `--live-preparation` from `scripts/product_ci.py`, preserved clean-`HEAD` SHA entry/exit verification and all conformance steps in `linux-conformance`, and guarded the split contract with unit tests in `scripts/tests/test_product_ci.py` and `tools/live-topology/test_ci.py`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Classify unconfirmed vector process-group shutdown as an immediate infrastructure failure.
  evidence: `tools/live-topology/run-vectors.py:170` and `tools/live-topology/run-vectors.py:342` can lose the attempted child status when teardown raises. The scheduler at `tools/live-topology/run-vectors.py:505` then classifies from child artifacts, which may all have been written before the teardown failed. Add proof of no subsequent vector launch.
  status: done 2026-12-13
  resolution: Implemented in PR #14 (`9d82fbfb`). Unconfirmed process-group teardown (`ProcessGroupTeardownError`) or direct child-launch exceptions preserve any attempted child `exitCode` and trigger immediate infrastructure fail-fast with zero subsequent vector launches even under `--max-failures 0`, with regression tests in `tools/live-topology/test_lane.py`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Reserve outer CI shutdown headroom for the vector runner to seal cancellation.
  evidence: `tools/live-topology/ci.py:381` allows 25 seconds after TERM, while `tools/live-topology/run-vectors.py:29` and `tools/live-topology/run-vectors.py:30` already allocate a combined 25 seconds, excluding detection and publication time. Qualify teardown when KILL consumes the entire remaining grace.
  status: done 2026-12-13
  resolution: Implemented in PR #14 (`9d82fbfb`). Shutdown budgets are strictly nested across `run-isolated.py` (10s TERM + 5s KILL = 15s), `run-vectors.py` (17s TERM + 4s KILL = 21s), and `ci.py` (`BOUNDED_CLEANUP_GRACE_SECONDS = 25`, `BOUNDED_KILL_REAP_SECONDS = 1`, `BOUNDED_KILL_AFTER_SECONDS = 30`), leaving 4 seconds of cancellation-sealing headroom even when KILL consumes its full grace, covered by `tools/live-topology/test_ci.py` and `tools/live-topology/test_lane.py`.

- source_spec: `_bmad-output/initiative-mcpcli/tickets/epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces/tickets/story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md`
  summary: Align the documented active live CI path with the split Linux workflow.
  evidence: `tools/live-topology/README.md:471` calls the monolithic hook inactive and `tools/live-topology/README.md:496` calls it active. `.github/actions/linux-live/action.yml:21` documents the current split route. The separate historical independent-case count reconciliation remains tracked above.
  status: done 2026-12-13
  resolution: Reconciled in `d9fea1af` and Backlog 5 (`_bmad-output/backlog/story-reconcile-split-live-ci-contracts-and-retire-monolithic-action-plan.md`). `README.md`, `tools/live-topology/README.md`, and `tools/proprietary-surfaces/v1/README.md` now consistently document the active 6-job split workflow, the retired monolithic `.github/actions/after-unit-tests/` action and `--live-preparation` flag, and the 8-plan + 3-independent-case live lane.

## Deferred from: hosted CI test harness repair (2026-12-05)

- source_spec: `_bmad-output/initiative-mcpcli/plan-repair-hosted-ci-47529308070-test-harnesses.md`
  summary: Confirm the repaired CLI output fixtures in a hosted macOS run.
  evidence: `tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:3183` retains the platform condition. Linux verified the two applicable linked-temp fixtures and the full CLI suite but cannot execute the macOS case-variant row.

## Deferred from: Spike 6 live topology qualification (2026-12-13)

- source_plan: `_bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md`
  summary: Unblock `prepare-ci.sh` on `GHSA-jhxf-6qff-p2jg` (`NU1903` on `Microsoft.Bcl.Cryptography` 10.0.2 in `Hexalith.Projects.EventStoreExtensions`).
  evidence: `tools/live-topology/native-runtime-current.json:18` pins `Hexalith.Projects` at `d4c5d47a7d9850e4f83a2b53f91ac28c68a30556`, where `Hexalith.Projects.EventStoreExtensions.csproj` sets `CentralPackageTransitivePinningEnabled=false` and bypasses `references/Hexalith.Builds/Props/Directory.Packages.props:406` (`Microsoft.Bcl.Cryptography` 11.0.1), causing `prepare-ci.sh` to fail closed on `NU1903`. Upstream `Hexalith.Projects` fixed this in `750f59a7bbcfdf11443ed2fe022b6f92eb75fb5c`; advance the `Hexalith.Projects` pin or add the conditional private `PackageReference` override in `tools/live-topology/ci.py` in a dedicated PR.
  status: done 2026-12-13
  resolution: Backlog 7 added the fixture-only private reference and checked the adapter's own restore audit policy. Clean candidate `d3740b06f71a32aad40f85513d6e714cac94569a` restored `Microsoft.Bcl.Cryptography` 11.0.1 with zero NU1903 errors and sealed advisory `match` in preparation receipt SHA-256 `63e59df0ccd99a21b76531104f22252ba4e0515416a6cbbda409ebaabd14a7a7`. Local live run `f716e2b33bd047d0b4b47265f137b0b6` passed eight vectors and three independent checks, including `projects.list` and `projects-qualification`, with zero skips and clean teardown.

## Deferred from: Backlog 7 Projects fixture cryptography remediation (2026-12-14)

- source_spec: `_bmad-output/backlog/story-unblock-live-ci-prepare-for-ghsa-jhxf-6qff-p2jg-plan.md`
  summary: Enforce the verified source restore audit policy during implicit SDK owner rebuilds.
  evidence: `tools/live-topology/ci.py:1171` inherits caller MSBuild properties. The explicit restore at `tools/live-topology/ci.py:1215` pins audit properties and classifies failures. The catalog build at `tools/live-topology/ci.py:1371` invokes the pinned EventStore SDK through `tests/Hexalith.McpCli.AppHost/NativeCatalogPreparation.cs:77`. The SDK can implicitly restore with inherited audit settings, and its restore failures bypass the explicit advisory classifier. The verified Backlog 7 run preserved identical adapter assets and effective audit policy across the SDK build.
