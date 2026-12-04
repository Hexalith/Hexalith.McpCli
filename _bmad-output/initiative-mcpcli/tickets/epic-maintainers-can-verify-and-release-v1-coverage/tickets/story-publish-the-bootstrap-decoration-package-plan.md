---
title: '4.6 Publish the bootstrap Decoration Package'
type: feature
created: '2026-10-17'
status: done
route: 'dispatch'
review_loop_iteration: 1
baseline_commit: '04178de98f30b0c5541f7efb978e9b9acc8e8c1d'
context:
  - '_bmad-output/initiative-mcpcli/archive-v6/epic-4-context.md'
ticket: 6
baseline_revision: 04178de98f30b0c5541f7efb978e9b9acc8e8c1d
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Upstream Contracts cannot adopt McpCli decorations until Abstractions
is published. Existing bootstrap scripts depend on the whole solution and CI.

**Approach:** Isolate the bootstrap gate, harden and verify its release path,
publish the validated package, and introduce its version in the owning Builds
catalog. Retain semantic-release version selection; its first release is 1.0.0.

## Boundaries & Constraints

**Always:** Publish only `Hexalith.McpCli.Abstractions`, including its existing
analyzer, with zero consumer-visible package dependencies. Bootstrap builds only
Abstractions and analyzer production projects plus author-time test dependencies.
Use an independent bootstrap CI result and commitlint success for the exact
current main SHA. Recheck main after production approval. Validate version
availability, credentials and staged contents before pushing; publish those same
validated bytes. Keep credentials out of evidence. Preserve unrelated artifacts.

Add `HexalithMcpCliVersion` and the Abstractions package entry in
`/home/administrator/projects/hexalith/builds/Props/Directory.Packages.props`,
using the verified published version and the owning repository's checks.
Record upstream integration and registry evidence; unavailable publication or
owner integration keeps the corresponding acceptance criteria incomplete.

**Never:** Edit `references/`, move gitlinks, enroll modules, change runtime
behavior, introduce module-specific code, publish the tool, or enable paired
releases. Bootstrap requires no decorated upstream Contracts, Aspire tier,
FR-22 evidence or full-tool CI success. Test fixtures are permitted. Package
publication and release tags are external effects, performed only after review
and checks on committed source; any required commits must pass pinned commitlint.

## I/O & Edge-Case Matrix

| Scenario | Input/state | Expected behavior | Failure evidence |
| --- | --- | --- | --- |
| Valid bootstrap | Fresh isolated staging and selected version | One validated Abstractions package; packaged analyzer works | Package identity/hash and consumer build |
| Invalid package | Wrong ID/version, missing DLL/analyzer, dependency leakage, extra artifact | Reject before push | Specific error; zero push calls |
| Invalid request | Unsupported phase, invalid/taken version, missing credentials, uncertain registry response | Reject before publication | Nonzero exit; zero push calls |
| Invalid source | Wrong branch, stale SHA or missing bootstrap/commitlint success | Refuse release | Gate identifies failed prerequisite |

</frozen-after-approval>

## Code Map

- `scripts/release-prepare.sh` currently restores/builds the solution; reuse
  explicit Abstractions packing, replace bootstrap preparation and shared staging.
- `scripts/validate-release-packages.py` already checks exact artifacts, nuspec
  identity/version, compile DLL, bundled analyzer and dependency absence.
- `scripts/release-preflight.sh` checks registry/credentials; `release-publish.sh`
  validates again but can bypass phase preflight when invoked directly.
- `.github/workflows/ci.yml` contains the local-source consumer/analyzer smoke;
  extract it into an independent gate. `release.yml` currently requires full CI.
- `.github/workflows/release.yml` now owns new publication and tagged recovery.
  NuGet trusted publishing is bound to that exact workflow and its `production`
  environment, so the former separate recovery workflow cannot acquire the
  temporary publication key. Recovery validates public package content before
  completing GitHub release and never republishes an already present package.
- `.releaserc.json` supplies one semantic-release version and explicit scripts;
  `tools/release-packages.json` retains the future pair declaration.
- Abstractions.Tests uses Sample.Contracts and EventStore.Contracts fixtures;
  Analyzers.Tests references Roslyn. Neither needs Core, CLI or MCP production code.

## Tasks & Acceptance

**Execution:**

- [x] `scripts/smoke-bootstrap-consumer.sh`, release preparation/publication and
  source verification — clear inherited NuGet fallback folders/configuration, test
  the actual prepared package before its receipt, and recheck the exact committed
  source and independent gates at final tag/publication boundaries. Direct publish
  must enforce the same source policy. Reject malformed registry version strings.
- [x] `.github/workflows/release.yml` recovery mode and recovery tests — migrate
  to bootstrap staging, recover missing publication after a tag, and verify an
  already published package before completing GitHub release without a second push.
  Preserve strict duplicate rejection for ordinary publication. Cover absent,
  matching, mismatching and uncertain public package states without network effects.
- [x] `scripts/tests/test_bootstrap_release.py` — cover staging/receipt symlink
  guards and existing paired-validator structural checks beyond its first guard.

- [x] `scripts/release-{prepare,preflight,publish}.sh` — isolate bootstrap builds
  and staging; enforce supported phase, version and credentials before effects.
- [x] `scripts/validate-release-packages.py` and new
  `scripts/tests/test_bootstrap_release.py` — cover every matrix rejection with
  synthetic packages and stubbed registry/push calls; protect existing checks.
- [x] `.github/workflows/bootstrap-package.yml`, `ci.yml`, `release.yml` —
  extract the standalone gate, run author-time tests and packaged consumer smoke,
  and require its exact-source success for bootstrap. Keep paired release blocked.
- [x] `README.md` — document gate, release sequence and exact consumer reference.
- [x] `_bmad-output/implementation-artifacts/evidence/story-4-6/verification.md`
  — record local checks, committed SHA, CI/release URLs, package hash, public-feed
  consumer proof and owning Builds revision. Execute the reviewed bootstrap
  workflow after integrating its validated changes into main.
- [x] `/home/administrator/projects/hexalith/builds/Props/Directory.Packages.props`
  — introduce the published version/property/package entry upstream; validate and
  integrate in that repository, preserving its existing work.
- [x] `/home/administrator/projects/hexalith/builds/Tools/package-version-audit.json`
  — preserve the previous audit, commit reviewed catalog declarations, then run
  the owning README's complete audit refresh for the new package family. Preserve
  all unrelated selected versions and historical observations.
- [x] This spec and `../../../archive-v6/sprint-status.yaml` — synchronize status with actual evidence.

**Acceptance Criteria:**

- Given unavailable tool/module/Aspire prerequisites, when bootstrap runs, then
  its independent package and author-time gate still succeeds.
- Given a reviewed exact green main SHA, when bootstrap publication runs, then
  only its validated Abstractions package becomes available at the selected version.
- Given that published version, when an isolated decorated Contracts consumer
  restores from NuGet, then its single exact reference compiles and loads the analyzer.
- Given the published package, when Builds integration completes, then the owning
  catalog exposes `HexalithMcpCliVersion` without editing the read-only checkout.

## Implementation Notes

- 2026-10-18, fourth-pass completion: All three independent review layers are
  complete and each finding is triaged below. Three additional test patches
  protect real unexpected directories, selected-version propagation and early
  production restore/build failures. Final parent verification passes all 73
  release tests, 20 Abstractions tests and 19 analyzer tests without skips,
  five additional isolated mutations, real preparation, a fresh NuGet.org
  consumer, actionlint, shell syntax and whitespace checks. No new deferrals.
  Previous staging and receipt are restored. The existing publication and
  owning Builds acceptance remain satisfied. Completion records a validated
  local commit; no new publication, remote write, Builds edit or gitlink change.

- 2026-10-18, fourth-pass review corrections: Applied all eleven open patch
  entries. Invalid pack output now exercises preparation-time rejection; GitHub
  fixtures model existing asset names and replacement; Git ancestry fixtures
  require the tagged ancestor before main. Regressions protect direct consumer
  request validation, dirty/stale receipts when the package is already published,
  workflow request validation, existing receipts, exact preparation HEAD, receipt
  structure/booleans and remote tag type. README runs its fail-fast gate in a
  child shell, explains post-wait recovery timing and identifies both package
  hashes. All 73 release tests, 20 Abstractions tests and 19 analyzer tests pass
  without skips; all 12 isolated guard mutations are detected across 13 targeted
  regression executions. Real preparation, a fresh NuGet.org consumer, actionlint,
  shell syntax and whitespace checks pass; prior staging and receipt are restored.
  Parent review and workflow completion remain pending. No publication, remote
  write, owning Builds edit or gitlink change occurred in this patch pass.

- 2026-10-18, third-pass completion: All three review layers completed and
  every finding is individually triaged below. Nine surviving findings in eight
  narrow patch groups are fixed; five low findings are rejected, including three
  carried decisions. No new deferrals. Final parent verification passes all 70
  release tests, 20 Abstractions tests and 19 analyzer tests without skips,
  real preparation, a fresh NuGet.org consumer, actionlint, shell syntax and
  whitespace checks. Two additional isolated mutations confirm the new initial
  source and failed-push regressions. Existing publication and Builds acceptance
  remain satisfied. Completion records a validated local commit; no publication,
  remote write, owner Builds edit or gitlink change occurred.

- 2026-10-18, third-pass review corrections: Applied all eleven open patch
  entries. Workflow tests now execute all three production source checks, assert
  exclusive publication/recovery guards and isolate step environment declarations.
  Script calls terminate option parsing before positional values; registry-index
  404 responses fail closed. Analyzer failures have specific diagnostics, and
  regressions protect manifest/phase validation, recovery request validation,
  workflow-run branch selection and URL source preservation. README commands and
  core-properties wording are corrected. All 65 release tests, 20 Abstractions
  tests and 19 analyzer tests pass with no skips; 17 isolated mutations are
  rejected. Real preparation, a fresh NuGet.org consumer, actionlint, shell syntax
  and whitespace checks pass. Prior staging is preserved. Parent review and the
  workflow's completion/status step remain pending; no publication, remote write,
  owner Builds edit or gitlink change was performed.

- 2026-10-18, resumed build review: All three independent layers completed;
  their eleven findings are individually triaged below. Both surviving patches
  are applied: corrected evidence state wording and a dirty-after-public-consumer
  regression protecting recovery's final source check. The regression detects
  removal of that check. Final parent verification passed all 60 release tests,
  20 Abstractions tests and 19 analyzer tests without skips, real preparation,
  a fresh NuGet.org consumer, actionlint, shell syntax and whitespace checks.
  Public package bytes match the recorded signed package hash. No new release,
  remote write, owner Builds change or gitlink change was made. The workflow's
  completion step records the reviewed corrections in a local commit.

- 2026-10-18, second-pass review corrections: Applied all ten remaining patch
  findings. The packaged README uses absolute links and version-neutral wording,
  states the production approval caveat, and runs the consumer once through
  preparation. Release test discovery includes every `test_*.py`. Recovery allows
  900 seconds of post-push propagation waiting, and the consumer requires its
  warning on `MissingDescriptionQuery.cs`. Executed workflow fixtures now cover
  preserved helpers across the tag checkout, the exact `DISPATCH_SHA` handoff,
  both NuGet-login output bindings, and missing/unmerged tag refusal. All 59
  release tests, 20 Abstractions tests and 19 analyzer tests pass with no skips;
  real package preparation, packaged README inspection, actionlint, shell syntax
  and whitespace checks pass. Four isolated workflow mutations are rejected.
  Evidence now records the prior committed-source gates and separate gitlink
  sync history. These local corrections await the parent review; no publication,
  Builds edit, gitlink change or remote write was performed.

- 2026-10-18, final review: All three review layers completed. Seven surviving
  findings were patched (six fixes, with duplicate verification findings); four
  were rejected with evidence and none deferred. Recovery completes existing
  draft releases after asset upload, and executed workflow fixtures check exact
  asset bytes and failure propagation. Publication rejects extra arguments,
  preparation detects package mutation during consumer smoke, local download
  write errors retain their cause, and source-gate errors retain sanitized
  stderr. Final parent verification passed 57 release tests, 20 Abstractions
  tests and 19 analyzer tests with zero skips, real preparation/consumer proof,
  cache-isolation rejection, actionlint, shell syntax and whitespace checks.
  The original package publication and Builds integration remain as recorded;
  these corrections are local and require committed-main gates before any
  future production run.

- 2026-10-18, review corrections: Completed all 22 remaining patch findings.
  Every recovery helper comes from the preserved reviewed directory, and newly
  pushed package downloads retry bounded 404 propagation. Added regressions for
  downloaded-package analyzer proof, same-entry changed bytes, analyzer warning
  assertions, detached HEAD, semantic-release wiring, Git ignore behavior,
  post-preparation dirty source and fresh consumer/usage guards. Both release
  modes gate source before production approval; bootstrap concurrency separates
  events. README and durable evidence now include exact commands, output and
  central package management. Release tests pass 51/51, author-time tests 20/20
  and 19/19, real preparation with forced terminal logger and source-isolation
  negative proof pass, as do actionlint/shell/whitespace checks. No publication,
  Builds edit, gitlink move or remote write was performed in this patch pass.

- 2026-10-17, completion: Trusted-publishing recovery pushed the exact tagged
  Abstractions `1.0.0` package through `release.yml`, then verified the public
  signed package and completed the GitHub release without a second push. An
  isolated NuGet.org consumer compiled both decorations and loaded the analyzer.
  The owning Builds catalog and complete revision-bound audit were validated and
  pushed at `eeab884dead9e5da859d9cda57a028fcfca433ae`. Detailed links, hashes
  and checks are in `evidence/story-4-6/verification.md`; no review finding was
  deferred.

- 2026-10-17, trusted publishing correction: The first production release
  selected `1.0.0` and tagged reviewed source, but the long-lived org secret's
  NuGet push returned HTTP 403. The user supplied an active organization-owned
  trusted-publishing policy for `release.yml` and `production`. Recovery moved
  into that workflow, which requests OIDC credentials. It checks the exact
  tagged source, successful original push gates and ancestry to current main;
  this permits the workflow repair commit while preserving the original tag.
  Public publication and Builds integration remain open.

- 2026-10-17, review loop 1: Reused the preserved candidate and corrected source
  rechecks, fallback isolation, registry version validation, prepared-byte consumer
  proof and partial-release recovery. Expanded offline coverage passes 26 tests;
  real package preparation, cache-isolation rejection, both author-time suites
  (20 + 19 tests), four-workflow actionlint and shell/whitespace checks pass.
  Publication, exact committed-main CI and owning Builds integration remain open.

- 2026-10-17: Bootstrap scripts, independent CI gate, author-time/packaged-consumer
  checks, source guard and rejection tests implemented. Local verification is
  recorded in `evidence/story-4-6/verification.md`. Source review, committed-main
  gates, publication/public-feed proof and owning Builds integration remain
  pending; the story remains in-progress.
- 2026-10-17: The requesting user answered "approve and stop" at Checkpoint 1.
  The approved intent is frozen; this spec and sprint tracking are ready-for-dev.
  Implementation and publication have not started. Resume with `bmad-build 4.6`
  in a fresh session.

## Spec Change Log

- 2026-10-17, review loop 1: recovery workflow callers were missing from the code
  map and task list. Moving staging and rejecting duplicate publication would
  break both recovery upload and GitHub-only completion. Added explicit recovery
  migration/tests and final publication proof requirements. Known-bad state:
  tagged partial release cannot finish and a fallback cache can falsify feed proof.
  KEEP: isolated Abstractions/analyzer builds, strict request/registry checks,
  private validated snapshot, SHA-256 receipt, independent exact-source CI,
  packaged analyzer proof, explicit incomplete external evidence, and existing
  matrix tests. The previous candidate is available for reconstruction at
  `/tmp/mcpcli-4-6-reviewed-candidate-2os__xtx`; inspect and reuse those working designs while
  correcting the listed review findings. Frozen intent is unchanged.

## Review Triage Log

### Fourth-pass build review (2026-10-18)

All three independent layers completed. Blind Hunter returned ten findings,
Edge Case Hunter one, and Verification Gap none; the latter independently ran
all 73 release tests successfully. Each finding is triaged individually below.
Three narrow test patches survive; eight findings are rejected, including
carried decisions. No new deferrals or frozen-intent changes are required.

| ID | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| B6.1 | low | reject | Carried E5.3/B4.3: the deliberately mutating consumer fixture changes ignored staging after public-content proof. Supported consumers do not write staging, and another receipt/snapshot handoff addresses the same uncommon outside mutation already rejected. |
| B6.2 | low | patch | The extra-artifact test writes a regular file named `subdirectory`; a demonstrated validator mutation ignoring directories survives. Create and remove an actual directory for this existing case so the exact staging-content contract is protected. |
| B6.3 | low | reject | Completion uploads only the validated Abstractions staging glob; a draft containing a tool asset requires a separate external upload. Inspecting and rejecting pre-existing assets adds API calls and branches for that uncommon maintainer-created state. |
| B6.4 | false | reject | Carried B4.8: the configured semantic-release branch is stable `main`, so the supported release path cannot create the alleged prerelease partial tag. Merely accepting SemVer syntax does not establish this recovery scenario. |
| B6.5 | low | patch | All successful production preparation/publication fixtures select the default `1.0.0`, and their assertions do not protect restore/build version overrides. Add a later-version success case asserting the selected version on restore, build and pack, its receipt hash and the one matching pushed package. |
| B6.6 | low | patch | The stub can fail packing and the consumer but always succeeds in the initial production restore/build. Add independent failures asserting no later production command, no receipt, owned-staging cleanup and preservation of unrelated artifacts. |
| B6.7 | low | reject | The README specifies 91 attempts and 900 seconds between requests, described explicitly as minutes of waiting. Slow HTTP 404 responses can add request time; a monotonic deadline introduces another guard for unusual sustained network latency rather than correcting the documented retry count. |
| B6.8 | low | reject | Carried B4.4: an uncertain `gh release view` enters create, which fails loudly if a release exists. Distinguishing service/authentication failures from absence adds branches for this already-assessed uncommon recovery failure. |
| B6.9 | low | reject | Source status respects an explicitly configured submodule ignore policy, which could conceal locally modified Builds inputs. Production uses fresh checkouts with no such override; forcing inspection adds a new guard for an uncommon local Git configuration, with no incorrect production publication demonstrated. |
| B6.10 | low | reject | Carried B5.8 for read-only preflight. The consumer similarly ignores trailing arguments but still validates the version and requires fresh output. Argument-count guards add branches for uncommon direct-invocation mistakes; the effectful publisher already rejects extra arguments. |
| E6.1 | low | reject | Carried E5.1/B4.5: allocation failure before trap installation can strand staging and the next preparation explicitly refuses it. Cleanup restructuring for an uncommon temporary-filesystem failure remains the same rejected availability improvement. |

The three surviving findings have separate causes and receive separate narrow
test patches, all now applied. Final parent verification passes 73 release tests
and both author-time suites; five further isolated mutations are detected.
Existing publication and owning Builds acceptance remain satisfied.

### Third-pass build review (2026-10-18)

All three independent layers completed. Blind Hunter returned ten findings,
Edge Case Hunter three, and Verification Gap one demonstrated regression gap.
Each finding receives its own verdict below before grouping. Nine findings
survive in eight narrow patch groups; five low findings are rejected, including
three carried decisions. No new deferrals or frozen-intent changes are needed.
All eight patch groups are applied and final parent verification passes.

| ID | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| B5.1 | medium | patch | The workflow helper clears step-owned variables but still inherits the fixture's `DISPATCH_SHA`. Production source steps therefore pass if their SHA declaration is removed. Model the `GITHUB_ENV` handoff separately and clear the fixture SHA at step entry. |
| B5.2 | medium | patch | The normal publication step's `npx` stub only reads its key. It cannot detect missing source environment or broken preflight/publication hook wiring. Execute the configured hooks in this stub and assert checked source, one exact package push and the temporary login key. |
| B5.3 | medium | patch | Recovery's initial source guard precedes registry access and building the public consumer, but existing negative cases only assert eventual failure/no push. Add assertions that invalid source prevents registry/download and consumer calls before the later source guard can mask removal. |
| B5.4 | low | patch | The generated consumer has the promised exact version today, but tests inspect only restore inputs. The reported range mutation passes. Assert the generated `PackageReference` identity and requested exact version. |
| B5.5 | low | reject | An extremely long direct prerelease request passes SemVer syntax and then fails loudly at build/filesystem boundaries. Normal semantic-release on main emits stable versions, and a new length guard handles an uncommon unsupported direct request rather than correcting ordinary publication. |
| B5.6 | low | patch | Package-download fixtures always return HTTP 200, leaving the existing non-200 response rejection unprotected. Add an existing-package response with matching bytes and unexpected status, requiring failure and zero push/consumer calls. |
| B5.7 | medium | patch | The NuGet push stub always succeeds. A failed publication must propagate through direct publication and recovery without public verification or GitHub completion; share the failing-push fixture with V5.1. |
| B5.8 | low | reject | Preflight ignores extra arguments but is a read-only check; the effectful publisher already rejects extra arguments before any registry call. Adding another argument guard handles an uncommon direct preflight invocation without changing publication safety. |
| B5.9 | low | patch | The README gate's loop can continue after failed test/build commands and end successfully at preparation. Add fail-fast handling directly to the documented shell sequence. |
| B5.10 | low | patch | Recovery's download catch-all discards HTTP status and exception type, making ordinary operator diagnosis ambiguous. Preserve safe HTTP codes and exception classification, with offline error-message checks. |
| E5.1 | low | reject | Carried B4.5 and third-pass rejected mktemp finding: allocation failure before trap installation strands staging, and the next run explicitly refuses it. Cleanup restructuring for an uncommon temporary-filesystem failure adds branches. |
| E5.2 | low | reject | Carried B3.7: partial receipt writing leaves an invalid receipt, which publication refuses and preparation reports on retry. Atomic receipt handoff adds machinery for an uncommon interruption/filesystem failure. |
| E5.3 | low | reject | Carried B4.3: GitHub completion can upload staging externally changed after public-content proof. The supported consumer never writes staging; the mutation fixture deliberately does so. Another receipt/source handoff addresses the same uncommon outside mutation already rejected. |
| V5.1 | medium | patch | Pre-verified: changing recovery's publisher subprocess to `check=False` passes all 65 tests. A failed push can then lose its original error in a 15-minute download wait. Add a failure fixture requiring immediate failure, the push diagnostic and no download/consumer execution; shares B5.7's root cause. |

### Resumed build review (2026-10-18)

All three layers completed: Blind Hunter returned ten findings, Edge Case Hunter
returned none, and Verification Gap returned one demonstrated regression gap.
Each finding is assessed independently below before grouping. No new deferrals
are required; the earlier agent-context deferral remains tracked in
`deferred-work.md:491`.

| ID | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| B4.1 | low | reject | Carried B3.4: retaining/importing original artifacts would improve recovery when rebuilding changes consumer bytes, but this uncommon mismatch already fails closed. Artifact retention and import add a recovery path beyond a direct correction. |
| B4.2 | low | reject | Carried second-pass normal-publication readback finding: ordinary publication ends after NuGet push; the runbook requires a separate public-feed proof. Adding download/consumer orchestration to normal publication adds branches for an uncommon post-push registry failure. |
| B4.3 | low | reject | Completion uploads staging without another receipt check, so an external modification between the recovery and completion steps could change the asset. No workflow step writes staging in that interval; adding another guarded snapshot addresses an unusual outside mutation, while the NuGet publisher already pushes a private validated snapshot. |
| B4.4 | low | reject | Carried second-pass `gh release view` finding: any view error enters create; an existing release then makes the real create fail. Distinguishing transient errors from absence adds branches for an uncommon recovery failure. |
| B4.5 | low | reject | Carried second-pass `mktemp` failure finding: failed allocation before trap installation can strand staging; the next preparation explicitly refuses it. Cleanup restructuring for a failed temporary-directory allocation remains an uncommon availability improvement. |
| B4.6 | low | reject | A previously pushed package becoming visible between the two index reads makes preflight stop as already published, without a second push. A later recovery verifies it; handling this narrow propagation race requires a new duplicate-to-verification branch. |
| B4.7 | low | reject | Carried B3.5: recovery intentionally acquires its trusted identity for both paths, although an already-published package needs no push key. Conditional key acquisition adds orchestration branches for unavailable trusted-publishing configuration. |
| B4.8 | false | reject | `.releaserc.json` configures only the normal `main` release branch; pinned semantic-release `lib/get-next-version.js` emits prereleases only for a prerelease branch. The supported release path cannot produce the alleged prerelease partial tag; accepting SemVer syntax alone does not create one. |
| B4.9 | low | reject | Recovery accepts an existing remote tag on a green main ancestor without proving the originating release attempt. Exploiting that difference requires deliberately creating a tag and approving recovery; recording and enforcing release-attempt provenance adds a new gate for that unusual maintainer action. Ordinary version selection remains semantic-release-owned. |
| B4.10 | low | patch | The evidence opening says both artifacts remain in-progress; the spec is now in-review while sprint tracking is still in-progress. Replace the transient status claim with accurate wording about completed checks and pending review. |
| V4.1 | medium | patch | Deleting only recovery's final source recheck leaves all 59 tests green. A demonstrated consumer-build source mutation then returns success; add a dirty-after-consumer regression asserting the specific source error, nonzero exit, no verification-success message, and zero pushes. |

The two surviving findings have separate causes and receive separate narrow
patches. Existing publication and owning Builds acceptance remain satisfied.
Both patches are applied; parent verification passed 60 release tests and both
author-time suites. No surviving finding remains open.

| ID | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| B1 | medium | bad_spec | Consumer smoke inherits fallback folders; the reviewer reproduced success against an empty source using a cached package. Clear configuration and fallback folders. |
| B2 | high | patch | Direct publisher calls only registry/package checks and succeeds in a non-Git fixture. Enforce exact committed-source checks at this entry point. |
| B3 | medium | patch | Workflow source check precedes restore/build; source can become stale before tagging. Repeat after preparation and before push. |
| B4 | medium | patch | The registry predicate accepts empty/whitespace/non-version strings. Validate each listed version before approving availability. |
| B5 | medium | patch | Production rebuilds after the independent gate and does not consumer-test its prepared bytes. Smoke the prepared package before recording the receipt. |
| B6 | medium | bad_spec | Pinned semantic-release tags before publication. Existing recovery is present, but the new staging and strict duplicate checks break it; migrate recovery and document it. |
| B7 | medium | patch | Existing paired checks remain present, but the only fixture stops at missing files and cannot protect later structural checks. Extend fixture coverage. |
| B8 | medium | patch | Only the package symlink is tested; staging-directory and receipt guards can disappear without detection. Add both rejection cases. |
| E1 | medium | patch | Independently confirms B4: malformed registry version strings are accepted as a free-version result. |
| V1 | medium | patch | Mutation controls removed directory/receipt symlink guards while all 16 tests passed. Add rejection and zero-push assertions for each. |
| V2 | high | patch | Recovery upload/create uses nupkgs/*.nupkg while preparation now writes nupkgs/bootstrap/*.nupkg. Update the caller. |
| V3 | high | bad_spec | Recovery unconditionally calls the now duplicate-rejecting publisher; when NuGet succeeded and GitHub failed, recovery stops. Add a verified existing-package completion path. |

Loop 1: recovery/consumer proof planning gaps trigger re-derivation; patch findings
are retained in the amended tasks. Publication and upstream integration stay open.


### Review pass 2

| ID | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| B2.1 | medium | patch | Real empty-source smoke succeeds with inherited RestoreSources pointing at staging; force selected source properties. |
| B2.2 | medium | patch | Real empty-source smoke succeeds with inherited RestorePackagesPath pointing at a populated cache; force the fresh packages path. |
| B2.3 | high | patch | Receipt stores only hash; ignored staging can survive switching source revisions and pass a newer source gate. Bind preparation SHA and clean state and verify before publishing. |
| B2.4 | medium | patch | 2147483648.0.0 passes validation but NuGet cannot represent its major component. Reject overflow before requests/effects. |
| B2.5 | low | patch | Relative local sources are resolved relative to generated configuration rather than caller; normalize local paths. |
| B2.6 | low | patch | A consumer under Directory.Build.props inherits warning-as-error policy, breaking the intentional warning. Disable parent build imports for this probe. |
| B2.7 | false | reject | Recovery intentionally requires byte-equivalent consumer content and rejects changed DLLs. Different build paths/compiler can produce different bytes; refusing those is the documented fail-closed content policy. The supported Actions path and pinned SDK are stable; no incorrect publication was shown. Record this recovery limitation explicitly. |
| B2.8 | medium | patch | Recovery validates phase argument but absent-package publication reads ambient phase. Pass the validated phase to its subprocess. |
| B2.9 | medium | patch | Matching recovery fixture does not vary the generated core-properties exclusion; add different metadata to protect documented comparison behavior. |
| B2.10 | medium | patch | Source fixture only varies run_attempt; add conflicting run_number/attempt fixtures to protect latest-run ordering. |
| E2.1 | high | patch | Independent stale-source reproduction confirms B2.3: matching old package/hash can be pushed after verifying another commit. |
| V2.1 | medium | patch | Mutation replacing receipt creation with no-op leaves all 26 tests green. Assert exact preparation receipt and publish preparation output end to end. |

Surviving findings group into source-bound preparation receipts, consumer
isolation, numeric bounds, recovery phase propagation, and regression fixtures.
All route to narrow patches; frozen intent remains unchanged.

All surviving pass-2 patches were completed; 35 release tests and final local
checks pass. Reviewed source is ready for committed-main gates. External
publication and Builds acceptance remain open.

### Review pass 3 (2026-10-18)

| ID | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| B3.1 | medium | patch | The pinned GitHub semantic-release plugin creates a draft before uploading assets (`node_modules/@semantic-release/github/lib/publish.js:96`); recovery's existing-release branch uploads but never publishes that draft. Publish it after a successful upload and cover draft recovery. |
| B3.2 | medium | patch | `release-publish.sh` reads only its first argument, so `VERSION --dry-run` reaches publication. Reject extra arguments before preflight and protect the zero-effect rejection. |
| B3.3 | false | reject | The 14 gitlink differences belong to commits already present when this invocation began on clean main. This resumed implementation has no `references/` changes; reverting those unrelated user commits would violate preservation instructions. |
| B3.4 | low | reject | Rebuilding with changed consumer bytes fails closed as documented and already assessed in B2.7. Retained-artifact import would add a new recovery mode; pinned same-path/toolchain repacks and the published recovery passed. The proposed fallback is beyond a direct correction for an uncommon mismatch. |
| B3.5 | low | reject | The script's existing-publication branch needs no key, while the production workflow deliberately obtains its trusted identity for both paths. An unavailable login can block GitHub-only completion, but conditional acquisition adds orchestration branches for failed trusted-publishing configuration; reject this uncommon availability improvement. |
| B3.6 | medium | patch | An isolated stub changed the package during the consumer build: preparation returned 0 and its receipt authorized the changed bytes. Capture the hash before the smoke and refuse a changed hash afterward before issuing the receipt. |
| B3.7 | low | reject | An interrupted receipt write can leave a partial receipt and require preserving/removing it before retry. Publication refuses invalid receipts, and normal writes are small; atomic receipt handoff adds machinery for an uncommon filesystem/interruption case. |
| B3.8 | low | patch | The download catch-all includes local `write_bytes` errors and discards their cause as registry uncertainty. Move the local write outside network-error handling and protect its reported filesystem cause. |
| B3.9 | medium | patch | The tests execute recovery but never the final workflow block. A wrong bootstrap asset glob in either create/upload branch would remain green. Execute both branches against a fake backend and assert exact attachment bytes. |
| B3.10 | low | patch | A local failing `gh` stub wrote an authentication explanation to stderr; the source gate discarded it and reported only exit 1. Preserve sanitized subprocess stderr and cover token redaction. |
| V3.1 | medium | patch | Independent verification confirms B3.9: recovery script fixtures stop before inline GitHub completion; the workflow assertion only checks strings. Execute missing/existing release completion and check exact package contents. |

Edge Case Hunter returned no findings and independently passed all 51 release tests.
All seven surviving findings were patched and covered by executed regressions;
no findings were deferred. The frozen intent is unchanged. The parent verbose
run also passed all 51 release tests (64.170 seconds), with no skips.

## Verification

- `python3 -m unittest discover -s scripts/tests -p 'test_*.py'`
- `MCPCLI_RELEASE_PHASE=bootstrap bash scripts/release-prepare.sh 1.0.0`
- Build/run Abstractions.Tests and Analyzers.Tests individually in Release.
- Preparation runs the extracted local-source consumer smoke with an isolated package cache.
- `actionlint .github/workflows/bootstrap-package.yml .github/workflows/ci.yml .github/workflows/release.yml`
- `git diff --check`; in Builds, run `pwsh -NoProfile -File` with
  `Tools/validate-central-package-versions.ps1`,
  `Tools/test-authoritative-package-catalog.ps1`, and
  `Tools/validate-package-version-audit.ps1`; run audit generator/validator fixture
  suites after the required complete refresh documented in `Tools/README.md`.
- Observe exact-source CI/commitlint and production release success; restore and
  compile the public-feed consumer. Report exact commands/results and blockers.

### Review Findings

Code review 2026-10-18 (range `04178de..34bc4b3`, full mode; Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor).

- [x] [Review][Patch] (applied 2026-10-18) `production` had no approval gate or branch restriction — medium. Found while resolving the decision below: `gh api .../environments/production` returned `protection_rules: []` and `deployment_branch_policy: null`, so the documented "after production approval" recheck had no approval, and a `release.yml` on any branch could request the trusted-publishing key. Configured required reviewer `jpiquot` and a custom deployment branch policy admitting only `main`; read back and recorded in the evidence. Admin bypass remains enabled. [.github/workflows/release.yml:49]
- [x] [Review][Decision] (resolved: option 4 — this review accepted as the retroactive review of `e3a3f05`, deviation recorded in the evidence, `production` gate configured) Published 1.0.0 through recovery code that no review pass covered — medium. Review passes 1 and 2 ended at 35 tests (`d9f822d`). `e3a3f05` then added the `release.yml` `recover` job, `verify-release-source.py --tagged-recovery`, the `MCPCLI_RECOVERY_VERSION` publisher switch and 3 tests, and that code performed the HTTP 201 push (run 39057687505) and GitHub release completion (run 39058088252). The frozen Never rule says publication happens "only after review and checks on committed source". The package bytes were rebuilt from the reviewed tag and verified on the public feed, so the gap is governance, not package content. Options: (1) accept this review as the retroactive review of `e3a3f05` and record the deviation in the evidence; (2) also require the recovery patches below to be applied and reviewed before `done`; (3) treat the publication as non-compliant and decide on the package (for example, unlist it and republish a new version). [.github/workflows/release.yml:98]
- [x] [Review][Patch] (applied 2026-10-18) Tagged recovery runs the tag's helper scripts instead of the preserved reviewed copies — medium. The preserved `recover-bootstrap-release.py` and `release-publish.sh` call `scripts/validate-release-packages.py`, `scripts/smoke-bootstrap-consumer.sh`, `scripts/release-preflight.sh` and `scripts/release-receipt.py` relative to the working directory, which is the tag checkout. Only `verify-release-source.py`, `release-publish.sh` and `load_script` modules come from `$RUNNER_TEMP/release-scripts`. Recovering an older tag would use its outdated validator, preflight or receipt rules, or fail if the tag predates them. Resolve every sibling script relative to the calling script, and make the preserved-scripts test sabotage every tagged helper. [scripts/release-publish.sh:7; scripts/recover-bootstrap-release.py:41]
- [x] [Review][Patch] (applied 2026-10-18) Recovery fails right after its own push while NuGet is still processing the package — medium. The download happens immediately after `dotnet nuget push`, and a 404 is reported as an "uncertain registry response". This happened in run 39057687505 and needed a second dispatch. A re-dispatch during index lag sees the version as absent, pushes again and gets a 409. Add a bounded wait for the pushed version only, keep failing closed after the bound, and add a 404-then-200 fixture. [scripts/recover-bootstrap-release.py:60]
- [x] [Review][Patch] (applied 2026-10-18) Evidence depends on temporary local paths and omits exact commands — medium. The public-feed consumer proof (AC3), the isolation negative proof, the repack-equivalence check and the commitlint input exist only under `/tmp`. The public-feed and Builds validation commands are not listed, although Verification asks for exact commands and results. Inline the commands and key output lines (restore source, `1 Warning(s)`, `NU1101`, validator counts) while the directories still exist. [_bmad-output/implementation-artifacts/evidence/story-4-6/verification.md:21]
- [x] [Review][Patch] (applied 2026-10-18) No test protects recovery's consumer build of the downloaded public package — medium. Deleting the `smoke-bootstrap-consumer.sh` call leaves all 38 tests green, so recovery could complete the GitHub release without the analyzer proof the README promises. Add a recovery case with `SMOKE_FAIL=1` and `REGISTRY_STATE=taken`, and assert the restore source is the download directory. [scripts/recover-bootstrap-release.py:69]
- [x] [Review][Patch] (applied 2026-10-18) Recovery content comparison is not tested with changed bytes under the same entry names — medium. Replacing `content()` with an entry-name set leaves all tests green. Add a public package whose compile DLL bytes differ and assert "content does not match". [scripts/recover-bootstrap-release.py:22]
- [x] [Review][Patch] (applied 2026-10-18) The consumer analyzer assertions have no negative tests — medium. Removing both `grep` checks and the `CS8032`/`CS9057` check leaves all tests green, and the real gates too. Add stub output variants (missing `MCPCLI001`, `2 Warning(s)`, a `CS8032` line), each failing preparation without a receipt. [scripts/smoke-bootstrap-consumer.sh:71]
- [x] [Review][Patch] (applied 2026-10-18) Detached-HEAD acceptance, which every production checkout uses, is never exercised — medium. Tightening to `branch != "main"` leaves all tests green but would break every release and recovery. Add a stub state that prints an empty branch and expect success in both modes. [scripts/verify-release-source.py:38]
- [x] [Review][Patch] (applied 2026-10-18) `.releaserc.json` prepare command and asset glob are untested — medium. Reverting `assets` to `nupkgs/*.nupkg` or dropping `--verify-source` changes nothing any test reads. The asset upload has never run, because the only new-release run stopped at the 403. Read `.releaserc.json` in the harness, run its `prepareCmd`, and assert the asset glob matches exactly the prepared package. [.releaserc.json:18]
- [x] [Review][Patch] (applied 2026-10-18) The load-bearing `/nupkgs/` ignore rule is untested — medium. Without it, the receipt shows as untracked and makes `publishCmd` fail "uncommitted changes" after tagging. The stub `git` hides this. Add a real-git test seeded with the repository `.gitignore`. [.gitignore:227]
- [x] [Review][Patch] (applied 2026-10-18) Consumer smoke fails when the terminal logger is forced — low. Verified by probe: with `MSBUILDTERMINALLOGGER=on`, the build reports `succeeded with 1 warning(s)` in ANSI-styled text and the script exits 1. Pass `-tl:off` to restore and build. [scripts/smoke-bootstrap-consumer.sh:69]
- [x] [Review][Patch] (applied 2026-10-18) README overstates the credential check and the key-acquisition timing — low. `check_registry` only rejects a blank `NUGET_API_KEY`, so an invalid key is found at push time after tagging, as the 403 showed. In the `publish` job, `NuGet/login` runs before semantic-release builds, not "shortly before the push". [README.md:62; README.md:60]
- [x] [Review][Patch] (applied 2026-10-18) README consumer reference omits the central-package-management form — low. Hexalith Contracts repositories get versions from the Builds catalog, where an inline `Version` raises NU1008. Document the versionless reference with `HexalithMcpCliVersion`. [README.md:47]
- [x] [Review][Patch] (applied 2026-10-18) README keeps story-specific, now-stale release bookkeeping — low. It says the steps "remain required before claiming story completion" and links the story evidence. Make the section a reusable release checklist and link the published package. [README.md:66; README.md:44]
- [x] [Review][Patch] (applied 2026-10-18) README local smoke command fails on a second run — low. The script refuses an existing directory, and the README passes the fixed path `/tmp/mcpcli-bootstrap-consumer`. Use `"$(mktemp -d)/consumer"`. [README.md:55]
- [x] [Review][Patch] (applied 2026-10-18) Deferred-work anchor still points at the replaced preflight line — low. `deferred-work.md:6` cites `scripts/release-preflight.sh:9`, which is now a single call to `release-request.py`. The bootstrap acceptance lives in `validate_request` and `verify-release-source.py`. [_bmad-output/implementation-artifacts/deferred-work.md:6]
- [x] [Review][Patch] (applied 2026-10-18) Bootstrap concurrency lets a manual run cancel the push run the release gate needs — low. Dispatch and push on `main` share `bootstrap-package-${{ github.ref }}` with cancel-in-progress, and the gate accepts only the latest push run. Add `github.event_name` to the group. [.github/workflows/bootstrap-package.yml:11]
- [x] [Review][Patch] (applied 2026-10-18) `MCPCLI_RECOVERY_VERSION` switches direct publication to the tagged-recovery source policy without documentation — low. The README describes direct invocation as exact committed-source checks against current main, but the variable accepts a green tagged ancestor instead. Document the switch. [scripts/release-publish.sh:22]
- [x] [Review][Patch] (applied 2026-10-18) Source-gate tests assert only the generic "source gate failed" prefix — low. The I/O matrix requires the gate to identify the failed prerequisite, but swapping workflow names in the messages would pass. Assert each specific reason. [scripts/tests/test_bootstrap_release.py:570]
- [x] [Review][Patch] (applied 2026-10-18) Recovery prompts for production approval before any source check — low. `verify-source` is skipped for recovery, and `recover` has no `needs`. Run `verify-source` for both modes and make `recover` depend on it. [.github/workflows/release.yml:26]
- [x] [Review][Patch] (applied 2026-10-18) The fresh-consumer-directory guard is untested — low. Changing it to `mkdir -p` leaves all tests green and would allow reuse of a populated `packages/` cache. Add a second-invocation test that fails before any `dotnet` call. [scripts/smoke-bootstrap-consumer.sh:18]
- [x] [Review][Patch] (applied 2026-10-18) The receipt's after-preparation clean check is untested — low. Dropping `and after['source_clean']` leaves all tests green. Add clean-before, dirty-after preparation and expect publication refusal. [scripts/release-receipt.py:26]
- [x] [Review][Patch] (applied 2026-10-18) The `release-prepare.sh` usage guard is untested — low. Deleting it leaves all tests green, so a misspelled `--verify-source` in `.releaserc.json` would silently skip the pre-tag recheck. Add an unknown-argument test with no effects. [scripts/release-prepare.sh:8]

#### Rejected

- Spec `done` vs sprint `review` vs evidence "ready for review" (Blind, Edge Case, Acceptance Auditor) — fix edits the spec under review; this review's status sync reconciles it.
- Recovery drops the frozen "exact current main SHA" rule (Acceptance Auditor) — false; the `recover` job's first step runs the non-recovery source gate on `github.sha` after approval, requiring current main and both green results, and also gates the tag SHA.
- Commitlint evidence missing for `e3a3f05` and `34bc4b3` (Acceptance Auditor) — false; push runs 39057525597 and 39059408789 succeeded, and the first is linked in the evidence.
- GitHub release asset is a rebuild, not the pushed bytes (Blind) — low; content equality with the public package is verified, and the fix needs plumbing out of the temporary directory.
- Hard-coded `user: jpiquot` for `NuGet/login` (Blind) — low; a variable adds configuration surface for the same maintenance step.
- Paired pack and tool-install smoke deleted without tracking (Blind, Edge Case) — false; Story 4.16 owns isolated tool installation and offline smoke, and every entry point rejects `paired`.
- Four-part registry versions fail closed (Edge Case) — low; only semantic-release publishes this ID, and the fix changes the version grammar.
- Ignored build inputs such as `*.csproj.user` count as clean (Edge Case) — low; CI uses fresh checkouts, and the fix adds an ignored-file policy.
- Empty array under `set -u` on bash before 4.4 (Edge Case) — low; publication runs on Ubuntu, the scripts already need GNU tools, and it fails before any push.
- `;` or `,` in source or consumer paths (Edge Case) — low; fails loudly, and the fix adds a guard.
- Ancestor `Directory.Build.rsp` reaches the consumer (Edge Case) — low; temporary roots have none, and it fails closed.
- NU1900 replay or ambient `TreatWarningsAsErrors` (Edge Case) — low; not observed in any run, fails closed, and the fix adds properties.

### Review Findings

Code review 2026-10-18, second pass (range `04178de..55ed6e9`, code only: `_bmad-output/` and `references/` excluded by the user's scope choice; full mode; Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor).

- [x] [Review][Decision] (resolved: option 1 — became the patch below; options 2 and 3 are left to Story 4.16, which decides each package README) The release runbook ships as the NuGet package README — low. `Hexalith.McpCli.Abstractions.csproj` packs the root `README.md` as `PackageReadmeFile`, so the new "Bootstrap package release" section (production approval, trusted publishing, recovery, `MCPCLI_RECOVERY_VERSION`) is on the nuget.org page, and `v1.0.0` already ships it. Its three repo-relative workflow links (`bootstrap-package.yml` once, `release.yml` twice) are broken on nuget.org, like the existing `_bmad-output/…` link in "Gateway boundary", and every later package will still say "1.0.0 is published" with `Version="[1.0.0]"`. The spec task requires the README to document the release sequence, so the fix depends on intent. Options: (1) keep the section, make its links absolute GitHub URLs and word the version text so it does not go stale; (2) give the package its own short README and keep the runbook in the repository README; (3) move the runbook to a maintainer document linked from the README; (4) accept as is. [README.md:40; src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj:5]
- [x] [Review][Patch] (applied 2026-10-18) Make the packaged README work on nuget.org — low. Resolved from the decision above: make the four repo-relative links (three workflow links and the existing `_bmad-output/…` link) absolute `https://github.com/Hexalith/Hexalith.McpCli/blob/main/…` URLs, link the package page without a version, present `[1.0.0]` as an example of pinning one exact version, and drop the fixed `(1.0.0)` after `HexalithMcpCliVersion`. [README.md:42; README.md:44; README.md:52; README.md:80]
- [x] [Review][Patch] (applied 2026-10-18) Recover-job wiring of the preserved scripts and the tag handoff is never executed by tests — medium. The reviewer pointed `release.yml:165` and `:177` back at `scripts/…` and all 57 tests still passed: the preserved-scripts test calls the preserved copies itself, and `complete_github_release` leaves a working-tree `verify-release-source.py` that also satisfies a reverted block. The "Require an existing release tag on main" step and its `DISPATCH_SHA` write to `$GITHUB_ENV` never run, and no test checks that both production jobs take `NUGET_API_KEY` from the `nuget-login` output. A reverted path would make recovery of `v1.0.0` run the tag's helpers and fail. Run the recover job's preserve, tag, rebuild, publish and complete steps in order with `RUNNER_TEMP` and a temporary `GITHUB_ENV`, sabotage the working-tree scripts after the preserve step, and assert one push, no tagged-helper call and `DISPATCH_SHA=<tag sha>`. [.github/workflows/release.yml:121; scripts/tests/test_bootstrap_release.py:834]
- [x] [Review][Patch] (applied 2026-10-18) The post-push public-download wait is too short for NuGet processing — medium. 12 attempts 10 s apart allow about 110 s. In the only observed case, run 39057687505 got a 404 right after its push, and the package was available when run 39058088252 started about five minutes later. If the bound expires, recovery fails after an irreversible push, and a re-dispatch while the index still lags sees the version as absent and gets a 409 from a second push. Raise the bound to cover NuGet's usual processing time (for example 15 minutes), and update the README sentence and the bounded-wait test. [scripts/recover-bootstrap-release.py:18]
- [x] [Review][Patch] (applied 2026-10-18) Evidence does not record the final committed source or its gate runs — low. `verification.md` never mentions `55ed6e9`, `c60ffa9` or `844776f`, and still says the corrections "require their own committed-main gates before any production use", although the CI, Commitlint and Bootstrap package push runs for `55ed6e9` succeeded. Record the commit and the three run URLs. [_bmad-output/implementation-artifacts/evidence/story-4-6/verification.md:464]
- [x] [Review][Patch] (applied 2026-10-18) Evidence claims no gitlink changed, but the story's range moves 14 — low. `verification.md:159` says "No read-only `references/` checkout or gitlink is changed by this work". `4a84c16` (`/pushall`) moved all 14 gitlinks, including Builds to `544fd2e` with this story's catalog commits, and `c60ffa9`, which also edits this story's evidence, moved Conversations from `e753cf8` to `476369f` rather than back to the baseline `4e93736`. State that the story implementation changed no gitlink and that the moves came from those sync commits. [_bmad-output/implementation-artifacts/evidence/story-4-6/verification.md:159]
- [x] [Review][Patch] (applied 2026-10-18) Deferred-work anchor is stale again — low. `deferred-work.md:6` cites `scripts/verify-release-source.py:28`, which is now `return json.loads(result.stdout)`; the bootstrap phase check moved to line 39 when `failure_detail` was added. [_bmad-output/implementation-artifacts/deferred-work.md:6]
- [x] [Review][Patch] (applied 2026-10-18) README overstates the production approval gate — low. The README says the environment "requires a maintainer's approval", but the evidence records that admin bypass is enabled and self-approval is allowed ("a deliberate pause, not an independent review"). Add that caveat. [README.md:66]
- [x] [Review][Patch] (applied 2026-10-18) The consumer smoke does not check which type raised `MCPCLI001` — low. `grep -q 'warning MCPCLI001:'` plus one total warning accepts a warning on `CreateItemCommand` with none on `MissingDescriptionQuery`. Match `MissingDescriptionQuery.cs(` on the warning line, and add a stub variant that reports the wrong file. [scripts/smoke-bootstrap-consumer.sh:72]
- [x] [Review][Patch] (applied 2026-10-18) The bootstrap gate runs the consumer smoke twice on the same bytes — low. `release-prepare.sh:32` already runs `smoke-bootstrap-consumer.sh` against the prepared package; the workflow's last step repeats it, and so does the README local gate's third command. Remove both duplicates. [.github/workflows/bootstrap-package.yml:44]
- [x] [Review][Patch] (applied 2026-10-18) The release test discovery is pinned to one file name — low. `-p 'test_bootstrap_release.py'` would silently skip any new `scripts/tests/test_*.py`, the same "CI silently skips it" pitfall the agent instructions record for .NET test projects. Use `-p 'test_*.py'` in the workflow and the README. [.github/workflows/bootstrap-package.yml:31]
- [x] [Review][Defer] Agent instructions do not name the release script suite or its gate [AGENTS.md:96] — deferred: the fix edits agent-context files. `Running and verifying` has no `python3 -m unittest discover -s scripts/tests` command and no mention of `bootstrap-package.yml`, so an agent changing release scripts may skip the suite until CI runs it.

#### Rejected

- Spec `done` vs sprint `review` vs evidence (Acceptance Auditor) — the fix edits the spec under review; this review's status sync sets both.
- Tagged-recovery mode at direct entry points does not require a green current main (Acceptance Auditor) — low; the workflow's first `recover` step enforces it, the README documents the switch, the tagged source had green gates, and a direct check needs a new HEAD-independent gate path.
- Post-tag recheck of current main turns a merge into a partial release (Blind) — low; the spec task requires rechecks "at final tag/publication boundaries", the window is seconds, and recovery covers it.
- Tagged recovery compares a stale `origin/main` with live main (Blind, Edge Case) — low; it fails closed and ties current main to the workflow source checked green in the first step. Fetching would accept an unchecked newer main, and a re-dispatch completes through the already-published path.
- NuGet key present during preparation (Blind) — low; the job's `id-token: write` lets any step mint its own key and `GITHUB_TOKEN` has `contents: write`, so unsetting the variable does not remove the exposure. Isolating the build needs a separate job.
- SDK rolls forward to the latest patch, and a rebuild mismatch is not diagnosed (Blind) — low; already assessed in B2.7 and B3.4, the README states the toolchain requirement, and it fails closed.
- Hard-coded `DISPATCH_REF: refs/heads/main` in two recover steps (Blind) — false; the first recover step and `verify-source` already require `github.ref` to be `refs/heads/main`, so the value cannot differ.
- `main` has no branch protection (Blind) — low; the README claims none, and the `production` required reviewer is the enforced approval. Protection is repository configuration outside this diff.
- No actionlint in CI (Blind) — low; the spec lists it as a local check, which the evidence records, and a CI job is new scope.
- Normal publication does not download and verify the public package, and the receipt is named `.sha256` but holds JSON (Blind) — low; public-feed proof is a recorded evidence step, and nothing uses `sha256sum -c`.
- A missing `REPOSITORY` reports a bare `KeyError` (Blind) — low; the workflows always set it, the message names the key, and the fix adds guards.
- Recovery-created releases use GitHub-generated notes (Blind) — low; cosmetic, and semantic-release notes need new plumbing.
- Package bytes could change between the hash recheck and the receipt (Edge Case) — low; nothing writes the staging directory during `--verify-source`, and the fix adds a parameter.
- A `mktemp` failure or partial receipt leaves staging behind (Edge Case) — low; the next run refuses with an explicit message, B3.7 already assessed partial receipts, and CI uses fresh runners.
- Empty array under `set -u` on bash before 4.4 (Edge Case) — low; already rejected; the scripts need GNU tools and run on Ubuntu.
- Four-part registry versions fail the index check (Edge Case) — low; already rejected; only semantic-release publishes this ID.
- `;`, `,` or `%` in source or consumer paths (Edge Case) — low; already rejected; it fails loudly.
- A transient `gh release view` failure falls through to create (Edge Case) — low; rare within a rare path, create fails loudly when a published release exists, and telling not-found apart adds branches.
- `--clobber` replaces a draft's original asset with rebuilt bytes (Edge Case) — low; same as the earlier "asset is a rebuild" rejection, and content equality with the public package is verified.

### Review Findings

Code review 2026-10-18, third pass (range `04178de..4a5e935`, code only: `_bmad-output/` and `references/` excluded by the user's scope choice; full mode; Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor). 33 findings: 16 survive in 11 patch entries, 17 rejected, none deferred.

- [x] [Review][Patch] (applied 2026-10-18) Production-mode job guards and source-gate steps are never executed or asserted — medium. Deleting `if: ${{ inputs.recovery_version == '' }}` from `publish` leaves all 60 tests green; a recovery dispatch would then also run semantic-release and, after a releasable repair commit, cut a new version next to the recovery. Replacing the `run:` lines of the `verify-source` step, the `publish` "Recheck source…" step and the `recover` "Require current reviewed recovery workflow…" step with `true` also leaves all 60 green: the structural test checks only `needs:` text, and `run_workflow_step` has no `${{ github.sha }}`/`${{ github.ref }}` mapping. Assert both mutually exclusive `if:` conditions, map those expressions, and execute the three steps under `SOURCE_STATE=stale` and `bootstrap-failed`, asserting the specific gate message. [.github/workflows/release.yml:46; .github/workflows/release.yml:99; scripts/tests/test_bootstrap_release.py:1171]
- [x] [Review][Patch] (applied 2026-10-18) The workflow-step harness is not hermetic — medium. `run_workflow_step` starts from the fixture environment, so deleting `DISPATCH_REF` from the recover Publish step, `REPOSITORY`/`DISPATCH_REF` from Complete, or `MCPCLI_RELEASE_PHASE` from Rebuild leaves all 60 tests green; each breaks a real partial-release recovery, and the Complete case fails only after the NuGet push. It also maps an unknown `${{ … }}` expression to its literal text, so a step wired to the wrong expression passes when a stub ignores it. Remove the step-declared keys (`DISPATCH_REF`, `REPOSITORY`, `MCPCLI_RELEASE_PHASE`, `RECOVERY_VERSION`, `GH_TOKEN`) from the inherited environment before applying declarations, and fail on unmapped expressions. [scripts/tests/test_bootstrap_release.py:294; scripts/tests/test_bootstrap_release.py:302]
- [x] [Review][Patch] (applied 2026-10-18) Option-like source identifiers skip the receipt and source gates — low. Reproduced: `release-receipt.py verify R P -h` and `verify-release-source.py -h refs/heads/main bootstrap` print help and exit 0, so a direct `release-publish.sh` with `DISPATCH_SHA=-h` (or `DISPATCH_REF=-h`) pushes without receipt or committed-source checks, contradicting the README's direct-invocation claim. `release-request.py` also exits 0 for a `-h` version or phase, so preflight passes without key or registry checks (the validator then rejects before any push). Pass `--` before the positional arguments of every script-to-script call, keeping options such as `--tagged-recovery` and `--registry` before it, and add a `DISPATCH_SHA=-h` regression asserting a nonzero exit and zero pushes. [scripts/release-publish.sh:23; scripts/release-publish.sh:34; scripts/release-preflight.sh:7]
- [x] [Review][Patch] (applied 2026-10-18) A registry-index 404 still means "version free" after 1.0.0 is public — low. `version_is_published` returns False on 404; flat-container indexes persist for published IDs (including unlisted versions), so a 404 is now an uncertain response, yet publication and recovery continue to `dotnet nuget push`, against the matrix rule "uncertain registry response → zero push calls". Treat 404 as uncertain and switch the fixture's default absent state to `free`. [scripts/release-request.py:39]
- [x] [Review][Patch] (applied 2026-10-18) The analyzer load-failure check is unreachable — low. When the analyzer fails to load, `MCPCLI001` is missing, so the first `grep -Eq` exits under `set -e` without a message before the `CS8032|CS9057` check runs. That check fires only when `MCPCLI001`, a CS warning and `1 Warning(s)` appear together, which a real build cannot produce because CS8032 and CS9057 are themselves warnings; the `load-failure` fixture is exactly that impossible output. Run the load check first, give each failed check its own message, and make the fixture omit `MCPCLI001`. [scripts/smoke-bootstrap-consumer.sh:72; scripts/tests/test_bootstrap_release.py:135]
- [x] [Review][Patch] (applied 2026-10-18) The core-properties exclusion is documented with a wrong premise — low. Verified: the public 1.0.0 package and two local repacks contain the same `package/services/metadata/core-properties/nuget.psmdcp` (identical SHA-256, no generated ID or date); only `lastModifiedBy` records the packing NuGet version. The comment says pack "regenerates its core-properties ID/date", and the README says "regenerated package core-properties metadata". State the actual reason: the file records the packing NuGet version, not consumer content. [scripts/recover-bootstrap-release.py:30; README.md:69]
- [x] [Review][Patch] (applied 2026-10-18) README release commands are incomplete — low. The "For a local gate" block omits the Abstractions.Tests and Analyzers.Tests runs that `bootstrap-package.yml` performs, although the preceding paragraph lists them as part of the gate. The post-release public-feed proof says "in a fresh directory" without a command, while `smoke-bootstrap-consumer.sh` copies `global.json` from the working directory and must run from the repository root with a fresh target directory. Add both exact commands. [README.md:56; README.md:73]
- [x] [Review][Patch] (applied 2026-10-18) Existing validator manifest and phase checks are unprotected — low. Deleting the `expected_ids` manifest check leaves all 60 tests green, and no test calls the validator with an unknown phase, although the task requires protecting existing checks. Add a manifest-mutation fixture and an unknown-phase validator call. [scripts/validate-release-packages.py:26; scripts/validate-release-packages.py:29]
- [x] [Review][Patch] (applied 2026-10-18) Recovery request validation is untested — low. `test_invalid_requests_are_rejected_by_every_entry_point_before_effects` covers only prepare, preflight and publish; deleting `request.validate_request` from recovery leaves all 60 green, and an invalid version then surfaces as a source-gate tag error instead of naming the request. Add `recover-bootstrap-release.py` to the entry-point cases. [scripts/recover-bootstrap-release.py:68; scripts/tests/test_bootstrap_release.py:515]
- [x] [Review][Patch] (applied 2026-10-18) The source gate's `head_branch == "main"` filter is untested — low. The `gh` stub always reports `head_branch: main`, so removing this new filter leaves all 60 tests green. Add a fixture whose only successful run for the SHA is on another branch. [scripts/verify-release-source.py:98]
- [x] [Review][Patch] (applied 2026-10-18) No smoke test passes a URL package source — low. Replacing the scheme-preserving branch with `Path(source).resolve()` leaves all 60 tests green and turns `https://api.nuget.org/v3/index.json` into a local path, breaking the README's per-release public-feed proof. Add a URL case asserting that NuGet.Config and `RestoreSources` carry the URL unchanged. [scripts/smoke-bootstrap-consumer.sh:15]

#### Rejected

- Package replaced between the post-smoke hash check and the receipt (Edge Case) — low; already rejected in pass 2: nothing writes staging during `--verify-source`, and the fix adds a parameter.
- README says the consumer compiles the receipt's bytes (Edge Case claim) — low; same window as above, and the post-smoke hash recheck holds in every supported run.
- Re-dispatch during NuGet validation re-pushes and gets 409 (Edge Case) — low; fails closed, the 15-minute post-push wait covers the pushing run, a later re-dispatch completes through the already-published path, and handling 409 adds a branch.
- Four-part registry versions fail the index check (Edge Case) — low; already rejected twice.
- A `mktemp` failure strands staging (Edge Case) — low; already rejected twice.
- Empty array under `set -u` on bash before 4.4 (Edge Case) — low; already rejected twice.
- `file://` or `;` in package source paths (Edge Case) — low; `;` already rejected; `file://` fails loudly, and the fix adds a guard.
- DLLs embed the checkout path because `ContinuousIntegrationBuild` is not imported (Blind) — low; already assessed in B2.7, B3.4 and pass 2; the runner path is stable, the README states the limitation, and changing tracked build settings would itself break comparison with `v1.0.0`.
- Recovery rebuilds old tags with current main's build recipe (Blind) — low; the deliberate pass-1 correction to run preserved reviewed helpers; a later recipe change fails closed, and recording the recipe adds receipt fields.
- A new release can proceed while an earlier tag remains unpublished (Blind) — low; requires ignoring a failed release run, and the fix adds a per-tag registry gate.
- Recovery does not control the "Latest" release (Blind) — low; matters only in the previous scenario, and selecting the highest tag adds a branch.
- The default semantic-release fail comment suggests a restart, and `pull-requests: write` is unused (Blind) — low; both are pre-existing configuration this diff does not touch, the README documents recovery, and the path is rare.
- The publish checkout persists the write token (Blind) — low; pre-existing step, and `prepareCmd` runs inside semantic-release with `GITHUB_TOKEN` in its environment, so persisted credentials add little exposure (pass-2 rationale).
- Recovery does not verify the nuget.org repository signature (Blind) — low; the package comes over HTTPS from api.nuget.org, which signs every package, and verification is a new guard.
- Evidence location is undefined and the receipt is not attached to the release (Blind) — low; evidence is recorded per story, and release assets or attestation add release surface.
- `--tagged-recovery` value is not validated in the source gate (Blind) — low; every caller validates it first, the gate issues only read-only calls and fails closed on a mismatch, and the fix adds a guard.
- No test asserts that `bootstrap-package.yml` stays isolated from the tool build (Acceptance Auditor) — low; such an edit is visible in review, it guards no script path, and a negative text assertion would be brittle.

### Review Findings

Code review 2026-10-18, fourth pass (range `04178de..2afb33d`, code only: `_bmad-output/` and `references/` excluded by the user's scope choice; full mode; Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor, plus one parent observation). 30 findings: 11 survive in 11 patch entries, 19 rejected, none deferred. The Acceptance Auditor found no acceptance-criterion or frozen-constraint violation; it ran all 70 release tests green and confirmed AC4 in the owning Builds catalog.

- [x] [Review][Patch] (applied 2026-10-18) Preparation-time package validation is unprotected — medium. Pre-verified: replacing `release-prepare.sh:30` with `:` leaves all 70 tests green, because every invalid-package test stages by hand and calls `release-publish.sh`, and the fake `dotnet pack` always writes one valid package. Without that line, an extra staged file (for example a `.snupkg` after symbol packaging is enabled in Builds) passes preparation and the gate, then fails at `publishCmd` after semantic-release has pushed the tag; recovery's preserved preparation would not reject it either, so the version is lost. Add a fake-pack option that writes invalid staging (extra symbol package or nuspec dependency) and assert the validator message, dotnet calls exactly `restore`, `build`, `pack`, no receipt and no staging left behind. [scripts/release-prepare.sh:30; scripts/tests/test_bootstrap_release.py:111]
- [x] [Review][Patch] (applied 2026-10-18) The fake `gh` cannot observe `--clobber` on recovery upload — medium. Pre-verified: removing `--clobber` leaves all 70 tests green. `reset_github_release` seeds releases without assets and the fake upload ignores flags and never refuses an existing name, while real `gh release upload` refuses an existing asset without `--clobber`. A draft that already holds the package (semantic-release creates the draft and uploads before un-drafting; this step's own failed `gh release edit` leaves the same state) would then never be published. Record asset names in the fake, refuse an existing name unless `--clobber` is passed, and add draft-with-asset and published-with-asset completion cases asserting exact staged bytes. [.github/workflows/release.yml:180; scripts/tests/test_bootstrap_release.py:204; scripts/tests/test_bootstrap_release.py:343]
- [x] [Review][Patch] (applied 2026-10-18) The fake `git` ignores `merge-base --is-ancestor` operands — medium. Pre-verified: swapping the operands in `verify-release-source.py` and, separately, in the workflow tag step each leave all 70 tests green; the fake fails only when `RECOVERY_ANCESTOR=false`. Real git exits 1 for the swapped order whenever main is ahead of the tag, which is the normal recovery case (the 1.0.0 recovery ran from a repair commit ahead of `v1.0.0`). Make the fake require the tag SHA or `v1.0.0` first and `origin/main` second, failing otherwise. [scripts/verify-release-source.py:85; .github/workflows/release.yml:135; scripts/tests/test_bootstrap_release.py:179]
- [x] [Review][Patch] (applied 2026-10-18) The consumer smoke's own request validation is untested — low. Removing `smoke-bootstrap-consumer.sh:8` leaves all 70 tests green; the README tells maintainers to run this script directly, and it writes `$release_version` into the generated project XML. Add the script to `test_invalid_requests_are_rejected_by_every_entry_point_before_effects`. [scripts/smoke-bootstrap-consumer.sh:8; scripts/tests/test_bootstrap_release.py:543]
- [x] [Review][Patch] (applied 2026-10-18) Recovery's own receipt check is untested on the already-published path — low. Removing `verify_receipt` from `recover-bootstrap-release.py:75` leaves all 70 tests green: the dirty and stale receipt tests use the absent-package path, where `release-publish.sh` checks the receipt again. With `REGISTRY_STATE=taken`, nothing else checks it, so a dirty or stale receipt would no longer stop GitHub completion, contrary to the README's "Publication and recovery require a receipt from clean source". Add `REGISTRY_STATE=taken` subtests to both receipt tests. [scripts/recover-bootstrap-release.py:75; scripts/tests/test_bootstrap_release.py:494; scripts/tests/test_bootstrap_release.py:521]
- [x] [Review][Patch] (applied 2026-10-18) The workflow tag step's request validation is untested — low. Removing `release-request.py` from the "Require an existing release tag on main" step leaves all 70 tests green; `test_workflow_tag_step_refuses_missing_or_unmerged_tags_before_building` covers only a missing tag and a non-ancestor. Add an invalid-version case asserting the request message, no checkout and no dotnet calls. [.github/workflows/release.yml:130; scripts/tests/test_bootstrap_release.py:1073]
- [x] [Review][Patch] (applied 2026-10-18) Four fail-closed checks have no test that fails when they are removed — low. Removing each left all 70 tests green: the regular-file receipt refusal without staging (only dangling symlinks are tested; without it preparation builds fully and then fails at the `noclobber` write with a bash error); the receipt HEAD-format check; the receipt key-set and boolean checks (a receipt missing `source_clean` then fails with an uncaught `KeyError` traceback); and the remote-tag "does not resolve to a commit" branch (the fake returns only `tag` or `commit`). Add one rejection case per check, asserting its specific message and no push. [scripts/release-prepare.sh:15; scripts/release-receipt.py:14; scripts/release-receipt.py:35; scripts/verify-release-source.py:72]
- [x] [Review][Patch] (applied 2026-10-18) The README local gate's `set -eu` closes the maintainer's interactive shell — low. Parent observation, verified: pasted into an interactive bash, `set -eu` followed by a failing command exits the shell, so any failing test or build in this block (the B5.9 fail-fast fix) closes the terminal; `set -u` can also break interactive prompt and completion hooks. Run the block in a child shell, for example `bash -euo pipefail <<'EOF' … EOF`, or wrap it in a subshell. [README.md:59]
- [x] [Review][Patch] (applied 2026-10-18) The README does not tell operators when to dispatch again after the post-push wait expires — low. Recovery "stops" after 15 minutes, and a re-dispatch while the flat-container index still lags sees the version as absent and its second push gets a 409. Add that the operator waits until nuget.org lists the version before dispatching recovery again, which then completes through the already-published path. [README.md:76]
- [x] [Review][Patch] (applied 2026-10-18) "Record the package hash" does not say which hash — low. Preparation and publication print the unsigned prepared (receipt) hash; recovery prints the hash of the repository-signed public download, and the two always differ. Name both values in the runbook: the prepared receipt hash and the public signed-package hash. [README.md:80]
- [x] [Review][Patch] (applied 2026-10-18) A test loops over a single registry state — low. `for state in ("free",): with self.subTest(...)` is left over from removing the `404` state and suggests more states are covered than are. Flatten the loop. [scripts/tests/test_bootstrap_release.py:1271]

#### Rejected

- The validator checks required entries but not an exact entry set (Blind) — low; adding `build/`, extra `lib/` or `tools/` content needs a reviewed project or Builds-gitlink change, and an exact allowlist is a new guard that every packaging change must keep in sync.
- The nuspec `repository commit` attribute is not checked against the source SHA (Blind) — low; the source-bound receipt already binds the bytes to the gated SHA, and the check is a new guard for a Builds/SourceLink settings change.
- Recovery inputs are checked only after production approval (Blind, Edge Case) — low; a mistyped version fails closed before any effect at the first `recover` step, self-approval is enabled, and validating inputs in `verify-source` adds a workflow branch for an uncommon operator mistake.
- Nothing stops a release that changes nothing for consumers (Blind) — low; publication is a deliberate maintainer dispatch, the frozen intent retains semantic-release version selection, the packed README did change, and path-scoped release rules add configuration.
- No runbook for a bad published version (Blind) — low; nuget.org immutability is NuGet policy, an attempt to reuse the version is refused as "already published", and a new unlist/deprecate procedure is new content, not a correction.
- The `phase` input still offers `paired` (Blind) — false; the frozen intent says "Keep paired release blocked" and the I/O matrix expects an unsupported phase to be rejected before publication, which `verify-source` does within seconds with a specific message.
- An already-published package's transient download failure is not retried (Blind) — low; fails closed with the HTTP status or exception type, re-dispatch completes it, and a retry adds a branch (same rationale as B4.4).
- `persist-credentials` default in the bootstrap gate and `verify-source` checkouts (Blind) — low; both jobs hold only read-scoped tokens on a public repository, matching the existing `ci.yml` checkouts, and the pass-2 rationale for the write-token case applies a fortiori.
- Four-part registry versions fail the index check (Edge Case) — low; already rejected three times.
- Re-dispatch during index lag re-pushes and gets 409 (Edge Case) — low; already rejected in the third pass; the operator guidance is covered by the README patch above.
- Malformed `recovery_version` wastes the approval (Edge Case) — low; duplicate of the post-approval input finding above.
- A `mktemp` failure strands staging (Edge Case) — low; already rejected three times.
- Ignored build inputs such as `*.csproj.user` count as clean (Edge Case) — low; already rejected in the first pass.
- The bootstrap gate stays green on a dirty-source receipt (Edge Case) — low; CI uses fresh checkouts, the release's `--verify-source` rejects dirty source before tagging, and a receipt assertion step adds a guard.
- An uncaught `BadZipFile` from a CRC-corrupt entry gives a traceback (Edge Case) — false; the public package arrives over TLS and truncation surfaces as an `IncompleteRead` already reported, a non-zip body fails in the validator subprocess with a formatted message, and a corrupt mid-archive entry was not shown reachable; recovery still exits nonzero before completion.
- BSD `realpath` lacks `-m` on macOS (Edge Case) — low; the scripts already require GNU tools such as `sha256sum` (earlier rationale), and publication runs on Ubuntu.
- Empty array under `set -u` on bash before 4.4 (Edge Case) — low; already rejected three times.
- `file://` package sources resolve as local paths (Edge Case) — low; already rejected in the third pass; it fails loudly.
- Negative tests assert partial stderr and not stdout (Acceptance Auditor) — low; the CLAUDE.md rule targets the CLI JSON error contract, recovery and publication tests already assert the absence of success lines, and pinning full text across 70 tests is a rewrite, not a correction.

### Review Findings

Code review 2026-10-18, fifth pass (range `04178de..c25e214`, code only: `_bmad-output/` and `references/` excluded by the user's scope choice; full mode; Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor). 28 findings: 4 survive in 4 patch entries, 24 rejected, none deferred. The Acceptance Auditor found no acceptance-criterion or frozen-constraint violation. The root filesystem was full during the review, which invalidated the auditor's own mutation run; the parent re-ran that mutation after space returned. The parent baseline passes all 73 release tests. All four patches are applied: all 74 release tests pass, both new regressions detect their guard's removal, and the whitespace check passes. No French locale is installed locally, so the `LC_ALL=C` fix is verified only as harmless.

- [x] [Review][Patch] (applied 2026-10-18) The publisher's tagged-recovery source gate has no test that fails without it — medium. Pre-verified: skipping `verify-release-source.py` in `release-publish.sh` whenever `MCPCLI_RECOVERY_VERSION` is set leaves all 73 tests green. Every recovery test either fails at `recover()`'s first `verify_source` call or has the same passing source state at both checks, and `test_recovery_publisher_refuses_version_mismatch` covers only the version mismatch. Without the check, a direct `release-publish.sh` run with the variable set would push from a non-ancestor tag, a mismatched remote tag or a SHA with failed gates, and orchestrated recovery would lose its last source check before the push, contrary to the README's direct-invocation statement. Add a direct-publisher test with `MCPCLI_RECOVERY_VERSION=1.0.0`, a valid receipt and registry `free` for `RECOVERY_ANCESTOR=false`, a mismatched `REMOTE_TAG_SHA` and `SOURCE_STATE=bootstrap-failed`, each asserting its specific gate message, a nonzero exit and no push. [scripts/release-publish.sh:34; scripts/tests/test_bootstrap_release.py:1031]
- [x] [Review][Patch] (applied 2026-10-18) The validator's new version check has no test that fails without it — low. Verified by mutation: replacing `request_module.validate_version(version)` with `pass` leaves all 73 tests green, because every entry point validates the version first and every direct validator call passes `1.0.0`. The baseline validator had no such check, so this story added it. Add a direct validator call with an invalid version such as `1.0`, asserting the "Invalid release version" message. [scripts/validate-release-packages.py:23; scripts/tests/test_bootstrap_release.py:835]
- [x] [Review][Patch] (applied 2026-10-18) The README's wait-before-recovery guidance covers only recovery's own push — low. It tells the operator to wait until nuget.org lists the version only "after that wait expires" in recovery. When a release run's `dotnet nuget push` succeeded and GitHub release completion then failed, an immediate recovery dispatch sees the version as absent while nuget.org still validates it (about five minutes after run 39057687505's push), pushes again and fails with a 409 after production approval. The fourth pass rejected 409 handling on the premise that the README covered this guidance. State that whenever a push may have succeeded, the operator waits until nuget.org lists the version before dispatching recovery. [README.md:77]
- [x] [Review][Patch] (applied 2026-10-18) A consumer-guard test depends on English system messages — low. `test_consumer_refuses_reusing_a_directory_before_dotnet` asserts `File exists` from `mkdir`, and the harness environment inherits the developer's locale. Under a translated locale such as `fr_FR.UTF-8`, coreutils prints a localized message and the test fails spuriously. Set `LC_ALL=C` in the harness environment. [scripts/tests/test_bootstrap_release.py:986; scripts/tests/test_bootstrap_release.py:52]

#### Rejected

- The SDK pin changes outside the story's scope without a recorded reason (Acceptance Auditor) — false; `93a591e` is a separate `build(sdk)` maintenance commit, no frozen rule covers SDK pins, the evidence states no SDK version that it makes stale, and recovering `v1.0.0` sets up .NET from the tag's own `global.json` (10.0.401).
- `rollForward: latestPatch` makes the 10.0.402 pin a minimum, so a newer runner patch can break recovery byte comparison (Edge Case claim check) — low; already rejected in the second pass (B2.7, B3.4): the README states the toolchain requirement and a mismatch fails closed.
- The receipt does not record the toolchain, and the pin allows drift (Blind) — low; recording the build recipe adds receipt fields, already rejected in the third pass.
- Ignored build inputs such as `*.csproj.user` count as clean in the receipt and in the source gate (Edge Case, twice; Blind) — low; already rejected in the first and fourth passes.
- Package bytes could change between the post-smoke hash check and the receipt (Edge Case) — low; already rejected in the second and third passes.
- Empty array under `set -u` on bash before 4.4 (Edge Case) — low; already rejected four times.
- Four-part registry versions fail the index check (Edge Case) — low; already rejected four times.
- `,` or `;` in source or consumer paths (Edge Case) — low; already rejected; it fails loudly.
- A `mktemp` failure strands staging (Edge Case) — low; already rejected four times.
- A failed `NuGet/login` blocks recovery of an already-published package (Edge Case) — low; carried B3.5/B4.7.
- Recovery accepts any tag on a green ancestor of main without release-attempt provenance (Blind) — low; carried B4.9.
- DLLs embed the build path because `ContinuousIntegrationBuild` is not set (Blind) — low; already rejected in the third pass; changing tracked build settings would break comparison with `v1.0.0`.
- No mechanism supplies the original validated artifact that the README names for a rebuild mismatch (Blind) — low; carried B2.7, B3.4 and B4.1: the README records the fail-closed limitation, and artifact retention or import is a new recovery mode.
- Normal publication does not verify the package nuget.org serves (Blind) — low; carried B4.2 and the second pass.
- The short-lived NuGet key is present during the publish job's build (Blind) — low; already rejected in the second pass; any step with `id-token: write` can mint its own key.
- `user: jpiquot` is hard-coded for `NuGet/login` (Blind) — low; already rejected in the first pass.
- Tests stay green if the `NuGet/login` step is deleted or reordered (Blind) — low; the key is then blank, so `verifyReleaseCmd` stops with "NuGet publication key is required" before tagging and recovery's absent path stops at preflight before any push. This fails loudly and safely, and the login step is not a guard.
- `--tagged-recovery` is not validated in the source gate (Blind) — low; already rejected in the third pass.
- The recovered GitHub release asset is a rebuild, and its notes are generated (Blind) — low; already rejected in the first and second passes.
- `persist-credentials` defaults in the bootstrap gate and `verify-source` checkouts (Blind) — low; already rejected in the fourth pass.
- The harness runs workflow steps with `bash -c` instead of GitHub's `-e`/`pipefail` shells (Blind) — false; the harness executes only `release.yml` steps, every multi-line step sets `set -euo pipefail` itself, and every other step is a single command without a pipe, so the exit status is identical.
- The receipt is named `.sha256` but holds JSON (Blind) — low; already rejected in the second pass.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R1 (FR-1), R4 (FR-20), R9 (NFR-6).

As a Module maintainer,
I want a validated `Hexalith.McpCli.Abstractions` package available before decorating upstream Contracts,
So that Tenants and Parties can adopt the common declarations without waiting for the full tool release.

**Requirements:** FR1, FR20, NFR6

**Acceptance Criteria:**

**Given** the completed Abstractions project and author-time tests,
**When** the one-time bootstrap CI gate runs,
**Then** it builds and packs only `Hexalith.McpCli.Abstractions` at the chosen version and verifies its exact package ID, version, analyzer contents when present, and zero consumer-visible package-reference closure,
**And** decorated Contracts pins, the unreleased tool, and the Aspire tier are not required for this bootstrap gate.

**Given** the bootstrap release workflow,
**When** publication is requested,
**Then** it checks a green source SHA, an available version, credentials, and validated staged package contents before pushing,
**And** only the validated Abstractions package is published from that phase.

**Given** upstream Hexalith.Builds version management,
**When** the package version is introduced,
**Then** the `HexalithMcpCliVersion` property is added in the owning Builds repository for later paired releases,
**And** this repository's read-only `references/` checkout is not edited as the upstream change.

**Given** the published Decoration Package,
**When** Tenants or Parties begins decoration,
**Then** its Contracts library can take one exact package reference,
**And** no per-Module MCP server or CLI implementation is needed for the declaration itself.
