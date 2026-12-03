---
title: 'Bind preparation evidence to the validated receipt bytes'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Product package checks and installed-tool smoke reopen the preparation receipt to hash it after validating a different read. The platform suite independently reads the path without binding its bytes to the validated receipt.

**Approach:** Bind downstream preparation receipt reads and digests to the exact bytes that passed validation. Pass that digest across subprocess boundaries, retain existing package/source checks and receipt schemas, and refuse changed evidence before it can produce a passing receipt.

</frozen-after-approval>

## Implementation Notes

- `check_prepared_with_digest` returns the SHA-256 of the bounded snapshot whose document passed source and package binding. Product CI and central release pass that digest to the smoke subprocess, and product CI also passes it to the platform suite. The suite validates the staged pair instead of reading unchecked JSON. Standalone smoke retains its existing invocation.
- Product discovery, smoke, platform tests and the central consumer receipt retain their existing schemas and recheck the original digest after reading the evidence they are about to seal. The platform suite records a failed outcome and retains existing diagnostics if the preparation receipt became unreadable or changed after the suite ran.
- `run-with-temp python3 -m unittest discover -s scripts/tests -p 'test_*.py'` passed all 191 tests. Disposable mutations verified that regressions fail if an unbounded discovery rehash is restored, the child digest is omitted or unchecked, or the discovery manifest, discovery comparison, parent final check, smoke, platform or central consumer seal guards are removed. A separate mutation checked that central release refuses a changed preparation document before child work.

## Review Triage Log

- Medium, patched. Linux discovery now rechecks the preparation digest after capture I/O before writing the manifest or accepting a comparison.
- Medium, patched. Installed smoke rechecks after collecting retained capture digests and before writing its receipt.
- Medium, patched. Platform tests check the receipt after hashing XML and retain a failed outcome for malformed, missing, nonregular and inaccessible replacement receipts.
- Medium, patched. Central archive checks recheck the preparation digest after consumer-log and command evidence validation and before sealing consumer success.
- Medium, patched. A controller regression removes the receipt after its last successful child and source check to protect the final seal guard.
