---
inventory_version: '1.3.0'
status: draft
module: parties
predecessor: '1.2.0'
predecessor_sha256: '2f359904fe87fab8325b6fc759676c1fc792a27e0857d47631d8eeec8b420a28'
source_spec: 'spec-deferred-parties-migration.md'
---

# Parties migration inventory 1.3.0 candidate

This draft amends C03–C05 and the K12 disposition of T04, T05 and T07.
It incorporates all unaffected rows and decisions from [approved inventory
1.2.0](parties-migration-inventory-v1.md) by reference. No active catalog,
scope, route, or retirement decision changes on these draft bytes.

## C03 and C04 — composite input bounds

Proposed accepted migration difference: retain Parties' published maximum of
**512 raw UTF-16 code units per string and 4096 across all supplied string
occurrences** for composite create and update. The owner counts whitespace,
root and repeated nested IDs, nested values, and update removal IDs as supplied.
Legacy `create_party` and `update_party` instead bound the trimmed lengths of
their nonblank top-level arguments before constructing typed payloads. Passing
that legacy wrapper guard does not guarantee acceptance by the downstream
composite validator. Do not normalize the typed payload or change the separate
configured composite sub-operation cap (default 100).

The legacy guard (`PartiesMcpTools.ExceedsToolPayloadLimit`) and the Parties
owner policy (`CompositeInputPolicy.Strings`, `HasBoundedFields`, and
`HasBoundedTotal`) establish the difference at source. The existing producer
tests for composite validation cover exact limits, the next unit, whitespace,
repeated nested values and the separate operation cap. These are not a
cohort-bound transport or persisted-state result.

| Qualification input | Required observation |
| --- | --- |
| A raw field at 512, then 513 UTF-16 units | The exact limit passes this guard; the next unit fails on the field bound. Include a whitespace-padded valid value that the legacy wrapper accepts after trimming. |
| Independently valid raw fields totaling 4096, then 4097 | The exact total passes this guard; the next unit fails on the combined bound. Repeat supplied nested IDs/values and include update removal IDs. |
| Separate collection/removal operation cap | The configured cap is unchanged and remains independently enforced. |
| Rejection in either composite | Independent durable event and business-state reads prove no business mutation. Use equivalent synthetic inputs in legacy and both generic heads before the exposure change. |

G05 stays open until the Parties owner explicitly accepts this difference on
the exact candidate and its corresponding evidence. No runtime validation
change is proposed.

## C05 — soft delete pre-read and persisted lifecycle outcomes

The [1.2.0 oracle](parties-migration-inventory-v1.md#approved-compatibility-and-versioning-decisions)
remains authoritative. Compare the real legacy HTTP MCP binary and the two
generic heads against one sealed Gateway, with separate synthetic parties for
each call. Record the selected SDK dispatch, pre-read result, whether a Command
was submitted, Gateway status/reason and persisted event deltas. A real SDK
detail showing a stale active or inactive state must be established independently
of the aggregate; a mocked Query reply does not qualify.

| Lifecycle | Legacy `delete_party` | Generic CLI and MCP | Persisted business effect |
| --- | --- | --- | --- |
| Stale active detail, already inactive aggregate | Pre-read active and submit. | Submit directly. | Accepted NoOp, no additional deactivation. |
| Stale inactive detail, active aggregate | Pre-read inactive and report idempotent success without submission. | Submit directly. | Legacy leaves the active party unchanged. Each generic call deactivates its own party once. |
| Erased aggregate with erased-detail suppression | The selected SDK pre-read fails, so the wrapper must not submit. Select the failure category from the actual Gateway dispatch. | Submit directly, expecting 422 `party-erasure-in-progress`. | No additional deactivation or erasure effect. |
| Active projected detail, processing-restricted aggregate | Pre-read active and submit. The 422 maps to `validation_failed`. | Submit directly, expecting 422 `party-processing-restricted`. | No deactivation. Separately record any rejection event rather than counting it as a business effect. |

No disputed live matrix is accepted. The qualification runner can start the
real owner binary and exercise controlled stale detail and restriction cases,
but it has not passed this matrix on a sealed cohort. The erased case still
needs an owner-qualified persisted erasure fixture. The owner's UI erasure
request records `ErasePartyRequested`, not `PartyErased`. The latter requires
the downstream key-destruction and verification lifecycle, including owner
custody and the applicable recovery-store attestation. The pinned Parties
cross-instance erasure test uses an in-memory read-model store and is not that
fixture. A staged erasure request or toggling the projection's erased flag
cannot stand in for a persisted `PartyErased` outcome. Neither an unrun harness,
an absent fixture, nor existing missing/concurrent-repeat evidence closes G02.

## K12 — confidential UI only

| Existing target | Proposed class and delivery |
| --- | --- |
| T04 `parties.create-party` / `CreatePartyComposite` | Confidential UI only. Keep the approved owner UI behavior and remove public-agent decoration. |
| T05 `parties.update-party` / `UpdatePartyComposite` | Confidential UI only, including mixed or removing composite updates. Keep the approved owner UI behavior and remove public-agent decoration. |
| T07 `parties.deactivate-party` / `DeactivateParty` | Confidential UI only. Keep soft deactivation for the UI, remove public-agent decoration, and never substitute erasure. |
| T06 `parties.reactivate-party` / `ReactivateParty` | No change under this finding. |

Qualify pre-change C05 and bounds first. Only after exact-byte owner approval,
change Parties' route declarations and command decorations in its standalone
owner repository. Schema-three Gateway admission must enforce confidential UI
eligibility even with a tenant grant and otherwise sufficient permissions. Test
public and service-origin callers, direct Gateway and read-then-write chaining,
both generic heads' discovery/submission, zero unauthorized durable effects,
and successful authorized UI effects for all three commands. No new public
variant, McpCli adapter, name-based suppression, or route workaround is proposed.
Refresh enrollment, producer tests, vectors, native setup, and paired release
smoke only against the approved published owner artifacts.

## Approval and retirement

At the decision checkpoint, Parties and McpCli owners must bind the exact
candidate SHA-256, selected source and package identities, and retained
credential-free qualification evidence hashes in an explicit disposition.
This document has no approval receipt. Source-only and unqualified local
observations cannot be used as closure or as authority to withdraw a route.

The [unchanged Story 5.4 owner receipt](evidence/story-5-4-owner-approval/owner-approval.json)
records `retirement-blocked`. PS05 stays blocked until G01–G06 and K12 all clear
and a separate owner-approved successor verdict is `retirement-ready`. Then
require a merged and released Parties removal, fail the routing verifier on
every surviving active route/advertisement, and retain the last qualified
legacy rollback release and restoration procedure. SM-3 remains pending with
deadline 2027-02-05.
