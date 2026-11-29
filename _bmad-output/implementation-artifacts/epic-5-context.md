# Epic 5 Context: Migrate and Retire Proprietary Hexalith MCP and CLI Surfaces

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Replace proprietary Hexalith MCP servers, plug-ins, and CLIs with McpCli without losing supported access or weakening authorization, while hardening credential safety, validation, release binding, and CI speed. Every legacy operation holds an owner-approved disposition; `Parties.Mcp` is the committed first retirement (due 2027-02-05 or slip recorded), and unretired surfaces remain labeled compatibility binaries while McpCli stays generic and gateway-only.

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

- **Inventories & retirement:** Approved inventories and approvals are immutable; amendments add hash-chained versions with role-scoped owner approvals. Included rows require replacement; excluded rows require withdrawal or deferral. Retirement requires authorization, shared-head parity, release, and rollback evidence.
- **Gateway-only boundary:** Production `src/` stays module-independent with no proprietary server/CLI, REST/Dapr call, MCP resource/prompt, stream reader, retry, plug-in loader, or unapproved dependency. Restricted, UI-only, destructive, and confirmation-required actions are never exposed or submittable.
- **Shape coverage & parity:** Vectors cover every Operation Shape and match across both heads on a reset loopback Gateway. Blocking Aspire tests run companion-plan vectors once against EventStore (covering each kind, shape, Tenants audit filters/paging, and keyed Command + postcondition Query). Unplanned vectors stay loopback-only; uninventoried operations and version diffs are reported, not failed.
- **Qualification & CI policy:** Blocking product CI checks product behavior only (no CI-script self-tests), fails fast, and preserves audits and hash checks. Qualification requires verifiable advisory data (one retry on rotation), green Linux/Windows/macOS runs on one SHA, safe Linux descendant reaping (or refusal), and redacted hash-bound evidence. Paired promotion binds final archives by version, SHA, and digests; stable promotion awaits a Platform/McpCli/CiCd decision. Never edit owned CI workflows locally; propose splits in `Hexalith.CiCd`.

## Technical Decisions

- **Non-gateway classes & gates:** Partition legacy rows (restricted wins): remote Admin/destructive/erasure → confidential UI; local Admin/docs/lifecycle → withdrawal; Gateway-ready operations, Payload filters/freshness (envelope-only paging), allowed context, egress, decorated diagnostics → Gateway contract (`replace` only if exact type exists at pin, else `defer`); >262,144-byte streams/files and hosted HTTP → deferral; FrontComposer compiler and Memories migration → exempt local tooling. Parties destructive commands need reconciliation plus both-head denials; Folders ≤262,144-byte inline content is Payload; Projects needs populated cursor paging, detail reads, and access denial after settling paging.
- **Tenants, IDs & responses:** Resolve `PlatformScope` → `FixedTenant` → public tenant (`allowTenantOverride` for overrides; `system` reserved; Payload conflicts fail pre-dispatch; never read Admin `profiles.json`). Reject non-ASCII variable-scope public tenant input at `/tenant` on both heads before lowercasing or comparison (matching EventStore `TenantCanonicalizer` `cf79e5cc`), keeping uppercase ASCII valid. Envelope IDs are uppercase ULIDs; Payload IDs follow `IdentifierKind`. Admission rejects ambiguous Query defaults first and checks syntax + `IdentifierKind` on sole defaults. Malformed 2xx ack IDs and Query paging fail as `gateway_error` (preserving HTTP status); omitted/null ack IDs keep the submitted ID.
- **CI, census & profiles:** Trim live plans 22 → 8 (Tenants 4, Parties 3, Projects 1), keeping all 26 loopback vectors; pre-prepare/hash-bind catalog metadata once; order smoke and `prepare`/`boundary` first; allow bounded parallel `unshare` workers (or clean reuse) without mutating shared builds. Census scans all root-declared references beyond `src/` without nested checkout. Profiles support private prompt/stdin token entry/rotation, require HTTPS/loopback for bearer tokens, enforce the 1,048,576-byte UTF-8 limit pre-swap, and refuse CLI `--output` collisions with profile/lock/temp files.

## UX & Interaction Patterns

Migration guidance names available operations, `hexalith` stdio setup, private token entry/rotation, safe refusal/UI handoff, and withdrawal losses. Migration status separates the gateway-only increment from evidenced retirements and lists compatibility binaries with removal gates.

## Cross-Story Dependencies

- **Migration:** 5.1 → inventories/census/gate; 5.2 → 5.7–5.10 (5.8 used Folders types); Parties 5.3 → 5.4 → 5.5; 5.6 → 5.14; 5.11 reconciles 5.2–5.10; 5.12 → Epic 6. FrontComposer host and Projects plug-in retire together.
- **CI & hardening:** Run 5.25 → 5.26 → 5.27 ahead of/alongside 5.13, 5.14, 5.21 so 5.13 validates the 8+2 live set on the fast lane; 5.28 proposes upstream `Hexalith.CiCd` splits; 5.15 binds paired archives with `Hexalith.CiCd`/Platform; 5.18 mirrors landed EventStore `TenantCanonicalizer` (`cf79e5cc`); 5.21 waits on Projects/EventStore paging agreement and seed data.
