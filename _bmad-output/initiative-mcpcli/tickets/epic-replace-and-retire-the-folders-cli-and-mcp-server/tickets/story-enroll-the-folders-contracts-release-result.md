---
title: 'Enroll the Folders Contracts Release'
type: feature
ticket: '1'
created: '2026-12-27'
status: blocked
blocked_at: "2026-12-27"
blocked_reason: "Tenants Backlog 9 → 5 → 6 → 7 supersedes the earlier Backlog 8 note below. Backlog 9 hosted artifact verification is blocked pending pull-only access confirmation, a Hexalith.CiCd run for Tenants 8.3.0 and EventStore 8.1.0, and Release Operations review. Require reviewed bootstrap proof in EventStore #455 and a separately verified Folders release built on EventStore 8.1.0 before hosted 5.13 and enrollment-level 5.14. Defer exact release and independent live Query selection until qualification passes. Require both audited dependency reviews and release-bound inventory, vector and plan hash approvals."
baseline_revision: '6e5df5d91575868834a99a6ca21f1c1138d46e9f'
route: full
route_source: auto
risk: high
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context:
  - _bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md
  - _bmad-output/implementation-artifacts/folders-migration-inventory-v1.1.0.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** R1, R2, R3, R4, R5

**Problem** — Operators cannot use eligible Folders operations through McpCli yet.

**Approach** — Qualify one approved Contracts release through the CLI and MCP, then supply evidence for the Folders owner to accept the paired release.

## Boundaries & Constraints

**Always** preserve the approved dispositions, require hosted Folders 5.13 and enrollment-level 5.14, and review both restored dependency graphs before enrollment.

**Never** introduce Folders runtime logic, filters, source projects or credential import. Leave broader parity to 6.2 and retirement to 6.3–6.4.

### Enrollment decisions deferred on 27 December 2026

Revisit both decisions after the hosted bootstrap receipt and Folders Command and Query qualifications pass.

1. Defer selection of the exact Contracts, server-free Aspire helper and Gateway versions. Require owner approval of the qualified releases and review both audited dependency graphs before changing pins.
2. Defer selection of the independent live Query. The approved ACL scenario uses `ListFolderAclEntries` to verify the Command. Its use as a separate Query vector still needs owner approval and a dedicated plan. Bind the release inventory, vectors and plans by hash before enrollment.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected behavior | Error handling |
|---|---|---|---|---|
| R1, R5 | Discovery | Approved releases | Each included name appears once with matching CLR type | Fail on exposed exclusions. Report unmentioned operations and version differences |
| R5 | Restricted operations | Connected ArchiveFolder or MutateFiles | Both heads omit list and describe entries | Refuse before POST. Verify denials leave durable state unchanged |
| R2, R4 | Command | Caller key and optional correlation | Uppercase ULIDs, explicit Hexalith.Folders.Commands.* wire type, folders domain, declared context only | Reject invalid keys without conversion |
| R3 | Manual migration | Legacy settings present | Use one Gateway, token and tenant per profile | Never read `~/.hexalith/credentials.json`, `HEXALITH_TOKEN`, `HEXALITH_TENANT` or `HEXALITH_FOLDERS_AUTH_TOKENFILE` |

</frozen-after-approval>

## Code Map

- `tests/Hexalith.McpCli.Manifest.Tests/DependencyPolicyTests.cs` checks helper identities and exact versions. The policy's `testPackages` holds names.
- `tests/Hexalith.McpCli.Core.Tests/OperationShape.cs` alone derives shapes. Reuse `EnrolledModuleCoverageTests` and `tools/live-topology/live_plans.py` for coverage by kind and shape.
- `tests/Hexalith.McpCli.AppHost/Program.cs` binds native catalog resources. Verify container connectivity and signed catalog activation in isolation before replay.

## Tasks & Acceptance

**Execution**

- [ ] After qualification, pin `HexalithFoldersVersion` in `Directory.Build.props`. Mark the versionless Contracts reference `HexalithContracts="true"` in `src/Hexalith.McpCli/Hexalith.McpCli.csproj`. Update `modules`, `testPackages` in `tools/dependency-policy.json` and both closure assertions together.
- [ ] Add `tools/inventory-coverage/v1/folders-approved.json` and shape vectors under `tools/conformance-vectors/v1/current/modules/Hexalith.Folders.Contracts/`. Bind inventory and vector hashes in `approval.json`. Verify package integrity separately.
- [ ] Compose the published helper only in `tests/Hexalith.McpCli.AppHost/`. Bind plans in `tools/live-topology/plans-current/` and assert persisted ACLs in `tests/Hexalith.McpCli.Integration.Tests/LiveVectorTests.cs`. Keep runners generic.
- [ ] Cover the matrix in `tests/Hexalith.McpCli.{Core,Cli,Mcp}.Tests/`. Update `README.md` for manual profiles, loss of file/stdin uploads, automatic and hash keys, and CLI JSON errors on stdout with exit 2.
- [ ] After joint release-track approval, enforced review and owner dispatch, use `scripts/verify-central-release.py`, `scripts/evidence_redaction.py` and `scripts/scan-evidence-secrets.py`. List enrolled operations and obtain owner acceptance.

**Acceptance criteria**

- R4 — When restoring Contracts, the only permitted additional dependency outside the baseline shall be McpCli.Abstractions.
- R4 — When replaying every approved vector against reset loopback responses, both heads shall produce equal canonical documents and matching expected Gateway requests. Task and workspace context shall stay in declared payload fields, actor properties or allowed extensions.
- R2, R4 — When a plan creates a folder and submits keyed GrantFolderAccess once, ListFolderAclEntries shall confirm the persisted grant. A separate live Query plan shall run independently.
- R5 — When the pair ships at one version from green source, the redacted receipt shall bind McpCli and Contracts versions, catalog digest, inventory, vectors and plan hashes.

## Implementation Notes

## Plan Change Log

## Review Triage Log

## Design Notes

Reuse [CreateFolder → GrantFolderAccess → ListFolderAclEntries](../epic-replace-and-retire-the-folders-cli-and-mcp-server.md#story-61-owner-handoff) without a provider double. Add plans for any shapes lacking independent live proof.

## Verification

**27 December 2026 — enrollment held.** [Platform 4.34](https://github.com/Hexalith/Hexalith.Platform/blob/34471c12c03c5d264e46a73815b746ef45ef0ef3/_bmad-output/initiative-platform/tickets/epic-publish-retained-releases-and-run-the-isolated-staging-environment/tickets/story-inventory-the-existing-keycloak-server-for-staging-result.md) accepted route, TLS and realm absence for one observation. Administrator MFA failed. [Platform 4.41](https://github.com/Hexalith/Hexalith.Platform/blob/34471c12c03c5d264e46a73815b746ef45ef0ef3/_bmad-output/initiative-platform/tickets/epic-publish-retained-releases-and-run-the-isolated-staging-environment/tickets/story-prepare-phishing-resistant-administrator-mfa-on-shared-keycloak.md) covers offline recovery rehearsal. Shared action needs separate owner approval and fresh evidence.

[Tenants Backlog 8](https://github.com/Hexalith/Hexalith.Tenants/blob/cc98de9ffbd82e6cc416cbedbb5a36ab4daa7948/_bmad-output/backlog/story-supply-the-missing-immutable-tenants-8-2-0-api-artifact.md#L350) withholds the API build. Publisher reviews remain open. [Tenants CI](https://github.com/Hexalith/Hexalith.Tenants/actions/runs/52085830059/job/161052936620) failed at `python3 scripts/run-product-integration.py --ordinary-only` (exit 1). Verification, deployment and hosted proof follow in that order. [EventStore #455](https://github.com/Hexalith/Hexalith.EventStore/issues/455#issuecomment-7873118445) permits isolated qualification only. [Folders](https://github.com/Hexalith/Hexalith.Folders/blob/cda8b6ce1286ab134f50ded9f770979f3e781dd3/docs/operations/mcpcli-folders-upstream-handoff.md) retains No-go.

After clearance, run the audited Release restore, build and individual suites in [AGENTS.md](../../../../../AGENTS.md#running-and-verifying), `python3 tools/conformance-vectors/v1/check_enrolled.py --output "$TMPDIR/enrolled"`, the strict 500 ms benchmark and [isolated live lane](../../../../../tools/live-topology/README.md#required-ci-lane). Require all selected plans and independent cases to pass.
