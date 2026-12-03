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

- **Which qualified Folders release is the handoff?** Provide the published Contracts version and matching owner-approved inventory, closed Folders 5.13/5.14 evidence, and a published helper with a documented no-source launch path. Otherwise keep this draft on hold for the upstream handoff. Current 2.5.0 is not eligible.
- **Which live scenarios does the Folders owner approve?** Name an eligible keyed second Command and at least one Query, with synthetic fixtures, persisted oracles and any required provider double. Choose these with the eligible handoff or leave the live plans unapproved.

## Code Map

- `Directory.Build.props`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj`, `src/Hexalith.McpCli/Build/ModuleAssemblyManifest.targets` — version pin, marked versionless reference and generic manifest.
- `tools/dependency-policy.json`, `tests/Hexalith.McpCli.Manifest.Tests/DependencyPolicyTests.cs` — exact production and AppHost closures. `testPackages` allows IDs. Central package resolution and the AppHost closure assertion pin versions.
- `tests/Hexalith.McpCli.Core.Tests/EnrolledModuleCoverageTests.cs` and `OperationShape.cs` in the same project — release inventory and shape gates. `tools/conformance-vectors/v1/check_enrolled.py` verifies restored integrity and replays both heads.
- `tests/Hexalith.McpCli.AppHost/Program.cs`, `tests/Hexalith.McpCli.Integration.Tests/LiveVectorTests.cs` and `tools/live-topology/README.md` — test-only composition, semantic checks and generic plan selection.

## Tasks & Acceptance

**Execution**

- [ ] `Directory.Build.props`, `src/Hexalith.McpCli/Hexalith.McpCli.csproj`, `tools/dependency-policy.json` — add the synchronized pin and module entry only after producer readiness and closure review.
- [ ] `tools/inventory-coverage/v1/folders-approved.json`, `tools/conformance-vectors/v1/current/modules/Hexalith.Folders.Contracts/` — transcribe the approved inventory, cover each computed shape and bind inventory/vector hashes in `approval.json`.
- [ ] `tools/live-topology/plans-current/`, `tests/Hexalith.McpCli.AppHost/`, `tests/Hexalith.McpCli.Integration.Tests/`, `README.md` — add hash-bound live plans and checks, document manual single-Gateway profile migration and V04/V07/V09.
- [ ] `scripts/verify-central-release.py`, `scripts/evidence_redaction.py` — after the Epic 5 release precondition is met, use the existing owner-controlled paired release and evidence checks, then record hashes of the release inputs and accepted evidence.

**Acceptance Criteria**

- Given the qualified release, when both heads discover Folders, then each included operation appears once with its exact CLR type, excluded contracts remain absent, unmentioned operations are reported, and AD-15 passes.
- Given approved vectors, when both heads replay them against the reset Gateway, then canonical documents and captured requests agree, with uppercase Envelope ULIDs, explicit Command wire types and declared context placement. Given matching live plans, when the blocking lane runs, then each Command is submitted once per planned step and its persisted effect is checked.
- Given green exact-source gates and owner dispatch, when the paired packages publish, then the release names enrolled operations without claiming retirement and the Folders owner accepts the redacted, secret-scanned evidence bound to version, Catalog, inventory, vectors and live plans.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

- **Readiness, 2026-12-03.** NuGet publishes Contracts and Aspire 2.5.0 from `20bb1e3b31283c36ab4f18c342075fec2df5b231`. Metadata inspection of the Contracts DLL found `HexalithCommandAttribute` on both `ArchiveFolder` and `MutateFiles`, conflicting with AD-23 and inventory 1.1.0 exclusions. The package also declares EventStore.Contracts 5.8.0 and McpCli.Abstractions 5.0.3 against the current policy's 5.7.1 and 3.0.0. The published Aspire helper is server-free but its composition entrypoint expects caller-provided Folders project resources. Folders' pinned sprint tracker lists 5.12 done and 5.13/5.14 in progress. McpCli prerequisites 5.2, 5.8, 5.12 and the release-acceptance retro item are done.
- **Producer handoff.** The 5.14 spec marks its narrower 17-handler slice done, leaving 11 Queries still included in the approved inventory. Folders' operation declaration handoff also says Q13/Q35 need upstream reserved-actor routing. Reconcile the Folders enrollment manifest's per-operation vector wording with McpCli's adopted shape gate before accepting the evidence.
- **After unblock.** Restore and build the Release solution with warnings as errors, then run ordinary suites individually. Run the exact enrollment and live discovery checks from AGENTS.md, including `check_enrolled.py` and the isolated plan-backed CI lane. Offline checks do not replace live acceptance.
