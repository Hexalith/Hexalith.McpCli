---
id: 7
type: story
title: "Unblock Live CI Preparation on GHSA-jhxf-6qff-p2jg"
okrs: []
invariants: []
context:
  - _bmad-output/initiative-mcpcli/deferred-work.md
  - _bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md
  - tools/live-topology/README.md
after: []
refined: true
hitl: false
risk: medium
---

# Unblock Live CI Preparation on GHSA-jhxf-6qff-p2jg

## Description

Unblock native live-topology preparation on `GHSA-jhxf-6qff-p2jg` (`NU1903` for transitive `Microsoft.Bcl.Cryptography` `10.0.2` in `Hexalith.Projects.EventStoreExtensions`) while preserving strict NuGet auditing, so hosted and local live qualification passes again ahead of Epic 6.

## Requirements

- **REQ-01 — Resolve patched cryptography package:** WHEN native fixture preparation restores `Hexalith.Projects`, the preparer shall resolve `Microsoft.Bcl.Cryptography` `11.0.1` for `Hexalith.Projects.EventStoreExtensions`.
- **REQ-02 — Seal verified advisory proof:** WHEN native fixture preparation completes on a clean checkout, the preparer shall emit a sealed preparation receipt recording a `match` advisory proof.
- **REQ-03 — Enforce strict NuGet auditing:** WHEN native fixture preparation restores source fixtures, the preparer shall enforce low-and-higher all-dependency auditing with every warning fatal.
- **REQ-04 — Fail closed on audit regressions:** IF a restored fixture graph contains a vulnerable package or suppressed audit warning, THEN the preparer shall fail closed with an advisory diagnostic.
- **REQ-05 — Preserve live Projects qualification:** WHEN the prepared native topology executes the live lane, the live runner shall pass every Projects live check with zero skips.
- **REQ-06 — Guard remediation with automated tests:** IF the `Microsoft.Bcl.Cryptography` remediation or its audit guard is removed, THEN the live-topology test suite shall fail.
- **REQ-07 — Keep live-topology guide current:** WHEN the remediation lands, the live-topology guide shall document the conditional cryptography package override for `Hexalith.Projects.EventStoreExtensions`.
- **REQ-08 — Close Spike 6 advisory deferral:** WHEN verification completes, the deferred-work ledger shall record `status: done` with commit evidence for the Spike 6 `GHSA-jhxf-6qff-p2jg` entry.

## Invariants & Boundaries

- Must not change: Production code under `src/`, `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `.github/dependabot.yml`, `references/Hexalith.Builds`), approved conformance vectors, or approved live companion plans.
- Must not change: Strict NuGet audit enforcement (`NuGetAudit=true`, `NuGetAuditMode=all`, `NuGetAuditLevel=low`, `-warnaserror`, zero `NoWarn`, `WarningsNotAsErrors`, or `NuGetAuditSuppress` exemptions).
- Must not change: Clean-checkout, exact-commit, and uninitialized-nested-submodule verification for native source fixtures, or the `Hexalith.Projects` pin (`d4c5d47a7d9850e4f83a2b53f91ac28c68a30556`) in `tools/live-topology/native-runtime-current.json`.
- Must not change: Enrolled `Hexalith.Projects.Contracts` `2.2.0` production pin or unrelated open entries in `_bmad-output/initiative-mcpcli/deferred-work.md`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01 | Native fixture restore of `Hexalith.Projects.Server` | Restored assets for `Hexalith.Projects.EventStoreExtensions` resolve `Microsoft.Bcl.Cryptography` `11.0.1` with zero `NU1903` errors | Live preparation restore / MSBuild evaluation |
| REQ-02 | Full `prepare-ci.sh` run on candidate `HEAD` | Exit 0; `preparation.json` records `sourceAdvisories.classification == "match"` | Native preparation check |
| REQ-03 | Restored `project.assets.json` audit properties | `enableAudit=true`, `auditMode=all`, `auditLevel=low`, `allWarningsAsErrors=true`, zero suppressed advisories | `native_audit.require_policy` & unit tests |
| REQ-04 | Negative test injecting vulnerable version or suppressed `NU19xx` | Preparer exits nonzero and writes structured advisory diagnostic | Live-topology unit suite |
| REQ-05 | Qualified live lane or isolated live Projects run against prepared runtime | `projects.list` and `projects-qualification` pass with zero skips and clean teardown | Hosted `custom-linux-live` / isolated live run |
| REQ-06 | Guard-removal regression check against live-topology tests | Removing the remediation or audit guard fails the test suite | Live-topology unit & MSBuild evaluation suites |
| REQ-07 | Review of live-topology guide | `tools/live-topology/README.md` documents the conditional `Microsoft.Bcl.Cryptography` fixture override and retains Projects commit `d4c5d47a` | Doc inspection |
| REQ-08 | Review of deferred-work ledger | `_bmad-output/initiative-mcpcli/deferred-work.md:2223` carries `status: done` and commit evidence; unrelated entries untouched | Ledger inspection |

Verify: Run `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, `python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py`, and `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only`; then run `ASPIRE_EVIDENCE_PATH=TestResults/live-ci bash tools/live-topology/prepare-ci.sh` and `ASPIRE_EVIDENCE_PATH=TestResults/live-ci bash tools/live-topology/run-ci.sh` locally, or confirm the PR's hosted `custom-linux-live` job passes with `sourceAdvisories.classification == "match"`, zero `NU1903` errors, and green `projects.list` and `projects-qualification` checks.

## References

- deferred-work — _bmad-output/initiative-mcpcli/deferred-work.md, section Deferred from: Spike 6 live topology qualification (2026-12-13)
- spike-6-plan — _bmad-output/backlog/spike-requalify-concurrent-native-live-vectors-plan.md, section Measurement Environment & Disposable `GHSA-jhxf-6qff-p2jg` Override (2026-12-13)
- guide — tools/live-topology/README.md, section Required CI lane

## Notes

- Risk rationale: Medium — modifies native live-topology fixture selection or MSBuild preparation overrides, where a misconfigured pin or target could weaken audit verification or break hosted `custom-linux-live`.
- Decision (2026-12-13): Approved as standalone Backlog 7 (`risk: medium`, `hitl: false`, `after: []`). Adopt Option 1: keep `Hexalith.Projects` pinned at `d4c5d47a7d9850e4f83a2b53f91ac28c68a30556` in `tools/live-topology/native-runtime-current.json` and add the conditional private `<PackageReference Include="Microsoft.Bcl.Cryptography" PrivateAssets="all" />` override for `Hexalith.Projects.EventStoreExtensions` in `tools/live-topology/ci.py`'s `source-runtime-overrides.targets` (avoiding `NU1506` duplicate `PackageVersion` collisions at `750f59a7`/`e9aeea2b` and unreleased Projects read-cutover/EventStore-7.0 drift). Remove the override when `native-runtime-current.json` advances to a future qualified Projects release.
- Starting locations: `tools/live-topology/native-runtime-current.json` (line 18), `tools/live-topology/ci.py` (lines 1070–1118 `source-runtime-overrides.targets`), `tools/live-topology/test_ci.py`, `tools/live-topology/msbuild_evaluation_tests.py`, `tools/live-topology/README.md` (lines 275–277, 370–385), `references/Hexalith.Builds/Props/Directory.Packages.props` (line 406), and `_bmad-output/initiative-mcpcli/deferred-work.md` (line 2223).
