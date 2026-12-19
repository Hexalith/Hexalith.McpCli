---
id: 8
type: bug
title: "Return InvalidParams for malformed MCP tool calls"
invariants: []
context:
  - _bmad-output/initiative-mcpcli/initiative-mcpcli.md
  - _bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/epic-agents-can-use-one-generic-mcp-server-retrospective.md
  - _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
  - README.md
after: []
refined: true
hitl: false
risk: medium
severity: P2
---

# Return InvalidParams for malformed MCP tool calls

## Description

Clients receive internal errors for non-object `tools/call` parameters. Argument names that differ only by case can reach the tool together. Both inputs must fail before binding so clients can correct the request and continue the session.

## Reproduction

1. Start the Release build of `hexalith mcp --transport stdio` offline with an empty, isolated `MCPCLI_HOME`. Initialize protocol `2025-06-18` and send `notifications/initialized`.
2. Send raw JSON-RPC `tools/call` requests with distinct IDs. Use `[]` and then `42` as the entire `params` value.
3. Call `run_query` with `operation` set to `sample.get-item` and `payload` set to the string `"{}"`. Add each pair below separately to the top-level tool arguments.
4. Call `list_modules` on the same connection and close stdin.

Observed on Linux at `1420ed10` with ModelContextProtocol 2.4.0 on 2026-12-19. Both non-object requests logged `System.Text.Json.JsonException` on stderr. The response for ID 2 was `{"error":{"code":-32603,"message":"An error occurred."},"id":2,"jsonrpc":"2.0"}`. The follow-up succeeded and the process exited 0.

## Cause Hypothesis

The incoming validation filter appears to handle only object parameters. Its name checks cover specific query aliases but may miss other keys the SDK compares without regard to case.

## Acceptance Criteria

- **BUG-01 — Envelope** IF `tools/call` receives non-object `params`, THEN the MCP server shall return JSON-RPC `InvalidParams` before binding.
- **BUG-02 — Collisions** IF two top-level argument names collide under the SDK’s case-insensitive comparison, THEN the MCP server shall return `InvalidParams` before binding.
- **BUG-03 — Paging** WHEN a paging alias accompanies its canonical key, the server shall retain the existing exact-name diagnostic.
- **BUG-04 — Isolation** WHEN rejecting either malformed input, the server shall make zero Gateway requests.
- **BUG-05 — Output** WHEN rejecting a call, the server shall write exactly one JSON-RPC error with the original request ID to stdout.
- **BUG-06 — Diagnostics** WHEN rejecting a call, the server shall keep exception details and stack traces off stderr.
- **BUG-07 — Recovery** WHEN the client calls `list_modules` after rejection, the server shall serve the request on the same connection.
- **BUG-08 — Regression** WHEN the stdio suite runs, raw requests shall exercise the matrix below against the supported protocol flows.
- **BUG-09 — No-change proof** IF the current build already passes every case, THEN the maintainer shall record the revision and supporting results here in lieu of changes.

## Verification

| Input | Observed on the offline build | Required result |
| --- | --- | --- |
| `params` is `[]` or `42` | Internal error `-32603` | `-32602` for each |
| Add `Operation` with the same value as `operation` | Tool result `unknown_operation` | `-32602` |
| Add `x: 1` and `X: 2` in either order | Tool result `unknown_operation` | `-32602` |
| Add `pageSize: 25` and `PageSize: 25`, or `offset: 0` and `Offset: 0` | Already `-32602` | Preserve `Use the exact paging argument name '<name>'.` with the canonical name |
| Remove the colliding key, retain the unknown operation | Tool result `unknown_operation` | Preserve the structured tool error |

Verify the complete response, including message, code, ID and absence of a tool result for each rejection. Capture both channels, allowing normal server logs on stderr. Use a counting loopback Gateway with a known operation to prove zero requests during rejection, separately from the valid follow-up. Exercise collisions under both initialization and discovery with the required metadata. Use the initialized session for non-object parameters, which cannot carry discovery metadata. Confirm the new failing cases distinguish the original build from the corrected build.

## References

- action — _bmad-output/initiative-mcpcli/initiative-mcpcli.md, Notes and R10–R11
- retrospective — _bmad-output/initiative-mcpcli/tickets/epic-agents-can-use-one-generic-mcp-server/epic-agents-can-use-one-generic-mcp-server-retrospective.md, F2 and action item 2
- architecture — _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md, AD-12
- contract — README.md, Execution, configuration, and MCP

## Notes

- Decision (2026-12-19) — Owner approved this standalone scope for build. The defect affects every module using stdio. Clients can avoid it with well-formed requests, so risk is medium and severity is P2.
- Preserve the five generic tools, valid calls, nested payload semantics and existing alias diagnostics. Document the rejection behavior in the README. No Folders dependency.
