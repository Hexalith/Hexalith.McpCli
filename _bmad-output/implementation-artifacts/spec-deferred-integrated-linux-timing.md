---
title: 'Verify the integrated Linux conformance runtime on current main'
type: 'chore'
created: '2026-12-04'
status: 'done'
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
- Before commit, the five separately timed conformance phases on the modified `d9fea1af` checkout totaled 205.33 seconds. This was a phase-level measurement, not integrated acceptance.

### Integrated verification on 2026-12-06

- Source `7b2346496db02cb196c9dbd743a59a81f3eb9399` ran from a clean, detached Linux x86-64 checkout under `run-with-temp` (.NET SDK 11.0.100, Python 3.14.4, jsonschema 4.26.0). `dotnet restore Hexalith.McpCli.slnx` populated the empty private NuGet packages cache. `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` passed with zero warnings and errors.
- The exact `python3 scripts/product_ci.py linux-conformance` command exited 0 in **182.19 seconds (3m 02.19s)** wall time, excluding setup, restore, build, and fingerprinting. All six gate steps passed. The strict cold Catalog benchmark took 235.8432 ms against a 500 ms limit. The product script suite had 199 passes and eight skips. Sample validation passed 256 tests and three vectors, and sample loopback passed its sample, combined-package, and negative fixtures. Production enrollment reported `fullV1Accepted: true` after replaying 25 approved vectors across three packages, 26 operations, and eight Operation Shapes. Live topology preflight passed all eight selections without starting live resources.
- The sorted relative-path manifests with per-file SHA-256 content hashes matched byte for byte before and after the gate:

  | Scope | Files | SHA-256 of both manifests |
  | --- | ---: | --- |
  | Release build and restore outputs under `src/` and `tests/` (`bin/` and `obj/`) | 2,790 | `862db57269cb3ad4bf80efcb1b57d318381ba726e48a9e0951c0f522198a5df9` |
  | Private warm NuGet global-packages cache | 4,409 | `008f11fc1a85b7ceb1c74bc00a82bde60f8c9137582e8384842ae7b0dce142c5` |

- The checkout remained clean. The passing gate, matching fingerprints, and elapsed time below the approximately 4–6 minute target close the timing follow-up. The product gate and its workload were unchanged.
