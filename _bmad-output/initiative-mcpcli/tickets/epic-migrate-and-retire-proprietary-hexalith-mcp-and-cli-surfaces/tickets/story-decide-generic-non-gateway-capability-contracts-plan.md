---
title: '5.2 Decide generic non-gateway capability contracts'
type: chore
created: '2026-11-12'
status: done
route: 'dispatch'
review_loop_iteration: 1
baseline_commit: 'f4bb819925d4fac5fa5afd262341692296a52042'
context:
  - '{project-root}/_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md'
ticket: 2
baseline_revision: f4bb819925d4fac5fa5afd262341692296a52042
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** About 525 approved inventory rows across eight inventories (EventStore Admin 1.0.1, technical-tools 1.0.2, and the Folders, Projects, FrontComposer, ChatBot, Memories and Parties inventories) carry capabilities that v1 cannot migrate as decorated Gateway Commands/Queries. No decision assigns them a generic path, a withdrawal or a named retention. Stories 5.7–5.10 and Epic 6 cannot re-disposition any row until one exists.

**Approach:** Adopt McpCli **AD-23**. It partitions every inventory row into exactly one capability class and gives each class exactly one outcome: decorated Gateway contract, named generic authenticated transport, exempt local tooling, confidential UI only, withdrawal, or continued deferral with a named gap. Use only outcomes inside v1, so that no Platform AD or PRD change is needed. Bind it with a machine-checkable class map, a stdlib verifier and exact-byte owner approval. Publish the exempt-tooling amendment upstream in Hexalith.AI.Tools.

## Boundaries & Constraints

**Always:**
- Keep the existing limits:
  - Platform AD-11/AD-14: McpCli is one public `agent` surface; UI-only and confirmation-required operations are denied, and `confirm: true` proves nothing.
  - PRD §8.2/§8.3: no MCP resources, prompts, event-stream reads, retries or plug-ins, and McpCli never calls a Module REST or Dapr API.
  - AD-20: paging stays Envelope-only.
  - MR4: task and actor context travel only as Payload properties, through `actorProperty`, or in allowed extensions.
- One class per row. An operation row takes the class of its primary capability, and a variant row takes the class of the variant it records. Any UI-only, confirmation-required or destructive row takes its restricted class, whose outcome is confidential UI, exempt (owner-held) local tooling, or withdrawal.
- Inline content up to 262144 bytes is an ordinary decorated Command Payload and needs no new class.
- Each admitted class states its versioned declaration, discovery, execution, error documents, authorization class, audit and conformance evidence, with no module-specific runtime branch.
- Each deferral names its gap and the owning role.
- Each restricted class and each Folders class names the positive and negative evidence a later parity proof collects.
- Record how each outcome maps to the `replace`/`withdraw`/`defer` dispositions that Stories 5.7–5.10 apply. `replace` still requires the decorated type to exist at the pin, and each Admin `replace` lists the G4 fixes as preconditions.
- Bind the decision, the class map and every input inventory by SHA-256. AD-23 is `ADOPTED` only after the owner approves the exact bytes. The approval names the roles it covers under the single-maintainer model.

**Never:**
- Change production `src/`, `tests/`, dependencies, CI, `references/`, the census baseline or any inventory file.
- Re-disposition a row on a draft decision.
- Admit a capability beyond v1 decorated Commands/Queries.
- Claim parity from name matching.
- Grant execution, enrollment or retirement authority.
- Push upstream without the owner's explicit approval.

## Owner Decisions (2026-11-12)

1. **Remote EventStore Admin rows** (the four Story 5.1 classes: infrastructure administration, operator diagnostics, stream/state reads, tenant reads; 46 rows): **confidential UI only**. This follows Platform AD-11's interim rule. The Admin heads retire only with UI coverage evidence.
2. **Lifecycle/status observation:** **withdraw**. Agents observe effects through the Gateway's accepted status and the module's decorated Queries. The synthetic `timed_out`/`needs_review` states are an accepted loss.
3. **Documentation resources:** **withdraw**. Documentation ships with the packages, README and AI.Tools.
4. **Streams, staged files, imports/exports and event streams** (including Folders V04/V05): **continued deferral**. The gap is a generic out-of-band staging/stream transport that needs a Platform AD and a PRD change. The owning role is the McpCli product/architecture owner. The Folders rows this class governs stay `defer` and keep EXT-MCPCLI-FOLDERS-RETIREMENT-GATE closed until the class is decided or Folders withdraws them.
5. **FrontComposer compiler CLI (FC01/FC02, PS03):** **exempt local tooling**. The AI.Tools rule and plan 1.2.0 amendment is committed upstream in this story and pushed only after explicit owner approval. Until it merges, the surface stays frozen in the census.
6. **Memories `MigrateEmbeddingVectors` (PS14):** **exempt local tooling**, owner-held, named in the same amendment. It is never placed on the agent surface. Story 5.10 still inventories its modes.
7. **Module erasure and key rotation:** **confidential UI only**.
8. **Spec size:** the owner kept the full spec (about 3,800 tokens).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Complete map | Map covers every row ID of the eight hash-bound inventories exactly once | Verifier exits 0 and prints per-inventory counts | N/A |
| Missing or duplicate row | A row ID absent from the map, or present twice | Nonzero exit naming the inventory and the ID | Damaged-input test |
| Unknown row or stale hash | A mapped ID not in the inventory, or an inventory hash mismatch | Nonzero exit naming it | Damaged-input test |
| Bad outcome | A class with zero, two, or an unlisted outcome | Nonzero exit | Damaged-input test |
| Restricted leak | A destructive, confirmation-required or UI-only row mapped to an admitted class | Nonzero exit naming the row | Damaged-input test |
| Deferral without gap | A deferred class with no gap or no owner role | Nonzero exit | Damaged-input test |

</frozen-after-approval>

## Code Map

- **Inputs (read, never edit):**
  - `_bmad-output/implementation-artifacts/eventstore-admin-migration-inventory-v1.md` (1.0.1, `7e1beb2f…`)
  - `technical-tools-migration-inventory-v1.md` (1.0.2, `8cca31f2…`)
  - `folders-` (1.0.0), `projects-`, `frontcomposer-`, `chatbot-` and `memories-` (1.0.0; the last four are session-scope approval only), and `parties-migration-inventory-v1.md` (1.2.0, owner-approved on 2026-11-09; `evidence/story-5-3/approval/amendment-1.2.0.json` binds its exact hash).
  - The row tables are the Markdown tables whose first cell is an ID such as `AC01`, `G3` or `V05`. ChatBot and Memories head their gap tables `Gate` and `Gap`, and Parties heads its C table `ID / legacy rows`. Folders C/Q candidate rows are not legacy operations.
- **`evidence/story-5-1/verification.md:1341-1352`:** the approved Admin class partition (eight classes). Reuse it verbatim as the Admin classes; the 5.1 gate checks it at `:1066-1076`. Also `:1353-1450`: the technical classes and the behavior inputs (FV01 limits, FH02 admission, AV04 disclosure).
- **`_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md`:**
  - Entry format `### AD-N — Title [ADOPTED date]` with Binds/Prevents/Rule/Provenance/Evidence (AD-22 at `:191-199`).
  - Frontmatter `updated:`/`sources` at `:11-14`.
  - Design Paradigm at `:34`.
- **Platform rules:** `references/Hexalith.Platform/_bmad-output/planning-artifacts/architecture/architecture-platform-2026-09-27/ARCHITECTURE-SPINE.md:185` (AD-11, new surfaces) and `:206-216` (AD-14). The pin is `38402bc7`.
- **AI.Tools:**
  - The local clone `/home/administrator/projects/hexalith/aitools` is clean on `main` at `8a3885d`, the same commit as the gitlink.
  - Exemption sentence: `hexalith-llm-instructions.md:78-80`.
  - Plan: `hexalith-mcpcli-migration-instructions.md:2-4` (`plan_version 1.1.0`) and `:16-18`; versioning rule at `:47-48`.
  - Upstream work follows Story 5.5's practice: a scratchpad worktree from `origin/main`, a commitlint-validated `docs` commit on a branch, and a push only on approval.
- **Folders positions** (`references/Hexalith.Folders` at `6a8cf4f9`, `_bmad-output/initiative-mcpcli/sprint-change-proposal-2026-11-10/sprint-change-proposal-2026-11-10.md`):
  - `:177` and `:213`: staging per 5.2, otherwise `defer`.
  - `:196`: G6 authorized module-side.
  - `:294-296`: a single freshness value per Query.
- **Do not touch:**
  - `tools/proprietary-surfaces/v1/baseline.json`, which binds technical 1.0.2.
  - `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs:156`, which parses the Admin AC/AM names.
  - Story 5.1's `approval.json` and verification text.

## Tasks & Acceptance

**Execution:**
- [x] `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md` -- write the decision. It covers:
  - the class table and its outcomes;
  - the one-class precedence rule;
  - each admitted class's declaration, discovery, execution, errors, authorization, audit and conformance;
  - a Folders section giving, for V04/V05, R01/R02, G6 and V01/V02, the governed rows plus their positive and negative evidence;
  - the treatment and negative evidence for restricted operations;
  - each deferral's gap and owner role;
  - the outcome-to-disposition rule, including the G4 preconditions;
  - an explicit "no Platform AD or PRD change required" statement.

  Its status stays `proposed` until approved -- this is the single decision Stories 5.7–5.10 consume.
- [x] `.../AD-23-capability-class-map.json` -- for each class: `id`, `outcome` and `gap`/`ownerRole`; for each inventory: path, version, SHA-256 and `rows` mapped to class IDs; plus explicit `records` for non-operation rows (AU, AX, FK, PE, PN, candidates C/Q, G rows, and PS rows governed by companion inventories) -- this keeps the map complete and mechanically checkable.
- [x] `_bmad-output/implementation-artifacts/evidence/story-5-2/verify_class_map.py` and `test_verify_class_map.py` -- a stdlib verifier that has no module names or counts in code, plus one damaged-input test for each matrix row -- the verifier proves the "exactly one class" and restricted-row rules, and each test proves its guard.
- [x] `.../ARCHITECTURE-SPINE.md` -- add the AD-23 entry with Binds FR-21/FR-22, MR1–MR3 and MR9, and update `updated`/`sources` -- this adopts the decision as a McpCli AD.
- [x] Upstream AI.Tools worktree -- amend the exemption sentence and the plan to 1.2.0 for each exempted surface, then validate with commitlint -- AC6 requires the amendment; it is pushed only after the owner approves.
- [x] `evidence/story-5-2/verification.md` and `approval.json` -- record the verifier output, the hashes, the owner's words, the roles covered and the limits -- adoption evidence.
- [x] `../../../archive-v6/sprint-status.yaml` and this spec -- update the workflow state.

**Acceptance Criteria:**
- Given the approved AD-23, when it is read, then every class has exactly one listed outcome, and every row of the eight bound inventories maps to exactly one class or to an explicit non-operation record.
- Given the restricted rows (AC13, AC20, AC21, AC25, AC28, AM01, AM03, AM06, AM12–AM15, FC02 and the PS14 live/rollback/abort modes), when their treatment is checked, then each is assigned to confidential UI, exempt local tooling or withdrawal, and its negative evidence is named.
- Given the whole change, when it is diffed against the baseline, then `src/`, `tests/`, `tools/`, `references/`, CI and all inventory bytes are unchanged.
- Given an exempt-tooling outcome, when 5.2 completes, then the AI.Tools amendment is committed upstream, or recorded as pending with the surface still frozen in the census.

### Review Findings

This is code review pass 1 (bmad-code-review, 2026-11-15). It runs after the two in-spec bmad-build review passes and the completion note in the Review Triage Log.

**Scope:** the deliverables, 2,342 diff lines in 14 files:
- the AD-23 decision and the spine hunk;
- `verify_class_map.py` and `test_verify_class_map.py`;
- `verification.md`, `approval.json`, `upstream-delivery.json`, `main-integration.json`, `upstream-candidate.json` and `preservation-checks.json`;
- this story's ledger hunk;
- the AI.Tools amendment `8a3885d..10b709b`, prefixed `Hexalith.AI.Tools/`.

The baseline is `80a7857^..48076b1`; nothing in this scope changed after `48076b1`. The class map JSON was left out of the diff, but reviewers read it in the repository, and the verifier checks it. Stream captures, secret-scan receipts and commitlint receipts were left out.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 52 findings: 16 survive in 6 entries, and 36 were rejected. No finding needed a decision or a deferral.

**Re-run checks at HEAD `23072f0`:**
- The standalone verifier exits 0, reports `adopted`, and its stdout is byte-identical to `verifier.stdout.txt`.
- All 45 process tests pass.
- None of the 11 bound or successor inventories has a dropped ID row or a cell/header count mismatch.

- [x] [Review][Patch] 25 of the 57 verifier guards can be removed without failing any test — AD-23 `:274` claims "Its damaged-input tests exercise each guard". A single-removal sweep in a scratch copy disproved it: replacing each `require(...)` with `pass` left all 45 tests passing for 25 guards (V1–V3, B2, B3, V-O2).
  - **Outcome and transport (`:138`, `:140`).** `reject()` (`test_verify_class_map.py:57`) matches only a substring. `test_zero_two_and_unlisted_outcomes_are_rejected` (`:164-172`) asserts only `read:`, which the later "class outcome/deferral disagrees" message also contains. No test damages the policy side, so a decision admitting `generic-authenticated-transport` would verify with the guard deleted.
  - **Restricted records (`:255-256`, `:266-267`).** No case has the policy and the map agree on a restricted row placed in `eligibleRecords`, with or without a `classId`.
  - **Binding guards.** Untested: the source-version conjunct of `:214`, the single policy block at `:182`, `mapPath` at `:188`, and the receipt decision value at `:279`. Without the last, a receipt that records `"decision": "rejected"` verifies as PASS with status proposed.
  - **Other survivors.** Removing these changes only the diagnostic: `:74`, `:79`, `:90`, `:94`, `:104`, `:122`, `:162`, `:176`, `:184`, `:190`, `:196`, `:207`, `:218`, `:220`, `:224`, `:226`, `:232`, `:264`, `:273`.
  - **Fix:** assert the exact full `FAIL: …` stderr line, empty stdout and exit 1 for every case, and add the missing policy-side cases. Keep a guard-removal runner and its results in a new `evidence/story-5-2/review-pass-1/` packet. Rerun it until no guard survives.
  - **Constraint:** success stdout must stay byte-identical, because Stories 5.7 and 5.8 consume this verifier.
  - [_bmad-output/implementation-artifacts/evidence/story-5-2/test_verify_class_map.py:57]
- [x] [Review][Patch] `verification.md` overstates the partition by 100 rows — `:52` says "All **625** source table identities… **472 classified rows** and **153 explicit records**". It then states that the spec's estimate "does not replace the actual source identity set".
  - The table at `:58-67` and `verifier.stdout.txt` sum to 372 + 153 = **525**, which is the spec's own figure.
  - This file is the `presentedPacket` of the adoption request in `approval.json`. Add a dated correction note that leaves the approval-time sentence identifiable, rather than rewriting it silently.
  - (E13, B1, A1) [_bmad-output/implementation-artifacts/evidence/story-5-2/verification.md:52]
- [x] [Review][Patch] `verification.md` still says the AI.Tools amendment is local, unmerged and frozen — `:150-158` says the amendment "remains the existing local commit" and "did not recommit or push", and `:297-299` says "Merge remains pending and exempt surfaces remain frozen".
  - The later Main integration section (`:310`) supersedes both, but neither passage is marked historical. The opening summary (`:3-6`) also never states the final push and merge state.
  - Label both passages as point-in-time and state the final state in the summary, in the same correction note.
  - (E15, B4) [_bmad-output/implementation-artifacts/evidence/story-5-2/verification.md:150]
- [x] [Review][Patch] A non-object JSON item escapes the `FAIL:` channel — `main()` catches only `InvalidMap, KeyError, TypeError, ValueError, OSError`.
  - A non-object array item (for example `classes[0] = "A1"` in the real packet) raises `AttributeError` from `item.get`. That prints a raw traceback, which contradicts `verification.md:118-119` ("Each failure must exit 1, produce empty stdout, and begin stderr with `FAIL: `").
  - This re-raises iteration-1 E4 and pass-2 B7/E1, which were rejected as needing schema machinery. The direct fix is to add `AttributeError` to the tuple and one process test.
  - (E6, E14, V-O1) [_bmad-output/implementation-artifacts/evidence/story-5-2/verify_class_map.py:303]
- [x] [Review][Patch] The real-packet test does not pin the adopted status or the counts — `test_actual_packet_complete` checks only that the number of "classified rows +" lines equals the number of inventories.
  - A receipt that reverts to pending, or a per-inventory count drift, passes the suite.
  - Assert the exact stdout lines recorded in `verifier.stdout.txt`, which still match at HEAD.
  - (B20) [_bmad-output/implementation-artifacts/evidence/story-5-2/test_verify_class_map.py:396]
- [x] [Review][Patch] The spine's Design Paradigm and FR trace table still predate AD-23 — `:34` still requires "approve a generic catalog/transport extension" before retiring infrastructure-administration, MCP-resource or migration-diagnostic surfaces. AD-23 admits no extension; it routes those surfaces to confidential UI, withdrawal or named deferral.
  - The trace rows at `:333-334` list only AD-21 and AD-17 for FR-21/FR-22, although AD-23 binds both.
  - The spine is not in the receipt's hash binding, so a direct edit is allowed.
  - (A6) [_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:34]

**Rejected (36):**
- E1/E2/E3/B12 low: the parser's fail-open paths (a non-ID first cell resets headers, indented rows, cell/header count mismatches, unlisted table headers) occur in none of the 11 bound or successor inventories. Story 5.7's `check_rows` requires old and new identity sets to match, so a dropped successor row fails there. The fix would add parser guards.
- E4/B11/A8 low: the only strict restricted wording in an unscanned column on a classless row is AU04, an unregistered helper, in "Effect if it were registered". `rowClasses` binds every operation's class. Widening the scan would fail the approved packet, so it needs a new exact-byte candidate.
- E5 low: no scanned column of any bound inventory uses the missed synonyms. The only near-hit is AM16's negation, "erases no data", and AM16 is already withdrawn. Adding terms risks false positives.
- E7 low: carried from pass-2 2-E2. The inputs are read-only, hash-bound snapshots with no concurrent writer.
- E8 low: every caller passes `--root` and `--map` together or neither. The fix adds a branch for an unused invocation.
- E9/B13 false: `/tmp/mcpcli-story-5-2-iteration-1/` exists on this host, and its location is the spec's own KEEP instruction. The archived candidate holds no approval authority.
- E10 false: AD-23 `:145` states 262145–1048576 first, so "above inclusive 1048576" can only mean more than 1048576. That matches Folders V05 (`folders-migration-inventory-v1.md:297`).
- E11 false: the PS14 row and the pinned source both list four modes. The current `--resume` is a flag on `--live` (`Program.cs:301`, `:384`), not a fifth mode.
- E12/B5 false: epic-5-context states that exemption never means automatic census reclassification. The census lists retained surfaces, and withdrawal from migration scope never counts them as retired. The AI.Tools gitlink at HEAD (`17a37d8`) contains `10b709b`.
- B6 false: the C10 split is tracked at `deferred-work.md:1046`, and FV04 belongs to Story 5.9 (`../../../archive-v6/epics.md:1734`). ChatBot V10's handle resolution is a normative precondition of the adopted decision, which Story 5.10 must apply before any `include`.
- B7 false: the spec's Design Notes already skip K11. The class set is closed and bound by the verifier, so no consumer can cite K11.
- B8 rejected: the spec fixes K10's owner as "McpCli product owner", so the fix would edit the spec.
- B9 low: the disposition table already maps K12 to `withdraw` from the migration target, and Story 5.8 has applied it. Rewording means approved bytes.
- B10 false: the spec binds the decision, map and inventories. The extra `local file mutation` term only makes the verifier stricter than the prose, so it cannot admit a restricted row.
- B14 low: the merge itself is fully recorded, with commands and a remote read-back. The unrecorded pre-merge observations gate nothing now and cannot be re-captured.
- B15/A7 false: "approve" is the user's own word, given after the summary named the AI.Tools push as the only remaining separate approval. "merge all changes to main" is the user's own request.
- B16 low: the receipt is outside the hash binding. Each post-adoption edit only added delivery state, and the verifier still checks the roles and artifacts. Restructuring the evidence goes beyond a direct correction.
- B17 low: the G4 preconditions are normative in AD-23 `:253-258`, and Story 5.7 applied them. Machine-linking them needs a new approved candidate.
- B18 low: the stale EventStore Admin index row predates this amendment, and Story 5.11 owns the next plan version (`../../../archive-v6/epics.md:1993`, `:2099`). The named rows identify both tools.
- B19 false: AD-23 `:233-235` keeps existing approval limits, and the verifier enforces the unchanged `approvalLimit` strings. AD-23 adoption is a separate artifact.
- B21 false: `git show --stat` for all three story commits lists only `_bmad-output/` paths, so no root file changed.
- B22/A9 false: `:134`, `:153` and `:180` point at the first row of each contiguous block, and the named rows follow immediately. `:1022` (the heading) and `:1024` (the body) point at the same entry.
- B23 false: "Prevents" names what the rule forbids. The same entry's Evidence bullet discloses the Parties conflict and disclaims current compliance.
- A2 low: FrontComposer V03 and FV03 primarily record API-key/claims caller authority, which is K10's named gap. Their erasure text records an absence. Story 5.7 has applied FV03, and changing the mapping needs a new candidate.
- A3 low: approved Folders 1.1.0 (`:67-70`) already binds V09's accepted losses, and V10 records an absence. Adding K15 evidence means approved bytes.
- A4 false: D4 governs imports and exports. The source labels L11, L12 and V12 as a "local file write", not destructive, unlike Admin AV03.
- A5 low: ChatBot V15/X04 and Memories X04 are absence rows. K09's gap requires the same Platform AD and PRD change that the v1 refusal does.

Code review pass 2 (bmad-code-review, 2026-11-15). It ran after `5f35a70` applied the pass-1 patches and the ten follow-up build-review findings.

**Scope:** the deliverables, 3,423 diff lines in 24 files: `80a7857^..HEAD` at `5f35a70`.
- It covers the pass-1 file set, plus the new `review-pass-1/` runner, its controls and README.
- It also covers the check, audit, preservation and scope JSON, `runner-correction/commands.json` and the story's `.gitattributes` hunk.
- Raw captures, sweep results and scan receipts were left out.
- The AD-23 decision, class map, receipt and AI.Tools amendment are unchanged since pass 1.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 49 findings: 15 survive in 7 entries (1 decision, 6 patch), and 34 were rejected. The decision resolved into one more patch, for 7 patches in total.

**Re-run checks at HEAD `5f35a70`:**
- The standalone verifier exits 0 with empty stderr. Its stdout is byte-identical to `verifier.stdout.txt`.
- All 64 verifier tests and all 8 runner controls pass.
- A fresh guard-removal sweep into a scratch folder kills 57 of 57 guards, with zero survivors and zero errors.
- `main` CI run 43704517177 for `28bcbbb` failed two jobs:
  - `topology-vector-discovery`: `test_catalog_and_workflow_pins_keep_their_approved_identities` finds that the Builds gitlink is no longer `99f7c86`.
  - `proprietary-surface-census`: it now also reports Builds `73e60af` source drift.
- The `23072f0` run had already failed the census job, and only that job. `5f35a70` is unpushed.

- [x] [Review][Decision] Story commit `28bcbbb` moved nine `references/` gitlinks and turned a new `main` CI job red, and the review-pass-1 evidence starts after that commit (high) — resolved by the user on 2026-11-15: option 1, "Keep pins, align apart".
  - The published pins stay on `main`.
  - Builds alignment is a separate, non-story `build(deps)` change under the CLAUDE.md procedure: CI and commitlint workflow pins, a fresh restore, Manifest.Tests, `tools/dependency-policy.json`, and census reconciliation. It is not part of this story, and it is not a ledger deferral.
  - The story-side evidence correction is the first patch below.
  - **What moved.** `28bcbbb` ("fix: story 5.2") records the pass-1 findings. It also moves nine gitlinks (`git diff --raw 28bcbbb^ 28bcbbb -- references/`): Builds `99f7c86`→`73e60af`, plus EventStore, Folders, FrontComposer, Memories, Parties, Platform, Projects and Tenants.
  - **Rules broken.** The spec's Never rule and AC3 forbid `references/` changes, and the receipt's limit says "no census edit or gitlink move" (`approval.json:93`).
  - **Builds procedure skipped.** The move skips the CLAUDE.md Builds-move procedure: `.github/workflows/ci.yml:18` and `commitlint.yml:19` still pin `99f7c86`, and `tools/dependency-policy.json` was not updated. CI run 43704517177 fails a pin test that passed at `63df6d2`.
  - **Evidence starts too late.** The packet's scope checks diff from `28bcbbb` (`review-pass-1/parent-verification/checks.json:58`), so they never see that commit. `review-pass-1/README.md:98-107` and `verification.md:39-44` call the remaining difference "previously published work" and say references are "unchanged in this run". This hides that the story's own commit moved them.
  - **Options:**
    1. Keep the published pins. Align Builds in a separate, non-story `build(deps)` change under the CLAUDE.md procedure, and correct the 5.2 evidence to name `28bcbbb`'s nine moves as non-story content.
    2. Restore the nine `23072f0` pins in a story commit, and record that revert as the AC3 evidence.
    3. Defer the alignment to the ledger, correct the evidence, and leave CI red.
  - (A1, A2) [.github/workflows/ci.yml:18]
- [x] [Review][Patch] The review-pass-1 evidence treats `28bcbbb`'s nine gitlink moves as "previously published work" (high; resolved from the decision above)
  - **Fix:** add a dated correction to `review-pass-1/README.md` and `verification.md`, leaving the retained receipts unchanged. It should state:
    - that the story-labeled commit `28bcbbb` also carried nine non-story gitlink moves, listed with their before and after revisions;
    - that AC3's "`references/` unchanged" therefore does not hold for that commit;
    - that the moves are kept on `main` by owner decision;
    - that the Builds alignment is a separate `build(deps)` change.
  - **Constraint:** keep the "unchanged in this run" claims scoped to `5f35a70`.
  - (A1, A2) [_bmad-output/implementation-artifacts/evidence/story-5-2/review-pass-1/README.md:98]
- [x] [Review][Patch] Four verifier sub-conditions can be broken without failing any test (medium) — the guard-removal sweep deletes whole `require(...)` statements only, as the README discloses, so it cannot detect these.
  - **Restricted outcomes.** Adding `"continued-deferral"` to `RESTRICTED_OUTCOMES` (`verify_class_map.py:22`) still passes all 64 tests. Every leak case moves a restricted row into a gateway class, never into a deferral class. Story 5.7's `build_candidate.py:126-127` turns a deferral into `defer`, which keeps the legacy surface.
  - **Record kind.** Dropping `"kind"` from `record_policy` (`:151`) still passes, because no test changes only a record's kind. `build_candidate.py:113` writes that kind into amendment governance text.
  - **Decision-side bindings.** Dropping `expected["sha256"] ==` (`:212`) or `expected["version"] ==` (`:214`) still passes. No test rebinds the map and receipt while the decision keeps its old values.
  - **Duplicate keys.** Parsing the policy block (`:183`) or the receipt (`:281`) with plain `json.loads` still passes. The only duplicate-member test damages the map.
  - **Fix:** add a damaged-input process case for each, asserting exit 1, empty stdout and the exact full `FAIL:` line. Success stdout must stay byte-identical.
  - (V1–V4) [_bmad-output/implementation-artifacts/evidence/story-5-2/verify_class_map.py:22]
- [x] [Review][Patch] The final preservation receipt records a frozen-block hash that no earlier receipt uses (low)
  - `parent-verification/preservation.json:16` records `02f0011d…`.
  - `preservation-checks.json:3` and the spec's tag-delimited block both give `8adb4def…` (5,884 bytes).
  - `02f0011d…` can be reproduced only from the bytes after the `<frozen-after-approval` token up to the closing tag, and the receipt doesn't say so. Read at face value, it says the frozen intent changed.
  - The block is in fact unchanged at `80a7857`, `28bcbbb` and `5f35a70`.
  - **Fix:** add a dated note in the packet README that states the extraction and the tag-inclusive hash, and leave the receipt itself untouched.
  - (B1, E17, V-O1, A4) [_bmad-output/implementation-artifacts/evidence/story-5-2/review-pass-1/parent-verification/preservation.json:16]
- [x] [Review][Patch] The reproduction steps depend on the recording workstation and write into the tracked tree (low) — the steps are at `review-pass-1/README.md:56-65`.
  - **Wrapper.** `run-with-temp` is `~/.local/bin/run-with-temp`, which is neither tracked nor described. Story 5.8 fixed the same wording (`spec-5-8-…md:562`).
  - **Output location.** `mktemp -d -p evidence` creates results under the tracked, non-ignored root `evidence/` folder, where an all-files commit could pick them up.
  - **Encoding.** The tests read the real map, decision and receipt with locale-default `read_text()` (`test_verify_class_map.py:553`, `:560`, `:638`), while the verifier uses UTF-8. With `-I`, `PYTHONUTF8` is ignored, so a non-UTF-8 Windows locale mis-decodes the map's non-ASCII line.
  - **Fix:**
    - Describe the portable step (a task-owned private `TMPDIR`, removed afterwards) or label the wrapper as local.
    - Create the output folder with `mktemp -d` outside the repository.
    - Pass `encoding="utf-8"` to those reads.
  - (B15, A5) [_bmad-output/implementation-artifacts/evidence/story-5-2/review-pass-1/README.md:64]
- [x] [Review][Patch] Two subtest loops restore fixture state only after a passing assertion (low)
  - `test_decision_map_and_approval_paths_must_match` (`test_verify_class_map.py:195-206`) and `test_approval_requires_nonblank_typed_owner_and_instruction` (`:492-500`) reset `self.policy[key]` and `self.receipt[field]` after `self.reject(...)`.
  - When one subtest fails, its damaged value leaks into the next subtest, which then reports a different guard's message. For example, a failed `mapPath` case makes the `approvalPath` case report "map path disagrees".
  - Pass 1 fixed the same pattern only in the restricted-record test.
  - **Fix:** restore in `finally`.
  - (E15) [_bmad-output/implementation-artifacts/evidence/story-5-2/test_verify_class_map.py:206]
- [x] [Review][Patch] The actual-packet test re-serializes the map and rebinds the receipt, so it never checks the approved bytes (low)
  - `test_actual_packet_complete` (`test_verify_class_map.py:565-570`) calls `self.save()`. That writes `json.dumps` of the parsed map and replaces the receipt's `artifacts` with fresh digests.
  - So a real map edit that breaks the receipt binding, or a duplicate member in the real map, still passes the 64-test suite and the sweep. Only the standalone run would catch it.
  - **Fix:** run the verifier on the verbatim copies, without calling `save()`.
  - (E16) [_bmad-output/implementation-artifacts/evidence/story-5-2/test_verify_class_map.py:566]
- [x] [Review][Patch] The spine re-dates the 2026-09-27 approved direction (low)
  - `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:36` changed "Approved ecosystem direction (2026-09-27)" to "(2026-11-12, AD-23)".
  - The paragraph's first three sentences (gateway-only first increment, obsolete proprietary surfaces, no module-specific implementation) still carry the 2026-09-27 approval, so their date is now wrong.
  - **Fix:** use "(2026-09-27; amended 2026-11-12 by AD-23)".
  - (A6) [_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:36]

**Rejected (34):**
- B2 low: `guard-audit.json` and `preservation.json` summarize the parent's audit. The runner reproduces the sweep (this review's fresh run killed 57 of 57). Recapturing the parent's unrecorded commands is more than a direct correction.
- B3/E13 low: the corrected runner and its results were committed together in `5f35a70`, and a rerun reproduces 57 of 57. Adding a runner digest would mean regenerating the retained receipt.
- B4/E10 false: every `require` in `verify_class_map.py` is a standalone statement. None shares a line with other code or follows non-ASCII text. The real sweep kills all 18 multi-line guards, and none of them errors.
- B5 low: the untested paths work, as code reading shows (`mkdir(exist_ok=False)` refuses an existing folder) and as the real `--jobs 4` sweep shows. Adding controls is more than a direct correction.
- E14 low (maybe-false): no timeout was observed. The controls ran in 2.8 s, against a 1 s budget for each trivial suite. If a timeout did occur, it would be a low flake in controls that are only run by hand.
- B6 low: missing keys still fail closed, through the `FAIL:` channel with exit 1. Field-path diagnostics need the schema machinery that pass 1 and earlier passes rejected.
- B7/E1/E2/E3 low: re-raised from pass 1 (E1/E2/E3/B12). The 8 bound inventories are hash-bound and unchanged.
- E4/E6 low: none of the 8 bound inventories has fenced or indented table rows, and each has exactly one `inventory_version` line (checked). The fix would add parser guards.
- B8/E5 low: re-raised from pass 1 (E5). No scanned column of the unchanged bound inventories uses these synonyms.
- B9 false: `requiredRestrictions` can only force a restricted outcome (`verify_class_map.py:257-259`), so a weak quote cannot admit a row.
- B10 rejected: pass-1 B8; the spec fixes K10's owner, so the fix would edit the spec. The ledger's "product/architecture/security owners" names the owners of a different item, the Parties reconciliation.
- B11 low: pass-1 B16. The cited `limits` and push-`scope` texts were accurate when written and do not contradict the merge record.
- B12 false: pass-1 B15/A7.
- B13 low: pass-1 B14. `upstream-delivery.json` is the dated push receipt and `main-integration.json` records the merge; `verification.md:8-12` cites both.
- B14 false: pass-1 E9/B13.
- B16 false: the corrected figures match the verifier output (71+28+103+46+26+39+39+20 = 372, and 372+153 = 525). A total line would change the pinned stdout that Stories 5.7 and 5.8 consume.
- B17 false: the requirement table sits in the section labeled "2026-11-12 historical checkpoint". All 31 test names it cites exist, and the packet README lists the added cases.
- B18 low: the spec's Never rule forbids CI changes in this story. The downstream 5.7 and 5.8 verifiers call `verify()` on the same hash-bound packet.
- B19 low: the spec does not bind the identity source, and checking it would add a guard to an unbound receipt.
- B20 low: pass-1 B18. The amendment is merged upstream, and Story 5.11 owns the next plan version.
- E7 low: the inputs are approved, hash-bound JSON with no deep nesting and no newline values. The fix would add handling.
- E8 low: nobody passes `nan` or `inf`, and the fix would add a guard.
- E9 low: the runner targets this verifier's 57 guards. A verifier with zero guards cannot occur without rewriting it.
- E11 low: worker copy, write or remove failures need a broken disk, and the fix would add exception handling.
- E12 false: the runner's inputs come from the receipt-bound map, whose paths are all repository-relative. The verifier rejects absolute and escaping paths (`verify_class_map.py:76-78`).
- E18 false: `release.yml` runs only by `workflow_dispatch` with operator acceptance, so a `fix:` subject cuts no automatic release. `fix: story N` is this repository's established subject form.
- A3 false: the spec's forbidden paths do not include `.gitattributes`. The entries cover only raw, hash-bound captures whose trailing whitespace is genuine process output, following the pattern already used for other evidence folders. `verification.md:157` sits in the historical 2026-11-12 section.

Code review pass 3 (bmad-code-review, 2026-11-15). It ran after `55f8a02` applied the pass-2 patches and the five build-review findings.

**Scope:** the deliverables, 4,511 diff lines in 29 files: `80a7857^..HEAD` at `55f8a02`.
- It covers the pass-2 file set, plus the new `review-pass-2/` README and its `checks`, `candidate-scope-and-whitespace`, `final-verification` and `subcondition-mutations` JSON.
- `parent-verification.json` (mostly embedded raw channels), the 1 MB `guard-sweep-complete.json`, raw captures and scan receipts were left out.
- The AD-23 decision, class map, receipt and AI.Tools amendment are unchanged since pass 1.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 48 findings: 13 survive in 6 entries (5 patch, 1 defer), and 35 were rejected. No finding needed a decision.

**Re-run checks at HEAD `55f8a02`:**
- The standalone verifier exits 0 with empty stderr. Its stdout is byte-identical to `verifier.stdout.txt`.
- All 70 verifier tests and all 8 runner controls pass.
- A fresh guard-removal sweep into a scratch folder kills 57 of 57 guards, with zero survivors and zero errors.
- All 12 candidate-file hashes in `review-pass-2/final-verification.json` match HEAD.
- `main` CI is still red at `32a3e65` (run 43710307324). That waits on the separate Builds `build(deps)` alignment the owner chose in pass 2. `55f8a02` is unpushed.

- [x] [Review][Patch] `.gitattributes` leaves the AD-23 hash-bound artifacts and most Story 5.2 evidence open to checkout line-ending conversion (medium)
  - `git check-attr text` reports `unspecified` for the decision, the class map, all eight bound v1 inventories, `approval.json`, `verifier.stdout.txt` and every `review-pass-2/` receipt. The repository has no `* text=auto`.
  - The pass-1 entries (`.gitattributes:97-99`) cover only the `review-pass-1/**` captures and JSON.
  - Git for Windows installs with `core.autocrlf=true`, which converts unspecified text files to CRLF on checkout. The verifier then fails with `decision hash mismatch`, the raw byte comparison in `test_actual_packet_complete` fails, and so does Story 5.7's gate, which requires `adopted` (`evidence/story-5-7/verify_amendments.py:128-129`).
  - Stories 5.4–5.8 already mark their evidence folders and successor inventories `-text` (`.gitattributes:35-54`).
  - **Fix:** add `-text` for `_bmad-output/implementation-artifacts/evidence/story-5-2/**`, the two AD-23 files and the eight bound v1 inventories. Keep the existing `review-pass-1` whitespace lines. No file bytes change.
  - (B5, E16, V-O1) [.gitattributes:97]
- [x] [Review][Patch] Four more verifier sub-conditions can be broken without failing any test (low) — each mutant below passed all 70 tests in a scratch copy of the 14 runner inputs. The whole-guard sweep cannot see them.
  - **Approval limit.** Dropping `nonblank(expected.get("approvalLimit")) and` (`verify_class_map.py:215`) lets a decision and map that both omit `approvalLimit` verify.
  - **Map-owned evidence.** Replacing `restrictions.setdefault(row_id, evidence)` with `pass` (`:235`) means map-owned `restrictionEvidence` no longer forces a restricted outcome. No test notices, because every synthetic and real map-evidence row is also decision-required.
  - **Failure channel.** Removing `KeyError`, or separately `TypeError`, from the `FAIL:` tuple (`:306`) makes a missing member or a wrong type print a traceback, against `verification.md:194-195`.
  - AD-23 `:274` claims "Its damaged-input tests exercise each guard". The approved bytes stay unchanged; the new tests close the gap.
  - **Fix:** add one damaged-input process case for each:
    - both sides without `approvalLimit`;
    - map-only `restrictionEvidence` for the admitted row `R1`;
    - a deleted `classes` member;
    - `rows: 5`.
    Each asserts exit 1, empty stdout and the exact full `FAIL:` line. Record the four mutants and a fresh sweep in a new `review-pass-3/` packet. Success stdout must stay byte-identical.
  - (B6, V1, V2, V-O2) [_bmad-output/implementation-artifacts/evidence/story-5-2/verify_class_map.py:235]
- [x] [Review][Patch] The spine's AD-23 Provenance still says the reference gitlinks "remain unchanged" (low)
  - `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:208` (spine updated 2026-11-15) says "Census baseline and reference gitlink bytes remain unchanged".
  - Story commit `28bcbbb` moved nine gitlinks, as the pass-2 dated corrections in `verification.md:39-75` and `review-pass-1/README.md` record. Pass 2 corrected only those two files. The spine is unbound, so it can be edited directly.
  - **Fix:** limit the sentence to the adoption and merge, which changed no census baseline or gitlink bytes. Name `28bcbbb`'s nine moves, kept on `main` by owner decision, and link the dated correction.
  - (B3, E17, A2) [_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:208]
- [x] [Review][Patch] The `review-pass-2/` packet has no secret-scan receipt (low)
  - MR11 (`../../../archive-v6/epics.md:216`) requires shared secret scanning for committed evidence. Every earlier packet keeps a receipt (`secret-scan*.json`, `review-pass-1/parent-verification/final-secret-scan.json`).
  - None of the seven `review-pass-2/` files has one, although they hold 116 raw channels and absolute paths.
  - The Acceptance layer ran `scripts/scan-evidence-secrets.py` over the packet into scratch and got 0 findings. Only the receipt is missing.
  - **Fix:** run the shared scanner over `review-pass-2/` and the new pass-3 packet, and keep the receipt in `review-pass-3/`.
  - (A5) [_bmad-output/implementation-artifacts/evidence/story-5-2/review-pass-2/README.md:1]
- [x] [Review][Patch] The runner docstring names the local `run-with-temp` wrapper without saying it is local (low)
  - `review-pass-1/run_guard_removal.py:4` says "Run under run-with-temp", and `--help` prints it. Pass 2 labeled the wrapper local only in the README.
  - **Fix:** say it is the recording workstation's untracked helper, point to the README's portable recipe, and record the new runner hash with the fresh pass-3 sweep.
  - (A6) [_bmad-output/implementation-artifacts/evidence/story-5-2/review-pass-1/run_guard_removal.py:4]
- [x] [Review][Defer] `../../../archive-v6/epics.md` MR1 still requires a generic catalog/transport extension before Admin retirement, which AD-23 replaces (medium) [_bmad-output/initiative-mcpcli/archive-v6/epics.md:206] — deferred: the fix edits the planning epics, outside this story's deliverables. Tracked in `../../../deferred-work.md` under the 2026-11-15 Story 5.2 code-review heading.
  - MR1 says that before retiring a surface that exposes infrastructure administration, MCP resources, migration diagnostics or REST/Dapr-only behavior, a generic catalog/transport extension must be approved. It cites the 2026-09-27 Spine Design Paradigm.
  - AD-23 binds MR1 (`AD-23-non-gateway-capability-classes.md:6`) but admits no extension. A1–A4 retire the Admin heads on confidential UI coverage (`:165`, `:249`; Owner Decision 1). Pass 1 updated only the spine's Design Paradigm.
  - `../../../archive-v6/epics.md:302` applies "MR1–MR9 and MR11 … as written" to Epic 6, so later retirement specs read two conflicting rules.
  - (A4)

**Rejected (35):**
- B1/A1 low: re-raises the pass-2 decision. The owner chose "Keep pins, align apart": Builds alignment is a separate `build(deps)` change and explicitly not a ledger deferral. `main` CI stays red until it lands.
- B2 low: the pass-2 Review Findings record that decision verbatim with its date ("resolved by the user on 2026-11-15: option 1"). It grants no artifact authority, so it needs no receipt of its own.
- B4 low: pass-1 B16/B13 and pass-2 B11/B13. The receipt is outside the hash binding, post-adoption edits only added delivery state, and `upstream-delivery.json` is the dated push receipt.
- B6 (anchor and reset parts) low: pass-1 E1–E3/B12 and pass-2 E4/E6. Dropping the `^` anchor or the `headers = []` reset changes nothing on the eight decision-bound inventories: each has one `inventory_version` line, and every Markdown table starts with a header row that resets `headers`.
- B7 false: pass-2 B9. `requiredRestrictions` can only force a restricted outcome, so a weak anchor cannot admit a row. Rewording anchors means new approved bytes.
- B8 rejected: pass-1 B8 and pass-2 B10. The spec fixes K10's owner.
- B9 false: pass-1 E9/B13.
- B10/E18 false: `final-verification.json` is linked from the same README as the final check. It binds all 12 committed candidate files, including `../../../archive-v6/sprint-status.yaml`, and all 12 match HEAD. The scope receipt is labeled a checkpoint, and a README correction would make that final hash stale.
- B11/V4 low: pass-2 B18. The spec's Never rule forbids CI changes, and the downstream 5.7 and 5.8 gates call `verify()` and fail loudly.
- B12 false: Story 5.7's `verify_amendments.py:128-129` calls `verify()`, and `:216-218` requires each successor row's class and outcome to match the adopted map.
- B13 low: pass-1 B18 and pass-2 B20. Story 5.11 owns the next plan version.
- B14 low: pass-2 B6. Missing members still fail closed on the `FAIL:` channel; its exception-tuple coverage is in the sub-condition patch above. The pinned `AttributeError` text is stable CPython wording.
- B15 low: pass-1 E1–E3/B12. `resolve()` handles symlink aliases without a separate branch, as the docstring says.
- B16 false: pass-1 B7.
- B17 false: pass-1 E10.
- E1 low: pass-1 E1.
- E2 low: pass-2 E4/E6.
- E3 low: pass-2 E4/E6. Each bound inventory gives `inventory_version` a value.
- E4 low: pass-1 E4/B11/A8.
- E5 low: fails closed. A negated mention can only force a restricted outcome, and the real packet passes. See pass-1 E5.
- E6 low: pass-1 E5 and pass-2 B8/E5.
- E7 low: iteration-1 B8.
- E8 low: iteration-2 2-E2 and pass-1 E7.
- E9 low: pass-2 E7.
- E10 low: pass-2 E9.
- E11 low: pass-2 E8.
- E12 low: pass-2 E11.
- E13 false: pass-2 E12.
- E14 low: the verifier source is pure ASCII with LF endings (checked), and the `.gitattributes` patch stops checkout from converting it.
- E15 low: pass-2 E14.
- V3 low: a broken default fails loudly (missing input, `FAIL:`, exit 1) on the standard no-argument command that every packet run uses.
- A3 low: Owner Decision 5 explicitly assigns FC01/FC02 to exempt local tooling, and AC2 holds. The "developer tooling" wording is in approved bytes, which would need a new candidate.

A2's `verification.md:254` half is false. The pass-2 correction at the top of the document (`verification.md:39-75`) names the nine moves and states that AC3 does not hold for them. `:254` describes the 2026-11-12 merge, which moved no gitlink. A2's spine half survives above.

## Design Notes

**Classes.** A tag in the form D# cites the Owner Decision that set the outcome. Implementation may split or rename classes when a row's primary capability requires it, but it may not change an outcome.

**Decorated Gateway contract (admitted; v1 already defines all seven facets):**
- K01: ordinary module operations awaiting module-side decoration or handlers, including the FH02/H02 manifest families per consumer.
- K02: module-state resource reads (Folders R01/R02, Projects R-data, FH03) become module Queries; the URI and subscription are not preserved.
- K03: freshness, paging and filter inputs (Folders V01/V02). Freshness is fixed per Query or declared as a Payload property, filters are Payload properties, and paging is Envelope-only.
- K04: context, idempotency-key and identifier format. Values are canonical uppercase ULIDs, and the module accepts them (Folders G3).
- K05: provider egress and pre-submit effects, authorized module-side (Folders G6, ChatBot V07/V08).
- K06: module diagnostics. These are exposed only if the owner decorates them.

**Withdrawal:**
- K07: documentation delivery (D3).
- K08: lifecycle/status (D2).
- K15: legacy session context, stubs, local profile/config, completion, wizards and CLI conventions. This includes Admin AM16–AM18, AC22–AC24 and AC25–AC31, Memories S01–S04, L02 and L06, and Projects L12/L13.

**Continued deferral:**
- K09: streams, staging and files (D4).
- K10: forwarded per-user identity and HTTP caller authority (MR9; owner: McpCli product owner).

**Confidential UI only:**
- A1–A4: the four remote Admin classes from Story 5.1 (D1).
- K12: module confirmation-required or destructive operations, including erasure and key rotation (D7).

**Exempt local tooling:**
- K13: the compiler CLI (D5).
- K14: PS14 (D6).

**Outcome-to-disposition rule.** Decorated contract → `replace` only when the decorated type exists at the pin, otherwise `defer` naming the module gap. Confidential UI → `withdraw`; the head retires only with UI coverage evidence. Exempt → `withdraw` from migration scope; the surface is retained and not counted as retired. Withdrawal → `withdraw` with the accepted loss. Deferral → `defer` with the gap.

### Review-derived verifier and approval design (iteration 1)

- The decision must independently bind its expected input inventory set, the sole outcome for every class, required restricted identities, eligible non-operation record identities, and required approval roles. Put a small machine-readable policy block in the decision itself, or derive these facts from its normative tables. The map hashes this decision; map-owned flags alone cannot establish these requirements. No module names or counts belong in verifier code.
- Derive all actual row identities from source. Every non-record identity must retain exactly one class; every record must be explicitly eligible under the independently bound policy. Required restrictions must survive deletion of map-owned restriction evidence. Include PS14 and Parties C03/C04/C05's mixed create/update/deactivation variants. Required classes/outcomes and expected inventories must match the decision exactly. Normalize repository paths before duplicate detection.
- Validate approver and instruction as nonblank strings and rolesCovered as an array of nonblank strings covering every required role. The required role list is in the bound decision, not a mutable receipt field. Retain exact artifact-hash verification; a documentary verifier does not authenticate a human signature.
- Keep approved decision/map bytes immutable through adoption. Their effective status must come from the separate approval receipt, with clear conditional proposed/adopted wording and no post-approval changes to the bound artifacts. The unbound spine entry and workflow state may record adoption only after approval. The final approval request must identify these exact candidate bytes; no automatic status/hash refresh may replace them.
- Add executed damaged-input regressions for a whole missing inventory, outcome/decision disagreement, removed PS14 restriction plus admission, operation-to-record laundering, role omissions/invalid types/whitespace, path aliases, and the final receipt-driven adoption path. Test the actual script process: failure exits 1, stdout is empty, stderr starts FAIL; success exits 0. Existing matrix scenarios still apply.
- Parties 1.2.0 is approved under the existing exact-byte Story 5.3 receipt. Preserve that approval and its limited scope accurately; do not claim it is pending. The independent destructive-label/enrollment conflict remains disclosed without runtime or inventory edits.

**KEEP during re-derivation:** Reuse the reviewed decision's Admin eight-class names, all seven admission facets, detailed Folders boundaries/evidence, named deferrals, G4 preconditions, source inventory hashes, and the retained AI.Tools local commit. Preserve every unchanged source/inventory/reference/CI byte, the frozen spec block, and the no-push boundary. The first candidate is archived under `/tmp/mcpcli-story-5-2-iteration-1/` for positive preservation; it is not an approved decision. Re-derive the map/verifier/tests/evidence from this corrected design rather than rerunning unrelated discovery. Reuse the locally committed upstream amendment `10b709b86f9c9148e5a18177e8d11fad79ae2c0b` and its successful commitlint evidence; do not recommit or push it.

## Verification

**Commands:**
- `python3 -I _bmad-output/implementation-artifacts/evidence/story-5-2/verify_class_map.py` -- expected: exit 0, with per-inventory counts.
- `python3 -I -m unittest discover -v -s _bmad-output/implementation-artifacts/evidence/story-5-2 -p 'test_*.py'` -- expected: every damaged input is rejected.
- `git diff --stat f4bb819925d4fac5fa5afd262341692296a52042 -- src tests tools references .github _bmad-output/implementation-artifacts/*-migration-inventory-v1.md` -- expected: empty.
- `git diff --check` -- expected: clean.

## Implementation Notes

- 2026-11-12: The user approved the specification with "approve and stop". The intent and Owner Decisions D1–D8 are frozen. Implementation has not started. This approves the spec only: AD-23 still needs exact-byte owner approval before adoption, and the AI.Tools push needs its own explicit approval.
- 2026-11-12 first implementation (archived after review iteration 1): Prepared the proposed [AD-23 decision](../../../../planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md), complete 625-row class map (472 classified rows and 153 explicit records), stdlib verifier and 17 passing tests. The [verification packet](../../../../implementation-artifacts/evidence/story-5-2/verification.md) and [pending approval receipt](../../../../implementation-artifacts/evidence/story-5-2/approval.json) bind the candidate and all eight input inventory hashes. The spine entry is proposed; adoption and its task remain pending exact-byte owner approval with covered roles. The AI.Tools amendment is committed locally at `10b709b86f9c9148e5a18177e8d11fad79ae2c0b`, with successful pinned commitlint evidence; push/merge approval remains pending and exempt surfaces remain frozen. No forbidden path or inventory bytes changed. The evidence records the downstream Parties destructive-label/enrollment conflict and Folders C10's mixed destructive variant; neither is silently resolved by this story. Story status remains in progress for workflow review and owner approval.
- 2026-11-12 implementation iteration 2: Re-derived the complete map and verifier from the corrected review design. The decision independently binds inventories, sole class outcomes, inherited restrictions, eligible records/governing policy and required approval roles. Parties C03/C04/C05 now inherit the restricted mixed-variant treatment; Parties 1.2.0's existing approval and limited scope are preserved accurately. All 37 subprocess-based tests pass, including each reproduced bypass and adoption by receipt alone with unchanged decision/map bytes. The [verification packet](../../../../implementation-artifacts/evidence/story-5-2/verification.md) identifies the exact candidate hashes. The spine entry is prepared as proposed; final adoption and its evidence tasks remain pending exact-byte owner approval, with no post-approval artifact rewrite. The retained AI.Tools commit and commitlint evidence were reused without a recommit or push. No forbidden path, inventory byte or frozen intent changed.

## Spec Change Log

- 2026-11-12, review iteration 1: Source authority and verification/adoption design corrected after independent review reproduced omitted-inventory, removable-restriction, record-laundering, conflicting-outcome and invalid-role inputs passing. Parties 1.2.0 approval is confirmed by its existing hash-bound receipt. Added independently decision-bound verifier requirements and immutable, receipt-controlled adoption so final approved bytes do not change. KEEP instructions above preserve the useful decision content, complete mapping work, focused checks and upstream commit; forbidden paths and frozen intent remain unchanged.

## Review Triage Log

| Finding | Verdict | Route | Verified evidence |
| --- | --- | --- | --- |
| Blind B1: Parties 1.2.0 approval | medium | bad_spec | Existing Story 5.3 amendment receipt is approved on 2026-11-09 and binds exactly the map's inventory SHA-256; stale non-frozen Code Map propagated the false pending claim. |
| Blind B2: Parties C03/C04/C05 | medium | patch (superseded by loopback) | Source variants explicitly govern T04/T05/T07 creation, removals and deactivation; current decision's mixed-variant precedence requires restricted classification. Preserve correction in re-derivation. |
| Blind B3: whole missing inventory | medium | bad_spec | Removing the technical inventory from the actual proposed map passes; expected inputs must be independently bound by the decision. |
| Blind B4: removable PS14 restriction | medium | bad_spec | Removing PS14 evidence and selecting K01 passes against unchanged source; required restrictions cannot be map-owned policy alone. |
| Blind B5: operation record laundering | medium | bad_spec | Moving actual Parties T01 into an arbitrary unclassified record passes; record eligibility needs independent authority. |
| Blind B6: outcome disagreement | medium | bad_spec | K09 changed to withdrawal passes against the unchanged deferred decision; sole outcomes need decision binding. |
| Blind B7: approval roles and whitespace | medium | bad_spec | An adopted map with whitespace-only owner/instruction and unrelated roles passes with matching hashes; coverage and types need decision-bound roles. |
| Blind B8: governing cycles | low | rejected | A self-reference passes, but no current record is cyclic; adding a general graph traversal for hypothetical bookkeeping cycles exceeds a direct correction for a negligible case. Record eligibility and independent governing policy are being enforced separately. |
| Blind B9: aliased inventory paths | medium | patch (superseded by loopback) | Adding the same technical file through ./ passes and double-counts its identities; normalize resolved paths before duplicate detection. |
| Blind B10: adoption mutates approved bytes | medium | bad_spec | Presented decision/map include proposed status, while the procedure asks for later adopted edits that change both hashes; move effective status to the separate approval receipt. |
| Edge E1: removable inherited restrictions | medium | bad_spec | Same reproduced PS14 evidence-removal/admission failure as B4; independently required restrictions will govern the map. |
| Edge E2: capability row as bookkeeping | medium | bad_spec | Same reproduced T01 classification loss as B5; explicit non-operation eligibility will govern records. |
| Edge E3: incomplete covered roles | medium | bad_spec | Same reproduced unrelated-role adoption as B7; bound roles, nonblank strings and array types will be checked. |
| Edge E4: null JSON traceback | low | rejected | Null document produces AttributeError and process exit 1, so damaged input is still rejected; no current input is null. Additional schema guards for this cosmetic diagnostic are unnecessary beyond the required semantic checks. |
| Verification V1: process exit untested | medium | patch (superseded by loopback) | Pre-verified: replacing sys.exit(main()) with main() leaves all 17 tests green while the standalone command exits 0 after failure. Add a real subprocess test for exit and both channels. |


### Review pass 2 triage

| Finding | Verdict | Route | Verified evidence |
| --- | --- | --- | --- |
| Blind 2-B1: named row assignments can drift | medium | patch | Parent reproduced AC13→K14 and Folders V04→K01 passing after fixture receipt rebinding. Extend the existing decision-owned policy comparison to operation row class assignments; no new runtime/public surface is needed. |
| Blind 2-B2: ChatBot V10 | medium | patch | V10 records operation/task handle discrepancy and authoritative tenant/status/audit obligations, rather than only the withdrawn synthetic engine. Its primary handle/context handoff belongs to K04; preserve the module Query evidence explicitly. |
| Blind 2-B3: Parties C08 | false | rejected | Source C08 explicitly rejects raw forwarding weaknesses and adopts v1 configured stdio operator-session/Gateway credentials. K04 expresses that approved replacement, not an admission of the legacy forwarded identity. Future HTTP forwarding remains K10. |
| Blind 2-B4: authorized query content | medium | patch | The shared audit cell's blanket content prohibition conflicts with authorized Memories corpus evidence and ChatBot conversation results. Narrow it to unauthorized content in result documents and content-free diagnostics/evidence. |
| Blind 2-B5: Parties reconciliation tracking | medium | defer | Existing destructive labels and enrolled Commands require a separate Parties/McpCli owner resolution; no equivalent ledger entry was found. Track an explicit inventory/exposure reconciliation gate before restricted compliance or retirement claims. |
| Blind 2-B6: pending role policy | medium | patch | Parent reproduced a pending decision lacking requiredApprovalRoles returning 0. Validate the existing required-role policy for pending candidates as well as adoption. |
| Blind 2-B7: malformed object traceback | low | rejected | carried: same null/non-object diagnostic claim as iteration-1 E4; the unchanged get/exception path still exits nonzero. This cosmetic unsupported-input case does not justify extra schema machinery. |
| Blind 2-B8: Effect/Confirmation test branches | medium | patch | Reviewer demonstrated the branch-removal gap; parent confirmed every synthetic restriction is in a Security class column. Add process cases with restrictions exclusively in each source column. |
| Blind 2-B9: missing approval date | low | rejected | Hashes, owner instruction and complete roles are the specified adoption validity requirements; an approval date is retained provenance, not an additional authority grant. The real pending receipt stays null until owner approval is recorded. Additional date-format policy is unnecessary for this manual metadata case. |
| Blind 2-B10: approvalLimit can drift | medium | patch | Map approvalLimit is unbound display metadata and can falsely claim owning-maintainer authority. Compare it with the existing decision-owned inventory policy and cover a damaged session-scope claim. |
| Blind 2-B11: retained-section hashes | low | patch | Preservation receipt lists unchanged sections but no section hashes. Add before/after hashes and the extraction/comparison command; do not imply prior owner approval of the archived first candidate. |
| Edge 2-E1: malformed null JSON | low | rejected | carried: iteration-1 E4 and pass-2 B7; input already fails nonzero. No additional shape guard is required. |
| Edge 2-E2: concurrent inventory edits | low | rejected | Inputs are read-only, hash-bound snapshots in this workflow; no concurrent inventory writer runs. Supporting adversarial mutation between hashing and parsing would add snapshot machinery for an unlikely documentary-only case, with no runtime authority granted. |
| Verification 2-V1: record binding regressions | medium | patch | Pre-verified mutations removing record_policy classId or governedBy leave 37 tests green. Add actual-packet C01→K13 and PS09 M01→existing L01 regressions, requiring the governing-policy mismatch and both channels. |


### Review completion (2026-11-12)

All surviving patches from both independent three-layer review passes are applied. The parent independently reran the standalone verifier and all **45 process tests** against the final candidate: all passed. The forbidden-path/inventory diff and whitespace checks pass. The approval packet contains the final immutable decision/map hashes; effective AD-23 adoption and the two adoption task boxes remain pending exact-byte owner approval covering every decision-bound role. No upstream push occurred. The Parties reconciliation is tracked at `deferred-work.md:1024` with owners, acceptance evidence and the retirement/compliance gate. Prior iteration test counts above are historical.


### Owner adoption (2026-11-12)

The user replied **"approve"** directly to the final exact-candidate approval request and confirmation of all listed owner roles. The [approval receipt](../../../../implementation-artifacts/evidence/story-5-2/approval.json) records the verbatim response and all twelve decision-bound roles, retaining the existing approver identity with its source reference. It binds the unchanged decision (`f47b64c7772ed9d9763e4438a176cb7bea01e8e0793f7217c6bd1f3274545560`), class map (`21cb3643ef3e652031bf13f02e237b2cfadb2be24bcbf2d02e879a584ac8a4c3`) and eight inventory hashes. The standalone verifier reports effective status `adopted`. Both adoption tasks are complete; the approved decision/map bytes and frozen intent remain unchanged. Earlier pending-adoption notes above are historical.

AI.Tools push and merge remain pending separate approval; the locally committed amendment satisfies the specification's allowed pending-amendment completion path, with exempt surfaces still frozen. The separately tracked Parties reconciliation, Folders staging gate and later inventory/exposure/retirement evidence remain open. The build workflow marks this spec done and the sprint story review.


### Upstream push delivery (2026-11-12)

After the adoption summary identified the AI.Tools push as the remaining separate approval, the user replied **"approve"**. The exact approved amendment commit `10b709b86f9c9148e5a18177e8d11fad79ae2c0b` was pushed to `docs/mcpcli-local-tooling-exemptions`; a fresh remote branch read-back matches it. The [delivery record](../../../../implementation-artifacts/evidence/story-5-2/upstream-delivery.json) retains the raw response, exact push command/result and remote revision. Earlier pending-push notes are historical. Merge remains pending and exempt surfaces stay frozen. No reference gitlink or approved decision/map/inventory bytes changed, and this approval does not push McpCli's local completion commits.


### Main integration (2026-11-12)

The user requested **"merge all changes to main"**. AI.Tools main was clean and fast-forwarded to the exact approved amendment `10b709b86f9c9148e5a18177e8d11fad79ae2c0b`; its remote main read-back confirms that revision. The [integration record](../../../../implementation-artifacts/evidence/story-5-2/main-integration.json) retains the request and successful commands. The amendment merge gate is satisfied; earlier pending-merge notes above are historical. All McpCli story and delivery commits are published together to main under the same request. No approved decision/map/input, census baseline, inventory or reference gitlink bytes changed; remaining Parties, Folders and later release/retirement gates stay open.


### Review pass 1 implementation (2026-11-15)

All six patch findings above are implemented. The [review-pass-1 packet](../../../../implementation-artifacts/evidence/story-5-2/review-pass-1/README.md) records 64 passing process tests, exact full failure-channel assertions, and a reproducible single-removal sweep: all 57 require guards are killed, with zero survivors/errors. The real adopted stdout stays byte-identical. Non-object JSON now uses the FAIL channel; the explicit-record set guard precedes generic missing-row validation to give it a reachable diagnostic. The verification packet retains and labels its approval-time count error, with a dated correction to 525 total identities (372 classified + 153 records), and marks local/pending-merge descriptions as point-in-time history. The unbound spine applies adopted AD-23 in its Design Paradigm and FR-21/FR-22 trace.

The approved decision/map/input bytes, approval receipt and frozen intent remain unchanged. This run began at clean `28bcbbb898b6530838a7872f2ba450c34e56cc70`; forbidden-path and all-inventory comparisons use that current-run start because the preserved historical baseline predates unrelated published changes. The evidence captures that historical diff separately without reverting intervening work. No upstream or domain operation ran. Workflow state stays in progress pending the parent workflow's independent review and completion/status synchronization.

### Independent build review of the follow-up (2026-11-15)

All three context-free layers completed before triage. They reviewed this run's substantive diff from `28bcbbb898b6530838a7872f2ba450c34e56cc70`, including the new runner and evidence index. Full historical and current diffs, including raw captures, were retained separately in the workflow's private temporary workspace; unrelated published work was preserved. The parent independently passed all 64 process tests and checked the byte-identical adopted stdout, all mutation input/capture hashes and all 130 scanned evidence-file hashes.

| Finding | Verdict | Route | Verified evidence |
| --- | --- | --- | --- |
| Blind B1: missing record identity | medium | patch | Moving the record-set guard before the missing-row guard makes removal of N1 report only the inventory. The frozen matrix requires the missing ID; include missing/extra record identities in this reachable diagnostic. |
| Blind B2: subtest state contamination | low | patch | The guard-46 transcript contains subsequent R2/V1 KeyErrors after an earlier failed assertion bypasses fixture restoration. Restore document and policy in finally so each damaged-input case remains independent. |
| Blind B3: test errors counted as kills | medium | patch | The new runner accepts completed FAILED(errors=1) output without an assertion failure, so a broken fixture can certify coverage for its README consumer. Distinguish assertion failures from test errors and verify the outcome with process controls. |
| Blind B4: timeout drops receipt | low | patch | subprocess.run's 120-second timeout escapes the new worker and prevents results.json from being written. Preserve partial output and an explicit error result, keeping a nonzero final status. |
| Blind B5: live rather than executed hashes | low | patch | The runner executes template copies but hashes the live inputs after execution. Hash and derive mutant text from the same frozen template, so a later workspace edit cannot change the recorded tested bytes. |
| Blind B6: text equality normalizes bytes | medium | patch | Both text=True capture and read_text normalize newlines, so the new actual-packet assertion cannot protect the requested byte-identical stdout contract. Compare raw process output to read_bytes. |
| Blind B7: reproduction output already exists | low | patch | The README command targets the retained guard-removal directory and the runner refuses existing directories. Make the copyable example choose a fresh task-owned output path. |
| Blind B8: discovery wider than copied suite | low | patch | The runner copies one test file but discovers test_*.py. Explicitly select its supported verifier test module so later files cannot silently disappear from the claimed suite. |
| Edge E1: timeout drops partial evidence | low | patch | Same demonstrated subprocess timeout path as B4; retain the partial transcript and aggregate error receipt. |
| Verification V1: missing survivor/error controls | medium | patch | Pre-verified: the 64 verifier tests never exercise the runner, and all retained mutations are killed. Its README consumer needs negative process controls proving survivor/error classifications and exit 1; address together with B3/B4 rather than deferring this newly introduced evidence-harness behavior. |

The runner findings share the new evidence generator's reliability boundary and are patched together; the verifier diagnostic, fixture isolation, byte assertion and reproduction wording receive their direct corrections. No finding changes the approved decision, class map, receipt, inventories or frozen intent.

### Follow-up completion (2026-11-15)

All six original review patches and all ten findings from the independent follow-up review are resolved. The parent reran all **64 verifier process tests** and **eight runner process controls** successfully. The corrected [guard-removal sweep](../../../../implementation-artifacts/evidence/story-5-2/review-pass-1/guard-removal-corrected/results.json) catches all **57 require guards**, with zero survivors and zero test/process errors under the stricter classifier. Controls prove kill, survivor, error, incomplete-run and timeout behavior, raw partial-output retention, and immutable snapshot provenance. The missing-record diagnostic names N1 in its regression, fixtures restore even after failed assertions, and the actual-packet assertion compares raw bytes.

The parent independently confirms the byte-identical adopted stdout, empty stderr, all ten approved artifact hashes, unchanged approval receipt and frozen intent, empty current-run forbidden-path/inventory diff and clean whitespace. Every frozen matrix scenario has a passing executed process test. The [final evidence packet](../../../../implementation-artifacts/evidence/story-5-2/review-pass-1/README.md) distinguishes current proof from historical captures. No new work is deferred; existing Parties reconciliation, Folders staging and later enrollment/retirement gates remain open. Spec status is done and the sprint story returns to review under the build workflow.

Narrow `.gitattributes` entries preserve the hash-bound raw process captures, including unittest-generated trailing whitespace, and JSON receipt bytes. Source and ordinary documentation retain their whitespace checks. The final evidence scan uses a temporary text snapshot and leaves pre-existing generated Python caches untouched.


### Code review pass 2 implementation (2026-11-15)

All seven direct patch items are implemented. The [pass-2 evidence](../../../../implementation-artifacts/evidence/story-5-2/review-pass-2/README.md) records 70 passing verifier process tests, eight passing runner controls, six killed sub-condition mutants and byte-identical adopted stdout with empty stderr. The six new cases independently protect restricted deferral, record kind, decision-side source hash/version and duplicate members in policy/receipt. The real-packet success case executes verbatim approved bytes, UTF-8 reads are explicit, and both identified subtest loops restore state in `finally`.

Dated corrections in the pass-1 README and verification narrative list `28bcbbb`'s nine non-story gitlink moves, acknowledge that AC3 does not hold for that commit, and retain the owner's “Keep pins, align apart” decision. Builds alignment remains a separate `build(deps)` change. The README states the two frozen-block extraction scopes without changing receipts and provides portable reproduction outside the tracked tree. The spine retains the original direction's approval date and identifies the AD-23 amendment separately.

This implementation began at `32a3e65989136f28b34500a4d9db8f04cf601885`. Existing captures/receipts, approved artifacts, inventories, reference pins, forbidden paths, the historical frontmatter baseline and frozen intent are preserved. Parent verification, the wider guard sweep, workflow review and final status synchronization remain with the parent workflow. No new work is deferred.

### Independent build review of the pass-2 patches (2026-11-15)

All three context-free layers returned before triage. Edge Case Hunter returned
no findings after independently passing the 70-test suite; Verification Gap
Reviewer found no verification gaps. Blind Hunter returned the ten findings
below. The review used this follow-up's complete candidate diff from
`32a3e65989136f28b34500a4d9db8f04cf601885`, including untracked evidence.
The full diff from the preserved historical frontmatter baseline was retained
separately in the workflow's private temporary workspace; unrelated published
work was preserved. The parent independently passed 70 process tests, eight
runner controls, the byte-identical adopted output and the 57/57 guard sweep.

| Finding | Verdict | Route | Verified evidence |
| --- | --- | --- | --- |
| Blind B1: sweep transcripts disappear | medium | patch | The new parent receipt retains filenames and hashes, while its scratch directory has been removed. Retain matching raw channels with a fresh sweep receipt so the current classification evidence is inspectable; preserve the first receipt as a checkpoint. |
| Blind B2: no executable six-mutant recipe | low | rejected | The receipt records exact inputs, before/after substitutions, commands, mutant hashes and complete channels; the behavioral reproduction recipe is accurately limited to the process suite and whole-guard sweep. A new mutation runner or snapshot recipe adds machinery beyond a direct correction; no fully automated reproduction of arbitrary sub-condition mutants is claimed. |
| Blind B3: evidence-only deferral combination | low | rejected | The reviewer demonstrated a newly inserted conditional exception surviving. Current code has no such exception: the same outcome check governs source and decision evidence, with V1 admission already covered and the new global deferral-set mutation killed. Enumerating additional conditional bypasses adds combinatorial tests, rather than correcting a missing current branch or the six named regressions. |
| Blind B4: record-only deferral combination | low | rejected | The injected records-specific exception survives, but current rows and records use the same outcome-set guard. Existing agreed-record regressions cover both source/evidence restrictions with admitted or missing classes; the global deferral-set mutation is killed. The proposed extra combination protects invented branching rather than an existing untreated branch. |
| Blind B5: nested-only duplicate exception | low | rejected | The six requested regressions prove both policy and receipt use the duplicate-rejecting parser. Its object-pairs hook checks every object without a depth branch. The passing mutant introduces a root-only parser behavior absent from current code; additional nesting combinations exceed a direct correction, and the packet claims no exhaustive arbitrary-program mutation coverage. |
| Blind B6: retained output inherits TMPDIR | low | patch | `mktemp -d` honors a repository-local or enclosing disposable TMPDIR, defeating the new recipe's retained-output claim. Unset temporary-directory overrides only for the retained parent allocation and document its system-temp lifetime. |
| Blind B7: Python minimum unspecified | low | patch | `Path.is_relative_to` requires Python 3.9 or later; replace the generic Python 3 prerequisite with that minimum in the recipe. |
| Blind B8: dependency scope evidence omits root files | low | patch | The recorded path-limited diff does not cover all dependency files, although the complete candidate currently changes none. Add a complete changed-file allowlist check instead of extending a partial exclusion list. |
| Blind B9: whitespace evidence excludes additions | low | patch | Plain `git diff --check` omits staged work and untracked additions. Check the current-run tracked candidate and every untracked addition before the final packet-wide claim. |
| Blind B10: workflow status remains in progress | false | rejected | The review snapshot is an intermediate workflow state: step 4 sets only spec `in-review`, and step 5 performs final spec/sprint synchronization. The handoff explicitly leaves that step pending; finalization will replace the seven-patches comment with current evidence. |

The five surviving findings are direct documentary/evidence patches, grouped
only where they share a cause (retention, reproduction prerequisites, complete
candidate checks). No finding requires an intent change, approved-artifact
rewrite or new deferral. The original implementation agent applied them.

### Pass-2 build completion (2026-11-15)

All seven code-review patches and the five surviving build-review findings are
resolved. The [complete sweep packet](../../../../implementation-artifacts/evidence/story-5-2/review-pass-2/guard-sweep-complete.json)
retains its exact receipt and all 116 raw process channels: 57 guards killed,
zero survivors/errors. All 70 verifier process tests and eight runner controls
pass, and all six focused sub-condition mutants are killed. The parent checked
the retained channels against every receipt hash and classification. The
approved decision/map, ten artifact hashes, approval receipt, frozen intent
and byte-identical adopted output remain unchanged.

The [final evidence packet](../../../../implementation-artifacts/evidence/story-5-2/review-pass-2/README.md) distinguishes
the initial parent checkpoint from the fully retained sweep, records the
complete candidate scope/whitespace checks and preserves all earlier receipts.
The final parent verification covers every frozen matrix scenario with a
passing executed test. Spec status is done and sprint status is review.
No new work is deferred. The separately authorized Builds alignment and
existing Parties, Folders, enrollment and retirement gates remain separate.

### Code review pass 3 patches (2026-11-15)

All five pass-3 patches are applied. The [pass-3 packet](../../../../implementation-artifacts/evidence/story-5-2/review-pass-3/README.md) holds the evidence, and the tree is uncommitted at the time of writing.
- **Checks.** Its retained recorder shows that 74 verifier process tests and 8 runner controls pass. The standalone verifier exits 0 with empty stderr and byte-identical adopted stdout.
- **Mutants.** Each of the four focused sub-condition mutants survives the prior 70-test suite at `55f8a02` and is killed by its new case, with no test errors.
- **Sweep.** A fresh sweep with the corrected runner kills 57 of 57 guards.
- **Line endings.** `.gitattributes` keeps `evidence/story-5-2/**`, the AD-23 decision and map, and the eight bound v1 inventories byte-exact on checkout.
- **Spine.** The AD-23 Provenance names `28bcbbb`'s nine gitlink moves.
- **Runner docstring.** It labels `run-with-temp` as a workstation-only helper.
- **Secret scans.** Shared-scanner receipts for the pass-2 and pass-3 packets are both clean.

The approved decision (`f47b64c7…`), class map (`21cb3643…`), approval receipt (`7c43dbec…`), inventories, verifier, adopted stdout and frozen block (5,884 bytes, `8adb4def…`) are unchanged. So are `src/`, `tests/`, `tools/`, `scripts/`, `references/`, CI and dependency files. Whitespace checks pass for tracked changes and for every untracked addition.

The MR1 reconciliation is deferred to the ledger. `main` CI still waits on the separate Builds `build(deps)` alignment.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R12 (FR-21), R13 (FR-22).

As a McpCli solution architect,
I want one approved decision for every capability class that the inventories cannot migrate as v1 gateway Commands and Queries,
So that each class gains a generic McpCli path, an explicit withdrawal, or a named retention, with no module-specific branch.

**Requirements:** FR21, FR22; MR1, MR2, MR3, MR9. **Dependencies:** Story 5.1 (Admin inventory G2/G3, technical inventory G2); the Folders inventory 1.0.0 classes V01, V02, V04, V05, R01, R02 and G6, raised by Hexalith.Folders on 2026-11-10 (`sprint-change-proposal-2026-11-10.md` at Folders `4af40367`, Section 5, R1); the Epic 5 entry gate (MR10).

**Acceptance Criteria:**

**Given** the gap classes recorded by the EventStore Admin 1.0.1, technical-tools 1.0.2, and Epic 4 inventories (Epic 5 Baseline Facts),
**When** the decision is adopted as a McpCli architecture decision,
**Then** each class has exactly one outcome — decorated Gateway contract, named generic authenticated transport, exempt local tooling, confidential UI only, withdrawal, or continued deferral with a named gap — and every inventory row maps to exactly one class,
**And** each admitted class defines versioned declaration, discovery, execution, error documents, authorization class, audit, and conformance evidence without a module-specific runtime branch.

**Given** the four Folders classes raised on 2026-11-10 against inventory 1.0.0: content above the inclusive 262144-byte inline boundary, up to the inclusive 1048576-byte per-file maximum, that requires out-of-band staging and `PutFileStream` (V04, V05); the R01 `audit-trail` and R02 `folder-tree` MCP resources; provider egress before external effects (G6); and per-operation freshness (V01) with paging and filter inputs (V02) mapped onto the Query envelope,
**When** the decision is adopted,
**Then** each of the four classes has exactly one outcome from the list above, within the binding limits: McpCli never calls a Module's REST or Dapr API (PRD §8.3), paging stays envelope-only (AD-20), and a resource, stream, freshness argument or filter argument is admitted only with the PRD change the next criterion requires,
**And** the decision records that inline content up to 262144 bytes is an ordinary decorated Command Payload that needs no new class, and for each class it names the Folders inventory rows the class governs and the positive and negative evidence that the Folders parity proof collects.

**Given** a Folders class whose outcome is continued deferral,
**When** the decision records it,
**Then** it names the gap and its owning role, and every row the class governs stays `defer`,
**And** those rows keep the Folders retirement gate (Folders node EXT-MCPCLI-FOLDERS-RETIREMENT-GATE) closed until the class is decided or the Folders owner withdraws them; McpCli gains no legacy fallback and no module-specific path.

**Given** an outcome that admits any capability to the McpCli `agent` surface beyond v1 decorated Commands and Queries,
**When** the decision is proposed for adoption,
**Then** it is adopted only after the Platform AD that admits it under AD-14 is merged in Hexalith.Platform and the PRD change it needs, such as resource or stream reads beyond PRD §8.2, is approved through a change proposal,
**And** a decision that admits nothing new records that no Platform or PRD change is required.

**Given** the UI-only, confirmation-required, and destructive operations AC13, AC20, AC21, AC25, AC28, AM01, AM03, AM06, AM12–AM15, FC02, and the PS14 live, rollback, and abort modes,
**When** their treatment is decided,
**Then** each is assigned to a confidential UI, owner-held local tooling, or withdrawal, and none becomes executable through McpCli on a caller-supplied confirmation,
**And** the decision names the negative evidence that any later parity proof for these classes collects.

**Given** a class decided as exempt local tooling, such as the FrontComposer compiler CLI,
**When** the exemption is recorded,
**Then** it is published as a versioned amendment to the Hexalith.AI.Tools ownership rule and migration plan beside the existing Hexalith.Builds exemptions,
**And** the surface remains a frozen compatibility source in the census until that amendment merges.

**Given** the decision is not yet adopted,
**When** McpCli CI and the inventory gates run,
**Then** production `src/` gains no MCP resource, prompt, stream reader, executor retry, plug-in loader, module-specific adapter, or new production dependency,
**And** no inventory row is re-dispositioned on the strength of a draft decision.
