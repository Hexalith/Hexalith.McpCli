---
title: Validate Gateway command acknowledgments
ticket: 17
type: bugfix
status: done
---

# Validate Gateway command acknowledgments

The v6 sprint tracker records `done`, but no matching build record was found. This is a tracking-only reconstruction, not new implementation evidence. No baseline is asserted.


## Migrated v6 epic acceptance and intent

Epic requirement trace: R4 (FR-11), R9 (FR-17).

As a caller, I need a trackable identifier when either head reports an accepted Command. McpCli Core owns the mapping. This follows FR-17 and the Story 2.7 deferred acknowledgment decision.

- Retain the submitted canonical identifier when the Gateway omits its message ID or returns null. Return a valid canonical Gateway ID when supplied, including a valid ID different from the submitted one.
- Treat a present empty, whitespace or noncanonical ID on HTTP success as a malformed acknowledgment. Return a stable `gateway_error` with the submitted correlation ID and communicate that submission may have succeeded. Preserve the actual HTTP status if the client exposes it.
- Exercise all cases through CLI and MCP against a loopback Gateway. Check result schema, CLI exit and MCP error status, correlation and exactly one submission in every case.
