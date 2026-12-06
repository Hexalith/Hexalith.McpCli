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

- On `8a4003f1f9e2fd353278ffb865b4fa1f8ac1c47b`, a fresh Release restore and build succeeded with zero warnings and errors in a disposable checkout. The named `python3 scripts/product_ci.py linux-conformance` command exited 0 in 729.83 seconds (12m 10s) with a private warm NuGet cache.
- The run passed the script suite (204 cases, eight skips), 252 vector-tool tests, sample loopback, all 25 enrolled vectors (three packages, eight shapes), and live preflight. It did not start live topology resources.
- SHA-256 fingerprints were unchanged for all 3,145 build-output and 4,408 warm package-cache files. The unchanged product gate exceeded the 4–6 minute target, so the deferred item remains open.
- After the timed gate, the six ordinary Release suites ran sequentially. The baseline had 2,869 passes, 28 skips and one failure in the cold Catalog benchmark, which exceeded 500 ms in both the suite and the focused rerun. The earlier ledger entry now records the recurrence separately from integrated conformance timing.
- Pending clean commit (2026-12-06, working tree on `d9fea1af`): conformance/preflight tool optimizations reduced the five `linux-conformance` child phases (`scripts/tests`, `sample-validation`, `sample-loopback`, `check_enrolled`, `live-preflight`) to 205.33s (3m 25.33s) with identical SHA-256 fingerprints across all 6,332 repo build-output files. Re-run `python3 scripts/product_ci.py linux-conformance` and check warm-cache fingerprints after committing changes.
