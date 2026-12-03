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

- **Which qualified release should McpCli enroll?** Provide a published Contracts version with connected AD-23 proof, reviewed dependency graphs, Folders 5.13/5.14 completion evidence against the approved inventory, and a published no-source helper. Without that handoff, keep this draft on hold. Neither published 2.5.0 nor the unpublished probe qualifies.
- **Can the Folders owner approve the exact enrollment inputs and reconcile the handoff criteria?** Bind the release inventory, shape vectors and live plans to the qualified release, and align `EXT-MCPCLI-FOLDERS-ENROLLMENT` with McpCli's per-shape gate. Until then keep those inputs unapproved. The live scenario selection itself is already approved.

## Code Map

- `Directory.Build.props`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj` and `tools/dependency-policy.json` — central pin, marked versionless reference and AD-15 closure. `DependencyPolicyTests` verifies restored production and AppHost graphs. The test allowlist controls IDs, and the central pins and closure assertions control versions.
- `tests/Hexalith.McpCli.Core.Tests/EnrolledModuleCoverageTests.cs` and `OperationShape.cs` — release inventory and shape gates. `tools/conformance-vectors/v1/check_enrolled.py` checks restored integrity and replays both heads.
- `src/Hexalith.McpCli.Core/Catalog/CatalogService.cs` — connected discovery also projects Gateway-only routes. Keep this generic and resolve K12 visibility upstream.
- `tests/Hexalith.McpCli.AppHost/Program.cs`, `tests/Hexalith.McpCli.Integration.Tests/LiveVectorTests.cs` and `tools/live-topology/plans-current/parties.update-party.json` — test-only composition, persisted checks and a keyed second-Command example. Keep the runner generic.

## Tasks & Acceptance

**Execution**

- [ ] `Directory.Build.props`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj`, `tools/dependency-policy.json` — add the synchronized pin and module entry only after producer readiness and closure review.
- [ ] `tools/inventory-coverage/v1/folders-approved.json`, `tools/conformance-vectors/v1/current/modules/Hexalith.Folders.Contracts/` — transcribe the approved inventory, cover each computed shape and bind inventory/vector hashes in `approval.json`.
- [ ] `tools/live-topology/plans-current/`, `tests/Hexalith.McpCli.AppHost/`, `tests/Hexalith.McpCli.Integration.Tests/`, `README.md` — add hash-bound live plans and checks, document manual single-Gateway profile migration and V04/V07/V09.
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

The [producer handoff](../../references/Hexalith.Folders/docs/operations/mcpcli-folders-upstream-handoff.md) records approval on 2026-12-03 for `CreateFolder` → keyed `GrantFolderAccess` → `ListFolderAclEntries`, with synthetic fixtures, a persisted ACL check and no provider double. This selects the scenario, not the package, exact evidence bytes or release.

Run two go/no-go checks before preparing the full enrollment packet:

1. Folders and EventStore prove that the selected Gateway omits K12 from both heads, denies agent submissions without durable effects, and preserves supported human access. Keep McpCli reconciliation generic.
2. Folders publishes one server-free helper path that starts digest-pinned images in isolated CI without Folders source. Verify startup and bindings to the selected Gateway and state before running vectors.

Once both pass, qualify the full approved inventory and restore against the current pins first. Get a separate review if the pins must change. Run the selected ACL scenario and bind the exact inventory, vector and plan bytes for owner approval. If an included operation cannot be delivered, obtain an explicit owner disposition before changing the inventory.

## Verification

- **Source-free launch — no-go.** NuGet still lists Contracts and Aspire 2.5.0 from `20bb1e3b31283c36ab4f18c342075fec2df5b231`. The published-helper probe restored, then `dotnet build --no-restore -c Release -warnaserror` exited 1 with CS1503 because the helper requires Folders project resources, not containers. No service started.
- **Connected discovery — no-go.** The producer's `probe-exclusions.sh` exited 3 in a disposable reproduction. With the unpublished `2.5.1-ad23.1` candidate and replayed Gateway metadata, both heads still listed `ArchiveFolder` and `MutateFiles` as non-executable. Both refused submission with `unknown_operation`, and the recording Gateway received zero POSTs. This reproduces the visibility failure, not deployed Gateway acceptance or proof of preserved human access.
- **Restore and producer scope.** The probe's pinned McpCli restore with published 2.5.0 exited 1 with NU1109 (EventStore.Contracts 5.8.0 vs. 5.7.1). Folders 5.13 and enrollment-level 5.14 remain open, including Q13/Q35 public routing and 11 included Queries without qualified handlers. McpCli 5.2, 5.8, 5.12 and the release-acceptance retro item are done.
- After unblock, restore and build Release with warnings as errors. Run ordinary suites individually, then the enrollment, discovery and isolated plan-backed checks in `AGENTS.md`. Offline checks do not establish live acceptance.
