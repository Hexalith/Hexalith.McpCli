---
title: '5.18 Reject non-ASCII public tenant input before normalization'
type: 'bugfix'
created: '2026-11-28'
status: 'draft'
route: 'dispatch'
review_loop_iteration: 0
story_key: '5-18-reject-non-ascii-public-tenant-input-before-normalization'
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-5-context.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Variable-scope public tenant normalization calls `ToLowerInvariant()` before verifying ASCII characters, letting U+212A KELVIN SIGN (`\u212Aelvin`) alias ASCII `kelvin` on the wire (F7, `epic-4-retro-item-9-ascii-tenant-input`). Upstream `Hexalith.EventStore` `TenantCanonicalizer.TryCanonicalize` still shares this behavior at `origin/main` (`00cd57ad52ef1ab58ed489639ff1d3589d078e33`).

**Approach:** Once the upstream `Hexalith.EventStore` `TenantCanonicalizer` ASCII-before-lowercasing fix lands on `main`, reject non-ASCII variable-scope public tenant inputs (session and per-call) at `/tenant` before lowercasing, selection, or override comparison with zero Gateway calls, mirror the check in `ProfileStore.ValidateTenant` for profile writes while keeping `ProfileStore.Read()` tolerant of legacy files, flip the F7 compatibility test in both heads with the upstream commit SHA recorded, and update `README.md` and tracking artifacts.

**Decisions (2026-11-28):**
1. **Upstream sequencing (Option 1A):** Keep this spec paused at `status: draft` until `Hexalith.EventStore` lands the `TenantCanonicalizer.TryCanonicalize` ASCII-before-lowercasing fix on `main`; then resume Story 5.18 with the landed upstream commit SHA recorded in the F7 compatibility regression.
2. **Profile write validation (Option 2A):** Mirror the non-ASCII-before-lowercasing check in `ProfileStore.ValidateTenant` for profile `add` and `set tenant`, while keeping `ProfileStore.Read()` tolerant of existing legacy profile files.

## Boundaries & Constraints

**Always:**
- Wait for the upstream `Hexalith.EventStore` `main` commit SHA before approving and implementing this spec, and record that exact commit SHA in the updated F7 compatibility test.
- Reject any non-ASCII variable-scope public session or per-call tenant input at `/tenant` (`validation_failed`) before lowercasing, selection, or override comparison, with zero Gateway calls across CLI and MCP.
- Reject non-ASCII tenant input before lowercasing on profile writes (`ProfileStore.ValidateTenant`), preserving legacy tolerance in `ProfileStore.Read()`.
- Preserve uppercase ASCII normalization (`AcMe` → `acme`), reserved public `system` refusal, exact declared `PlatformScope` / `FixedTenant` precedence (ignoring session tenant; ordinal per-call match), and `allowTenantOverride` rules.
- Guard every new check with removal-sensitive tests asserting full error documents, both output channels, and zero Gateway calls.
- Update `README.md` in the same change to replace the F7 limitation with the ASCII-before-lowercasing rule.
- Keep `references/**` read-only and leave all `Hexalith.CiCd`-owned files untouched.

**Never:**
- Modify `references/Hexalith.EventStore`, trim tenant inputs, or alter `PlatformScope` / `FixedTenant` exact-match semantics.
- Break `ProfileStore.Read()` tolerance for legacy profile files.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Non-ASCII session tenant | Variable-scope op; session `\u212Aelvin`, no per-call tenant | Zero Gateway calls | `validation_failed` at `/tenant` (`The tenant does not match the Gateway tenant pattern.`) |
| Non-ASCII per-call tenant | Variable-scope op; per-call `\u212Aelvin` (no session, session `kelvin` + override off, or override on) | Zero Gateway calls | `validation_failed` at `/tenant` before lowercasing or override check |
| Non-ASCII session + valid per-call | Variable-scope op; session `\u212Aelvin`, per-call `kelvin` or `acme` (override off or on) | Zero Gateway calls | `validation_failed` at `/tenant` before lowercasing or override check |
| Non-ASCII profile write | `ProfileStore.Add` / `ValidateAdd` / `Set("tenant")` / `ValidateSet("tenant")` with `\u212Aelvin` | Existing profile bytes unchanged | `InvalidDataException` before lowercasing |
| Legacy non-ASCII profile read | Existing `mcpcli.json` containing `\u212Aelvin` | `ProfileStore.Read()` succeeds; unrelated field edits preserve it; valid tenant repairs it | N/A |
| Valid uppercase ASCII | Variable-scope op; session `AcMe`, per-call `ACME` (`allowTenantOverride: false`) | Lowercases to `acme`; submits once | N/A |
| Reserved public tenant | Variable-scope op; `system` / `SYSTEM` | Zero Gateway calls | `validation_failed` at `/tenant` (`The public tenant 'system' is reserved.`) |
| Declared `PlatformScope` or `FixedTenant` | Session `\u212Aelvin`, no per-call or exact matching per-call scope | Session ignored; exact scope submitted | Non-matching per-call fails at `/tenant` with scope disagreement |

</frozen-after-approval>

## Code Map

- `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:119-140,325-357` -- Lowercases variable-scope `call.Tenant` and `context.Tenant` before `ResolveTenant` and `IsTenantDomain`; reject non-ASCII variable-scope inputs before lowercasing/selection/comparison.
- `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:412-419` -- `ValidateTenant` lowercases before `IsTenantDomain`; reject non-ASCII before lowercasing on writes while leaving `Read()` (`67-111`) unchanged.
- `src/Hexalith.McpCli.Core/Catalog/RoutingResolver.cs:135-138` -- `IsTenantDomain` checks lowercase ASCII `[a-z0-9-]` (1–64); reuse unchanged (or share a small ASCII-checked public-tenant helper between `OperationExecutor` and `ProfileStore`).
- `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs:67-149` -- Flip `AcceptedF7Item9KelvinAliasReachesTheGatewayAsAsciiAsync` to assert `/tenant` refusal with zero Gateway calls across CLI, MCP session, and MCP per-call; record the landed upstream `Hexalith.EventStore` `main` SHA; add uppercase ASCII, override, and declared-scope regressions.
- `tests/Hexalith.McpCli.Core.Tests/PlatformScopeTests.cs:80-145,211-268` -- Add Core tests for the I/O matrix (non-ASCII session/per-call/override combos, declared scopes ignoring non-ASCII session, uppercase ASCII).
- `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:423-483` -- Add `\u212Aelvin` write-refusal and legacy-read preservation cases.
- `README.md:558-562`, `_bmad-output/implementation-artifacts/sprint-status.yaml:111,330-335`, `_bmad-output/implementation-artifacts/deferred-work.md:1010-1014` -- Replace the F7 limitation note and close Story 5.18, `epic-4-retro-item-9-ascii-tenant-input`, and F7 ledger entry `ea9d3ee950934c10` once upstream has landed.
- `references/Hexalith.EventStore/src/Hexalith.EventStore.Contracts/Identity/TenantCanonicalizer.cs:13-37` (read-only) -- Upstream canonicalizer currently missing the ASCII guard (prerequisite blocker as of `00cd57ad52ef1ab58ed489639ff1d3589d078e33`).

## Tasks & Acceptance

**Execution:**
- [ ] Prerequisite (upstream `Hexalith.EventStore`) -- Confirm the `TenantCanonicalizer.TryCanonicalize` ASCII-before-lowercasing commit has landed on `Hexalith.EventStore` `main` and capture its exact full commit SHA before moving this spec to `ready-for-dev`.
- [ ] `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs` -- Reject non-ASCII variable-scope session and per-call tenants at `/tenant` before lowercasing, selection, or override comparison -- enforces ASCII-only public tenant normalization.
- [ ] `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs` -- Reject non-ASCII tenants before lowercasing in `ValidateTenant`, keeping `Read()` legacy-tolerant -- aligns profile writes with executor rules.
- [ ] `tests/Hexalith.McpCli.Core.Tests/PlatformScopeTests.cs`, `tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs` -- Unit-test all I/O matrix edge cases and profile write/read behavior -- protects new Core guards.
- [ ] `tests/Hexalith.McpCli.Cli.Tests/PartiesRetirementSafetyTests.cs` -- Flip the F7 Kelvin alias test for both heads (commands and queries, session and per-call), record the upstream `Hexalith.EventStore` commit SHA, and add uppercase ASCII, override, and declared-scope regressions -- verifies both-head parity.
- [ ] `README.md`, `_bmad-output/implementation-artifacts/sprint-status.yaml`, `_bmad-output/implementation-artifacts/deferred-work.md` -- Remove the F7 limitation note and close Story 5.18 / `epic-4-retro-item-9-ascii-tenant-input` / `ea9d3ee950934c10` with the upstream commit SHA -- keeps docs and tracking aligned.

**Acceptance Criteria:**
- Given a landed `Hexalith.EventStore` `main` commit for `TenantCanonicalizer`, when Story 5.18 is implemented, then the updated F7 test records that exact upstream commit SHA.
- Given any variable-scope command or query in CLI or MCP, when `\u212Aelvin` (or another non-ASCII tenant) is supplied via session or per-call input, then both heads return `validation_failed` at `/tenant` with zero Gateway calls and exact error parity.
- Given `ProfileStore` writes (`Add`, `ValidateAdd`, `Set("tenant")`, `ValidateSet("tenant")`) with `\u212Aelvin`, then each throws `InvalidDataException` without modifying profile bytes, while `ProfileStore.Read()` still reads legacy files containing non-ASCII tenant values.
- Given uppercase ASCII public tenants, reserved `system`, declared `PlatformScope`/`FixedTenant`, and `allowTenantOverride` controls, when executed through Core, CLI, and MCP, then all existing behaviors remain intact.
- Given the Release build, ordinary test suites (`Core`, `Cli`, `Mcp`, `Manifest`), and `references/Hexalith.Builds/check.py`, when run after the change, then all pass with zero warnings and zero edits to `references/**` or `Hexalith.CiCd`-owned files.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- expected: exit 0, zero warnings.
- `dotnet test tests/Hexalith.McpCli.Core.Tests --no-build --configuration Release` -- expected: all pass.
- `dotnet test tests/Hexalith.McpCli.Cli.Tests --no-build --configuration Release` -- expected: all pass.
- `dotnet test tests/Hexalith.McpCli.Mcp.Tests --no-build --configuration Release` -- expected: all pass.
- `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` -- expected: all pass.
- `python3 references/Hexalith.Builds/check.py` -- expected: exit 0.
