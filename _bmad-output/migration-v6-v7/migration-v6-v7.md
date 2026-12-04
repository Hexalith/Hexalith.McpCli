---
type: migration
title: Hexalith.McpCli BMad Method v6 to v7
status: done
created: 2026-12-04
---

# Hexalith.McpCli BMad Method v6 to v7

## Decision and scope

Approved by the maintainer on 2026-12-04, including carrying Stories 5.26–5.28 into v7 and preserving the release evidence in place. The approved moves and checks are complete.

- Migrate Method v6 artifacts to the v7 initiative/ticket layout. `epics.md`, `sprint-status.yaml`, numbered build specs and the dated PRD, brief and architecture folders match v6. No active initiative, v7-preview breakdown or 6.13 pre-release spec folder matched. This is a layout migration, with no change to product behavior or claims.
- Use `_bmad-output/planning-artifacts` (110 files) and `_bmad-output/implementation-artifacts` (18,364 files) as the confirmed configured sources unless the owner supplies another. One McpCli initiative is sufficient. Keep the ticket store in the existing repository. No new workspace, store repository, dependency changes, or push.
- Carry the current work into v7 as requested on 2026-12-04. Preserve 5.26 and 5.28 as `in-progress` and map 5.27 from tracker `review` to `in-review`. Its individual file says `done`. Preserve that disagreement as evidence and do not infer acceptance from the migration. Keep all existing dated and numbered versions, with historical originals archived where the migration replaces them.
- Use the default treatment for the unstarted 6.1 build record. Fold its intent and criteria into the entry, archive the draft unchanged and create no live plan. Keep 6.2–6.4 as entries without plans. Retain all standalone builds as direct inputs at their existing paths unless explicitly joined below. Leave unrelated artifacts where they are.
- The preservation of current repository-relative release evidence paths below is a proposed repository-specific exception to moving that evidence. Approval also confirms the epic completion checks below and authorizes the migration's staged moves and local checkpoint commits. The preceding draft did not stage or change source artifacts. The approved execution changed only the BMad artifact tree and the local active-initiative setting.

## Recovery copy

`.v6-v7-migration-backup-20261204-1955/` contains `_bmad/` (54 regular files) and the entire `_bmad-output/` (18,480 regular files), including untracked and ignored contents. Verified paths, file modes, symlink targets if any, and SHA-256s. Its local `.gitignore` contains `*`, and `git check-ignore` confirmed the backup is excluded. It will never be staged, committed, moved, or edited. The two copied source directories give the complete recursive file inventory used to verify the migration.

## Proposed tree and file moves

```text
_bmad-output/
  initiative-mcpcli/
    initiative-mcpcli.md
    brief-mcpcli-2026-09-21/brief-mcpcli-2026-09-21.md
    prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md
    architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
    sprint-change-proposal-<existing-stem>/<existing-stem>.md
    spec-epic-3-output-contract-remediation/{README.md,SPEC.md}
    deferred-work.md
    tickets/tickets.toml
    tickets/epic-<slug>/epic-<slug>.md
    tickets/epic-<slug>/tickets/tickets.toml
    tickets/epic-<slug>/tickets/story-<tracked-slug>-plan.md
    archive-v6/
  backlog/.gitkeep
  archive/.gitkeep
  migration-v6-v7/migration-v6-v7.md
```

- Move the three document run folders whole, including companion documents, reviews, and memlogs. Drop the grouping directories when empty. Rename only the main file and add missing v7 document frontmatter. Put all seven flat sprint change proposals into same-stem folders, preserving their versions. Move `specs/spec-epic-3-output-contract-remediation/` as a whole; it ties directly to Epic 3 and has no `stories.yaml`. Keep its `SPEC.md` and supply a `README.md` router. The same-named Markdown file proposed in the draft matches the installer’s pre-release fold detector, which would misidentify this classic `SPEC.md` run as an old ticket spec. The run is a historical companion of v7 Epic 3 and its name, contents and memlog are retained. No split-spec stories or 6.13 pre-release folders were found.
- Archive the original `epics.md`, `sprint-status.yaml`, six `epic-*-context.md` caches, the folded 6.1 draft, and the superseded build records listed below under `initiative-mcpcli/archive-v6/`, byte for byte. Move the original four completed retrospectives into their associated epic, using the v7 retrospective filenames and no invented verdict. Preserve all open/in-progress sprint actions with owner and epic in initiative Notes. Move `deferred-work.md` without changing ledger entries and preserve path compatibility for old references where needed. Place `query-spike-2-5.md` with Epic 2 unless exact-path dependencies require the original to stay as a snapshot.
- Keep `implementation-artifacts/evidence/` and all `*-migration-inventory-*` source files at their exact v6 paths, including drafts, unchanged. Approvals, release evidence, an executable Parties safety test and `.gitattributes` refer to existing paths or bytes. The initiative and live plans can reference these files without revoking owner approvals or normalizing protected evidence. Keep `party-mode/` and TEA-owned `test-artifacts/` where they are. Keep the other unnumbered `spec-*.md` as direct build inputs at current paths, rather than inventing backlog tickets. The joined 5.24 record is the exception. No older artifact is deleted.
- Preserve repository-local old-path snapshots for moved files referenced by live path-sensitive consumers outside the store, and for byte-bound artifacts protected by existing rules. Prefer an unchanged tracked snapshot at the original path over symlinks, redirects, or edits to release receipts, tests or `.gitattributes`. Any unresolved old path that cannot be kept this way is reported separately. Restore snapshots from the verified backup after the corresponding `git mv`, then verify their paths and bytes. The snapshots are compatibility evidence, not v7 status records. Do not copy raw pinned evidence into the live tree or change its links.

## Ticket contract and completion checks

Use the installed PO ticket template. Create one initiative from the PRD vision, constraints, FR-1 through FR-22, cross-cutting NFRs and success signals. Create six epics in source order. Their requirements trace to the PRD through the v6 coverage map, preserving shared requirements and the explicit criteria, boundaries and dependencies. Keep external owner prerequisites explicit in the ticket text, never as fabricated local ticket IDs. Map only evidenced local blocking dependencies to `after`, and validate the graph. Every story entry keeps its numeric ID, `v6_key`, title, intent, original acceptance criteria, verification, traced `covers`, and explicit prerequisites. Do not write separate epic story ticket files. The live plan owns build status, type and trusted baseline/review evidence. Report every absent trustworthy baseline, with no substitution of current HEAD.

| Epic | v6 state | Coverage | Proposed done when |
| --- | --- | --- | --- |
| 1 | done | FR-1–8 and the FR-20 vector contract | Module authors can declare and diagnose operations, deterministic discovery and schema work, and the vector authoring contract is proven. |
| 2 | done | FR-11–19 | Operators configure the CLI, discover operations, safely execute through the Gateway, and receive the documented profiles, output, error and read-only behavior. |
| 3 | done | FR-9–10 and MCP carriage of FR-11, FR-12 and FR-19 | The generic stdio surface exposes the agreed tools and result/error schemas with CLI parity and read-only filtering. Preserve the historical output-contract remediation and verdict. |
| 4 | done | FR-20–22 | First-increment inventories, dependency policy, loopback and live parity proofs, the authoritative freeze rule and paired v1 release evidence are traceable. Preserve the retrospective verdict and outstanding follow-ups. |
| 5 | in-progress | FR-20–22 | Replacement parity and authorization, approved dispositions, and eligible retirements are verified or explicitly deferred with owner gates. Existing exceptions and the conditional SM-3 deadline remain in force. |
| 6 | backlog | FR-20–21 | Enroll Folders, qualify dual-head parity, verify owner retirement and record it in the shared migration plan. Keep upstream and Epic 5 prerequisites visible. |

## Story mapping

The target for each plan below is `initiative-mcpcli/tickets/epic-<slug>/tickets/`. Entries live in that directory's `tickets.toml`. Plan status totals are {'done': 65, 'in-progress': 2, 'in-review': 1, 'backlog': 4}. `backlog` means entry only.

| v7 entry | v6 key | Status | Plan filename or treatment |
| --- | --- | --- | --- |
| 1.1 | `1-1-declare-a-module-and-its-operations` | `done` | `story-declare-a-module-and-its-operations-plan.md` |
| 1.2 | `1-2-enroll-a-contracts-package-by-reference` | `done` | `story-enroll-a-contracts-package-by-reference-plan.md` |
| 1.3 | `1-3-derive-the-operation-s-json-schema` | `done` | `story-derive-the-operation-s-json-schema-plan.md` |
| 1.4 | `1-4-discover-valid-operations-in-one-catalog` | `done` | `story-discover-valid-operations-in-one-catalog-plan.md` |
| 1.5 | `1-5-diagnose-catalog-declarations` | `done` | `story-diagnose-catalog-declarations-plan.md` |
| 1.6 | `1-6-inspect-description-quality` | `done` | `story-inspect-description-quality-plan.md` |
| 1.7 | `1-7-warn-on-missing-operation-descriptions-at-build-time` | `done` | `story-warn-on-missing-operation-descriptions-at-build-time-plan.md` |
| 1.8 | `1-8-define-and-validate-the-conformance-vector-contract` | `done` | `story-define-and-validate-the-conformance-vector-contract-plan.md` |
| 2.1 | `2-1-inspect-effective-session-settings` | `done` | `story-inspect-effective-session-settings-plan.md` |
| 2.2 | `2-2-add-and-select-a-private-profile` | `done` | `story-add-and-select-a-private-profile-plan.md` |
| 2.3 | `2-3-update-and-remove-profiles-safely` | `done` | `story-update-and-remove-profiles-safely-plan.md` |
| 2.4 | `2-4-browse-the-catalog-from-the-cli` | `done` | `story-browse-the-catalog-from-the-cli-plan.md` |
| 2.5 | `2-5-run-a-valid-query-through-the-gateway` | `done` | `story-run-a-valid-query-through-the-gateway-plan.md` |
| 2.6 | `2-6-validate-and-page-query-calls` | `done` | `story-validate-and-page-query-calls-plan.md` |
| 2.7 | `2-7-submit-a-command-once` | `done` | `story-submit-a-command-once-plan.md` |
| 2.8 | `2-8-protect-command-identity-and-extensions` | `done` | `story-protect-command-identity-and-extensions-plan.md` |
| 2.9 | `2-9-explain-execution-failures-with-stable-documents` | `done` | `story-explain-execution-failures-with-stable-documents-plan.md` |
| 2.10 | `2-10-refuse-writes-in-read-only-mode` | `done` | `story-refuse-writes-in-read-only-mode-plan.md` |
| 2.11 | `2-11-keep-cli-output-and-exit-codes-predictable` | `done` | `story-keep-cli-output-and-exit-codes-predictable-plan.md` |
| 3.1 | `3-1-discover-operations-through-a-fixed-mcp-surface` | `done` | `story-discover-operations-through-a-fixed-mcp-surface-plan.md` |
| 3.2 | `3-2-run-the-mcp-server-over-clean-stdio` | `done` | `story-run-the-mcp-server-over-clean-stdio-plan.md` |
| 3.3 | `3-3-execute-calls-with-structured-mcp-results` | `done` | `story-execute-calls-with-structured-mcp-results-plan.md` |
| 4.1 | `4-1-approve-the-parties-migration-inventory` | `done` | `story-approve-the-parties-migration-inventory-plan.md` |
| 4.2 | `4-2-approve-the-folders-migration-inventory` | `done` | `story-approve-the-folders-migration-inventory-plan.md` |
| 4.3 | `4-3-approve-projects-and-frontcomposer-migration-inventories` | `done` | `story-approve-projects-and-frontcomposer-migration-inventories-plan.md` |
| 4.4 | `4-4-approve-chatbot-and-memories-migration-inventories` | `done` | `story-approve-chatbot-and-memories-migration-inventories-plan.md` |
| 4.5 | `4-5-gate-module-coverage-against-the-approved-inventory` | `done` | `story-gate-module-coverage-against-the-approved-inventory-plan.md` |
| 4.6 | `4-6-publish-the-bootstrap-decoration-package` | `done` | `story-publish-the-bootstrap-decoration-package-plan.md` |
| 4.7 | `4-7-enforce-the-production-dependency-boundary` | `done` | `story-enforce-the-production-dependency-boundary-plan.md` |
| 4.8 | `4-8-make-tenants-gateway-ready-for-v1` | `done` | `story-make-tenants-gateway-ready-for-v1-plan.md` |
| 4.9 | `4-9-declare-parties-commands-for-the-gateway` | `done` | `story-declare-parties-commands-for-the-gateway-plan.md` |
| 4.10 | `4-10-add-parties-queries-and-pin-complete-coverage` | `done` | `story-add-parties-queries-and-pin-complete-coverage-plan.md` |
| 4.11 | `4-11-prove-both-heads-agree-against-a-loopback-gateway` | `done` | `story-prove-both-heads-agree-against-a-loopback-gateway-plan.md` |
| 4.12 | `4-12-compose-the-v1-live-test-topology` | `done` | `story-compose-the-v1-live-test-topology-plan.md` |
| 4.13 | `4-13-test-every-vector-against-live-gateway-semantics` | `done` | `story-test-every-vector-against-live-gateway-semantics-plan.md` |
| 4.14 | `4-14-make-the-live-semantic-lane-blocking-in-ci` | `done` | `story-make-the-live-semantic-lane-blocking-in-ci-plan.md` |
| 4.15 | `4-15-publish-the-no-new-server-rule` | `done` | `story-publish-the-no-new-server-rule-plan.md` |
| 4.16 | `4-16-stage-and-validate-the-paired-packages` | `done` | `story-stage-and-validate-the-paired-packages-plan.md` |
| 4.17 | `4-17-verify-the-operator-setup-experience` | `done` | `story-verify-the-operator-setup-experience-plan.md` |
| 4.18 | `4-18-publish-the-validated-package-pair` | `done` | `story-publish-the-validated-package-pair-plan.md` |
| 5.1 | `5-1-inventory-eventstore-admin-and-technical-tool-operations` | `done` | `story-inventory-eventstore-admin-and-technical-tool-operations-plan.md` |
| 5.2 | `5-2-decide-generic-non-gateway-capability-contracts` | `done` | `story-decide-generic-non-gateway-capability-contracts-plan.md` |
| 5.3 | `5-3-enroll-replacement-contracts-and-profiles` | `done` | `story-enroll-replacement-contracts-and-profiles-plan.md` |
| 5.4 | `5-4-prove-shared-head-parity-and-safety` | `done` | `story-prove-shared-head-parity-and-safety-plan.md` |
| 5.5 | `5-5-retire-legacy-packages-and-platform-routes` | `done` | `story-retire-legacy-packages-and-platform-routes-plan.md` |
| 5.6 | `5-6-reject-new-proprietary-surfaces-in-ci` | `done` | `story-reject-new-proprietary-surfaces-in-ci-plan.md` |
| 5.7 | `5-7-re-disposition-eventstore-admin-and-technical-tool-inventori` | `done` | `story-re-disposition-eventstore-admin-and-technical-tool-inventori-plan.md` |
| 5.8 | `5-8-refresh-and-re-disposition-the-folders-inventory` | `done` | `story-refresh-and-re-disposition-the-folders-inventory-plan.md` |
| 5.9 | `5-9-refresh-and-re-disposition-projects-and-frontcomposer-invent` | `done` | `story-refresh-and-re-disposition-projects-and-frontcomposer-invent-plan.md` |
| 5.10 | `5-10-refresh-and-re-disposition-chatbot-and-memories-inventories` | `done` | `story-refresh-and-re-disposition-chatbot-and-memories-inventories-plan.md` |
| 5.11 | `5-11-reconcile-product-claims-and-the-migration-plan` | `done` | `story-reconcile-product-claims-and-the-migration-plan-plan.md` |
| 5.12 | `5-12-gate-enrolled-modules-by-operation-shape` | `done` | `story-gate-enrolled-modules-by-operation-shape-plan.md` |
| 5.13 | `5-13-restore-the-native-dependency-audit-and-live-ci` | `done` | `story-restore-the-native-dependency-audit-and-live-ci-plan.md` |
| 5.14 | `5-14-restore-the-proprietary-surface-census-gate` | `done` | `story-restore-the-proprietary-surface-census-gate-plan.md` |
| 5.15 | `5-15-bind-paired-release-acceptance-to-the-published-candidates` | `done` | `story-bind-paired-release-acceptance-to-the-published-candidates-plan.md` |
| 5.16 | `5-16-protect-profile-credential-entry-and-transport` | `done` | `story-protect-profile-credential-entry-and-transport-plan.md` |
| 5.17 | `5-17-validate-gateway-command-acknowledgments` | `done` | `story-validate-gateway-command-acknowledgments-plan.md` (minimal; source build record missing) |
| 5.18 | `5-18-reject-non-ascii-public-tenant-input-before-normalization` | `done` | `story-reject-non-ascii-public-tenant-input-before-normalization-plan.md` |
| 5.19 | `5-19-enforce-the-profile-size-limit-before-replacement` | `done` | `story-enforce-the-profile-size-limit-before-replacement-plan.md` |
| 5.20 | `5-20-detect-unsupported-linux-process-supervision` | `done` | `story-detect-unsupported-linux-process-supervision-plan.md` |
| 5.21 | `5-21-qualify-populated-projects-reads-and-access-denial` | `done` | `story-qualify-populated-projects-reads-and-access-denial-plan.md` |
| 5.22 | `5-22-validate-gateway-query-paging-in-both-heads` | `done` | `story-validate-gateway-query-paging-in-both-heads-plan.md` (minimal; source build record missing) |
| 5.23 | `5-23-protect-profile-files-from-cli-result-output` | `done` | `story-protect-profile-files-from-cli-result-output-plan.md` |
| 5.24 | `5-24-reject-invalid-default-query-ids-at-catalog-admission` | `done` | `story-reject-invalid-default-query-ids-at-catalog-admission-plan.md` |
| 5.25 | `5-25-fail-fast-and-reorder-product-ci-gates` | `done` | `story-fail-fast-and-reorder-product-ci-gates-plan.md` |
| 5.26 | `5-26-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci` | `in-progress` | `story-remove-ci-script-self-tests-and-cold-cache-rebuilds-from-product-ci-plan.md` |
| 5.27 | `5-27-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution` | `in-review` | `story-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution-plan.md` |
| 5.28 | `5-28-propose-upstream-hexalith-cicd-job-split-for-parallel-lanes` | `in-progress` | `story-propose-upstream-hexalith-cicd-job-split-for-parallel-lanes-plan.md` |
| 6.1 | `6-1-enroll-the-folders-contracts-release` | `backlog` | Entry only; fold and archive v6 draft |
| 6.2 | `6-2-prove-folders-shared-head-parity-and-safety` | `backlog` | Entry only |
| 6.3 | `6-3-verify-the-folders-legacy-retirement-and-update-its-labels` | `backlog` | Entry only |
| 6.4 | `6-4-record-the-folders-retirement-in-the-migration-plan` | `backlog` | Entry only |

Epic folders, in order:

- 1. `epic-module-authors-can-publish-discoverable-operations`
- 2. `epic-operators-can-configure-and-run-operations-from-the-terminal`
- 3. `epic-agents-can-use-one-generic-mcp-server`
- 4. `epic-maintainers-can-verify-and-release-v1-coverage`
- 5. `epic-migrate-and-retire-proprietary-hexalith-mcp-and-cli-surfaces`
- 6. `epic-replace-and-retire-the-folders-cli-and-mcp-server`

- Story 5.4: join both builds into one plan. The newest recorded change is `spec-5-4-prove-persisted-actor-attribution.md` (`a8c6b340`), used as the surviving base. Carry the original story criteria, main build and prior review history into the plan, and retain the other file in the v6 archive. Preserve both work outcomes and do not flatten their distinct scopes or baselines.
- Story 5.25: join the numbered `-2` follow-up as the surviving plan, with the original build and all applicable criteria under Prior builds. Archive the original unchanged.
- Story 5.24: join `spec-reconcile-deferred-query-contract.md` to its numbered story based on the tracker and the record's explicit cross-reference. Keep a compatibility snapshot only if a path-sensitive reference needs it.
- Stories 5.17 and 5.22 have a done status but no matched build record. Write minimal done plans citing the tracker, preserving the original criteria and disclosing the missing records and baselines. Do not add a new implementation or acceptance claim.

Differences between build-file and tracker state, before reconciliation:

- `spec-5-27-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution.md` — file `done`, tracker `review`. Resolved as `in-review`, with the original build record retained byte for byte at its approved old evidence path and in `archive-v6/`.
- `spec-6-1-enroll-the-folders-contracts-release.md` — file `draft`, tracker `backlog`. Fold the draft and preserve backlog status.

## Live paths, config, and repository actions

- Search all live source paths, project-relative paths and moved files' relative links before moving. Rebase `inputDocuments`, `sources`, `companions`, References and prose links to their actual destinations. Archive contents and retained original evidence remain unchanged. Preserve existing line anchors for immutable source/approval references. Distinguish broken-before links from links introduced by the migration. Review historical links without changing their meaning or reviving archived status.
- Write `[core] active_initiative = "initiative-mcpcli"` only in `_bmad/custom/config.user.toml`. Existing `core.output_folder` already points to the store. No moved TEA path or team override was found. Leave installer-owned `_bmad/` files, the old `modules.bmm` inputs and shims to `bmad setup`. The migration script's read-only cleanup report found installer leftovers and old config keys, but no retired PO customizations to clean. Do not use blanket `--clean` to remove files outside this scope.
- With approval, keep history with `git mv` for tracked files and ordinary moves for untracked files that are in scope. Use nonempty local checkpoint commits for the documented migration steps, validating each exact message with the repository's pinned commitlint before use. Starting point is clean `main` at `b1575612`, already a committed checkpoint. No empty commits, no foreign changes, no staging of the backup, no push. Stop before committing if the pinned validator cannot run. Keep source-code, CI-owned configuration and reference submodules untouched.

### References outside the store

These tracked locations contain v6 paths. Only the references to a moved local file might require follow-up. Some are already pinned GitHub history, fixture strings, or references whose exact targets will remain. Do not rewrite these files in the migration. The line numbers identify the source locations before migration.

- `.agent/skills/bmad-loop-resolve/SKILL.md` — lines 36.
- `.agent/skills/bmad-workflow-builder/assets/sample-customize-product-brief.toml` — lines 27.
- `.claude/skills/bmad-workflow-builder/assets/sample-customize-product-brief.toml` — lines 27.
- `.gitattributes` — lines 6, 12, 13, 15, 17, 18, 20, 21, 23, 26, 27, 30, 37, 41, 45, 48, 49, 50, 53, 54, 57, 58, 59, 65, 108, 109, 110, 111, 112, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 128, 129, 130, 133, 134, 135.
- `.github/copilot-instructions.md` — lines 78, 129.
- `AGENTS.md` — lines 78, 129.
- `CLAUDE.md` — lines 78, 129.
- `README.md` — lines 89, 565, 571, 739.
- `docs/release/bootstrap-history.md` — lines 13, 21, 26, 36.
- `docs/release/migration-status.md` — lines 17, 18.
- `docs/release/operator-setup-checklist.md` — lines 98, 109, 115, 117, 119, 123, 125, 127, 129, 131, 133, 135, 137, 139, 141, 154, 158, 160, 162, 166.
- `docs/release/operator-setup-history.md` — lines 5, 15, 20, 26, 27, 28, 29, 30, 31, 32, 36, 38, 40, 42, 97.
- `docs/release/operator-setup-timing-exception.json` — lines 6.
- `evidence/git-guidance-fix-20261116/local-checks.json` — lines 7.
- `evidence/mcpcli-current-ci-2026-11-14/raw/followup-8-1.diff` — lines 13.
- `evidence/release-maintenance-20261106/tenants-7.0.5/approval.json` — lines 176.
- `evidence/release-maintenance-20261112/census-1.0.5/incoming-evidence-scope.json` — lines 7, 13, 19, 23, 27, 33, 41, 47, 51, 55, 59, 63, 69, 73, 79, 85, 91, 97, 103, 111, 117, 125, 131, 137, 143, 147, 151, 155, 162, 168, 174, 181, 188, 195, 201, 205, 211, 215, 221, 227, 231, 237, 243, 249, 255, 261, 269, 275, 283, 289, 295, 301, 305, 309, 317, 323, 331, 337, 343, 349, 353, 357, 361, 368, 374, 378, 386, 390, 396, 402.
- `evidence/release-maintenance-20261112/census-1.0.5/incoming-evidence-secret-scan.json` — lines 8, 13, 18, 23, 28, 33, 38, 43, 48, 53, 58, 63, 68, 73, 78, 83, 88, 93, 98, 103, 108, 113, 118, 123, 128, 133, 138, 143, 148, 153, 158, 163, 168, 173, 178, 183, 188, 193, 198, 203, 208, 213, 218, 223, 228, 233, 238, 243, 248, 253, 258, 263, 268, 273, 278, 283, 288, 293, 298, 303, 308, 313, 318, 323, 328, 333, 338, 343, 348, 353, 358, 363, 368, 373, 378, 383, 388, 393, 398, 403, 408, 413, 418, 423, 428, 433, 438, 443, 448, 453, 458, 463, 468, 473, 478, 483, 488, 493, 498, 503, 508, 513, 518, 523, 528, 533, 538, 543, 548, 553, 558, 563, 568, 573, 578, 583, 588, 593, 598, 603, 608, 613, 618, 623, 628, 633, 638, 643, 648, 653, 658, 663, 668.
- `evidence/release-maintenance-20261112/census-1.0.5/incoming-user-change-audit.json` — lines 12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148.
- `evidence/release-maintenance-20261112/foreign-1.0.5-assertions/1.0.5-approval.json` — lines 6, 658.
- `scripts/tests/test_central_release.py` — lines 819.
- `scripts/tests/test_legacy_release_guards.py` — lines 163.
- `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs` — lines 458.
- `tools/conformance-vectors/v1/README.md` — lines 174, 340.
- `tools/conformance-vectors/v1/current/modules/Hexalith.Parties.Contracts/approval.json` — lines 7.
- `tools/conformance-vectors/v1/current/modules/Hexalith.Tenants.Contracts/approval.json` — lines 25.
- `tools/conformance-vectors/v1/modules/Hexalith.Parties.Contracts/approval.json` — lines 6, 7.
- `tools/inventory-coverage/v1/parties-approved.json` — lines 55, 71, 86, 104, 120.
- `tools/inventory-coverage/v1/parties-candidate.json` — lines 55, 71, 86, 104, 120.
- `tools/inventory-coverage/v1/projects-approved.json` — lines 55, 70, 85.
- `tools/inventory-coverage/v1/tenants-accepted-lint.json` — lines 6, 12, 18, 24, 30, 36, 42, 48.
- `tools/inventory-coverage/v1/tenants-approved.json` — lines 120, 135, 150, 165, 180, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345, 360, 375, 390, 405.
- `tools/live-topology/README.md` — lines 591, 592.
- `tools/proprietary-surfaces/v1/amendments/1.0.1-approval.json` — lines 7, 9.
- `tools/proprietary-surfaces/v1/amendments/1.0.2-approval.json` — lines 9.
- `tools/proprietary-surfaces/v1/amendments/1.0.7-approval.json` — lines 6, 274, 280, 313.
- `tools/proprietary-surfaces/v1/baseline.json` — lines 6, 10.

### Existing exact local paths for review

These v6 paths are spelled literally outside the store, resolve in the backup, and are not already covered by the retained evidence or inventory rules. Reassess the consumer and preserve an unchanged old-path snapshot for each moved target needed at its original location. Frozen commits, foreign repository links and repeated provenance references do not require new copies.

- `_bmad-output/implementation-artifacts/deferred-work.md` — `.github/copilot-instructions.md:129`, `AGENTS.md:129`, `CLAUDE.md:129`, `evidence/release-maintenance-20261112/census-1.0.5/incoming-user-change-audit.json:12`.
- `_bmad-output/implementation-artifacts/epic-4-retro-2026-11-06.md` — `docs/release/bootstrap-history.md:26`.
- `_bmad-output/implementation-artifacts/spec-4-17-verify-the-operator-setup-experience.md` — `docs/release/operator-setup-history.md:20`.
- `_bmad-output/implementation-artifacts/spec-4-18-publish-the-validated-package-pair.md` — `docs/release/operator-setup-checklist.md:109`, `docs/release/operator-setup-checklist.md:98`.
- `_bmad-output/implementation-artifacts/spec-4-8-make-tenants-gateway-ready-for-v1.md` — `tools/inventory-coverage/v1/tenants-accepted-lint.json:12`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:18`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:24`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:30`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:36`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:42`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:48`, `tools/inventory-coverage/v1/tenants-accepted-lint.json:6`.
- `_bmad-output/implementation-artifacts/spec-5-27-reduce-live-vector-plans-to-shape-fr20-coverage-and-optimize-isolated-execution.md` — `tools/conformance-vectors/v1/current/modules/Hexalith.Parties.Contracts/approval.json:7`, `tools/conformance-vectors/v1/current/modules/Hexalith.Tenants.Contracts/approval.json:25`.
- `_bmad-output/implementation-artifacts/spec-5-6-reject-new-proprietary-surfaces-in-ci.md` — `evidence/release-maintenance-20261112/census-1.0.5/incoming-user-change-audit.json:13`, `tools/proprietary-surfaces/v1/amendments/1.0.1-approval.json:7`.
- `_bmad-output/implementation-artifacts/spec-add-six-domain-modules.md` — `README.md:571`.
- `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-capability-class-map.json` — `.gitattributes:117`.
- `_bmad-output/planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md` — `.gitattributes:116`.

## Verification record

1. Compared all 18,480 output files to the recovery inventory. 185 moved into the live initiative, 11 originals went to `archive-v6/`, and 18,284 stayed byte-for-byte at their original paths. The old 5.4 actor-attribution and 5.27 records also have exact archival copies, and nine old-path snapshots protect live release consumers. None of the 18,206 files in the implementation evidence subtree moved.
2. All document run folders kept their names, original contents and a same-named main file or router. The approved Classic Epic 3 SPEC stays as `SPEC.md` with a router to avoid a false pre-release fold match. `backlog/` and `archive/` each contain only `.gitkeep`.
3. All dated and numbered versions survived. The repeated 5.4 and 5.25 builds are traceable from their merged plans and v6 archive. Git recognizes 195 of 196 moves in the first three checkpoints. The merged 5.4 plan contains two builds and Git follows its larger parity source, so the exact actor-attribution source is also archived and linked with its original `a8c6b340` history.
4. `uv run _bmad/method/scripts/tickets.py --project-root "$PWD" status _bmad-output/initiative-mcpcli` and the default-active `status` both reported six epics and 72 stories, with no separate backlog tickets. Counts: 65 done, 2 in progress, 1 in review and 4 planned.
5. `tickets.py find` resolved all 72 numbered entries. Sixty-eight have exactly one plan each and four have no plan. No pulled leaf story files were created. Stories 5.26 and 5.28 remain `in-progress` and 5.27 is `in-review`.
6. All 68 plans preserve the mapped status and a recognized build type. Sixty-three have a verified pre-existing Git baseline. No trustworthy primary baseline was recorded for **5.4, 5.16, 5.17, 5.22 or 5.24**. The earlier 5.4 parity build retains its distinct `f6c8e0e3…` baseline in Prior builds. The tracker-only 5.17 and 5.22 plans disclose their missing source build records. All four retrospectives kept their evidenced verdicts and have no leaf or plan metadata.
7. `tickets.py trace` reported `clean: true` and no uncovered, dangling, or drifted requirement IDs. The status view found no undeclared, unpinned, or out-of-order local dependency. Epic 6 declares the precise upstream story dependencies without blocking on all of Epic 5. `tickets.py next` keeps 6.1 blocked pending the v6 tracker’s explicit Folders-side prerequisites. Later Folders stories retain their own external checks.
8. Rechecked the pre-release spec-folder pattern. There was no v6.13 pre-release spec to fold, and no migrated folder is mistaken for one. The Classic Epic 3 CAP identifiers remain in preserved remediation evidence, not v7 epic or story requirements. The v7-preview breakdown migration does not match the final layout.
9. Rebased live document paths, frontmatter paths, prose links and ledger pointers without changing review or ledger meaning. The path pass reported no pre-resolvable link retargeted to a missing path. The nine compatibility snapshots and the protected AD-23 originals were compared byte for byte. The original, hash-bound AD-23 files remain canonical. The moved run also retains byte-identical copies. Focused gates passed:
   - `run-with-temp python3 -m unittest discover -v -s tools/live-topology -p 'test_current_cohort.py'` (4 tests).
   - `run-with-temp python3 -m unittest discover -v -s scripts/tests -p 'test_legacy_release_guards.py'` (4 tests).
   - `run-with-temp dotnet tests/Hexalith.McpCli.Cli.Tests/bin/Release/net11.0/Hexalith.McpCli.Cli.Tests.dll -method '*PartiesRetirementSafetyTests.RestrictedNamesCannotBeDiscoveredOrAuthorizedByConfirmAsync'` (1 test, using the existing Release binary, with the live repository inventory).
   - `git diff --check` passed. No source code or CI-owned file changed. No live topology or broad build ran for this artifact migration.
10. `resolve_config.py` resolved `core.active_initiative = "initiative-mcpcli"` and the original `core.output_folder = "{project-root}/_bmad-output"`. Only the local ignored `[core]` override changed. The existing Creative personal override was preserved.
11. TEA’s output and the party-mode folder did not move. The legacy installer keys and shims were left to `bmad setup`. Unnumbered direct build specs other than the joined 5.24 artifact, all owner inventories, and the evidence subtree remain at their old paths. Those are historical or deliberately path-bound, not a second board.
12. The store remains in the same Git repository. The approved changes used local commits only, validated with the pinned Hexalith.Builds commitlint CLI 21.3.0. No second store or tracker was created and nothing was pushed.
13. The full verified recovery copy remains ignored, unmodified and untracked. It is the maintainer’s to delete once satisfied. The tracked pre-migration state remains at `b1575612`.
14. The approved scope and execution are recorded here. Outside-store references are listed above and intentionally not edited. Repository instructions still describing the v6 tree are a separate project-context refresh.

### Already unresolved before migration

- `deferred-work.md` pointed at `_bmad-output/implementation-artifacts/evidence/story-12-2-v2-source-requalification-pending.yaml`, which was absent in the source snapshot.
- The 4.10 build record pointed at `_bmad-output/implementation-artifacts/story-8-3-platform-api-prerequisite-matrix.md`, which was absent in the source snapshot.
- Three other apparent parser hits were two regex character classes and one prose placeholder, not local file links. Existing commit-pinned and external provenance links were not rewritten.

## After migration

Sofia (`bmad-agent-po`) now owns planning and the ticket board. Use `bmad-build` on the next verified entry, `bmad-code-review` on the existing 5.27 plan when its review resumes, and `bmad-retrospective` for an epic. Standalone intent files remain supported. Run `bmad-project-context` separately to refresh the repository guidance that still points to v6 planning paths.
