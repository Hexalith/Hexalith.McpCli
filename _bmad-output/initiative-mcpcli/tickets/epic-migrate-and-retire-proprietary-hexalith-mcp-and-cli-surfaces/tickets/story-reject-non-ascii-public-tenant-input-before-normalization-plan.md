---
title: '5.18 Reject non-ASCII public tenant input before normalization'
type: bugfix
created: '2026-11-28'
status: done
baseline_commit: '20d7a4e29daffbe3acbf9cd33410011ec2a7a6b6'
route: 'dispatch'
review_loop_iteration: 0
story_key: '5-18-reject-non-ascii-public-tenant-input-before-normalization'
context:
  - '{project-root}/_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md'
ticket: 18
baseline_revision: 20d7a4e29daffbe3acbf9cd33410011ec2a7a6b6
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Variable-scope public tenant normalization calls `ToLowerInvariant()` before verifying ASCII characters, letting U+212A KELVIN SIGN (`\u212Aelvin`) alias ASCII `kelvin` on the wire (F7, `epic-4-retro-item-9-ascii-tenant-input`). Upstream `Hexalith.EventStore` `TenantCanonicalizer.TryCanonicalize` still shares this behavior at `origin/main` (`00cd57ad52ef1ab58ed489639ff1d3589d078e33`).

**Approach:** Once the upstream `Hexalith.EventStore` `TenantCanonicalizer` ASCII-before-lowercasing fix lands on `main`, reject non-ASCII variable-scope public tenant inputs (session and per-call) at `/tenant` before lowercasing, selection, or override comparison with zero Gateway calls, mirror the check in `ProfileStore.ValidateTenant` for profile writes while keeping `ProfileStore.Read()` tolerant of legacy files, flip the F7 compatibility test in both heads with the upstream commit SHA recorded, and update `README.md` and tracking artifacts.

**Decisions (2026-11-28):**
1. **Upstream sequencing (Option 1A):** Keep this spec paused at `status: draft` until `Hexalith.EventStore` lands the `TenantCanonicalizer.TryCanonicalize` ASCII-before-lowercasing fix on `main`; then resume Story 5.18 with the landed upstream commit SHA recorded in the F7 compatibility regression.
2. **Profile write validation (Option 2A):** Mirror the non-ASCII-before-lowercasing check in `ProfileStore.ValidateTenant` for profile `add` and `set tenant`, while keeping `ProfileStore.Read()` tolerant of existing legacy profile files.

## Boundaries & Constraints

**Always:**
- Wait for the upstream `Hexalith.EventStore` `main` commit SHA before approving and implementing this spec, and record that exact commit SHA in the updated F7 compatibility test.
- Reject any non-ASCII variable-scope public session or per-call tenant input at `/tenant` (`validation_failed`) before lowercasing, selection, or override comparison, with zero Gateway calls across CLI and MCP.
- Reject non-ASCII tenant input before lowercasing on profile writes (`ProfileStore.ValidateTenant`), preserving legacy tolerance in `ProfileStore.Read()`.
- Preserve uppercase ASCII normalization (`AcMe` → `acme`), reserved public `system` refusal, exact declared `PlatformScope` / `FixedTenant` precedence (ignoring session tenant; ordinal per-call match), and `allowTenantOverride` rules.
- Guard every new check with removal-sensitive tests asserting full error documents, both output channels, and zero Gateway calls.
- Update `README.md` in the same change to replace the F7 limitation with the ASCII-before-lowercasing rule.
- Keep `references/**` read-only and leave all `Hexalith.CiCd`-owned files untouched.

**Never:**
- Modify `references/Hexalith.EventStore`, trim tenant inputs, or alter `PlatformScope` / `FixedTenant` exact-match semantics.
- Break `ProfileStore.Read()` tolerance for legacy profile files.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Non-ASCII session tenant | Variable-scope op; session `\u212Aelvin`, no per-call tenant | Zero Gateway calls | `validation_failed` at `/tenant` (`The tenant does not match the Gateway tenant pattern.`) |
| Non-ASCII per-call tenant | Variable-scope op; per-call `\u212Aelvin` (no session, session `kelvin` + override off, or override on) | Zero Gateway calls | `validation_failed` at `/tenant` before lowercasing or override check |
| Non-ASCII session + valid per-call | Variable-scope op; session `\u212Aelvin`, per-call `kelvin` or `acme` (override off or on) | Zero Gateway calls | `validation_failed` at `/tenant` before lowercasing or override check |
| Non-ASCII profile write | `ProfileStore.Add` / `ValidateAdd` / `Set("tenant")` / `ValidateSet("tenant")` with `\u212Aelvin` | Existing profile bytes unchanged | `InvalidDataException` before lowercasing |
| Legacy non-ASCII profile read | Existing `mcpcli.json` containing `\u212Aelvin` | `ProfileStore.Read()` succeeds; unrelated field edits preserve it; valid tenant repairs it | N/A |
| Valid uppercase ASCII | Variable-scope op; session `AcMe`, per-call `ACME` (`allowTenantOverride: false`) | Lowercases to `acme`; submits once | N/A |
| Reserved public tenant | Variable-scope op; `system` / `SYSTEM` | Zero Gateway calls | `validation_failed` at `/tenant` (`The public tenant 'system' is reserved.`) |
| Declared `PlatformScope` or `FixedTenant` | Session `\u212Aelvin`, no per-call or exact matching per-call scope | Session ignored; exact scope submitted | Non-matching per-call fails at `/tenant` with scope disagreement |

</frozen-after-approval>

## Code Map

- `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:119-140,325-357` -- Variable-scope path calls `ToLowerInvariant()` on `call.Tenant` and `context.Tenant` before `ResolveTenant` and `IsTenantDomain`; check `System.Text.Ascii.IsValid` on variable-scope session and per-call inputs before lowercasing, selection, or override comparison. Keep `PlatformScope`/`FixedTenant` exact-match and reserved `system` handling unchanged.
- `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:128,220,412,418-425` -- `ValidateTenant` calls `ToLowerInvariant()` before `IsTenantDomain`; add `!Ascii.IsValid(tenant)` before lowercasing while keeping the existing `InvalidDataException` message and leaving `Read()` (`73-117`) legacy-tolerant.
- `src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs`, `src/Hexalith.McpCli/Hosting/HostFactory.cs`, and `src/Hexalith.McpCli/Hosting/SettingsBootstrap.cs` -- Defer non-ASCII whitespace-only tenant settings for CLI send/query and MCP stdio. Preserve blank-setting validation for other CLI verbs, standalone settings resolution, and other fields.
- `src/Hexalith.McpCli/Cli/CliRunner.cs` -- Report `configuration_invalid` when `config profile add --tenant` receives a non-ASCII value. Keep the existing `invalid_arguments` refusal for ASCII tenant flags.
- `src/Hexalith.McpCli.Core/Catalog/RoutingResolver.cs:135-138` -- `IsTenantDomain` validates lowercase ASCII `[a-z0-9-]` (1–64); keep unchanged.
- `tests/Hexalith.McpCli.Core.Tests/PlatformScopeTests.cs:80-145,211-268` -- Unit-test the full I/O matrix (non-ASCII session/per-call/override combos, declared scopes ignoring non-ASCII session, uppercase ASCII, reserved `system`).
- `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:478-538` -- Add `\u212Aelvin` (and other non-ASCII) cases to `InvalidTenantWritesPreserveProfile` and legacy-read/repair coverage in `LegacyTenantRemainsEditable`.
- `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs:67-149` -- Flip `AcceptedF7Item9KelvinAliasReachesTheGatewayAsAsciiAsync` to assert `/tenant` refusal with zero Gateway calls across CLI, MCP session, and MCP per-call (commands and queries), citing upstream `Hexalith.EventStore` `main` SHA `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`; add uppercase ASCII, override, and declared-scope regressions.
- `tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:2325-2356` -- Add CLI `config set` and `config profile add` non-ASCII (`\u212Aelvin`) refusal checks asserting full `configuration_invalid` JSON error document, empty stderr, exit 2, and unchanged profile bytes.
- `README.md:563-567`, `_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml:111,330-335`, `_bmad-output/implementation-artifacts/deferred-work.md:1010-1014` -- Replace the F7 limitation note (`565`) and update tenant normalization wording (`563`, `567`); close Story 5.18, `epic-4-retro-item-9-ascii-tenant-input`, and F7 ledger entry `ea9d3ee950934c10` citing `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`. Do not edit Story 5.11 evidence files.
- `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` -- Record the raw ASCII validation order and landed upstream commit in AD-9 and AD-22.
- `references/Hexalith.EventStore/src/Hexalith.EventStore.Contracts/Identity/TenantCanonicalizer.cs` (read-only) -- Upstream `Hexalith.EventStore` `main` landed `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e` (2026-11-28T13:06:03Z, `fix(contracts): reject non-ASCII tenant input before lowercasing`) adding `!Ascii.IsValid(value)`. Keep `references/**` untouched.

## Tasks & Acceptance

**Execution:**
- [x] Prerequisite (upstream `Hexalith.EventStore`) -- Verified `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e` (`fix(contracts): reject non-ASCII tenant input before lowercasing`, 2026-11-28T13:06:03Z) landed on `Hexalith/Hexalith.EventStore` `main`.
- [x] `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs` -- Reject non-ASCII variable-scope session and per-call tenants with `Ascii.IsValid` at `/tenant` before lowercasing, selection, or override comparison -- enforces ASCII-only public tenant normalization.
- [x] `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs` -- Reject non-ASCII tenants with `Ascii.IsValid` before lowercasing in `ValidateTenant`, keeping `Read()` legacy-tolerant and the error message stable -- aligns profile writes with executor rules.
- [x] `tests/Hexalith.McpCli.Core.Tests/PlatformScopeTests.cs`, `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs` -- Unit-test all I/O matrix edge cases and profile write/read behavior -- protects new Core guards.
- [x] `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs`, `tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs` -- Flip the F7 Kelvin alias test for both heads (commands and queries, session and per-call) recording upstream SHA `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`, add uppercase ASCII/override/declared-scope regressions, and assert CLI `config set`/`config profile add` non-ASCII refusal -- verifies both-head parity and full error documents.
- [x] `README.md`, `_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml`, `_bmad-output/initiative-mcpcli/deferred-work.md` -- Replace the F7 limitation note and close Story 5.18 / `epic-4-retro-item-9-ascii-tenant-input` / `ea9d3ee950934c10` citing `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e` -- keeps docs and tracking aligned.

**Acceptance Criteria:**
- Given landed `Hexalith.EventStore` `main` commit `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`, when Story 5.18 is implemented, then the updated F7 test records that exact upstream commit SHA.
- Given any variable-scope command or query in CLI or MCP, when `\u212Aelvin` (or another non-ASCII tenant) is supplied via session or per-call input, then both heads return `validation_failed` at `/tenant` with zero Gateway calls and exact error parity.
- Given `ProfileStore` writes (`Add`, `ValidateAdd`, `Set("tenant")`, `ValidateSet("tenant")`) and CLI `config profile add` / `config set tenant` with `\u212Aelvin`, then each fails without modifying profile bytes, while `ProfileStore.Read()` still reads legacy files containing non-ASCII tenant values.
- Given uppercase ASCII public tenants, reserved `system`, declared `PlatformScope`/`FixedTenant`, and `allowTenantOverride` controls, when executed through Core, CLI, and MCP, then all existing behaviors remain intact.
- Given the Release build, ordinary test suites (`Core`, `Cli`, `Mcp`, `Manifest`), and `references/Hexalith.Builds/check.py`, when run after the change, then all pass with zero warnings and zero edits to `references/**` or `Hexalith.CiCd`-owned files.

## Implementation Notes

- `ResolveTenant` checks both public inputs before either can influence routing. Declaration handling returns before that branch, so a non-ASCII session setting is irrelevant to exact platform and fixed scopes.
- A session tenant consisting solely of Unicode whitespace previously failed in `SettingsResolver`, before scope was known. The resolver defers that case only for CLI send/query and MCP stdio. The parity tests cover U+00A0 supplied by flag and environment, plus selected legacy profiles that reject execution until the tenant is repaired.
- `config profile add` still refuses explicit tenant flags. Non-ASCII tenant text receives `configuration_invalid`. The Kelvin regression pins the same document for `config profile add` and `config set tenant` with that value. Previously readable tenant values can still be read and repaired.

## Spec Change Log

## Review Triage Log

| Finding | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| Blind 1. Blank Unicode tenants reach non-execution verbs | medium | patch | The common resolver accepted U+00A0 for `modules` and `config current`. Only operation hosts need the deferral. |
| Blind 2. Profile add should retain its unsupported-option document | false | reject | The approved Code Map specifies `configuration_invalid` for non-ASCII `config profile add --tenant`. The CLI refuses the flag in both cases. ASCII values retain the existing `invalid_arguments` document. |
| Blind 3. The README profile field table applies ASCII validation after lowercasing | low | patch | The table led with “After lowercase conversion” even though writes validate the raw value. |
| Blind 4. The README can overstate tenant error precedence | low | patch | Availability and payload validation precede `ResolveTenant` in `OperationExecutor`. The README can state the order alongside the new tenant rule. |
| Blind 5. Legacy profile regression stops at the store | medium | patch | The store test proves read and repair. It does not exercise the session value supplied by a selected profile through either Head. |
| Blind 6. Public environment tenant refusal is missing from the suite | medium | patch | Declared-scope tests ignore the session value, so they would pass if the environment value were dropped. |
| Blind 7. AD-9 and AD-22 describe the previous order or leave 5.18 pending | low | patch | The architecture contains both the earlier input order and the pending upstream condition. The approved 2026-11-20 change proposal assigns AD-22 reconciliation to this story. |
| Blind 8. Sprint status and spec status differ during review | low | patch | The review stage has started. Sprint status now records `review` while the spec records `in-review`. |
| Blind 9. The F7 ledger change requires separate Story 5.11 evidence | medium | defer | Already tracked by Story 5.11's retained-deferral review. Its verifier requires a distinct owner approval bound to a committed ledger revision. This story owns the engineering resolution and leaves the approval evidence to Story 5.11. |
| Blind 10. Sample conformance was missing from the story's verification record | low | reject | The sample checks were still running when review started. The normal verification record will capture their results. |
| Edge 1. Shared settings validation changes discovery and management | medium | patch | Those verbs shared the deferral without entering scope validation. Grouped with Blind 1. |
| Edge 2. Malformed payload wins over an invalid tenant | low | patch | Core parses and validates the payload before tenant selection, as AD-9 specifies. The README wording will reflect the existing precedence. Grouped with Blind 4. |
| Verification 1. Public environment tenant can be dropped without a test failure | medium | patch | The environment-backed test only covered declared scope. Pin the exact refusal even with a permitted per-call override. Grouped with Blind 6. |
| Verification 2. No both-head legacy profile execution regression | medium | patch | Normalizing a profile value before `Select` would evade the store-only and flag-only tests. Add the selected-profile case. Grouped with Blind 5. |
| Verification 3. Profile add can replace a record with a Unicode-blank environment tenant | medium | patch | The shared presentation resolver allowed a write that previously failed during settings resolution. Grouped with Blind 1. |
| Verification 4. Profile add and set can produce different messages for U+00A0 | low | reject | The exact document parity applies to the Kelvin regression. Whitespace-only profile writes still use the existing blank-field message. Both paths use `configuration_invalid`. |
| Follow-up Blind 1. Baseline diff contains Story 5.15 | low | reject | The baseline predates the independent release commit `d8f36fe9`. The workflow uses the full baseline diff, and the release changes fall outside the tenant story's intent. |
| Follow-up Blind 2. Sprint still says in-progress | low | patch | Review began while the sprint entry still showed implementation in progress. Update the sprint entry as review advances. |
| Follow-up Blind 3. Archive checks omit the Builds pin | medium | reject | `check_archives` checks the root before creating evidence and does not check Builds. This is already open in Story 5.15. |
| Follow-up Blind 4. Release source check misses index flags | medium | reject | The root check uses Git status while the Builds check explicitly inspects index flags. This is already open in Story 5.15. |
| Follow-up Blind 5. Fresh timing hashes differ in CRLF checkouts | medium | reject | Release timing validation checks both working-tree and Git blob hashes. The verification reviewer reproduced mismatches on the independent Story 5.15 release surface. |
| Follow-up Blind 6. Historical timing test hashes checkout bytes | low | reject | The release test hashes its historical source file, whose line endings are unspecified by Git attributes. This concerns Story 5.15. |
| Follow-up Blind 7. Publication timing fields are insufficiently checked | medium | reject | The publication verifier checks the field names and status, which permits malformed field values. This concerns Story 5.15. |
| Follow-up Blind 8. Publication packaging map admits arbitrary project paths | medium | reject | The release receipt check validates project path syntax and package IDs without comparing solution membership. This concerns Story 5.15. |
| Follow-up Blind 9. Release checklist omits the fresh measurement schema | low | reject | The checklist shows the historical decision, while the release verifier accepts fresh measurements. This is already open in Story 5.15. |
| Follow-up Blind 10. Release evidence has no documented durable destination | low | reject | The release procedure leaves the location of the external evidence directory to the operator. This concerns Story 5.15. |
| Follow-up Edge 1. Earlier errors can win over tenant refusal | low | reject | Availability and initial payload validation precede `ResolveTenant`, as AD-9 and the README specify. The proposed change concerns acceptance wording in the spec. |
| Follow-up Edge 2. Sprint shows in-progress during review | low | patch | The same tracking gap as Follow-up Blind 2. |
| Follow-up Edge 3. ZIP member backslashes can be normalized on Windows | medium | reject | The release verifier checks `ZipInfo.filename`, which the Python ZIP reader normalizes on Windows. This concerns Story 5.15. |
| Follow-up Edge 4. Release source check accepts index-hidden changes | medium | reject | The root release check misses index flags. This is already open in Story 5.15. |
| Follow-up Edge 5. Publication accepts invalid timing field values | medium | reject | The release verifier checks the timing key set and status. This concerns Story 5.15. |
| Follow-up Verification 1. Bounded-read tests allow unbounded stream reads | medium | reject | The release suite passed a mutation that reads the entire stream. This concerns Story 5.15. |
| Follow-up Verification 2. Release tests miss CRLF checkout parity | medium | reject | A disposable checkout reproduced CRLF after deleting the two release attributes. This concerns Story 5.15. |
| Follow-up Verification 3. Archive tests miss the Builds pin | medium | reject | The archive entry point can run with a mismatched Builds revision. This is already open in Story 5.15. |
| Follow-up Verification 4. Fresh timing validation needs identical checkout and blob bytes | medium | reject | A clean CRLF checkout refused both hashes. This concerns Story 5.15. |
| Follow-up Verification 5. Root release source check trusts index-hidden paths | medium | reject | The release verifier reads working-tree bytes after a status-only root check. This is already open in Story 5.15. |

## Review Findings

### Code review, 2026-11-28

Scope: code-only `6738d4a4` (`src/`, `tests/`, `README.md`; 11 files, 920 lines). All four layers returned. Locations refer to HEAD `d8f36fe9`, whose only other commit is non-story Story 5.15 work.

- [x] [Review][Patch] Test that an ASCII-blank tenant (`" "`, `""`) from `--tenant` and `EVENTSTORE_TENANT` still fails CLI `send`/`query` and MCP stdio startup with the full `configuration_invalid` "Invalid tenant from …; the value cannot be blank." document, exit 2 and zero Gateway requests. Today, removing `|| Ascii.IsValid(value)` turns it into `validation_failed` at `/tenant` and lets MCP serve, and no test fails [`src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:229`]
- [x] [Review][Patch] Document that MCP stdio defers a non-ASCII whitespace-only session tenant (for example U+00A0) to `/tenant`. The server starts and discovery works, while CLI `modules`, `operations` and `describe` refuse the same setting at startup. This qualifies "Before serving, invalid settings … exit 2" [`README.md:650`]
- [x] [Review][Patch] Replace "Existing profiles that were readable before this change" with a lasting rule: stored tenants are not revalidated on read or on unrelated `config set` edits, and `config set PROFILE tenant VALUE` replaces them [`README.md:631`]
- [x] [Review][Patch] Name the code point in the legacy-tenant example. The README holds a literal U+212A that renders as valid ASCII `Kelvin`; write `\u212Aelvin` (U+212A KELVIN SIGN) [`README.md:631`]

Rejected:

- Profile tenant message says "lowercased" for a Kelvin input (`blind-hunter`): `low`. The spec requires keeping the existing `InvalidDataException` message stable, and `ProfileCommandsRejectInvalidTenantWithoutWritingAsync` pins it.
- Non-ASCII `config profile add --tenant` loses the "rerun without --tenant" guidance (`blind-hunter`): `false`. The approved Code Map specifies `configuration_invalid` there, and the in-spec triage rejected the same finding (Blind 2).
- U+00A0 session tenant is ignored for declared-scope operations while an ASCII blank still fails settings resolution (`blind-hunter`, `edge-case-hunter`, `verification-gap`): `low`. Users rarely meet it, and either fix changes existing blank-setting behavior or needs scope knowledge in `SettingsResolver`.
- Deferred U+00A0 tenant changes which invalid setting is reported first (`edge-case-hunter`): `false`. The later error is a genuine `configuration_invalid` for an invalid setting, and the README says an earlier configuration error can take precedence (`README.md:574`).
- `rotate-token --tenant <non-ASCII>` returns `invalid_arguments` while `add` returns `configuration_invalid` (`edge-case-hunter`): `low`. The flag is refused either way, the spec scopes the split to `add`, and the fix adds a branch.
- Pinned Gateway 5.6.0 still lowercases U+212A (`blind-hunter`): `false`. McpCli refuses non-ASCII public tenants before any Gateway call, so the pinned Gateway path is unreachable from McpCli. The recorded upstream SHA is required by AC1.
- `deferNonAsciiTenantValidation` overstates its effect (`blind-hunter`): `false`. Its doc comment says execution validates non-ASCII tenant text, which is accurate, and the finding names no concrete harm.
- Declared-scope parity test always enables override (`blind-hunter`): `false`. The declared branches return before `AllowTenantOverride` is read (`OperationExecutor.cs:325-343`). The CLI half (no override, Kelvin session) and `PlatformScopeConflictIsRefusedAsync` fail if the ASCII check moves first.
- Core non-ASCII theory covers only queries and has no U+00A0 row (`blind-hunter`): `false`. Commands and queries share the single `ResolveTenant` call at `OperationExecutor.cs:121`, and the CLI parity tests cover commands and U+00A0.
- `config set` Gateway assertion is trivially true (`blind-hunter`): `false`. The test still asserts the full error document, both channels and unchanged bytes. The extra assertion is harmless and the finding names no harm.
- README hides that declared scopes ignore a non-ASCII session tenant (`acceptance-auditor`): `false`. `README.md:576` states that a declared scope or fixed tenant wins over the session value, and it limits the non-ASCII rule to variable-scope operations.

### Code review pass 2, 2026-11-28

Scope: code-only `20d7a4e2..HEAD` (`src/`, `tests/`, `README.md`; 11 files, 968 lines). The scope covers `6738d4a4` and the pass-1 patch commit `aa57f198`. It excludes Story 5.15's `d8f36fe9` README hunks through a temporary index tree. All four layers returned; the verification-gap layer found no gaps. Locations refer to HEAD `aa57f198`.

- [x] [Review][Patch] Limit the U+00A0 deferral wording to `--tenant` and `EVENTSTORE_TENANT`. A selected profile whose `tenant` is U+00A0 fails during profile reading (`ProfileStore.ValidateProfile`, "A profile token, tenant, or actor cannot be blank."). The built CLI's `query` and `mcp --transport stdio` both exit 2 with `configuration_invalid` before serving. The README's "even when the value contains only whitespace" and "MCP stdio defers validation of a session tenant made up entirely of whitespace…" cover every session source [`README.md:594`, `README.md:668`]
- [x] [Review][Patch] Correct the `config set` value help. "A lowercased tenant must be 1–64 ASCII letters…" implies validation after lowercasing, which would admit `\u212Aelvin`. State that the supplied tenant must be ASCII and that uppercase is lowercased, matching the pass-1 README field-table fix. The stable `InvalidTenantMessage` stays unchanged [`src/Hexalith.McpCli/Cli/CliRunner.cs:746`]
- [x] [Review][Defer] Agent-instruction tenant policy omits the ASCII check before lowercasing [`AGENTS.md:85`] — deferred: the fix edits the three byte-identical agent-instruction files. Tracked under the Story 5.18 heading in `../../../deferred-work.md`.

Rejected:

- MCP `tenant` parameter descriptions omit the ASCII rule (`blind-hunter`): `low`. The descriptions state no part of the tenant pattern, and the refusal carries the pattern message.
- The refusal does not name the offending source or the session value behind a valid per-call tenant (`blind-hunter`): `low`. The frozen I/O matrix fixes the message `The tenant does not match the Gateway tenant pattern.` at `/tenant`, so the fix edits the spec.
- Breaking change not flagged with `!` or `BREAKING CHANGE` (`blind-hunter`): `low`. Both story commits are on `origin/main`, so the fix rewrites published history. The spec types the story as a bugfix that reverses the accepted F7 limitation, and `README.md:649` documents repair through `config set PROFILE tenant VALUE`.
- The README omits the ASCII-blank counterpart (`blind-hunter`): `low`. The ASCII-blank `configuration_invalid` behavior predates this story, and `README.md:668` already says invalid settings fail before serving.
- Rewritten Core declared-scope tests drop the valid-ASCII-session rows (`blind-hunter`): `false`. `QueryUsesDeclaredPlatformScopeAsync` (`tests/Hexalith.McpCli.Cli.Tests/PlatformScopeCommandTests.cs:64`) passes `--tenant session-tenant` and asserts `platform:routing` on the wire. The MCP `PlatformScopeProtocolTests` and the fixed-tenant executor tests also cover ASCII sessions.
- Deferral tests skip a selected-profile U+00A0 source and other management verbs (`blind-hunter`): `false`. Profile reading never defers. It refuses a whitespace-only tenant for every verb, which the parent reproduced on the built CLI and MCP. The remaining verbs share the resolver path that `NonExecutionVerbsRejectUnicodeWhitespaceTenantAsync` pins.
- `config profile add` checks non-ASCII `--tenant` before other flag refusals, and U+00A0 gets `configuration_invalid` (`blind-hunter`): `low`. The approved Code Map assigns `configuration_invalid` to non-ASCII input, the flag is refused either way, and reordering adds branches.
- The internal `Resolve` overload lacks `<param>` docs and a direct Core test (`blind-hunter`): `low`. The overload is internal, the warnings-as-errors build passes, and the CLI and MCP end-to-end tests fail when the condition is removed (pass 1 and the acceptance auditor confirmed this).
- ASCII check duplicated in three places, with no ledger row for adopting the upstream canonicalizer (`blind-hunter`): `low`. Each copy is a single `Ascii.IsValid` call before the shared `RoutingResolver.IsTenantDomain`. The reviewer names no caller that diverges.
- `rotate-token --tenant <non-ASCII>` returns `invalid_arguments` (`edge-case-hunter`): `low`. Pass 1 rejected this already.
- `config set tenant` U+00A0 returns the blank-field message (`edge-case-hunter`): `low`. Pass 1 rejected this already (Verification 4).
- Sprint status still says `review` while the spec says `done` (`acceptance-auditor`): `low`. The review workflow sets both statuses at the end of this pass.
- U+00A0 session ignored on declared-scope operations while an ASCII blank fails (`acceptance-auditor`): `low`. Pass 1 rejected this already, and the Code Map authorizes the deferral.

### Code review pass 3, 2026-11-28

Scope: code-only `20d7a4e2..` working tree (`src/`, `tests/`, `README.md`; 11 files, 977 lines). It covers `6738d4a4`, `aa57f198` and the uncommitted pass-2 patches. It excludes Story 5.15's README hunks and another session's uncommitted edits. All four layers returned.

- [x] [Review][Patch] Say that `config set` stores the tenant as supplied. The pass-2 help text "uppercase ASCII letters are lowercased" implies that the stored value is lowercased. `LegacyProfileTenantIsRefusedUntilRepairedAsync` stores `KeLvIn` verbatim, and the README field table says "The profile retains the supplied spelling." Only the executor lowercases when a request is sent [`src/Hexalith.McpCli/Cli/CliRunner.cs:746`]
- [x] [Review][Patch] Replace "selected profile" with "any profile in the profile file" in the pass-2 README sentences. `ProfileStore.Read()` validates every stored profile. A file whose unselected profile has a blank tenant made `--tenant acme modules` on the built CLI exit 2 with `configuration_invalid` ("Invalid mcpcli profile file: A profile token, tenant, or actor cannot be blank.") [`README.md:594`, `README.md:668`]
- [x] [Review][Patch] Add a both-head regression for the documented precedence. With tenant `\u212Aelvin` or `\u00A0`, `--read-only` on a command must still return the full `read_only` document, and an invalid payload (`{`) on a command or query must still return its payload document rather than `/tenant`, with zero Gateway requests. No current test combines a tenant violation with read-only mode or a payload error, so moving `ResolveTenant` ahead of `availability.ReasonFor` or payload parsing passes the suite [`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:88-125`, `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs`]
- [x] [Review][Patch] Make the `deferNonAsciiTenantValidation` parameter doc state that MCP hosts always defer. The code passes `deferNonAsciiTenantValidation || mcp`, while the doc describes only a CLI operation [`src/Hexalith.McpCli/Hosting/HostFactory.cs:27`]

Rejected:

- `InvalidTenantMessage` still says "A lowercased profile tenant…" for a Kelvin input (`blind-hunter`): `low`. The Code Map requires the message to stay stable, and `ProfileStoreTests` and `ConfigCommandTests` pin it. Pass 1 rejected this already.
- The README field-table tenant row is redundant and does not mention send-time lowercasing (`blind-hunter`): `low`. The row is accurate. Send-time lowercasing is documented at `README.md:594`.
- `ResolveTenant` lost its AD-22 rationale comment (`blind-hunter`): `false`. `NonAsciiPublicTenantFailsBeforeOverrideAsync` and the both-head parity tests fail if lowercasing moves ahead of the ASCII check, so a refactor that reverses the order cannot pass silently.
- README:668 lists only three CLI verbs that refuse U+00A0 (`blind-hunter`): `low`. The sentence is accurate and claims no completeness. `README.md:594` covers the CLI `send`/`query` deferral.
- "The server starts and discovery works" has no automated test (`blind-hunter`): `false`. The MCP session rows of `UnicodeWhitespaceEnvironmentTenantIsRefusedAsync` need a serving host to reach the `/tenant` refusal, and removing `|| mcp` fails them. Discovery tools do not read the tenant.
- No warning identifies an unusable legacy tenant before first use (`blind-hunter`): `low`. This is new surface. The refusal is immediate, and `config set PROFILE tenant VALUE` repairs it.
- README tenant paragraph is long and "They" is ambiguous (`blind-hunter`): `low`. Style only; the subject is both heads, as the preceding sentence states.
- New theories lack `<param>` docs (`blind-hunter`): `low`. The file is inconsistent on this, the warnings-as-errors build passes, and the parameters are self-describing.

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- expected: exit 0, zero warnings.
- `dotnet test tests/Hexalith.McpCli.Core.Tests --no-build --configuration Release` -- expected: all pass.
- `dotnet test tests/Hexalith.McpCli.Cli.Tests --no-build --configuration Release` -- expected: all pass.
- `dotnet test tests/Hexalith.McpCli.Mcp.Tests --no-build --configuration Release` -- expected: all pass.
- `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` -- expected: all pass.
- `python3 references/Hexalith.Builds/check.py` -- expected: exit 0.
- `bash tools/conformance-vectors/v1/run-sample-validation.sh Release` and `bash tools/conformance-vectors/v1/run-sample-loopback.sh` -- expected: sample validation, both-head replay, and packaged process fixture pass. Restore `Hexalith.McpCli.slnx` afterwards.

**Results (2026-11-28):**

- The post-review Release build passed with zero warnings and errors. The Builds checker passed the ownership guard and all six ordinary suites in a clean Story 5.18 snapshot with the required direct dependencies at their committed pins.
- Core passed 973 tests, CLI passed 756, MCP passed 107, Manifest passed 435, Abstractions passed 20, and Analyzers passed 19. The total was 2,310 passed, zero failed, and 15 existing platform and opt-in skips.
- All 36 focused parity tests and 10 focused configuration tests passed. Together with `PlatformScopeTests` and `ProfileStoreTests`, these cover every matrix row. Both heads reject environment and selected legacy profile tenants with zero Gateway calls. After CLI repair, both heads route to the lowercase ASCII tenant. The built CLI and stdio MCP also verified the Kelvin refusal, ASCII blank error handling, Unicode whitespace routing, and existing payload error precedence.
- Sample validation passed 207 tests and validated all three sample vectors.
- Sample loopback passed all three vectors and the packaged process fixture, including combined-catalog replay and rejection diagnostics. The post-loopback solution restore passed.

**Review follow-up (2026-11-28):**

- The four new regression rows passed. Removing the ASCII check in a disposable copy made all four fail. The built CLI also passed all 12 combinations of empty or single-space values, flag or environment input, and CLI `send`, CLI `query`, or MCP stdio startup.
- With U+00A0 from the flag or environment, the built CLI refused `modules`, `operations`, and `describe`. MCP stdio initialized and returned module discovery before a variable-scope query failed at `/tenant`. The CLI also preserved a legacy U+212A tenant during an actor edit and replaced it on an explicit tenant edit.
- The Release build passed with zero compiler warnings. `python3 references/Hexalith.Builds/check.py` passed in a disposable committed snapshot of the product changes, with 2,314 tests passed and 15 existing platform or opt-in skips. The checker reported the existing README length advisory.
- Sample validation passed 207 tests and all three vectors. Sample loopback passed both-head replay, the packaged process fixture, combined-catalog replay, and rejection diagnostics. The final solution restore passed.

**Review pass 2 follow-up (2026-11-28):**

- Both pass-2 patches are applied. The README limits the U+00A0 deferral to `--tenant` and `EVENTSTORE_TENANT`. It also says that a selected profile storing such a tenant fails before serving. The `config set` value help no longer implies that validation follows lowercasing.
- The Release build passed with zero warnings. CLI tests passed: 760, with 11 existing skips and 0 failures. The built `config set --help` shows the new text. With `MCPCLI_HOME` set to a temporary directory, a profile whose tenant is U+00A0 made `modules`, `config current`, `send` and `mcp --transport stdio` exit 2 with `configuration_invalid` ("Invalid mcpcli profile file: A profile token, tenant, or actor cannot be blank.").

**Review pass 3 follow-up (2026-11-28):**

- All four pass-3 patches are applied:
  - The `config set` value help now says "The profile keeps the supplied spelling; requests use its lowercase form."
  - The README sentences name "any profile in the profile file".
  - The `HostFactory` parameter doc says that MCP hosts always defer.
  - The precedence regression is `EarlierFailuresPrecedeNonAsciiTenantAsync` (Core) plus `EarlierFailuresPrecedeNonAsciiTenantRefusalAsync` (CLI and MCP). MCP does not register `send_command` in read-only mode, and the CLI refuses read-only commands before execution, so the executor's read-only order is pinned in Core.
- Mutants were run in a disposable copy. Moving `ResolveTenant` ahead of `availability.ReasonFor` failed both new Core rows and all four new CLI rows, and so did moving it ahead of payload parsing. `RestrictedNamesCannotBeDiscoveredOrAuthorizedByConfirmAsync` also failed in the copy, unmutated as well, because the copy omitted `_bmad-output/`.
- The Release build passed with zero warnings. Suites with `MCPCLI_HOME` set to a temporary directory:
  - Core: 975 passed, 4 skipped.
  - CLI: 764 passed, 11 skipped.
  - MCP: 107 passed.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R7 (FR-15), R8 (FR-16).

As an operator, I need my public tenant selection to have the same meaning in McpCli and EventStore. The EventStore owner leads, followed by McpCli, under `epic-4-retro-item-9-ascii-tenant-input`.

- Land and identify the upstream canonicalizer change, then mirror the check before invariant lowercasing of public tenant input used for selection or comparison. Preserve valid uppercase ASCII, reserved-tenant refusal, declared platform and fixed scopes, and the existing per-call override rules.
- Update the F7 compatibility test with the upstream revision recorded. Exercise session and per-call inputs through both heads as applicable. A non-ASCII alias must fail at `/tenant` with zero Gateway calls. Exercise ordinary uppercase ASCII and the declared-scope and override controls as positive regressions.
