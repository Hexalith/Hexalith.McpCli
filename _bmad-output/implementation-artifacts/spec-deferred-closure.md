---
title: 'Recheck standalone supporting packages after the build'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.26 deferred finding records the standalone host’s restored supporting-package closure before building, but it does not verify that closure again before replay or sealing.

**Approach:** Compare the post-build closure with the captured restore closure before host checks and replay. Preserve existing candidate-byte checks, fail mismatches without sealing, and test unchanged and mismatched supporting artifacts.

</frozen-after-approval>

## Implementation Notes

- Standalone verification keeps the pre-build package closure in the receipt and recomputes it from fresh assets and archives after the Release build, before host checks or replay. It preserves the exact supplied-candidate check and the distinction between NuGet restore content hashes and raw package hashes.
- The focused candidate, resolved-package and signed-package tests passed (13 tests). The regression covers unchanged signed support, changed archive bytes, a matching replacement sidecar with an unchanged restore content hash, and a supporting library missing from the post-build assets. Removing the guard in a private copy makes all three refusal cases fail.
- The full conformance Python suite passed (249 tests) with `run-with-temp env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/conformance-vectors/v1 -p 'test_*.py'`.
- The focused suite passed again after review. Post-build assets with missing package metadata now fail through a handled diagnostic. A closure mismatch identifies changed, added, or removed package IDs and versions in deterministic order without exposing cache paths. This verifies archive and restore hashes, not the built assemblies.

## Review Triage Log

- Low, patched: document the recorded NuGet package archives and restore hashes without claiming a built DLL or dependency graph inspection.
- Medium, patched: retain sorted changed, added and removed package identities in failure receipts without recording cache paths or hash values in that diagnostic.
- Medium, patched: fail malformed post-build asset metadata with a handled verification error and regression coverage.
- Verified the real standalone sample with three vector cases and the rechecked supporting archives. The receipt sealed successfully.
