---
title: Return InvalidParams for malformed MCP tool calls
type: bugfix
ticket: 8
created: '2026-12-19'
status: built
baseline_revision: 'af647e3ebd44acc3eb52f9b613198d670372dd0b'
route: oneshot
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - _bmad-output/initiative-mcpcli/initiative-mcpcli.md
  - _bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/epic-agents-can-use-one-generic-mcp-server-retrospective.md
  - _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
  - README.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** R10 and R11 cover protocol channels and binding failures. Standalone bug 8 specifies BUG-01 through BUG-09.

The stdio server lets malformed calls reach SDK binding, producing internal errors or ambiguous tool arguments. Reject non-object `tools/call` params and case-insensitive collisions among top-level argument names before dispatch. Preserve exact paging diagnostics, valid calls, nested data, the five tools and structured unknown-operation errors.

When a call fails these checks, return exactly one JSON-RPC InvalidParams error with its request ID, make zero Gateway requests and emit no exception details on stderr. Serve the next `list_modules` on the same connection. Exercise the raw matrix under initialization and discovery with per-request metadata, using initialization for non-object params. Record a no-change result only if the baseline already passes every case. Document the contract in README.md. Leave Epic 6 untouched.

</frozen-after-approval>

## Implementation Notes

The existing incoming filter and child process fixture support a small change in three files. Reuse ScriptedGateway to count metadata reads as well as submissions. Compare complete raw error objects before checking the valid follow-up separately.

At the baseline revision, the Release host returned `-32603` and logged `JsonException` for `[]` and `42`. Both versions returned `unknown_operation` for `operation` plus `Operation` and both orderings of `x` plus `X`. Both new raw tests failed on the original filter. BUG-09 therefore requires a fix.

`McpCliMcpServiceCollectionExtensions.cs` now validates the envelope before dispatch and reuses the schema input as a JsonElement. Enumeration retains even identical keys that JsonObject indexing would reject before the filter could classify them. Query alias diagnostics take precedence over the generic collision error.

`McpStdioProcessTests.cs` exercises both flows against a loopback catalog limited to the sample fixture, including a known query with valid payload. It checks the complete errors, stdout through EOF, stderr, zero traffic until recovery, and a single catalog GET for recovery. `README.md` describes the rejection and recovery rules.

## Plan Change Log

## Review Triage Log

Quick review found no issues and deferred no work.

## Verification

Run in a disposable copy under `run-with-temp`.

- `dotnet restore Hexalith.McpCli.slnx` and `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror`.
- Compare raw stdio regressions before and after the filter change. Check the shipped Release host offline.
- Run `dotnet test tests/Hexalith.McpCli.<Project>.Tests --no-build --configuration Release` individually for Abstractions, Analyzers, Core, Manifest, Cli and Mcp.

Release validation on Linux passed with zero build warnings or errors. The six ordinary suites passed 2,915 tests with zero failures and 28 platform, permission or benchmark skips. Both raw regression cases passed. The offline Release CLI returned the expected errors for all five tools in both protocol flows and recovered on each connection. The initialized flow also rejected arrays, numbers, strings, booleans and null. Neither run logged an exception or stack trace.

## Code Review

### 2026-12-20

**Code review complete.** 0 `decision-needed` (1 resolved to `patch`), 5 `patch`, 0 `defer`, 3 rejected.

- [x] [Review][Patch] Duplicate exact or case-colliding keys in `tools/call` `params` return `-32603` instead of `-32602` [src/Hexalith.McpCli.Mcp/McpCliMcpServiceCollectionExtensions.cs:70]
- [x] [Review][Patch] Exact-case duplicate canonical key guard and query collision matrix coverage gap [tests/Hexalith.McpCli.Cli.Tests/McpStdioProcessTests.cs:190]
- [x] [Review][Patch] Explicit JSON `"arguments": null` coerces to `{}` on `list_modules` (resolved from decision: Option 1 — reject explicit `null` with `-32602`, keep omitted `arguments` valid) [src/Hexalith.McpCli.Mcp/McpCliMcpServiceCollectionExtensions.cs:77]
- [x] [Review][Patch] Regression test coverage gaps (`pageSize`/`offset: null`, omitted `params`, non-object `arguments`, all five tools, nested `payload`/`extensions`, immediate post-rejection recovery, string ID, `StdioToken` privacy) [tests/Hexalith.McpCli.Cli.Tests/McpStdioProcessTests.cs:132]
- [x] [Review][Patch] Clarify `README.md` rejection contract (ordinal comparison, `params` uniqueness, explicit `arguments: null`, exact duplicates, and diagnostic precedence) [README.md:713]

#### Rejected
- R5 (`edge-case-hunter`, `false`): Non-ASCII `OrdinalIgnoreCase` equivalents (`offſet`, `pageſize`, `ſurface`) do not match ASCII under .NET 11.0.101 `StringComparison.OrdinalIgnoreCase` (0 matches across BMP).
- R6 (`edge-case-hunter`, `low`): Reordering `ValidateQueryArgumentNames` before `required` affects only doubly-malformed calls; both emit `-32602` with zero Gateway requests.
- R14 (`blind-hunter`, `low`): `1420ed10` is the pre-squash commit of PR #19 (`af647e3e` on `origin/main`); `"Both versions"` wording in plan notes is harmless prose.
