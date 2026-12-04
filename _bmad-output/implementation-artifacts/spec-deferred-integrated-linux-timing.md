---
title: 'Verify the integrated Linux conformance runtime on current main'
type: 'chore'
created: '2026-12-04'
status: 'in-progress'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Story 5.26's earlier integrated Linux conformance run passed in 7m 09s, above its approximately 4–6 minute target. Timings from individual phases do not verify the target on current `main`.

**Approach:** Run the exact `scripts/product_ci.py linux-conformance` entry point against current `main` after a clean Release build with a private warm NuGet cache. Measure wall time and compare fingerprints of the Release outputs and the warm cache before and after the run. Record the source revision, gate and test outcomes, and measurement. Close the deferred item only if the gate passes, the fingerprints match, and the timing meets the target. Leave the product gate and its workload unchanged.

</frozen-after-approval>

## Implementation Notes
