---
title: Validate Gateway query paging in both heads
ticket: 22
type: bugfix
status: done
---

# Validate Gateway query paging in both heads

The v6 sprint tracker records `done`, but no matching build record was found. This is a tracking-only reconstruction, not new implementation evidence. No baseline is asserted.


## Migrated v6 epic acceptance and intent

Epic requirement trace: R4 (FR-11), R9 (FR-17).

As a caller, I need a successful Query to return paging that matches the advertised schema, so I can use the result from either head. McpCli owns Core, the CLI and MCP fixtures. McpCli and EventStore own the response boundary that retains the HTTP status. [AD-5, AD-12 and AD-20](../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md)

- Omit `paging` when metadata or paging is absent or null. For a present object, require a positive decoded integer `pageSize`, including valid values above the request limit of 200. Accept the Gateway client's supported signed and zero-padded numeric strings. Omit null optional members, preserve zero offsets and counts and preserve `hasMore: false`. Check that counts and offsets are nonnegative, a supplied `nextCursor` is nonempty and a supplied `hasMore` is boolean.
- Return one §G `gateway_error` with the actual HTTP status and bounded detail if decoding fails or the decoded object is invalid. Exercise an empty object and missing, zero and negative page sizes on a 2xx response. Each invocation sends one Query. The CLI exits 2 and MCP sets `isError: true`.
- Correct the packaged loopback fixture. For each success and refusal, compare actual CLI JSON with MCP structured content and validate both against the output schema advertised by that MCP session. [Normative result fields](../../../prd-mcpcli-2026-09-21/addendum.md)
