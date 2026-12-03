---
title: 'Confirm Linux process cleanup beyond a single empty scan'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.20 deferred finding notes that an empty procfs child scan alone cannot establish that the supervisor has no remaining descendants.

**Approach:** Require positive evidence of cleanup completion or surface incomplete cleanup on deadline. Preserve cancellation and exit behavior, retain ownership boundaries, and add an isolated regression showing why a single empty scan does not suffice.

</frozen-after-approval>

## Implementation Notes

- Keep revalidating previously observed PID/start-time pairs when procfs omits them, and bind pre-existing child exclusions to both fields. Only signal or reap verified descendants. Check the original hard deadline before acceptance and actions, and cap polling sleeps by the time remaining.
- After an empty scan, a non-reaping kernel `waitid` probe confirms completion with `ECHILD`. If a verified pre-existing child prevents that proof, require two fresh clean observations, each complemented by an independent visible PID census and non-reaping kernel checks. A direct child confirmed by this second source joins normal cleanup. These observations are stronger than a single snapshot, not an absolute guarantee under arbitrary concurrent activity.
- All 27 focused product-process tests passed. The real-kernel fixture deliberately omits an adopted child from each procfs child-list scan and verifies cleanup reaps it while leaving a pre-existing child's wait status intact. Synthetic tests cover a recycled baseline PID, expired observation deadline, and failed `waitid` receipt.

## Review Triage Log

- Medium, patched: supplement direct child-list scans with non-reaping kernel evidence. The baseline-child fallback independently checks visible direct children and passes omitted owned identities to cleanup.
- Medium, patched: bind baseline exclusions to captured start-time identities, including coverage for reuse of a baseline PID.
- Medium, patched: enforce the hard deadline before acceptance, signals and reaping, and cap polling sleeps.
- Medium, verified: a real Linux child fixture omitted from the procfs list is cleaned up without consuming the original wait status of an exited baseline child.
