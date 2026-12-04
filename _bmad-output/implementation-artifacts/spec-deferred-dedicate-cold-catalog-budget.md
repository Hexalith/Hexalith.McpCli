---
title: 'Isolate the cold Catalog timing gate'
type: 'bugfix'
created: '2026-12-04'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The ordinary Release Core suite enforces a wall-clock budget on a fresh Catalog process, and its nonparallel test collection cannot isolate CPU pressure outside that process. The reopened Story 4.11 ledger entry records 762.193 ms in the ordinary suite and 713.2362 ms in a focused rerun.

**Approach:** Keep correctness and hosted manifest-scope checks in the ordinary suite. Enforce the same first-build 500 ms limit on the full cohort in the existing Ubuntu Linux conformance job before its other checks. Preserve timing and cohort evidence and keep the strict user-invoked benchmark available.

</frozen-after-approval>

## Implementation Notes

- The shared suite still runs the cold child. The verified and local-only results cannot claim timing acceptance, even if a measurement happens to meet the limit.
- The module-owned conformance controller requires strict mode and a fresh acceptance receipt in its diagnostic upload tree. A nonzero runner, skipped probe or successful invocation with no matching test cannot pass the conformance gate. No CI/CD-owned files or production Catalog code changed.
- Profiling traced most construction time to the owner-authored route declarations. The current contract does not promise their callbacks are safe to parallelize, so this change leaves their execution and verification unchanged.
- The parent and child share one strict timing selector. Hosted scope verification still applies independently. The cold child confirms exact Catalog membership against every loaded manifest marker and the ULID sample after stopping the timer.
- The conformance controller requires a finite numeric duration within the unchanged budget, no failures or missing modules, and a complete population. Raw receipts remain private. A unique diagnostics directory retains only sanitized acceptance evidence with the checkout SHA and runner OS and architecture.
- The targeted project restored and built in Release with warnings as errors, with no warnings or errors. Hosted-mode `dotnet test tests/Hexalith.McpCli.Core.Tests --no-build --configuration Release` on two physical cores passed 1,227 tests with five expected skips. It verified the complete cohort at 502.6268 ms without claiming timing acceptance. Under heavier concurrent host load an earlier ordinary run also passed at 4,760.9052 ms. A contended strict invocation still failed, as required.
- The final isolated product helper on four physical cores accepted the three enrolled packages and one ULID sample at 369.5565 ms. The documented direct strict xUnit method passed at 406.0334 ms. This was local Linux evidence, not a hosted CI run.
- `python3 -m unittest discover -s scripts/tests -p test_product_ci.py` passed all 33 tests. The split-conformance boundary test passed separately. The independent review findings about callback concurrency, receipt validation, stale outputs, and redaction were addressed without changing the product Catalog or the centrally owned workflow.
