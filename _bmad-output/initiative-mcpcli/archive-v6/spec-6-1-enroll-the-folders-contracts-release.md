---
title: '6.1 Enroll the Folders Contracts Release'
type: 'feature'
created: '2026-12-03'
status: 'draft'
route: 'dispatch'
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/implementation-artifacts/epic-6-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Operators and agents cannot use the eligible Folders operations from McpCli yet.

**Approach:** Enroll one owner-approved, published Folders Contracts release and qualify both heads with shape-complete loopback replay and a blocking live lane. Deliver the paired release and hash-bound evidence for `EXT-MCPCLI-FOLDERS-ENROLLMENT`.

## Boundaries & Constraints

**Always:** Keep K12 off both heads, preserve the approved dispositions, and use the exact restored release graph. Compose live Folders only through a pinned, published server-free helper with no Folders source project. Obtain owner approval for the inventory, vectors and selected live scenarios.

**Never:** Add Folders logic, an operation-name filter, a content filter or another production dependency to compensate for an upstream mismatch. Do not copy legacy credentials, convert caller keys or claim retirement.

</frozen-after-approval>

## Open Questions

- **Which qualified release and Gateway should McpCli use?** Supply the published Contracts/helper pair, reviewed graphs, Folders 5.13/5.14 evidence against the approved inventory, and passing connected AD-23 and source-free startup receipts. Without that handoff, keep the draft on hold.
- **Can the Folders owner approve the exact enrollment inputs once qualified?** Use the release-bound inventory, shape-vector and plan hashes, or leave them unapproved. The producer's external node already uses McpCli's per-shape gate. Scenario selection is already approved.

## Code Map

- `DependencyPolicyTests` checks both restored closures. `tests/Hexalith.McpCli.Core.Tests/EnrolledModuleCoverageTests.cs` and `OperationShape.cs` gate inventory and shape coverage. `tools/conformance-vectors/v1/check_enrolled.py` verifies restored integrity and replays both heads.
- `src/Hexalith.McpCli.Core/Catalog/CatalogService.cs` surfaces Gateway-only routes. Resolve K12 visibility upstream, without changing generic reconciliation.
- `tests/Hexalith.McpCli.Integration.Tests/LiveVectorTests.cs` and `tools/live-topology/plans-current/parties.update-party.json` show persisted checks and a keyed second Command. Keep the runner generic.

## Tasks & Acceptance

**Execution**

- [ ] `Directory.Build.props`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj`, `tools/dependency-policy.json` — add the synchronized pin and module entry only after producer readiness and closure review.
- [ ] `tools/inventory-coverage/v1/folders-approved.json`, `tools/conformance-vectors/v1/current/modules/Hexalith.Folders.Contracts/` — transcribe the approved inventory, cover each computed shape and bind inventory/vector hashes in `approval.json`.
- [ ] `tools/live-topology/plans-current/`, `tests/Hexalith.McpCli.AppHost/`, `tests/Hexalith.McpCli.Integration.Tests/` — pin the test helper in central versions and `testPackages`, add hash-bound Command and separate Query plans, and verify persisted outcomes.
- [ ] `README.md` — document manual single-Gateway profile migration and V04/V07/V09.
- [ ] `scripts/verify-central-release.py`, `scripts/evidence_redaction.py` — after the Epic 5 release precondition and owner dispatch, use the existing paired release and evidence checks. Record hashes for the release inputs and accepted evidence.

**Acceptance Criteria**

- Given the qualified release, when both heads discover Folders, then each included operation appears once with its exact CLR type, excluded contracts are absent, K12 is absent with the selected Gateway connected, unmentioned operations are reported, and AD-15 passes.
- Given approved vectors, when both heads replay them against the reset Gateway, then canonical documents and captured requests agree, with uppercase Envelope ULIDs, explicit Command wire types and declared context placement.
- Given matching live plans, when the blocking lane runs, then each Command is submitted once per planned step, its persisted effect is checked, and denied attempts produce no durable effects.
- Given green exact-source gates and owner dispatch, when the paired packages publish, then the release names enrolled operations without claiming retirement and the Folders owner accepts the redacted, secret-scanned evidence bound to version, Catalog, inventory, vectors and live plans.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Design Notes

The [producer handoff](../../references/Hexalith.Folders/docs/operations/mcpcli-folders-upstream-handoff.md) approves `CreateFolder` → keyed `GrantFolderAccess` → `ListFolderAclEntries` with persisted ACL verification and no provider double. A Query postcondition does not replace a separate plan-backed Query vector. Require both-head K12 absence and denial without durable effects while preserving supported human access. Verify container startup and shared Gateway/state bindings before vectors. Obtain explicit owner disposition before changing any included row.

## Verification

- **Source-free launch blocked.** NuGet recheck on 2026-12-03 found both packages still at 2.5.0. The published helper build exited 1 (CS1503, project rather than container resources). The [unpublished container helper](../../references/Hexalith.Folders/docs/evidence/mcpcli-folders-handoff/container-smoke/README.md) builds, but `aspire wait eventstore --status healthy --timeout 80` timed out. The container lane needs signed catalog bootstrap and a co-located disposable CI container runtime.
- **Connected discovery blocked.** Producer `probe-exclusions.sh` exited 3: replayed Gateway metadata still exposed K12 on both heads with unpublished `2.5.1-ad23.1`, although both refused execution and the Gateway recorded zero POSTs. This is not live AD-23 proof.
- **Restore and producer work blocked.** The [producer recheck](../../references/Hexalith.Folders/docs/evidence/mcpcli-folders-handoff/recheck-2026-12-03.json) records restore exit 1 / NU1109 (EventStore Contracts 5.8.0 vs. 5.7.1). Folders 5.13 and full 5.14 remain open, including Q13/Q35 routing and 11 included Queries without qualified handlers.
- Once unblocked, run the Release restore/build, ordinary suites, enrollment, discovery and isolated live checks in `AGENTS.md`. Use exact-source paired release verification after owner dispatch.
