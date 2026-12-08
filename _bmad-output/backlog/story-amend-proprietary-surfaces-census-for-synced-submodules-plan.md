---
title: 'Amend Proprietary Surfaces Census for Synced Submodules'
type: chore
ticket: '3'
created: '2026-12-08'
status: built
baseline_revision: '8f60f1d5020f1fe3413d955f9e5d0056d0b2813f'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran:
  - quick
review_loop_iteration: 1
context:
  - tools/proprietary-surfaces/v1/README.md
  - tools/proprietary-surfaces/v1/amendments.json
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** REQ-01, REQ-02, REQ-03, REQ-04, REQ-05, REQ-06, REQ-07

**Problem:** Syncing root reference submodule pointers (`13c478e1` / `8f60f1d5`, after rebasing onto `origin/main` `f3a6696c` with `Hexalith.Builds` at `9168d852`) caused `tools/proprietary-surfaces/v1/check.py` (at policy `1.0.27`) to fail with 22 errors and 113 rejected candidates across the 18 committed roots, blocking `custom-linux-conformance`.

**Approach:** Append policy amendment `1.0.28` and its hash-bound v2 approval receipt (`1.0.28-approval.json`) recording direct owning-maintainer approval of all 20 exclusion renewals, 108 allowance renewals, 5 exact hash-bound non-proprietary allowances, and retirement of all 49 upstream-removed stale allowances at `8f60f1d5`, restoring a clean 18-root census scan while keeping all prior policy bytes and static refusal rules intact.

**Decisions:**
- **HITL Approval & Classification (1A, updated at `8f60f1d5`):** Owning maintainer directly approves the exact `1.0.28` scope at `8f60f1d5020f1fe3413d955f9e5d0056d0b2813f` (including `references/Hexalith.Builds` at `9168d852a616b962e916e64921fb8528ee7318e6`, where 6 excluded files stay byte-identical and `Tools/package-version-audit.json` retains schema v2 and the exact same 337 package IDs), with `automatedSourceInspection: true`, `individualHumanSourceReviewClaimed: false`, `runtimeOrPublicationApproval: false` (matching `1.0.27-approval.json`). The 5 new non-proprietary observations across 3 files use exact hash-bound `addAllowances` (no `sourceRevision` churn; all 3 files stay actively scanned): `Hexalith.EventStore :: docs/architecture/public-surface-compatibility-inventory.json` (`Hexalith.EventStore.Admin.Cli` -> `G4` / `compatibility-publication-or-route`), `Hexalith.EventStore :: tools/p1r-source-qualification/private-engine.sh` (`engine_image`, `redis_image`, `sdk_image` -> `PE05` / `qualification-evidence-tooling`), and `Hexalith.Platform :: eng/cluster-management/run_stage_p6_import.sh` (`cs.get` -> `PE03` / `existing-platform-composition-tooling`).
- **Stale Allowances (2A, full 18-root scope):** Retire all 49 upstream-removed stale allowances via `removeAllowances` in `1.0.28` — the 16 initially visible (`Hexalith.ChatBot` 9 + `Hexalith.Tenants` 6 retired `bmad-testarch-ci`, `Hexalith.EventStore` 1 `.github/workflows/ci.yml` `Microsoft.DotNet.ApiCompat.Tool`) plus the 33 revealed once all 18 roots complete inspection (`Hexalith.CiCd` 6 + `Hexalith.Projects` 6 retired `bmad-testarch-ci`, `Hexalith.Memories` 21 from deleted `bmad-testarch-ci` templates, CiCd-replaced workflows, and retired legacy `tools/*.ps1`/`.sh` scripts), leaving `stale: []`.

## Boundaries & Constraints

**Always:**
- Preserve fail-closed scanner behavior (`tools/proprietary-surfaces/v1/check.py` and `test_census.py` refusal fixtures pass unchanged).
- Bind every renewed exact-file exclusion to the exact synced `sourceRevision` and `sha256`, every renewed allowance to its complete exact updated source/compilation closure hashes, and every new non-proprietary observation to its exact source hash.
- Bind `amendments/1.0.28.json` to `1.0.27.json` (`previousSha256: 6098ec080bd8a07f1a0ef2d498f78ed201e1731abd422d4057fad3ac580d4a90`) and `1.0.28-approval.json` (`schema: mcpcli-census-amendment-approval/v2`) to prior receipt lineage (`1.0.27-approval.json`) with exact mutation parity.
- Keep `tools/proprietary-surfaces/v1/amendments/**` and `amendments.json` byte-exact (already covered by `.gitattributes` `-text` rules) and clean of secrets.

**Never:**
- Modify production code under `src/`, `baseline.json`, `legacy-receipts.json`, amendments `1.0.1`–`1.0.27`, prior approval receipts, `check.py` scanner refusal rules, `Hexalith.CiCd`-owned files, or any `references/` submodule contents or gitlinks.
- Admit any genuine new proprietary per-module MCP server, plug-in, or CLI; investigation confirmed zero genuine proprietary surfaces among the 113 rejected items and 22 errors.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| REQ-01 | Renew 20 drifted exact-file exclusions (14 byte-identical, 6 reviewed diffs) | Synced 18-root pins at `8f60f1d5` (Builds `9168d852`) | All 20 `excluded-*` errors and both `Hexalith.Projects` `unavailable-local-import` errors (`src/PlatformMtlsHelpers.targets` consumers) resolve to 0 errors | Modified bytes or pin mismatch still fails closed |
| REQ-02 | Classify 5 non-proprietary observations across 3 files | EventStore `public-surface-compatibility-inventory.json` (1), EventStore `private-engine.sh` (3 regex hits), Platform `run_stage_p6_import.sh` (1 regex hit) | Exact hash-bound allowances approve only those exact identities and source hashes; 0 rejections remain | Unlisted identity, added signal, or changed file bytes fail closed |
| REQ-03 | Renew 108 drifted existing allowances (0 signal drifts) | 7 compilation-closure projects (exact path sets unchanged) + 101 Platform lock/intake entries | Each replaced via exact `removeAllowances` + complete `addAllowances` with current `compilation_closure` / blob SHA-256s | Missing/extra closure file or changed hash fails closed |
| REQ-04 | Load policy chain with `1.0.28.json` and `1.0.28-approval.json` | `amendments.json` appends `1.0.28.json` SHA-256; receipt binds `1.0.27-approval.json` | `load_policy` validates `previousSha256`, authority lineage, and exact `authorization` parity | Any hash or array mismatch fails policy load |
| REQ-05 | Full 18-root census scan at synced parent revision | `check.py --output /tmp/mcpcli-census.json` | Exit 0, `status: "passed"`, `errors: []`, `stale: []`, 0 rejected surfaces, all 18 roots `inspectionComplete` | Any drift or unapproved surface exits 1 |
| REQ-06 | Refusal fixtures for tampered digests and unapproved surfaces | `unittest discover -s tools/proprietary-surfaces/v1 -p 'test_*.py'` | All 234 existing unit/refusal tests pass unchanged | Any broken guard fails unit suite |
| REQ-07 | Evidence secret scan | `scan-evidence-secrets.py` over `tools/proprietary-surfaces/v1/amendments` and a temp directory containing `/tmp/mcpcli-census.json` | Exit 0 with zero secret findings on both scans | Any detected secret exits nonzero |

</frozen-after-approval>

## Code Map

- `tools/proprietary-surfaces/v1/check.py` (read-only) -- Policy loader (`load_policy` L600-744), tree scanner (`scan_tree` L2409-2742), compilation closure builder (`compilation_closure`), and top-level `scan` (L2745+). Reuse `compilation_closure` and `Tree`/`Resolver` via a throwaway generation script (not committed) to compute exact hashes deterministically.
- `tools/proprietary-surfaces/v1/amendments.json` -- Append-only index; currently ends at `amendments/1.0.27.json` (`6098ec080bd8a07f1a0ef2d498f78ed201e1731abd422d4057fad3ac580d4a90`). Append `1.0.28.json` entry only.
- `tools/proprietary-surfaces/v1/amendments/1.0.27.json` and `1.0.27-approval.json` (read-only) -- Prior chain head (`1.0.27-approval.json` SHA-256: `c9706a620baa93516ef6ca111f1a753dd4213915f86d9ddbfc479f0a4aae018c`) and schema/formatting template for v2 receipts (`1.0.25-approval.json` also shows `addAllowances`/`removeAllowances` structure).
- `tools/proprietary-surfaces/v1/amendments/1.0.28.json` (new) -- Policy amendment from `1.0.27` to `1.0.28` with 20 `addExclusions` (each `reason` accurately matching its `row` and `classification`), 157 `removeAllowances` (108 drifted renewals + 49 retired stale entries), and 113 `addAllowances` (108 renewed + 5 new non-proprietary observations).
- `tools/proprietary-surfaces/v1/amendments/1.0.28-approval.json` (new) -- v2 approval receipt (`schema: mcpcli-census-amendment-approval/v2`) binding `authority` (`1.0.27-approval.json`), `sourceParentRevision` (`8f60f1d5020f1fe3413d955f9e5d0056d0b2813f`), all 18 `sourcePins`, direct owning-maintainer approval evidence, per-file `sourceReview` (prior revision/digest, reviewed diff summary, and unmodeled runtime expressions/classification limits per `README.md` §Versioned changes step 5, modeled on `1.0.24-approval.json`), and exact `authorization` arrays matching `1.0.28.json`.
- `tools/proprietary-surfaces/v1/README.md` (L598-600) -- Append a concise `Continuation 1.0.28` paragraph above the final CI-switchover paragraph.
- `tools/proprietary-surfaces/v1/test_census.py` (read-only) -- 234 existing tests; no hardcoded `1.0.27` pin exists.

## Tasks & Acceptance

**Execution:**
- [x] `tools/proprietary-surfaces/v1/amendments/1.0.28-approval.json` -- Generate the v2 approval receipt binding `1.0.27-approval.json` authority, `8f60f1d5020f1fe3413d955f9e5d0056d0b2813f` parent revision, all 18 synced root pins (including `Hexalith.Builds` `9168d852a616b962e916e64921fb8528ee7318e6`), direct owning-maintainer approval evidence (Decision 1A), per-file `sourceReview.exactFileReview` entries for all 20 exclusions (recording prior revision/digest, `sameBytesPreviouslyApproved`, exact reviewed diff summary for the 6 changed files, and unmodeled runtime expressions/classification limits for opaque scripts/helpers per `README.md` §Versioned changes step 5), exact 20 renewed exclusions (each `reason` matching its exact `row` and `classification`), 157 `removeAllowances` (108 renewals + 49 stale retirements per Decision 2A), and 113 `addAllowances` (108 renewals + 5 classified non-proprietary allowances) -- satisfies REQ-01, REQ-02, REQ-03, REQ-04.
- [x] `tools/proprietary-surfaces/v1/amendments/1.0.28.json` -- Write the consecutive amendment (`fromVersion: "1.0.27"`, `toVersion: "1.0.28"`, `previousSha256` of `1.0.27.json`) referencing `1.0.28-approval.json` and its exact SHA-256 with identical mutation arrays and accurate `reason` text matching each exclusion's `row`/`classification` -- satisfies REQ-01, REQ-02, REQ-03, REQ-04.
- [x] `tools/proprietary-surfaces/v1/amendments.json` -- Append `{ "path": "amendments/1.0.28.json", "sha256": "<digest>" }` preserving all prior entries byte-for-byte -- activates `1.0.28` in the policy chain (REQ-04, REQ-05).
- [x] `tools/proprietary-surfaces/v1/README.md` -- Add a concise `Continuation 1.0.28` summary paragraph documenting `8f60f1d5` (Builds `9168d852`), the 20 exclusion renewals (14 identical, 6 reviewed diffs), 108 allowance renewals, 5 new non-proprietary allowances across 3 files, and 49 retired stale allowances -- keeps versioned-change documentation current.
- [x] Verification run -- Execute the census unit suite (234 tests), full 18-root `check.py` scan (`errors: []`, `stale: []`, 0 rejected), both single-directory `scan-evidence-secrets.py` runs, and `git diff` boundary check -- proves REQ-05, REQ-06, REQ-07.

**Acceptance Criteria:**
- REQ-01: WHEN `check.py` scans the 18 synced roots at `8f60f1d5` (or successor containing `1.0.28`), the checker shall report zero `excluded-*` or `unavailable-local-import` errors.
- REQ-02: WHEN `check.py` evaluates EventStore `public-surface-compatibility-inventory.json`, EventStore `private-engine.sh`, and Platform `run_stage_p6_import.sh`, the checker shall approve only the 5 reviewed non-proprietary identities bound to their exact source digests.
- REQ-03: WHEN `check.py` verifies all 108 drifted allowances (7 project compilation closures and 101 Platform lock/intake entries), the checker shall validate every closure and source digest with zero `allowance-signal-or-source-drift` rejections.
- REQ-04: WHEN `load_policy` loads `amendments.json` through `1.0.28.json` and `1.0.28-approval.json`, the loader shall verify `previousSha256`, authority lineage, and exact mutation parity with zero errors, and every changed exclusion's `reason` and `sourceReview` entry shall match its `row`, `classification`, and reviewed diff/unmodeled runtime limits.
- REQ-05: WHEN `python3 tools/proprietary-surfaces/v1/check.py --output /tmp/mcpcli-census.json` runs, the checker shall exit 0 with `status: "passed"`, `errors: []`, `stale: []`, and zero rejected surfaces.
- REQ-06: WHEN `python3 -m unittest discover -v -s tools/proprietary-surfaces/v1 -p 'test_*.py'` runs, all 234 unit and refusal tests shall pass unchanged.
- REQ-07: WHEN `python3 scripts/scan-evidence-secrets.py` scans `tools/proprietary-surfaces/v1/amendments` and a temporary directory holding `/tmp/mcpcli-census.json`, both runs shall exit 0 with zero findings.

## Implementation Notes

- **Parent revision & Builds pin:** Executed at `HEAD` `8f60f1d5020f1fe3413d955f9e5d0056d0b2813f` (successor to `e008b053` where `references/Hexalith.Builds` advanced from `d4d4ba5d` to `9168d852`). All counts remained identical (20 exclusions: 14 byte-identical / 6 reviewed diffs; 108 drifted allowances: 7 closures / 101 Platform lock/intake; 5 new non-proprietary observations across 3 files).
- **Stale allowance count (49 total, leaving `stale: []`):** Before renewing the 20 exclusions, 7 roots had `inspectionComplete: false`, so `check.py` initially suppressed staleness reporting for those roots and showed 16 stale allowances. Once all 18 roots reached `inspectionComplete: true`, 33 additional upstream-removed stale allowances appeared in `Hexalith.CiCd` (6 deleted `bmad-testarch-ci` entries), `Hexalith.Projects` (6 deleted `bmad-testarch-ci` entries), and `Hexalith.Memories` (21 entries from deleted `bmad-testarch-ci` templates, CiCd-replaced workflows, and retired legacy PowerShell/shell scripts under `tools/`). All 49 upstream-removed stale allowances were retired via `removeAllowances` (`157` total = `108` renewals + `49` retirements) so `check.py` reports `stale: []` per REQ-05.
- **Digests:** `1.0.28-approval.json` SHA-256 `1db0c5ae688a0001dd2aab7b7c533ae14907591bbba73793fa3506f714b5477b`; `1.0.28.json` SHA-256 `8f094ae76d2b7c0ec5d9cc0db5b0f0461d6c2c5f334495f7cdbbbd154cdb885e`.
- **Secret scan invocation:** `scripts/scan-evidence-secrets.py` takes one directory argument (`directory-required-no-links`), so `tools/proprietary-surfaces/v1/amendments` (56 files) and a temporary directory containing `/tmp/mcpcli-census.json` (1 file) were scanned separately; both returned `result: "clean"`, `exitCode: 0`, `findings: []`, `errors: []`.
- **Loopback 1 re-derivation (superseded Pass-1 digests):** Regenerated `1.0.28-approval.json` (SHA-256 `77303d02c3d5c42bef7efe6e3d9b073d4267ac1c4ea27d6cf467b6e095db82f2`) with full per-file `sourceReview.exactFileReview` (prior revision/digest, `numstat`, reviewed diff rationales, unmodeled runtime expressions, and classification limits) and `1.0.28.json` (SHA-256 `d7804414ba7734dfe493017e52ac3148375acedffddff9c4ce2cfd38312ef75e`) with all 20 exclusion `reason` strings aligned to their exact `row` and `classification`.

## Plan Change Log

- **Loopback 1 (from Pass 1 `quick` review):**
  - *Triggering findings:* (1) `intent_gap` — parent `HEAD` rebased from `e008b053` (Builds `d4d4ba5d`) to `8f60f1d5` (Builds `9168d852`), and completing all 18 roots revealed 33 additional upstream-removed stale allowances (49 total vs. 16 in frozen Decision 2A); maintainer confirmed explicit approval of `8f60f1d5` (`9168d852`) and all 49 retirements. (2) Four changed `addExclusions` entries had mismatched classification names in `reason`. (3) `1.0.28-approval.json` lacked per-file `sourceReview` entries with prior revision/digest, reviewed change details, and unmodeled runtime expressions per `README.md` §Versioned changes step 5. (4) `Verification` listed a two-argument `scan-evidence-secrets.py` invocation that fails `directory-required-no-links`.
  - *Amended:* Updated `baseline_revision`, `<frozen-after-approval>`, `Code Map`, `Tasks & Acceptance`, `Design Notes`, and `Verification` to bind `8f60f1d5` (`9168d852`), all 49 stale retirements, exact `reason`/classification parity, per-file `sourceReview` in `1.0.28-approval.json`, and two separate single-directory `scan-evidence-secrets.py` verification commands.
  - *Known-bad states avoided:* Never attribute unpresented pins or unpresented stale retirements to earlier approval; never copy a wrong classification label into an exclusion `reason`; never omit per-file diff/unmodeled-expression limits from a v2 receipt; never pass a file path to `scan-evidence-secrets.py`.
  - *KEEP:* Exact 20 exclusions / 108 allowance renewals / 5 exact hash-bound non-proprietary allowances across the 3 actively scanned files; deterministic generation via `check.py` (`load_policy`, `Tree`, `Workspace`, `Resolver`, `compilation_closure`); byte-exact preservation of `baseline.json`, `legacy-receipts.json`, `1.0.1`–`1.0.27`, prior receipts, `check.py`, `test_census.py`, `src/`, and `references/`.

## Review Triage Log

### Pass 1 (`quick`) — Verdicts: high: 1, medium: 2, low: 1, false: 0, maybe-false: 0

| # | Location | Verdict | Route | Evidence |
| --- | --- | --- | --- | --- |
| 1 | `1.0.28.json`, `1.0.28-approval.json` (L6-43) | `high` | `intent_gap` | Confirmed: `HEAD` rebased from `e008b053` (Builds `d4d4ba5d`) to `8f60f1d5` (Builds `9168d852`), and completing all 18 roots revealed 33 additional upstream-removed stale allowances (49 total vs 16 in frozen Decision 2A). Claiming direct owning-maintainer approval for unpresented pins and 33 unpresented removals violates `README.md` §Versioned changes step 1 and conflicts with `<frozen-after-approval>`. |
| 2 | `1.0.28.json` (L4483, L4593, L4604, L4637) & `1.0.28-approval.json` | `medium` | `patch` (subsumed by loopback) | Confirmed: 4 of 6 changed `addExclusions` entries name a different classification in `reason` than their own `row`/`classification` fields (`eng/verify-story-5.4.ps1`, `quality.yml`, `release-readiness-cases.json`, `Projects/ci.yml`). |
| 3 | `1.0.28-approval.json` (L35-43, L4511-4732) | `medium` | `bad_plan` (subsumed by `intent_gap` loopback) | Confirmed: `sourceComparison` has only aggregate counts and omits per-file prior revision/digest comparison, reviewed change summaries, and unmodeled runtime expressions required by `README.md` §Versioned changes step 5 (cf. `1.0.24-approval.json` `sourceReview`). |
| 4 | `story-amend-proprietary-surfaces-census-for-synced-submodules-plan.md` (L66, L74, L96, L111) | `low` (plan text) / `medium` (`Verification` command) | `bad_plan` (subsumed by `intent_gap` loopback) | Confirmed: `scripts/scan-evidence-secrets.py` (L121-122, L190-193) accepts a single directory argument and rejects a second file path; `Code Map`/task text also drifted from `Implementation Notes`. |

### Pass 2 (`quick`) — Verdicts: high: 0, medium: 0, low: 0, false: 0, maybe-false: 0

- No findings; all requirements (`REQ-01`–`REQ-07`), policy/receipt hashes, per-file `sourceReview` entries, exclusion `reason` parity, compilation closures, stale retirements, and boundary invariants verified clean.

## Design Notes

- **Exact allowances over file exclusions for the 3 new files:** All 5 new observations are cleanly isolated (`docs/architecture/public-surface-compatibility-inventory.json` -> `Hexalith.EventStore.Admin.Cli` as `G4` `compatibility-publication-or-route`; `private-engine.sh` -> 3 embedded Python variable names `engine_image`, `redis_image`, `sdk_image` as `PE05` `qualification-evidence-tooling`; `run_stage_p6_import.sh` -> embedded Python expression `cs.get` as `PE03` `existing-platform-composition-tooling`). Recording them in `addAllowances` with exact file `sha256` keeps all 3 files actively scanned so any future real MCP/CLI or container identity still fails closed, unlike a `scope: "file"` exclusion.
- **Projects `unavailable-local-import` resolution:** Simulated scanning of all 7 error-affected repos confirmed that renewing `references/Hexalith.Projects :: src/PlatformMtlsHelpers.targets` (byte-identical to `1.0.25`) resolves both `Hexalith.Projects.AppHost` and `Hexalith.Projects.PackageFixtures.AppHost` import errors cleanly and reveals zero new candidates or drifts across all 49 `Hexalith.Projects` candidates.
- **Per-file `sourceReview` and exact `reason` parity (`README.md` §Versioned changes step 5):** Every entry in `addExclusions` must state its own exact `classification` in `reason` (never a sibling file's classification). `1.0.28-approval.json` includes `sourceReview.exactFileReview` (modeled on `1.0.24-approval.json`) listing all 20 excluded files with `lastPinnedComparison` (`revision`, `sha256`, `numstat`), `sameBytesPreviouslyApproved`, `rationale`, and — for opaque scripts/workflows/targets — `unmodeledRuntimeExpressions` and `classificationLimits` ("enumeration and hashes do not prove runtime behavior").
- **Deterministic generation:** Use a short ephemeral Python script (in `/tmp`, never committed) importing `check.py`'s `load_policy`, `Tree`, `Workspace`, `Resolver`, and `compilation_closure` to build `1.0.28-approval.json` and `1.0.28.json`, guaranteeing byte-exact digests and zero manual transcription errors.

## Verification

**Commands:**
- `python3 -m unittest discover -v -s tools/proprietary-surfaces/v1 -p 'test_*.py'` -- expected: exit 0, 234 tests OK.
- `python3 tools/proprietary-surfaces/v1/check.py --output /tmp/mcpcli-census.json` -- expected: exit 0, `status: "passed"`, `errors: []`, `stale: []`, 0 rejected surfaces.
- `python3 scripts/scan-evidence-secrets.py --receipt /tmp/mcpcli-census-amendments-secret-scan.json tools/proprietary-surfaces/v1/amendments` -- expected: exit 0, 0 findings.
- `rm -rf /tmp/mcpcli-census-report-dir && mkdir -p /tmp/mcpcli-census-report-dir && cp /tmp/mcpcli-census.json /tmp/mcpcli-census-report-dir/census.json && python3 scripts/scan-evidence-secrets.py --receipt /tmp/mcpcli-census-report-secret-scan.json /tmp/mcpcli-census-report-dir` -- expected: exit 0, 0 findings.
- `git status --short && git diff --name-only` -- expected: only `amendments.json`, `amendments/1.0.28.json`, `amendments/1.0.28-approval.json`, `README.md` (and this plan file) changed; zero modifications to prior amendments/receipts, `baseline.json`, `legacy-receipts.json`, `check.py`, `src/`, or `references/`.
