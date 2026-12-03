---
title: 'Require typed standalone vector ownership receipts'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The standalone live-vector runner treats truthy readiness, numerically coercible exits, and arbitrary non-null shutdown values as ownership evidence.

**Approach:** Require exact receipt types for zero command status, true prerequisite readiness, and the complete named infrastructure shutdown map with integer process-return statuses in the range recognized by live CI. Apply compatible shutdown validation to immediate fail-fast classification, without imposing the broader outer CI provenance contract on standalone execution. Test genuine and malformed JSON values separately.

</frozen-after-approval>

## Implementation Notes

- The standalone runner requires an integer command return code of zero and the JSON Boolean `true` for readiness. Standalone acceptance and immediate fail-fast classification share validation of the four named shutdown statuses. Each status must be an integer between `-signal.NSIG + 1` and `255`, as in the outer live CI gate. Fail-fast recognizes integer `124` as a timeout but treats a receipt containing a coercible status as a wrapper initialization failure.
- The lane tests exercise genuine negative signal returns and both valid range edges. They reject Boolean, float, string, missing or null, non-mapping, unknown service, and out-of-range evidence, while preserving the exact refusal verdicts. The two focused regressions passed with the changes and failed across 23 subcases against the unmodified reader.
- Successful receipts now omit `error` and `cleanupErrors`, as the producer does. The bounded reader also rejects duplicate members at any depth. An observed nonzero wrapper exit contradicting a receipt status of zero is a wrapper initialization failure, without requiring identical nonzero exit values for signal-derived statuses.
- Two duplicate-member cases verify that an otherwise successful first wrapper fails the serial lane and prevents starting the next vector. They assert the outcome, fail-fast reason, per-vector error and output channels. These cases and the added contradictory receipt cases failed across nine subcases on the pre-review reader and pass with the final changes.
- `run-with-temp env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/live-topology -p test_lane.py -v` passed all 38 tests.

## Review Triage Log

- Medium, patched: forbid contradictory error fields in a successful receipt, including falsy placeholders that the successful producer omits.
- Medium, patched: check uniqueness of object members before validating exact receipt field types and the shutdown map.
- Medium, patched: a nonzero wrapper exit paired with successful receipt command status is an immediate wrapper failure, without equating genuine nonzero signal statuses.
- Medium, patched: test in the serial lane that a malformed receipt at exit zero stops the next vector from starting.
