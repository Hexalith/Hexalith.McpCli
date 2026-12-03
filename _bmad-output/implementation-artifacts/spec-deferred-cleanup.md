---
title: 'Confirm Linux process cleanup beyond a single empty scan'
type: 'bugfix'
created: '2026-12-03'
status: 'in-progress'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.20 deferred finding notes that an empty procfs child scan alone cannot establish that the supervisor has no remaining descendants.

**Approach:** Require positive evidence of cleanup completion or surface incomplete cleanup on deadline. Preserve cancellation and exit behavior, retain ownership boundaries, and add an isolated regression showing why a single empty scan does not suffice.

</frozen-after-approval>

## Implementation Notes

