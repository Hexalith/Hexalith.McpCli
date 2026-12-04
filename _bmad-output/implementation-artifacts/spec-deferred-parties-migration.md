---
title: 'Resolve the Parties migration and retirement blockers'
type: 'feature'
created: '2026-12-04'
status: 'in-progress'
baseline_commit: '45980246570d289fab028b85f1ec0bac31062a0d'
route: 'dispatch'
review_loop_iteration: 0
context: ['AGENTS.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Parties has four open migration findings covering C05 delete evidence, C03/C04 input bounds, K12 restricted exposure, and legacy MCP retirement.

**Approach:** Resolve the three migration findings against a versioned successor and a qualified cohort. Make retirement conditional on the separate approved readiness verdict and upstream release.

### Decisions

1. Qualify C05 using the real legacy host against the same Gateway as both generic heads, with deterministic projection lag and synthetic lifecycle fixtures. An unavailable fixture leaves the case open.
2. Keep Parties' published raw-string limits. Document and seek explicit owner acceptance of the stricter behavior versus legacy trimming. Do not change runtime validation.
3. Keep T04/T05/T07 available only through confidential UI. Remove their public declarations and enforce Gateway eligibility at the owner boundary after exact-byte approval. Add no new agent-facing write variant. T06 is unchanged.

## Boundaries & Constraints

**Always:** Preserve approved 1.2.0 and Story 5.4 bytes. Bind successor approvals to exact evidence. Change Parties behavior in the standalone owner checkout. Keep PS05 blocked until G01–G06 and K12 clear and the successor verdict is `retirement-ready`.

**Never:** Substitute loopback or synthetic responses for qualified C05 execution. Add a Parties adapter or name-based filter to McpCli. Withdraw or publish a route based on a draft or an older approval.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- |
| C05 lifecycle | Stale active/inactive projection, erased or processing-restricted state | Legacy makes its actual pre-read decision, generic heads submit directly, and persisted deactivation effects match inventory 1.2.0 | Record selected SDK dispatch and the observed rejection, NoOp, or no submission |
| C03/C04 bounds | 512 raw units per string, 4096 total, each at and above the threshold, plus whitespace and repeated nested values | Prove and document the legacy trimmed-input difference without changing the existing composite operation cap | Rejected writes leave business state unchanged |
| K12 | T04/T05/T07 discovery and submission, including direct Gateway and chained calls | Public heads do not expose restricted capabilities, permitted confidential UI behavior is proven | Unauthorized requests leave no persisted effects |

</frozen-after-approval>

## Code Map

- `deferred-work.md`, inventory 1.2.0, `spec-5-4-prove-shared-head-parity-and-safety.md` and `spec-5-5-retire-legacy-packages-and-platform-routes.md` under `_bmad-output/implementation-artifacts/` bind the four entries, their oracles and the retirement hold.
- `tools/live-topology/native_sources.py` and `tests/Hexalith.McpCli.Integration.Tests/SharedHeadBoundaryTests.cs` select the cohort and prove missing/concurrent cases. Add real legacy host and deterministic fixture capability rather than expanding current claims.
- Standalone Parties `src/Hexalith.Parties.Mcp/Tools/PartiesMcpTools.cs` is the delete oracle. `src/Hexalith.Parties/Validation/CompositeInputPolicy.cs` implements raw limits of 512 per string and 4096 total, alongside composite operation caps.
- Standalone Parties `src/Hexalith.Parties.Contracts/Routing/PartiesCatalogDeclarations.cs` and command decorations own eligibility and discovery. Prove real schema-three Gateway authorization. Reuse the UI seeder pattern in `tests/Hexalith.McpCli.Integration.Tests/AspireTopologyFixture.cs`. T06 is outside this K12 finding.
- `tools/proprietary-surfaces/v1/check.py` provides a committed-tree census. It does not by itself prove a retired route is absent. `docs/release/migration-status.md` tracks PS05.

## Tasks & Acceptance

**Execution:**

- [ ] `tests/Hexalith.McpCli.Integration.Tests/SharedHeadBoundaryTests.cs` and `tools/live-topology/native_sources.py` -- exercise legacy stale-active submission, stale-inactive bypass, erased-detail suppression and processing restriction before changing T07 exposure. Record the Gateway request journal and persisted event deltas.
- [ ] `_bmad-output/implementation-artifacts/parties-migration-inventory-v1.3.0.md` -- draft a versioned C03–C05 and K12 successor and obtain exact-byte disposition before changing exposure.
- [ ] Standalone Parties `src/Hexalith.Parties.Contracts/` -- separate K12 routes at the owner boundary. After approved delivery, refresh enrollment, producer tests, vectors, live setup and paired-publication smoke.
- [ ] `docs/release/migration-status.md` -- retain the PS05 hold while G01 rejection-stream delivery, G03 Gateway query-error privacy, or G06 profile identity is unresolved. After readiness, qualify the upstream removal, routing verifier, rollback and SM-3 deadline (2027-02-05).

**Acceptance Criteria:**

- Given both heads, the real legacy host and a sealed cohort, when disputed C05 and bounds cases run, then transport observations and persisted effects match the approved successor or remain explicitly unresolved.
- Given the approved K12 successor, when public or service-origin callers attempt restricted actions, then neither head exposes them and Gateway tests prove zero unauthorized mutation, while confidential UI retains authorized behavior.
- Given a missing readiness prerequisite, when retirement is assessed, then PS05 stays blocked. Given approved readiness and an upstream release, when that artifact is checked, then every remaining active routing point fails verification and rollback remains documented.

## Implementation Notes

- Added opt-in C05 preparation and a sealed legacy HTTP MCP host. The stale-active, stale-inactive, and processing-restricted probes send legacy, CLI, and MCP requests to the same Gateway. They restore an earlier owner-produced SDK detail through a conditional write in the private store, then read the aggregate event stream independently. The stale-active case requires terminal command completion with zero events before it records a NoOp.
- The opt-in boundary compares 512/513 raw UTF-16 units through the legacy wrapper and both generic heads, and 4096/4097 units through both generic heads with repeated nested entries and update removal IDs. The legacy flat arguments cannot represent the nested total-bound payload. Rejected cases check the business projection and durable event delta. Runtime validation and the sub-operation cap are unchanged.
- Drafted [inventory 1.3.0](parties-migration-inventory-v1.3.0.md) with SHA-256 `95470fbdb335e3b169b43e0f64f6e7d0a0f1769cf06367e90ccd096ab883287b`. The approved predecessor, Story 5.4 evidence, exposure, and legacy routing remain unchanged. The PS05 register retains the retirement hold.
- Matrix audit remains incomplete. C05 lacks an owner-qualified fixture producing a persisted `PartyErased` event. C03/C04 has validator evidence and a transport harness, but no sealed execution. K12 delivery and verification await exact-byte owner disposition after qualification. No task is marked closed or advanced to review.

## Spec Change Log

## Review Triage Log

## Verification

- The fresh Integration/AppHost Release restore and build succeeded with no warnings or errors. Pre-enumeration matched all 11 expected test identities. See [build](../../TestResults/parties-migration-fresh-build.log) and [discovery](../../TestResults/parties-migration-fresh-discovery.json).
- All 393 tests from `tools/live-topology/test_*.py` passed across 12 `unittest` shards in `run-with-temp`. The baseline fixture-binding test now checks import-time values without treating a method-local assignment as a binding. See [topology logs](../../TestResults/parties-migration-topology-12i18vdu/).
- Standalone Parties `2ecd1ae16967cd41a97495416168da8f0172d11d` passed 170 focused validator tests in the earlier [owner run](../../TestResults/parties-c05-owner-validation-fresh-20261204.log). This is not transport qualification.
- `MCPCLI_QUALIFY_PARTIES_C05=1 ASPIRE_EVIDENCE_PATH=TestResults/parties-migration-resume-native bash tools/live-topology/prepare-ci.sh` exited 1 because the clean-checkout prerequisite failed. The paired `run-ci.sh` exited 1 because there was no successful preparation receipt. See the [preparation receipt](../../TestResults/parties-migration-resume-native/preparation.json). The local Dapr runtime is also 1.19.1, while the profile requires 1.19.2, and the qualified Aspire comparison bundle was not configured.
