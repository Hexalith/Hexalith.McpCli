---
title: 'Qualify missing profile output reservations on case-folding Linux filesystems'
type: 'bugfix'
created: '2026-12-03'
status: 'in-progress'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.23 deferred finding asks whether an absent output name can alias a protected profile or transaction filename on a case-folding Linux filesystem.

**Approach:** Qualify lookup on a real privately tested Linux-visible case-folding filesystem. If confirmed, protect the reserved names before any write or mutation and keep ordinary output usable. Test profile, lock and temporary names under the relevant lookup conditions.

</frozen-after-approval>

## Implementation Notes

