---
title: 'Recheck descendant identity after a child-list read'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.20 deferred finding notes that a PID’s identity can change after the initial identity read but before its child list is scanned.

**Approach:** Accept a discovered child list only while it belongs to the same process identity. Preserve bounded supervision and existing cleanup behavior, and use deterministic synthetic procfs tests for stable, changed and vanished identities.

</frozen-after-approval>

## Implementation Notes

- `LinuxTree.children` rechecks the supplied start-time identity after a successful descendant task scan. A confirmed exit or replacement discards the child list. A live process with unreadable identity still fails closed, and the original ownership snapshot still drives the cleanup loop's follow-up scan.
- `test_owned_rechecks_descendant_identity_after_successful_child_list_read` exercises stable, replaced, vanished, and hidden-live identities against fake procfs files, with no signals sent. Removing the guard in a temporary copy failed the replaced, vanished, and hidden-live subcases.
- Verification passed all 20 process tests and all 174 product script tests. Commands: `run-with-temp env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -v -s scripts/tests -p test_product_process.py` and `run-with-temp env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts/tests -p 'test_*.py'`.
- The descendant scan now requires its captured identity, independently of the supervisor's self-scan. The regression distinguishes observed empty lists from unavailable lists and verifies a changed identity after the last of two task reads. All 20 process tests passed after review. Private-copy mutations that confused a readable empty list with no list or checked identity only after the first read were caught by the new cases.

## Review Triage Log

- Medium, patched: require a captured identity for successful descendant scans; self scans use the existing dedicated path.
- Medium, patched: test successful empty child lists with a hidden live identity, pinning revalidation on a successful read rather than on the number of returned children.
- Medium, patched: test replacement during the later of two successful task-list reads, discarding the complete combined child list.
