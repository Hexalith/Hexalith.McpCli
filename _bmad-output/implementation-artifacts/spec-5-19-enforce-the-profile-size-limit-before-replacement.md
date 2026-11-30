---
title: '5.19 Enforce the profile size limit before replacement'
type: 'bugfix'
created: '2026-11-30'
status: 'done'
baseline_commit: '6052804a2859c0b4b69795ffb94778d63d1f0c4a'
route: 'oneshot'
review_loop_iteration: 0
story_key: '5-19-enforce-the-profile-size-limit-before-replacement'
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

A profile mutation can publish a file the next invocation refuses to read. Apply the reader's inclusive 1,048,576-byte limit to the completed UTF-8 JSON, including escaping, before the locked transaction replaces the profile file.

Given a creation or update that serializes to exactly 1,048,576 bytes, when it is committed, then a fresh store opens it with the expected contents and private permissions. Given the same operation one byte over the limit, when it is refused, then the CLI reports an actionable `configuration_invalid` on stdout with exit 2 and empty stderr. The transaction removes its staging file. A fresh store sees the original bytes, active profile and permissions after a refused update, or an empty store after a refused creation. Exercise escaped Unicode values and cover Unix modes and Windows ACLs in the regression tests.

</frozen-after-approval>

## Implementation Notes

- The reader and writer share one byte limit. The writer measures the flushed staging file through its open handle and checks the length after the existing path and cancellation checks. Overflow uses the transaction's existing cleanup and the CLI's existing configuration error handling.
- Core tests exercise fresh creation and selected updates with escaped Unicode at the boundary. They reopen the store after success and refusal, check staging cleanup, and assert Unix modes or Windows ACLs. The CLI test checks the full noninteractive error document and output channels. Interactive token entry still writes its prompt to stderr before the transaction.
- Windows runs the full Core and CLI suites in the existing product lane. The ACL assertions were compiled and await execution on Windows.

## Review Triage Log

- Medium, patched. The CLI test now expects the full indented error document from the normal result serializer.
- Low, rejected. An OS write or flush failure can occur before completed UTF-8 output exists. It retains the existing I/O error behavior.
- Low, clarified. A pseudo-terminal check confirmed that interactive token rotation emits its existing prompt on stderr and the overflow document on stdout. The empty stderr check covers noninteractive entry.
- Low, rejected. Existing files already above the read limit remain outside the scope of the write guard. The retry guidance applies after refusing to replace a readable file.
- Low, verified. The built CLI exercised both fresh-creation boundary cases using synthetic escaped URL and token values. Core retains the portable creation regression.
- Low, patched. The refreshed epic context explicitly retains AD-23's discovery and submission restrictions.


## Verification

- Solution restore and Release build with warnings as errors passed. The six ordinary Linux suites passed 2,379 tests with 16 existing skips.
- The built Linux CLI accepted exactly 1,048,576 bytes and refused 1,048,577 bytes through fresh creation, add and replace, rotate-token through stdin, set, use, clear and remove. Fresh processes reopened every resulting store.
- Removing the guard in a disposable copy made both Core boundary tests and the CLI response regression fail.
- Sample validation passed 231 tests and all three vectors. Sample loopback passed both heads, the packaged process fixture and its rejection checks.
