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
- Production stays module-independent and executes Module operations exclusively through approved Contracts and the EventStore Gateway. Declaration grants no Gateway authorization. Both Heads exclude restricted, UI-only, and confirmation-required operations from discovery and submission, even with caller-supplied confirmation.
- Approved vectors cover every Operation Shape and produce equal canonical documents and captured requests across both Heads against a reset loopback Gateway. The blocking Aspire lane runs each approved companion live plan once against EventStore, covering every declared Operation kind, distinct shape, required Module proofs (such as audit filters and Envelope paging), and persisted keyed Command effects. Unplanned vectors stay in loopback parity. Report version differences and uninventoried cataloged operations; reject missing, mismatched, duplicate, or stale vectors and orphaned plans.
- Qualification requires verifiable advisory data (at most one fresh isolated restore on confirmed feed rotation), a green Linux lane plus passing Windows and macOS product jobs on one commit, safe Linux descendant cleanup (refusing launch if ownership visibility is unavailable), and redacted hash-bound evidence. Blocking product CI checks product behavior only (omitting CI-script self-tests), fails fast on crashed hosts or repeated failures, reuses warm caches and pre-prepared fixtures without weakening package integrity, and preserves dependency audits.
- Stable paired promotion requires joint Platform, McpCli, and CiCd release-owner agreement on publisher, versioning, staging, and final archive digest binding; promotion stops if either final archive digest changes, source differs, or acceptance is missing. Hexalith.CiCd owns shared workflows and CI config; do not edit them locally.

## Technical Decisions

- Adopted capability classes send remote administration, destructive actions, and erasure to confidential UI, withdraw local admin/lifecycle/doc/stub surfaces, and defer hosted per-user HTTP identity and out-of-band streaming/staging. Gateway replacements require exact decorated Contracts at the enrolled pin. FrontComposer compiler commands and the Memories embedding-migration CLI are named local-tooling exemptions.
- Resolve tenant from exact declared platform scope first, then exact fixed tenant, then canonical public tenant; platform scope and fixed tenant cannot coexist. Validate variable-scope public tenant input as ASCII before invariant lowercasing, selection, or override comparison, and refuse public `system`. Envelope ULIDs use canonical uppercase; Payload identifiers follow `IdentifierKind`. Catalog admission rejects Queries declaring both an aggregate property and constant as ambiguous first, and validates a sole Query aggregate constant against both Gateway syntax and `IdentifierKind`.
- Paging is Envelope-only. Omit response `paging` when absent or null; when present, require a positive integer `pageSize` (accepting supported numeric strings and values above the 200 request cap), nonnegative `offset` and `totalCount`, nonempty `nextCursor`, and boolean `hasMore`, preserving zeros and `hasMore: false`. For Command acknowledgments, keep the submitted canonical message ID when omitted or null, accept a valid canonical Gateway ID, and reject empty, whitespace, or noncanonical IDs. Both Heads return `gateway_error` preserving actual HTTP status (including 2xx) and bounded detail on malformed acknowledgments or invalid paging after one submission.
- Profile writes use a locked private-file transaction with an inclusive 1,048,576-byte limit measured on completed UTF-8 serialization in the staging file before atomic replacement; overflow returns `configuration_invalid`, deletes the staged file, and preserves prior bytes, selection, and permissions. Profile creation and token rotation support private prompt/stdin entry without exposing tokens in arguments, output, or diagnostics. Both Heads and profile mutations require HTTPS for bearer tokens unless the Gateway URL uses a loopback IP address. CLI `--output` must refuse the selected profile, lock, and transaction temporary files (by resolved path or filesystem identity, including hard links) before mutations or Gateway calls and recheck on write.
- The proprietary-surface census scans committed root-declared references across tracked paths without initializing nested submodules. Native topology uses hash-bound pre-prepared catalog metadata and bounded isolated execution while keeping all approved vectors in loopback parity.

## UX & Interaction Patterns

Migration guidance names available operations, `hexalith` stdio setup, private token entry and rotation (over HTTPS or a loopback IP port-forward), confidential UI handoffs, and withdrawn capabilities. Migration status separates evidenced retirements from retained compatibility binaries and states each retained surface's removal gate.

## Cross-Story Dependencies

- Inventory and disposition precede replacement enrollment, shared-head parity and safety evidence, and legacy retirement. The FrontComposer host and Projects plug-in retire together once consumers move. Memories retirement requires forwarded per-user HTTP identity plus independent authorization, behavior, release, and rollback evidence.
- Projects native read qualification (Envelope-paged lists, cursor continuation, authorized detail reads, and access denials without protected data across both Heads) is complete as non-retirement qualification; legacy Projects retirement remains separate and open.
- Epic 6 depends on the Operation Shape coverage gate and Folders upstream resolution of restricted/mixed declarations, Gateway authorization, and query handlers before enrollment and retirement. Paired release qualification and parallel CI job splitting depend on upstream Hexalith.CiCd and Platform release owners.
