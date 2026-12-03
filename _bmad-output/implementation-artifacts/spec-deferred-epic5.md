---
title: 'Restore active Epic 5 constraints and story dependencies'
type: 'chore'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.19 deferred finding records gaps in the Epic 5 context after its rewrite, affecting the active Epic 5 follow-ups.

**Approach:** Restore the still-applicable constraints and story-number dependency map using current specs, implementation and plans. Preserve current terminology, verification outcomes and counts, and distinguish historical evidence from current rules.

</frozen-after-approval>

## Implementation Notes

- Restored the Folders AD-23 decoded-byte and staging limits, the public-tenant override and normalization rules with the EventStore canonicalizer revision, Admin profile isolation, and Linux ownership-safe supervision. Updated the connection text to reflect v2 profiles and the authenticated connected catalog. Kept the Folders enrollment and retirement prerequisites with the owners.
- Restored the numbered dependency map for Stories 5.1–5.28. Used sprint status for closure and the delivered product plan for current lane selection. This changes neither sprint status nor any owner-approved artifacts.
- Verified that all 28 planned stories appear once in the map and all new local links resolve. The built Release ConformanceHost `--manifest-catalog` reports 26 operations across eight shapes. The active approvals bind 25 vector files (14 Tenants, seven Parties, four Projects), and the eight plan digests match their approved vectors. `run-with-temp bash -eu -o pipefail -c 'python3 tools/live-topology/run-vectors.py --output "$TMPDIR/preflight" --preflight-only'` exited 0 with full live acceptance still false, as expected. `git diff --check` passed for the documentation changes.

## Review Triage Log

- Medium, patched: distinguish a failed Gateway catalog fetch from a successful read of an unserved route; execution requires fresh matching metadata and agent eligibility.
- Medium, patched: qualify subreaper and readable Linux ownership visibility before launch, and fail cleanup if a still-live owner loses visibility.
- Medium, patched: retain availability and initial payload validation precedence, then ASCII before normalization and comparison, with the same ASCII-first rule for profile tenant writes.
- Medium, patched: identify the Story 6.1 external gate and the separate releases, exact-byte approvals and connected proof it still requires.
