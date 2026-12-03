---
title: 'Report the profile reader size limit at its exact byte boundary'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** An oversized profile is refused on read, but the diagnostic does not tell the operator the enforced byte limit and the first rejected byte is not tested on the reader path.

**Approach:** Render the shared `MaximumFileBytes` value in the profile reader diagnostic, independent of locale. Prove a valid profile at 1,048,576 bytes stays readable and that an otherwise valid 1,048,577-byte document is rejected without mutation. Preserve the CLI error code, exit status, and output channels, and document the message using the existing README profile limit guidance.

</frozen-after-approval>

## Implementation Notes

- `ProfileStore.Read()` names the existing `MaximumFileBytes` value using invariant digit grouping. The inclusive size check and the profile read path are unchanged.
- The Core test supplies a valid v2 profile with a multibyte HTTPS path, padded to the limit with valid JSON whitespace. Appending one space produces 1,048,577 bytes but only 1,048,576 characters. The exact-limit profile still resolves its saved selection and connection, the next byte produces the invariant diagnostic even under a different grouping separator, and neither read changes the file or creates a new entry.
- The CLI test checks the full successful `config profile list` document at the exact limit. For a larger profile it checks all three failures with exit 2 and the full JSON document, stdout with empty stderr for `config profile list` and `config current`, and stderr with empty stdout for `mcp --transport stdio`. The resolution path retains its existing `Invalid mcpcli profile file:` prefix. Each read leaves the profile bytes unchanged.
- A built CLI process with an isolated `MCPCLI_HOME` reproduced those three failures and the exact-limit success. Replacing the oversized file with a valid private copy restored successful listing. The built process verified the file bytes and Unix mode `0600` after each invocation.
- Private Release builds of the Core and CLI test projects completed with no warnings or errors. `ProfileStoreTests` ran 103 cases with no failures and four Windows-only skips. The CLI boundary test passed. Both regressions failed with the old diagnostic in the disposable checkout. Disabling only the reader guard made the Core regression fail because the oversized document was accepted.

## Review Triage Log

- Medium, patched: a multibyte boundary fixture distinguishes UTF-8 bytes from decoded characters.
- Low, patched: the exact-limit CLI success checks the complete profile list result, not just the exit code.
- Medium, patched: test the settings-resolution path and both CLI and MCP stdio output channels for the same oversized file.
- Low, patched: distinguish normal write-limit remediation from restoring an already oversized profile. The built CLI confirmed the retry after restoration.
