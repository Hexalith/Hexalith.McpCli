---
title: 'Preserve Linux thread-specific file descriptor output paths'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.23 deferred finding records that per-thread procfs file descriptor paths are dereferenced instead of preserved for the existing descriptor identity checks.

**Approach:** Recognize the canonical per-thread descriptor forms, including thread-self aliases, without changing ordinary path semantics. Exercise successful descriptor output and profile-identity protection through a real or deterministic fixture.

</frozen-after-approval>

## Implementation Notes

- Kept process-level paths and recognized the exact numeric Linux per-thread descriptor layout under /proc. The existing physical symlink traversal resolves thread-self to that layout without treating a descriptor's link text as a writable path.
- Covered both thread spellings and the process control with anonymous pipes and unlinked ordinary files; covered protected temporary file identity after its external test hard link was opened and removed.
- A clean disposable Release build of the CLI test project passed with zero warnings and errors. The xUnit runner passed all eight pipe, unlinked-file, and protected-identity cases. The original process descriptor passed and both thread variants failed when the new recognition was removed in a second disposable build.
- Independent review tightened the new task layout to ASCII decimal components with positive owner IDs, added a test-owned non-leader thread and preflight to the regular descriptor case, and proved an ordinary symlink outside procfs follows its target. The refined private Release build had zero warnings/errors and all nine focused cases passed.

## Review Triage Log

- Low, patched: require ASCII decimal descriptors and positive PID/TID for the new task layout while preserving the original process-fd path behavior.
- Medium, patched: use a real, stable non-leader thread in the unlinked-file test and exercise regular-file preflight before writing.
- Medium, patched: confirm a look-alike path outside procfs follows its ordinary symlink.
- Low, patched: document ordinary target-type and access checks and the meaning of thread-self.
