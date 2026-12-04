# Epic 5 Context: Migrate and Retire Proprietary Hexalith MCP and CLI Surfaces

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Replace proprietary Hexalith MCP servers, plug-ins, and CLIs with McpCli while preserving supported access and authorization. Every legacy operation needs a current owner-approved disposition. `Parties.Mcp` is the committed first retirement, due 2027-02-05 unless a slip is recorded. Retained surfaces carry versioned compatibility labels and named removal gates.

## Stories

- Story 5.1: Inventory EventStore Admin and Technical-Tool Operations
- Story 5.2: Decide Generic Non-Gateway Capability Contracts
- Story 5.3: Enroll Replacement Contracts and Profiles
- Story 5.4: Prove Shared-Head Parity and Safety
- Story 5.5: Retire Legacy Packages and Platform Routes
- Story 5.6: Reject New Proprietary Surfaces in CI
- Story 5.7: Re-disposition EventStore Admin and Technical-Tool Inventories
- Story 5.8: Refresh and Re-disposition the Folders Inventory
- Story 5.9: Refresh and Re-disposition Projects and FrontComposer Inventories
- Story 5.10: Refresh and Re-disposition ChatBot and Memories Inventories
- Story 5.11: Reconcile Product Claims and the Migration Plan
- Story 5.12: Gate Enrolled Modules by Operation Shape
- Story 5.13: Restore the native dependency audit and live CI
- Story 5.14: Restore the proprietary surface census gate
- Story 5.15: Bind paired release acceptance to the published candidates
- Story 5.16: Protect profile credential entry and transport
- Story 5.17: Validate Gateway command acknowledgments
- Story 5.18: Reject non-ASCII public tenant input before normalization
- Story 5.19: Enforce the profile size limit before replacement
- Story 5.20: Detect unsupported Linux process supervision
- Story 5.21: Qualify populated Projects reads and access denial
- Story 5.22: Validate Gateway query paging in both heads
- Story 5.23: Protect profile files from CLI result output
- Story 5.24: Reject invalid default query IDs at catalog admission
- Story 5.25: Fail Fast and Reorder Product CI Gates
- Story 5.26: Remove CI-Script Self-Tests and Cold-Cache Rebuilds from Product CI
- Story 5.27: Reduce Live Vector Plans to Shape/FR-20 Coverage and Optimize Isolated Execution
- Story 5.28: Propose Upstream Hexalith.CiCd Job Split for Parallel Product, Live, and Platform Lanes

## Requirements & Constraints

- Approved inventories and approvals are immutable; amendments add hash-chained versions with role-scoped owner approvals. Included rows require a Gateway replacement; excluded rows require withdrawal or deferral. Retirement requires authorization, shared-head parity, release, and rollback evidence, plus owner reconciliation where enrolled Parties writes carry restricted labels.
- Production stays module-independent and sends Module operations only through the EventStore Gateway. Offline discovery uses enrolled decorated Contracts. Connected discovery fails if the authenticated Gateway catalog cannot be loaded. A successful fetch may still describe a local contract as `not_served` when its route is absent. Execution requires fresh Gateway metadata for an agent-eligible route with a matching verified local contract digest. Decoration grants no Gateway authorization. Restricted, UI-only and confirmation-required operations must be absent from discovery and submission on both heads, even with caller-supplied confirmation. The Gateway owner enforces this exposure boundary for connected discovery.
- Approved vectors cover every Operation Shape and produce equal canonical documents and captured requests across both Heads against a reset loopback Gateway. The blocking Aspire lane runs each approved companion live plan once against EventStore, covering every declared Operation kind, distinct shape, required Module proofs (such as audit filters and Envelope paging), and persisted keyed Command effects. Unplanned vectors stay in loopback parity. Report version differences and uninventoried cataloged operations; reject missing, mismatched, duplicate, or stale vectors and orphaned plans.
- Qualification requires verifiable advisory data (at most one fresh isolated restore on confirmed feed rotation), a green Linux lane plus passing Windows and macOS product jobs on one commit, and redacted hash-bound evidence. Before launch, the Linux product supervisor requires working child-subreaper support and readable procfs ownership data (`stat` and thread `children` files). Refuse launch without those capabilities. Reap only owned descendants on timeout. During cleanup, losing visibility of a still-live owned process fails cleanup and records the error in the command receipt. Blocking product CI checks product behavior only (omitting CI-script self-tests), fails fast on crashed hosts or repeated failures, reuses warm caches and pre-prepared fixtures without weakening package integrity, and preserves dependency audits.
- Stable paired promotion requires joint Platform, McpCli, and CiCd release-owner agreement on publisher, versioning, staging, and final archive digest binding; promotion stops if either final archive digest changes, source differs, or acceptance is missing. Hexalith.CiCd owns shared workflows and CI config; do not edit them locally.

## Technical Decisions

- Adopted capability classes send remote administration, destructive actions, and erasure to confidential UI, withdraw local admin/lifecycle/doc/stub surfaces, and defer hosted per-user HTTP identity and out-of-band streaming/staging. Gateway replacements require exact decorated Contracts at the enrolled pin. FrontComposer compiler commands and the Memories embedding-migration CLI are named local-tooling exemptions.
- For eligible Folders add/change contracts, AD-23 treats content up to and including 262,144 decoded bytes as typed inline Payload. V04/V05 defer local-file and staging paths. Sizes from 262,145 through 1,048,576 bytes require unavailable staging and must be refused without chunking or direct REST fallback. Above 1,048,576 bytes the contract returns nonretryable `file_content_limit_exceeded`. Inline parity does not clear the Folders retirement gate or admit the mixed K12 C10 declaration. See [the adopted Folders proof obligations](../planning-artifacts/architecture/architecture-mcpcli-2026-09-22/AD-23-non-gateway-capability-classes.md#folders-handoff-and-parity-evidence).
- Resolve tenant from exact declared platform scope first, then exact fixed tenant, then canonical public tenant. Platform scope and fixed tenant cannot coexist and a per-call tenant must match either declaration exactly. For public scope, a different MCP per-call tenant replaces a configured session tenant only if `allowTenantOverride` is enabled. With no session, use the canonicalized per-call tenant. After availability and initial Payload validation, both heads reject non-ASCII variable-scope input with `validation_failed` at `/tenant`. Lowercase accepted input invariantly without trimming before selection or comparison. Profile tenant writes also check ASCII before lowercasing and validating the grammar. Refuse public `system`. Story 5.18 mirrors EventStore `TenantCanonicalizer` commit `cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e`. A conflicting Payload tenant fails before dispatch. Envelope ULIDs use canonical uppercase. Payload identifiers follow `IdentifierKind`. Catalog admission rejects Queries declaring both an aggregate property and constant as ambiguous first, and validates a sole Query aggregate constant against both Gateway syntax and `IdentifierKind`.
- Paging is Envelope-only. Omit response `paging` when absent or null; when present, require a positive integer `pageSize` (accepting supported numeric strings and values above the 200 request cap), nonnegative `offset` and `totalCount`, nonempty `nextCursor`, and boolean `hasMore`, preserving zeros and `hasMore: false`. For Command acknowledgments, keep the submitted canonical message ID when omitted or null, accept a valid canonical Gateway ID, and reject empty, whitespace, or noncanonical IDs. Both Heads return `gateway_error` preserving actual HTTP status (including 2xx) and bounded detail on malformed acknowledgments or invalid paging after one submission.
- A v2 profile binds one Gateway connection. Resolve the Gateway URL, issuer, audience and token source together from one profile, environment or flag source. The Gateway and issuer URLs require HTTPS or HTTP with a loopback IP address. Never read or import the Admin CLI's `profiles.json`. Profile writes use a locked private-file transaction with an inclusive 1,048,576-byte limit on serialized UTF-8 in the staging file before atomic replacement. Overflow returns `configuration_invalid`, deletes the staged file, and preserves prior bytes, selection and permissions. Profile creation and token rotation support private prompt/stdin entry for stored loopback credentials without exposing tokens in arguments, output or diagnostics. Other credentials stay with their configured source. CLI `--output` must refuse the selected profile, lock and transaction temporary files by resolved path or filesystem identity (including hard links) before mutations or Gateway calls and recheck on write.
- The proprietary-surface census scans committed root-declared references across tracked paths without initializing nested submodules. Native topology uses a hash-bound, once-prepared catalog bundle and bounded isolated execution. The current cohort has 25 approved loopback vectors for 26 catalog operations across eight shapes. Eight of those vectors have hash-bound live plans (four Tenants, three Parties, one Projects), including the Tenants FR-20 audit and paging proofs and the keyed update effects. Independent boundary, Projects qualification and smoke cases are separate. These counts describe the current evidence, not a gate to hard-code. See the [complete live lane](../../tools/live-topology/README.md#complete-semantic-lane).

## UX & Interaction Patterns

Migration guidance names available operations, `hexalith` stdio setup, private token entry and rotation (over HTTPS or a loopback IP port-forward), confidential UI handoffs, and withdrawn capabilities. Migration status separates evidenced retirements from retained compatibility binaries and states each retained surface's removal gate.

## Cross-Story Dependencies

| Story | Prerequisite or handoff |
| --- | --- |
| 5.1, 5.2 | Epic 4 inventory format and owner review support 5.1. The inventory gaps and Epic 5 entry gate inform the adopted capability decisions in 5.2. |
| 5.3, 5.4, 5.5 | Story 5.1 and the Parties/Admin inventory gates inform replacement enrollment and profile isolation. That work precedes shared-head parity and safety evidence, which in turn informs retirement. The owner verdict is retirement-blocked (G01–G06), so labels preserve compatibility rather than claiming removal. |
| 5.6, 5.14 | The 5.1 technical inventory's census feeds 5.6, whose policy precedes the restored gate. Reference owners classify real surfaces and Hexalith.CiCd owns shared CI policy. |
| 5.7, 5.8, 5.9, 5.10, 5.11 | Apply 5.2 to the versioned inventories, then reconcile those dispositions, the Parties verdict and remaining surfaces in 5.11. Folders 5.12 supplies the decorated types and eligibility for McpCli 5.8. The FrontComposer host and Projects plug-in retire together only after consumers move. Memories retirement still needs forwarded per-user HTTP identity and independent authorization, behavior, release and rollback evidence. |
| 5.12, 5.21 | Shape coverage (5.12), the adopted 5.2 decisions and the approved 5.8 inventory precede 6.1. `EXT-MCPCLI-FOLDERS-ENROLLMENT` also needs Folders producer Stories 5.12–5.14, a qualified published release with reviewed dependency closure, connected AD-23 proof and a published server-free helper. The owner must approve the exact release inventory, vectors and live plans separately from the already-approved scenario selection. Projects 5.21 closes the 5.9 read-qualification gap using owner-agreed Envelope paging and synthetic seed data. Its evidence covers populated lists, cursor continuation, authorized detail and access denial without protected data across both heads. It does not retire the legacy Projects surface. |
| 5.15 | Follow the Epic 4 paired-release work. McpCli, Platform and Hexalith.CiCd release owners decide and verify binding to the final archives, not the CI fixture copies. |
| 5.16, 5.19, 5.23 | The 2.3 credential deferral feeds private token entry in 5.16. Size-limit enforcement and CLI output protection preserve the same private profile store and transaction invariants. |
| 5.17, 5.18, 5.22, 5.24 | Command acknowledgment follows the 2.7 deferral. Public tenant normalization follows the upstream EventStore canonicalizer. Both-head Query response checks preserve the gateway boundary, while Query admission uses the same identifier rules as execution. |
| 5.13, 5.20, 5.25, 5.26, 5.27, 5.28 | Live qualification still requires same-revision native audits and actual execution, with Linux ownership-safe supervision. Fail-fast and early readiness checks carry forward into warm-cache conformance and the reduced, pre-prepared live lane. The upstream 5.28 split consumes shared build and staged package evidence without replacing these gates. Use [sprint status](sprint-status.yaml) for closure state. |
