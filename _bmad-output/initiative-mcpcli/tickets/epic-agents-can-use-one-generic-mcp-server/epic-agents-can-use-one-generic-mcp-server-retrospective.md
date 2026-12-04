---
epic: 3
date: 2026-10-16
verdict: rejected
criteria: declared
headless: false
---

# Epic 3 retrospective — Agents Can Use One Generic MCP Server

## Epic summary

- **Selection and completion:** The user explicitly selected Epic 3. `detect-epic --epic 3` returned `story_count: 3`, `pending_stories: []`, and retrospective status `optional`. Sprint status and all three `spec-3-*.md` artifacts mark their stories `done` (`../../archive-v6/sprint-status.yaml:63-67`).
- **Declared criteria:** `_bmad-output/initiative-mcpcli/archive-v6/epics.md:939-1056`, `../../archive-v6/epic-3-context.md`, and the three story specifications. Normative document constraints are in `_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/addendum.md:294-442`; PRD FR-11 (`../../prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:286-296`) and architecture AD-5/12 (`../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:88,130`) bind the advertised schemas to them.
- **Inclusive implementation range:** `12b54bd245fdff2ed443a37d2335ef9c329aa2e6..878dc5f424d7ccf1f0d9e16f23366d9b9943e174`. Story 3.1 records the left endpoint as its pre-change baseline, so no parent adjustment is needed. The right endpoint is the final Story 3.3 review commit at invocation. `git_evidence.py` reports 11 non-merge commits and 45 changed paths, with no merges or unmeasured merge churn. Fifteen paths are sibling-repository gitlinks; their internal source changes are outside this review.
- **Available evidence:** Full unified diff, per-commit changes, story implementation/review notes, sprint status, PRD/addendum, architecture spine, previous Epic 1 and 2 retrospectives, existing tests, and the referenced Story 3.2/3.3 temporary verification logs. Evidence for this run is under `/tmp/mcpcli-epic3-retro-4w523978/`; durable counterexamples and source anchors are also recorded below.
- **Missing evidence and scope:** No preserved story conversation/session records were found in repository artifacts. Process-cause analysis is therefore limited to the explicit review/deferral records. All three requested `bmad-review` code lenses ran independently over the staged diff. Production reference/size measurements and contract reconciliation cover the owning repository; upstream gitlink internals and a new live EventStore semantic run were not reviewed. The shipped executable enrolls no modules, so runtime checks use the existing Contracts fixture and packaged conformance host.

| Story | Recorded baseline and implementation evidence | Delivered behavior |
|---|---|---|
| 3.1 | `spec-3-1-discover-operations-through-a-fixed-mcp-surface.md:8`; `68c0475`, `7e99305` | Fixed ordered discovery, annotations, guidance, offline availability and protocol checks |
| 3.2 | `spec-3-2-run-the-mcp-server-over-clean-stdio.md:6`; `3388bc3`, `74c63af`, `bc22703` | Startup/serving separation, child-process transcript checks, normal and faulted shutdown handling |
| 3.3 | `spec-3-3-execute-calls-with-structured-mcp-results.md:6`; `13ce65c`, `5e80aa5`, `878dc5f` | Canonical execution documents, tenant/argument parity, output-schema construction and mutations, all-tool stdio calls |

Subject matching alone attributes only four commits to story IDs; the baseline records and changed files above supply the remaining attribution. The intervening `3e02d1e` synchronizes gitlinks, and its package closure changes were reconciled in `tools/dependency-policy.json` (`spec-3-2-*.md:173`).

## Findings

### F1 — Advertised output schemas omit declared semantic constraints

**Blocking; fix now.** The new exporter closes object members, controls nullability and required fields, and constrains command status, operation kind, and error-code branches (`src/Hexalith.McpCli.Mcp/McpOutputSchema.cs:21-62,67-110`). It does not encode several normative §G value, cardinality, or conditional-presence rules. Capturing `tools/list` from the built server and evaluating its actual schemas with `jsonschema==4.26.0` accepted all twelve invalid documents below. The schema tests pass because their mutations cover closure, missing unconditional fields, nulls, numeric types, kind/status and error discriminators, without these semantic mutations (`tests/Hexalith.McpCli.Mcp.Tests/McpOutputSchemaTests.cs:216-278,289-347,390-405`). An independent contract-reconciliation pass confirmed the gap.

| Advertised schema accepts | Declared rule violated in PRD addendum §G |
|---|---|
| Query `paging.pageSize: 0` | Positive integer (`addendum.md:328`) |
| Query `paging.offset: -1` | Nonnegative integer (`:327`) |
| Query `paging.totalCount: -1` | Nonnegative integer (`:327`) |
| Query `paging.nextCursor: ""` | Nonempty string when present (`:341`) |
| Command `messageId: "not-a-ulid"` | ULID string (`:335`) |
| Module `operationCount: -1` | Nonnegative integer (`:327`) |
| Module `name: ""`, `description: ""` | Nonempty strings (`:324-326`) |
| `validation_failed` with `violations: []` | Nonempty violations (`:428`) |
| `unknown_module` with four suggestions | At most three suggestions (`:418-423`) |
| Description `submittable: false` without `reason` | Reason required when unavailable (`:316,334`) |
| Lint finding `code: "not-a-code"`, `severity: "fatal"` | Declared lint codes and severity `warning` (`:371-376`) |
| `missing_property_description` without `property` | Property-level finding requires a pointer (`:316,374-376`) |

**Impact:** the advertised contract accepts documents forbidden by FR-11, so the schema-conformance acceptance criterion is incomplete even though the exercised runtime results are correct (`../../archive-v6/epics.md:1048-1051`; `../../prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:288,296`). This is an advertised-schema defect, not evidence that production emitted these invalid documents. **Prevention:** derive semantic rules from Core-owned contract metadata and include independently specified negative fixtures for each §G constraint, rather than treating valid results plus structural mutations as complete conformance. Preserve open embedded JSON. A generic aggregate schema can enforce common Gateway syntax without assuming every module uses ULIDs.

Reproduction: run `python3 /tmp/mcpcli-epic3-retro-4w523978/runtime_probe.py` to capture the advertisement, then `uv run --no-project --with jsonschema==4.26.0 python /tmp/mcpcli-epic3-retro-4w523978/check_schema_mutations.py`. Captured schemas, full invalid documents, and evaluations are `advertised-tools.json`, `schema-mutations.json`, and `schema-mutations.log` in that directory. The examples above preserve the finding if temporary files expire.

### F2 — Malformed MCP envelopes and colliding argument names report internal faults

**Nonblocking hardening; fix now as proposed work.** Raw stdio calls with arguments containing both `pageSize: 25` and `PageSize: 25`, both `offset: 0` and `Offset: 0`, or both `x: 1` and `X: 2` return JSON-RPC `-32603` with `An error occurred.` A `tools/call` envelope with `params: []` or `params: 42` also returns `-32603`, and SDK deserialization logs a `JsonException` to stderr. The incoming filter matches only an object `Params`, then accesses the argument object before dispatch (`src/Hexalith.McpCli.Mcp/McpCliMcpServiceCollectionExtensions.cs:59-83`). Evidence: `adversarial-duplicates.log:3-7,16-17,87-107` in the run directory; the parent re-read those responses and source paths.

These calls fail before successful execution and the session remains usable. The envelope predicate and some object access predate this epic, so this is not claimed as a newly introduced regression or the reason for rejection. Existing paging verification uses canonical keys only (`McpExecutionTests.cs:219-236,339-358`; `McpStdioProcessTests.cs:199-212`). The adversarial and verification-gap lenses overlap here. **Prevention:** validate the outer call shape and SDK-case-colliding names before binding, return `InvalidParams`, and protect that boundary through raw stdio assertions, including both channels and no Gateway submission.

The narrower suspicion in `deferred-work.md:464-465` was **not reproduced**: uppercase-only `PageSize: 2147483648` and `Offset: 2147483648` return the intended `-32602` Int32 error. Do not describe F2 as an uppercase-only paging bypass.

### F3 — Cross-story deferral records need reconciliation

**Nonblocking; complete the outstanding metadata work and reconcile tracking.** Story 3.1 handed three matters to later stories: schema validation (`deferred-work.md:438-440`), error-delivery documentation (`:448-450`), and input parameter guidance (`:451-453`). Story 3.3 supplies substantial schema validation and the README now documents error delivery (`README.md:130-132`), but the ledger still describes the old documentation gap. The input metadata remains absent: the captured `run_query` input schema has `payload: {"type":"string"}` without its JSON-text guidance, and `list_operations.kind` has no enum or description (`McpToolHandlers.cs:20,49-65`; captured `advertised-tools.json`). The README explains those rules, but the advertised parameter schema does not.

**Disposition:** accept the runtime delivery; propose concise parameter descriptions and discoverable `kind` values, then reconcile existing ledger rows with current evidence. Keep the schema row open until F1 is addressed. The distinct-handshake row already records its Story 3.2 resolution (`deferred-work.md:441-444`). **Prevention:** before completing an epic, follow every intra-epic deferral to an implementation, a disposition, or a named remaining owner; a later story's `done` state alone is insufficient. No session-cause explanation is inferred.

### Aggregate checks, accepted behavior, and retained limits

- **Architecture:** deterministic reference extraction across the five production project files finds the existing direction executable → MCP/Core → Abstractions, with Core → EventStore client/contracts. No production project reference or direct package reference changed in this range; no module-specific production branch was introduced. The optional service-configuration seam is internal and the substitute Gateway is selected only in the fixture (`HostFactory.cs:26-62`; `tests/fixtures/StdioHost/Program.cs:24-28`). Fresh Manifest.Tests validates the upgraded exact package closure.
- **Size and duplication:** measured production growth is `CliRunner.cs` 843→891 lines, registration 139→141, and the new `McpOutputSchema.cs` 124. The largest changes are tests: `ConfigCommandTests.cs` 2007→2244, new stdio tests 548, output-schema tests 410, and execution tests 360. Inspection found related command binding/lifecycle and schema responsibilities; size alone establishes no god-class defect. Similar document assertions in the MCP and process suites protect different boundaries; no divergent production execution/tenant implementation was found. Measurements are in `aggregate-summary.json`.
- **Strong delivery evidence:** protocol ordering, annotations, read-only omission, offline discovery, tenant gates, identity/paging forwarding, matching structured/text documents, startup rejection channels, and both handshake flows have observable assertions (`McpProtocolTests.cs`; `McpExecutionTests.cs`; `McpStdioProcessTests.cs`; `ConfigCommandTests.cs:699-1038`). Story 3.2 also records mutations that caught stdout noise, an ignored profile, and an unwanted format note (`spec-3-2-*.md:166-168`).
- **Retained deferrals:** the real SDK hosted-service fault path remains less directly verified than normal shutdown: the focused fault test uses a synthetic `FaultingService`, while process tests exercise normal completion (`ConfigCommandTests.cs:732-759`; `deferred-work.md:458-459`). This remains a tracked verification limitation, not a reproduced current host-fault defect. The earlier HTTP-listener cleanup race did not recur in this run (`spec-3-3-*.md:106`; `deferred-work.md:466-468`).
- **Dropped lens report:** a temporary edge-case probe injected a service whose `Dispose` throws, demonstrating an exception outside the serving catch (`CliRunner.cs:769-771`). No shipped registration was shown to throw on disposal. The prior story already considered and removed a speculative disposal guard (`spec-3-2-*.md:70`). This conditional injection is not promoted into a product finding. Breaking the child's stdout pipe also did not establish a faulted-host regression. Raw lens reports are retained in `review-findings.json`; only verified, applicable reports are routed above.

## Behavior verification

| Check run during this retrospective | Result |
|---|---|
| `dotnet restore Hexalith.McpCli.slnx` | Passed; fresh dependency assets |
| `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` | Passed, zero warnings/errors |
| `dotnet test tests/Hexalith.McpCli.Mcp.Tests --no-build --configuration Release` | 58 passed, zero skipped |
| `dotnet test tests/Hexalith.McpCli.Cli.Tests --no-build --configuration Release` | 479 passed, two Windows-only skips |
| `dotnet test tests/Hexalith.McpCli.Core.Tests --no-build --configuration Release` | 558 passed, two Windows-only skips |
| `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` | Eight passed after fresh restore |
| `bash scripts/check-agent-instructions-sync.sh` | Passed |
| Raw stdio fixture, normal session | All five tools called; canonical structured/text parity, Gateway refusal, input failure/recovery, JSON-only stdout, exit 0 |
| Raw stdio fixture, read-only session | Four tools, no command tool; all available tools called, failure recovery, clean channels, exit 0 |
| Raw stdio fixture, offline session | Discovery usable; command/query return `configuration_invalid`; failure recovery, clean channels, exit 0 |
| Advertised-schema semantic mutations | All twelve forbidden documents accepted; F1 reproduced |

Fresh project results total **1,103 passed, four skipped, zero failed**. Both SDK revisions (`2025-06-18` and `2026-07-28`) run in the MCP and CLI process suites; the additional manual raw-client runs use the legacy handshake. The stdio fixture replaces only the Gateway client and retains the real CLI, Core and hosted transport. This checks the running system beyond in-process unit results, while making no new claim about live EventStore domain semantics. Abstractions/Analyzer suites were not rerun because they are unchanged; their previous complete-run evidence is `spec-3-3-*.md:105`.

Both `PATH=/tmp/mcpcli-epic2-retro-venv/bin:$PATH bash tools/conformance-vectors/v1/run-sample-validation.sh Release` and `PATH=/tmp/mcpcli-epic2-retro-venv/bin:$PATH bash tools/conformance-vectors/v1/run-sample-loopback.sh` passed with the pinned `jsonschema==4.26.0`. Each ran 67 Python tests and validated three packaged vectors. Loopback ran the packaged CLI and MCP against reset HTTP Gateway replay for `sample.create-item` (two steps), `sample.get-item`, and `sample.rename-item`; all discovery, document, captured-request, validation and Gateway-error parity checks passed. This is synthetic Gateway evidence, not a fresh live domain-semantic proof. Logs and complete raw transcripts are retained in the run directory. The required post-loopback `dotnet restore Hexalith.McpCli.slnx` restores ordinary solution assets after the script's temporary package-cache use.

## Previous-retro follow-through

All earlier-epic entries that remain open in sprint status were checked. The following are proposals only; prior statuses remain unchanged unless the user explicitly confirms transitions. Source file references are repo-relative unless noted.

| Exact selector | Evidence and proposed status |
|---|---|
| Legacy `epic: 1`, action `Implement the structural seed in Story 1.1 (Directory.Build.props, Directory.Packages.props, global.json, package.json + commitlint.config.mjs, .releaserc.json, tools/release-packages.json, thin ci.yml/release.yml/commitlint.yml) so Stories 4.6 and 4.14 can use the release and CI workflows` | Every named file exists; CI enrolls the MCP lane (`.github/workflows/ci.yml:22-28`). Propose **done**, matching the previous retro's evidence. |
| Legacy `epic: 1`, action `Land the JsonSchema.Net 9.4.0 central pin in Hexalith.Builds before Story 1.3, and HexalithMcpCliVersion before Story 4.6 (upstream repo, not references/)` | Central JsonSchema.Net pin now 9.4.1 (`references/Hexalith.Builds/Props/Directory.Packages.props:196`); exact policy matches. Search finds no `HexalithMcpCliVersion`. Propose **in-progress**. |
| Legacy `epic: 2`, action `In Story 2.5, run and record the query spike against locally started EventStore Gateway and Tenants, test the candidate list-tenants aggregateId constant, and hand the result to the Tenants maintainer for the final decision in 4.8` | Authorized running-topology query and `index` proof recorded; final maintainer decision remains assigned to 4.8 (`query-spike-2-5.md:3,80,329,343-345`). Propose **in-progress**; no final handoff/approval evidence found. |
| `epic-1-retro-item-1-query-payload-vectors` | Any finite Query JSON root accepted, with null wire-presence checks (`tools/conformance-vectors/v1/schema.json:145`; `test_validate.py:92-148`). Propose **done**. |
| `epic-1-retro-item-2-gateway-request-expectations` | Closed request shapes, required Query `projectionType`, and semantic validation (`schema.json:112-147`; `validate.py:129-167`; `test_validate.py:267-300`). Propose **done**. |
| `epic-1-retro-item-3-typed-json-parity` | Recursive typed comparison and boolean/number negative cases (`validate.py:59-70`; `run_loopback.py:59-72,124-141`; `test_loopback.py:66-105,119-139`). Propose **done**. |
| `epic-1-retro-item-4-dependency-guidance` | Guidance names the executable allowlist (`AGENTS.md:82`), policy pins JsonSchema.Net 9.4.1 (`tools/dependency-policy.json:32`), and fresh Manifest/instruction-sync checks pass. Propose **done**. |
| `epic-1-retro-item-5-string-identifier-contract` | Enum still says nonempty (`src/Hexalith.McpCli.Abstractions/IdentifierKind.cs:11`), while the Story 1.3 decision permits any string (`spec-1-3-*.md:83`). No reconciliation evidence found; leave **open**. |
| `epic-2-retro-item-1-protect-profile-output` | Profile/output code has not changed in the epic diff; output writer has no profile-store identity guard (`src/Hexalith.McpCli/Cli/CliOutput.cs:34-36,138-215`). No remediation evidence found; leave **open**. The earlier isolated destructive reproduction is not rerun against any real profile. |
| `epic-2-retro-item-2-anchor-profile-names` | The regex still ends with `$` (`src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:364`). No remediation evidence found; leave **open**. |
| `epic-2-retro-item-3-platform-verification` | Current host is Linux and the four Windows-only Core/CLI cases skip. No Windows/native ABI run evidence found; leave **open**. |
| `epic-2-retro-item-4-reconcile-query-spike` | Parent criterion still prescribes the root-declared AppHost (`../../archive-v6/epics.md:664-667`; `../../archive-v6/epic-2-context.md:49`), while the approved runbook records the running-topology substitution (`query-spike-2-5.md:80`). No parent reconciliation found; leave **open**. |

The same-epic legacy readiness item about `send_command` destructive annotations and hollow-description lint also has delivery evidence (`McpToolRegistrationTests.cs:47-53`; `DescriptionLinter.cs:36-37`). Its existing open status is not changed by this retrospective.

## Action items

These three items are **proposed**, owned work for the normal development workflow. This retrospective applies no code fixes, spec changes, or ledger-row changes.

1. **McpCli maintainer, with architecture owner — `epic-3-retro-item-1-complete-output-contract`:** complete the advertised §G schema constraints using Core-owned contract rules, including value ranges, canonical/nonempty strings, ULID identity, suggestion/violation cardinality, availability conditions, and lint discriminators/property requirements. Add negative fixtures for those rules under both protocol revisions, retaining arbitrary embedded JSON (F1). Epic acceptance requires this remediation or an explicit human-approved contract change.
2. **McpCli maintainer — `epic-3-retro-item-2-validate-call-envelopes`:** classify non-object `tools/call` envelopes and SDK-case-colliding argument keys as invalid parameters before binding; exercise raw stdio with recognized and unknown colliding keys, complete protocol errors, clean diagnostic channels and zero Gateway calls (F2). This is nonblocking hardening, with no claim that it was introduced by Epic 3.
3. **McpCli maintainer — `epic-3-retro-item-3-close-deferral-handoffs`:** add concise MCP parameter guidance for JSON-text payloads and discoverable `kind` values within the input budget, then reconcile the existing Epic 3 deferred-work rows against delivered evidence. Close the now-documented error-delivery row, record the disproven uppercase-only suspicion accurately, and retain named ownership for schema completion, real-host fault verification and the listener race (F3). Do not duplicate ledger entries.

## Acceptance verdict

**`rejected` — machine verdict against declared criteria; no human override supplied.** All three stories are complete, and the tested discovery, execution, stdio and tenant behaviors work. Nevertheless, FR-11 requires the declared schemas to conform to §G and explicitly tests constraints/enums (`../../prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:288,296`); architecture AD-5/12 and Story 3.3 bind the same contract (`../../archive-v6/epics.md:1048-1051`). F1 supplies twelve reproducible counterexamples to that obligation. Correct runtime results and passing structural-schema tests do not satisfy the missing advertised-schema contract.

This is a rejection of Epic 3 acceptance, not a reopening of every completed story or a new verdict on earlier epics. Epic 2's outstanding profile/platform findings remain in their existing action items. F2, F3 and the retained verification limitations are separately identified and do not independently cause the rejection. Phase 3 team discussion was not requested and was skipped. `sprint_status.py update` succeeded: retrospective `optional` → `done`, three new open action items, zero previous action-status changes, echoed verdict `rejected`, timestamp `10-16-2026 13:27`. The verdict remains in this frontmatter; the sprint retro key records that the retrospective ran.

## Open questions

- Does the owner want to approve a narrower advertised-schema contract? Without an explicit approved change, §G remains authoritative and F1 requires remediation.
- The real SDK hosted-service fault verification and Windows/native-platform evidence remain limited as recorded above; neither is represented as checked and clean.


## F1 remediation evidence — 2026-11-08

`epic-3-retro-item-1-complete-output-contract` now has implementation and verification evidence under `_bmad-output/implementation-artifacts/evidence/epic-3-retro-item-1/` (`verification-summary.json` indexes the exact command, exit-code, duration, stdout and stderr receipts). Core owns schema construction in `src/Hexalith.McpCli.Core/Serialization/ResultDocumentSchema.cs`; `src/Hexalith.McpCli.Mcp/McpOutputSchema.cs` delegates to it. The contract constrains numeric ranges, canonical names and uppercase ULIDs, nonempty text, Gateway tenant/scope and String-kind aggregate syntax, suggestion/violation cardinalities, availability, lint codes/pointers, and scope/kind-specific envelope arguments. Closed document objects and optional-member omission remain enforced, while embedded schema/example objects and arbitrary returned JSON remain open.

`tests/Hexalith.McpCli.Mcp.Tests/McpOutputSchemaTests.cs` independently specifies all twelve F1 counterexamples and accepted boundaries against actual advertisements under both `2025-06-18` and `2026-07-28`, preserving structured/text equality. `tests/Hexalith.McpCli.Core.Tests/ResultDocumentSchemaTests.cs` protects Core independently, including the distinction between canonical validation/success operation names and the exact nonempty `unknown_operation.operation` echo. The November 8 owner clarification is recorded narrowly in addendum §G; embedded schema roots remain objects with nested boolean schemas allowed. Exported patterns use an ECMAScript-compatible strict end assertion; native JavaScript compiled all 42 advertised patterns and passed ten accepted/rejected boundary pairs plus strict-end checks.

| Remediation verification | Result |
|---|---|
| Solution restore and Release build with warnings as errors | Passed; zero warnings/errors; production assets restored and rebuilt after loopback |
| Core tests | 792 passed, four expected platform/benchmark skips; 40 focused contract cases passed |
| MCP tests, including both protocol flows | 94 passed, zero skipped; final run includes all semantic and empty-string mutations |
| CLI tests | 489 passed, two Windows-only skips |
| Manifest tests after a fresh solution restore | 362 passed, zero skipped |
| Sample validation and sample loopback | Both passed with `jsonschema==4.26.0`; each ran 161 Python tests; sample vectors, real-SDK response cases, combined catalog replay and negative artifact guards passed |
| Built production catalog, offline | Both enrolled modules and all 21 operation descriptions/21 examples checked; all 24 discovery documents validate against actual advertised schemas and match structured/text JSON; all schema/example roots are objects |
| Final diff whitespace check | Passed |

The historical retrospective verdict above remains unchanged. This append records F1 remediation evidence for the named action; the other retrospective actions retain their existing disposition. The offline discovery and controlled Gateway replay results make no new live domain-semantic acceptance claim.

Final post-review acceptance: `acceptance-*.json` receipts rerun the gates against the reviewed source and record SHA-256 source/probe/binary bindings. All six ordinary test projects passed: Abstractions 20, Analyzers 19, Core 853 (four expected skips), Manifest 362 after a fresh restore, CLI 489 (two Windows-only skips), and MCP 94 — 1,837 passed, six expected skips, zero failures. Both conformance gates passed again, production assets were restored/rebuilt, and the actual 21 production descriptions/examples and native JavaScript patterns passed again. Review additionally closed canonical invalid-argument names and protected module/aggregate grammar boundaries; all 13 findings are triaged in the remediation spec, with no deferred work. The retained packet uses the shared sanitizer and its audit receipt. The named action and remediation spec are **done**; the historical verdict remains unchanged.
