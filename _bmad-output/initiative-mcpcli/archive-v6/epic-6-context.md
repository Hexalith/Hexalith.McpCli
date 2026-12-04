# Epic 6 Context: Replace and Retire the Folders CLI and MCP Server

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Move eligible Folders operations from the frozen legacy binaries to the shared McpCli CLI and MCP heads. Enroll the exact owner-approved Contracts release, then establish parity, authorization, safety and rollback before Folders removes the legacy binaries. Restricted behavior stays in confidential UI or is explicitly withdrawn. Deferred behavior keeps its own gate. Record retirement only after the owner has removed the binaries and the published evidence verifies it.

## Stories

- Story 6.1: Enroll the Folders Contracts Release
- Story 6.2: Prove Folders Shared-Head Parity and Safety
- Story 6.3: Verify the Folders Legacy Retirement and Update Its Labels
- Story 6.4: Record the Folders Retirement in the Migration Plan

## Requirements & Constraints

- The owning maintainer approves the release inventory, operation descriptions and exact inventory/vector bytes. Every included operation maps to one canonical Catalog name and the exact declared CLR type. Every excluded row has approved withdrawal or deferral and its contract stays absent. Report unmentioned Catalog operations and authored-version differences separately from failed coverage.
- Validate the exact restored production dependency graph. Folders contributes only its Contracts package and the shared Decoration Package identity. Do not add a Folders client, server, policy check, error adapter or content filter to McpCli. Live composition may use only an exactly pinned, published server-free Folders helper under the test package allowance. A Folders source-project reference is not a substitute.
- Public agent discovery and execution must omit restricted K12 operations. The producer owns removal of restricted declarations from the enrolled release. In particular, archive and mixed file mutation cannot be exposed. A successor add/change declaration must be incapable of removal. Caller confirmation is not authority to submit restricted operations.
- Authorization and behavior evidence must come from the selected environment and the bound producer revision. Prove permitted effects, denial with no mutation, and no content bytes, inline data, stream descriptors, secrets or unauthorized paths in either head's results, errors or logs. Rollback must reinstall both last supported frozen binaries and pass the owner-selected smoke checks. An unsupported loss or open retirement deferral blocks retirement.
- A paired candidate follows the authorized publishing track. Bind both package archives to their common version, exact green source revision and digests, with operator acceptance. Enrollment evidence does not establish retirement. Release and retirement evidence must pass shared redaction and secret scanning and bind the relevant inputs by hash.

## Technical Decisions

- One shared Catalog and executor expose decorated Gateway Commands and Queries. Folders owns its explicit wire type declarations, metadata-only responses and domain behavior. Keep the payload identifier kind independent from canonical uppercase Envelope ULIDs, and keep task and workspace context in declared properties or allowed extensions. Context does not grant tenant or actor authority.
- Derive coverage from the Module-scoped Operation Shape, not from operation names or a fixed count. Replay approved vectors against the same reset loopback Gateway for both heads and compare canonical responses and captured requests. Mask generated identifiers only. Select the live vectors through their hash-bound companion plans and cover both operation kinds. A keyed Command scenario creates the aggregate during setup and proves the single subsequent submitted Command's effect through a persisted read.
- Keep live runners generic. Test composition and persisted-state assertions may know about Folders. A local Catalog, loopback replay or preflight discovery alone cannot qualify real authorization or semantic behavior.
- Preserve prior approved inventory bytes and chain amendments. Update compatibility labels and census data only for verified Folders removals, then publish the updated authoritative migration plan through Hexalith.AI.Tools. Do not claim ecosystem completion from Folders retirement.

## UX & Interaction Patterns

- Operators migrate manually to profiles that each bind one Gateway URL, token and tenant. Do not import frozen Folders credentials or environment variables. Document the approved changes to inline/staged content, caller keys and legacy CLI behavior, without offering an unsupported fallback.
- Keep silent compatibility conversions out of the shared heads. Caller-key format, replay and changed-input conflict, freshness, paging, task/workspace context and the inline-content boundary require evidence or owner-accepted differences. Deferred staging must not turn into implicit file reads, chunking or direct REST.

## Cross-Story Dependencies

- Enrollment follows McpCli's adopted capability decision, approved Folders inventory and shape gate. It also requires Folders producer Stories 5.12–5.14, a published eligible Contracts release and the published test helper. The producer's enrollment manifest node needs McpCli's accepted release evidence.
- Folders producer Stories 5.8–5.11 supply selected-environment behavior evidence for parity after enrollment. Folders performs deletion in producer Story 5.15 only after the McpCli retirement gate. McpCli verifies the released producer and Platform revisions, rollback, and removal from publication and routing.
- The final migration-plan change follows verified retirement and the approved final inventory. It merges in Hexalith.AI.Tools, with only the root reference integrated here. Measure the first-deletion target against 2027-02-05 and the Parties status on the recorded date.
