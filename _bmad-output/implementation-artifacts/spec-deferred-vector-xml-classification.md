---
title: 'Classify inaccessible vector XML as fixture initialization failure'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Immediate live-vector fail-fast classification probes `tests.xml` outside its guarded read. Path errors can escape classification and be reported as generic lane interruption.

**Approach:** Determine missing, inaccessible and invalid XML through the existing guarded bounded read and parser. Keep those conditions in the fixture-initialization failure family, preserve a clear missing-file diagnostic, and leave successful XML and existing timeout classifications unchanged.

</frozen-after-approval>

## Implementation Notes

- The bounded, regular-file-only XML read now classifies absence, permission refusal, and other read faults within its exception handler. Malformed, linked, nonregular, and oversized input still fails fixture initialization. The timeout check still precedes all evidence reads.
- The regression injects metadata refusal, permission refusal, and I/O failure separately. The original cases failed on the old unguarded path probe, and the I/O case also failed before the broader read-fault handling. The lane-level fixture confirms the exact missing and unreadable fail-fast reasons, including skipped outcomes for the later vectors.
- `run-with-temp python3 -m unittest discover -s tools/live-topology -p 'test_lane.py'` passed all 37 tests. The immediate fail-fast filter passed all four matching tests.

## Review Triage Log

- Medium, patched: non-permission read faults now produce an unreadable diagnostic without changing the existing refusal for invalid file types or XML.
- Medium, patched: test the inaccessible XML path through the full lane and bind its reason, exit and skipped work to the output receipt.
- Low, patched: prove that a direct child timeout performs no guarded evidence reads, including stdout and runtime receipts.
