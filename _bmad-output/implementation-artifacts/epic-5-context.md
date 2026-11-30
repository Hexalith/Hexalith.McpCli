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

- Approved inventories and approvals are immutable. Amendments add hash-chained versions with role-scoped owner approvals. Included rows require replacement. Excluded rows require withdrawal or deferral. Retirement requires authorization, shared-head parity, release, and rollback evidence.
- Production stays module-independent and uses approved Contracts and the EventStore Gateway for all Module operations. A declared operation still needs Gateway authorization. Both Heads exclude restricted operations from discovery and submission. Destructive and confirmation-required behavior follows the approved disposition and authorization gates.
- Approved vectors cover every Operation Shape and match across both Heads against a reset loopback Gateway. The blocking Aspire lane also executes approved companion plans once against EventStore, with coverage for each declared kind, every distinct shape, required Module proofs and persisted command effects. Vectors without companion plans stay in the loopback lane. Report version differences and uninventoried operations. Reject missing, mismatched, duplicate or stale approved vectors.
- Qualification requires verifiable advisory data, green Linux, Windows and macOS results on one commit, owned process cleanup, and redacted hash-bound evidence. Product CI fails fast and preserves dependency audits and artifact verification. Paired promotion binds each final archive's version, source commit and digest to its acceptance record. Hexalith.CiCd owns shared workflow changes.

## Technical Decisions

- The approved capability classes send restricted remote administration and erasure to confidential UI, withdraw local admin and lifecycle surfaces, and defer hosted HTTP and large streams. Gateway replacements require exact decorated operations at the enrolled pin. FrontComposer compiler commands and the Memories embedding migration are named local-tooling exemptions.
- Resolve tenant from the exact declared platform scope, then the exact fixed tenant, then the public tenant. Validate public input as ASCII before case normalization or comparison. Envelope ULIDs use canonical uppercase, and Payload identifiers follow `IdentifierKind`. Paging belongs in the Query envelope. Both Heads retain the Gateway HTTP status when rejecting invalid successful-response fields.
- Profile writes use the locked private-file transaction. The 1,048,576-byte limit applies to completed UTF-8 serialization before replacement, including escaping, and overflow preserves the original bytes, selection and permissions. Credentials use private entry and HTTPS or a loopback IP. CLI result output cannot overwrite profile transaction files.
- The census scans the committed direct references across their tracked paths without nested checkout. Native topology uses hash-bound catalog preparation and owned isolation. Product checks retain all loopback vectors when reducing the live plan set.

## UX & Interaction Patterns

Migration guidance names available operations, `hexalith` stdio setup, private token entry and rotation, confidential UI handoffs, and withdrawn capabilities. Migration status records evidenced retirements and the removal gate for each retained compatibility binary.

## Cross-Story Dependencies

- Inventory and disposition precede replacement enrollment, parity and safety evidence, and retirement. The FrontComposer host and Projects plug-in retire together. Memories needs forwarded per-user identity as well as independent retirement evidence. Epic 6 uses the shape coverage gate for Folders.
- Native qualification uses the reduced active plan set plus independent smoke and authorization cases. Projects qualification also depends on the Projects and EventStore paging agreement and controlled seed data. Paired release qualification depends on the CiCd and Platform release owners.
