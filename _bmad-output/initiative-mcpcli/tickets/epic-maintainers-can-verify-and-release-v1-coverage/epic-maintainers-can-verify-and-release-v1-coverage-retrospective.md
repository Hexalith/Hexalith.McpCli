---
epic: 4
date: 2026-11-06
verdict: rejected
criteria: declared
headless: false
---

# Epic 4 retrospective — Maintainers Can Verify and Release v1 Coverage

## Epic summary

- **Selection and completion:** The user selected Epic 4 explicitly (`/bmad-retrospective epic 4`). `detect-epic --epic 4` returned `story_count: 18`, `pending_stories: []`, retro key `epic-4-retrospective` = `optional`.
- **Declared criteria:** `_bmad-output/initiative-mcpcli/archive-v6/epics.md:1058-1592` (Stories 4.1–4.18), compiled in `../../archive-v6/epic-4-context.md`.
- **Inclusive implementation range:** `2d8d4d201e717871e3253cf8d311d35422139851..6173885d0132184a658b39ac421ec16848a3bb15`. Story 4.1 records `2d8d4d2` as its pre-change baseline, so the range includes the first story commit without a parent adjustment. The right endpoint is the final Story 4.18 review commit. `ad7bf9e fix: submodules`, a commit that changes only gitlinks, landed during this retrospective and falls outside the range.
- **Commit and churn evidence (`git_evidence.py`):** 238 commits, 14 merges (10 measured on the first-parent spine; four were never measured), 12,681 changed paths. Subjects attribute 82 commits to story ids (4.6: 10, 4.12: 9, 4.13: 7, 4.18: 7). The other 156 are `/pushall` syncs, gitlink moves, CI pin alignments and quick-spec work. Churn splits as follows:
  - Evidence artifacts: 12,310 paths, +1,046,235 lines, all under `_bmad-output/implementation-artifacts/evidence/`.
  - Code outside `_bmad-output/` and `references/`: 319 paths, +42,202/−4,185.
  - Production `src/`: only 15 files, +235/−43 (`git diff --stat 2d8d4d2 6173885 -- src/`).
  - Code growth by area: vectors, plans and fixture JSON +11,123; C# tests +10,452; Python tests +10,216; Python release/topology/conformance implementation +6,103; workflows +924.
- **Evidence available:**
  - Epic spec (`../../archive-v6/epics.md:1058-1592`) and compiled context.
  - All 18 story specs plus six quick-specs created in range (`spec-add-six-domain-modules.md`, `spec-ci-published-gateway-profile.md`, `spec-preserve-frozen-live-peer-cohort.md`, `spec-resolve-five-deferred-guidance-items.md`, `spec-sync-compatible-tenants-peer.md`, `spec-sync-qualified-dependency-closure.md`).
  - Sprint status and the Epic 3 retrospective (`epic-3-retro-2026-10-16.md`, verdict `rejected`).
  - Deferred-work ledger: Epic 4 added 58 entries under 22 headings, `deferred-work.md:473-794`.
  - Release-run history (`gh run list --workflow release.yml`), git tags, and nuget.org version indexes.
  - The published 2.0.1 tool, installed and exercised in isolation.
- **Session logs:** 75 Claude Code session transcripts exist for this project, dated 2026-10-08 through 2026-11-06 (`~/.claude/projects/-home-administrator-projects-hexalith-mcpcli/*.jsonl`). They were inventoried, not read. Process lessons below rest on spec review logs, commit history and the ledger, not on transcript reasoning. Cursor and Codex sessions (the `/pushall` commits) left no transcripts here.
- **Narrowed scope:**
  - The diff-scope review (`bmad-review`: adversarial, edge-case and verification-gap lenses) read a 9,735-line staged code diff over 74 files: `src/`, release/topology/conformance Python implementations, workflows, AppHost and Integration.Tests. Test bodies, vector/plan JSON and evidence artifacts were read only as supporting context.
  - Upstream gitlink internals (Tenants, Parties, Builds, AI.Tools) were consulted where a story claims upstream delivery. They were not reviewed as diffs.
  - The private live topology (`tools/live-topology/run-isolated.py`) was not started. Live semantics rest on the recorded CI runs.

## Findings

Sources were gathered by four delegated evidence passes and the review lenses. Two reconciliation passes cover stories 4.1–4.9 and 4.10–4.18; a third covers the aggregate code views. The `bmad-review` lenses that ran were adversarial, edge-case and verification-gap. Each finding below was re-checked against its primary source before routing. Each carries two dispositions: what to do with this instance, and what would prevent the next one.

### F1 — `main` is red at the end of the epic: the blocking gate fails (blocking; fix now)

- **Evidence:**
  - CI run 42191198755 on `6173885` fails two jobs. `topology-vector-discovery` fails `test_workflow_pin_matches_builds_gitlink` (`tools/live-topology/test_ci.py:2004-2017`): `ci.yml:18` and `commitlint.yml:19` pin Builds `06a51f55…`, while the gitlink is `7c7c1b96…`. `ci / aspire-tests` "Run Aspire hook" reports all 21 vectors failed plus the independent smoke.
  - The first red commit is `d0b0fd1 build: sync local changes via /pushall` (run 42184403625). It moved 13 gitlinks, including Builds, EventStore, Tenants and Parties, and bumped ModelContextProtocol 2.3.0→2.3.1. It updated `tools/dependency-policy.json` but not the workflow pins.
  - The Story 4.18 pass-4 commits (`c676330`, `8a02c3d`, `6173885`) then landed on that red `main`. The last green `main` is `cadc4d1` (run 42130012324).
  - Locally at `ad7bf9e` (gitlink `beb85e49`) the same equality test still fails, as the aggregate pass re-ran it.
- **Pattern:** this is not a one-off. In the range, 20 commit subjects mention aligning pins, including seven explicit "align Builds workflow pins with gitlink" commits (`4274235`, `ac6f6de`, `c8b9570`, `88cc300`, `01394f3`, `f24266b`, `fb973d8`). 29 of the 238 commits are `/pushall` syncs, and the Builds gitlink moved 30 times.
- **Instance:** fix now. Restore green `main` (pin alignment, then diagnose the 21-vector failure) before any further release or Epic 5 work that relies on the lane.
- **Prevention:** a gitlink move must run the pin-equality test and Manifest.Tests before it commits, or the workflow pin must be derived from the gitlink. A commit on top of a red `main` should stop the workflow rather than proceed.

### F2 — The publication history breaks AD-17's one-time bootstrap and shared version (fix the guard now; reconcile the spec)

- **What AD-17 requires:** "a one-time bootstrap phase … publish only that package before upstream decoration begins … Both published packages share one version from that point onward" (`architecture/…/ARCHITECTURE-SPINE.md:160`).
- **What happened:**
  - nuget.org shows Abstractions at 1.0.0, 1.1.0, 2.0.0 and 2.0.1, but the tool only at 2.0.1.
  - **1.1.0** was published by release run 40576687691 at `8d4a8c0` on 2026-10-27. That was after Parties and Tenants were decorated and enrolled (`558ce91`, `f20a4e0`). No spec, sprint entry, ledger row or README records or authorizes it. The only mentions are incidental: the rejected `spec-4-14:515,608,709` findings and 4.16 evidence.
  - **2.0.0** was published alone by bootstrap run 41510077761 at `06cfdf2`. Its spec records the outcome, not a decision (`spec-4-18:272`).
- **What still allows it:**
  - Abstractions-only bootstrap is now closed only by the presence of the lightweight tag `mcpcli-paired-publication-started` (`scripts/release-request.py:72-81`).
  - The check is skipped whenever `MCPCLI_RECOVERY_VERSION` is non-empty (`release-request.py:115`; `scripts/verify-release-source.py:155`).
  - `bootstrap` is still a dispatch choice (`.github/workflows/release.yml:10`).
- **Bootstrap pushes get weaker integrity checks than paired pushes:** no post-push public download or comparison, no nuspec commit binding, and different build flags (`scripts/release-publish.sh:17-43`, `scripts/validate-release-packages.py`; adversarial lens, verified by reading the code).
- **The paired path can still strand Abstractions:** a refusal by the full network preflight before push 2 leaves Abstractions public alone (`scripts/publish-paired-release.py:118-128`, `:166-170`). No shipped path completes the pair afterwards; `spec-4-18:25` accepts that pushes cannot be atomic. The back-to-back push loop has not yet run in production: 2.0.1 was pushed by the earlier code, with an 8-minute gap (`spec-4-18:93`).
- **Instance:** propose these guard fixes:
  - refuse bootstrap whenever `Hexalith.McpCli` has any published version on nuget.org, independently of the tag;
  - key the skip on `--tagged-recovery` only;
  - restrict `bootstrap` to tagged historical recovery.
  Record a human decision that 1.1.0 and 2.0.0 are accepted historical deviations from AD-17. Defer a completion mode for a stranded pair.
- **Prevention:** an architecture rule that says "one-time" needs an executable latch keyed on registry state, not on a deletable marker.

### F3 — An out-of-sprint breaking change shipped in v1 without planning reconciliation (spec reconciliation)

- **The change:**
  - PR #3 (`3ff4bff`, branch `feat/story-2-14-explicit-scopes-20261102`; empty body, 0 reviews), plus `1b369a9`, `06cfdf2`, `6e63ecc` and `4052803 feat(scopes)!`.
  - It added `PlatformScope` to both Abstractions attributes, and lowercased per-call and session tenants (`src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:114-118`).
  - It reserved the public tenant `system` (`:125-128`), gave a declared scope precedence over the session tenant (`:316-324`), and added `MCPCLI_HOME` (`Settings/ProfileStore.cs:22-62`).
- **No plan covers it:**
  - No Story 2.14 exists (`../../archive-v6/epics.md` stops at 2.11; sprint status has none).
  - No planning artifact changed anywhere in the range (`git diff --stat 2d8d4d2 6173885 -- _bmad-output/initiative-mcpcli/` is empty).
  - `../../archive-v6/epics.md:1288` still specifies Tenants with `fixedTenant: system`. Architecture AD-9 says the tenant must *match* the pattern, which means validating it, not normalizing it.
  - "AD-27" in the code comment is an EventStore decision, not an McpCli one.
  - `spec-4-18:121` declined to record the change because the spec was frozen, and `spec-4-18:25` forbade production behavior changes, yet 2.0.1 shipped them.
- **Guidance is now stale:** README documents the behavior (`README.md:417,488,500,502`). The repository's own agent guidance does not: the tenant rule at `AGENTS.md:85` (and `CLAUDE.md`, `.github/copilot-instructions.md`) omits platform-scope precedence and the reserved tenant, and says "used as supplied" for a value that is now lowercased. `AGENTS.md:78` still names ModelContextProtocol 2.2.0 and System.CommandLine 2.0.12, against the pinned 2.3.1 and 2.0.14 (`tools/dependency-policy.json:64,66`).
- **Instance:** propose a sprint change proposal, or a direct PRD/architecture/epics update, that adopts platform scopes, tenant canonicalization, the reserved tenant and `MCPCLI_HOME`. Update the three agent entry points together.
- **Prevention:** route every behavior-changing PR, including user-merged ones, through a story or change proposal, so the sprint plan and the frozen story specs never disagree with the shipped behavior.

### F4 — Story 4.5 was closed with seven open review patches (fix now)

- **Evidence:**
  - Spec frontmatter says `status: 'in-progress'` while sprint status says `done`. Commit `38a067a` flipped the spec from done to in-progress and left the sprint file alone.
  - The seven `- [ ] [Review][Patch]` items at `spec-4-5:254-260` are all absent from the tree. The `access.Catalog is null` guard (`tests/Hexalith.McpCli.Core.Tests/InventoryCoverageGate.cs:269`) is not protected, because `RejectsEmptyCatalog` also trips the public error path. The `UnauthorizedAccessException` branch (`:33`) is untested.
  - The `exclude-unknown` and `target-prefix` rows are missing from `RejectsInvalidScope` (`InventoryCoverageTests.cs:232-255`). The comment and trailing-comma test asserts only a prefix (`:383`).
  - Two README diagnostic-wording fixes are missing (`tools/inventory-coverage/v1/README.md:67-76`).
- **Instance:** fix now (tests and README), then mark the spec done.
- **Prevention:** the story-completion step should refuse `done` while a spec carries unchecked `[Review][Patch]` items. This repeats the repository's known pitfall: guards that no test protects.

### F5 — 2.0.1 acceptance was not specific to the released candidate (accepted for 2.0.1 by human decision; fix the gate for later releases)

- Story 4.17's three client sessions passed "with assistance" against staged **1.2.0** with Tenants 5.10.0 `system` routing (`docs/release/operator-setup-history.md:28-30`). That predates the breaking scope change in F3.
- 2.0.1 was accepted through the automated path, which records "no sessions or new human byte-review result claimed" (`docs/release/operator-setup-checklist.md:9`). The user authorized this explicitly for that publication (`spec-4-18:29`). This is a human override and is recorded here as an accepted deviation.
- The shipped verifier accepts the `user-requested-human-validation-bypass` attestation for **any** future version (`scripts/verify-paired-publication.py:248-256`). It also hard-codes the historical 685-second timing exception read from `_bmad-output/…/story-4-17/timing-attempts.json` (`:33`, `:264-270`).
- The timed run was the user's own: assisted, not a first-time operator (`timing-attempts.json`). The first-time measurement remains deferred (`deferred-work.md:735`). The README quick start has "never been run end to end … against a live Gateway" (`spec-4-17:287`).
- No gate runs the published bytes, or the MCP head, against a live Gateway. The live lane drives the source-built ConformanceHost through the CLI only (`tools/live-topology/run-vectors.py:90`, `run_live.py:39`), as Story 4.13 intends. Staging smoke runs offline (`scripts/smoke-paired-tool.py:110-116`).
- **Instance:** propose scoping the bypass to a committed `{version, source_sha, authorization reference}` entry, or removing it. Move the timing exception out of `_bmad-output/`.
- **Prevention:** an approval written as "for this publication" must expire in code as well as in the spec.

### F6 — CI diagnostics redaction leaks credential shapes in a public repository (fix now)

- **Reproduced in this retrospective:** `tools/live-topology/ci.py` `sanitized("Authorization: Bearer syntheticOpaqueToken123")` and a truncated `-----BEGIN PRIVATE KEY-----` block both come back unchanged (`ci.py:43-45`).
- The repository is **PUBLIC** (`gh repo view`), so CI logs and uploaded evidence are public.
- The ledger already holds these as "High" deferrals under the 4.18 heading (`../../deferred-work.md`, Story 4.18 section: opaque bearer, truncated PEM, malformed XML).
- There are five divergent redaction implementations (`ci.py:43-100`, `NativeCatalogDiagnostics.cs:13-34`, `scripts/verify-paired-publication.py:116-209`, `scripts/verify-release-source.py:12-21`, `tools/live-topology/live_plans.py:186-191`). The C# port and the paired verifier already redact to end-of-input; `ci.py` does not.
- The adversarial lens also reports the test JWT signing key passed on argv, and `DAPR_CERT_KEY` exported to every child process (`tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs:34`; `tools/live-topology/run-isolated.py:156-161`).
- A read-only scan of all committed evidence found **no** real secrets: no bearer tokens, JWT-shaped strings, NuGet keys or GitHub tokens. Its four PEM markers are test fixtures or test names.
- **Instance:** fix now. Extend `ci.py` redaction to opaque bearer values and to end-of-input PEM, add a malformed-XML fallback, and test direct, escaped and truncated cases.
- **Prevention:** keep one shared redaction module for Python and test its parity with the C# port.

### F7 — Tenant canonicalization lets one non-ASCII input alias an ASCII tenant (defer upstream; low)

- **Reproduced on the published tool:** `--tenant "Kelvin"` spelled with U+212A KELVIN SIGN goes out on the wire as `"tenant":"kelvin"` (local capture listener).
- The aggregate pass scanned every code point from U+0080 to U+10FFFF. Only U+212A lowercases into ASCII, so `system` is unreachable this way.
- The behavior is shared with the Gateway contract: EventStore `TenantCanonicalizer.TryCanonicalize` does the same `ToLowerInvariant()` (`references/Hexalith.EventStore/src/Hexalith.EventStore.Contracts/Identity/TenantCanonicalizer.cs:21`). This is therefore not a client/server mismatch, and Gateway grants still authorize the resolved tenant.
- The payload tenant member is still compared ordinally against the lowercased value (`OperationExecutor.cs:143-147`). So `--tenant Acme` with payload `"Acme"` is rejected as a disagreement (adversarial lens; read from the code).
- No test covers non-ASCII tenant input.
- **Instance:** defer to the EventStore owner (refuse non-ASCII before lowercasing), then mirror the fix and add tests in McpCli.
- **Prevention:** a canonicalization contract needs negative tests for non-ASCII input.

### F8 — The live-topology runners are not generic (defer; consolidate into data)

- **The rule:** "Keep the runners in `tools/live-topology/` generic" (`AGENTS.md`). An approved exception exists, but its ledger row is still open (`deferred-work.md:666`).
- **The runners branch on module:**
  - `tools/live-topology/ci.py:251-257,289,329-330,567-583` branch on Tenants and Parties.
  - Parties is built with `-p:HexalithTenantsVersion=5.11.2` while the enrolled Tenants is 7.0.4 (`ci.py:569-571`; `tests/Hexalith.McpCli.AppHost/Program.cs:125,146`).
  - `native_cohort.py:13-35` hard-codes Tenants `7.0.4`.
  - `scripts/verify-paired-publication.py:35,305-307` hard-codes operation and module names.
- **Version literals are duplicated:** `"7.0.4"` appears 23 times in 8 non-JSON files, and `"4.1.0"` 49 times in 12 files.
- **The topology does not use the planned helpers:** Story 4.12 planned published helpers, but Tenants starts from source via `AddProject` (`Program.cs:95-96`). `Hexalith.Tenants.Aspire` is referenced but never called, and this is deferred (`spec-4-18:146`). The agent entry points still describe a published-helper-only topology.
- **Instance:** defer. Move module identities, versions and project paths into `tools/live-topology/native-runtime.json`, and have the runners and the AppHost read them.
- **Prevention:** add a test that fails when a runner names an enrolled module.

### F9 — Duplication across the release, topology and conformance tooling (defer)

- **Measured by the aggregate pass:**
  - five redaction implementations (F6);
  - three zip member-safety variants (`verify-paired-publication.py:85` versus `:334` versus `validate-release-packages.py:76`);
  - seven nuspec extraction sites with three behaviors;
  - two restored-archive verifiers with different strictness (`ci.py:189-241` versus `native_cohort.py:132-165`);
  - several kill ladders (`ci.py:104`, `run-vectors.py:69`, `run-isolated.py:28`, `run_loopback.py:305-318`);
  - 23 `subprocess.run` calls without a timeout in `scripts/`;
  - four private C# `Digest` helpers with mixed hex casing.
- **Files that grew large over the epic:** `tools/live-topology/test_ci.py` (0→2,021 lines, 87 tests, a 188-line `setUp`), `scripts/tests/test_bootstrap_release.py` (0→1,857), `DependencyPolicyTests.cs` (263→1,095), `tools/live-topology/ci.py` (0→804; it mixes redaction, process supervision, NuGet and Gateway provenance, toolchain download and lane execution), and `README.md` (132→598).
- **Checked and clean:** no `.cs` file added or changed in the range holds more than one type; all 11 new C# regexes anchor with `\z`; no new `Ulid.TryParse` or `Guid.TryParse` appears.
- **Instance:** defer. Extract shared helper modules (redaction, zip safety, nuspec, bounded subprocess) before Epic 5 adds more release paths.
- **Prevention:** before adding a new security helper, search for an existing one and reuse it.

### F10 — Epic 3's rejected verdict did not gate Epic 4 (process)

- Epic 3 was `rejected` (`epic-3-retro-2026-10-16.md` frontmatter). Its blocking F1, the incomplete advertised §G output schemas, was never remediated: `src/Hexalith.McpCli.Mcp` is unchanged across the whole range, and all three `epic-3-retro-item-*` action items are still `open`.
- v1 (2.0.1) therefore shipped with a contract gap that was already known.
- Epic 5 Story 5.1 moved to `ready-for-dev` in the working tree (another session) before this retrospective rendered its verdict.
- **Instance:** carry the Epic 3 items forward (see the follow-through section). Ask the owner whether the §G gap is accepted for v1.
- **Prevention:** an epic gate should read the previous retrospective's `verdict` frontmatter before the next epic starts, which is exactly what the frontmatter exists for.

### F11 — Approval provenance and upstream review records differ from the declared criteria (open question; accept or reconcile)

- **Who approved:** every owner approval traces to the requesting user.
  - Stories 4.1–4.4 say so explicitly: "no named signatory or separate external maintainer approval is asserted" (`parties-migration-inventory-v1.md:42-43`; `folders-migration-inventory-v1.md:9`; `projects-…:8-11`).
  - The release inventories label the authority `owning-maintainer` (`tools/inventory-coverage/v1/parties-approved.json:54-55`). The receipt they cite records "The requesting user in this conversation; no separate named or external signatory is asserted" (`evidence/story-4-10/candidate-approval.json:37`).
- **Where the description reviews live:** Stories 4.8 and 4.10 require them to be "recorded in the Tenants/Parties pull request" (`../../archive-v6/epics.md:1323`, `:1376`). Both live in McpCli evidence instead. The Tenants decoration went straight to `main` with no PR (`evidence/story-4-8/approvals.md:54-57`: "that pull request does not exist yet"), and Parties PRs #55–#57 contain no review.
- **How upstream changes landed:** the AI.Tools rule (4.15) also went directly to `main`. `spec-4-15:40` and `:70` record that the agent treated the user's approval as sufficient publication authority.
- **Instance — decided 2026-11-06:** the owner confirmed in this retrospective that single-maintainer approval is the intended governance model. This is recorded as an **accepted deviation**: requesting-user approval satisfies "owning maintainer", and McpCli evidence satisfies the "recorded in the Tenants/Parties pull request" criteria of Stories 4.8 and 4.10. Later retrospectives should not re-flag it. The wording reconciliation in `../../archive-v6/epics.md` belongs with item 3's planning update.
- **Prevention:** declare the approval model (single owner versus separate maintainers) in the PRD, so stories stop narrowing it one at a time.

### F12 — Deferral handoffs and ledger hygiene (reconcile)

- **Volume:** Epic 4 added 58 ledger entries under 22 headings (`deferred-work.md:473-794`). Of the 38 entries for 4.10–4.18, 29 are still open. For 4.1–4.9, only one of about 20 entries carries a `status:` line.
- **Fixed in code, still open in the ledger:**
  - the 4.3 Builds/policy mismatch (`0d89988`);
  - the 4.5 "enrolled module without inventory" gap (`EnrolledInventoryCoverageGate.cs:25`, `ci.yml:112`);
  - 4.8 enrollment (`f20a4e0`).
- **Stale row:** the 4.11 benchmark-flake row (`deferred-work.md:581`) is still recorded as "maybe-false". Later evidence shows the limit was exceeded (a 515 ms retry in `spec-4-14:212`; 547.18 ms on Windows in `spec-4-16:128`), and 4.16 added `DisableParallelization` (`CatalogPerformanceTests.cs:12-27`).
- **Handoffs never closed:**
  - the 4.1 `delete_party` missing-or-erased outcome handed to 4.11/4.13 (`deferred-work.md:473-476`): no later spec mentions it;
  - 4.9 D4 (update or deactivate a never-created party; Parties `PartyAggregate.cs:870`);
  - three 4.7 dependency-gate deferrals (`deferred-work.md:498-508`).
- **Narrowed benchmark:** Story 4.11 times only `CatalogBuilder.Build`, excluding process startup and assembly loading (`spec-4-11:35-36`).
- **Quick-spec left open:** `spec-add-six-domain-modules.md` is still `in-progress`, with nine unchecked items.
- **Instance:** reconcile the ledger rows against delivered evidence; do not append duplicates. Close or reassign the handoffs.
- **Prevention:** same as Epic 3's F3. Follow every intra-epic deferral to a disposition before the epic closes.

### F13 — Evidence volume committed to a public repository (defer; retention policy)

- **Volume:** 12,310 evidence files (+1,046,235 lines) are committed under `_bmad-output/implementation-artifacts/evidence/`. They include full CI job logs, cluster inspection JSON (`story-4-17/remote-inspection-20261030/cluster.json`, 7,004 lines) and upstream patch dumps (`story-4-11/release-preparation-20261021/tenants-changes-all.patch`, 6,656 lines).
- **Shipped tooling depends on that tree:** release tooling reads it (`verify-paired-publication.py:33`), so cleaning it would break releases.
- Combined with F6, every committed log depends on redaction that is known to be incomplete. Today's scan found no secrets, but that scan used a regex over text files only.
- **Instance:** defer. Define a retention policy that keeps hashes and summaries in git and full logs as expiring artifacts, and decouple release tooling from `_bmad-output/`.
- **Prevention:** cap evidence per story, and run a secret-scanning hook on evidence commits.

### F15 — The release smoke receipt certifies a fixed list of checks that no test exercises (fix now)

- `scripts/smoke-paired-tool.py:89` writes the constant `checks: ['version', 'offline-discovery', 'config', 'json-lf', 'errors', 'mcp-protocol', 'output-file', 'table']`. `scripts/compare-paired-evidence.py:55-57` accepts the receipt by set equality.
- No test calls `smoke()` or `json_document`; the tests reach only `config_smoke`, `mcp_smoke` and `execute_command` (`scripts/tests/test_paired_smoke.py:63,110,170`).
- The verification-gap lens deleted, in a scratch copy, both invalid-home `require` lines and the LF/BOM `require`. The 40 smoke and release tests still passed.
- The receipt is honest only while every step still runs: a failing `require` raises. But a deleted or weakened check goes unnoticed, and `accepted-pair.json` feeds 4.18 publication.
- The CLI behavior itself stays pinned by `InvalidHomeIsAConfigurationErrorAsync`.
- **Instance:** fix now. Test `smoke()` against a fake tool for each refusal, or build `checks` from the checks that actually executed.
- **Prevention:** the repository rule "every new guard needs a test that fails when the guard is removed" applies to release evidence producers as much as to product code.

### F14 — Smaller verified review findings (route individually)

- `tools/conformance-vectors/v1/check_enrolled.py:22` accepts an approval receipt with no `status` as approved. Fix now: a one-line `!=` check plus a test.
- Owner approvals bind vectors and inventories but not the companion live plans. `live_plans.py:369` freezes plans with no expected hash, so persisted-effect barriers can be weakened without re-approval. Defer: add `planFilesSha256`.
- The outer vector-lane bound of 16,200 s is below the sum of the per-vector budgets (21 × 960 s), and the literal `21` is pinned (`ci.py:706,711-720`; `ci.yml:167`). Defer.
- `MCPCLI_HOME` accepts a directory that does not exist yet and does not reject a symlinked home (`ProfileStore.cs:34-60`). Defer, low.
- `scripts/compare-paired-evidence.py:109` writes the fixed text "refused; stories 4.17–4.18 remain outstanding" into every `accepted-pair.json`. Fix with the next release-tooling change.
- `CliRunner` builds `new ProfileStore()` from the process environment (`src/Hexalith.McpCli/Cli/CliRunner.cs:67`), so an injected `readEnvironment` never governs `MCPCLI_HOME`. A host or test that injects its environment can still reach the real profile. Defer, low. Edge-case lens; verified in the code.
- `tools/live-topology/run-isolated.py:19,148-226`: the inner worst case (prerequisites, then 900 s, then the stop ladders) can exceed the 960 s outer bound. A TERM that arrives during `finally` skips cleanup and the `result.json` receipt. Defer. Edge-case lens; not reproduced.
- The version marker lookup in `scripts/publish-paired-release.py:72-73` uses prefix-matching refs. A tag such as `…-v2.0.1-rc.1` would refuse an unstarted version. This fails safe; low. Edge-case lens.
- Overlap between lenses: the adversarial and edge-case lenses independently flagged the push-2 preflight (F2), Kelvin-sign tenant aliasing and asymmetric payload tenant matching (F7), the lane time budget (above), and incomplete converter probing in `SchemaDeriver` for envelope value objects (`SchemaDeriver.cs:452-482`). The last is plausible but unreproduced, because no enrolled contract uses such a converter. Defer.
- Regression gaps in the platform-scope `src/` changes (verification-gap lens):
  - the `MCPCLI_HOME` control-character clause (`ProfileStore.cs:43`) is never what rejects a test value, because every control-character case is also relative (`ProfileStoreTests.cs:26-38`);
  - the two `PlatformScope` refusal messages (`CatalogBuilder.cs:199-205`) are asserted only by `Contains("PlatformScope")` (`PlatformScopeTests.cs:178`).
  Fix both with exact-message rows. Otherwise the lens found the new tenant, scope, schema and terminator behavior pinned with full error documents through both heads.
- The adversarial lens's "PlatformScope bypasses the operator tenant pin" was **dropped**. A declared scope takes precedence over the session tenant exactly as a module's `FixedTenant` always has (AGENTS.md: "a Module's fixed tenant first"), so no new bypass exists.
- The `FixedTenant = "system"` exemption is deliberate legacy compatibility (`6e63ecc`). It is accepted, with a note that no enrolled module uses it any longer.

## Behavior verification

All local checks ran on `ad7bf9e`, which differs from the range end `6173885` only in six gitlinks. Every root submodule's checkout matched its HEAD gitlink.

| Check run during this retrospective | Result |
|---|---|
| `dotnet restore Hexalith.McpCli.slnx` | Passed |
| `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` | Passed, 0 warnings, 0 errors |
| `dotnet test tests/Hexalith.McpCli.Abstractions.Tests --no-build -c Release` | 20 passed |
| `dotnet test tests/Hexalith.McpCli.Analyzers.Tests …` | 19 passed |
| `dotnet test tests/Hexalith.McpCli.Core.Tests …` | 748 passed, 4 skipped (3 Windows-only ACL tests, opt-in `CatalogPerformanceTests.MeasureFirstConstruction`) |
| `dotnet test tests/Hexalith.McpCli.Manifest.Tests …` (after a fresh restore) | 338 passed. The `ad7bf9e` Builds gitlink move is consistent with `tools/dependency-policy.json`. |
| `dotnet test tests/Hexalith.McpCli.Cli.Tests …` | 489 passed, 2 Windows-only skips |
| `dotnet test tests/Hexalith.McpCli.Mcp.Tests …` | 92 passed |
| `dotnet tests/Hexalith.McpCli.Core.Tests/bin/Release/net10.0/Hexalith.McpCli.Core.Tests.dll -class Hexalith.McpCli.Core.Tests.EnrolledModuleCoverageTests` | 5 passed |
| `python3 tools/conformance-vectors/v1/check_enrolled.py --output <scratch>` (pinned `tools/conformance-vectors/v1/requirements.txt` in a private venv) | Hexalith.Parties.Contracts@1.5.1: 7 operations; Hexalith.Tenants.Contracts@7.0.4: 14 operations. "Complete vector replay passed" for both: exact approved artifacts and vectors, with CLI and MCP replay against the loopback Gateway. "full-v1 acceptance: True". Exit 0. |
| Published package index (nuget.org flat container) | `Hexalith.McpCli`: 2.0.1 only. `Hexalith.McpCli.Abstractions`: 1.0.0, 1.1.0, 2.0.0, 2.0.1. |
| `dotnet tool install Hexalith.McpCli --version 2.0.1 --tool-path <isolated>` with a private `MCPCLI_HOME` | Installed; `hexalith --version` prints `2.0.1` |
| Published tool, offline discovery: `modules`, `operations parties`, `operations tenants`, `describe tenants.create-tenant`, `describe parties.list-parties` | Two modules: `parties` (7 operations: 4 writes, 3 reads) and `tenants` (14 operations). Tenants writes declare envelope `platformScope: "platform:tenants"` with no `tenant` argument. The Parties list keeps a `tenant` argument. |
| Published tool, raw MCP stdio (`mcp --transport stdio`, protocol `2025-06-18`), normal and `--read-only` | Normal: five tools in fixed order. Read-only: four (no `send_command`). `list_modules` returns both modules. Stdout carried no non-JSON lines. Exit 0. |
| Published tool, tenant normalization against a local capture listener (`query parties.list-parties --url http://127.0.0.1:<port> --payload '{}' --tenant …`) | `ACME` → wire `acme`. `SYSTEM` and `system` → `validation_failed` `/tenant` "The public tenant 'system' is reserved." `t` + U+0130 → refused. **`Kelvin` written with U+212A KELVIN SIGN → submitted as wire `"tenant":"kelvin"`** (see F7). |
| GitHub CI on `main` at range end `6173885` (run 42191198755) | **Failed.** `topology-vector-discovery` fails `test_workflow_pin_matches_builds_gitlink` for `ci.yml` and `commitlint.yml` (pin `06a51f5…`). `ci / aspire-tests` "Run Aspire hook" reports all 21 vectors failed plus the independent smoke. Same result at `d0b0fd1` (run 42184403625). Last green `main`: `cadc4d1` (run 42130012324). The 2.0.1 publication SHA `aa2845e` was green (run 42072073153). |

The verification-gap lens also ran two suites, read-only, at `ad7bf9e`. `scripts/tests` passed all 161 tests. `tools/live-topology` (`python3 -m unittest discover`) ran 195 tests with 2 failures, both subtests of `test_workflow_pin_matches_builds_gitlink` (F1).

The private live topology was not started locally. Live semantic acceptance rests on the hosted runs above and the story-recorded runs, so the current red state is observed, not reproduced. The retrospective was not used to diagnose why the live vectors fail at `6173885`.

## Previous-retro follow-through

Scope: every `action_items` entry in `../../archive-v6/sprint-status.yaml` belonging to an epic before this retrospective that is not `done`. All 18 entries were still `open` in the file, including those Epic 3's retrospective proposed as done, because no transition was confirmed then. On 2026-11-06 the owner confirmed all eleven proposed transitions below: nine to `done` and two to `in-progress`. They are written through `sprint_status.py --set-action-status`. The seven "leave open" entries are unchanged. The legacy upstream-PR tracking item was confirmed as `in-progress`, even though F11 was later accepted. It can be retired with a separate confirmation.

| Exact selector | Evidence | Proposed |
|---|---|---|
| Legacy `epic: 1`, action `Implement the structural seed in Story 1.1 (Directory.Build.props, Directory.Packages.props, global.json, package.json + commitlint.config.mjs, .releaserc.json, tools/release-packages.json, thin ci.yml/release.yml/commitlint.yml) so Stories 4.6 and 4.14 can use the release and CI workflows` | All ten named files exist. Stories 4.6 and 4.14 used them (`release.yml`, `ci.yml`). | **done** |
| Legacy `epic: 1`, action `Land the JsonSchema.Net 9.4.0 central pin in Hexalith.Builds before Story 1.3, and HexalithMcpCliVersion before Story 4.6 (upstream repo, not references/)` | `HexalithMcpCliVersion` was added upstream in Builds (`650de630`/`eeab884d`, 2026-10-17) and is now at `references/Hexalith.Builds/Props/Directory.Packages.props:19,105`. The JsonSchema.Net central pin is 9.6.0 (`:214`) and matches `tools/dependency-policy.json:32`. | **done** |
| Legacy `epic: 2`, action `In Story 2.5, run and record the query spike against locally started EventStore Gateway and Tenants, test the candidate list-tenants aggregateId constant, and hand the result to the Tenants maintainer for the final decision in 4.8` | `spec-4-8:107`: "The requesting user, as Tenants maintainer, confirmed `index` and approved the vectors on 2026-10-20" (`evidence/story-4-8/approvals.md`). | **done** |
| Legacy `epic: 4`, action `Schedule 4.6 (bootstrap Decoration Package) right after Epic 1 and 4.1 (Parties inventory) early: upstream Tenants/Parties decoration (4.8-4.10) cannot start without them and gates v1` | 4.1 came first (`3dd4976`, 2026-10-16). 4.6 finished before 4.8 started (`ef2d9e5` before `a51900b`). The goal, unblocking decoration, was met. | **done** |
| Legacy `epic: 4`, action `4.1-4.4, 4.8-4.10, 4.12 (Parties.Aspire), 4.14 (Builds seam) and 4.15 (AI.Tools rule) complete in other repositories or need external maintainer approval; track their upstream PRs here as evidence` | Upstream commits, runs and packages are recorded per story: Parties PRs #55–#57, Parties.Aspire 2.0.0 on nuget.org, AI.Tools `70dbf73` in gitlink `1745b66`. Tenants and AI.Tools changes went straight to `main` without PRs, and every "external maintainer approval" is self-approval (F11). | **in-progress** until F11 is decided, or **done** if the owner accepts the single-maintainer model |
| Legacy `epic: 3`, action `In Story 3.1, implement AD-12's destructiveHint=true on send_command; follow normative addendum §G for operation-level hollow_description lint.` | `tests/Hexalith.McpCli.Mcp.Tests/McpToolRegistrationTests.cs:51`; `src/…/DescriptionLinter.cs:36`. | **done** |
| `epic-1-retro-item-1-query-payload-vectors` | Unchanged since the Epic 3 retrospective verified it (`schema.json:145`; `test_validate.py:92-148`). | **done** |
| `epic-1-retro-item-2-gateway-request-expectations` | Closed request shapes; `projectionType` is required (`tools/conformance-vectors/v1/schema.json:142,148`). | **done** |
| `epic-1-retro-item-3-typed-json-parity` | Recursive typed comparison is retained (`run_loopback.py`, `test_loopback.py`). Production loopback parity runs on CI (`spec-4-11:416,428`). | **done** |
| `epic-1-retro-item-4-dependency-guidance` | `AGENTS.md:82` names the executable allowlist, and the JsonSchema.Net policy matches the catalog. However, `AGENTS.md:78` now names stale ModelContextProtocol 2.2.0 and System.CommandLine 2.0.12, and `:82` describes a published-helper-only topology (F3, F8). | **in-progress** |
| `epic-1-retro-item-5-string-identifier-contract` | `src/Hexalith.McpCli.Abstractions/IdentifierKind.cs:11` still says "non-empty strings". No reconciliation was found. | leave **open** |
| `epic-2-retro-item-1-protect-profile-output` | `src/Hexalith.McpCli/Cli/CliOutput.cs` has no profile-store alias guard. No remediation was found. | leave **open** |
| `epic-2-retro-item-2-anchor-profile-names` | `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:397` is still `^[a-zA-Z0-9_-]{1,64}$`, ending in `$` rather than `\z`. Ledger DW-1 (`deferred-work.md:423-429`) is still open. | leave **open** |
| `epic-2-retro-item-3-platform-verification` | Paired staging runs the named Windows ACL and process tests and the complete Core and CLI suites under a private `MCPCLI_HOME`, plus the macOS CLI suite (`release.yml:338-372`; `scripts/run-paired-platform-tests.py:15-21,45`). Staging runs 40885068007 and 42080077255 passed all three OS lanes, and acceptance refuses required skips (`README.md:107`). | **done** |
| `epic-2-retro-item-4-reconcile-query-spike` | `../../archive-v6/epics.md:664-667` is unchanged; no planning artifact changed in the range. | leave **open** |
| `epic-3-retro-item-1-complete-output-contract` | `src/Hexalith.McpCli.Mcp/` is unchanged across `2d8d4d2..6173885`. | leave **open** (see F10) |
| `epic-3-retro-item-2-validate-call-envelopes` | Same: no change to `McpCliMcpServiceCollectionExtensions.cs`. | leave **open** |
| `epic-3-retro-item-3-close-deferral-handoffs` | No change to `McpToolHandlers.cs` parameter guidance. The Epic 3 ledger rows were not reconciled. | leave **open** |

## Action items

These are **proposed** work for the normal development loop. This retrospective applied no code, spec, ledger or planning change. Items 3 and 8 are spec or product reconciliations, which a human applies.

1. **McpCli maintainer — `epic-4-retro-item-1-restore-green-main` (F1, blocking).** Align the Builds pins in `ci.yml` and `commitlint.yml` with the recorded gitlink, then diagnose and fix the all-21-vector live-lane failure on `main`. Make gitlink-moving syncs run the pin-equality test and Manifest.Tests before they commit, and extend the `AGENTS.md` Builds-gitlink pitfall to cover workflow pins.
2. **McpCli maintainer — `epic-4-retro-item-2-close-bootstrap-line` (F2).** Refuse bootstrap publication once `Hexalith.McpCli` has any published version, independently of the marker tag. Skip that check only for an explicit `--tagged-recovery`, and restrict the `bootstrap` dispatch to tagged historical recovery. Record the owner's decision on the 1.1.0 and 2.0.0 deviations from AD-17.
3. **Product/architecture owner — `epic-4-retro-item-3-reconcile-platform-scopes` (F3, spec reconciliation).** Through a sprint change proposal, adopt platform scopes, tenant canonicalization, the reserved `system` tenant and `MCPCLI_HOME` into the PRD, the architecture and `../../archive-v6/epics.md:1288`. Update the tenant rule and the stack versions in `AGENTS.md`, `CLAUDE.md` and `.github/copilot-instructions.md` together.
4. **McpCli maintainer — `epic-4-retro-item-4-finish-story-4-5` (F4).** Apply the seven open Story 4.5 second-pass review patches, each with exact-diagnostic tests, then reconcile the spec status with sprint status. **Done — 2026-11-06:** all seven patches closed after implementation, independent review and final local verification; [retained evidence](../../../implementation-artifacts/evidence/epic-4-retro-item-4-f4/README.md).
5. **McpCli maintainer — `epic-4-retro-item-5-harden-ci-redaction` (F6).** Redact opaque bearer values and unterminated PEM blocks in `tools/live-topology/ci.py`, with a malformed-XML fallback. Consolidate the Python redaction helpers, and test direct, escaped and truncated cases in this public repository. **Done — 2026-11-09:** shared CI/release redaction and the separate Story 5.4 evidence secret scanner are covered by direct, escaped, retained-child and cancellation regressions; [verification and scanner-generated receipt](../../../implementation-artifacts/evidence/epic-4-retro-item-5/verification.md). The existing three redactor rows and Story 5.4 prerequisite row were resolved in place. Story 5.4's live CI acceptance, final evidence and owner verdict remain pending.
6. **McpCli maintainer — `epic-4-retro-item-6-bind-release-acceptance` (F5, F15).** Test each `smoke()` refusal, or derive the receipt checks from the checks that executed. Bind the human-validation bypass to a committed version and SHA authorization, or remove it. Move the timing exception out of `_bmad-output/`.
7. **McpCli maintainer — `epic-4-retro-item-7-reconcile-epic-4-ledger` (F12).** Reconcile the Epic 4 deferred-work rows against delivered evidence, without duplicating entries. Close or reassign the open handoffs: the 4.1 `delete_party` outcome, Parties D4, and the three 4.7 gate deferrals. Settle the status of `spec-add-six-domain-modules.md`.
8. **Product owner — `epic-4-retro-item-8-gate-on-previous-verdict` (F10, process).** Decide whether Epic 3's §G output-schema gap is accepted for the shipped v1. Do not start Epic 5 stories while the previous retrospective's verdict is `rejected` with no recorded human decision.
9. **EventStore maintainer, then McpCli maintainer — `epic-4-retro-item-9-ascii-tenant-input` (F7).** Refuse non-ASCII tenant input before lowercasing in `TenantCanonicalizer`, then mirror the refusal and add tests in `OperationExecutor`.

**Deferred and tracked here, with no new action item:**
- F8: generic runners. Move module identities into `native-runtime.json`, and route Tenants through the published helper (already deferred at `spec-4-18:146` and `deferred-work.md:666`).
- F9: shared release-tooling helpers.
- F13: evidence retention policy and a general scanning hook remain deferred; the packet scanner prerequisite is completed with item 5 and the existing Story 5.4 planning ledger row.
- F14: the smaller review findings.

**Accepted deviations, recorded so later retrospectives stop re-flagging them:**
- 2.0.1 was accepted through the user-authorized automated path (`spec-4-18:29`).
- Story 4.17's assisted 685-second timing, which the user accepted.
- The `FixedTenant = "system"` compatibility exemption.
- The CLI-only live lane. Story 4.13 forbids duplicate live Commands for parity, and parity is proven by loopback.

## Acceptance verdict

**Verdict: `rejected`.** The machine verdict was confirmed by the owner's human decision in this interactive run (2026-11-06). The criteria are declared (`../../archive-v6/epics.md:1058-1592`).

All 18 stories are `done`, and most declared criteria are demonstrably met:
- the dependency gate passes (Manifest.Tests 338);
- inventory coverage and complete CLI/MCP vector replay pass for Parties 1.5.1 and Tenants 7.0.4 (`check_enrolled.py`: "full-v1 acceptance: True");
- the release SHA `aa2845e` passed every CI job, including all 21 live vectors and the smoke;
- three-OS staging passed;
- the no-new-server rule is merged and synchronized;
- the published 2.0.1 tool behaves as documented offline and over MCP stdio.

The machine verdict is `rejected` anyway, for three reasons:
1. **F1:** the epic ends with its own blocking gate red on `main` (run 42191198755: pin equality and 21 of 21 vectors). The capability this epic exists to deliver, maintainers *verifying* v1 coverage, does not currently work on the recorded end state.
2. **F2:** AD-17's one-time bootstrap and shared-version rule was broken twice. One of the two, 1.1.0, has no recorded human decision. Rule 2 forbids silently accepting a failed criterion.
3. **F3:** a breaking, unplanned behavior change shipped in v1, and it contradicts `../../archive-v6/epics.md:1288` and AD-9 with no reconciliation.

F4–F6 and F15 are fix-now items, but none of them alone would force rejection.

The shortest path to `accepted-with-open-items`:
- green `main` (item 1);
- a recorded owner decision on 1.1.0 and 2.0.0 (item 2's decision part);
- an approved reconciliation proposal for platform scopes (item 3).

## Open questions

- **Approval model (F11):** answered. Single-maintainer approval is the intended model, and it is now an accepted deviation.
- **Epic 3 §G gap in v1:** is the incomplete advertised output schema accepted for 2.0.1, or must it be remediated before Epic 5?
- **Root cause of the 21-vector live failure at `6173885`** was not diagnosed here. It could be the gitlink cohort `d0b0fd1` selected, or something else. Item 1 owns it.
- **Not checked:** upstream repository internals beyond the cited lines; live behavior outside hosted CI; Windows tenant casing under NLS; the 75 session transcripts, which were inventoried but not read.

## F2 resolution follow-up — 2026-11-06

The requesting owner reviewed the per-version evidence and recommendations and instructed “apply recommended.” **Abstractions 1.1.0** and, separately, **Abstractions 2.0.0** are accepted as fixed historical AD-17 process deviations. Neither publication is reclassified as compliant; neither approval grants a future bootstrap exception or changes this retrospective's rejected verdict. The platform-scope decision remains separate from publication authority. [The historical record](../../../../docs/release/bootstrap-history.md) binds the three original tags to full source SHAs, public nuspec commits, publication runs and observed archive hashes.

Item 2's implementation replaces the ambient recovery bypass with an independent public-tool NuGet closure guard, while retaining the existing marker guard after proven tool absence. Ordinary bootstrap dispatch is refused before production approval. Historical recovery is verification-only for the fixed 1.0.0, 1.1.0 and 2.0.0 identities, requires an already-public package, exact local/remote tags, ancestry, clean-source receipts and consumer-content proof, and obtains no publication key or release-write permissions. Current workflow source first passes full paired gates and FR-22 prerequisites; historical source retains independent Bootstrap package/Commitlint push gates.

Item 2 is **done** after its guards and separate owner decisions completed and source `078fd22bbbe591d6b912fa6e33967b174b61379a` passed [CI 42230625514 attempt 2](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/42230625514/attempts/2), [Commitlint 42230625465](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/42230625465) and [Bootstrap package 42230624140](https://github.com/Hexalith/Hexalith.McpCli/actions/runs/42230624140). The live receipt accepts all 21 vectors and smoke. Attempt 1's upstream bootstrap rejection remains tracked once in `../../deferred-work.md`; the complete unchanged live job passed on the fresh runner, with no deadline or gate relaxation. [Exact-source qualification](../../../implementation-artifacts/evidence/epic-4-retro-item-2-bootstrap/hosted-qualified-078fd22.json) and [the implementation spec](../../../implementation-artifacts/spec-epic-4-retro-item-2-close-bootstrap-line.md) retain the evidence. No package publication, Release dispatch or tag mutation is part of this resolution. The retrospective verdict remains **rejected**.

## F4 resolution follow-up — 2026-11-06

Item 4 is **done**. The existing Story 4.5 spec now marks all seven second-pass
review patches complete and agrees with sprint status (`done`). The tests isolate
an unavailable internal Catalog from public failures, directory read denial,
unknown exclusion dispositions and the target-name start anchor, and assert the
complete comment/trailing-comma diagnostic collections. Six temporary guard
mutations each caused exactly the intended failing case; the gate was restored
byte for byte. The README explains warnings-only coverage acceptance, strict
production discovery, and every emitted diagnostic prefix.

Fresh solution restore and Release build passed with zero warnings/errors. All
100 inventory cases passed from `/tmp`; full Core passed 752 tests with four
expected skips. Abstractions, Analyzers, MCP, CLI and Manifest also passed (two
additional Windows-only CLI skips), as did documentation audit, actionlint,
workflow input/pin tests, instruction sync and exact-message commitlint.
[The closure record](tickets/story-gate-module-coverage-against-the-approved-inventory-plan.md)
and [retained command/mutation/review evidence](../../../implementation-artifacts/evidence/epic-4-retro-item-4-f4/README.md)
record the checks and unchanged guard hash. The named item 1–3 commits and the
independent remote maintenance commit are preserved. This resolution does not
change other actions, Epic 5, dependencies, production behavior or this
retrospective's **rejected** verdict.

## F10 resolution follow-up — 2026-11-08

The product owner decided item 8 through the [2026-11-08 sprint change proposal](../../sprint-change-proposal-2026-11-08/sprint-change-proposal-2026-11-08.md).

1. **Epic 3 §G gap: accepted for 2.0.1 only.** The output schemas that the published 2.0.1 package advertises omit the twelve §G semantic constraints recorded in Epic 3 F1 (`epic-3-retro-2026-10-16.md:29-45`). This is accepted as a fixed historical deviation of that package, because its runtime documents conform and only the advertised schemas are looser. §G remains authoritative, and no narrower contract is approved. `epic-3-retro-item-1-complete-output-contract` stays **open** and is now a precondition for every later release: no McpCli version after 2.0.1 is published until that item is **done**.
2. **Epic 5 gate: opened.** Stories 5.2–5.11 may become `ready-for-dev` while this retrospective's verdict remains **rejected**. The basis is that the verdict's three causes, F1–F3, are resolved by items 1–3. Those are the items "Acceptance verdict" names as the path to `accepted-with-open-items`. For MR10, this decision also covers the rejected Epic 1, 2 and 3 verdicts; their open action items carry forward unchanged. Open items 5, 6 and 9 still bind Epic 5 evidence, release and tenant-isolation claims (MR10, MR11, Story 5.4).

This decision does not change the **rejected** verdict of this retrospective or of Epics 1–3. It grants no exception to any other gate and no execution, enrollment or retirement authority. Item 8 is **done**.
