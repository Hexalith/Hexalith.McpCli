---
title: '5.8 Refresh and re-disposition the Folders inventory'
type: chore
created: '2026-11-13'
status: done
baseline_commit: 'a92a2969db6903b8c6cca7e437446167e135ec9d'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md'
story_key: '5-8-refresh-and-re-disposition-the-folders-inventory'
ticket: 8
baseline_revision: a92a2969db6903b8c6cca7e437446167e135ec9d
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The approved Folders inventory 1.0.0 is pinned to `e2252f29`, which is not an ancestor of the root gitlink. Every row in it is `defer / exclude`, although Folders Story 5.12 has since decorated 41 eligible operations and recorded accepted behavior losses.

**Approach:** Produce an additive Folders 1.1.0 successor, re-pinned to gitlink `7eab70e9332c0573b50dce5b219e425b6a2d363c`, that re-dispositions all 161 entries under adopted AD-23 and the Folders 5.12 record. Gate it with a story verifier, then obtain exact-byte owner approval and integrate the PS10/PS11 Folders README label citations.

## Boundaries & Constraints

**Always:**
- Account for every 1.0.0 entry exactly once (M49, R2, L42, C13, Q35, V10, N4, G6). Give each new-pin anchors and an explicit drift status: unchanged, or the change.
- `replace` requires a decorated `[HexalithCommand]`/`[HexalithQuery]` type at the pin, its owner eligibility, its wire name and its route. `include` appears only with `replace`.
- `withdraw` names the owner rationale and the replacement experience. `defer` names a gap and its owner.
- G1–G6 name their Folders story and its status at the pin.
- Record the identifier, key and `taskId` treatment and every accepted loss, with the rows it affects.
- Approval names the Folders roles it covers and supersedes A1.

**Never:**
- Rewrite 1.0.0, AD-23, the technical 1.0.3 inventory, the receipts or `references/`.
- Enroll, publish, execute or claim parity or retirement.
- Change production, dependencies, census or gitlinks, or the AI.Tools plan (Story 5.11 indexes the successor).
- Convert legacy formats silently.
- Commit or push without explicit authorization.

**Decisions (2026-11-13):**
- **K12 conflict: "Defer + reconcile later".** C01 and C10, and rows M01, M02, M04, M13, L10, L24, L25 and L26, stay `defer` under a named "AD-23 K12 reconciliation" gap. The gap is owned by the Folders owner and the McpCli product/architecture/security owners. Record the adopted outcome beside it, and add a ledger entry following the Parties precedent (`deferred-work.md:1024`). Epic 6 cannot catalog Contracts 1.4.0 until the gap is resolved.
- **V09 remainder: "Accept them".** The owner accepts the loss of legacy REST setup, stderr errors and internal/unmapped exit 1, together with the 5.12 losses. The replacements are McpCli profiles, stdout JSON errors and exit 2. V09 becomes `withdraw` (K15).
- **Spec size: "Keep full spec".**

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Complete candidate | 1.1.0 + pin + AD-23 map + 5.12 record | Verifier passes; receipt stays pending | N/A |
| Invented or undecorated replacement | `replace` without a decorated type at the pin, or with a mismatched wire/route | Reject, naming `module:id` | nonzero exit, exact stderr |
| Damaged row, anchor, drift, class, gap or chain | missing/duplicate ID, unresolvable anchor, `include` without `replace` | Reject with an actionable diagnostic | nonzero exit |
| Completion without approval or label | pending receipt or unintegrated PS10/PS11 | Completion mode fails | nonzero exit |

</frozen-after-approval>

## Code Map

`A` = `_bmad-output/implementation-artifacts`, `F` = `references/Hexalith.Folders` (read-only, at the pin), `E` = `A/evidence/story-5-8`.

**Source inventory and authority**
- `A/folders-migration-inventory-v1.md`: the immutable 1.0.0 (sha256 `57cf556b…`, bound by the AD-23 map). Row columns and the V/N/G tables are the successor's shape.
- `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-{non-gateway-capability-classes.md,capability-class-map.json}`: the class per entry (103 rows and 58 records), restriction precedence at `:36-41`, and Folders proof duties at `:140-160`. V04/V05 are K09 (Folders may withdraw them). V09/V10 are K15. R01/R02 are K02. Q04/Q06/Q10/Q12/Q15/Q20 are K06.

**Folders 5.12 record and decorated types**
- `F/docs/contract/mcpcli-folders-operation-declarations.md`:
  - eligibility, CLR type and wire per candidate: `:73-122`;
  - seven diagnostics deferred (need a C13 not-applicable product decision): `:91-107`;
  - losses: `:155-163`;
  - envelope, `taskId` and identifier treatment: `:167-209`;
  - `identifier-aggregate-grammar` gap: `:256-273`;
  - `tenant-wide-query-aggregate` (Q16) gap: `:223`.
- `F/src/Hexalith.Folders.Contracts/` holds the types:
  - module: `FoldersModule.cs:3` (`folders`, String kind);
  - `Commands/<Name>.cs`: WireType `Hexalith.Folders.Commands.<Name>`, required idempotency key, aggregate `FolderId` (C05: `ProviderBindingRef`);
  - `Queries/<Name>.cs`: WireType `Hexalith.Folders.Queries.<Name>`, kebab `ProjectionType`, aggregate `FolderId` (Q13/Q35: `ProviderBindingRef`; Q16: none).
- Route as sent: `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:251-271`.
- `F/_bmad-output/implementation-artifacts/sprint-status.yaml:171-176`: 5.12 done; 5.10, 5.13 and 5.14 backlog.

**Drift `e2252f29`→`7eab70e9`** (no surface added, removed or renamed)
- Changed rows:
  - M01, M04, M13 and L24–L26 now require `expectedFileVersion`/`expectedLockFence`. `MutateFiles` carries both in `FileMutationRequest`.
  - M21, M41, M44, M47, R02 and L32–L35 gain `fileId`/`version`.
  - M37, M40, L19 and L22 gain `lockFence`.
- Cross-cutting: bearer tokens now go only to HTTPS or a loopback host (`src/shared/AdapterCore/BearerTransportPolicy.cs:12`).
- Changed premises:
  - G1: Contracts are now decorated.
  - G4: three internal query handlers and a new `POST /query`; none serves the 28 types.
  - G5: real implementations except the commit executor (`FoldersServerServiceCollectionExtensions.cs:122-126`).
  - V05: REST multipart `PutFileStream`.
  - N04: superseded banner.
- Registration anchor is now `Program.cs:61`.
- New native REST endpoints (`WorkspaceNativeEndpoints.cs:33-37`) are outside the MCP/CLI surface scope. Note them only.

**Reusable Story 5.7 and 4.2 evidence**
- `A/evidence/story-5-7/{build_candidate.py,verify_amendments.py,test_verify_amendments.py,verify_labels.py,approval.json,labels.json}`: hard-coded to Admin/technical. Copy and adapt. Keep `sys.dont_write_bytecode`, the live-globals guard-removal runner, exact-stream assertions and report-only owner drift.
- `A/evidence/story-4-2/verification.md:16-260`: port its count, leaf and `Name =` checks to `git show <pin>:`.
- Folders `README.md:60-61` on `origin/main` (`583d3d49`): PS10/PS11 cite "Folders inventory 1.0.0". The `F` copy predates them.

**Leave unchanged**
- Technical 1.0.3 at `:147-148` and `:187`. The next technical successor cites 1.1.0.

## Tasks & Acceptance

**Execution:**
- [x] `A/folders-migration-inventory-v1.1.0.md` and `.gitattributes` (`-text`): write the successor from the derivation rules below. Corrected premises go in G/V cells and the source section. A2 stays pending.
- [x] `E/build_candidate.py`: generate it deterministically from the 1.0.0 bytes, `git show 7eab70e9:` sources and the 5.12 record. Refuse to overwrite an approved packet.
- [x] `E/{verify_amendment.py,test_verify_amendment.py}` cover:
  - candidate and approved-completion modes;
  - 161-entry accounting against the AD-23 map;
  - anchors and drift;
  - decorated type, wire and route per `replace`;
  - include⇔replace, gap/owner and K12 handling;
  - G-story status, the hash chain and roles.
  - Test every matrix row and disposition branch with guard-removal controls, the process exit and both streams.
- [x] `E/{approval.json,labels.json,verify_labels.py,upstream/folders/}`: a pending receipt bound to the 1.0.0/1.1.0 hashes and their authorities, and a README-only PS10/PS11 citation patch whose register is chained to the 5.7 register.
- [x] `A/deferred-work.md` (grep first), `E/verification.md`, the secret-scan receipt, this spec and `A/sprint-status.yaml`: record only the supported state.

**Acceptance Criteria:**
- Given the candidate, when the verifier runs, then all 161 entries pass and the 1.0.0, AD-23 and technical 1.0.3 bytes are unchanged.
- Given exact-byte owner approval and separate delivery authorization, when completion runs, then the receipt names the covered Folders roles and the integrated Folders label cites 1.1.0. The approval grants no enrollment, execution or retirement.

### Review Findings

This is code review pass 1 (bmad-code-review, 2026-11-13), run after the two in-spec bmad-build reviews.

**Scope:** the deliverables, 3,404 diff lines in 13 files:
- the 1.1.0 inventory and `.gitattributes`;
- `build_candidate.py`, `verify_amendment.py`, `test_verify_amendment.py`, `verify_labels.py` and `delivery/lifecycle-proof.py`;
- `approval.json`, `labels.json`, `verification.md` and `upstream/folders/README.patch`;
- this story's ledger hunk;
- the Folders label commit `db40bda8`.

The baseline is `a92a296..HEAD` at `c3bd5b9`. Stream captures, secret-scan receipts, `commands.json` and `review-followup.diff` were left out.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 51 findings: 18 survive in 12 entries, and 33 were rejected.

The approved 1.1.0 bytes (SHA-256 `54a6f61d…`), `approval.json` and the delivered Folders labels can change only through a versioned successor with a fresh exact-byte approval.

- [x] [Review][Patch] The verifier reads old Folders pin `e2252f29`, which survives only in local reflog entries that expire soon (medium; Decision 1 resolved: **Read via 2236855e**) — `check_source_drift` reads `B.surfaces(root, OLD_PIN)` and the generated client at `OLD_PIN` on every verifier and test run (`verify_amendment.py:196`, `:199`).
  - `e2252f29` is in no ref of `references/Hexalith.Folders`, is absent from the owner checkout, and GitHub returns 422 "No commit found".
  - Only four HEAD/main reflog entries from 2026-10-16 retain it. Unreachable entries expire after 30 days by default (about 2026-11-15), and a later gc can prune the object.
  - Once it is pruned, both completion verifiers and all 36 tests fail permanently. They already cannot run in any fresh clone.
  - `e2252f29` is a single commit on top of the published `2236855e`, which is on GitHub and an ancestor of the `7eab70e9` gitlink. It only deletes `.mcp.json` and `.vscode/mcp.json`, so every `src/` byte the verifier reads is identical at `2236855e`.
  - Fix: record the `e2252f29:src` tree id in the builder constants while the object still exists. Read the old-pin sources at the published `2236855e`, and require its `src` tree id to equal the recorded id (and `e2252f29`'s, when present). Add a guard-removal test. Approved bytes stay unchanged.
  - (E1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:196]
- [x] [Review][Defer] The K12 rationale on M01/M04/L24/L25 contradicts the adopted outcome next to it (low; approved bytes; Decision 2 resolved: **Fold into K12 successor**) — The four rows show `K01` / `decorated-gateway-contract`, but their rationale says "adopted confidential UI only conflicts with 5.12 owner decoration". Inventory `:42` repeats the claim for all ten entries.
  - These rows are deferred only because their target C10 is K12-restricted (AD-23 `:157`). `disposition()` gives every K12 key one shared string (`build_candidate.py:240`).
  - Epic 6 reads these rows when it resolves the K12 gap.
  - (B1, A4) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:99] — deferred: correcting approved bytes needs a new version, a new exact-byte approval and a PS10/PS11 relabel. Epic 6 cannot catalog Folders until the K12 successor exists, so that successor carries the fix and may also carry the rejected cosmetic items. Tracked in the ledger under "code review of spec-5-8".
- [x] [Review][Defer] The deferred K12 rows carry a full replace-style "Exact replacement" (low; approved bytes; Decision 3 resolved: **Fold into K12 successor**) — M01/M02/M04/M13/L10/L24–L26/C01/C10 are `defer / exclude`, yet each shows "C10: `…MutateFiles`; owner eligible; wire …; SubmitCommandRequest(…)".
  - Other deferred rows say "no decorated replacement" or "None; named prerequisite remains open". `replacement()` checks eligibility but not K12 membership.
  - The Exact replacement column can therefore read as an approved replacement for exactly the operations that Epic 6 is told not to catalog.
  - (A3) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:162] — deferred: same reason as Decision 2. Tracked in the same ledger section.
- [x] [Review][Defer] The file-mutation drift leaves out that the fence fields are now required and credits `ownerFileId` to the add/change rows (low; approved bytes; Decision 4 resolved: **Fold into K12 successor**) — The drift cells on M01/M04/M13/L24–L26/C10 say only "gains ownerFileId/expectedFileVersion/expectedLockFence".
  - At `7eab70e9` both fences are `Required = Newtonsoft.Json.Required.Always` (`HexalithFoldersClient.g.cs:11711`, `:11717`), and the legacy `add-file`/`change-file` tools take them as non-optional `long` parameters. The Code Map says "now require".
  - `ownerFileId` is reachable from the legacy tools only through the `remove-file` `RemoveFileRequest` JSON body. `add-file`/`change-file` never expose it.
  - (A1) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:99] — deferred: same reason as Decision 2. Tracked in the same ledger section.
- [x] [Review][Patch] The completion gate's published-artifact binding has no refusal test — Replacing the guard at `verify_labels.py:89` with `True` still passes all 36 tests. Both test fixtures fake every root `git show`.
  - On an isolated copy of the real packet with `inventoryRevision=85a5437`, the real code fails, while the code with the guard removed prints the PASS for integrated delivery.
  - Add `LabelTests` cases against real graph revisions: a revision older than the inventory, and `cab549c`, which holds the pending receipt. Assert the exact `(1, '', 'FAIL: …\n')` streams.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:641]
- [x] [Review][Patch] The Folders delivery bindings have no refusal tests — Disabling the integrated README byte check (`verify_labels.py:80`), the owning-origin check (`:57`) or the commit byte-hash check (`:83`) still passes all 36 tests.
  - Real `583d3d49`, which is README-only, on `origin/main` and still cites 1.0.0, passes once `:80` is disabled.
  - Add real-graph cases for `583d3d49` as the integration, a fork `origin`, and a tampered `commitSha256`, each with exact streams.
  - (V2) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:695]
- [x] [Review][Patch] The completion trigger from integrated labels and the builder's delivered-label refusal are untested — Removing `verify_amendment.py:299` (`labels.state == 'integrated'` forces completion) or `build_candidate.py:542` (refuse to rebuild after integrated labels) still passes all 36 tests.
  - `:299` is the only approval gate on this path, because `owner_checked=True` makes `verify_labels.verify` skip its own check.
  - Add a `V` entrypoint case with a pending receipt, integrated labels and spec/sprint not done, expecting the exact approval FAIL. Add a builder case expecting the refusal with no writes.
  - (V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:299]
- [x] [Review][Patch] The McpCli route evidence is read from the mutable working tree — `verify_amendment.py:186` uses `(root / 'src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs').read_text()`, while every other authority comes from committed objects.
  - `verification.md:82` claims "Every source read uses committed Git objects".
  - A later Epic 6 refactor of request construction would fail Story 5.8's completion gate for reasons unrelated to it. An uncommitted edit changes the verifier's result.
  - Read the file with `git show BASELINE:` (`a92a296` line 251 is the cited `SubmitCommandRequest`) and keep the claim true.
  - (B4, E13, E21) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:186]
- [x] [Review][Patch] The evidence claims to prove that `expectedFileVersion`/`expectedLockFence` are required, but only checks that they exist — `verification.md:136-137` says the both-pin checks prove "required expectedFileVersion/expectedLockFence".
  - `check_source_drift` checks only that `JsonProperty("<prop>"` is absent at the old pin and present at the new one. Only `ownerFileId` gets a required-mode assertion.
  - Assert `Required = Newtonsoft.Json.Required.Always` for both fences in the new-pin class block, and add a guard-removal and corruption test.
  - (E20, A2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:204]
- [x] [Review][Patch] The new K12 ledger entry has wrong anchors and stale status — AD-23 `:36` should be `:38` (restriction precedence), and `:155` should be `:157` (the C10 add/change-plus-removal variant). The inventory's `:39` should be `:40` (the IDs) and `:42`–`:43` (the catalog hold).
  - The status still says "neither decoration nor this pending candidate overrides AD-23", but 1.1.0 is approved and published at `f3c8f5f`.
  - (B2, E16, A5) [_bmad-output/implementation-artifacts/deferred-work.md:1049]
- [x] [Review][Patch] Some current-state wording still describes the pre-delivery state — `verification.md:19-24` says "All 31 tests passed …" as current fact, which conflicts with the final 36-test record.
  - `verification.md:150` labels the 1.1.0 hash "pending candidate", and `:158-159` says "The pending receipt names the Folders roles it must cover".
  - The new `.gitattributes` comment says "pending receipts".
  - Mark these as historical or update them to the approved/integrated state.
  - (B15) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:21]
- [x] [Review][Patch] `verification.md` says the 1.1.0 hash is enforced against the baseline commit — The table header at `:141-142` says the hashes are "also enforced against the baseline commit", and the table includes Folders 1.1.0.
  - 1.1.0 is not in `B.AUTHORITIES` and does not exist at `a92a296`. Deterministic regeneration and the receipt check it, not the baseline.
  - Split the row out, or state what actually checks it.
  - (E22) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:141]

**Rejected (33):**
- B3 low: the hard-coded prose anchors and the ancestry sentence resolve at immutable pins, and the approved hash freezes the builder output. They cannot drift, and checking them would add guards.
- B5/E19 low: the `blob/main` link uses an immutable, versioned filename and carries the exact SHA-256, and it follows the technical 1.0.3 citation convention approved in 5.7. Fixing it needs another owner-repo delivery.
- B6/E11 low: the 5.7 register input is immutable and hash-chained. The delivered PS10/PS11 text cites 1.1.0, and `README.md` bytes are verified exactly, so the stale-citation case cannot occur.
- B7 false: the approval guards are tested through fixtures (`owner approval lacks identity` and `lacks required covered` are asserted). Because the spec is done, damage to the real `approval.json` fails the default verifier entrypoint.
- B8/E2/E3 low: build review 1 already rejected the absolute owner checkout (B1) for this documentary packet. Ancestry against `origin/main` is backed by retained `ls-remote` readbacks (D3). Live remote checks would add network state.
- B9/E15/A6 low: the real receipt's `rolesCovered` equals `requiredApprovalRoles` exactly. Amendment owners name who must close each gap, not approvers, and no gate depends on mapping them. Changing the policy wording means changing receipt bytes.
- B10 false: the receipt's `artifacts` and `amendment.toSha256` bind the 1.1.0 hash, and `check_approval` requires them to equal the recomputed hashes.
- B11/A9 low: the seven diagnostic rows repeat one anchor (cosmetic, approved bytes). The CLR-type part is false, because the column heading admits "undecorated roadmap candidate" names.
- B12 low: the A2 sentence at `:28` is broken (cosmetic, approved bytes). The K12 successor can carry the fix.
- B13 false: the 5.12 record (`declarations.md:155`) declares the loss under the joint "V04/V05" decision. V05 is still deferred for staging, which is consistent with that.
- B14 low: V04's withdrawal is permitted by AD-23 `:152-153`, and only the citation is missing (approved bytes). The K12 successor can carry it.
- B16 low: the duplicated replacement listing in the V rows is a readability issue only (approved bytes). The K12 successor can carry the fix.
- E4 false: completion already requires `origin/main` for ancestry, so the drift read cannot change the outcome. Failing loudly when the remote branch is missing is correct.
- E5 false: every `next()` lookup runs over hash-chained or immutable inputs (the 5.7 register, the AD-23 map, PS10/PS11 coverage checked first), so a miss cannot be reached.
- E6 low: the builder refuses the approved packet, so it cannot run now. A transactional write would add complexity.
- E7 low: the recorded run used `-B -I`, not `-O`. Changing the helper would desynchronize its retained captures.
- E8 low: rerunning the helper intentionally regenerates its captures, and Git shows the change.
- E9/E10 false: the pinned declaration table has 48 unique IDs (counted), and the MCP resources are unique at the immutable pin.
- E12 false: neither pin has a class whose name begins with `FileMutationRequest`, `FileMetadataItem` or `LockLeaseMetadata` (checked with `grep`).
- E14 low: the tests deliberately load helpers from isolated `--root` views. Ordinary runs use the real root.
- E17 low: "Above inclusive 1048576 is invalid" is ambiguous wording (cosmetic, approved bytes). The K12 successor can carry the fix.
- E18 low: `README.patch` is a byte-bound record, verified by equality and never applied. The delivery is complete.
- E23 low: commit subjects already published on `main` cannot be changed without rewriting history, and they are outside the reviewed diff.
- A7 low: V09 points to "their affected rows in the 5.12 source table" (`:67`), so the rows are referenced (approved bytes). The K12 successor can carry the full list.
- A8 low: G4/G5/V05 have new-pin anchors, and the verifier checks the premises (`verify_amendment.py:211-218`). Only the source-line citations are missing (approved bytes). The K12 successor can carry them.

Code review pass 2 (bmad-code-review, 2026-11-14). It ran after `edd15cf` applied the pass-1 patches and the resumed build review's five patch groups.

**Scope:** the deliverables again, 3,720 diff lines in 13 files. The range is `a92a296..HEAD` at `edd15cf`, over the pass-1 file set plus the Folders label commit `db40bda8`.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 33 findings: 22 survive in 13 entries (10 patch, 3 defer), and 11 were rejected.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged. The three defers follow pass-1 Decision 2: fold approved-byte defects into the K12 successor.

- [x] [Review][Patch] The published-graph fixture reads mutable state, so the retained lifecycle proof now fails and a later Folders relabel will break four tests (medium)
  - `published_graph_fixture` reads the register from the working-tree `labels.json` and copies the working-tree `approval.json` (`test_verify_amendment.py:795-796`).
  - It also points the fixture's `origin/main` at the owner checkout's moving `origin/main` (`:806`).
  - I reran `delivery/lifecycle-proof.py` with its delivery directory redirected to a scratch folder. It now reports `Ran 50 tests … FAILED (failures=5)`: all five `test_real_publication_*` and `test_real_delivery_*` cases fail.
    - In the synthetic lifecycle register, the integration commit is `LABEL_PIN` and the approval is synthetic, so the guard-removal runs never reach PASS.
    - The retained `delivery/lifecycle-integrated.*` captures still show the 36-test pass from before the patches. `review-final-20261114/commands.json` never reran the helper.
  - `published_guard_control` asserts empty stderr. But `verify_labels.py:97-98` prints a `reported:` line whenever the current `origin/main` compatibility section differs from the delivered one.
    - Folders `origin/main` has already moved to `b915d3ec`; its README is unchanged so far.
    - The planned K12-successor relabel of PS10/PS11 will make the four guard-control tests fail.
  - Fix:
    - Read the register and approval from their published commits with `git show`, and set the fixture's `refs/remotes/origin/main` to the delivery commit `db40bda8`.
    - Rerun the lifecycle proof into a new task-owned packet and record its exact streams.
  - (E1, B8) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:795]
- [x] [Review][Patch] The duplicate workflow-status guard has no test (medium) — `completion_requested` rejects a second status line (`verify_amendment.py:266`). Without that check, a second `done` line silently disables the done trigger at `:267`.
  - The two "duplicate workflow statuses" tests assert the test-only helper's `fixture requires one workflow status` error (`test_verify_amendment.py:67-71`), not the verifier's.
  - The V layer deleted `:266` in an isolated copy. Both `verify_amendment.py` and `verify_labels.py` then exit 0 with the pending PASS on a duplicated spec or sprint status, and all 50 tests still pass.
  - Fix:
    - For both the spec key and the sprint key, add a `workspace_view()` case that appends a second status line. Assert `(1, '', 'FAIL: duplicate workflow status …\n')` from both entrypoints through `fixture_process`.
    - Add a deletion control like `test_real_verifier_calls_source_drift_guard_and_deletion_control`.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:266]
- [x] [Review][Patch] Label-register and inventory-verifier guards have no failing-input tests or removal controls (medium) — The test file contains none of these guards' messages, so disabling any one of them leaves all 50 tests passing.
  - Label guards, demonstrated by the V layer on the real integrated register: with only the named `require` disabled, each tampered input returns `(0, 'PASS: … integrated delivery verified\n', '')`.
    - `verify_labels.py:78`, canonical integrated label commit: a 12-character `db40bda8a107` resolves.
    - `:39`, register schema: `schemaVersion = '9.9.9'`.
    - `:54`, repository/base: `baseRevision = '0'*40` or a fork URL.
    - `:61`, README hashes: `readme.beforeSha256 = '0'*64`.
    - `:62`, README-only patch: an appended `src/Other.cs` hunk with a matching `sha256`.
    - `:72`, retention semantics: no test either.
  - Inventory-verifier guards (A layer):
    - Some have mutable inputs, and removing them only changes the diagnostic, because the receipt hash chain and `:293` still reject: `:116` legacy identity, `:119` target-disposition inheritance, `:276` preserved authority (AC1) and `:293` candidate prose.
    - The others have pinned inputs: `:145-147` set checks, `:164-166` registration and module, `:172` no decorated target, `:203` surface drift, `:218-223` premises and `:280` AD-23 adoption.
  - Fix:
    - Add exact-stream refusal cases with guard-removal controls for each guard.
    - For the label cases, use `invoke_register`/`reject` and write the changed patch file into `self.root`.
    - For the pinned premises, patch `B.source`, as `test_required_fence_attributes_and_guard_removal` does.
    - CLAUDE.md requires a removal-sensitive test for every new guard.
  - (V2, V3, A1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:78]
- [x] [Review][Patch] The lifecycle proof's "real inputs unchanged" claim is a literal, not the checked comparison (low) — `delivery/lifecycle-proof.py:68` writes `'realInputsUnchanged': True`, and the only check is the `assert` at `:64`.
  - Deleting `:64` leaves `test_lifecycle_proof_binds_local_captures_and_replay` green, because it asserts the constant (`test_verify_amendment.py:203`). Under `python -O` the `assert` is stripped, so the field stays `True` even if the real bytes changed.
  - Fix:
    - Compute the field from `before == after` and raise an exception instead of using `assert`.
    - Add a negative control that changes a protected path's second snapshot, and assert the failure with no summary written.
  - (V4, E2) [_bmad-output/implementation-artifacts/evidence/story-5-8/delivery/lifecycle-proof.py:64]
- [x] [Review][Patch] Three 5.8 ledger anchors point at the wrong builder lines (low) — `deferred-work.md:1057`, `:1062` and `:1067` cite `build_candidate.py:241`, `:266` and `:304`.
  - `edd15cf` added four lines, so these now land on a blank line, the R01/R02 gaps line and `row_name`.
  - The targets are now `:245` (the shared K12 string), `:270` (`replacement()`) and `:308` (`drift()`). The newer SDK entry already cites `:308`.
  - (B1, E8, A3) [_bmad-output/implementation-artifacts/deferred-work.md:1057]
- [x] [Review][Patch] The two resumed-build-review deferrals sit under the pass-1 code-review heading (low) — The SDK end-anchor and redirect entries (`deferred-work.md:1068-1077`) say "identified during resumed build review on 2026-11-14". They are filed under `## Deferred from: code review of spec-5-8… (2026-11-13)`.
  - Their delivery vehicle, "next versioned Folders successor", also reads differently from the neighbouring entries' "K12 reconciliation successor".
  - Fix: give them their own source/date heading, and name the K12 reconciliation successor as the vehicle. Epic 6 cannot catalog Folders before it exists, so that successor is the next Folders version.
  - (B2, A4) [_bmad-output/implementation-artifacts/deferred-work.md:1068]
- [x] [Review][Patch] The SDK end-anchor ledger entry cites 2 of the 23 changed files (low) — The entry frames the change as client-SDK tightening and cites only `Oq2RequestValidation.cs:13` and `Oq2WireObjectConverter.cs:16`.
  - Between `2236855e` and `7eab70e9`, `\z` anchors were added in 23 `src` files (none at `2236855e`). They include server and domain validators the legacy heads reach: `FolderCommandValidator`, `WorkspacePathPolicyValidator`, `StreamNameSegment`, `OrganizationAclCommandValidator`, `OrganizationProviderBindingCommandValidator`, and the provider-readiness and diagnostics query handlers.
  - The successor's "determine affected rows" work would start from an incomplete premise. Fix: extend the summary and evidence to the server and domain validators.
  - (B3) [_bmad-output/implementation-artifacts/deferred-work.md:1069]
- [x] [Review][Patch] `verification.md` still says no commit or push happened (low) — `verification.md:63-65` says "No commit or push was performed", but that text was committed in `edd15cf`, which equals `origin/main`. The title still says "(2026-11-13)" above the 2026-11-14 current-state section.
  - The commit carries the user's authorship and no agent attribution, so the frozen "Never commit" rule (which binds the agent) is not shown to be violated. Only the current-state wording is stale.
  - Fix: say that the build session performed no commit and that the user later committed the work as `edd15cf`, and date the title.
  - (B9, A5) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:64]
- [x] [Review][Patch] The preserved-authority hash table lists 4 of the 8 bound authorities (low) — The table under "Preserved authority hashes, enforced against the baseline commit and bound by approval.json" omits four authorities that `B.AUTHORITIES` (`build_candidate.py:48-51`) pins and `approval.json` binds.
  - The missing four are story-5-2 `approval.json` and `main-integration.json`, and story-5-7 `approval.json` and `labels.json`.
  - Fix: add the four rows.
  - (B10) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:208]
- [x] [Review][Patch] Test fixtures compare unresolved temp paths with the verifiers' resolved roots (low) — Three fixtures use `root = Path(temp)` (`test_verify_amendment.py:111`, `:649`, `:799`), while `verify_amendment.verify` and `verify_labels.verify` call `Path(root).resolve()`.
  - Patched reads such as `path == self.root/B.E/'labels.json'` (`:735`) therefore miss under a symlinked `TMPDIR`, for example macOS `/private/var`.
  - Fix: resolve each temp root (`Path(temp).resolve()`).
  - (E6) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:111]
- [x] [Review][Defer] Most M/L rows claim "unchanged … existing semantics retained", backed only by name-set checks (medium; approved bytes) — 96 rows say `unchanged: … existing semantics retained`.
  - `check_source_drift` compares only tool, resource and leaf name sets plus six generated-model properties. `check_drift` compares cells with the builder's own `drift()` text.
  - Between `2236855e` and `7eab70e9`, 28 legacy-head and AdapterCore files changed, for example:
    - `CommandPipeline`, `CommandOptions`, `FileCommand` and `CredentialResolver` (CLI);
    - `ToolPipeline`, `RequestBody`, `FileTools` and `McpCredentialResolver` (MCP);
    - `RequestBodyParser`, `MutationSourcing`, `QuerySourcing`, `SafeBearerTokenHandler` and `LoopbackBypassProxy` (shared AdapterCore).
  - The SDK end-anchor and redirect omissions (`deferred-work.md:1068`, `:1073`) are two instances. No ledger entry covers the remaining unaudited legacy-head drift.
  - A retirement or parity decision that takes "existing semantics retained" at face value would miss unrecorded behavior differences, which the epic says block retirement.
  - The A-layer point that the spec claims all acceptance conditions are satisfied would require editing this spec, so that part is rejected.
  - (B7, A2) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:113] — deferred: approved bytes. Correcting them needs a new version, exact-byte approval and a PS10/PS11 relabel. Per pass-1 Decision 2 the K12 successor carries a per-surface semantic drift audit, and its verifier should compare tool parameters and CLI options between the pins. Ledger: "code review pass 2 of spec-5-8".
- [x] [Review][Defer] The approved 1.1.0 bytes still describe themselves as pending (low; approved bytes) — The metadata says `status: pending` and `approval_ref: '#a2-amendment-approval-pending'`, and the A2 section says "Until then this is a pending proposal". Every Approval cell links `#a2-amendment-approval-pending`.
  - The delivered Folders README sends readers straight to this file.
  - The 5.7 code review tracked the same defect for Admin 1.0.2 and technical 1.0.3 (`deferred-work.md:1037`). No Folders entry exists.
  - (B4) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:3] — deferred: approved bytes. The K12 successor should state approved status and cite `evidence/story-5-8/approval.json`. Ledger: "code review pass 2 of spec-5-8".
- [x] [Review][Defer] Query-target replace rows attribute G1/G2 to Folders Story 5.14 (low; approved bytes) — `disposition()` emits `G1/G2/G4/G5 / Story 5.14` for every Query-target `replace` row (`build_candidate.py:259`). That is 114 occurrences in the inventory, for example M15 and Q16.
  - In this document "gap / Story" names the owning story (as in `G6 / Story 5.10`). The G table says G1 is Folders 5.12 (done) and G2 is Folders 5.13.
  - The Command variant, `G1/G2/G3/G5; command-payload-translation / Story 5.13`, is ambiguous in the same way.
  - Epic 6 planning could read G2 as closing with 5.14.
  - (A6) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:113] — deferred: approved bytes. The K12 successor should give each gap its own story. Ledger: "code review pass 2 of spec-5-8".

**Rejected (11):**
- B5 low: bare story numbers in the approved bytes (Folders 5.10/5.12/5.13/5.14 next to McpCli 5.11). The G table names "Folders Story" for each gap, so readers can resolve them. This is cosmetic, in approved bytes, and the K12 successor can qualify them.
- B6 low: the verifier "checks determinism, not correctness". By design it pairs builder derivation with independent checks at the pin: accounting, decorated type/wire/domain/aggregate/projection, resolvable anchors, G-story status and both-pin model fields. The semantic defects it missed are tracked for the successor. Independent rules for them would fail the approved bytes now.
- B11 low: `git diff --check` without a revision, plus the packet-wide whitespace exemption. `git diff --check a92a296 HEAD` is clean, and no packet script, JSON, `verification.md` or `README.patch` has trailing whitespace or lacks a final newline. The exemption is the repository convention for scanned packets (5.7 pass-3 B16).
- B12 low: free-form `approvedOn` dates and no ordering check. The receipts are immutable, both record `2026-11-13`, and a fix would add guards.
- B13 low: the N01 anchor is the doc-comment line `:16` instead of `MapFolderPermissionMaintenance(` at `:17`. The anchor resolves to the adjacent non-blank line of the right member. This is cosmetic, in approved bytes, and the K12 successor can use exact declaration needles.
- B14 low: the Epic 6 catalog hold exists only in prose. Enrollment needs an approved coverage inventory under `tools/inventory-coverage/v1/`, and Story 5.12's gate fails cataloged excluded operations. The hold is tracked at `deferred-work.md:1045`. A Folders-specific refusal in production gates is forbidden by the zero-module-specific rule and this story's Never list.
- E3 low: the lifecycle proof's default delivery folder overwrites retained captures on rerun. Settled in pass 1 (E8): a rerun regenerates captures intentionally and Git shows the change. A transactional write adds complexity.
- E4 false: a hard FAIL when the owner checkout lacks `origin/main` or a README. Completion requires `origin/main` for ancestry (`verify_labels.py:81`), so failing loudly is correct (pass-1 E4). No Folders revision without `README.md` has been shown.
- E5 low: the executed 5.2 and 5.7 helpers are not pinned to the baseline. Both are immutable evidence of earlier stories, their hashes are bound in `review-final-20261114/commands.json`, and a pin would add a guard.
- E7 low: the exact git `fatal:` text is locale-dependent. The recorded workspace runs `C.UTF-8` without git translations. Forcing `LC_ALL=C` would add an environment parameter to the shared builder's `git()` helper, and the exact-stream assertion is the repository rule.
- V5 low: completion does not compare `labels.json` or the README patch with a published copy. Every structural field is checked against the builder output and the owner graph (`verify_labels.py:54-83`), so only the free-text delivery authorization is unpinned. The integrated register was not yet on `inventoryRevision`, so a fix needs a new revision binding and guard.

Code review pass 3 (bmad-code-review, 2026-11-14). It ran after `733fc71` applied the pass-2 patches and the resumed pass-2 build review's four patch groups.

**Scope:** the deliverables again, 4,063 diff lines in 13 files. The range is `a92a296..HEAD` at `733fc71`, over the pass-2 file set plus the Folders label commit `db40bda8`.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 36 findings: 13 survive in 11 entries (8 patch, 3 defer), and 23 were rejected.
- The root volume was 100% full during the run. The V layer therefore reports its gaps from code reading and test-message searches, not mutation runs.
- The A layer reran all 65 tests, both completion gates and AD-23, and all passed.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged. The three defers follow pass-1 Decision 2.

- [x] [Review][Patch] The approval-decision and label-state guards have no tests, and the label verifier's integrated-state trigger is untested standalone (medium) — The guards are `verify_amendment.py:234` (`unknown approval decision`), `verify_labels.py:40` (`invalid label register state`) and the `register.get('state') == 'integrated'` trigger at `verify_labels.py:41`.
  - The test file contains neither message. Every integrated-register label test passes `--approved-completion` or patches `verify_owner_packet` out. `test_integrated_labels_force_owner_approval_without_done_status` covers only the inventory verifier's trigger (`verify_amendment.py:309`).
  - The A layer demonstrated on an isolated pending copy, with the guard removed:
    - `decision: "rejected"` returns `(0, 'PASS: … owner decision: rejected; candidate only …')`;
    - `state: "withdrawn"` returns the pending label PASS.
  - Without `:41`, an integrated register with pending approval and a non-done workflow takes the pending branch's success line.
  - Fix: add exact-stream refusal cases with guard-removal controls for:
    - an unknown decision;
    - an unknown register state;
    - a standalone `verify_labels.py` run with only `state='integrated'`, expecting `FAIL: completion requires exact-byte owner approval and covered Folders roles`, plus a trigger-removal control.
  - (A1, V2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:40]
- [x] [Review][Patch] The completion check that the approved bytes are still on `origin/main` has no test (medium) — `verify_labels.py:89` requires the bytes at both `inventoryRevision` and `origin/main` to equal the local inventory and receipt.
  - Every test that reaches `:89` either returns the local bytes for both reads (`test_completion_chain_and_exact_delivery_bytes`, `existing_graph_fixture`) or fails on the first condition (`85a5437`, `cab549c`).
  - Both conditions share one message, so `published_guard_control` cannot tell them apart.
  - Deleting `and B.sha(B.git(root,'show',f'origin/main:{path}')) == digest` leaves every test passing. Completion would then accept a `main` that later rewrote or removed the approved inventory or receipt.
  - Fix:
    - Add an `existing_graph_fixture` variant whose `committed` returns changed bytes only for `('show','origin/main:'+path)`.
    - Cover both paths and assert the exact `FAIL: <path>: published artifact differs from owner-approved bytes` stream.
    - Add a removal control for that half of the condition.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:89]
- [x] [Review][Patch] Thirteen backstopped row, anchor, metadata and label-artifact guards have no removal control (low) — No test contains the message of any of these guards:
  - `verify_amendment.py`: `:91` (amendment columns), `:111`–`:113` (legacy/amendment disposition, coverage and combined), `:131` (anchor path escapes), `:135` (source anchor), `:246` (frontmatter) and `:252` (damaged or duplicate metadata);
  - `verify_labels.py`: `:28`, `:30` and `:70`.
  - Removing any one leaves all 65 tests passing. A full run still refuses the damage later, so nothing wrong is accepted; only the named diagnostic is lost. The later checks are the candidate-bytes check at `verify_amendment.py:295`, the receipt hash chain, or the label byte comparisons at `verify_labels.py:61`, `:62` and `:68`.
  - The A layer demonstrated three cases passing `check_rows` once the matching guard is removed: M03 `Coverage=exclude`, M03 `Disposition=defer` and V07 `defer / include`.
  - The frozen matrix asks for actionable diagnostics, and CLAUDE.md requires a removal-sensitive test for every guard.
  - Fix: add one row per guard to the existing `guard()` tables and the `LabelTests.guard` helper, as pass 2 did for `:116`, `:119`, `:276` and `:293`.
  - (A3, V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:111]
- [x] [Review][Patch] The lifecycle proof's post-child workflow check accepts a child that reverts one of the two statuses, and has no test (low) — `delivery/lifecycle-proof.py:67` calls `completion_requested(fixture, False)`. That returns true when either the spec or the sprint entry is `done` (`verify_amendment.py:269`).
  - The summary still claims `sourceFixture: 'approved / integrated / spec done / sprint done'` (`:75`).
  - No test contains `synthetic lifecycle workflow changed during child run`.
  - Fix:
    - Snapshot the fixture spec and sprint bytes after `workflow_status`, and require them unchanged after the child, as `:65` already does for the receipt and labels.
    - Add a child that rewrites only the sprint status, and assert the refusal and that no summary is written.
  - (V other) [_bmad-output/implementation-artifacts/evidence/story-5-8/delivery/lifecycle-proof.py:67]
- [x] [Review][Patch] The lifecycle proof writes its stream sidecars before its integrity checks (low) — `delivery/lifecycle-proof.py:62` writes `lifecycle-integrated.{stdout,stderr}.txt` before the checks at `:65`–`:72`.
  - A refusal therefore overwrites the sidecars but leaves the old `lifecycle-integrated.json`, whose `sha256` values no longer match them. With the default delivery folder, those are the retained historical captures.
  - The two negative tests assert only that the JSON summary is absent: `test_lifecycle_proof_rejects_changed_real_inputs_without_summary` and `test_lifecycle_proof_rejects_child_label_mutation_under_optimization`.
  - Fix: compute the capture hashes after the child, but write the sidecars only after every check passes. Make both negative tests assert an empty delivery folder.
  - (E3) [_bmad-output/implementation-artifacts/evidence/story-5-8/delivery/lifecycle-proof.py:62]
- [x] [Review][Patch] Five text reads use the locale encoding (low) — `verify_amendment.py:265`, `:285` (twice) and `:286`, and `build_candidate.py:357` and `:512`, call `read_text()` without an encoding.
  - `-I` ignores `PYTHONUTF8`. Under a non-UTF-8 locale such as `LANG=en_US.ISO-8859-1`, the en dashes in both inventories mis-decode and the verifier fails the approved bytes.
  - `source()` already decodes Git output as UTF-8, and the Story 5.2 verifier passes `encoding="utf-8"`.
  - Fix: pass `encoding='utf-8'` at each of these calls.
  - (E1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:285]
- [x] [Review][Patch] Two tests resolve 7-character commit abbreviations (low) — `test_verify_amendment.py:1041` and `:1048` run `rev-parse` on `85a5437^{commit}` and `cab549c^{commit}`. A later commit with the same prefix would make them ambiguous.
  - `verification.md:31-32` already records the full SHAs.
  - Fix: use the full SHAs.
  - (B10) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:1041]
- [x] [Review][Patch] The reproduction prerequisites omit the parent commits the graph tests read (low) — `existing_graph_fixture` resolves McpCli `HEAD^` and the owner's `LABEL_PIN^` and `LABEL_PIN^^` (`test_verify_amendment.py:1110`–`:1113`).
  - `verification.md:29-33` lists only `85a5437`, `cab549c` and `c3bd5b9` as additional test objects, so a shallow clone fails with a git error.
  - Fix: list those parent commits in the prerequisites, and state that the McpCli tests read the current `HEAD`. Do not add skip branches.
  - (E9) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:30]
- [x] [Review][Defer] The 1.1.0 G2 gap drops three 1.0.0 gate requirements (medium; approved bytes) — 1.0.0 G2 (`folders-migration-inventory-v1.md:88`) requires:
  - content/search egress policy;
  - "Envelope tenant/actor are comparison inputs, never self-authenticating authority";
  - "Prove denied cross-tenant reads/writes disclose no protected data and cause no mutation".
  - 1.1.0 G2 (`:89`, from `build_candidate.py:54`) keeps only "… deny-before-access and zero unauthorized effects remain unproved".
  - The pinned 5.12 record's G2/G3 still names "envelope comparison" (`docs/contract/mcpcli-folders-operation-declarations.md:167-168`).
  - Seven M rows still cite G2 for "path/egress policy" (`:119`, `:120`, `:139`, `:142`, `:144`–`:146`).
  - G2's Drift cell says "unchanged … existing semantics retained", and no decision records the narrowing.
  - Folders 5.13 or Epic 6 could therefore close G2 against the narrower text without proving egress, envelope comparison or non-disclosure on denial.
  - (A2) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:89] — deferred: approved bytes. Per pass-1 Decision 2, the K12 successor restores the three requirements. Ledger: "code review pass 3 of spec-5-8".
- [x] [Review][Defer] The approved 1.1.0 prose cites only the unpublished predecessor `e2252f29` (low; approved bytes) — `:18` says "Source was refreshed from `e2252f29…`", a commit GitHub cannot resolve.
  - The verifier actually compares the published ancestor `2236855e`, bound to `src` tree `d0f81f0f…`. It appears nowhere in the approved bytes, so a reader of the public repository cannot reproduce the drift baseline.
  - The spec-4-15 ledger entry (`deferred-work.md:682`) tracks the unpublished 1.0.0 pin. 1.1.0 re-pins the source but not the drift-baseline citation.
  - (B12) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:18] — deferred: approved bytes. The K12 successor cites `2236855e` and the recorded tree. Ledger: "code review pass 3 of spec-5-8".
- [x] [Review][Defer] The builder's source-grammar and duplicate guards are never exercised (low) — No test reaches:
  - in `surfaces()`: `build_candidate.py:152` (duplicate MCP tool), `:182` (upload helper link), `:185` (one client call per CLI leaf) and the file-remove grammar;
  - the helper and call guards in `client_operations()`, and `upload_operations()`;
  - the one-section and one-label checks in `compatibility_section()` and `label_candidate()`.
  - `surfaces()` stores resources, and `client_operations()` stores calls, without duplicate checks.
  - Both pins are fixed, so none of these can fire today. They matter when the K12 successor moves the pin, since it is expected to reuse this builder.
  - (V4) [_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:152] — deferred: not reachable at the fixed pins. The K12 successor adds changed-source controls and duplicate checks when it re-pins. Ledger: "code review pass 3 of spec-5-8".

**Rejected (23):**
- B1/E10 low: the delivered PS10/PS11 links use `blob/main`, where 1.0.0 used a commit permalink. This was settled in pass 1 (B5/E19). The versioned filename is immutable, the label carries the exact SHA-256 and the link follows the technical 1.0.3 convention. Changing it needs another owner-repo delivery. The K12 successor's relabel can pin the publication commit at no extra cost.
- B2 false: `label_candidate` reads the hash-chained 5.7 register (`verify_labels.py:45`), whose PS10/PS11 texts contain the 1.0.0 link. The delivered README bytes, which cite 1.1.0, are compared exactly (`:61`, `:80`), so a label that keeps 1.0.0 cannot pass (pass-1 B6/E11).
- B3 low: the receipt check accepts extra roles, unknown keys and free-form dates. The real `rolesCovered` equals `requiredApprovalRoles` exactly. Completion compares the receipt bytes with `inventoryRevision` and `origin/main` (`verify_labels.py:89`), so such changes cannot be edited in. The fix would add guards (pass-1 B9, pass-2 B12).
- B4 low: the receipt omits 5.7's `approvalRequest` and `requiredRolesSource`. The spec requires only the covered roles and the A1 supersession, and the receipt records both. Its `approvalSource` states the question and both replies. Changing it needs a new exact-byte approval; the K12 successor's receipt can follow the 5.7 shape.
- B5/E6 false: every bare `next()` runs over inputs that are checked first. The AD-23 map is a preserved authority compared with the baseline (`verify_amendment.py:278`), and `labels.json` binds the 5.7 register's hash (`verify_labels.py:45`). A miss is unreachable (pass-1 E5).
- B6/V other false: at the immutable pins the declaration table has 48 unique IDs, and the resources and tools are unique (pass-1 E9/E10), so nothing is overwritten. Duplicate checks for a new pin are part of the V4 defer.
- B7 false: the suite is deliberately independent of lifecycle state. The documented gates are the default entrypoints, which run completion because the spec is done and the labels are integrated. Damage to the working-tree receipt fails them, so it does not go unnoticed (pass-1 B7).
- B8 false: the lifecycle proof claims only that the suite is independent of synthetic metadata, and says real completion is verified separately (`lifecycle-proof.py:74`; delivery follow-up D1).
- B9 low: the absolute owner checkout and the lack of CI coverage. Settled in build review 1 (B1) and pass 1 (B8); the path comes from the immutable 5.7 register.
- B11 low: Story 6.1's prerequisites do not mention the K12 hold. Story 5.12's gate fails cataloged excluded operations, so the K12 rows cannot be cataloged, and the ledger tracks the hold (`deferred-work.md:1045`). Editing Epic 6 planning is outside this story (pass-2 B14).
- B13/E7 false: archiving the spec or reindenting the sprint key cannot downgrade the real packet, because `labels.state == 'integrated'` forces completion independently (`verify_amendment.py:309`, `verify_labels.py:41`).
- B14 false: every remaining use of "final" sits under a heading marked Historical, and the pre-approval section says its references are superseded (`verification.md:199-203`).
- A4 low: the 161-entry accounting message does not name the missing ID. A missing entry cannot occur in the immutable approved bytes, and duplicates are already named (`verify_amendment.py:71`). The K12 successor's verifier can report the set differences.
- A5 false: the V04 row itself says "C10 and its rows remain K12 deferred" (`folders-migration-inventory-v1.1.0.md:268`), so it does not present the replacement as reachable.
- A6 false: `verification.md` scopes its claim to "This build session performed no commit or push", which is true, and `audit.json` records head `7fa3df6` as of its capture. The spec part would edit the spec under review.
- E2 false: the label verifier fails hard when the owner checkout lacks `origin/main` or its README. Completion requires `origin/main` for ancestry (`verify_labels.py:81`) (pass-1 E4, pass-2 E4).
- E4 low: rerunning the lifecycle proof with the default delivery folder overwrites the retained captures. Settled in pass 1 (E8) and pass 2 (E3): Git shows the change.
- E5 low: the builder writes non-transactionally. It refuses the approved packet, so it cannot run now (pass-1 E6).
- E8 false: Windows path separators. The register's absolute POSIX owner checkout (`labels.json:20`) already prevents a Windows run.

Erratum to pass 3: the backstopped-guard patch row above says "Thirteen" but names eleven sites (eight in `verify_amendment.py`, three in `verify_labels.py`). `verification.md` and the guard-removal helper correctly say eleven.

Code review pass 4 (bmad-code-review, 2026-11-14). It ran after the resumed pass-3 build applied the eight pass-3 patches and eight build-review patch groups. Those changes are uncommitted on top of `733fc71`.

**Scope:** the deliverables, 4,571 diff lines in 14 files, `a92a296..` working tree. The set is the pass-3 file set plus the new `review-pass3-20261114/guard-removal.py` and the Folders label commit `db40bda8`.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 36 findings: 11 survive in 6 entries (5 patch, 1 defer), and 25 were rejected.
- The V and A layers demonstrated their gaps with guard deletions in isolated `workspace_view(pending=False)` copies. All 77 tests still passed after each deletion, and the real sources stayed unchanged.
- The A layer reran all 77 tests, both completion gates and AD-23, and all passed.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged.

- [x] [Review][Patch] Parts of combined verifier guards have no test (medium) — Each part below can be deleted with all 77 tests still passing:
  - **V1:** the `all(V.nonblank(auth.get(k)) …)` part of the delivery-authorization check (`verify_labels.py:76`). The only refusal case sets `deliveryAuthorization = None`, so a `{}` or blank-`exactWords` authorization would pass the real completion gate.
  - **V2:** the `deliveryAuthorization` and `integration` parts of the pending no-false-delivery guard (`verify_labels.py:91`). Only `inventoryRevision` is tested.
  - **V3:** the `surface` and `repository` parts of the row binding (`verify_labels.py:67`). In completion this is the only check on a row's surface, so a label attached to the wrong legacy surface would pass both verifiers.
  - **A1:**
    - the `after_section` and `before_section` parts at `verify_labels.py:61`. Pending mode accepts a rewritten after-section, and only `:80` catches it in completion;
    - the `baselineCommit` and `sourceRevision` parts at `verify_amendment.py:228`;
    - the `rolesPolicy` part at `verify_amendment.py:232`.
  - The published-bytes check at `verify_labels.py:89` still protects the real receipt, but not the register, the rows or the authorization.
  - Fix: add exact-stream refusal cases for each part, with removal controls that disable only that part. Use the half-removal pattern of `test_completion_rejects_rewritten_published_artifacts_and_half_removal`, and extend `test_completion_chain_and_exact_delivery_bytes`, `test_register_chain_coverage_hash_citation_and_no_false_delivery` and the approval-receipt guard tables.
  - (V1, V2, V3, A1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:76]
- [x] [Review][Patch] The builder's overwrite refusals are tested only for `approved` and `integrated` (low) — `build_candidate.py:542-543` refuses any decision other than `pending`, and `:547-548` any label state other than the pending one.
  - `test_builder_refuses_approved_packet_before_any_write` uses only `decision='approved'`, and `test_builder_refuses_integrated_labels_before_any_write` only `state='integrated'`.
  - Narrowing either condition to the tested value leaves all 77 tests passing. A recorded rejection or an unknown label state would then be overwritten by a fresh pending packet.
  - Fix: add a `'rejected'` decision subcase and a `'withdrawn'` state subcase, each asserting the exact refusal and no writes.
  - (V4, V5) [_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:542]
- [x] [Review][Patch] Five lifecycle-proof checks have no removal-sensitive test (low) — Removing the approval half of the post-child check (`delivery/lifecycle-proof.py:63`, `after_fixture[0] == approval and`) leaves all six lifecycle tests passing. A child that resets the synthetic approval would then still get a success summary.
  - The four setup checks at `:48-55` (approval, labels, workflow, candidate) appear in no test.
  - Fix: add a child that rewrites only the fixture approval, and a setup failure for each check by patching the helper's `workflow_status` or `write_text`. Assert each exact refusal and an empty delivery folder.
  - (A2) [_bmad-output/implementation-artifacts/evidence/story-5-8/delivery/lifecycle-proof.py:63]
- [x] [Review][Patch] The final closure audit checks fewer protected files than earlier audits, and cannot be regenerated (low) — `review-pass3-final-20261114/audit.json` lists 8 protected artifacts. The pass-2-final and pass-3 audits each list 14.
  - It drops Story 5.2 `approval.json`/`main-integration.json`, Story 5.7 `approval.json`/`labels.json`, and the two `upstream/folders/README.*.section.md` files that `labels.json` binds by hash. `verification.md` nonetheless says the audit "verifies … the protected bytes against `HEAD`".
  - The generating runner was kept only in a session scratchpad.
  - The audit checks exit codes and hash consistency but not stream content, so a `reported:` drift line or a wrong PASS line would pass.
  - The `whitespace` capture's stderr holds two commit-graph warnings that pass 1 avoided with `-c core.commitGraph=false`.
  - Fix:
    - Retain the runner in the packet and restore the 14-entry protected list.
    - Assert the exact expected stdout and stderr of every gate, and run git with `-c core.commitGraph=false`.
    - Regenerate the final packet and correct the `verification.md` claim.
  - (B1, B2) [_bmad-output/implementation-artifacts/evidence/story-5-8/review-pass3-final-20261114/audit.json:1]
- [x] [Review][Patch] The pass-3 builder-guard ledger entry omits untested builder guards (low) — `deferred-work.md:1121` lists the untested builder guards to exercise before a re-pin. It omits:
  - `anchor()`'s `pinned source missing` (`build_candidate.py:121`), which a re-pin hits first;
  - `damaged or duplicate pinned CLI root registrations` (`:166`);
  - `unsupported pinned file CLI registration` and `upload kind` (`:177`, `:179`);
  - `duplicate pinned CLI leaf` (`:188`).
  - Fix: add them to that uncommitted pass-3 entry's summary and evidence.
  - (B5) [_bmad-output/implementation-artifacts/deferred-work.md:1121]
- [x] [Review][Defer] Nothing outside this spec requires the next technical successor to cite Folders 1.1.0 (low) — The Code Map says "The next technical successor cites 1.1.0", and the Never list keeps technical 1.0.3 unchanged.
  - PS10 and PS11 in technical 1.0.3 (`technical-tools-migration-inventory-v1.0.3.md:147-148`) still cite Folders 1.0.0, PS10 at the unpublished `e2252f29`.
  - The only technical-successor ledger entry (`deferred-work.md:1039`) covers its pending self-description, not this re-citation, so Stories 5.9/5.10/5.11 could miss it.
  - (A4) [_bmad-output/implementation-artifacts/technical-tools-migration-inventory-v1.0.3.md:147] — deferred: approved technical bytes stay unchanged under this story's Never list. Ledger: "code review pass 4 of spec-5-8".

**Rejected (25):**
- E1 false: builder delimiter splits at a new pin. The delimiters exist at both immutable pins, and re-pin hardening is the pass-3 builder deferral (resumed pass-3 build E7).
- E2 false: at both `2236855e` and `7eab70e9`, all 49 `[McpServerTool(` attributes match the tool regex (checked with `git grep`), and the leaf set equals 1.0.0's 42 leaves.
- E3 false: bare `next()` StopIteration. Every lookup runs over authorities checked first (pass-1 E5, pass-3 B5/E6).
- E4 false: a missing spec or reindented sprint key cannot downgrade the real packet, because integrated labels force completion (pass-3 B13/E7).
- E5 false: `FileMutationRequest`, `FileMetadataItem` and `LockLeaseMetadata` each exist at both pins (checked), so no block is empty.
- E6 false: a hard FAIL without owner `origin/main` (pass-1/2 E4).
- E7 false: `main(root=…)` with a non-ancestor root. No caller passes a root (resumed pass-3 build E11).
- E8 low: non-transactional builder writes (pass-1 E6).
- E9 false: a missing 1.0.0 link in the prior label. The 5.7 register is hash-chained and the delivered README is compared exactly (pass-3 B2).
- E10 false: pending standalone run after editing the 5.7 register. The real register is integrated, so every run takes completion, which checks the 5.7 authorities against the baseline.
- E11 low: `approvedOn` date validation adds guards on immutable receipts (pass-2 B12, pass-3 B3).
- E12 low: ambiguous anchor needles. Every anchor resolves at the immutable pins. Exact needles are cosmetic in approved bytes, and the K12 successor can adopt them (pass-2 B13).
- E13 low: a localized git message in one test (pass-2 E7).
- E14 false: sidecar writes before `relative_to` (resumed pass-3 build E11).
- B3 low: raw `merge-base` refusal text. The refusal is loud and exact-stream tested, and a named message per exit code adds branches on published revisions.
- B4 low: completion trusts the register's `ownerCheckout`.
  - This corrects pass-2 V5: that field is not compared with the builder output.
  - It still needs a deliberately edited `labels.json`, which Git shows. The checkout's `origin` must still name the owning repository, and every owner byte and ancestry check runs.
  - Pinning it adds a guard and reworks two fixtures. The K12 successor's verifier can bind it.
- B6 false: the K12 hold names only Contracts 1.4.0. Cataloged excluded operations fail the Story 5.12 gate for any Contracts version, and only version differences are report-only.
- B7 low: the spec-4-15 ledger entry still lists Folders. It remains true for the immutable 1.0.0 pin, and Story 5.11 reconciles the re-pin.
- B8 false: the guard-removal run's `commands.json` entry binds all 11 inputs, including `test_verify_amendment.py`. The final audit compared those with the current files.
- B9 low: mixed `--root` helper loading. Only tests pass `--root`, and their copies are byte-identical. A single-tree loader changes the copied-entrypoint deletion controls.
- B10 low: the approved-but-undelivered PASS wording describes a state the published packet has left. It is cosmetic.
- B11 low: N03's class-declaration anchor is cosmetic in approved bytes (pass-2 B13).
- B12 false: the scope was the user's choice. The excluded files are captures and receipts, as in passes 1–3.
- V other false: same as B8.
- A3 low: the pass-3 "Thirteen" miscount. Fixing it would edit the earlier review row, so it gets the erratum note above instead.

Code review pass 5 (bmad-code-review, 2026-11-14). It ran after `3a7ede1` committed the pass-4 patches and the resumed pass-4 build review's four patch groups.

**Scope:** the deliverables, 5,346 diff lines in 15 files, `a92a296..HEAD` at `3a7ede1`. The set is the pass-4 file set plus the new `review-pass4-20261114/verify_packet.py` and the Folders label commit `db40bda8`. Stream captures, secret-scan receipts, `commands.json`, `audit.json` and the `pre-whitespace-capture/sources/` snapshot copies were left out.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 32 findings: 10 survive in 8 entries (8 patch), and 22 were rejected.
- The V layer demonstrated its gaps in isolated `workspace_view(pending=False)` copies. The real sources stayed unchanged.
- The A layer reran both completion gates and AD-23, plus an audit-only replay redirected away from the retained `audit.json`. All passed.
- Before triage, all 94 tests, both default completion gates and AD-23 also passed at `3a7ede1`.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged.

- [x] [Review][Patch] The audit's check that the synthetic lifecycle child ran the full suite has no test (medium) — `verify_packet.py:208-209` requires empty child stdout and checks the child's stderr with `check_tests(…, names, 'lifecycle child')`. These are the only checks behind `lifecycleSuiteTestsRan` (`:239`) and the "94 tests in both ordinary and synthetic lifecycle workspaces" claim (`verification.md:82`).
  - The only lifecycle-child audit case corrupts the summary's stdout `sha256`, so it fails at the binding check first. No test contains `lifecycle child: exact unittest stderr mismatch` or `lifecycle child: exact stdout mismatch`.
  - The V layer replaced the child stderr with a 2-test `OK` stream and rebound the hashes, in an isolated copy. The real audit refused it. With `:209` removed, `audit()` passed and wrote `lifecycleSuiteTestsRan=94`.
  - Fix: add the following cases to `test_packet_audit_rejects_damaged_manifest_and_capture_bindings` or a sibling test that uses `audit_fixture`:
    - a child stderr that ran a subset or skipped tests;
    - a non-empty child stdout.
  - For each case, rebind the summary, helper-stdout and manifest hashes consistently, assert the exact refusal, and add a removal control.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/review-pass4-20261114/verify_packet.py:209]
- [x] [Review][Patch] The symlinked-temp audit accepts a dropped test and records a constant count (low) — `verify_packet.py:195-196` selects the discovered names that contain any `SYMLINK_TESTS` entry, and only requires the selection to be non-empty. `:240` then writes `symlinkTempTestsRan` as `len(SYMLINK_TESTS)`, not the number selected.
  - `audit_fixture` builds its stream with the same derived selection (`test_verify_amendment.py:455`), so no test can disagree with the audit.
  - The V layer renamed one entry to a name absent from the suite and rebuilt a matching 5-test stream in an isolated copy. `audit()` passed and still wrote `symlinkTempTestsRan=6`.
  - A renamed symlinked-`TMPDIR` regression test would therefore silently stop running while the audit still certifies six. Because `-k` matches substrings, an extra test can also be selected without changing the count.
  - Fix: require each `SYMLINK_TESTS` method to be selected exactly once, record `len(selected)`, and add a `PacketAuditTests` refusal case for a missing method, modelled on `test_packet_audit_rejects_changed_frozen_intent_and_missing_matrix_test`.
  - (V2, B8) [_bmad-output/implementation-artifacts/evidence/story-5-8/review-pass4-20261114/verify_packet.py:195]
- [x] [Review][Patch] The builder's symlink-refusal test covers only the upstream patch outputs (low) — `build_candidate.py:569-572` refuses, for all six planned writes, a destination or ancestor under `ROOT` that is a symlink. `test_builder_refuses_output_file_and_parent_symlinks_before_writes` (`test_verify_amendment.py:987`) symlinks only `upstream/folders/README.patch` and its `upstream/folders` parent.
  - The V layer narrowed the guard to `[destination, destination.parent]`, and separately to the upstream outputs only. The test passed both times.
  - With either narrowing, the successor, receipt or label register could again be written through a symlinked file or ancestor. That is the case the pass-4 build review (E1) reproduced.
  - Fix: add two subtests, each asserting no writes and adding a removal control:
    - symlink `B.NEW`, and expect a refusal that names it, the first planned write;
    - symlink the `B.E/'upstream'` grandparent.
  - (V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:987]
- [x] [Review][Patch] `verification.md` again says no commit or push happened (low) — `verification.md:108` says "No commit or push was performed" without the build-session scope that pass 2 (B9/A5) restored.
  - That text is committed in `3a7ede1`, which equals `origin/main`.
  - The pass-3 work was committed as `b22327d`, which `review-pass4-20261114/audit.json` records as `headAtCapture`.
  - Neither commit is named in the packet.
  - Fix: say that the pass-4 build session performed no commit or push, and that the work was later committed as `b22327d` and `3a7ede1`, following the `edd15cf` precedent (`verification.md:353`). Do not assert an authorization that is not recorded.
  - The same wording in this spec's Implementation Notes and triage log is left alone, because this review does not edit the spec under review. The sprint-status comment is refreshed with the status update.
  - (A1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:108]
- [x] [Review][Patch] The reproduction prerequisites omit `-B` for direct suite runs, so a documented run writes bytecode into the scanned packet (low) — `test_verify_amendment.py:19` sets `sys.dont_write_bytecode` only after the importer has already cached the test module.
  - A run of `python3 -I -m unittest discover …` without `-B` therefore writes `evidence/story-5-8/__pycache__/test_verify_amendment.cpython-*.pyc`.
  - The secret scanner refuses binary files, and `verification.md:112` already records one generated-cache refusal.
  - This review's own baseline run without `-B` produced exactly that cache, and the A layer then observed it.
  - The prerequisites (`verification.md:21`) give no interpreter flags. Only the pass-4 runner instructions say `python3 -B -I` (`:60`), and that is also the runner's own suite command (`verify_packet.py:116`).
  - Fix: state in the prerequisites that direct suite and verifier runs use `python3 -B -I`, or that `__pycache__` is removed before scanning. The spec's Verification command is not edited.
  - (A2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:21]
- [x] [Review][Patch] `verification.md` recommends a wrapper that exists only on the recording workstation (low) — `verification.md:102-103` says "Future ad hoc runs can use `run-with-temp python3 -B -I` …; the wrapper supplies and removes private scratch space".
  - `run-with-temp` is `~/.local/bin/run-with-temp`. It is not tracked or described in the repository, so the instruction fails elsewhere.
  - Fix: describe the portable step instead: set `TMPDIR` to a task-owned private directory and remove it afterwards. Alternatively, say that the wrapper is local to the recording workstation.
  - (B10) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:102]
- [x] [Review][Patch] The builder-reuse ledger entry names guard sites without anchors (low) — `deferred-work.md:1121` names the file-remove grammar guards in `surfaces()` and the guards in `upload_operations()` and `client_operations()`.
  - Its evidence (`:1124`) stops at `:188`, `:501-508` and `:519-520`, but CLAUDE.md requires `path:line` anchors for ledger entries.
  - Missing anchors:
    - `build_candidate.py:191`, `:193` and `:196`: file-remove registration and grammar;
    - `:205`: `upload_operations()` grammar;
    - `:223`, `:225` and `:229`: the `client_operations()` upload kind, helper link and call grammar;
    - `:231`: the unchecked store.
  - Fix: add these anchors to the entry's evidence.
  - (B5) [_bmad-output/implementation-artifacts/deferred-work.md:1124]
- [x] [Review][Patch] The builder-reuse ledger entry omits the builder's unverified literal prose anchors (low) — The header and footer prose (`build_candidate.py:439-440`, `:478-483`) emits five literal anchors:
  - `BearerTransportPolicy.cs:12`;
  - `WorkspaceNativeEndpoints.cs:33`;
  - `FoldersModule.cs:3`;
  - `OperationExecutor.cs:251`;
  - `declarations.md:1`.

  Only `Program.cs:61` is content-checked (`verify_amendment.py:163`). The byte-equality check compares against the same literals, so it cannot catch a stale one.
  - `drift_evidence()` (`build_candidate.py:351`) anchors the first `JsonProperty("<field>"` anywhere in the generated client. It checks neither that the hit is unique nor that it falls inside a model block.
  - At `7eab70e9`, every literal resolves to the intended line and each drift field has a single hit (checked). The approved bytes are therefore correct, and pass-1 B3 stands for the fixed pins.
  - But this ledger entry exists for reusing the builder at a new pin. There, these anchors would go stale and still pass.
  - Fix: add both hazards to the entry's summary and evidence. Prose anchors should be derived or resolved with `anchor()`, and each drift hit should be unique and inside the validated model block.
  - (B6, E12) [_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:439]

**Rejected (22):**
- B1 low: the README-only delivery check does not compare the delivery parent's README with the base.
  - The delivered commit `db40bda8` is immutable, and its diff is exactly the two PS10/PS11 lines shown in the reviewed diff, so `verification.md:15` is true of it.
  - Binding the parent would add a guard to a verifier that only ever runs against that commit (pass-2 V5).
- B2 low: the receipt and register schemas are open, and `rolesCovered` is only checked as a superset.
  - Completion binds the receipt bytes to `inventoryRevision` and `origin/main` (`verify_labels.py:89`), and the real `rolesCovered` equals `requiredApprovalRoles`.
  - The register's structural fields are compared with the builder output. No gate reads an extra key (pass-1 B9, pass-2 V5, pass-3 B3).
- B3 low: the approver is not compared with the 5.7 receipt. The receipt is byte-bound to the published revision, its `approvalSource` records the inherited identity, and the comparison would add a guard (pass-3 B3/B4).
- B4 low: the "Exact replacement" route text omits `run.EntityId` and `ProjectionActorType`.
  - The column is a routing summary that equally omits message ID, payload, correlation, extensions and paging. No pinned Folders Query declares a projection actor type.
  - This is in approved bytes, and the K12 successor can list every forwarded field.
- B7 false: the lifecycle proof's synthetic integrated state. The proof claims only that the suite is independent of synthetic lifecycle metadata, and real completion is verified separately (pass-3 B8).
- B9 low: one test asserts Git's English `fatal:` text (pass-2 E7, pass-4 E13).
- B11 low: no story owns the K12 successor, and Story 6.1 omits the hold. Story 5.12's gate fails cataloged excluded operations, and the ledger tracks the hold. Editing Epic 6 planning is outside this story (pass-2 B14, pass-3 B11).
- E1 false: the audit requires empty verifier stderr, so a report-only `reported:` drift line fails it. Pass 4 (B1, B2) required exact gate streams precisely so that such a line cannot pass unnoticed. A capture taken under owner drift has to be reviewed and recaptured.
- E2 false: `--audit-only` refuses under a different interpreter. The replay compares capture-time commands that name `sys.executable`, so a different interpreter fails loudly, and recapturing is the remedy.
- E3 false: lifecycle-proof `main(root=…)` with a non-ancestor root, or a failed summary write. No caller passes a root, and the sidecars are written only after every check (pass-4 E7/E14).
- E4 false: a prior label without the exact 1.0.0 link. The 5.7 register is hash-chained, and the delivered README bytes are compared exactly (pass-1 B6/E11, pass-3 B2).
- E5 low: non-transactional builder writes. The builder refuses the approved packet (pass-1 E6, pass-3 E5, pass-4 E8).
- E6 false: a duplicate pinned declaration ID. The pinned table has 48 unique IDs (pass-1 E9/E10, pass-3 B6). Duplicate checks for a new pin are already in the builder-reuse entry (`deferred-work.md:1121`).
- E7 low: a different `ownerCheckout` clone (pass-4 B4).
- E8 false: `check_anchors` uses `splitlines()` while `anchor()` counts `\n`.
  - All 70 anchored files number their lines identically both ways at `7eab70e9` (checked).
  - The anchored line always contains its needle, so a shift could only cause a loud failure, never a false pass.
- E9 false: a bare `next()` raising StopIteration (pass-1 E5, pass-3 B5/E6, pass-4 E3).
- E10 low: `verify_packet.py` raises a traceback on missing frozen markers or malformed manifest types. Both are loud nonzero failures. The markers exist in the spec and at the baseline, and named diagnostics would add guards.
- E11 low: `compatibility_section()` ends at any `#` line.
  - At the README base, the delivery and the current `origin/main`, the section is the last one and contains no `#` line (checked).
  - Delivered bytes are compared as the whole README, so only the report-only drift line could be affected. Fence parsing would add complexity.
- E13 false: model-class prefix matching. No class at either pin starts with the three model names (pass-1 E12, pass-4 E5).
- E14 low: a `.git` gitfile with a relative `gitdir` breaks `workspace_view`.
  - The failure is loud.
  - McpCli has that layout only as other repositories' read-only `references/` submodule. That checkout lacks the nested Folders objects and the owner checkout that the suite already requires.
  - Symlinking the resolved gitdir instead would change fixture isolation (`core.worktree`).
- E15 low: free-form `approvedOn` dates (pass-2 B12, pass-3 B3, pass-4 E11).
- E16 low: the delivered labels use `blob/main` (pass-1 B5/E19, pass-3 B1/E10).

Code review pass 6 (bmad-code-review, 2026-11-14). It ran after `fbcf9b6` committed the pass-5 patches and the resumed pass-5 build review's two patch groups.

**Scope:** the deliverables, 5,546 diff lines in 15 files, `a92a296..HEAD` at `81c24a6`. The set is the pass-5 file set, with only the story-5.8 `.gitattributes` hunk kept. The non-story commits `c5e68cb`, `b0fe2a7` and `81c24a6` were left out, as were stream captures, secret-scan receipts, `commands.json`, `audit.json` and the `pre-whitespace-capture/sources/` copies.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 31 findings: 9 survive in 8 entries (8 patch), and 22 were rejected.
- The V layer demonstrated its gaps by removing guards in isolated `workspace_view(pending=False)` copies. The real sources stayed unchanged.
- The A layer reran both completion gates, AD-23 and the suite (98 tests). All passed, and frozen intent is unchanged.
- Before triage, all 98 tests, both default completion gates and AD-23 also passed at `81c24a6`, run with `python3 -B -I` and a scratch `TMPDIR`.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged.

- [x] [Review][Patch] The documented `--audit-only` replay deletes the tracked pass-4 audit and always fails (low) — The runner docstring (`verify_packet.py:4-6`) and `verification.md:128` say `--audit-only` validates existing captures.
  - The default `OUT` is the historical pass-4 folder (`:23`). Since the pass-5 fix, `audit()` first deletes `OUT/audit.json` (`:171`).
  - The pass-4 manifest's recorded inputs no longer match the current `test_verify_amendment.py` and `verify_packet.py`. The replay therefore prints `FAIL: recorded executable inputs differ from current files` and leaves the tracked `review-pass4-20261114/audit.json` deleted. The B and A layers reproduced this on copies.
  - `verification.md:106` ("preserve the historical pass-4 captures") is true only of the two documented pass-5 invocations.
  - Fix: in the docstring and the pass-4 section, say that the default directory is the historical pass-4 packet, which no longer replays against current inputs, and that `git checkout` restores its audit after such a run. Point to the `OUT` override for the current packet. Add no new option.
  - The lifecycle proof's default delivery folder (also raised by B) is settled: pass-1 E8, pass-2 E3, pass-3 E4.
  - (B2, A1) [_bmad-output/implementation-artifacts/evidence/story-5-8/review-pass4-20261114/verify_packet.py:4]
- [x] [Review][Patch] `verification.md` does not name the commit that holds the pass-5 work (low) — The pass-5 section ends "This build session performed no commit or push" (`verification.md:114`).
  - The work was committed as `fbcf9b6`, which the packet never names.
  - `review-pass5-20261114/audit.json` and `post-transition.json` record `headAtCapture` `2b366a2`, which does not contain the audited inputs.
  - Since pass-5 A1, the pass-4 section names `b22327d` and `3a7ede1` (`:176-177`).
  - Fix: add the same sentence naming `fbcf9b6`. Do not assert an authorization that is not recorded.
  - (A2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:114]
- [x] [Review][Patch] The builder-reuse ledger entry omits the declaration table's last-wins storage (low) — `declarations()` assigns `result[key]` without a duplicate check (`build_candidate.py:137`).
  - A duplicated `| C05 |` row with a different eligibility, wire or aggregate silently replaces the first, while `ownerEvidence` anchors the first copy.
  - `len(decl) == 48` (`verify_amendment.py:167`) counts keys, so it cannot catch this.
  - At `7eab70e9` the table has 48 unique IDs, so the approved bytes are correct.
  - The builder-reuse entry (`deferred-work.md:1121`) says only resources and client calls are stored without duplicate checks. Pass-5 E6's rejection relied on that entry covering this site.
  - Fix: add `build_candidate.py:137` to the entry's summary and evidence.
  - (B7) [_bmad-output/implementation-artifacts/deferred-work.md:1121]
- [x] [Review][Patch] Capture into a new packet directory fails only after the full suite (low) — `capture()` never creates `OUT` (`verify_packet.py:142-160`).
  - With the documented `OUT` override pointing at a new `review-pass-N` folder, `unlink(missing_ok=True)` succeeds and the suite runs (about 100 s). The first stream write (`:160`) then raises `FileNotFoundError`, reported as `FAIL: [Errno 2] …`.
  - The next packet is created exactly this way.
  - Fix: call `OUT.mkdir(parents=True, exist_ok=True)` at the start of `capture()`.
  - (E5) [_bmad-output/implementation-artifacts/evidence/story-5-8/review-pass4-20261114/verify_packet.py:143]
- [x] [Review][Patch] The predecessor-pin half of the drift-field check has no test (low) — `verify_amendment.py:212` requires each drift needle to be absent from the `OLD_SOURCE_PIN` model block and present at the pin.
  - The both-pin tests damage sources only when `pin == B.PIN`: `test_verify_amendment.py:1287-1309` and `:1337-1353`.
  - The V layer reduced `:212` to `needle in block(after)`, and all 98 tests passed.
  - The `:197` src-tree binding keeps today's predecessor fixed, so the approved drift cells stay correct. But the guard can be removed silently, against the guard-test rule, and the K12 successor reuses it.
  - Fix: in `test_source_drift_fields_are_proved_against_both_git_pins`, inject `JsonProperty("<field>"` into the model block when `pin == B.OLD_SOURCE_PIN`. Assert the exact `folders: source drift <Model>.<field> is not evidenced at both pins` refusal, and add a removal control.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:212]
- [x] [Review][Patch] Several pinned-premise conjuncts can be deleted without a failing test (low) — No refusal case damages these conjuncts:
  - `verify_amendment.py:164`: `.WithResourcesFromAssembly()`, and `.WithStdioServerTransport()` on `Program.cs` line 61 (the only content-checked literal anchor);
  - `:166`: `[assembly: HexalithModule("folders",`;
  - `:178`: `d['wire'] == expected_wire` and `Domain = "folders"`;
  - `:185`: `JsonPropertyName("idempotencyKey")`;
  - `:218`: `IPAddress.IsLoopback(address)` and `Uri.UriSchemeHttp` (see the next entry).

  The V layer removed both `:164` conjuncts, then both `:218` conjuncts, then all six sites together. All 98 tests passed each time.
  - Fix: add one damage subtest per conjunct, each with an exact refusal and a removal control, to these tests:
    - `test_pinned_registration_and_module_guard_removal` (`test_verify_amendment.py:995`);
    - `test_pinned_transport_defaults_and_internal_query_premise_guard_removal` (`:1316`);
    - `test_decorated_type_wire_route_key_and_owner_eligibility_guards` (`:964`);
    - `test_idempotency_key_own_jsonrequired_attribute_control` (`:1355`).
  - (V2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:164]
- [x] [Review][Patch] The plain-HTTP conjunct of the transport premise is vacuous (low) — `verify_amendment.py:218` checks `'Uri.UriSchemeHttp' in policy` beside `'Uri.UriSchemeHttps' in policy`. The second string contains the first, so the conjunct always passes.
  - The pinned `BearerTransportPolicy.cs` has `Uri.UriSchemeHttps` at line 19 and the loopback `Uri.UriSchemeHttp` branch at line 24 (checked).
  - The "or to a loopback host" premise (`folders-migration-inventory-v1.1.0.md:76-77`) therefore rests only on `IPAddress.IsLoopback(address)`.
  - Fix: match `Uri\.UriSchemeHttp\b`, and cover it with the previous entry's damage subtest.
  - (V other) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:218]
- [x] [Review][Patch] A successful builder initialization is never checked by the verifiers (low) — `test_builder_allows_receipt_free_initialization` (`test_verify_amendment.py:1084-1094`) checks only stdout, the successor bytes, `decision == 'pending'` and the label state.
  - The builder writes the receipt's `artifacts`, `pinnedArtifacts`, `amendment.changedRows` and `limits`, plus the register (`build_candidate.py:553-568`).
  - `check_approval` and `verify_labels.verify` recompute those fields independently, but no test runs either of them on builder output.
  - A builder that wrote a wrong `changedRows` hash or dropped `limits` would pass this test, and the K12 successor reuses the builder.
  - The V layer confirmed, in an isolated copy, that today's output passes both verifiers.
  - Fix: after initialization, run both verifiers with `--root` through `fixture_process` and assert exit 0, the exact pending PASS stdout and empty stderr.
  - (V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/test_verify_amendment.py:1084]

**Rejected (22):**
- B1 low: completion does not bind `labels.json` to published bytes, so its `deliveryAuthorization` text could be rewritten. Settled in pass 2 (V5): every structural field is compared with the builder output and the owner graph, and only the free-text authorization is unpinned. Binding it adds a guard for the immutable published register (`c3bd5b9`).
- B3 low: no story owns the K12 successor, and Story 6.1 omits the hold (pass-2 B14, pass-3 B11, pass-5 B11).
- B4 maybe-false (low if true): the "Python 3.9 or newer" claim is untested, and unittest descriptions changed format between versions.
  - Only Python 3.14 is installed here. The sources use no 3.10+ syntax (checked).
  - Capture and audit compare descriptions from the same interpreter, and a cross-version replay fails loudly (pass-5 E2).
  - A 3.9/3.10 run would settle it; the outcome could only be a low documentation correction.
- B5 low: the absolute owner-checkout, `cwd` and interpreter paths tie replay to the recording workstation (pass-4 B4, pass-5 E7). `verification.md:26` documents the required checkout.
- B6 low: the `.gitattributes` exemption stops `git diff --check` from flagging trailing whitespace or a blank line at EOF in the packet's own sources.
  - It follows the Story 5.7 rule, which the byte-bound captures need.
  - No story-5.8 source or `verification.md` has trailing whitespace today (checked).
  - Narrowing it would split the exemption across hash-bound files.
- B8 and E2 false: a bare `next()` raising `StopIteration` (pass-1 E5, pass-3 B5/E6, pass-4 E3, pass-5 E9).
- B9 false: the command table at `verification.md:525-531` sits under "Historical pre-approval candidate evidence". The current pass-5 section gives the runner invocations, whose audit checks every gate's exact PASS lines.
- B10 and E12 low: superset `rolesCovered`, open receipt keys and free-form `approvedOn` (pass-1 B9, pass-2 V5/B12, pass-3 B3, pass-5 B2/E15).
- B11 and E1 low: non-transactional builder writes (pass-1 E6, pass-3 E5, pass-4 E8, pass-5 E5).
- A3 low: `audit_fixture` creates `audit-fixture-*` folders inside the real packet (`test_verify_amendment.py:456`), because the audit requires stream paths relative to the packet.
  - `TemporaryDirectory` removes them on normal exit, on failures and on Ctrl-C.
  - Only a killed process leaves one behind, and `git status` and the untracked-whitespace gate then show it. None exist now (checked).
- E3 false: a prior label without the 1.0.0 link (pass-5 E4).
- E4 low: a missing owner `origin/main` or README makes the report-only drift check fail instead of report.
  - Both are documented prerequisites (`verification.md:29-30`), and completion already reads `origin/main` (`verify_labels.py:81`).
  - The failure is loud.
- E6 false: auditing under a different interpreter (pass-5 E2).
- E7 low: missing frozen markers or malformed manifest shapes raise tracebacks (pass-5 E10).
- E8 low: the symlinked-temp selection matches `getDescription` output, which includes the first docstring line, whereas `-k` matches test IDs.
  - No test docstring names a `SYMLINK_TESTS` method (checked).
  - A future one would cause a loud false refusal, not a false pass.
- E9 low: the runner, the lifecycle proof and the guard-removal helper set no subprocess timeouts. A hang is visible and leaves no false success record, and timeouts would add guards.
- E10 false: model-class prefix matching (pass-1 E12, pass-4 E5, pass-5 E13).
- E11 false: a missing spec or sprint file cannot skip completion. `labels.json` is `integrated`, which forces completion at `verify_amendment.py:309` and `verify_labels.py:41`.
- E13 low: the delivered labels use `blob/main` (pass-1 B5/E19, pass-3 B1/E10, pass-5 E16).

Code review pass 7 (bmad-code-review, 2026-11-15). It ran after `321d4aa` committed the pass-6 patches and the resumed pass-6 build review's correction. At review time, `321d4aa` was one commit ahead of `origin/main` and not pushed.

**Scope:** the deliverables, 5,778 diff lines in 15 files, `a92a296..HEAD` at `321d4aa`. This is the pass-6 file set, keeping only the Story 5.8 `.gitattributes` and ledger hunks.
- Non-story commits were left out.
- Also left out: stream captures, secret-scan receipts, `commands.json`, `audit.json`, `post-transition.json` and the `pre-whitespace-capture/sources/` copies.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 32 findings. Eleven survive in 7 patch entries, and 21 were rejected.
- The V and A layers demonstrated their gaps in isolated `workspace_view(pending=False)` copies or in scratchpad copies. The real sources stayed unchanged.
- Before triage, the following passed at `321d4aa`, run with `python3 -B -I` and a scratch `TMPDIR`:
  - all 102 tests;
  - both default completion gates, under UTF-8 and under ASCII locales;
  - AD-23.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged.

- [x] [Review][Patch] Three of the four McpCli route-evidence conjuncts have no test that fails when they are removed (low) — `verify_amendment.py:187` requires four substrings of the baseline `OperationExecutor.cs`.
  - `test_mcpcli_route_uses_committed_baseline_and_guard_removal` (`test_verify_amendment.py:1379-1392`) damages only `new SubmitCommandRequest(`.
  - Three conjuncts are never damaged:
    - `operation.Routing.WireType, rebuilt, correlationId,`;
    - `new SubmitQueryRequest(tenant!, operation.Routing.Domain, aggregateId!, operation.Routing.WireType,`;
    - `operation.Routing.ProjectionType`.
  - The V and A layers deleted those three conjuncts, and all tests still passed.
  - The approved route claims depend on this guard: every Query replacement cell (`SubmitQueryRequest(tenant, folders, aggregateId, wire, projection)`) and the footer at `folders-migration-inventory-v1.1.0.md:291`.
  - Pass-6 V2 did not list `:187`.
  - Fix: add one damage subtest per conjunct to that test, each asserting the exact `folders: McpCli wire route evidence mismatch` refusal, with a `removed_condition` control.
  - (V2, A1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:187]
- [x] [Review][Patch] The R-row resource client-call mapping has no test (low) — In `check_declarations`, the `R` branch reads each pinned resource's actual client call (`verify_amendment.py:155-157`). `:162` then requires that call to equal the CLR name of the row's declared target.
  - It is the only check tying `FolderTreeResource.cs` and `AuditTrailResource.cs` to the R01/R02 targets Q28 and Q30.
  - `test_actual_client_calls_and_upload_kinds_are_checked` (`test_verify_amendment.py:1504-1529`) damages only M16, M01, L24, L26 and the SDK upload helper.
  - The V layer narrowed `'MRL'` to `'ML'` at `:151`, and all 102 tests passed.
  - Fix: add a `FolderTreeResource.cs` case (`client.ListFolderFilesAsync(` changed to `client.ListFolderAclEntriesAsync(`, `key='R02'`) to that test's `cases` table, so its existing `self.guard(...)` call asserts the exact `folders:R02: pinned client call/kind or operation-to-target mapping mismatch` refusal and the removal control.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:155]
- [x] [Review][Patch] Source-drift premise conjuncts behind G4, G5 and `ownerFileId` have no test (low) — The existing tests damage only the first conjunct of each condition: `test_verify_amendment.py:1448`, `:1452` and `:1483`. No test damages these:
  - `verify_amendment.py:214`: the `Optional explicit owner incarnation; …` doc-comment conjunct.
  - `:220`: the `IWorkspaceFileContentStore`, `provider.GetRequiredService` and `WorkspaceContentMutationAdapter` names.
  - `:223`: `query+'Query' in text`, and the absence of `Hexalith.Folders.Contracts.Queries`.

  The V layer deleted all four conjuncts, and all 102 tests passed.
  - These checks are the only source evidence for the literal approved prose:
    - G4 at `folders-migration-inventory-v1.1.0.md:91` and `:299` ("none serves these 28 decorated types");
    - G5 at `:92` and `:300`;
    - the `ownerFileId` drift wording.
  - Fix: add exact-refusal subtests, each with a per-conjunct `removed_condition` control, to `test_pinned_transport_defaults_and_internal_query_premise_guard_removal` (`:1438`) and `test_owner_file_id_drift_semantics_and_both_pin_controls` (`:1469`). The damages:
    - prefix `using Hexalith.Folders.Contracts.Queries;` onto a pinned internal handler;
    - rename `FolderOwnerReadQuery`;
    - drop each default-implementation name;
    - change the `ownerFileId` doc comment.
  - (V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:220]
- [x] [Review][Patch] The owner-eligibility conjunct on each `replace` target has no isolated test (low) — `verify_amendment.py:176` starts with `d['eligibility'] == 'eligible'`.
  - The only ineligible-target case (`test_verify_amendment.py:1069`, C02 set to `excluded`) is refused first by the 41-count check at `:167`, so it never reaches `:176`.
  - The A layer deleted that conjunct, and all 102 tests passed.
  - The frozen Always rule requires owner eligibility for `replace`. The candidate-bytes check still catches a swapped set end to end, but the named diagnostic is unprotected.
  - Fix: in `test_decorated_type_wire_route_key_and_owner_eligibility_guards` (`:1043`), mark one replace target ineligible and one ineligible candidate eligible, so the count stays 41. Assert the exact `folders:<row>: <target> replacement is absent, undecorated or owner-ineligible` refusal, with a removal control.
  - (A2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:176]
- [x] [Review][Patch] Three anchors in the Story 5.8 ledger entries are stale (low) — Later commits moved the lines they cite.
  - Story 5.2 commit `0795509` inserted eight lines before the Story 5.7 entries:
    - `deferred-work.md:1101` ("The Admin/technical equivalent is at `deferred-work.md:1037`") should cite `:1045`;
    - `deferred-work.md:1148` should cite `:1047` instead of `:1039`.
    - Lines `:1037` and `:1039` are now blank.
  - The net11 commit `dc39e26` moved the "queries carry no extensions" sentence that `deferred-work.md:1140` cites from `README.md:578` to `:583`.
  - `321d4aa` edited this ledger region and left all three.
  - The Parties precedent at `:1024` and the cited verifier lines are still correct (checked).
  - Fix: correct the three anchors.
  - (E2, E3, A3) [_bmad-output/implementation-artifacts/deferred-work.md:1101]
- [x] [Review][Patch] `verification.md` does not name the commit that holds the pass-6 work (low) — The pass-6 section ends "This build session performed no commit or push" (`verification.md:114-115`).
  - `review-pass6-20261115/commands.json`, `audit.json` (`headAtCapture`) and `post-transition.json` record `0795509`. That is a Story 5.2 commit, which does not contain the audited inputs.
  - The work landed in `321d4aa65064e579797446002dfef8462c666176`, which the packet never names. This is the defect pass-6 A2 fixed for pass 5.
  - Fix: add the same sentence naming `321d4aa`. Do not assert an authorization that is not recorded.
  - (A4) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:114]
- [x] [Review][Patch] `verification.md` says the runner binds "eleven executed inputs", but two are never executed (low) — `verify_packet.py:36-40` hashes `scripts/scan-evidence-secrets.py` and `scripts/evidence_redaction.py` among its eleven inputs.
  - None of the ten `commands()` gates (`:121-145`) runs them. The evidence scans are separate manual commands with their own receipts.
  - `verification.md:203` says "binds all eleven executed inputs including itself", so a reader can infer the audited manifest proves a scan ran.
  - Fix: reword `:203` to say the runner binds eleven executable inputs: itself, the scripts its gates execute, and the two scanner scripts used for the separate evidence scan. Keep the runner unchanged, since editing it would break the pass-6 audit-only replay.
  - (E14, B5) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:203]

**Rejected (21):**
- B1 false: the G-row and receipt anchors are Folders-relative by declaration. `folders-migration-inventory-v1.1.0.md:19` says every evidence anchor is relative to the Folders repository, and the receipt's `sourceRevision` names the pin.
- B2 low: the G5 premise checks cover only some of the default implementations. Path, delete and context, and whether a `TryAdd*` registration is effective, are not checked.
  - The approved claim is true at the pin (the layer checked).
  - More checks would add guards for a re-pin that no story owns yet.
- B3 low: the G4 premise is not enumerated. A fourth handler, `MapPost("/query"` or a `using` alias would go undetected. This has the same reasoning as B2, and V3 covers the existing conjuncts.
- B4 low: Query rows' 1.0.0 observed freshness and their 5.12 declared freshness are never compared.
  - All 28 agree today (the layer checked).
  - They may legitimately differ when a loss is recorded, so a comparison would add a guard.
- B6 low: `post-transition.json` has no generator. It records exact argv, exit codes and stream hashes, which can be rerun.
  - Its claim at `verification.md:116-117` names only the completion entrypoints and the audit-only replay, so the dropped whitespace command is not claimed.
  - `git diff --check a92a296` is clean at `321d4aa` (checked).
- B7 low: `workspace_view` shares `.git`, `src` and other stories' evidence read-only by use, not by permission. No builder, verifier or helper writes to those symlinked trees, so a write would need a hypothetical faulty child.
- B8 low: each fixture copies about 8.5 MB of 5.2, 5.8 and AD-23 evidence plus the top-level artifacts.
  - `TemporaryDirectory` removes each copy, so peak use is one copy per nesting level.
  - Narrowing the copy risks breaking tests that read retained packets.
- B9 low: the unscoped whitespace gates can only fail loudly on unrelated files, and a pass over the superset still holds for the 5.8 files.
- B10 low: the receipt's row-hash delta is exact. A summary of transitions would be a presentation idea for the K12 successor, and the receipt is approved bytes.
- B11 low: all 15 `-k` patterns in `guard-removal.py` still match current test names (checked). The helper is the historical pass-3 record, and a selection check would add a guard.
- E1 low: a missing owner `origin/main` or README fails loudly (pass-6 E4).
- E4 false: a bare `next()` raising `StopIteration` (pass-1 E5 through pass-6 B8/E2).
- E5 low: missing frozen markers or malformed manifest shapes raise tracebacks (pass-5 E10, pass-6 E7).
- E6 low: no subprocess timeouts (pass-6 E9).
- E7 low: the lifecycle proof's default delivery folder was settled in pass-1 E8, pass-2 E3 and pass-3 E4. A symlinked sidecar would need a symlink planted in a tracked folder.
- E8 low: a killed process can leave `audit_fixture` folders behind (pass-6 A3).
- E9 false: model-class prefix matching. Rechecked: at both `2236855e` and `7eab70e9`, each of the three model names occurs exactly once as `public partial class <name>`, and no longer class name shares the prefix.
- E10 low: superset `rolesCovered` and free-form `approvedOn` (pass-6 B10/E12).
- E11 low: non-transactional builder writes (pass-6 B11/E1).
- E12 false: the prior labels are bound by the Story 5.7 register chain and all contain the 1.0.0 link. `verify_labels.py:68` requires each label to equal the builder output (pass-5 E4, pass-6 E3).
- E13 low: the delivered labels use `blob/main` (pass-6 E13).

Code review pass 8 (bmad-code-review, 2026-11-15). It ran at `9ca592b`, which is published on `origin/main`. A concurrent /pushall rebased the pass-7 commit `0667b54` onto `4cf120c`, producing `9ca592b`; the Story 5.8 bytes are the same in both.

**Scope:** the deliverables, 5,885 diff lines (650 KB) in 15 files, `a92a296..HEAD`. This is the pass-7 file set, keeping only the Story 5.8 `.gitattributes` and ledger hunks plus Folders `db40bda8`. Since pass 7, only `test_verify_amendment.py`, `verification.md` and three ledger anchors changed. Neither Story 5.8 commit since pass 7 moves `references/`.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 46 findings. Eleven survive in 7 patch entries and 1 defer, and 35 were rejected.
- The V layer demonstrated each gap by applying a one-line mutation in an isolated copy and running the full suite. All six mutations left 102 tests passing. The real sources stayed unchanged.
- Before triage, the following passed at `9ca592b`, run with `python3 -B -I` and a scratch `TMPDIR`:
  - all 102 tests;
  - both default completion gates, under UTF-8 and under ASCII locales;
  - AD-23;
  - `git diff --check a92a296`.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged.

- [x] [Review][Patch] `verification.md` names an unreachable commit for the pass-6 work and the pass-7 run (low) — `321d4aa` was rebased away at 18:43:15 into `eaecf88`. No ref contains it (`git branch -a --contains 321d4aa` is empty), so a fresh clone cannot resolve it, and the reflog entry will expire.
  - `verification.md:166-168` says "the pass-6 work was later committed as `321d4aa…`".
  - `verification.md:92` says the pass-7 run "started at `321d4aa…`". But the pass-7 `commands.json` `head`, `audit.json` `headAtCapture` and `post-transition.json` `head` all record `eaecf88`.
  - The pass-7 section names no commit for its own work. The audited `test_verify_amendment.py` first appears in `9ca592b` (rebased from `0667b54`). This repeats the gap that pass-6 A2 and pass-7 A4 fixed for earlier passes.
  - Fix: cite `eaecf888a0bace9981ae78a81fd6aa7486927d22` as the published commit holding the pass-6 work and the pass-7 capture head. Add that the pass-7 work was committed as `9ca592b1d1259bc5aedf724c5c7ccb20329b8c34`. Do not assert an authorization that is not recorded. The spec's own `321d4aa` mentions are review history and stay unchanged.
  - (A1, B1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:92]
- [x] [Review][Patch] The current pass-7 reproduction command depends on the workstation-only `run-with-temp` without a caveat (low) — `verification.md:76-80` gives `run-with-temp python3 -B -I - <<'PY'` as the way to reproduce the current capture.
  - Pass-5 B10 required portable guidance for this wrapper (`~/.local/bin/run-with-temp`, untracked).
  - The caveat now survives only in the historical pass-6 section (`:122-123`) and the general note (`:297-299`).
  - Fix: add the pass-6 sentence to the pass-7 section: use `run-with-temp` on the recording workstation; elsewhere set a private task-owned `TMPDIR` and remove it after all children exit.
  - (A2, B11, V other) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:80]
- [x] [Review][Patch] No test covers the inventory verifier forwarding `--approved-completion` to the label gate (low) — `verify_amendment.py:312` passes `completion` to `label_module.verify`, and that argument is the only way the flag reaches the "completion requires integrated Folders PS10/PS11 labels" refusal (`verify_labels.py:74`).
  - The only test asserting that refusal, `test_completion_requires_label_integration_after_owner_approval` (`test_verify_amendment.py:1900`), calls `verify_labels` directly with `verify_owner_packet` patched out. Every inventory-verifier run in the suite uses a pending receipt.
  - The V layer replaced `completion` with `False` at `:312`, and all 102 tests passed. On an isolated copy with the approved receipt, a pending `labels.json` and an in-progress spec and sprint status, the mutant exits 0 with `PASS: owner decision: approved; approved completion verified`. The original exits 1 with the label refusal.
  - This is the frozen matrix row "Completion without approval or label". The K12 successor reuses this verifier and will pass through the approved-but-undelivered state again.
  - Fix: add a `workspace_view(pending=False)` test that resets only `labels.json` to the pending register and the spec and sprint status to `in-progress`. Run `fixture_process(HERE/'verify_amendment.py','--root',root,'--approved-completion')` and assert exactly `(1,'','FAIL: completion requires integrated Folders PS10/PS11 labels\n')`. Add a removal control that forwards `False` and shows the approved-completion PASS stream.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:312]
- [x] [Review][Patch] Only one field of each approval-receipt field list is tested (low) — `verify_amendment.py:236` requires non-blank `approver`, `exactApprovalInstruction`, `approvalSource` and `approvedOn`. `:240` refuses any of those four, or `rolesCovered`, on a pending receipt.
  - `test_pending_approved_role_and_chain_controls` (`test_verify_amendment.py:1137`) blanks only `exactApprovalInstruction` (`:1147-1148`) and adds only `approver` to a pending receipt (`:1149-1150`).
  - The V layer narrowed `:236` to `['exactApprovalInstruction']` and, separately, `:240` to `['approver']`. All 102 tests passed both times. The first mutant's `check_approval(...,True)` accepts an approved receipt with a blank `approver`, `approvalSource` or `approvedOn`.
  - Fix: add one blank-field subtest per remaining approved field and one pending-claim subtest per remaining pending field, each asserting the exact refusal with a per-key `removed_condition` control, as `test_completion_chain_and_exact_delivery_bytes` does for `deliveryAuthorization`.
  - (V2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:236]
- [x] [Review][Patch] The label register's duplicate-row and repository-name checks have no test (low) — `verify_labels.py:49` requires `len(rows) == 2`, and `:54` requires `repo.get('name') == 'folders'`.
  - The only rows case passes `rows[:1]` (`test_verify_amendment.py:1846`), which the ID-set check also refuses. `test_register_schema_repository_base_and_readme_hash_guard_removal` (`:1723`) damages only `baseRevision` and the repository URL.
  - The V layer removed `len(rows) == 2 and`, and all 102 tests passed. On an isolated copy of the integrated packet with a duplicated PS10 row, both `verify_labels.py` and `verify_amendment.py` then exit 0 with their completion PASS lines. Removing the `name` check also left all tests passing.
  - Fix: add a duplicated-PS10-row case to `test_register_chain_coverage_hash_citation_and_no_false_delivery` and a changed `repository.name` case to the repository/base guard test. Each asserts the exact refusal and has a `removed_condition` control.
  - (V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:49]
- [x] [Review][Patch] Rows with too many or too few cells are never tested, although `parse()` promises to reject damaged widths (low) — `verify_amendment.py:72` requires `len(cells) == len(headers)`, and the docstring at `:56` says "reject … damaged table widths".
  - `test_duplicate_and_damaged_rows_rejected_with_guard_controls` (`test_verify_amendment.py:910`) only empties a cell (`:913-914`), which `all(cells)` refuses first.
  - The V layer removed the width check, and all 102 tests passed. With an extra trailing cell on M03, the mutant reports only the later `folders: candidate prose/source premises differ from deterministic derivation`, losing the row-naming diagnostic. Passes 3 to 7 treated other refused-later guards the same way.
  - Fix: add extra-cell and missing-cell cases asserting `folders:<id>: damaged row or empty cell`, with a `removed_condition` control on `len(cells) == len(headers)`.
  - (V4) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:72]
- [x] [Review][Patch] The builder docstring says it never writes receipts, but `main()` writes `approval.json` (low) — `build_candidate.py:4-5` reads "Never write references, owner checkouts, approved inventories, receipts, indices or remote refs". `main()` writes the successor inventory, the pending `approval.json` and `labels.json`.
  - The builder refuses an approved packet (pass-1 E6), so the intended rule is "never overwrite an approved or delivered packet", but the literal sentence says the opposite of what the code does.
  - Fix: reword it to say the builder writes only the pending candidate inventory, receipt and label register, never overwrites an approved or delivered packet, and never writes references, owner checkouts, indices or remote refs. The output bytes do not change.
  - (B12) [_bmad-output/implementation-artifacts/evidence/story-5-8/build_candidate.py:4]
- [x] [Review][Defer] Approved 1.1.0 drops 1.0.0's "Readiness and retention gates" obligations (medium) [_bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md:64] — deferred: pre-existing approved-byte omission. Routed to the K12 reconciliation successor per the pass-1 "fold into the K12 successor" decision. Ledger entry added (`deferred-work.md:1160`).
  - 1.0.0 `:316-332` requires the following for any included operation:
    - one approved execution vector per included operation, with loopback request/result parity and live persisted semantic proof;
    - AD-21's independent Catalog set/type match;
    - both legacy heads kept until approved replacement or explicit withdrawal plus authorization, behavior and release evidence exist;
    - resource replacement never authorizes a resource endpoint;
    - Folders stays post-v1.
  - 1.1.0 turns 123 rows into `include`, but keeps only "G1 still owes AD-15 package closure and Epic 6.1 Catalog acceptance; G2–G6 … remain gates" (`:64-65`), "Both legacy heads remain compatibility binaries" (`:31`) and the closed retirement gate (`:74`).
  - Repository policy requires vectors per Operation Shape and a plan per Operation kind, not per-operation live proof. Epic 6 could therefore read 1.1.0 as accepting less evidence than 1.0.0 required.
  - (B3)

**Rejected (35):**
- B2 low: the packet runner records a `head` that does not contain the hashed inputs. This is by design: capture runs before the commit, because the frozen scope requires separate commit authorization. `headAtCapture` truthfully records the parent, and `protectedArtifactsAllEqualHead` covers the protected bytes. An `inputsEqualHead` field or refusal would change the retained runner. The first patch above corrects the attribution.
- B4 false: the delivered labels quote the PS10/PS11 Removal gate cell of technical 1.0.3 (`:147-148`) verbatim, with its link. "Folders inventory gates" names the Folders inventory's gates in general, which 1.1.0 retains: the `:33` "retained gates" heading, G1–G6 and the retirement gate at `:74`. The technical re-citation is already tracked (`deferred-work.md:1145`).
- B5 low: the C01/C10 Prerequisites cells lost 1.0.0's "G1–G3; linked tool/variant rules" (verified). But M01's rationale keeps its G list, all ten K12 rows are deferred with no exposure, and the K12 successor must re-disposition them with builder-derived gaps. This is in approved bytes, and the K12 successor can carry it.
- B6 low: already tracked (`deferred-work.md:1119`). That G2 entry names the seven M rows that cite G2 for path/egress policy and restores content/search egress to G2. 1.1.0 G6 is provider egress (Folders 5.10), so leaving G6 off non-provider context reads is consistent.
- B7 low: "product C13 not-applicable decision" can be confused with the C13 Command row. This is cosmetic, in approved bytes, and the K12 successor can qualify it (pass-2 B5).
- B8 low: the V and G anchors cite section headings rather than per-item lines. Every anchor resolves at the immutable pin. This is cosmetic, in approved bytes (pass-1 B11/A9, pass-2 B13, pass-4 E12).
- B9 false: the AD-23 `requiredApprovalRoles` (`AD-23-non-gateway-capability-classes.md:299-316`) governs the AD-23 decision receipt (`approvalPath` Story 5.2), not inventory successors, so the 5.8 list cannot contradict it. The policy wording and the missing `requiredRolesSource` were settled in pass-1 B9 and pass-3 B4.
- B10 low: `schemaVersion` `1.0.0` is reused for differently shaped 5.7 and 5.8 receipts and registers. No consumer reads the version yet, the Story 5.11 index is not built, and the receipt shape was settled in pass-3 B4. Changing it means new published bytes.
- B13 low: `pinnedArtifacts` hashes only the declarations table and the 41 decorated types. `sourceRevision` names the pin commit, which binds every pinned source, and nothing claims the list is exhaustive. Approved bytes.
- B14 low: "provider-binding-reserved-actor where applicable" does not say which row it applies to, although `:60` names C05/Q13/Q35. This is cosmetic, in approved bytes, and the K12 successor can scope it per row.
- E1 low: non-transactional builder writes (pass-1 E6 through pass-7 E11).
- E2, E3 and E4 false: a bare `next()` raising `StopIteration` over checked inputs (pass-1 E5 through pass-7 E4).
- E5 low: missing frozen markers raise a traceback (pass-5 E10, pass-6 E7, pass-7 E5).
- E6 low: a missing owner `origin/main` or README fails loudly (pass-6 E4, pass-7 E1).
- E7 false: a `reported:` drift line failing capture (pass-5 E1).
- E8 and E9 low: superset `rolesCovered` and free-form `approvedOn` (pass-6 B10/E12, pass-7 E10).
- E10 false: a missing spec or sprint file cannot skip completion, because integrated labels force it (pass-3 B13/E7, pass-4 E4, pass-6 E11).
- E11 false: audit under a different interpreter or checkout (pass-5 E2, pass-6 E6).
- E12 low: lifecycle-proof symlinked delivery folder (pass-7 E7).
- E13 false: lifecycle-proof `main(root=…)` with a foreign root (pass-4 E7/E14, pass-5 E3).
- E14 low: `guard-removal.py` writes through a symlinked report path. It is the historical pass-3 helper (pass-7 B11), and a symlink would have to be planted in the tracked packet (pass-7 E7).
- E15 false: a prior label without exactly one 1.0.0 link (pass-1 B6/E11 through pass-7 E12).
- E16 low: `compatibility_section()` ends at any `#` line (pass-5 E11).
- E17 false: `splitlines()` against `\n` counting (pass-5 E8).
- E18 false: model-class prefix matching (pass-7 E9).
- E19 false: the summary regex hard-codes "tests". The runner's only unittest gates select 102 and 6 tests (`verify_packet.py:121-145`), so no gate prints "Ran 1 test".
- E20 low: symlink-test selection by description (pass-6 E8).
- E21 low: a relative `ownerCheckout`. The register is immutable with an absolute path (pass-4 B4, pass-5 E7).
- E22 low: `--root` loads helpers from the target tree (pass-1 E14, pass-4 B9).
- E23 low: no subprocess timeouts (pass-6 E9, pass-7 E6).
- E24 low: the delivered labels use `blob/main` (pass-1 B5/E19 through pass-7 E13).
- E25 false: `test_completion_reports_later_owner_compatibility_drift` asserts the exact `(0, integrated, 'reported: …')` stream (`test_verify_amendment.py:2048-2056`), so removing the report path fails it. The commit claim holds.

Code review pass 9 (bmad-code-review, 2026-11-16). It ran at `89f8890`, which is published on `origin/main`. `80fb9e8` committed the pass-8 review record, and `89f8890` committed the pass-8 patches and the resumed pass-8 build review.

**Scope:** the deliverables, 6,007 diff lines (648 KB) in 15 files, `a92a296..HEAD`. This is the pass-8 file set, keeping only the Story 5.8 `.gitattributes` and ledger hunks plus Folders `db40bda8`. Since pass 8, only the `build_candidate.py` docstring, `test_verify_amendment.py`, `verification.md` and two ledger entries changed. Neither commit since pass 8 moves `references/`.

Four layers ran: Blind B, Edge E, Verification V and Acceptance A. None failed. They raised 36 findings. Five survive in 4 patch entries, 31 were rejected, and nothing new was deferred.
- The V layer deleted one condition per probe in isolated `workspace_view(pending=False)` copies and ran the full suite. All three mutants left 103 tests passing. The real sources stayed unchanged.
- Before triage, the following passed at `89f8890`, run with `python3 -B -I` and a scratch `TMPDIR`:
  - all 103 tests;
  - both default completion gates, under UTF-8 and under ASCII locales;
  - AD-23;
  - `git diff --check a92a296`.

The approved 1.1.0 bytes, `approval.json` and the delivered labels are unchanged.

- [x] [Review][Patch] `verification.md` does not name the commit that holds the pass-8 work (low) — the pass-8 section says only "This resumed run began at `80fb9e8…` and performed no commit or push" (`verification.md:94-95`).
  - `80fb9e8` changes only the ledger, the spec and `../../../archive-v6/sprint-status.yaml`. The pass-8 `commands.json` `head`, `audit.json` `headAtCapture` and `post-transition.json` `head` all record it.
  - Every audited pass-8 change landed in `89f88902ae40afae1cca94b089f9c9893722ffc2`, now on `origin/main`: the new test cases, the builder docstring, `verification.md` and the `review-pass8-20261115/` packet. Nothing in the packet names that commit.
  - Pass-6 A2, pass-7 A4 and pass-8 A1 patched the same gap for earlier sections. A file cannot cite its own commit, so the next touch has to add it.
  - Fix: make the pass-8 section historical and add that its work was later committed as `89f88902ae40afae1cca94b089f9c9893722ffc2`. Do not assert an authorization that is not recorded.
  - (A1, B10) [_bmad-output/implementation-artifacts/evidence/story-5-8/verification.md:94]
- [x] [Review][Patch] No test covers the PS10/PS11 ID-set condition of the label register check (low) — `verify_labels.py:49` requires `{r['id'] for r in rows} == {'PS10','PS11'}`.
  - The `rows[:1]` case (`test_verify_amendment.py:1892`) is also refused by `len(rows) == 2`. The appended-duplicate case (`:1897-1900`) keeps the IDs {PS10, PS11}, so only the length check refuses it.
  - The V layer deleted the ID-set conjunct, and all 103 tests passed. With rows `[PS10, PS10]` in isolated copies, both entrypoints of the mutant exit 0:
    - in the pending copy, with the candidate PASS lines;
    - in the approved/integrated copy, with `integrated delivery verified` and `approved completion verified`.

    The original exits 1 in both.
  - The per-row checks (`:63-70`) compare each row only with the expected row of the same ID, and `labels.json` is not among the published-bytes checks (`:87-89`). A register that drops PS11 would therefore pass completion. The K12 successor reuses this verifier.
  - Fix: in `test_register_chain_coverage_hash_citation_and_no_false_delivery`, add the two-row `[PS10, copy of PS10]` case asserting exactly `(1,'','FAIL: Folders PS10/PS11 label coverage/duplicate mismatch\n')`. Add `removed_condition(L,'verify',"{r['id'] for r in rows} == {'PS10','PS11'}")` asserting `(0,LABEL_PASS,'')`.
  - (V1) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:49]
- [x] [Review][Patch] No test covers a non-object label artifact item or a non-list register `rows` (low) — `verify_labels.py:28` requires `isinstance(item,dict)` before it reads `item.get('path')`.
  - `test_label_artifact_path_guards_and_removal` (`test_verify_amendment.py:1840`) only deletes `path` from a dict and tests two path escapes.
  - The V layer removed `isinstance(item,dict) and `, and all 103 tests passed. With `"before": null`, the mutant exits 1 with an uncaught `AttributeError` traceback, because `main`'s exception tuple at `:109` omits AttributeError. The original exits 1 with `FAIL: label artifact path missing`.
  - At `:49`, removing `isinstance(rows,list)` or `all(isinstance(r,dict) for r in rows)` also leaves 103 tests passing. That damage still yields a `FAIL:` line, but only a generic `TypeError` message.
  - Fix: add a `repository['before'] = None` case asserting `(1,'','FAIL: label artifact path missing\n')`, with a `removed_condition` on `isinstance(item,dict)` that asserts the changed stream. Add `rows: None` and `rows: ['PS10','PS11']` cases asserting the coverage refusal, each with a control on its own conjunct.
  - (V2) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_labels.py:28]
- [x] [Review][Patch] No test covers the type and non-blank checks on an approved `rolesCovered` (low) — `verify_amendment.py:238` requires a list of non-blank strings that is a superset of `B.ROLES`.
  - The only refusal case, `['Folders owning maintainer']` (`test_verify_amendment.py:1152`), is a subset that the superset condition refuses on its own.
  - The V layer removed `isinstance(roles,list) and all(nonblank(r) for r in roles) and `, and all 103 tests passed. `check_approval(...,True)` with `[*roles,'']` or with a dict keyed by the roles is refused by the original and accepted by the mutant.
  - The current receipt is safe, because `verify_labels.py:87-89` binds its bytes to the published revision. A fresh successor receipt has no such binding.
  - Fix: in `test_pending_approved_role_and_chain_controls`, add both cases asserting `owner approval lacks required covered Folders roles`. Give each a per-conjunct `removed_condition` control asserting PASS: removing only `isinstance(roles,list)` admits the dict, and removing only `all(nonblank(r) for r in roles)` admits the blank role.
  - (V3) [_bmad-output/implementation-artifacts/evidence/story-5-8/verify_amendment.py:238]

**Rejected (31):**
- B1 low: Folders `7eab70e9` adds `FoldersCommandCatalog.cs`, `AuthorizeWorkspaceContentErasure`/`ChangeNativeTask` and `WorkspaceContentRetentionEndpoints.cs:26`, none of which exist at `2236855e`. The 1.1.0 note names only `WorkspaceNativeEndpoints.cs:33`. But none of these types is decorated in Contracts (only the native OpenAPI, client, adapters and server reference them), and the 49 tools and 42 leaves are unchanged. The frozen Code Map puts native REST endpoints outside the MCP/CLI scope and says "note them only". The note is incomplete, not wrong, and it is in approved bytes. The K12 successor can widen it.
- B2 false: `addedRows: []` and `removedRows: []` are accurate for this successor. The frozen intent requires every 1.0.0 entry exactly once, and `accounting()` enforces it. A later successor copies and adapts the tools, as Story 5.8 did with the Story 5.7 tools.
- B3 low: `rolesPolicy` wording and cross-module roles (pass-1 B9, pass-3 B4, pass-8 B9). Approved bytes.
- B4 low: Folders `origin/main` tests and CI read `folders-migration-inventory-v1.md`, which is verified. `McpCliContractTestSupport.cs:77` reads only the ID, canonical-name, CLR-type and wire cells of the C/Q rows from the immutable 1.0.0 file, so nothing breaks. Re-pointing them is Folders-owned work outside the README-only label authorization.
- B5 false: `:81` lists what this story leaves unchanged. Non-story `28bcbbb` moved the Folders gitlink to `bb990a87`, which descends from `7eab70e9`. Between the two, Contracts, Mcp, Cli, shared, Client and the declarations record are byte-identical, and Folders `../../../archive-v6/sprint-status.yaml` changes only comments. No drift is unreported.
- B6 low: the two garbled sentences at inventory `:28-29` and `:296-298` are confirmed. Their meaning is recoverable, and they are cosmetic in approved bytes. The K12 successor can reword them.
- B7 low: the seven ineligible diagnostic rows (Q04, Q06, Q10, Q12, Q15, Q17, Q20) cite the declarations anchor twice, because `declarations()` sets `path = DECLARATIONS` for ineligible entries (`build_candidate.py:134`). This is cosmetic in approved bytes; a builder change would break the approved-hash derivation. The K12 successor can deduplicate them.
- B8 low: the ancestry refusals name the exact command and revision, which identifies the label commit or the inventory revision. Tests pin them (`test_verify_amendment.py:2143`, `:2152`; build review 1 V2).
- B9 false: at `89f8890`, `build_candidate.py:357` and `:512` are the UTF-8 reads (`mapping = json.loads(…read_text(encoding='utf-8'))` and `prior = json.loads(…)`), so the guard-removal labels are correct. Lines `:356` and `:511` are `_, rows = …` and `def label_candidate`.
- B11 low: "Current conversation" provenance in `approval.json` and `labels.json`. This follows the Story 5.7 precedent with the exact owner words recorded verbatim. Both are immutable approved or integrated bytes.
- B12 false: the current pass-8 section and reproduction lead the file, and every older section is headed "Historical", so the current record is easy to find.
- E1 low: completion never compares `<delivery>^:README.md` with the prepared base, so a delivery that overwrote intervening upstream README edits would pass. This cannot happen for Story 5.8: the integrated register is immutable, `db40bda8^` (`6fed61e2`) has exactly the base README bytes, and the commit changes four README lines. Fixing it adds a guard. The K12 successor, which copies and adapts the verifier, can add a parent-README check.
- E2 false: an owner checkout without `origin/main` or a README fails loudly (pass-1 E4, pass-6 E4, pass-8 E6).
- E3 false: a missing or re-indented status cannot skip completion, because integrated labels force it (pass-3 B13/E7, pass-8 E10).
- E4 false: audit under a different interpreter (pass-5 E2, pass-8 E11).
- E5 low: missing frozen markers raise a traceback (pass-5 E10 through pass-8 E5).
- E6 false: a bare `next()` over checked inputs (pass-1 E5 through pass-8 E2–E4).
- E7 low: non-transactional builder writes (pass-1 E6 through pass-8 E1).
- E8 false: a prior label without exactly one 1.0.0 link (pass-1 B6/E11 through pass-8 E15).
- E9 false: at both pins, all 49 `[McpServerTool(` attributes match and the leaf set equals 1.0.0's (pass-4 E2).
- E10 false: model-class prefix matching (pass-7 E9, pass-8 E18).
- E11 false: lifecycle-proof `main(root=…)` with a foreign root (pass-4 E7/E14, pass-8 E13).
- E12 low: the register's `ownerCheckout` and artifact paths. The paths' bytes must equal the builder output (`verify_labels.py:61-62`), and the register is immutable (pass-4 B4, pass-8 E21).
- E13 low: `compatibility_section()` ends at any `#` line (pass-5 E11, pass-8 E16).
- E14 false: no 1.0.0 M/R/L row mixes Command and Query targets (checked with `targets()` over all rows), and the approved hash freezes the output.
- E15 low: free-form `approvedOn` and extra receipt keys (pass-6 B10/E12, pass-8 E8/E9).
- E16 low: symlink-test selection by description (pass-6 E8, pass-8 E20).
- E17 false: `guard-removal.json` is the historical pass-3 record and is not used as current evidence. The pass-8 manifest and audit bind the current eleven inputs to `HEAD`.
- E18 low: the delivered labels use `blob/main` (pass-1 B5/E19 through pass-8 E24).
- A2 false: `deferred-work.md:1166` in the sprint comment is the heading of a section that holds only that entry, so the anchor locates it.
- A3 false: CLAUDE.md files new entries under the spec of the review that found them. The entry is labeled independent net11 maintenance and owned by the CI/live-topology maintainers, so no K12 or Story 5.11 consumer would take it on.

## Design Notes

Derivation rules (the decisions above apply first):
- An eligible decorated candidate becomes `replace / include` with:
  - its CLR type, wire, `folders` domain, aggregate source, projection type and eligibility;
  - its open gaps. G1 is done but still owes AD-15 closure and Catalog acceptance (6.1). G2/G3 are 5.13, G4/G5 are 5.14, G6 is 5.10.
- An M/L/R row inherits its target's outcome. R01/R02 take Q28/Q30 and record the loss of URI and subscription.
- The seven diagnostics and their rows (M18, M20, M24, M26, M29, M31, M34) are `defer` (owner decoration and a C13 product decision).
- N01/N02 are `withdraw` (confidential UI). N03/N04 are `defer` (no type).
- V04 is `withdraw` (accepted local-file loss). V05 is `defer` (K09 staging; McpCli product/architecture owner).
- V07 is `replace` (canonical uppercase ULID key), with the auto-key and `sha256:` losses accepted. V01–V03, V06 and V08 are `replace`, each with its governing gap.

## Verification

**Commands:**
- `python3 -I A/evidence/story-5-8/verify_amendment.py`: expected to pass on the pending candidate. `--approved-completion` fails until approval and label integration.
- `python3 -I -m unittest discover -v -s A/evidence/story-5-8 -p 'test_*.py'`: expected to pass with every control detected.
- `python3 -I A/evidence/story-5-2/verify_class_map.py`: expected to report AD-23 still adopted.
- `python3 scripts/scan-evidence-secrets.py A/evidence/story-5-8 --receipt <task-owned path>` and `git diff --check`: expected clean.

## Implementation Notes

- 2026-11-13: The user approved this spec with "approve and stop". The frozen intent and decisions are locked, and implementation resumes in a fresh `bmad-build` session. Exact-byte inventory approval and Folders label delivery remain pending their own requests. Planning scratch (per-row drift anchors) lived in a session scratchpad only; regenerate anchors from `git show 7eab70e9:` sources.
- 2026-11-13: Implemented the pending 1.1.0 successor and deterministic generator, with 161 entries (123 replace, 33 defer, 5 withdraw). Candidate and PS10/PS11 patch verifiers pass; 21 tests cover matrix scenarios, exact process streams and live-global guard removal. Both-pin source checks preserve the 49-tool/2-resource/42-leaf sets and prove added model fields. Verification is recorded in [the Story 5.8 packet](../../../../implementation-artifacts/evidence/story-5-8/verification.md). The candidate receipt supersedes A1 only upon exact-byte approval; no approval, delivery, enrollment, parity or retirement is asserted. Story status stays in-progress because exact-byte owner approval and separately authorized upstream label integration remain unsatisfied completion conditions.
- 2026-11-13: Build review 1 applied all 11 patch groups; the final 31-test suite, candidate verifier, label verifier and adopted AD-23 gate pass. Completion still fails with the exact pending-approval diagnostic. The final candidate SHA-256 is `54a6f61d4f0d83876d8113c7c9d8775dc73190ecdbd8a3beb34cda10946d6407`. No review deferrals were added; the approved K12 reconciliation remains open. The approved story's completion conditions take precedence over the build workflow's generic done/commit steps: status remains in-progress and no commit or delivery is authorized.

- 2026-11-13: The user replied "approve" to the exact candidate and required-role approval question, then separately "authorize" for publication and README-only label delivery. The approval receipt now records those words and the inherited repository-owner identity, without changing the approved candidate bytes. Pending-state test cases now use isolated copies, retaining their exact refusal streams and guard-removal controls after real approval and delivery. Both 31-test runs pass: current source and an isolated approved/integrated/done source view. Publication and integrated-label verification are the remaining delivery steps.

- 2026-11-13: Published the approved inventory/receipt at `f3c8f5f7c37f2a03287fc41ecf2e7ca8c5f49091` and delivered the exact README-only PS10/PS11 patch at Folders `db40bda8a107fcb03405e074810be16c0d47c85f`. Remote main revisions and exact artifact bytes were read back. Both real approved-completion verifiers pass. The approved candidate and authorities remain unchanged; the existing K12 reconciliation remains open. A focused follow-up review covers the lifecycle-test maintenance and delivery records since the previously reviewed implementation at `cab549c7b06fa4eef08e46cfcde038f62ea81fbf`; the original story baseline remains unchanged.

- 2026-11-13: Delivery follow-up review applied eight direct patch groups, rejected one finding and added no review deferrals. The final 36-test suite and retained synthetic-lifecycle proof both pass, as do both real default approved-completion entrypoints and the AD-23 adoption gate. The approved candidate remains SHA-256 `54a6f61d4f0d83876d8113c7c9d8775dc73190ecdbd8a3beb34cda10946d6407`. All story acceptance conditions are satisfied; spec status is done and sprint status is review per the build workflow. The separately recorded K12 catalog hold remains open for Epic 6.

- 2026-11-14: Applied all nine code-review patch entries without changing approved inventory, approval or label bytes. Historical Folders source now reads published ancestor `2236855ee181bdeed2a103537c66316a1612c792`, bound to recorded `src` tree `d0f81f0f00570c2d8ba1f34af2fcdf7bccb9d7e0`; the original object is checked when present. Route evidence reads the original McpCli baseline, and both mutation fences require `Required.Always`. Added real-graph publication/delivery refusal cases, integrated-label lifecycle refusals, absent-object and corruption controls. The 47-test suite, both real default completion gates and AD-23 adoption verification pass. Corrected the existing K12 ledger anchors/status and historical evidence wording; the three approved-byte deferrals remain in the existing ledger. Final retained checks are in `evidence/story-5-8/review-patches-20261114/commands.json`. No commit, push, enrollment, execution, parity or retirement was performed.

- 2026-11-14: Resumed build completed the nine requested review patches and five follow-up patch groups. Final verification passed all 50 tests, both real completion verifiers and the AD-23 gate, with exact-stream captures and complete executable-input hashes in [the final command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-final-20261114/commands.json). Matrix coverage and protected artifact bytes were audited. Two pre-existing approved-byte drift omissions were added to the versioned-successor ledger; three prior K12-successor defects remain there without duplicate entries. Spec is done and sprint tracking is review. Approved inventory, approval, labels, production code, dependencies and gitlinks remain unchanged. The frozen scope requires separate explicit commit authorization; no commit or push was performed.

- 2026-11-14: Implemented all ten code-review-pass-2 patch entries. Published-graph fixtures now read the committed register/approval and pin their temporary owner ref to the delivered label commit. Added exact-stream refusal/removal controls for the listed workflow, label and inventory guards, plus a fail-closed lifecycle snapshot comparison and negative control. The retained ordinary suite passed all 63 tests in 63.186 seconds; the fresh synthetic lifecycle proof passed all 63 in 63.013 seconds and computed that real protected inputs were unchanged. Both real completion verifiers, AD-23 and whitespace checks passed. Ledger anchors, review grouping, 23-file client/server/domain validation evidence, verification history and the complete eight-authority hash table are corrected. Exact commands, complete streams and executable-input hashes are in [the pass-2 command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass2-20261114/commands.json). Approved inventory, approval, label register, delivered labels, production, dependencies, census and gitlinks remain unchanged. The three pass-2 approved-byte deferrals remain in the existing K12-successor ledger. Spec/sprint transition follows the build workflow review; no commit or push was performed.

- 2026-11-14: Completed all ten pass-2 patch entries and four follow-up build-review patch groups. Final ordinary and synthetic-lifecycle suites each passed all 65 tests, including optimized child-mutation refusal, blank/malformed duplicate status detection and the real declaration-caller deletion control. Three focused checks also passed under a symlinked temporary directory. Both real completion gates, AD-23 and whitespace checks pass; evidence is retained in [the final pass-2 command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass2-final-20261114/commands.json). One new approved-byte omission (Q08 optional task context) is assigned to the K12 successor, and six existing deferrals were carried without duplicates. Spec is done and sprint tracking is review. Approved artifacts and frozen intent remain unchanged. No commit or push was performed.

- 2026-11-14: Implemented all eight code-review-pass-3 patch entries. New exact-stream refusal cases with removal controls cover the unknown approval decision, the unknown label-register state, the standalone integrated-state label trigger (copied-entrypoint deletion), each half of the published-bytes check at `inventoryRevision` and `origin/main`, and the eleven listed backstopped guard sites. The lifecycle proof now compares the fixture spec/sprint bytes after the child and writes its sidecars only after every check; all three negative lifecycle tests require an empty delivery folder. The six verifier/builder text reads decode UTF-8, and a new ASCII-locale (`-X utf8=0`, `LC_ALL=C`) entrypoint test protects them. Two tests use full SHAs, and the reproduction prerequisites list every parent commit the graph tests read. The ordinary and synthetic-lifecycle suites each passed all 75 tests. A review follow-up then added a corrupt-predecessor-object refusal, a completion-mode owner-drift report case and a post-child candidate check in the lifecycle proof, and rewrote the guard-removal helper to mutate only isolated copies: 27 of 27 mutations are detected at assertions, and real sources stay unchanged. Only the 8 tests covering those edits were rerun; the full 77-test suite is left to coordinator verification. Both real completion gates (also under the ASCII locale), AD-23, three symlinked-temp tests and whitespace pass. Exact commands, streams and executable-input hashes are in [the pass-3 command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass3-20261114/commands.json). No deferral was added; the three pass-3 defers remain in the ledger. Approved inventory, approval, label register, delivered labels, production, dependencies, census and gitlinks remain unchanged. Spec is done and sprint tracking is review. No commit or push was performed.

- 2026-11-14: The resumed pass-3 build review completed with all eight patch groups applied.
  - Parent final verification passed all 77 tests in both the ordinary and synthetic-lifecycle runs, with no skips.
  - Both real completion gates passed under the UTF-8 and ASCII locales, as did AD-23, five symlinked-temp tests, and the tracked and untracked whitespace checks.
  - The isolated-copy guard-removal report still detects 27 of 27 mutations against the current sources.
  - The evidence is in [the final pass-3 command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass3-final-20261114/commands.json), its closure audit and a clean secret-scan receipt.
  - One pre-existing approved-byte omission (the G3/G4 gate narrowing) was assigned to the K12 successor. The three pass-3 defers remain in the ledger.
  - Approved artifacts and the frozen intent are unchanged.
  - Spec is done and sprint tracking is review. The frozen scope requires separate explicit commit authorization, so no commit or push was performed.

- 2026-11-14: Implemented all five code-review-pass-4 patch groups. Exact-stream refusal cases independently remove the listed guard conjuncts, cover rejected/withdrawn builder states without writes, and exercise all four lifecycle setup checks plus child-only approval corruption with empty output directories. The retained `review-pass4-20261114/verify_packet.py` captures gates and supports `--audit-only`, binds eleven executable inputs, restores all fourteen protected artifacts, checks exact gate streams and disables commit-graph reads. Focused tests cover its stream, input, capture, protected-byte, frozen-intent and matrix refusals. Audit fixtures use committed approval/label snapshots and share `scripts/` read-only in copied workspaces. The existing builder-guard ledger entry now lists the five omitted sites; no duplicate deferral was added. Before the final untracked-whitespace correction, ordinary and synthetic suites each passed 88 tests, as did both real completion gates under UTF-8/ASCII locales, AD-23, six symlinked-temp tests and tracked whitespace. Their exact source snapshots/streams are preserved in `review-pass4-20261114/pre-whitespace-capture/`. The final whitespace fix accepts Git diff exits 0/1 only with empty streams; its new test brings the current suite to 89. A hash-bound continuation passes all six current audit tests and the corrected untracked check. Full current-input capture/audit remain pending parent verification, using task-owned `/dev/shm` temporary space because the root filesystem filled. Spec/sprint remain in-progress for workflow review. Approved artifacts, frozen intent, production, dependencies, census and gitlinks are unchanged. No commit or push was performed.

- 2026-11-14: Final resumed pass-4 build completed all five code-review patches and four follow-up build-review patch groups. All three independent review layers completed; one new approved-byte explicit-null omission is assigned to the K12 successor, with five earlier deferrals carried without duplicate entries. The parent passed all 94 tests in ordinary and synthetic lifecycle runs, all ten exact gate stream checks, six symlinked-temp tests, both real completion gates under UTF-8/ASCII, AD-23, and tracked/untracked whitespace. The retained audit binds eleven executable inputs and fourteen protected artifacts against both current HEAD and capture-time hashes, confirms matrix coverage and frozen intent, and removes stale success on a failed rerun. Generator output/parent symlinks are refused before any write. Final evidence is in [the pass-4 manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass4-20261114/commands.json) and [audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass4-20261114/audit.json). Spec is done and sprint tracking is review. Approved inventory, receipts, labels, production, dependencies, census and gitlinks are unchanged. The frozen scope requires separate explicit commit authorization; no commit or push was performed.

- 2026-11-14: Implemented all eight code-review-pass-5 patch entries. Exact-stream audit tests consistently rebind lifecycle child/summary/helper/manifest hashes before testing subset, skipped-test and non-empty-stdout refusals, with removal controls. Symlinked-temp audit selection now requires each named method exactly once and records the observed count, protected by missing/duplicate/additional-match cases. Builder symlink tests cover the successor itself and the upstream grandparent, with controls narrowing only the demonstrated guard parts. Corrected reproduction flags, portable temporary-directory guidance, pass-4 commit history and the existing builder-reuse ledger's missing grammar/prose/drift anchors. All fourteen focused audit/builder tests pass; the final full capture/audit is left to coordinator verification after review. Approved inventory, receipts, labels, frozen intent, production, dependencies, census and gitlinks remain unchanged. This implementation session performed no commit or push.

- 2026-11-14: Final resumed pass-5 build completed all eight code-review patches and both follow-up review patch groups. Parent verification passed all 98 tests in ordinary and synthetic lifecycle workspaces, ten exact gate stream checks, fourteen protected artifacts and their capture-time hashes, all four matrix rows, frozen intent and six symlinked-temp tests. The final [manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass5-20261114/commands.json), [audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass5-20261114/audit.json) and [secret-scan receipt](../../../../implementation-artifacts/evidence/story-5-8/secret-scan-review-pass5-completion-20261114.json) retain the evidence. Three existing approved-byte deferrals were carried without duplicate ledger entries; no new deferral was added. Spec is done and sprint tracking is review. Approved inventory, receipts, labels, frozen intent, production, dependencies, census and gitlinks are unchanged. This build session performed no commit or push.

- 2026-11-15: Implemented all eight code-review-pass-6 patch entries. The transport premise now matches `Uri.UriSchemeHttp` at a token boundary. Exact-stream refusal cases independently remove each previously untested pinned-premise conjunct and the predecessor-pin half of all six drift fields. Fresh builder initialization now passes both verifier entrypoints, and capture creates a new nested output directory before gates run. Corrected historical audit-only replay guidance, recorded the pass-5 commit and expanded the existing builder-reuse ledger entry with the declaration-table last-wins store. All seven focused tests passed in 5.418 seconds. Final full capture/audit, independent workflow review and status transition remain with the coordinator. Approved inventory, receipt, label register, delivered labels, frozen intent, production, dependencies, census and gitlinks remain unchanged. This implementation session performed no commit or push.

- 2026-11-15: Final resumed pass-6 build completed all eight review patches and the follow-up packet-output symlink correction. The original implementation agent passed all 18 focused audit tests; parent verification then passed all 102 tests in both ordinary and synthetic lifecycle workspaces, ten exact gate stream checks, fourteen protected artifacts and their capture-time hashes, six symlinked-temp tests, all four matrix rows, frozen intent and tracked/untracked whitespace. All three independent review layers completed; one existing approved-byte semantic-drift deferral was carried without a duplicate entry. Final evidence is in [the pass-6 manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass6-20261115/commands.json), [audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass6-20261115/audit.json) and [completion scan](../../../../implementation-artifacts/evidence/story-5-8/secret-scan-review-pass6-completion-20261115.json). Spec is done and sprint tracking is review. Approved artifacts, production, dependencies, census and gitlinks are unchanged. The frozen scope requires separate explicit commit authorization; no commit or push was performed.

- 2026-11-15: Implemented all seven code-review-pass-7 patch entries. Exact-stream refusal cases now independently remove all four McpCli route-evidence conjuncts, bind R02 to its pinned resource client call, isolate owner eligibility while preserving the 41-eligible set count, and cover the remaining default-implementation, internal-query and ownerFileId doc-comment premises. All five focused tests passed in 4.453 seconds. Corrected the three existing ledger anchors, recorded pass-6 commit `321d4aa65064e579797446002dfef8462c666176`, and distinguished the runner's executable-input hashes from the separately executed scanner scripts. The retained packet runner and historical captures are unchanged. Final full capture/audit, independent workflow review and status transition remain with the coordinator. Approved inventory, receipt, label register, delivered labels, frozen intent, production, dependencies, census and gitlinks remain unchanged. This implementation session performed no commit or push.

- 2026-11-15: Implemented all seven code-review-pass-8 patch entries. The copied-entrypoint test proves that `--approved-completion` reaches the pending-label refusal, then forwards only `False` in the isolated copy to demonstrate the exact approved-completion PASS control. Per-key receipt tests cover every approved identity/source/date field and every forbidden pending approval claim; the label tests isolate duplicate-row count and repository-name checks, and the parser tests isolate both damaged row widths. Corrected the published pass-6/pass-7 commit attribution, current reproduction portability guidance and builder docstring without moving the builder's existing anchors. All five focused tests passed in 6.710 seconds, and both real completion gates, AD-23 and whitespace passed. The suite now contains 103 tests. Final full capture/audit, independent workflow review and status transition remain with the coordinator. The new approved-byte readiness/retention omission is already assigned to the K12 successor at `deferred-work.md:1160`; no duplicate ledger entry was added. Approved inventory, receipt, label register, delivered labels, frozen intent, retained packet runner, production, dependencies, census and gitlinks remain unchanged. Spec/sprint remain in-progress. This implementation session performed no commit or push.

- 2026-11-16: Applied all four code-review-pass-9 patch entries in the review session. New exact-stream cases refuse a `[PS10, PS10]` register, a null `before` artifact item, null and string register rows, and an approved `rolesCovered` with a blank role or a role-keyed object; each has a control that removes only its own condition. Deleting each of the six conditions in memory makes the extended tests fail at their refusal assertions. `verification.md` now marks the pass-8 section historical, names commit `89f88902ae40afae1cca94b089f9c9893722ffc2` and warns that pass-8 audit-only replay now fails. New cases extend existing tests, so the suite stays at 103 tests. Approved inventory, receipt, label register, delivered labels, frozen intent, retained packet runner, production, dependencies, census and gitlinks remain unchanged. This session performed no commit or push.

## Spec Change Log

- 2026-11-16: Completed code review pass 9 with all four patches applied. Parent verification passed 103 tests in ordinary and synthetic lifecycle workspaces, all ten exact gate streams, fourteen protected artifacts, six symlinked-temp tests, every frozen matrix row and frozen intent. All four review layers completed; 31 findings were rejected and nothing new was deferred. The [pass-9 audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass9-20261116/audit.json), [post-transition checks](../../../../implementation-artifacts/evidence/story-5-8/review-pass9-20261116/post-transition.json) and [completion scan](../../../../implementation-artifacts/evidence/story-5-8/secret-scan-review-pass9-completion-20261116.json) retain final evidence. Spec and sprint tracking are done. Approved artifacts, the retained runner, production, dependencies, census and gitlinks remain unchanged. The K12 successor remains an Epic 6 catalog prerequisite. No commit or push was performed.

- 2026-11-15: Completed the resumed pass-8 build. All seven requested patches are applied. Parent verification passed 103 tests in ordinary and synthetic lifecycle workspaces, all ten exact gate streams, fourteen protected artifacts, six symlinked-temp tests, every frozen matrix row and frozen intent. All three independent reviews completed; eight existing approved-byte deferrals and the census exclusion were carried, and one independent CI runtime-maintenance issue was recorded in the ledger. The [pass-8 audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass8-20261115/audit.json), [post-transition checks](../../../../implementation-artifacts/evidence/story-5-8/review-pass8-20261115/post-transition.json) and [completion scan](../../../../implementation-artifacts/evidence/story-5-8/secret-scan-review-pass8-completion-20261115.json) retain final evidence. Spec is done and sprint tracking is review. Approved artifacts, the retained runner, production, dependencies, census and gitlinks remain unchanged. The K12 successor remains an Epic 6 catalog prerequisite. The frozen scope requires separate explicit commit authorization; no commit or push was performed.

- 2026-11-15: Completed the resumed pass-7 build. All seven requested patches are applied. Parent verification passed all 102 tests in ordinary and synthetic lifecycle workspaces, all ten exact gate streams, fourteen protected artifacts, six symlinked-temp tests, every frozen matrix row and frozen intent. All three independent reviews completed; ten existing approved-byte deferrals were carried without duplicate entries, and no new patch or deferral resulted. The [pass-7 audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass7-20261115/audit.json), [post-transition checks](../../../../implementation-artifacts/evidence/story-5-8/review-pass7-20261115/post-transition.json) and [completion scan](../../../../implementation-artifacts/evidence/story-5-8/secret-scan-review-pass7-completion-20261115.json) retain final evidence. Spec is done and sprint tracking is review. Approved artifacts, the retained runner, production, dependencies, census and gitlinks remain unchanged. The K12 successor remains an Epic 6 catalog prerequisite. The frozen scope requires separate explicit commit authorization; no commit or push was performed.

## Review Triage Log

### Resumed pass-8 build review (2026-11-15)

All three independent layers completed before triage. The edge-case and
verification-gap layers returned no findings. The blind layer returned ten
findings; eight match existing approved-byte deferrals and one matches the
previous census exclusion. The full review snapshot is
`/home/administrator/.codex/tmp/mcpcli-story-5-8-pp9r9vnl.diff`, against preserved
baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`; this resumed run began at
`80fb9e897fb251ba8c5a215e9e82fa7439d00e57`. The snapshot also contains independent
repository maintenance since that baseline.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: CI SDK wildcard can advance beyond the exact runtime seal | medium | defer | Verified the installed-SDK input in `.github/workflows/ci.yml:21` and the runtime-selection caller at `tools/live-topology/ci.py:504`. The unmodified guard accepts 11.0.0 and refuses 11.0.1; the retained static reproduction records both. This independent net11 maintenance predates this run and is newly tracked under this spec's resumed-pass-8 ledger heading. Preserve the qualification guard; no CI or dependency change is made here. |
| B2: census receipt copying follows symlinked parents | medium | reject (carried) | carried: same helper, source-component check and claim as resumed-pass-5 B7. Census changes are expressly excluded by the frozen intent; no new census patch or story deferral is made. |
| B3: G2 drops egress, envelope comparison and denial proof | medium | defer (carried) | carried: same approved-byte gate narrowing and successor decision; already tracked (`deferred-work.md:1119`). No duplicate entry. |
| B4: successor omits full readiness and retention obligations | medium | defer (carried) | carried: same approved-byte omission recorded by code-review-pass-8 B3 and assigned to the K12 successor; already tracked (`deferred-work.md:1160`). No duplicate entry. |
| B5: K01 rows inherit the confidential-UI rationale | low | defer (carried) | carried: same approved-byte rationale and owner decision; already tracked (`deferred-work.md:1061`). No approved-byte edit or duplicate entry. |
| B6: excluded K12 rows present affirmative replacement routes | low | defer (carried) | carried: same prospective-target wording defect reserved for the approved successor; already tracked (`deferred-work.md:1066`). No duplicate entry. |
| B7: mutation drift omits required fences and misattributes ownerFileId | low | defer (carried) | carried: same requiredness and remove-only reachability corrections; already tracked (`deferred-work.md:1071`). No duplicate entry. |
| B8: semantic-retention claims exceed name-level evidence | medium | defer (carried) | carried: same per-surface parameter, option, validation and transport audit; already tracked (`deferred-work.md:1093`). No duplicate entry or parity claim. |
| B9: V03 omits Q08 optional task context | low | defer (carried) | carried: same M22/L38/Q08/V03 capability and independent-authorization correction; already tracked (`deferred-work.md:1111`). No duplicate entry. |
| B10: collective gap suffix misattributes G1/G2 ownership | low | defer (carried) | carried: same individual story-ownership correction reserved for the successor; already tracked (`deferred-work.md:1103`). No duplicate entry. |

No new Story 5.8 patch resulted. One independent CI maintenance issue was added
to the ledger after the required duplicate search. Parent verification passed
all 103 tests in both ordinary and synthetic lifecycle workspaces, ten exact
gate-stream checks, fourteen protected artifacts, six symlinked-temp tests,
all four matrix rows and frozen intent. The
[pass-8 manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass8-20261115/commands.json) and
[audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass8-20261115/audit.json) bind the unchanged
executable inputs. Approved artifacts and the retained runner remain unchanged.

### Resumed pass-7 build review (2026-11-15)

All three independent layers completed before triage. The edge-case and
verification-gap layers returned no findings. The blind layer returned ten
findings, each matching an existing approved-byte deferral and its recorded
verdict. The full review snapshot was
`/tmp/hexalith-job.2x6J4gmZ/story-5-8-review-km3ik05d.diff`, against preserved
baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`; this resumed run began at
`321d4aa65064e579797446002dfef8462c666176`. Independent maintenance included by
that baseline remains outside this story's frozen intent.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: K01 rows inherit the confidential-UI rationale | low | defer (carried) | carried: the same approved-byte rationale and owner decision remain assigned to the K12 successor; already tracked (`deferred-work.md:1062`). No duplicate entry or approved-byte edit. |
| B2: excluded K12 rows present affirmative replacement routes | low | defer (carried) | carried: the same prospective-target wording defect remains assigned to the approved successor; already tracked (`deferred-work.md:1067`). No duplicate entry. |
| B3: mutation drift omits required fences and misattributes ownerFileId | low | defer (carried) | carried: the same requiredness and remove-only reachability corrections remain reserved for the K12 successor; already tracked (`deferred-work.md:1072`). No duplicate entry. |
| B4: G2 drops egress, envelope-comparison and denial obligations | medium | defer (carried) | carried: the same approved-byte gate narrowing remains assigned to the successor; already tracked (`deferred-work.md:1119`). No duplicate entry. |
| B5: G3 omits pinned admission requirements | medium | defer (carried) | carried: the same conditional-input, duplicate, byte-limit and audit-metadata omission remains assigned to the successor; already tracked (`deferred-work.md:1137`). No duplicate entry. |
| B6: G4 omits the v1 query-transport limitation | medium | defer (carried) | carried: the same predecessor query-extension/freshness and payload-translation obligation remains in the existing G3/G4 successor entry (`deferred-work.md:1137`). No duplicate entry. |
| B7: V03 omits Q08 optional task context | low | defer (carried) | carried: the same M22/L38/Q08/V03 capability and independent-authorization correction remains assigned to the successor; already tracked (`deferred-work.md:1111`). No duplicate entry. |
| B8: semantic-retention claims exceed name-level evidence | medium | defer (carried) | carried: the same per-surface parameter, option, validation and transport audit remains assigned to the successor; already tracked (`deferred-work.md:1093`). No duplicate entry. |
| B9: approved inventory describes itself as pending | low | defer (carried) | carried: the same approved metadata and receipt-citation correction remains assigned to the successor; already tracked (`deferred-work.md:1098`). No duplicate entry. |
| B10: collective gap suffix misattributes G1/G2 ownership | low | defer (carried) | carried: the same individual story-ownership correction remains assigned to the successor; already tracked (`deferred-work.md:1103`). No duplicate entry. |

No new patch or deferral resulted. Parent verification passed all 102 tests in
both ordinary and synthetic lifecycle workspaces, all ten exact gate-stream
checks, fourteen protected artifacts, six symlinked-temp tests, all four matrix
rows and frozen intent. Both real completion entrypoints passed under UTF-8 and
ASCII locales, along with AD-23 and tracked/untracked whitespace. The retained
[pass-7 manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass7-20261115/commands.json) and
[audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass7-20261115/audit.json) bind the final
executable inputs. Approved artifacts and the retained runner are unchanged.

### Resumed pass-6 build review (2026-11-15)

All three independent layers completed before triage. The full snapshot is `/tmp/hexalith-job.Nofa5eTi/story-5-8-full-review.diff`, against the preserved baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`; this resumed run began at `0795509fca063aaf2fd8dba8ac7a8213b57485a2`. The cumulative snapshot includes earlier independent maintenance. Parent verification passed all 99 tests in ordinary and synthetic lifecycle workspaces, ten exact gate stream checks, fourteen protected artifacts, six symlinked-temp tests, all matrix rows and frozen intent. The verification-gap layer found no gaps.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: whitespace before a workflow YAML colon bypasses the text trigger | false | reject | carried: the same reformatted-workflow claim was rejected in code-review pass 3 (B13/E7) and pass 6 (E11). The real register is integrated; both verifier entrypoints force completion independently of workflow formatting (`verify_amendment.py:309`, `verify_labels.py:41`). A reformatted pending fixture cannot downgrade the approved packet. |
| B2: packet capture follows output-file symlinks | medium | patch | Parent reproduced `capture()` overwriting a disposable external existing log through `tests.stdout.txt`. Unlike the already fixed builder destinations, the runner writes its streams without checking links. Preflight the output directory/parent chain and every planned packet destination before deletion or writing; add exact refusal/no-write and removal-sensitive tests. |
| B3: default capture or replay changes the historical pass-4 packet | low | reject | carried: same default-output behavior as resumed pass-5 B4 and the earlier lifecycle overwrite findings. Pass-6 documentation now explicitly describes historical replay invalidation/restoration and gives the current `OUT` override. Requiring a new destination option adds surface beyond the settled direct documentation correction. |
| B4: manifest head and baseline fields are unvalidated | low | reject | carried: same location and claim as resumed pass-5 B2. Capture obtains the canonical HEAD from Git and writes the fixed baseline; executable inputs, exact streams, protected bytes and frozen intent are checked independently. Additional guards for manually rewritten informational provenance remain rejected. |
| B5: packet JSON accepts duplicate members | low | reject | carried: same ordinary-JSON-reader claim as resumed pass-5 B3. Generated manifests/summaries have no duplicate keys; the approval/overwrite boundary independently rejects duplicates. New guards for hand-corrupted generated capture documents remain rejected. |
| B6: JSON false compares equal to exit code zero | low | reject | Parent confirmed that rewriting all manifest exit codes to false still passes. Capture writes actual `subprocess` integer return codes, and the audit separately requires exact success streams. Meeting this case requires manually changing generated captures; schema/type guards add complexity for negligible harm in this bounded packet. |
| B7: malformed nested manifest shapes raise tracebacks | low | reject | carried: same loud failure as code-review pass-5 E10 and pass-6 E7. Damaged shapes fail nonzero; per-shape controlled diagnostics add guards without admitting a bad packet. |
| B8: additional discovered test files are not in the fixed input list | low | reject | The current discovery root contains exactly `test_verify_amendment.py`, which is bound before/after capture and on replay. No unbound test source exists in this packet. Expanding discovery in a future successor needs its input list updated; dynamic closure or closed-set guards add complexity for a hypothetical new file. |
| B9: absolute owner checkout prevents other-layout reproduction | low | reject | carried: same claim as build review 1 B1 and code-review pass-6 B5. The immutable register's exact checkout and required objects are documented. A configurable-checkout feature remains rejected for this bounded recorded workspace. |
| B10: semantic-retention prose exceeds name/model drift evidence | medium | defer | carried: same approved-byte defect as code-review pass-2 B7/A2 and resumed pass-4 B8. The per-surface semantic audit is already tracked (`deferred-work.md:1093`) for the K12 reconciliation successor; no duplicate entry or approved-byte edit. |
| E1: a McpCli fork origin with the same approved history passes completion | low | reject | Confirmed by tracing `verify_labels.py:84-89`: the root's local `origin/main` is checked for ancestry and exact approved bytes, without an origin-URL predicate. The demonstration changes local Git trust configuration while retaining the same approved commits and contents; it grants no different disposition or approval. A new URL guard neither authenticates local refs nor re-proves the recorded publication and adds complexity for this deliberately altered workstation state. |

One direct patch group survived: packet capture destination confinement. The original implementation agent added a shared preflight before capture/audit deletion or writes, covering all 25 planned destinations and output-directory ancestors. Exact-stream tests prove no writes on refusal and restore the external-log overwrite when the guard/capture call is removed. All 18 focused audit tests passed. Parent final verification passed all 102 tests in ordinary and synthetic lifecycle workspaces, all ten exact gate stream checks, fourteen protected artifacts, six symlinked-temp tests, all matrix rows, frozen intent and whitespace. The [final pass-6 audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass6-20261115/audit.json) binds the corrected sources. One existing approved-byte deferral is carried without a duplicate ledger entry.

### Resumed pass-5 build review (2026-11-14)

All three independent layers completed before triage. The full snapshot is `/tmp/hexalith-job.5Zz4jvHG/story-5-8-review.diff`, against the preserved baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`; this resumed run began at `2b366a24d7b93e37ef394e0cd78d090290c83fbc`. Parent verification passed all 97 tests in ordinary and synthetic lifecycle workspaces, ten exact gate stream checks, fourteen protected artifacts, six symlinked-temp tests, matrix coverage and frozen intent.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: failed audit-only replay retains a successful audit | medium | patch | Independently reproduced by the parent with `PacketAuditTests.audit_fixture`: after a successful audit, changing the tests exit code to 1 returns `(1, '', 'FAIL: tests: gate command/result mismatch\n')` while the old report remains byte-identical. Invalidate the report at audit entry and protect the success-then-failure case with a removal control. |
| B2: manifest head and baseline fields are unvalidated | low | reject | Confirmed: changing only these informational fields still passes, and the arbitrary head is copied to `headAtCapture`. Capture itself obtains the canonical head from Git and writes the fixed baseline; executable inputs, exact gate streams, capture-time protected hashes, current committed bytes and frozen intent are independently checked. Deliberately rewriting generated provenance is unlikely in this bounded packet; new revision/schema guards add complexity without proving capture provenance. |
| B3: duplicate manifest members use last-member semantics | low | reject | Confirmed with a duplicate exitCode member: the ordinary JSON reader uses the last value. The retained manifest and summary are generated by `json.dumps` and have no duplicates; duplicate rejection would add guards for hand-corrupted generated captures. The owner approval/overwrite boundary already rejects duplicates independently. |
| B4: the runner defaults to the historical pass-4 directory | low | patch | The default path is intentional and earlier overwrite objections remain rejected. The new pass-5 packet nevertheless needs its exact capture and audit-only invocation documented. Add those commands using the existing `OUT` override, preserving the historical captures; a new output-directory CLI option is unnecessary. |
| B5: a child can reserialize synthetic receipts without refusal | false | reject | The post-child comparison intentionally checks parsed synthetic approval/label state. Compact serialization leaves that state and the summary's approved/integrated fixture claim unchanged. Real candidate/receipt/workflow bytes are compared separately before and after the child; no real authority or required exact synthetic formatting boundary is bypassed. |
| B6: census output can overwrite a measured Git file after comparison | medium | reject | The report writes follow the measured comparison and do not confine their destinations, so the described caller-selected output can invalidate its unchanged claim. This belongs to independent census maintenance included only by the preserved baseline. The frozen intent expressly forbids census changes; the helper is unchanged in this run and requires a separate maintenance task, as the prior pass-4 V1 scope decision established. |
| B7: census receipt copying follows symlinked parents | medium | reject | `copy_receipts` checks only the final source component with `is_symlink()`; `is_file()` follows an intermediate link. This is the same independently maintained census helper, expressly excluded by the frozen intent. No census change or new story deferral is made. |
| B8: semantic-retention claims exceed name-level evidence | medium | defer | carried: the same per-surface semantic-drift audit and successor decision remain in force; already tracked (`deferred-work.md:1085`). No duplicate entry or approved-byte edit. |
| B9: K01 rows inherit the confidential-UI rationale | low | defer | carried: the same approved-byte defect remains assigned to the K12 successor; already tracked (`deferred-work.md:1054`). No duplicate entry. |
| B10: V03 omits Q08 optional TaskId | low | defer | carried: the same M22/L38/Q08/V03 correction and independent authorization treatment remain assigned to the successor; already tracked (`deferred-work.md:1103`). No duplicate entry. |
| E1: failed audit-only replay retains a successful audit | medium | patch | Same reproduced stale-report defect as B1; grouped only after its independent verdict. |
| V1: failed audit-only replay retains a successful audit | medium | patch | The verification layer filed this under Other findings; the parent's independent reproduction confirms it. Same defect as B1/E1. |

Two direct patch groups survive: audit-only invalidation and the current packet's reproduction commands. Three existing approved-byte deferrals are carried without duplicate entries. Approved artifacts remain unchanged.

Both patch groups were applied by the original implementation agent. Parent verification then passed all 98 tests in both ordinary and synthetic lifecycle runs, all ten exact gate stream checks, fourteen protected artifacts, six symlinked-temp tests, all matrix rows, frozen intent and tracked/untracked whitespace. The [final pass-5 audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass5-20261114/audit.json) binds the final reviewed sources; the completion scan and post-transition replay are retained with the packet.

### Resumed pass-4 build review (2026-11-14)

All three independent layers completed before triage. The snapshot is `/dev/shm/mcpcli-story58-review-2snkthi1.diff`, against the preserved full baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`. It includes earlier independent maintenance commits as well as this story. Parent verification passed 90 tests in both ordinary and synthetic lifecycle runs, all ten exact gate stream checks, all fourteen protected artifacts, matrix coverage, frozen intent, and an audit-only replay.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: audit does not bind mutable workflow bytes | low | reject | The duplicate-status counterexample is real, but the replay audits retained gate streams and current executable/protected inputs; it does not claim mutable workflow text is unchanged. Both default verifiers independently reject duplicate statuses. Binding whole spec/sprint bytes would require a new transition protocol for the workflow's legitimate in-progress/in-review/done edits, beyond a direct correction. Frozen human intent remains bound. |
| B2: protected artifacts can inherit captures after a later HEAD change | medium | patch | The new audit compares protected bytes only with current HEAD. A later commit changing a receipt can therefore inherit older successful streams. Bind capture-time protected hashes and reject a later matching working-tree/HEAD rewrite. |
| B3: failed capture retains an earlier success audit | low | patch | Capture overwrites streams and its manifest but leaves the old audit on failure. Delete that success record before starting the next capture and test the demonstrated failed-rerun case. |
| B4: verification links a stale scan receipt | low | patch | The earlier scan is historical after the parent formatter fix and regenerated streams. Point the current verification claim to a final post-change scan and retain the old receipt as history. |
| B5: explicit-null admission requirement omitted | medium | defer | Confirmed at the pinned declaration's lines 286–293: optional CLR omission does not admit wire null, except FileMutationRequest.byteLength. Approved G3/G4 omit this duty. The frozen scope forbids editing approved bytes; the established K12 successor decision carries this additional correction. No existing explicit-null ledger entry was found. |
| B6: K01 rows use a confidential-UI rationale | low | defer | carried: same approved-byte defect and decision as the earlier reviews; already tracked (`deferred-work.md:1054`). No duplicate entry or approved-byte edit. |
| B7: deferred K12 rows present affirmative replacements | low | defer | carried: same approved-byte replacement-column defect; already tracked (`deferred-work.md:1059`). No duplicate entry. |
| B8: semantic-retention claim exceeds name-level evidence | medium | defer | carried: the per-surface parameter, option, validation and transport audit remains assigned to the K12 successor; already tracked (`deferred-work.md:1085`). No duplicate entry. |
| B9: G2 drops predecessor admission requirements | medium | defer | carried: same egress, envelope-comparison and denied-access omission; already tracked (`deferred-work.md:1111`). No duplicate entry. |
| B10: V03 omits Q08 optional TaskId | low | defer | carried: same M22/L38/Q08/V03 correction; already tracked (`deferred-work.md:1103`). No duplicate entry. |
| E1: generator follows output symlinks | medium | patch | The pending generator writes its fixed outputs without checking files or parent directories for symlinks. The reviewer reproduced an external user document being overwritten. Validate every planned destination before any write, with exact refusal/no-write and removal-sensitive tests. |
| V1: candidate-census receipt-copy corruption is untested | medium | reject | Pre-verified, but belongs to independent maintenance in `evidence/mcpcli-current-ci-2026-11-14`, present only because the original story baseline is preserved. This story's frozen intent explicitly excludes census changes. None of that helper or its tests changed in this resumed run; it needs its own authorized maintenance task. |

The four surviving patch groups are capture provenance, failed-capture invalidation, the final scan citation, and generator destination confinement. One new approved-byte omission is assigned to the K12 successor; five existing deferrals are carried without duplicates.

The original implementation agent applied all four groups and passed all fifteen focused audit/builder tests. Final parent verification passed all 94 tests in both ordinary and synthetic lifecycle runs, all ten exact gate stream checks, all fourteen protected artifacts and their capture-time hashes, all matrix rows, frozen intent, six symlinked-temp tests and whitespace. Both default completion entrypoints and audit-only replay passed again after the status transition. The [final completion scan](../../../../implementation-artifacts/evidence/story-5-8/secret-scan-review-pass4-completion-20261114.json) is clean across 327 files. Spec is done, sprint tracking is review, and no commit or push was performed.

### Build review 1 (2026-11-13)

All three independent layers completed before triage. Each finding below has its own verdict; shared fixes are grouped only after those verdicts. The review snapshot is `/tmp/mcpcli-story-5-8-5grc5k44.diff`.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: absolute owner checkout prevents fresh-clone reproduction | low | reject | The new verifier uses the exact owner checkout already recorded and required by Story 5.7's immutable label register (`verify_labels.py:119`). This documentary packet is reproducible in its recorded workspace; adding checkout configuration for other machines is more than a direct correction and is unlikely to affect this bounded approval run. |
| B2: cumulative label diff rejects intervening source commits | medium | patch | `verify_labels.py:81` compares the delivery revision to the historical label base. A later source-only commit plus a README-only delivery therefore fails the stated delivery check; compare the delivery commit with its parent while retaining the exact README-byte check. |
| B3: omitted ownerFileId drift | medium | patch | The pinned generated-client diff adds optional `FileMutationRequest.ownerFileId` with owner-incarnation semantics alongside both fence fields. Its absence leaves the affected mutation rows' drift evidence incomplete; add the field, semantics, anchors and both-pin check. |
| B4: diagnostic Query heading asserts nonexistent types | low | patch | The heading says CLR type at the pin even for the seven undecorated diagnostic roadmap entries. Correct the heading directly without changing their defer/exclude outcomes. |
| B5: N03 repeats N04 renewal rationale | low | patch | The shared N03/N04 branch describes RenewWorkspaceLock for organization ACL baseline/grant/revoke. Give N03 its own rationale; its lack of a decorated replacement remains unchanged. |
| B6: JsonRequired checked anywhere in Command source | medium | patch | The guard only checks a file-wide substring; other required properties keep it true when the idempotency property's annotation is removed. Check that property's attributes and protect the check with the demonstrated corruption. |
| B7: inferred names do not prove actual client/target links | medium | patch | MCP targets derive from tool names and File CLI targets from leaf names. The report claims call-link verification, but neither detects a changed client call or upload-kind branch; check those existing call sites and add controls. |
| B8: hard-coded group discovery ignores root registrations | medium | patch | The pinned CliApplication registers the seven groups at lines 45–51, but discovery never reads those registrations. An additional registration is invisible to the claimed complete leaf-set check; validate the registered group set and reject unsupported registrations. |
| B9: duplicate JSON members bypass overwrite protection | medium | patch | Ordinary json.loads accepts an approved decision followed by pending, whereas the verifier rejects duplicate members. Apply duplicate rejection before generator writes and cover both protected state files. |
| B10: non-object JSON produces traceback | medium | patch (with E2) | Top-level lists in approval/labels and null/list repository values reach unchecked .get calls. Validate those demonstrated shapes and assert controlled failures through entrypoints. |
| E1: approval can race a running generator | low | reject | A concurrent external approval between the initial pending check and writes can race regeneration. No approval writer or concurrent workflow is part of this run; an update lock/transaction adds state and coordination for an unlikely documentary maintenance race, so the low finding is rejected under the workflow's complexity rule. |
| E2: null/list repository produces traceback | medium | patch (with B10) | The unchecked repository .get call raises AttributeError for both demonstrated values. This is the same malformed-document root cause as B10 and shares its fix. |
| V1: automatic done triggers lack protecting tests | medium | patch | The verification-gap reviewer removed both completion_requested helpers in memory and all 21 tests still passed. Cover spec and sprint done independently through both default verifier entrypoints, with guard-removal controls. |
| V2: Git ancestry calls lack protecting tests | medium | patch | The verification-gap reviewer removed both merge-base calls in memory and all six label tests still passed. Real temporary Git graphs must reject unmerged owner-label and inventory revisions with exact output assertions. |

The surviving findings form 11 small patch groups (B10/E2 share one). They were sent to the original implementation agent together and all were applied. The final full 31-test run and both verifiers pass, and approved-completion still rejects the pending receipt. No intent or specification change was required, and the frozen decisions remain untouched.

### Delivery follow-up review (2026-11-13)

All three independent layers completed before triage. The edge-case and verification-gap layers returned no findings; the verification-gap reviewer reran all 31 tests and both real approved-completion entrypoints successfully. The blind reviewer returned the nine findings below. The [retained review snapshot](../../../../implementation-artifacts/evidence/story-5-8/delivery/review-followup.diff) covers delivery/lifecycle maintenance since the already-reviewed implementation at `cab549c7b06fa4eef08e46cfcde038f62ea81fbf`; the original story baseline remains unchanged.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| D1: synthetic lifecycle source is not a valid completed delivery fixture | false | reject | The proof tests that pending-state test fixtures remain independent of synthetic approved/integrated/done metadata; it does not claim the synthetic delivery passes the acceptance gate. `verification.md` explicitly states that this fixture is test evidence only and that real delivery comes from the separate published revision/blob/README checks. Both real approved-completion captures already pass, so the described false acceptance does not occur. |
| D2: extra integration observation fields are not validated | low | patch | `verify_labels.py` validates the delivery commit and commit byte hash, then independently checks its README bytes and ancestry. The two additional observational fields add no authority and can become misleading; remove them from `labels.json` and retain their observations in the bound delivery evidence. |
| D3: remote readbacks are claimed without retained query output | medium | patch | The readbacks were executed in the delivery orchestration, but their raw stdout was not retained. Capture post-publication `ls-remote` for both repositories and bind the observed revisions and exact published artifact comparisons in `delivery/integration.json`. |
| D4: lifecycle proof hardcodes its original checkout | low | patch | The retained helper would run against the original absolute checkout after copying the packet elsewhere. Derive its root directly from the saved helper's repository location; the recorded owner checkout remains governed by the existing immutable label chain. |
| D5: lifecycle proof writes global temporary filenames and retains temporary references | low | patch | The proof's `/tmp` sidecars are not relative to the retained packet and can be overwritten by another checkout. Write them beside the helper in its task-owned delivery directory and use relative sidecar references. No concurrent approval or locking workflow is added. |
| D6: lifecycle captures lack command/cwd/hash bindings | medium | patch | The pending stdout/stderr are retained, but have no companion command record; the synthetic lifecycle summary does not hash its logs. Bind both captures to their exact command, working directory, exit status and full stream SHA-256s, and retain the helper command for reproduction. |
| D7: test-only README observation rewrite applies to unrelated repositories | low | patch | Both observation wrappers match a command suffix without checking its repository. Restrict substitution to the registered Folders owner checkout and test owner substitution and unrelated-repository pass-through; source/approval/ancestry guards remain unchanged. |
| D8: count=1 prevents the fixture helper from detecting duplicate statuses | low | patch | Both fixture copies claim exactly-one status but cap `re.subn` at one match. Count all matching lines and refuse duplicate workflow status before accepting the modified fixture. |
| D9: sprint comment still presents delivered gates as pending | low | patch | The tracker comment was not yet updated during staged publication. Replace the stale pending statement with the real published completion state and move tracking to review when the build workflow finishes. |

Eight direct patch groups were accepted; one finding was rejected on the explicit fixture/acceptance distinction. No new review deferrals were added. The approved inventory and its authorities remain unchanged, and the existing K12 reconciliation remains open.

### Resumed build review (2026-11-14)

All three independent layers completed before triage. The edge-case layer returned no findings and independently passed the suite. The verification layer passed all 47 tests and both completion commands, then demonstrated an undetected caller-deletion mutation. The blind layer returned ten findings. The full review snapshot is `/tmp/mcpcli-story-5-8-7lmi9bve.diff`, against the preserved baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`; this resumed implementation began at `ab05973f63388447984d9d21742f97700254acdb`.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: missing receipts permit rebuilding an existing approved successor | medium | patch | The builder skips both state checks when their files are absent and derives a pending packet. Refuse missing receipts when the successor exists, with exact-stream/no-write tests; pristine initialization remains supported. |
| B2: SDK end-anchor tightening is absent from approved source drift | low | defer | The pinned client validators changed `$` to `\z`, while the approved inventory omits that tightening. This predates the resumed patches and changes approved documentary bytes; track the correction for the versioned successor, with affected-row analysis before any parity claim. |
| B3: redirect disabling is absent from approved source drift | low | defer | The pinned bearer handler explicitly sets `AllowAutoRedirect = false`, and MCP registration selects it. The approved transport paragraph omits that setting. Track this pre-existing approved-byte omission for the successor; no existing receipt or label is rewritten. |
| B4: mutation drift requiredness and ownerFileId reachability | low | defer | carried: the same approved-byte defect and user decision remain unchanged; already tracked (`deferred-work.md:1064`). No duplicate ledger entry. |
| B5: K01 rationale incorrectly describes its adopted outcome | low | defer | carried: the approved rows and the prior K12-successor decision remain unchanged; already tracked (`deferred-work.md:1054`). No duplicate ledger entry. |
| B6: deferred K12 rows present replace-style routes | low | defer | carried: the same approved replacement-column wording remains reserved for the K12 successor; already tracked (`deferred-work.md:1059`). No duplicate ledger entry. |
| B7: Code Map omits Q17 from its K06 list | low | reject | The implementation and approved diagnostic scope correctly include all seven entries. This finding proposes only editing this build's spec, which the review workflow explicitly rejects; it demonstrates no verifier defect. |
| B8: historical delivery section presents its old workflow state as current | low | patch | Its heading is at the same level as the historical heading, so the old done/review sentence is ambiguous during resumed review. Date and label that section explicitly as historical. |
| B9: absolute owner-checkout reproduction prerequisites are implicit | low | patch | The earlier decision rejecting a configurable-checkout feature remains in force. A direct documentation correction can state the existing owner path and required local objects/refs without changing the immutable register or verifier surface. |
| B10: new command manifest omits executable helper dependencies | low | patch | The captured input list has only four Python files, while the suite imports the lifecycle helper and Story 5.2/5.7 code. Bind those unchanged executable inputs, and include the full set in final verification. |
| V1: source-drift checks can be disconnected from the real owner entrypoint | medium | patch | Pre-verified: deleting `check_source_drift(root,surface)` leaves all 47 tests passing and accepts a copied builder with an invalid recorded tree. Add a real copied-entrypoint corruption test and a caller-deletion control with exact output assertions. |

The five direct patch groups were applied by the original implementation agent and verified by the parent: all 50 tests passed in 46.608 seconds, both real completion entrypoints passed, and AD-23 and whitespace checks passed. Two newly identified omissions in already-approved bytes are recorded under this source spec in the ledger; the three existing K12-successor corrections are carried without duplication. The approved inventory, receipts and delivered labels remain immutable.

### Resumed pass-2 build review (2026-11-14)

All three independent layers completed before triage. The edge-case layer returned no findings. The blind layer returned ten findings; the verification layer demonstrated that deleting the declaration-check invocation leaves all 63 tests passing and permits a corrupted module declaration. The review snapshot is `/tmp/mcpcli-story-5-8-dshza010.diff`, against the preserved baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`; this resumed implementation began at `7fa3df6a6b827f85fba6e12ec22c5efa08034ac8`.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| B1: optimized lifecycle helper can lose its synthetic-state checks | medium | patch | The remaining setup and post-child assertions disappear under Python optimization, so a child that changes the copied label state can leave a successful integrated-fixture claim. Replace the demonstrated checks with explicit failures and test child corruption without a success summary. |
| B2: duplicate status keys with blank values escape counting | medium | patch | `completion_requested` counts only values matching its word pattern; a second empty status key is therefore invisible. Count every exact key occurrence independently of value parsing and extend both copied-entrypoint deletion controls. A new policy validating every sole workflow-state value is unnecessary to correct this duplicate-key defect. |
| B3: V03 omits Q08 optional task context | low | defer | The pinned `GetFolderIndexingStatus` declares optional `TaskId`, while V03's target list omits Q08 and the legacy MCP/CLI adapters send null. This pre-existing approved-byte omission must be accounted for in the K12 successor, including affected M22/L38/Q08/V03 rows and the independent authority treatment. Ledger grep found no matching entry before append. |
| B4: Python reproduction prerequisite omits the minimum version | low | patch | The helpers use `Path.is_relative_to`, so the documented prerequisite must state Python 3.9 or newer. This is a direct documentation correction. |
| B5: K01 rows inherit a contradictory K12 rationale | low | defer | carried: the same approved-byte defect and owner decision remain unchanged; already tracked (`deferred-work.md:1054`). No duplicate entry or approved-byte edit. |
| B6: deferred K12 rows still present affirmative replacement routes | low | defer | carried: the same blocked-candidate wording remains reserved for the K12 successor; already tracked (`deferred-work.md:1059`). No duplicate entry. |
| B7: mutation drift omits fence requiredness and misattributes ownerFileId | low | defer | carried: the same approved-byte defect and successor decision remain unchanged; already tracked (`deferred-work.md:1064`). No duplicate entry. |
| B8: semantic-retention claims exceed name-level drift evidence | medium | defer | carried: the per-surface semantic drift audit remains assigned to the K12 successor; already tracked (`deferred-work.md:1085`). No duplicate entry. |
| B9: approved inventory retains its pending self-description | low | defer | carried: approved metadata and anchors remain immutable and the effective receipt is linked; the successor correction is already tracked (`deferred-work.md:1090`). No duplicate entry. |
| B10: collective story suffix misattributes G1/G2 | low | defer | carried: each gap's owning story will be corrected in the approved successor; already tracked (`deferred-work.md:1095`). No duplicate entry. |
| V1: declaration checks can be disconnected from the owner entrypoint | medium | patch | Pre-verified: deleting `check_declarations(root,old,new,decl,surface)` leaves all 63 tests passing and accepts a pinned module changed from String to Ulid. Add a copied-entrypoint corruption test and caller-deletion control with exact streams. |

The original implementation agent applied all four patch groups and passed seven focused tests. Parent verification then passed all 65 tests in both ordinary and synthetic-lifecycle runs, plus three focused tests under a symlinked temporary directory, both real completion entrypoints, AD-23 and whitespace checks. The final [command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass2-final-20261114/commands.json) binds the executed sources and exact streams. One new approved-byte omission was assigned to the K12 successor; six existing deferrals were carried without duplicate ledger entries.

### Resumed pass-3 build review (2026-11-14)

All three independent layers completed before triage. The review snapshot is the full diff against the preserved baseline `a92a2969db6903b8c6cca7e437446167e135ec9d`, including the untracked pass-3 packet (16,722 lines). This resumed implementation began at `733fc7114a572758c67a0fdb2e55e128c1c3044b`. The parent reran all 75 tests, both real completion entrypoints, AD-23 and `git diff --check`, and all passed. A `--no-index --check` of every untracked file was also clean.

| Finding | Verdict | Route | Evidence and decision |
| --- | --- | --- | --- |
| V1: an unreadable historical predecessor object is treated as absent | medium | patch | Pre-verified. Deleting `require(historical.returncode in {0,1}, …)` (`verify_amendment.py:199`) leaves every test passing. A corrupt `e2252f29` object makes `rev-parse` exit 128, which then skips the tree binding and passes. Add an exit-128 `subprocess.run` fake with the exact `cannot inspect historical predecessor object` refusal and a removal control. |
| V2: completion-mode owner drift reporting is untested | medium | patch | Pre-verified. `test_current_owner_drift_is_report_only` covers only the pending arm. Every completion fixture pins `origin/main` to the delivered README. The real packet always runs in completion mode, so changing or hardening `verify_labels.py:97-98` goes unnoticed. Add an `existing_graph_fixture` variant whose owner `origin/main:README.md` differs. Assert `(0, integrated PASS, 'reported: … differs from delivered candidate\n')`. |
| E2: guard-removal helper edits real sources in place and survives signals unrestored | medium | patch | Confirmed at `review-pass3-20261114/guard-removal.py:59-81`. `finally` does not run on SIGTERM/SIGHUP/SIGKILL, although the docstring promises restoration "also on interruption". A leftover mutation is a deleted guard, which every default gate still passes. Concurrent sessions in this workspace have committed working-tree edits mid-task. Run the mutations and child suites inside a `workspace_view(pending=False)` copy, as `delivery/lifecycle-proof.py` does, so real sources are never written. |
| B3: helper mutates tracked verifier sources and records no overlap window | medium | patch (with E2) | Same in-place-mutation defect as E2, with the same fix. |
| E1: helper counts any nonzero exit as a detected mutation | low | patch | `guard-removal.py:75` sets `detected` to `returncode != 0`. On Python 3.12+ a `-k` filter that matches nothing exits 5, and an import or `setUpClass` error exits 1. The retained report is sound, because all 21 runs show `FAILED (failures=…)` with assertion lines. A rerun after a test rename would still misreport. Require at least one test run, a `failures=` count, no `errors=`, and a recorded assertion line. |
| B2: helper detection criterion and interpreter-dependent exit | low | patch (with E1) | Same detection-criterion defect as E1. |
| B2 (second claim): "each encoding fix reverted" overstates the helper | low | patch | `verification.md:91` says each encoding fix was reverted. The helper reverts `:265` and `build_candidate.py:512` alone, but `verify_amendment.py:285`, `:286` and `build_candidate.py:357` only together (`guard-removal.py:33-40`). Add the individual mutations so the claim holds. The V layer showed each read is individually protected. |
| E3: lifecycle proof does not re-check the fixture candidate after the child | low | patch | `delivery/lifecycle-proof.py:53-54` compares `B.NEW` only before the child. The post-child checks (`:62-66`) cover receipt, labels and workflow but not the candidate. The summary still reports `candidateSha256`. Add `B.NEW` to the post-child comparison, with a child-mutation test asserting refusal and an empty delivery folder. |
| B5: candidate not re-checked after the child | low | patch (with E3) | Same defect as E3. |
| V other: the suite and lifecycle proof need a UTF-8 locale | low | patch | Verified by the V and B layers. Under `LC_ALL=C -X utf8=0`, `setUpClass` (`test_verify_amendment.py:333-334`) and `workflow_status` (`:69-73`) raise `UnicodeDecodeError`. The pass-3 fix and its child-process test cover only the entrypoint gates. `verification.md:21` does not state the requirement. Smallest fix: state in the prerequisites that the unittest suite and lifecycle proof require a UTF-8 locale, while both verifier entrypoints also run under an ASCII locale. |
| B1: suite and lifecycle proof fail under a non-UTF-8 locale | low | patch (with V other) | Same root cause and fix as V other. |
| E6: `workflow_status` uses the locale codec | low | patch (with V other) | Same root cause and fix as V other. |
| B10: closure audit does not cover the final manifest | low | patch | `review-pass3-20261114/audit.json` records `capturedCommandStreamsVerified: 10`, while `commands.json` holds 13 commands. The three after-closure reruns are unaudited. Recompute the audit after the last command, over every captured stream. |
| B4: G3 and G4 also lost 1.0.0 or 5.12 gate requirements | medium | defer | Confirmed in approved bytes. 1.1.0 G4 (`folders-migration-inventory-v1.1.0.md:91`) drops 1.0.0's "McpCli v1 queries carry no extensions/freshness arguments; a Contracts payload works only if an approved handler translates its semantics" (`folders-migration-inventory-v1.md:90`). 1.1.0 G3 (`:90`) omits the 5.12 admission rules (`declarations.md:179-182`). This predates these patches; route it to the K12 successor in a new ledger entry. |
| E4: lifecycle summary records the default helper command, not the actual invocation | low | reject | Each packet's `commands.json` records the exact `main(delivery=…)` invocation that produced its summary. The summary's `helper` field documents the default entrypoint. A replay that overwrites `delivery/` is the settled pass-1 E8/pass-2 E3 point. |
| B6: retained summaries name a command that did not produce them | low | reject | Same as E4. |
| E5: the child suite has no timeout | low | reject | An unlikely stall in an interactively run helper. A timeout adds a parameter and a failure branch, and the recorded runs bound their outer process. |
| E7: builder delimiter splits scan the whole file when a delimiter is absent at a new pin | false | reject | Both pins are immutable, and the delimiters exist at them (the pinned client-link checks pass and their changed-source tests detect altered links). Hardening for a new pin is the pass-3 builder-guard deferral already in the ledger. |
| E10: drift-evidence anchors take the first file match at a new pin | false | reject | At the immutable pins every cited anchor resolves to the named property, and the approved bytes bind the builder output. Re-pin hardening is the same existing deferral. |
| E8: register rows with extra fields or relocated identical artifacts pass completion | low | reject | The integrated register is published at `c3bd5b9` and immutable. Every consumed field is compared with the builder output and the owner graph, and relocated paths must stay inside the repository with identical bytes. Extra fields carry no authority (pass-2 V5). |
| E9: missing register keys produce bare `KeyError` refusals | low | reject | They fail loudly with exit 1 on damaged immutable inputs. Shape guards for each key add complexity. The missing-path backstop `FAIL: 'path'` is already pinned by test. |
| B7: list/object decision or state values produce `TypeError` text | low | reject | Same reason as E9. `read_json` rejects non-object documents, and these values occur only in a damaged receipt or register. |
| E11: an exception after sidecar writes leaves new sidecars beside a stale summary | false | reject | The cited raise paths are unreachable from the shown callers. `root` defaults to `SCRIPT.parents[5]`, so `SCRIPT.relative_to(root)` cannot raise, and no caller passes another root. A failed summary write is the same disk failure that would interrupt the sidecar writes. |
| E12: pass-3 review row says "Thirteen" backstopped guards but lists 11 | low | reject | The row miscounts: it names 11 sites, and `verification.md` correctly says eleven. Fixing it means editing this build's spec, which this review rejects. Code review pass 4 can correct its own record. |
| B8: the spec's Verification section describes the pending lifecycle | low | reject | Its fix edits this build's spec. |
| B9: whitespace gate skipped the untracked pass-3 packet | false | reject | `git diff --no-index --check` over every untracked file reports nothing, so no whitespace defect escaped. Final verification will include the new files. |
| B11: the root K12 ledger entry does not index the folded-in entries | low | reject | Every folded entry names the "K12 reconciliation successor" under a spec-5-8 heading, and Story 5.11 reconciles every intra-epic deferral. Editing the existing entry would add a duplicated index. |

The original implementation agent applied all eight patch groups and passed the eight tests covering the edited files. It also reran the isolated-copy guard-removal helper, which detected 27 of 27 mutations with the real sources unchanged. Parent verification then passed:
- all 77 tests in both the ordinary and synthetic-lifecycle runs, with no skips;
- both real completion entrypoints under the UTF-8 and ASCII locales, and AD-23;
- five focused tests under a symlinked temporary directory;
- `git diff --check` and an untracked-file whitespace check.

The final [command manifest](../../../../implementation-artifacts/evidence/story-5-8/review-pass3-final-20261114/commands.json) and [closure audit](../../../../implementation-artifacts/evidence/story-5-8/review-pass3-final-20261114/audit.json) bind the executed sources, the exact streams, matrix coverage, the protected bytes and the frozen intent. One pre-existing approved-byte omission (G3/G4) was assigned to the K12 successor under a new ledger heading.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R12 (FR-21).

As the Folders owner,
I want the Folders inventory re-pinned to current source and amended with the Story 5.2 outcomes, the Folders owner's eligibility decisions and named decorated types, and an explicit owner approval,
So that every Folders tool, resource, CLI leaf, and variant has a current disposition before any replacement or retirement is planned.

**Requirements:** FR21; MR3, MR4, MR5, MR6, MR7. **Dependencies:** Story 5.2; Hexalith.Folders Story 5.12 (cross-repository prerequisite): the owner-recorded eligibility decision for each candidate, the decorated types merged on Folders `main`, and the accepted behavior losses.

**Acceptance Criteria:**

**Given** the Folders 1.0.0 inventory and the drift recorded by technical inventory G3 (PS10),
**When** it is re-pinned to its current root-declared reference at a Folders revision that contains the Hexalith.Folders Story 5.12 types,
**Then** a new version records every added, removed, or changed tool, resource, CLI leaf, and variant with anchors at the new pin,
**And** unchanged rows say so explicitly.

**Given** the Story 5.2 outcomes, the 48 roadmap candidates C01–C13 and Q01–Q35, and Hexalith.Folders Story 5.12's eligibility record,
**When** rows are re-dispositioned,
**Then** each eligible candidate becomes `replace` with its decorated CLR type as merged at the re-pin, the explicit `Hexalith.Folders.Commands.*` wire name for a Command, its exact Gateway route, and its eligibility, and each other candidate becomes `withdraw` with owner rationale or `defer` with a named gap,
**And** `include` appears only with `replace`, and a candidate counts as `replace` only once its decorated type exists in Folders source at the re-pin; a type named only in a plan or a draft does not count.

**Given** Folders legacy lowercase identifiers, `sha256` idempotency keys, and the `taskId` extension,
**When** their treatment is recorded,
**Then** envelope correlation and idempotency keys follow McpCli's canonical uppercase ULID rule, payload identifiers follow the Module's declared Identifier Kind, and task context travels only as Payload properties, through `actorProperty`, or in allowed Envelope extensions,
**And** any legacy format the target cannot accept stays a named gap or an owner-approved change with migration evidence, never a silent conversion.

**Given** the behavior losses the Folders owner accepted through Hexalith.Folders Story 5.12, which are V04 local-file input (`--file` path and stdin), V07 `--allow-auto-key`, V09 credential precedence, and the R01 and R02 resources under the Story 5.2 resource outcome,
**When** the amendment records them,
**Then** each loss is an owner-approved variant change that names its rationale, the replacement experience, and the rows it affects, and the rest of V09 (legacy exit codes 64–77 and human output) is either accepted the same way or kept as a named gap,
**And** a loss the owner has not accepted keeps its variant and rows `defer`.

**Given** gaps G1–G6,
**When** the amendment is produced,
**Then** each names its owning Hexalith.Folders story (G1: 5.12; G2 and G3: 5.13; G4 and G5: 5.14; G6: 5.10) and its status at the re-pin,
**And** an open gap does not prevent `replace`, which records intended scope (migration plan "Approval limits"); G1–G5 remain enrollment prerequisites for the rows they govern, and G6 remains a retirement prerequisite, because Hexalith.Folders Story 5.10 proves it through the enrolled McpCli.

**Given** Story 5.11 has already published a plan version that indexes Folders 1.0.0,
**When** this amendment is approved,
**Then** a new AI.Tools `plan_version` indexes it with a moved `inventory_revision` (MR7),
**And** otherwise Story 5.11 indexes it.

**Given** a removal gate that the amendment changes,
**When** the amendment is approved,
**Then** if Story 5.5 has already labeled the affected surface, that compatibility label is updated upstream before the amendment counts as complete,
**And** otherwise the amendment completes without a label change, and Story 5.5 labels the surface from the latest approved inventory version.

**Given** owner approval,
**When** it is recorded,
**Then** it names the Folders roles it covers under the single-maintainer model and supersedes the 1.0.0 session approval,
**And** this story enrolls nothing, so a machine-readable release inventory arrives only with a later enrollment.
