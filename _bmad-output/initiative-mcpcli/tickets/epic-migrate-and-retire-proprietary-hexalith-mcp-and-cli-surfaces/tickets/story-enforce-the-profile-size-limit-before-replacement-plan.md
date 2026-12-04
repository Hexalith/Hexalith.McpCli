---
title: '5.19 Enforce the profile size limit before replacement'
type: bugfix
created: '2026-11-30'
status: done
baseline_commit: '6052804a2859c0b4b69795ffb94778d63d1f0c4a'
route: 'oneshot'
review_loop_iteration: 0
story_key: '5-19-enforce-the-profile-size-limit-before-replacement'
context: []
ticket: 19
baseline_revision: 6052804a2859c0b4b69795ffb94778d63d1f0c4a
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

### Review Findings

#### Code review, 2026-11-30

Scope: `6052804a2859c0b4b69795ffb94778d63d1f0c4a..c2d214ff435bebbeea6104d07e3644b91663eba4` (9 files, +203/-15). All four layers (`blind-hunter`, `edge-case-hunter`, `verification-gap`, `acceptance-auditor`) returned.

- [x] [Review][Patch] Bound staging writes and skip `fsync` when serialized profile exceeds `ProfileStore.MaximumFileBytes` (`blind-hunter+edge-case-hunter`, `medium`): `Apply` writes unbounded JSON with `FileOptions.WriteThrough` and calls `temporary.Flush(flushToDisk: true)` before checking `serializedLength > ProfileStore.MaximumFileBytes`, allowing huge payloads to exhaust disk/quota (`IOException` -> `internal_error` instead of `configuration_invalid`) and forcing a durable disk sync on doomed staging files. Wrap `temporary` in an internal bounded stream that aborts once exceeded, skips `Flush(flushToDisk: true)` on overflow, and preserves `RejectNonRegularFile` -> `cancellationToken.ThrowIfCancellationRequested()` -> `InvalidDataException` precedence [`src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:44-57`]
- [x] [Review][Patch] Assert private permissions on the committed exact-limit update and verify non-default permission preservation on refused update (`acceptance-auditor+blind-hunter`, `medium`): `ProfileUpdateEnforcesSerializedByteLimit` never asserts `AssertPrivateAcl` (Windows) or `UnixFileMode.UserRead | UnixFileMode.UserWrite` (Unix) after committing the 1,048,576-byte update, and comparing default private permissions before/after refusal cannot catch a premature `RestrictFile` reset. Assert private permissions after the exact-limit update, alter permissions before the refused 1,048,577-byte update (matching `ProfileTransactionCanCancelBeforeReplacement`), and confirm a follow-up valid mutation commits cleanly [`tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:305-320`]
- [x] [Review][Patch] Add automated CLI boundary coverage for fresh creation and exact-limit acceptance (`acceptance-auditor+blind-hunter`, `medium`): `ConfigCommandTests` covers only refused `config set` on an existing 1,048,576-byte file. Add an in-process CLI test covering `config profile add` at 1,048,577 bytes (exit 2, exact `configuration_invalid` stdout JSON, empty stderr, no file created, empty reopened store, no `.tmp-*` left) and 1,048,576 bytes (exit 0, reopened by a fresh `ProfileStore`) [`tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:2318-2354`]
- [x] [Review][Patch] Assert exact `InvalidDataException.Message` in both Core boundary tests and isolate `sizingStore` in its own directory (`blind-hunter`, `medium`): both `ProfileCreationEnforcesSerializedByteLimit` (`:261`) and `ProfileUpdateEnforcesSerializedByteLimit` (`:313`) discard the exception message, and writing `sizing.json` into the same `directory` pre-creates the target directory before fresh creation runs [`tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:255-266`, `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:313`]
- [x] [Review][Patch] Clarify initial-creation refusal and shared read/write limit in `README.md` (`blind-hunter`, `low`): update line 685 so it notes that a refused initial creation creates no profile file (matching `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:142`) and that reads enforce the same 1,048,576-byte limit [`README.md:685`]
- [x] [Review][Defer] Restore active Epic 5 constraints and cross-story dependencies dropped by the `../../../archive-v6/epic-5-context.md` rewrite [`_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md:4-60`] — deferred: fix edits an agent-context file (`../../../archive-v6/epic-5-context.md`); tracked under the Story 5.19 heading in `../../../deferred-work.md`.
- [x] [Review][Defer] Add a reader-side 1,048,577-byte boundary test and align the reader's size-limit message [`src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:94-97`] — deferred: pre-existing issue not caused by Story 5.19; tracked under the Story 5.19 heading in `../../../deferred-work.md`.

Rejected:

- Spec frontmatter marks story `done` while `../../../archive-v6/sprint-status.yaml` marks `review` and Windows ACL tests remain unexecuted (`acceptance-auditor`): `low` — fix edits the spec under review (`spec-5-19`), and `../../../archive-v6/sprint-status.yaml` already tracks `review` until review completes.
- Status mismatch between `spec-5-19` and `../../../archive-v6/sprint-status.yaml` (`blind-hunter`): `low` — fix edits the spec under review (`spec-5-19`), and `../../../archive-v6/sprint-status.yaml` already tracks `review` until review completes.
- Unguarded `Directory.Delete` in `ProfileCreationEnforcesSerializedByteLimit` `finally` block (`edge-case-hunter`, `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:284-287`): `low` — `sizingStore.Add` creates the directory on its first call with hardcoded valid inputs (matching existing `ProfileStoreTests`), so hitting a pre-creation throw in everyday use is unlikely and the fix adds a guard branch.
- Unguarded `Directory.Delete` in `ProfileUpdateEnforcesSerializedByteLimit` `finally` block (`edge-case-hunter`, `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:321-324`): `low` — `store.Add` creates the directory on its first call with hardcoded valid inputs (matching existing `ProfileStoreTests`), so hitting a pre-creation throw in everyday use is unlikely and the fix adds a guard branch.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R10 (FR-18), R14 (NFR-5).

As an operator, I need every successful profile change to leave a file that the next CLI invocation can read. McpCli owns the store and the shared private-file transaction.

- Apply the reader's 1,048,576-byte limit to the actual serialized UTF-8 bytes before atomic replacement. Report an actionable configuration error on overflow and keep the original bytes, active profile and private permissions intact. Clean up the temporary file.
- With synthetic profiles, test a final size exactly at the limit and one byte over it, including escaped or multibyte values. Reopen the file after success and refusal. Cover initial creation and updates, with the transaction checks on Linux and Windows.
