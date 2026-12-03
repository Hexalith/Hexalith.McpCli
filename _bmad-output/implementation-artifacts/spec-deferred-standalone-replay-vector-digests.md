---
title: 'Bind standalone replay to retained vector digests'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.26 deferred finding records that standalone candidate replay does not check the digests captured when its vector files were retained.

**Approach:** Bind standalone replay and its validation to the verification record's exact vector digests. Reuse the existing digest-aware catalog replay path and preserve standalone command compatibility and evidence. Prove that matching inputs work and changed retained inputs cannot produce a successful verification.

</frozen-after-approval>

## Implementation Notes

- Standalone validation now reads hash-checked vector bytes. The child receives one captured SHA-256 per retained path and uses the existing digest-bound replay path for validation, Core preflight, and replay.
- The standalone verifier rechecks the retained vectors before writing success. Direct replay without digest options remains supported. The approved vectors and inventory and lint handling are unchanged.
- Focused verification passed all 20 tests in `test_enrolled.CandidateHostPreparationTests` and `test_loopback.ProductionReplayOrderingTests`.
- `run-with-temp env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/conformance-vectors/v1 -p 'test_*.py'` passed all 248 tests. In a private source copy, separately removing each digest check or its process handoff failed a targeted regression.

## Review Triage Log

- Medium, patched: recheck retained vectors after scratch cleanup, immediately before sealing.
- Medium, patched: verify two different digests in reverse filename order in the parent and lowercase hexadecimal validation in the replay child.
- Medium, verified: a real standalone `verify_artifact.py` run against `Hexalith.McpCli.Sample.Contracts.1.0.0.nupkg` replayed `sample-rename.json`, `sample-query.json` and `sample-command.json` through Core preflight and both heads, with a successful seal.
- Low, patched: document digest grammar, ordering, usage failures and mismatch behavior. The ledger’s original evidence describes baseline code, not current line locations.
