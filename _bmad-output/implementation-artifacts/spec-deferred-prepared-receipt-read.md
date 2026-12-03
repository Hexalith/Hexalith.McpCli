---
title: 'Bound product package preparation receipt reads'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Product package verification checks the receipt path independently of reading it and parses unrestricted text, unlike the other product evidence readers.

**Approach:** Use the shared bounded, regular-file-only JSON reader in `scripts/product_packages.py:check_prepared`. Preserve valid receipt schemas and package/source binding, and verify bounded refusal of invalid encoding, excessive size or nesting, and nonregular inputs without touching unrelated data.

</frozen-after-approval>

## Implementation Notes

- `check_prepared` reads with `read_json_with_digest` and keeps the existing schema, source SHA, version, and package-byte binding. The shared reader refuses nonregular leaves and uses no-follow and nonblocking flags where available. Its 4 MiB limit applies before UTF-8 decoding and object validation.
- Both receipt schemas pass exactly at the byte limit and fail one byte above it. Tests also cover missing and directory paths, symlink rejection, malformed syntax, invalid UTF-8, non-object JSON, and a deterministic parser `RecursionError` independent of the Python version's recursion limit. The four new tests failed on the old reader and all five focused receipt tests passed on the new reader.
- `run-with-temp python3 -m unittest discover -s scripts/tests -p test_product_packages.py` passed all 33 tests.
- `run-with-temp python3 -m unittest discover -s scripts/tests -p test_product_ci.py` passed all 26 tests.

## Review Triage Log

- Medium, deferred as one follow-up: the product CI and installed-tool smoke paths still reopen preparation receipts for hashing, and the platform test child reads the receipt independently. The bounded `check_prepared` read does not bind those separately opened bytes.
- Medium, deferred and unverified on Windows: the shared reader checks for a symbolic link before opening but cannot request `O_NOFOLLOW` on that platform. A native test should verify the behavior if the leaf changes between those operations.
