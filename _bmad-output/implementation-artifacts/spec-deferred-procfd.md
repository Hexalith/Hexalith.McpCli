---
title: 'Preserve Linux thread-specific file descriptor output paths'
type: 'bugfix'
created: '2026-12-03'
status: 'in-progress'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.23 deferred finding records that per-thread procfs file descriptor paths are dereferenced instead of preserved for the existing descriptor identity checks.

**Approach:** Recognize the canonical per-thread descriptor forms, including thread-self aliases, without changing ordinary path semantics. Exercise successful descriptor output and profile-identity protection through a real or deterministic fixture.

</frozen-after-approval>

## Implementation Notes

