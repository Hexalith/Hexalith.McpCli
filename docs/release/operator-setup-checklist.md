# Operator setup and central release acceptance checklist

## Current central release acceptance procedure (recorded 2026-11-28)

Before a nightly or manual stable release dispatch, confirm successful CI for the exact source commit, the recorded joint release track and a required reviewer on the `hexalith-release` environment. The environment currently has no required reviewer, so publication can start as soon as Builds creates the draft. For an authorized dispatch, follow the central procedure through the Builds draft, candidate verification, environment approval and the post-publish inventory. [Central release procedure](../../README.md#central-package-release)

For already-public versions, signature and inventory checks establish the identity of the downloaded archives. Candidate acceptance still requires a human decision that binds the final unsigned pair to the exact source and its CI receipt. Use the available evidence for a post-publication audit. [When verification fails after publication](../../README.md#when-verification-fails-after-publication)

> **AD-17 / Platform AD-11 hold:** Stable `Hexalith.McpCli` tool promotion requires Platform, McpCli, and CiCd owners to record the joint release track first. No such record exists. Stable 4.0.0, 4.0.1 and 4.0.2 were published on 2026-11-28 without it and without central acceptance. They are recorded deviations from the hold, not accepted releases.

### Recorded owner decisions (2026-11-28)

- **Platform checks:** Exact-commit 3-OS CI (`ci.yml`) validates CI fixture packages (`prepared.json`). McpCli's local final-archive verifier (`scripts/verify-central-release.py`) validates final `ContinuousIntegrationBuild=true` `.nupkg`s (manifest, `validate-release-packages.py`, `smoke-paired-tool.py`, `smoke_bootstrap_consumer.py`, per-archive SHA-256s, exact-commit 3-OS CI receipt, and central acceptance). Root `Directory.Build.props` sets `IsPackable=false`; only `Hexalith.McpCli.Abstractions` and `Hexalith.McpCli` set `IsPackable=true` and `HexalithVerifyPublishedPackage=true`. Any central post-`build` 3-OS hook is an upstream `Hexalith.CiCd` follow-up.
- **Acceptance & bypass:** A hash-bound central acceptance record (`mcpcli-central-release-acceptance/v1`) is required before `hexalith-release` approval and supersedes mandatory 3-client sessions. The environment does not yet enforce that approval. `user-requested-human-validation-bypass` is **forbidden** on all future candidates. The accepted assisted 685-second timing exception is tracked at [operator-setup-timing-exception.json](operator-setup-timing-exception.json) rather than `_bmad-output/`.
- **Hash separation:** Keep CI fixture hashes from `prepared.json`, SHA-256s computed from the final unsigned archives listed in `release-manifest.json`, and signed nuget.org archive hashes from `hexalith-package-publication.v1.json` separate. Candidate acceptance binds each final archive for the current release.
- **Legacy scripts:** Unwired `stage-paired`/`paired` scripts remain retained and labeled historical. `scripts/verify-paired-publication.py` pins the historical bypass strictly to `2.0.1` (`aa2845edbea23444a1d362060b8d0f5dc05a132e`) and reads `docs/release/operator-setup-timing-exception.json`.

### Central acceptance record schema (`mcpcli-central-release-acceptance/v1`)

The approver restores and builds the clean checkout (`dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror`) before running `check-archives`, then reviews the exact source, CI run, original release artifact and the receipts produced by `check-archives` before recording their decision. The environment reviewer confirms the actor and evidence against GitHub before approving `hexalith-release`. Until the environment requires a reviewer, GitHub records no approval, and `acceptance.json` is the only record of the decision. Supply the decision as a sanitized, duplicate-key-free JSON object to `scripts/verify-central-release.py verify-candidate`.

```json
{
  "schema": "mcpcli-central-release-acceptance/v1",
  "decision": "approved",
  "version": "<X.Y.Z>",
  "source_sha": "<40-lowercase-hex>",
  "final_packages": {
    "Hexalith.McpCli.Abstractions.<X.Y.Z>.nupkg": "<64-hex SHA-256 of final ContinuousIntegrationBuild=true archive>",
    "Hexalith.McpCli.<X.Y.Z>.nupkg": "<64-hex SHA-256 of final ContinuousIntegrationBuild=true archive>"
  },
  "ci_receipt_sha256": "<64-hex SHA-256 of exact-commit 3-OS CI receipt>",
  "approved_by": "<non-bot human actor>",
  "decided_at_utc": "<UTC ISO-8601 timestamp >= 3-OS CI completion and <= verification time>",
  "timing_exception": {
    "status": "accepted-existing-exception",
    "reference": "docs/release/operator-setup-timing-exception.json",
    "sha256": "<64-hex SHA-256 of docs/release/operator-setup-timing-exception.json>",
    "elapsed_seconds": 685,
    "first_time_operator": false,
    "unassisted_success": false
  }
}
```

The optional `release_run_id` identifies the original run that built the `release` artifact. The optional `artifact_digest` is that artifact's GitHub digest in `sha256:<64-hex>` format. When included, the post-publish check matches both against the publication inventory. The optional `readme_sha256` binds the source README. Any bypass field or schema, bot actor, `_bmad-output/` timing reference, fixture hash substitution, or source or digest mismatch exits non-zero.

The accepted assisted timing record must be a regular file at its documented path, with no symlink components. Its checkout bytes and the Git blob at `source_sha` must both match the acceptance SHA-256.

A first-time operator can complete an unassisted setup using a previously verified candidate. To supersede the exception for a subsequent candidate, commit the measurement JSON before building the candidate that will reference it. Record the actual path, hash and duration in that candidate's `timing_exception` fields. The verifier requires the regular JSON file in the candidate's source commit at a repository-relative path outside `_bmad-output/`, without symlinks. The measured duration must be an integer from 1 to 900 seconds.

```json
{
  "status": "superseded-by-fresh-measurement",
  "reference": "docs/release/operator-setup-measurement.json",
  "sha256": "<64-hex SHA-256 of the committed measurement file>",
  "elapsed_seconds": 420,
  "first_time_operator": true,
  "unassisted_success": true
}
```

The referenced JSON records the same duration and flags at the root or in the last object of `attempts`. It accepts either the snake_case field names above or `elapsedSeconds`, `firstTimeOperator` and `unassistedSuccess`. If both spellings are present, their values must match. If the record includes `assistance`, it must be an empty array. The example path is pinned to LF in `.gitattributes`. For another path, ensure the checkout and committed Git blob have identical bytes before recording the SHA-256. Both must match the acceptance hash.

### Exact-commit 3-OS CI receipt schema (`mcpcli-central-ci-receipt/v1`)

Use the successful `CI` run in `Hexalith/Hexalith.McpCli` whose head commit equals `source_sha`. Check the concluded Linux, Windows and macOS product jobs and their shared fixture artifact. Save the exact `prepared.json` bytes from that run's `mcpcli-product-packages` artifact as `ci-prepared.json` and copy its `packages` map into the receipt. Record the run ID and completion time from that run. The verifier checks the local receipt and its package bindings. The approver checks the underlying GitHub run and downloads.

```json
{
  "schema": "mcpcli-central-ci-receipt/v1",
  "repository": "Hexalith/Hexalith.McpCli",
  "source_sha": "<40-lowercase-hex>",
  "ci_run_id": 123456789,
  "status": "completed",
  "conclusion": "success",
  "completed_at_utc": "<UTC ISO-8601 timestamp>",
  "platforms": {
    "Linux": { "status": "passed" },
    "Windows": { "status": "passed" },
    "Darwin": { "status": "passed" }
  },
  "ci_fixture_packages": {
    "Hexalith.McpCli.Abstractions.<ci-version>.nupkg": "<64-hex CI fixture SHA-256>",
    "Hexalith.McpCli.<ci-version>.nupkg": "<64-hex CI fixture SHA-256>"
  }
}
```

After publication, use `scripts/verify-central-release.py verify-published` with `hexalith-package-publication.v1.json`, the verified candidate receipt and the original unsigned pair. It checks every nonsignature member hash and records the separate signed nuget.org archive SHA-256s.

After `verify-published` passes, preserve the evidence files byte for byte under `docs/release/evidence/v$VERSION/` and commit the packet as `docs(release): record v<VERSION> release evidence` on a documentation branch from current `origin/main`. Follow step 6 for the file list and layout. [Central release procedure](../../README.md#single-end-to-end-release-procedure)

---

## Historical paired-workflow execution result (2.0.1, 2026-11-05)

**Historical execution result (2026-11-05): verified public pair 2.0.1.** Both packages are public from release source `aa2845edbea23444a1d362060b8d0f5dc05a132e`. CI 42072073153, fresh three-OS staging 42080077255, the exact post-stage automated authorization and protected publication 42082617201 pass. Signed public contents/source/README and cryptographic signatures verify; fresh official-public consumer and installed-tool checks pass. [Final evidence](../../_bmad-output/implementation-artifacts/evidence/story-4-18/publication-2.0.1-20261105/README.md) binds all original archives and receipts. Execution is complete; the [spec review record](../../_bmad-output/implementation-artifacts/spec-4-18-publish-the-validated-package-pair.md#review-findings) tracks subsequent BMAD reviews, corrections and finish status.

| Required result | Current status | Evidence |
| --- | --- | --- |
| Exact green release source | Verified at publication | Source `aa2845edbea23444a1d362060b8d0f5dc05a132e`, CI 42072073153 including all 21 live vectors and independent smoke, commitlint, FR-22 and instruction sync. |
| Fresh immutable pair | Verified | Stage 42080077255; Linux/Windows/macOS acceptance, seven named Windows tests and 49 identical raw captures. Both actual README entries match source and have zero relative file links. |
| Candidate-specific acceptance | Verified automated path | Actual post-staging `jpiquot` decision binds the exact source, version, two archive hashes, preparation/acceptance and README. No sessions or new human byte-review result claimed. |
| Production preflight and public pair | Verified | Protected run 42082617201; both push intents/results and signed public-content receipts pass. [Source-bound release](https://github.com/Hexalith/Hexalith.McpCli/releases/tag/v2.0.1). |
| Public consumer/tool | Verified | Fresh official NuGet consumer emits real MCPCLI001; installed public Tool 2.0.1 passes version and strict module discovery for Parties/Tenants. |
| Actual-client environment/sessions | Historical; not used for chosen path | Prior deployments/sessions remain retained below. No expired environment or historical session qualifies this candidate. |
| Timing exception | Historical exception retained | Assisted 685 seconds, not first-time or unassisted success. |
| BMAD review/finish | Tracked in the spec | [Current review record](../../_bmad-output/implementation-artifacts/spec-4-18-publish-the-validated-package-pair.md#review-findings), including later review passes and correction verification. |

## Historical and superseded checkpoints

The following dated checkpoints preserve earlier facts and failures. Their pending/unaccepted states applied to those historical sources and were superseded by the historical 2.0.1 execution result above.

Historical cohort checkpoint (2026-11-05): the user-approved normal Tenants 7.0.4 publication at source `8e20524574901d71ad5f4876804c64c3c6c87b88` completed and its five signed NuGet packages, two multi-platform OCI images and tag/release were verified. The [McpCli rebind evidence](../../_bmad-output/implementation-artifacts/evidence/story-4-18/tenants704-public-artifact/README.md) binds SDK 4.1.0, real public Tenants 7.0.4 and qualified Parties source `d4415715b2517927655c538e6d41e05d71d4207e`, preserving all enrolled operations and wire. Fresh complete 21-vector offline replay, performance and native binary/configuration guards pass. Fresh committed-source full CI/live, staging, candidate-specific acceptance and public McpCli pair remain pending; owner publication does not grant pair acceptance.

Superseded qualification: source `7e9ea7705dd07583dc29ffc4613e29efa8a3cffb` passed full native 21-vector plus independent-smoke CI 42055016082. Its `2.0.1` staging run 42062678763 failed Windows checkout on seven long captured evidence paths; Linux/macOS passed, but the pair is unaccepted and must never be published. The [scoped Windows correction and original artifacts](../../_bmad-output/implementation-artifacts/evidence/story-4-18/windows-path-fix/README.md) preserve existing bytes/hashes. Fresh exact-source CI and all three platform receipts must cover the follow-up before automated candidate acceptance and publication.

Earlier hosted checkpoint: rebind source `624de50385ac3d9aab15f25d056f1f24ae651645` passed all five independent non-live CI lanes, but three shared gateway-fixture 20-second startup cancellations block ordinary Manifest and skip the dependent live tier. [Original evidence and local reproduction](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-624de5-startup-refusal/README.md) are retained. Startup diagnostics are improved without changing the deadline or boundary assertions; full exact-source hosted success is still required before staging.

The historical 2026-11-01 checkpoint had an accepted 1.2.0 staging candidate from [Release run 41307182275](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/41307182275), source `17eb4fbbc151ca4b99dfa452e9f65655db2b402f`, and a previously approved ready environment. Current-main staging and public verification were pending at that checkpoint. The user approved an alternative candidate-specific automated-acceptance path on 2026-11-02; it recorded a human-validation bypass and did not assert fresh client-session success. At that checkpoint, the actual-session path remained available using the [generic README setup](../../README.md#operator-setup-with-a-verified-release-candidate); both legacy paired-workflow acceptance paths are now retired and no longer runnable under the central release workflow. The [Story 4.17 history](operator-setup-history.md) preserves older archives, sessions, failures, README revisions and removed environment. Neither historical candidate qualifies current source, despite the shared version number.

Historical source/access checkpoint: `main` advanced beyond the historical staging source. [Bootstrap Release run 41510077761](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/41510077761) published Abstractions 2.0.0 and tagged the source; the tool package was not public at 2.0.0 at that checkpoint. The unchanged tagged source selected no release. The pair needs a later selected shared version with both identities free, an exact committed current-main SHA, and fresh CI and staging. The user's two-hour [access renewal](../../_bmad-output/implementation-artifacts/evidence/story-4-18/access-renewal-20261101T163704Z/verification.json) expired on 2026-11-01. A renewed ready environment is needed only if the actual-session path is chosen; do not treat the expired forward or profile as current authorization.

Local checkpoint on 2026-11-03: pinned semantic-release selects **2.0.1** for committed source `7a4e4dcbd3ebb3cfc90b11fa3dcea1233283b397`. [Local verification](../../_bmad-output/implementation-artifacts/evidence/story-4-18/local-revalidation-20261103T182031Z/verification.json) retains 140 passing Python tests, four passing selector tests and coverage of all five publication edge-case rows, with an explicit source-timing qualification. This is a local selection, with no current registry observation or hosted gate check; command-boundary SHA snapshots were not captured for the full suite. The historical 1.2.0 candidate has a different source and cannot qualify it. The current worktree source gate explicitly refuses the newly retained, uncommitted evidence; fresh committed source, upstream query-selector compatibility qualification, hosted CI/staging, candidate-bound acceptance, production approval and both public-content checks remain pending.

Implementation handoff on 2026-11-03 observed `main` at `50e94096d0a0f74fc15e164d6013819655829d0c`. [The handoff receipt](../../_bmad-output/implementation-artifacts/evidence/story-4-18/local-handoff-20261103T195629Z/handoff.json) confirms that release scripts, CI/release workflows, pinned Node tooling and README bytes match the prior locally tested source, so those suites were not repeated. A fresh source-gate invocation refused the existing uncommitted changes before any GitHub access; command-boundary source snapshots and a blocking local GitHub CLI stub retain that result. Version 2.0.1 remains a selection for the earlier source only. Select and qualify the final clean committed source afresh; no current hosted, upstream or public state was checked during this handoff.

Hosted checkpoint on 2026-11-03: the user authorized commit/push and hosted release qualification. [Read-only source and package observations](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-qualification-20261103T200434Z/qualification.json) bind current source `50e94096d0a0f74fc15e164d6013819655829d0c`, passing commitlint and six required CI jobs, with the mandatory Aspire tier still running. NuGet still reports EventStore 4.0.4 as the latest public Contracts/Client/Server cohort. Its recorded legacy-selector incompatibility remains a qualification blocker. No staging or publication was dispatched; recheck the final committed source and complete all gates before either action.

Hosted checkpoint on 2026-11-04: [fresh qualification](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-qualification-20261104T043026Z/qualification.json) checked clean current-main `2322e2736024ef5f3aeb807d820e84b2a8f7acab` before any local change. Commitlint passed, but CI failed: the workflow pin differs from the Builds gitlink, and all seven Parties live vectors fail persisted reads with gateway 503 while all 14 Tenants vectors pass. EventStore 4.0.4 remains the latest public cohort and its selector compatibility is unqualified. Independent smoke also refused a deterministic Tenants DLL change; a generic private compiler-policy override now passes four focused tests, a removal test and real compilation of the pinned Tenants sources with all 70 DLL hashes equal across preparation/owner builds. This fix still needs fresh committed-source hosted acceptance. The corrected Dapr action requires workflow revision `4ae27c89226737e2d26925a23298ee619eb4efb9`; reverting to existing Builds gitlink `725754075e1d6369430a3adf94d46fb71e6eaf9e` would regress that action. Reference alignment is outside this story's frozen scope. The source gate refused before staging; no package was staged or published, and no acceptance transferred.

Hosted checkpoint on 2026-11-05: [current-source qualification](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-qualification-20261105T081216Z/qualification.json) checked clean local and remote main `c2ae2797259b76cb6ed744b017e502bec267bc5f` before retaining evidence. Commitlint passed; [CI 41874049213](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/41874049213) failed the two workflow-pin equality subtests and the mandatory live lane. The current Builds gitlink is `06a51f55bfe2e03a06e1121d94a41e98f1e3e251`, while both workflows retain `4ae27c89226737e2d26925a23298ee619eb4efb9`. The [exact two-line proposed alignment](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-qualification-20261105T081216Z/proposed-workflow-alignment.patch) passes both focused workflow tests and actionlint in a disposable clone; it changes no catalog or dependency closure and is unapplied pending explicit scope authorization. All 14 Tenants vectors passed; seven Parties vectors failed persisted reads with Gateway 503. Independent smoke now passes writer bootstrap, then fails its persisted-state guard after the required nonmember rejection. EventStore 4.1.0 is public and includes the selector policy, but the selected Parties owner declarations still lack the required bindings; no new package/live compatibility is established. No staging or publication was dispatched, and the final execution task remains pending.

Approved alignment on 2026-11-05: the user approved the exact two-line proposal, and both workflow pins now match the existing Builds gitlink `06a51f55bfe2e03a06e1121d94a41e98f1e3e251`. [Applied-change verification](../../_bmad-output/implementation-artifacts/evidence/story-4-18/workflow-alignment-20261105T084253Z/verification.json) retains the patch and passing two focused workflow tests/actionlint. Dependencies and references are unchanged. Fresh committed-source hosted qualification remains required, including resolution of the Parties selector and nonmember persisted-state failures.

Committed follow-up on 2026-11-05: the approved changes and preserved evidence are published on main as `f24266b628a2abcfbdc9f0d064e0e4c324d8e7c8`. [Exact-source qualification](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-followup-20261105T094928Z/qualification.json) records passing commitlint and six required CI jobs, including topology discovery; the mandatory Aspire lane remains running at the final checkpoint. The clean-source gate refuses staging while full CI is incomplete. The independent nonmember failure is reproduced against exact pinned Tenants projection/query source: a rejection-only checkpoint has no created tenant identity, but the current query reports it as a tenant. A [proposed owner patch](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-followup-20261105T094928Z/nonmember-probe/tenants-rejection-only-read.patch) passes both focused regression tests after one fails without its guard. Current owner-main source still lacks that guard (Tenants `143cec60a3f5bb1831fa57f35c510880ceb788d8`) and the three selector bindings (Parties `bb2783120c0eed620e3d4f52a2ebaf6aa510126f`). No owner or dependency change was applied; these checks do not establish live compatibility or release acceptance.

Upstream checkpoint on 2026-11-05: [owner integrations and retained evidence](../../_bmad-output/implementation-artifacts/evidence/story-4-18/upstream-integration-20261105/README.md) now include the Tenants creation guard and public EventStore 4.1.0 qualification at exact current owner source `8e20524574901d71ad5f4876804c64c3c6c87b88`. Its full CI including mandatory Aspire, source-reference, story guards and commitlint pass. Parties selector commit `b34fa6a6e39b942858c3756d2b09d68b00e0d292` is integrated and its exact native recipe passes with the approved Memories 3.0.11/Tenants 5.11.2 overrides. A locally prepared Tenants 7.0.4 cohort passes five real builds/packs and source-bound consumers; [the concrete review packet](../../_bmad-output/implementation-artifacts/evidence/story-4-18/upstream-integration-20261105/dependency-plan/tenants-704-review.md) lists five NuGet IDs and both multi-platform OCI outputs. Additional publication authorization and signed public 7.0.4 artifact bindings remain pending. Preserve Parties.Contracts 1.5.1 and its seven vectors; refresh only necessary Tenants artifact/version/hash metadata after compatible public bytes exist, without widening operations or changing request/response wire.

The earlier preparation dispatch 42023389616 was later approved externally under the recorded jpiquot audit actor and published valid f412/7.0.3 artifacts using SDK 4.0.4; this task submitted no production approval. [Original and later evidence](../../_bmad-output/implementation-artifacts/evidence/story-4-18/upstream-integration-20261105/tenants/preparation/later-publication-observation.json) remain preserved. Those artifacts are rejected for this planned native 4.1 cohort. No new owner Release dispatch occurs before exact publication authorization. Local SDK 4.1 sample loopback and all 21 approved CLI/MCP replay vectors pass in a private public-only cache; these are not fresh live or paired-release acceptance. McpCli's original f242 CI remains failed, so its complete dependency rebind and new exact-source live CI/staging/acceptance/public verification remain required.


## Historical legacy automated acceptance path (pinned to 2.0.1 only)

> **Historical / forbidden for future candidates:** The legacy `mcpcli-paired-automated-acceptance/v1` bypass (`user-requested-human-validation-bypass`) was authorized solely for historical release `2.0.1` (`aa2845edbea23444a1d362060b8d0f5dc05a132e`). `scripts/verify-paired-publication.py` pins it strictly to that release, and `scripts/verify-central-release.py` forbids it on all future candidates.

After fresh current-main staging, the retired legacy workflow accepted `operator_acceptance` using schema `mcpcli-paired-automated-acceptance/v1`. It required `decision` set to `approved`, `authorization` set to `user-requested-human-validation-bypass`, `approved_by` matching the authenticated human dispatch actor, and `decided_at_utc` set to the actual decision time after staging completed. It included exact `staging_run_id`, `source_sha`, `version`, `packages`, `preparation_sha256`, `acceptance_sha256` and `readme_sha256` from that candidate and omitted `sessions` entirely. The legacy verifier rejected a bot actor, mismatched binding, missing authorization, missing/pre-staging/future decision time or any `sessions` field, and the user's authorization and exact sanitized packet were retained with the release receipts. That path did not validate the three clients, the ready environment or operator timing, and production approval and public verification still applied.

## Historical legacy actual-session acceptance path

> **Historical / no longer runnable:** The legacy actual-session acceptance path belonged to the retired paired workflow and is superseded by the central acceptance procedure above.

The [historical session bindings](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-staging-20261101T123459Z/session-bindings.json) preserve the legacy format; under the retired paired workflow, operators computed fresh bindings for each candidate and repeated them in every actual session and the final operator decision. The historical local handoff was `/tmp/mcpcli-4-18-41307182275/handoff`, containing only the two old accepted archives and a local-only `NuGet.Config` with no environment credentials. The [historical read-only feed observation](../../_bmad-output/implementation-artifacts/evidence/story-4-18/hosted-staging-20261101T123459Z/public-feed-observation.json) found both 1.2.0 identities available at that time; availability and publication credentials still required production preflight.

### Historical actual-session follow-up (not used for 2.0.1)

The [live operator handoff](../../_bmad-output/implementation-artifacts/evidence/story-4-18/environment-20261101T124621Z/operator-handoff.md) provided the exact installed executable, isolated Claude Code launcher, native Windows/WSL configuration fragments and distinct per-client task prompts. The owner's CLI tenant read was supplementary environment evidence; named-client acceptance used each actual user session and its checked transcript.

Claude Code's actual transcript and connection log were checked and retained as sanitized evidence, with raw originals snapshotted privately. Its MCP server remained client-owned until the user exited the session. [Desktop configuration update](../../_bmad-output/implementation-artifacts/evidence/story-4-18/environment-20261101T124621Z/desktop-config-update.json) replaced only the existing `hexalith` entry with the fresh Windows/WSL bridge and preserved all other configuration. The recorded instructions required quitting and reopening Desktop before using the [filled Desktop task](../../_bmad-output/implementation-artifacts/evidence/story-4-18/environment-20261101T124621Z/clients/claude-desktop-task.md) in an actual Desktop/Cowork conversation. Desktop and VS Code remained pending at that checkpoint; final candidate-specific operator approval was never inferred.

Windows/Cowork follow-up: the user confirmed Desktop was fully closed after its configuration was observed using the historical WSL paths again. [Bridge repair and verification](../../_bmad-output/implementation-artifacts/evidence/story-4-18/windows-cowork-bridge-20261101T164811Z/bridge-verification.json) confirmed Windows `wsl.exe` launched the fresh WSL tool/profile and a read-only tenant/member query succeeded; only Desktop's `hexalith` entry changed, with other entries and a private backup preserved. Native Windows instructions were in `C:\Users\JeromePiquot\Documents\Hexalith-McpCli-4.18-20261101\START-HERE.txt`, while the repo stayed in WSL. That bridge check was not an actual Cowork acceptance session.

Under that retired procedure, operators obtained the owner's concrete reviewed environment approval before sessions, never reused the old removed environment, another application's credentials/data, or old package/client acceptance, kept tokens, signing/bootstrap material, private profiles and unredacted logs outside the evidence tree, used one fresh synthetic Party ID per client and attempt, stopped after a failed or uncertain command (allowing only bounded persisted-state reads to repeat), and removed only task-owned state under the approved cleanup procedure.

That historical Story 4.18 procedure retained every attempt under `_bmad-output/implementation-artifacts/evidence/story-4-18/sessions/<client>/<attempt>/` (archived only; current central releases retain evidence under `docs/release/evidence/v<VERSION>/`, never `_bmad-output/`). Each historical attempt recorded actual sanitized client initialization, discovery and call/result records; version/OS/harness/launch/executable identity; source/version and both package/receipt hashes; exact README bytes/hash; UTC times; environment review/approval/ready-state evidence; every failure, correction, permission prompt and assistance; persisted person/contact/identifier fields; and client/server/forward shutdown plus owned cleanup, without overwriting earlier attempts. A model's narrative or offline smoke could not replace actual client evidence.

## Historical legacy release dispatch (`phase=paired`, unwired)

> **Historical:** The `phase=paired` dispatch inputs below belonged to the pre-central workflow and are no longer wired in `.github/workflows/release.yml`. Current releases use `.github/workflows/release.yml` (`delivered-sha`) and the central acceptance procedure at the top of this document.

The authenticated maintainer dispatched legacy `Release` with `phase=paired`, `staging_run_id` naming the successful staging run, an empty `recovery_version`, and `operator_acceptance` containing one sanitized JSON packet for the chosen path. The packet is retained by the release run and its hash enters preflight/outcome receipts. GitHub authenticates the dispatch actor; `approved_by` must be that actor, and production approval still applies. The workflow reads the JSON input from `GITHUB_EVENT_PATH` inside the verifier, keeping the raw packet out of workflow environment/script text and job-log expansion. Local recording still accepts JSON through `OPERATOR_ACCEPTANCE`. Known ambient GitHub/publication credentials, recognized JWT/Bearer credentials, PEM private keys and members whose names end in `SigningKey` or `PrivateKey` (case-insensitive, also inside string values that contain JSON) are refused before recording or importing a packet. Recording also refuses duplicate JSON keys at any depth. The always-run retention step excludes raw operator files and emits checked copies plus original/retained hashes and an explicit redaction flag; it redacts the same material in the raw text, including values hidden under duplicate keys, even when validation refused the packet. The workflow-dispatch payload limit applies (65,535 characters across inputs); include focused sanitized raw excerpts and keep full sanitized records in the story evidence. Do not include credentials in the packet.

## Historical legacy actual-session packet schema

The packet schema is `mcpcli-paired-operator-acceptance/v1`, with `decision: "approved"`, `approved_by`, `decided_at_utc`, `sessions` and `timing_exception`. Its top-level bindings, repeated identically in **each** session, are:

| Field | Required value |
| --- | --- |
| `staging_run_id` | Original successful Release run ID as an integer. |
| `source_sha`, `version`, `packages` | Exact prepared source/shared version and filename-to-SHA-256 map for both archives. |
| `preparation_sha256`, `acceptance_sha256` | SHA-256 of original `prepared.json` and `accepted-pair.json`. |
| `readme_sha256` | SHA-256 of the source and packed README used in every fresh session. |

`sessions` contains exactly one accepted record for each `client`: `Claude Code`, `Claude Desktop`, `VS Code`. Each record requires:

- `status: "passed"`, `actual_client: true`, the repeated bindings above, `operator`, `observer`, `os_version`, `client_version`, `harness`, `launch_environment`, `executable_path`, `selected_tenant`, unique `party_id`, `started_at_utc`, `ended_at_utc`, and arrays `assistance` and `failures` (retain every miss, even when later corrected).
- `environment_approval`: `decision: "approved"`, `ready: true`, `owner`, `target`, `namespace_uid`, `tenant` matching the session, `approved_at_utc` and `expires_at_utc`. Its approved window contains the whole session. The session begins after original staging completion and ends before the explicit decision.
- `server_identity: {"name":"hexalith","version":"<accepted-version>"}`, `tools` containing exactly the five generic tool names, `modules` and `operation_lists` containing `parties` and `tenants`, and `described_operations` containing `tenants.get-tenant`, `parties.create-party`, `parties.get-party`.
- `tenant_read`: `tenant` and `document_id` equal to `selected_tenant` (the canonical tenant returned by current `tenants.get-tenant`), `is_active: true`, `membership_verified: true`. A different tenant, including historical `system`, is refused.
- `command_result`: `status: "accepted"`, selected `tenant`, `aggregate_id` equal to the fresh Party ID, canonical uppercase ULID `message_id` and `correlation_id`.
- `persisted_party`: selected `tenant`, matching `id`, `isActive: true`, `isErased: false`, `synthetic_fields_verified: true`. The actual result excerpt must retain the checked synthetic person, contact and identifier values.
- `evidence`: exactly `initialization`, `discovery`, `tenant_read`, `command`, `persisted_party`, `cleanup`, `environment_approval`. Each value is `{"content":"<actual sanitized excerpt>","sha256":"<SHA-256 of the UTF-8 content string>"}`. Preserve actual request/result bodies, tool identities, timestamps and public IDs. Hashes alone without content are insufficient.

`timing_exception` in `scripts/verify-paired-publication.py` now reads the tracked exception at `docs/release/operator-setup-timing-exception.json` (moved off `_bmad-output/`):

```json
{
  "reference": "docs/release/operator-setup-timing-exception.json",
  "sha256": "<SHA-256 of docs/release/operator-setup-timing-exception.json>",
  "elapsed_seconds": 685,
  "first_time_operator": false,
  "unassisted_success": false,
  "decision": "accepted-existing-exception"
}
```

Under the retired paired workflow, the actual-session path independently compared session timestamps, actual calls and persisted results with the packet, and both paths verified original package hashes, receipt hashes and full source against the staging run before dispatch while retaining the full packet and its hash under Story 4.18. Source, SDK, dependency, README or package changes invalidated an earlier candidate, and historical client evidence never transferred.

For a failed/uncertain/partial publication under the retired paired workflow, operators preserved `paired-publication-outcomes`, the original authenticated staging archives, per-package intent/result/public receipts, release tag and durable publication markers, and determined each public version's presence and signature-aware consumer contents before proposing a recovery. No automatic paired recovery, duplicate push, same-version repack, new independent bootstrap version or completion claim is allowed. Under the retired workflow (no longer runnable in `.github/workflows/release.yml`, which has no `bootstrap` phase), bootstrap recovery was verification-only for the exact 1.0.0, 1.1.0 and 2.0.0 tag/SHA bindings in [the bootstrap history](bootstrap-history.md), required an already-public package, full paired current-main gates and independent historical source gates, and obtained no NuGet publication key and performed no package push or GitHub release edits. Ordinary bootstrap dispatch was refused before production approval, and public-tool NuGet presence permanently closes every ordinary Abstractions push regardless of marker or recovery environment state. A reviewed recovery must explicitly account for every package; publication cannot make two NuGet pushes atomic.

The historical 2.0.1 records above apply to their archived source and package pair. Record a new release as published only after checking both public versions and their consumer contents under the central procedure.
