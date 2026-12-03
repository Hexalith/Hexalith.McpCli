---
title: 'Preserve the live failure when final report publication fails'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Final live-report publication can replace an already-propagating vector or fixture failure with an ordinary report write error.

**Approach:** Preserve the original live failure as the raised exception, and retain the publication problem as secondary diagnostics. Preserve existing behavior for cancellation, for report errors without an earlier failure, and for rolling back a failed success publication. Test the actual phase entry points with injected ordinary publication failures.

</frozen-after-approval>

## Implementation Notes

- The three terminal callers pass the exception currently propagating from their own phase. When final publication of an already-failed report raises an ordinary exception, that error is attached as a sanitized note and the original exception continues propagating. This also preserves a combined vector and independent-case failure and the original control exit status. Report-only failures and control exceptions raised by publication still propagate. The existing rollback after failed success publication is unchanged.
- The live hook keeps the original stderr first line and prints sanitized exception notes beneath it when it handles an ordinary failure. A failed publication before replacement leaves the previously written `running` report with `fullLiveAccepted: false`.
- Regression tests cover all three phase entry points, cancellation status and note sanitization, propagation without a primary error, and the CLI diagnostic. The original implementation failed the dual-failure and control-exit tests in the private baseline copy.
- Nine focused `test_ci.py` cases passed under `run-with-temp`, including the existing publication rollback, cancellation ordering, diagnostics-failure, and report-path tests.
- Review hardened diagnostics that cannot be rendered or redacted with a fixed, nonsensitive fallback. The hook renders the original stderr message and each note separately so an unterminated private value cannot suppress a following note. Numeric `SystemExit` emits its sanitized publication note before re-raising with the same code. `KeyboardInterrupt` keeps the standard Python traceback and notes.
- Injected deletion failures confirmed that ordinary cleanup could replace an active interruption in report staging, boundary staging, and boundary receipt rollback. The shared cleanup guard preserves the interruption and retains the deletion problem as a note. Normal cleanup and no-primary failures retain their prior behavior. Nine focused follow-up tests passed, including five tests that failed without the review patch.

## Review Triage Log

- Medium, patched: a failure while rendering the secondary note cannot mask the primary failure. Use a fixed fallback without private details.
- Medium, patched: sanitize the first line and each additional diagnostic separately so malformed quoting cannot consume the next note.
- Medium, patched: ordinary staging or rollback cleanup errors cannot replace an interruption during publication.
- Low, patched: report sanitized notes for numeric control exits while retaining the original exit code.
