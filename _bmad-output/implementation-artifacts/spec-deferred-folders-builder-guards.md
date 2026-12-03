---
title: 'Harden pinned source parsing for the Folders inventory builder'
type: 'bugfix'
created: '2026-12-04'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Folders inventory builder can silently overwrite some duplicate source declarations and uses first-match or fixed-line anchors that may misidentify evidence when re-pinned. Several existing source-grammar refusals lack direct tests.

**Approach:** Reject ambiguous source identities, resolve prose anchors from historical source bytes, and bind each drift field to a unique occurrence in its generated model. Exercise the grammar refusals and prove that the historical approved inventory still regenerates byte for byte. Keep publication, labels and the K12 successor decision outside this change.

</frozen-after-approval>

## Implementation Notes

- The builder rejects duplicate declaration IDs, MCP resource identities and MCP client links instead of replacing their earlier entries. It also rejects duplicate file-removal registrations and a parsed upload leaf that would otherwise be replaced by the file-removal leaf.
- The source and route links in prose now resolve from the immutable Folders pin and McpCli baseline. Generated-client drift links point to unique attributes in their named model blocks. An attribute in a neighboring model does not satisfy the check.
- Six focused tests exercise the grammar and duplicate refusals, relocated or missing prose links, generated model boundaries, and missing or duplicate README sections and labels. Eight isolated guard-removal controls failed at the expected assertions.
- The complete historical verifier suite passed all 109 tests using `run-with-temp python3 -B -I _bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py -q`.
- The historical candidate regenerates with SHA-256 `54a6f61d4f0d83876d8113c7c9d8775dc73190ecdbd8a3beb34cda10946d6407`. Both approved-completion verifiers pass and still report the observation that the current owner README differs from the delivered candidate.
- The guard implementation leaves the exact-byte Story 5.11 audit entry, approved inventories, approval receipts and delivered labels untouched. Delivery with a separately approved K12 successor remains open.
- After addressing the review findings below, all 110 historical verifier tests passed in 238.533 seconds. All seven focused builder tests and both approved-completion verifiers passed on the same final code. The approved candidate still regenerates with the same SHA-256.

## Review Triage Log

- Medium, patched. Count active file-removal registrations by token pattern instead of exact spacing. A differently spaced duplicate on the same line is refused, while a comment is not counted as a registration.
- Medium, patched. Match the generated attribute prefix in C# code and read its property literal at the same offset in the published source. A property reference in a block comment or raw string cannot stand in for the attribute. An explanatory comment does not hide a genuine attribute or make it a duplicate.
- Medium, patched. Resolve the MCP registration against code with comments and literals masked. The fluent call must exist in the source, and masking preserves the original line numbers for all evidence.
