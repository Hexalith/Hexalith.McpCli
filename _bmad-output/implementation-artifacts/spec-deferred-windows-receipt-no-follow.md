---
title: 'Refuse Windows preparation receipt reparse points on open'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Windows lacks POSIX `O_NOFOLLOW`. The shared preparation receipt reader checks the leaf before opening it, so a link replacing the file after that check can be followed.

**Approach:** Open the Windows leaf without following reparse points and check the same handle for a regular file before reading. Preserve bounded byte validation, existing error behavior and the Unix path, and qualify the normal and replacement cases on native Windows.

</frozen-after-approval>

## Implementation Notes

- The Windows reader opens only the terminal component with `CreateFileW` and `FILE_FLAG_OPEN_REPARSE_POINT`. It checks disk type and file attributes on that same handle and refuses directory and reparse-point attributes before handing it to the CRT. The CRT takes ownership only after a successful transfer. POSIX no-follow and the shared bounded read, parse and digest remain unchanged.
- Native Windows CPython 3.12.7 on NTFS passed all eight tests. They cover exact bytes and the 4 MiB limit, static and late symlinks, missing/directory/device leaves, and handle ownership on success and failure. The pre-change reader followed the swapped link in the native regression. Five isolated mutations failed their respective regressions, covering the native no-follow flag, reparse and directory guards, failure cleanup, and stale-path error classification.
- On Linux, `run-with-temp python3 -B -m unittest discover -s scripts/tests` passed 191 tests and skipped the eight Windows-only cases.
- To repeat native qualification, run `python -B -m unittest discover -v -s scripts/tests -p test_windows_product_receipts.py` from the checkout on Windows. The temporary directory must be on NTFS with permission to create file symlinks, for example with Windows Developer Mode or an account with the symlink privilege. The Linux suite does not exercise these Windows-only cases.

## Review Triage Log

- Medium, fixed: access-denied classification on Windows no longer queries the current path. A native regression replaces the leaf with a directory during handle inspection and checks that the original access error still propagates.
- Low, documented: native tests are opt-in. The product test wiring remains unchanged within the Windows reader and test scope.
- Low, documented: the native reproduction command identifies the filesystem and symlink-creation prerequisites.
- Low, fixed: the directory test verifies same-handle inspection, refusal before CRT transfer, and handle closure.
