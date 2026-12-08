---
id: 3
type: story
title: "Amend Proprietary Surfaces Census for Synced Submodules"
okrs: []
invariants: []
context:
  - tools/proprietary-surfaces/v1/README.md
  - tools/proprietary-surfaces/v1/amendments.json
after: []
refined: true
hitl: true
risk: medium
---

# Amend Proprietary Surfaces Census for Synced Submodules

## Description

Advance the proprietary-surfaces census policy from version 1.0.27 to 1.0.28 for the synced root reference pins (`d3e44239`) so `custom-linux-conformance` returns green without weakening static guard rules. The owning maintainer reviews and approves the exact 1.0.28 classifications and exclusions (or records explicit delegated approval) in the v2 approval receipt.

## Requirements

- **REQ-01 — Renew drifted exact-file exclusions:** WHEN an excluded reference file drifts at the synced commit, amendment 1.0.28 shall bind its synced commit and SHA-256 digest.
- **REQ-02 — Classify reviewed non-proprietary observations:** WHEN a synced reference surfaces a reviewed non-proprietary candidate or unmodeled import, amendment 1.0.28 shall record its exact hash-bound allowance or exclusion.
- **REQ-03 — Renew drifted allowance closures:** WHEN an existing allowance's compilation closure drifts at the synced commit, amendment 1.0.28 shall replace it with exact updated closure hashes.
- **REQ-04 — Bind v2 approval receipt lineage:** WHEN amendment 1.0.28 enters the policy chain, its v2 approval receipt shall bind the complete amendment mutations to the prior approval lineage.
- **REQ-05 — Pass full 18-root census scan:** WHEN the proprietary-surface census runs against the synced parent revision, the checker shall exit zero with zero errors or rejections.
- **REQ-06 — Preserve fail-closed scanner behavior:** IF an excluded file changes or an unapproved surface appears, THEN the census checker shall exit nonzero.
- **REQ-07 — Pass evidence secret scanning:** WHEN the evidence secret scanner inspects retained census artifacts, the scanner shall exit zero.

## Invariants & Boundaries

- Must not change: Production code under `src/`, prior census baseline, amendments `1.0.1`–`1.0.27`, prior approval receipts, `legacy-receipts.json`, scanner refusal rules, `Hexalith.CiCd`-owned files, or any `references/` submodule contents or gitlinks.
- Must not change: No new proprietary per-module MCP server, plug-in, or CLI may be admitted; any genuinely unauthorized surface must stay rejected and be reported upstream rather than exempted.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| REQ-01 | Drifted exact-file exclusions across synced references | Each renewed exclusion binds the exact synced commit (`sourceRevision`) and `sha256`; zero drift errors remain | Census CLI scan |
| REQ-02 | New candidate observations and unmodeled imports across synced references | Each reviewed non-proprietary tooling/test/metadata item has an exact hash-bound allowance or exclusion; zero rejections remain | Census CLI scan |
| REQ-03 | Drifted existing allowance compilation closures across synced references | Each replaced allowance binds its complete exact updated source/closure hashes | Census CLI scan |
| REQ-04 | Policy chain load with amendment 1.0.28 and its v2 receipt | Policy loader validates `previousSha256`, authority lineage, and exact mutation parity with zero errors | Census unit suite |
| REQ-05 | Full 18-root scan at synced parent revision (`d3e44239` or successor containing 1.0.28) | Exit 0 with `errors: []` and zero rejected surfaces | Census CLI scan |
| REQ-06 | Existing refusal fixtures for modified file digests and unapproved surfaces | All scanner unit and refusal fixtures pass unchanged | Census unit suite |
| REQ-07 | Secret scan over `tools/proprietary-surfaces/v1/amendments` and any retained evidence directory | Exit 0 with zero secret findings | Secret scanner CLI |

Verify: Run `python3 -m unittest discover -v -s tools/proprietary-surfaces/v1 -p 'test_*.py'`, `python3 tools/proprietary-surfaces/v1/check.py --output /tmp/mcpcli-census.json`, and `python3 scripts/scan-evidence-secrets.py --receipt /tmp/mcpcli-census-secret-scan.json tools/proprietary-surfaces/v1/amendments` and confirm all three exit 0.

## References

- census-guide — tools/proprietary-surfaces/v1/README.md, section Versioned changes
- policy-chain — tools/proprietary-surfaces/v1/amendments.json

## Notes

- Risk rationale: Medium — an over-broad exclusion or malformed approval binding could weaken the proprietary-surface CI guard or misclassify a real surface.
- Human-in-the-loop step (`hitl: true`): Owning maintainer reviews and approves the exact `1.0.28` classifications and exclusions during the build before sealing the v2 approval receipt.
- Starting locations from `d3e44239` census scan (`errors=22`, `rejected=113`, `stale=0`): `tools/proprietary-surfaces/v1/amendments.json`, `tools/proprietary-surfaces/v1/amendments/1.0.28.json`, `tools/proprietary-surfaces/v1/amendments/1.0.28-approval.json`, `tools/proprietary-surfaces/v1/README.md` (Continuation 1.0.28 note), `tools/proprietary-surfaces/v1/check.py` (read-only), and `tools/proprietary-surfaces/v1/test_census.py`.
- Observed scope at `d3e44239`: 22 drift/import errors (`Builds` 7, `Projects` 8, `Agents` 2, `FrontComposer` 2, `CiCd` 1, `Memories` 1, `Works` 1) and 113 rejected candidates (`Platform` 103 — mostly `eng/module-intake.json` publication entries, `EventStore` 7, `Memories` 2, `FrontComposer` 1).
- Decision (2026-12-08): Approved as standalone Backlog 3 (`risk: medium`, `hitl: true`) to restore green `custom-linux-conformance` on `d3e44239` while Epic 6 waits on upstream `Hexalith.Folders`. Proceed expecting the 113 rejected candidates to be non-proprietary tooling/test/metadata observations; if inspection finds any genuine new proprietary MCP/CLI surface, stop and report it upstream rather than exempting it.
