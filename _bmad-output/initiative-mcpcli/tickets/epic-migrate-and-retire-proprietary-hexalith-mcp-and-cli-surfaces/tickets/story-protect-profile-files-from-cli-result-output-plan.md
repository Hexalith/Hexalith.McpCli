---
title: '5.23 Protect profile files from CLI result output'
type: feature
created: '2026-12-01'
status: done
baseline_commit: 'd92d6db08fe3e62221cf04c027f4c34c2de2ee55'
route: 'dispatch'
review_loop_iteration: 0
story_key: '5-23-protect-profile-files-from-cli-result-output'
context: []
ticket: 23
baseline_revision: d92d6db08fe3e62221cf04c027f4c34c2de2ee55
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Baseline checks exist in `CliOutput.ProtectProfileFiles`, but Story 5.23 (`epic-2-retro-item-1-protect-profile-output`) still has bypasses and proof gaps: single-link `.tmp-*` files can be overwritten via Linux `/proc/<pid>/fd/<n>`, macOS case variants, or Windows `subst`/8.3 paths; Windows `\\?\` missing destinations bypass path matching; profile symlink resolution follows the profile leaf instead of anchoring to its resolved parent directory; 10 of 12 result-writing CLI verbs lack collision tests (including `send`/`query` zero-Gateway proofs, `config set`/mutations, `MCPCLI_HOME` isolation, post-preflight swaps, and reopened-store/permission checks); and AD-14 still records an open gap.

**Approach:** Harden `CliOutput.ProtectProfileFiles` and write-time handle rechecks to close all path, symlink-parent, and single-link `.tmp-*` bypasses; add end-to-end CLI tests covering all 12 result-writing verbs, alias forms, isolated stores, post-preflight swaps, reopened-store/permission survival, and ordinary-output controls; and reconcile `README.md`, `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md`, and `../../../archive-v6/sprint-status.yaml`.

## Boundaries & Constraints

**Always:**
- Reserve `ProfileStore.ProfilePath`, `<profile>.lock`, and `<profile>.tmp-*` across all 12 result-writing verbs (`modules`, `operations`, `describe`, `send`, `query`, `config current`, `config profile list|add|rotate-token|remove`, `config use`, `config set`).
- Compare resolved paths for missing targets and filesystem identities `(Volume, Low, High)` for existing regular files (direct, file/parent symlinks, hard links, `/proc/<pid>/fd/<n>`, case variants, Windows `\\?\` and trailing-dot/space).
- Refuse collisions before any profile mutation, token read, Gateway submission, or result write, and recheck at open/write time.
- Emit one `{"error":{"code":"internal_error","message":...}}` JSON object on stdout with exit `2`, without touching `--output`, emitting table notes, or leaking paths/tokens.
- Preserve error precedence (`invalid_arguments`, Core validation, `Validate*`, `read_only`, `mcp --output` rejection) and accepted-`send` post-write `messageId` + `correlationId`.
- Cover every new/tightened guard with a test that fails when removed, asserting full error JSON, stdout, stderr, and exit code.

**Never:**
- Add module-specific code to `src/` or edit `Hexalith.CiCd`-owned files (`.github/workflows/**`, `.github/hexalith-ci.json`, `references/**`).
- Alter `ProfileStore`'s schema, lock/temp naming, or `0700`/`0600`/Windows ACL contract.
- Weaken existing `CliOutputContractTests` or `ExecutionFailureCommandTests` checks.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| All 12 result-writing verbs | `--output` aliasing `mcpcli.json`, `.lock`, or existing/missing `.tmp-*` (direct, file/parent symlink, hard link) | Zero Gateway calls (`send`/`query`), zero profile mutations/stdin reads (`add`/`rotate-token`/`remove`/`use`/`set`), `describe --lint` exits `2`; reopened `ProfileStore.Read()` confirms bytes, `ActiveProfile`, fields, and Unix `0600`/Windows ACLs | Exit `2`, stdout JSON `internal_error` (`"The result destination cannot be written; no request was sent."` on preflighted verbs; `"The result destination belongs to the profile store."` on read/display verbs), no format note |
| Isolated `MCPCLI_HOME` subprocess | Child `hexalith` process with `MCPCLI_HOME=<temp>` running `config set`, `config current`, `config profile list` aliasing `<MCPCLI_HOME>/.eventstore/mcpcli.json` (direct, symlink, hard link) | Refuses before mutation/write; reopened store confirms bytes, selection, and permissions | Exit `2`, stdout JSON `internal_error`, empty stderr |
| Path/identity bypasses | Single-link `.tmp-*` via Linux `/proc/<pid>/fd/<n>` or macOS case variant; Windows `\\?\` / trailing-dot-space missing path; symlinked profile parent; Pipe/Device handle swapped to profile | Refused before open/write; profile and `.tmp-*` bytes unchanged | `ProfileOutputConflictException` (`internal_error`, exit `2`) |
| Post-preflight & post-open swap | Loopback `query`/`send` replacing missing or existing `--output` with profile symlink/hard link during Gateway call; `beforeExistingDestinationOpen` swap | Refused at write/open recheck; profile bytes, selection, and permissions intact | Exit `2`, stdout JSON `internal_error` (`query`: profile-store message; `send`: accepted `messageId` + `correlationId`) |
| Ordinary destination | Non-reserved path or sibling beside `mcpcli.json` | Exit `0`, empty stdout, result written to `--output`, profile intact | N/A |

</frozen-after-approval>

## Code Map

- `src/Hexalith.McpCli/Cli/CliOutput.cs:35-148,212-337` -- Reuse `Preflight`, `WriteAsync`, `ResolveFinalSymlink`, `ProtectProfileFiles`. Tighten `ProtectProfileFiles`: (1) always run `Directory.EnumerateFiles(parent, Path.GetFileName(temporaryPrefix) + "*").Any(IsSameFile)` when `parentExists`; (2) normalize Windows `\\?\`/`\\?\UNC\` and non-`\\?\` trailing dots/spaces on both `destination` and `profile` via an internal helper; (3) resolve symlinks on `profile`'s parent directory only (handling root dirs); (4) call `ProtectProfileFiles(path, opened.Kind, profilePath, handle)` in `WriteResultFileAsync`'s `Pipe`/`Device` branch before `RequireMatch`.
- `src/Hexalith.McpCli/Cli/CliRunner.cs:326-775,939-1008` -- Already wires `_profileStore.ProfilePath` into `Preflight` and `WriteResultAsync` for all 12 verbs; keep precedence and `CreateSend` catch intact.
- `src/Hexalith.McpCli/Cli/OutputFileType.cs:13-155` & `ProfileFileTransaction.cs:12-15` -- Reuse `Inspect`, `FileIdentity`, `LockSuffix`, `TemporarySuffix`; do not change.
- `tests/Hexalith.McpCli.Cli.Tests/QueryCliHarness.cs:37-108` -- Add optional `Action? onRequest` ctor hook and `ProfileStore? store` parameter on `InvokeAsync`.
- `tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:441-688` -- Reuse `InvokeAsync`, `CreateHardLinkAsync`, `AssertErrorJson`, `NewDirectory`, and `ConfigCommandTests` subprocess/permission patterns.
- `README.md:683` & `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:183,430` -- Clarify error messages and close AD-14 gap note.

## Tasks & Acceptance

**Execution:**
- [x] `src/Hexalith.McpCli/Cli/CliOutput.cs` -- Harden `ProtectProfileFiles` (unconditional `parentExists` `.tmp-*` scan, Windows `\\?\`/trailing-dot-space normalization helper, parent-only symlink resolution for `profilePath`) and add opened-handle `ProtectProfileFiles` check in `WriteResultFileAsync`'s `Pipe`/`Device` branch -- Closes `/proc/<pid>/fd/<n>`, case-variant, `\\?\`, and handle-swap bypasses.
- [x] `tests/Hexalith.McpCli.Cli.Tests/QueryCliHarness.cs` -- Add optional `Action? onRequest` ctor hook and `ProfileStore? store` parameter on `InvokeAsync` -- Enables isolated-store `send`/`query` zero-call and post-preflight swap tests.
- [x] `tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs` -- Add tests covering all 12 result-writing verbs (`describe --lint`, `config set`, `config current`, `config profile list|add|rotate-token|remove`, `send`, `query`, etc.), all alias/bypass forms, `MCPCLI_HOME` subprocess collisions, zero-Gateway/no-mutation/no-stdin proofs, post-preflight swaps (missing and existing targets), reopened `ProfileStore.Read()` bytes/selection/permissions, and ordinary-output controls -- Proves every I/O Matrix row and guards against regressions.
- [x] `README.md` -- Clarify line 683 with both preflight and read/display/post-preflight profile-collision messages and verify against the built CLI -- Keeps CLI docs accurate.
- [x] `_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` -- Update AD-14 (`:183`) and PRD Amendments (`:430`) to record Story 5.23's implemented protection -- Reconciles architecture docs.

**Acceptance Criteria:**
- Given an isolated store (`ProfileStore(path)` or `MCPCLI_HOME`) with an active profile and private permissions, when any of the 12 result-writing CLI verbs aliases the profile, lock, or `.tmp-*` paths (directly or via any alias), then it exits `2` with one `internal_error` JSON object on stdout, makes zero Gateway calls and zero profile mutations, and a fresh `ProfileStore.Read()` confirms intact bytes, selection, fields, and permissions.
- Given a valid `--output` target (missing or existing) replaced with a profile symlink or hard link after preflight, when result writing runs, then the write is refused before modifying the profile and the store remains readable and intact.
- Given an ordinary non-reserved `--output` path (including a sibling beside `mcpcli.json`), when a result-writing CLI verb succeeds, then `--output` receives the result with exit `0` and empty stdout.

### Review Findings

- [x] [Review][Patch] (`high`, `blind-hunter+edge-case-hunter`) Windows drive-relative (`C:mcpcli.json*`) and root-relative (`\...`) paths bypass `ResolveSymlinks` (`Path.IsPathRooted` instead of fully qualified expansion) and `ProtectProfileFiles` (`destinationParent == ""`) [`src/Hexalith.McpCli/Cli/CliOutput.cs:150-167,499-502`]
- [x] [Review][Patch] (`medium`, `blind-hunter+edge-case-hunter+acceptance-auditor`) Multi-hop symlinks traversing a reserved profile, `.lock`, or `.tmp-*` symlink bypass pre-leaf dangling-symlink protection because `ResolveSymlinks` does not check intermediate leaf symlink hops against `ProtectProfileFiles` [`src/Hexalith.McpCli/Cli/CliOutput.cs:43-48,354-360,490-574`]
- [x] [Review][Patch] (`medium`, `blind-hunter+edge-case-hunter`) Volume short-circuit (`file.Volume == parentIdentity.Value.Volume`) skips `HasMatchingTemporaryFile` when a directory and its child `.tmp-*` file report different `st_dev` (Linux OverlayFS, bind mounts) [`src/Hexalith.McpCli/Cli/CliOutput.cs:183-188`]
- [x] [Review][Patch] (`medium`, `blind-hunter+edge-case-hunter`) `HasMatchingTemporaryFile` and `IsSameFile` let `IOException` from stale `.tmp-*` symlink loops (`ELOOP`), Windows delete-pending `.tmp-*` files (`ERROR_ACCESS_DENIED`), or a replaced profile parent abort unrelated ordinary `--output` writes [`src/Hexalith.McpCli/Cli/CliOutput.cs:190-219`]
- [x] [Review][Patch] (`medium`, `blind-hunter+edge-case-hunter`) Concurrent deletion of a profile parent ancestor between `Directory.Exists(parent)` and `ResolveFinalSymlink(trimmedParent)` throws unhandled `IOException` on unrelated ordinary `--output` writes [`src/Hexalith.McpCli/Cli/CliOutput.cs:112-120`]
- [x] [Review][Patch] (`medium`, `blind-hunter`) Windows `OutputFileType.DirectoryIdentity` omits a `GetFileType(handle) == 1` (`FILE_TYPE_DISK`) check before calling `WindowsIdentity`, throwing `IOException` on non-disk parent handles (e.g. `\\.\pipe\...`) [`src/Hexalith.McpCli/Cli/OutputFileType.cs:116-125`]
- [x] [Review][Patch] (`medium`, `edge-case-hunter`) Windows `OutputFileType.DirectoryIdentity` fails with `IOException` on UNC share roots without a trailing backslash (`\\server\share`) and on Win32 `ERROR_DIRECTORY` (267, file-as-parent) instead of normalizing UNC roots and returning `null` on error 267 [`src/Hexalith.McpCli/Cli/OutputFileType.cs:116-122`]
- [x] [Review][Patch] (`medium`, `blind-hunter+verification-gap+acceptance-auditor`) Case-insensitive `.tmp-*` matching on non-`Missing` targets (`CliOutput.cs:131-132,208`) and hidden/dotfile `.tmp-*` enumeration (`AttributesToSkip = 0` at `CliOutput.cs:206`) lack tests that fail when removed (violates frozen `Always` #6) [`tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:1809-1850,2288,2336-2339`]
- [x] [Review][Patch] (`medium`, `blind-hunter+verification-gap`) Drive-relative colon guard (`leafStart == 0`) in `NormalizeWindowsComparisonPath` (`CliOutput.cs:247-250`) has zero test coverage across all 24 `[InlineData]` cases (violates frozen `Always` #6) [`tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:1853-1879`]
- [x] [Review][Patch] (`medium`, `verification-gap`) Pre-leaf `ResolveParentSymlinks` physical traversal (`CliOutput.cs:43-44,354-355`) lacks a directory-symlink-plus-`..` dangling-reserved-symlink test that fails if replaced with lexical `Path.GetFullPath` (violates frozen `Always` #6) [`tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:2174-2246`]
- [x] [Review][Patch] (`low`, `blind-hunter`) Windows E2E tests skip differing-parent-path `DirectoryIdentity` matching (a Windows `mklink /J` junction needs no elevation) and omit `\\.\`, `//?/`, `//./`, intermediate-segment trailing dots/spaces, and NTFS ADS candidates [`tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:1890-1898,2270-2284`]
- [x] [Review][Patch] (`low`, `blind-hunter`) `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` AD-14 lags behind patched `ProtectProfileFiles` behavior (omits pre-leaf/multi-hop symlink protection, missing-target parent `DirectoryIdentity`, Unix `Pipe`/`Device` identity checks, and `\\.\`/`//?/`/NTFS ADS normalization) [`_bmad-output/initiative-mcpcli/architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:183`]
- [x] [Review][Patch] (`low`, `blind-hunter`) `../../../archive-v6/sprint-status.yaml` marks `epic-2-retro-item-1-protect-profile-output: done` while Story 5.23 is still in `review` [`_bmad-output/initiative-mcpcli/archive-v6/sprint-status.yaml:117,214`]
- [x] [Review][Patch] (`high`, `blind-hunter+edge-case-hunter`) Windows root-relative symlink targets (`\store\mcpcli.json`) on a non-CWD drive expand via `QualifyPath` against the process CWD drive instead of the symlink's current drive root, bypassing profile protection [`src/Hexalith.McpCli/Cli/CliOutput.cs:633-640`]
- [x] [Review][Patch] (`medium`, `blind-hunter+edge-case-hunter`) `WindowsDirectoryMetadataPath` omits trailing backslash on forward-slash UNC share roots (`//server/share`, `//?/UNC/...`, `//./UNC/...`) and `WindowsMetadataPath` corrupts `>= 260`-character `//?/` or `//./` paths into `\\?\UNC\?\...` [`src/Hexalith.McpCli/Cli/OutputFileType.cs:134-160`]
- [x] [Review][Patch] (`medium`, `blind-hunter`) Windows dangling symlink combined with an Alternate Data Stream (`other\link:stream`) returns `null` from `new FileInfo(candidate).LinkTarget`, bypassing symlink resolution and `Preflight` so Gateway/profile mutations run before write fails [`src/Hexalith.McpCli/Cli/CliOutput.cs:604-610`]
- [x] [Review][Patch] (`medium`, `blind-hunter`) `WriteResultFileAsync` stages `.mcpcli-result-*` directly inside a swapped profile store directory before rechecking `ResolveOutputPath` [`src/Hexalith.McpCli/Cli/CliOutput.cs:425-451`]
- [x] [Review][Patch] (`medium`, `verification-gap`) Windows `!OperatingSystem.IsWindows()` guard skipping `FileIdentity` lookup for `OutputTargetKind.Device` targets has no test exercising a Windows `OutputTargetKind.Device` path (e.g. `Path.Combine(directory, "NUL")`) through `CliOutput.ProtectProfileFiles`/`Preflight`/`WriteAsync` (violates frozen `Always` #6) [`src/Hexalith.McpCli/Cli/CliOutput.cs:176-189,402`]
- [x] [Review][Patch] (`low`, `blind-hunter`) Post-staging recheck for missing destinations calls `ResolveOutputPath` with `OutputTargetKind.Missing` hardcoded, so a newly created hard link to a profile file falls through to `File.Move` `IOException` (`"The CLI action failed."`) instead of `ProfileOutputConflictException` [`src/Hexalith.McpCli/Cli/CliOutput.cs:441-451`]
- [x] [Review][Patch] (`low`, `blind-hunter`) `HasMatchingTemporaryFile` runs before `IsSameFile(profile)`, so on an execute-only (`0100`) unlistable store directory a direct hard link to `mcpcli.json` throws `UnauthorizedAccessException` (`"The CLI action failed."`) instead of `ProfileOutputConflictException` [`src/Hexalith.McpCli/Cli/CliOutput.cs:192-198`]
- [x] [Review][Patch] (`low`, `blind-hunter`) `RunCliSubprocessAsync` timeout teardown does not catch `AggregateException` from `Process.Kill(entireProcessTree: true)` and performs unbounded post-kill `WaitForExitAsync`/`Task.WhenAll` waits [`tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:3283-3294`]
- [x] [Review][Defer] (`medium`, `blind-hunter`) Linux `IsProcFdPath` misses `/proc/thread-self/fd/<n>` and `/proc/<pid>/task/<tid>/fd/<n>`, dereferencing thread-self fd symlinks via `readlink` instead of preserving the fd path [`src/Hexalith.McpCli/Cli/CliOutput.cs:657-669`] — deferred: pre-existing (`IsProcFdPath` was not changed by Story 5.23)

#### Rejected

- `blind-hunter` (`low`): Temporary-prefix string check (`CliOutput.cs:135`) matches paths inside a subdirectory named `<profile>.tmp-*` while `DirectoryIdentity` (`:150-168`) matches direct children only — rejected as unlikely in everyday use inside the private `0700` profile directory and fixing requires adding a separator-boundary guard.
- `blind-hunter` (`low`, spec-edit portion of status/Code Map finding): Contradictory `status: 'done'`, `review_loop_iteration: 0`, `Code Map:52`, and `Implementation Notes:77` inside `spec-5-23` — rejected per triage rule ("Reject any finding whose fix is to edit the spec under review").
- `acceptance-auditor` (`low`): `spec-5-23` `Code Map:52` ("`OutputFileType.cs` ... do not change") and execution checklist contradict the diff's addition of `OutputFileType.DirectoryIdentity` — rejected per triage rule ("Reject any finding whose fix is to edit the spec under review").
- `blind-hunter` (`low`): `ResolveSymlinks` splitting `/` and collapsing `.`/`..` on Windows `\\?\` paths (`CliOutput.cs:578-600,671-672`) and raw `Path.GetFileName(profilePath)` (`CliOutput.cs:116`) — rejected because no valid NTFS file contains `/` or `..`, no profile protection bypass occurs, `ProfileStore` cannot store a profile at a directory path ending in `\.` or `\..`, and fixing adds branching/guard complexity for an unlikely edge case.
- `edge-case-hunter` (`low`): Windows `profilePath` ending in `\.` or `\..` yields `.` or `..` from `Path.GetFileName(profilePath)` (`CliOutput.cs:109-118`) — rejected as unlikely in everyday use (`ProfileStore` cannot read or write a profile at a directory path ending in `\.` or `\..`) and fixing adds a guard for an unreachable store path.
- `blind-hunter` (`false`): Claimed uncaught `UnauthorizedAccessException` from `ResolveProfileParent` and `IOException` from `DirectoryIdentity` on ordinary outputs (`CliOutput.cs:157-160,544-551`) — refuted: empirically verified on .NET 11 that `new FileInfo(candidate).LinkTarget` returns `null` (does not throw `UnauthorizedAccessException`) on `EACCES` ancestors, `Directory.Exists` guards `parent` (`:141`) and `destinationParent` (`ResolveSymlinks:612`), and `\\.\pipe` is not an ordinary writable staging directory.
- `blind-hunter` (`false`): Claimed `WindowsExplicitProfileFileNamesRetainTransactionAndStreamProtectionAsync` mutates CWD in a parallelized test (`CliOutputContractTests.cs:2057`) — refuted: `tests/Hexalith.McpCli.Cli.Tests/AssemblyInfo.cs:3` disables parallelization assembly-wide (`[assembly: Xunit.v3.Parallelization(Mode = Xunit.Sdk.ParallelMode.None)]`), and `finally` restores CWD before cleanup.
- `blind-hunter` (`false`): Claimed verification gaps in `ErrorPrecedence`, `IsolatedMcpCliHome`, `PostPreflightSwap`, and `../../../deferred-work.md` Linux case-folding scope — refuted: `CliRunner.cs` is unchanged, all 5 precedence categories and symlink/parent aliases are already covered across `CliOutputContractTests`, `PostPreflightSwap` matches I/O Matrix row 4, and `HasMatchingTemporaryFile` matches existing `.tmp-*` files on case-folding Linux via exact-case on-disk prefixes plus inode comparison.

## Implementation Notes

- Hardened `CliOutput.ProtectProfileFiles`: resolved symlinks only on `profilePath`'s parent directory (skipping `ResolveFinalSymlink` for root directories), added `internal static string NormalizeWindowsComparisonPath(string)` stripping `\\?\UNC\` / `\\?\` and normalizing separators plus trailing dots/spaces only for non-`\\?\` Windows paths on both `destination` and `profile`, and removed the `file.Links > 1 || ...` guard so `Directory.EnumerateFiles(parent, ...)` runs unconditionally whenever `parentExists`.
- Added opened-handle `ProtectProfileFiles(path, opened.Kind, profilePath, handle)` check before `expected.RequireMatch(opened)` in `CliOutput.WriteResultFileAsync`'s `Pipe`/`Device` branch.
- Added `Action? onRequest` constructor parameter and `ProfileStore? store` parameter on `QueryCliHarness.InvokeAsync`.
- Added Story 5.23 tests in `CliOutputContractTests.cs` covering all 12 result-writing verbs across 15 alias forms, isolated `MCPCLI_HOME` subprocess collisions (including open-stdin no-read proofs for `add`/`rotate-token`), Linux `/proc/<pid>/fd/<n>` single-link `.tmp-*`, macOS case-variant `.tmp-*`, cross-platform `NormalizeWindowsComparisonPath` + Windows `\\?\`/trailing-space end-to-end checks, parent-only/root-directory symlink anchoring, FIFO-to-profile handle swap, loopback `query`/`send` post-preflight swaps, error precedence, and ordinary/sibling controls.
- Reconciled `README.md`, `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` (AD-14 and PRD Amendments), and `../../../archive-v6/sprint-status.yaml` (`epic-2-retro-item-1-protect-profile-output` -> `done`; story `5-23` left `in-progress` for review transition).
- Verification: `dotnet restore` + Release `-warnaserror` build passed (0 warnings, 0 errors); all 6 ordinary suites passed (`Cli` 833/0/13sk, `Core` 984/0/5sk, `Manifest` 465/0/0, `Mcp` 107/0/0, `Abstractions` 20/0/0, `Analyzers` 19/0/0); built CLI verified against updated README claims. `python3 references/Hexalith.Builds/check.py` requires a clean committed tree and must be re-run after committing.
- Review patches applied (19 confirmed findings across 6 root-cause groups, 3 rejected): added pre-leaf-dereference `ResolveParentSymlinks` check in `PreflightCore`/`WriteResultFileAsync`, `OutputFileType.DirectoryIdentity` for missing-target parent-directory identity matching and volume short-circuiting, C# prefix filtering + `DirectoryNotFoundException` handling in `HasMatchingTemporaryFile`, `OrdinalIgnoreCase` across all target kinds on Windows/macOS and Unix `Pipe`/`Device` `FileIdentity` matching, `NormalizeWindowsComparisonPath` coverage for `\\.\`/`\\.\UNC\`/`//?/`/`//./`, per-segment trailing dots/spaces, and NTFS ADS suffixes, safe `QueryCliHarness._onRequest` error response, and expanded tests for every patch. Post-patch Release `-warnaserror` build and all 6 ordinary test suites passed (`Cli` 862/0/13sk, `Core` 984/0/5sk, `Manifest` 465/0/0, `Mcp` 107/0/0, `Abstractions` 20/0/0, `Analyzers` 19/0/0 — 2,457 passed, 0 failed).

## Spec Change Log

## Review Triage Log

- [BH-1] `medium` (patch) — Confirmed at `CliOutput.cs:43-46,103-137,246-250`: `ResolveFinalSymlink(output)` dereferences a dangling symlink at `profilePath`/`.lock`/`.tmp-*` before `ProtectProfileFiles`, allowing creation of its target outside the store directory.
- [BH-2] `medium` (patch) — Confirmed at `CliOutput.cs:125-137`: `kind == OutputTargetKind.Missing` returns at line 134 without comparing parent-directory filesystem identities `(Volume, Low, High)`, missing `subst`/8.3/mount-point/bind-mount parent aliases.
- [BH-3] `medium` (patch) — Confirmed at `CliOutput.cs:159-173`: `NormalizeWindowsComparisonPath` omits `\\.\`/`\\.\UNC\` device prefixes, forward-slash extended prefixes (`//?/`/`//./`), intermediate-segment trailing dots/spaces, and NTFS ADS (`:stream`/`::$DATA`) suffixes.
- [BH-4] `medium` (patch) — Confirmed at `CliOutput.cs:125-137`: restricting `OrdinalIgnoreCase` to `kind == OutputTargetKind.Missing` and `FileIdentity` to `kind == OutputTargetKind.Regular` skips case-variant or hard-linked `Pipe`/`Device` targets at reserved paths.
- [BH-5] `medium` (patch) — Confirmed at `CliOutput.cs:145-153`: unconditional `Directory.EnumerateFiles(parent!, Path.GetFileName(temporaryPrefix) + "*")` lacks volume short-circuiting, interprets `*`/`?` as glob wildcards, and does not catch transient `DirectoryNotFoundException`/disappearing-temp races on ordinary writes.
- [BH-6] `low` (patch) — Confirmed at `CliOutputContractTests.cs:756,764`: `PostPreflightSwapDuringGatewayCallRefusesProfileWriteAsync` sets `--correlation-id` equal to `QueryCliHarness`'s hardcoded `messageId`, so swapping the two fields would go undetected.
- [BH-7] `low` (patch) — Confirmed at `CliOutputContractTests.cs:684-775`: post-preflight swap tests cover only `mcpcli.json` (not `.lock` or `.tmp-*`); `config` mutation post-preflight shares the same `CliRunner.RunAsync` catch block already proved by `query`.
- [BH-8] `false` (reject) — `CliRunner` intentionally has no `beforeExistingDestinationOpen` hook (matching existing `OpenedResultFileCannotAliasTheProfileAsync:520` and `SwappedFifoAndRegularResultAreRefusedAsync:612`), and `CliRunner`'s `ProfileOutputConflictException` stdout/stderr/exit-2 mapping is already proved end-to-end across all read/display and post-preflight `query` paths.
- [BH-9] `low` (patch) — Confirmed at `CliOutputContractTests.cs:217-455`: minor breadth gaps for `--format table` on table verbs, inline `--token` on `config profile add`, and `.lock`/`.tmp-*` on `MCPCLI_HOME` subprocesses (Windows symlink skip is intentional and matches existing suite).
- [BH-10] `low` (patch) — Confirmed at `QueryCliHarness.cs:185`: an uncaught exception in `_onRequest?.Invoke()` leaves `context.Response` open so `HttpClient` hangs until the 15-second timeout.
- [BH-11] `false` (reject) — `_bmad-output/initiative-mcpcli/archive-v6/epic-5-context.md` was refreshed as required by `step-01-clarify-and-route.md` (Step A.2–A.3) because `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md` in `_bmad-output/initiative-mcpcli` was newer than the cached context file.
- [BH-12] `false` (reject) — `epic-2-retro-item-1-protect-profile-output` and Story 5.23 finalize together at Step 5, and `../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md:430` annotations for Stories 5.22/5.24 are pre-existing outside Story 5.23 while updating AD-14 at `:183` and `:430` directly fulfills Task 5.
- [ECH-1] `medium` (patch) — Confirmed at `CliOutput.cs:159-173` (shared root cause with BH-3): `NormalizeWindowsComparisonPath` does not strip `\\.\` or `\\.\UNC\` prefixes.
- [ECH-2] `medium` (patch) — Confirmed at `CliOutput.cs:159-173` (shared root cause with BH-3): `NormalizeWindowsComparisonPath` trims trailing dots/spaces only from the leaf, not intermediate parent segments.
- [ECH-3] `medium` (patch) — Confirmed at `CliOutput.cs:127-137` (shared root cause with BH-2): missing reserved targets accessed through `subst`, 8.3, firmlink, or bind-mount parents bypass string-only comparison.
- [ECH-4] `medium` (patch) — Confirmed at `CliOutput.cs:125-137` (shared root cause with BH-4): `Pipe`/`Device` targets at reserved paths bypass macOS case-insensitive comparison and `FileIdentity` matching.
- [ECH-5] `medium` (patch) — Confirmed at `CliOutput.cs:145-149` (shared root cause with BH-5): `Directory.EnumerateFiles` uses case-sensitive matching by default on Unix, missing differently-cased `.tmp-*` files on macOS case-insensitive volumes.
- [ECH-6] `medium` (patch) — Confirmed at `CliOutput.cs:105-149` (shared root cause with BH-5): deleting `parent` between `Directory.Exists` and `Directory.EnumerateFiles` throws uncaught `DirectoryNotFoundException` on ordinary writes.
- [ECH-7] `medium` (patch) — Confirmed at `CliOutput.cs:125-173` (shared root cause with BH-2/BH-3): spec claim of closing `subst`/8.3/extended-length/trailing-dot bypasses requires `\\.\`, per-segment trailing-dot/space normalization, and missing-target parent-directory identity matching.
- [VG-1] `medium` (patch) — Pre-verified at `CliOutput.cs:118-129` and `CliOutputContractTests.cs:1874-1876`: `\\?\`-prefixed `profilePath` tests only `store.ProfilePath` and not `.lock` or `.tmp-*` destinations.
- [VG-2] `medium` (patch) — Pre-verified at `CliOutput.cs:145-146` and `CliOutputContractTests.cs:2163-2238`: no test overwrites an existing ordinary regular `--output` file while a stale `.tmp-*` file exists in the profile directory.
- [VG-3] `medium` (patch) — Confirmed at `CliOutput.cs:159-173` (shared root cause with BH-3/ECH-1): `NormalizeWindowsComparisonPath` omits `\\.\` and `\\.\UNC\` device namespace prefixes.

### Follow-up review

- [R2-BH-1] `high` (patch) — Staging a missing destination uses the parent path after the initial check. A substituted parent can place staging and publication in the protected store.
- [R2-BH-2] `high` (patch) — On Unix, a transaction can publish its staged inode between the old profile identity check and the temporary scan, evading both.
- [R2-BH-3] `high` (patch) — The enumeration default silently skips a directory that can be traversed but cannot be listed. An opened transaction alias can then evade the identity check.
- [R2-BH-4] `medium` (patch) — A missing Windows stream does not supply an identity for its aliased base file. Check the base before using missing-target rules.
- [R2-BH-5] `maybe-false` (defer) — Case-variant reservation is intentional on Windows and macOS. An unusual Linux case-folded mount would need a native fixture to establish the behavior for missing targets.
- [R2-BH-6] `false` (reject) — The CLI junction case may resolve to the protected path before comparing directory identities, but the paired direct invocation uses the still-distinct path and fails if the identity guard is removed.
- [R2-BH-7] `low` (patch) — The subprocess helper requested child termination but did not wait for fixture files to be released or drain its stream tasks.
- [R2-BH-8] `low` (reject) — Recording which systems were actually tested is verification bookkeeping in this spec, not a product finding.
- [R2-BH-9] `low` (patch) — The sprint comment still described the initial findings as open after their checklist was closed. Final tracking must report the review outcome.
- [R2-BH-10] `false` (reject) — The Builds pin and CI files in the baseline diff come from a separate committed Hexalith.CiCd delivery, not this working-tree patch.
- [R2-EC-1] `low` (reject) — A hard link to a dangling symlink object itself would create an outside target without changing the symlink object. The frozen identity rule covers existing regular destinations, not identities of dangling links.
- [R2-EC-2] `high` (patch) — The same incomplete temporary enumeration as R2-BH-3 can miss a transaction alias in a directory that denies listing.
- [R2-EC-3] `high` (patch) — A redirected parent can send the missing-file path into a reserved directory between inspection and publication, as in R2-BH-1.
- [R2-EC-4] `medium` (patch) — Native .NET 11 confirms that expanding a Windows profile leaf strips terminal dots or spaces, but those characters are significant inside the actual lock and temporary names.
- [R2-EC-5] `medium` (patch) — Native .NET 11 confirms that combining a parent with a single-letter ADS component drops the parent and treats that component as drive-relative.
- [R2-EC-6] `low` (patch) — Child process termination can race fixture cleanup on timeout, as in R2-BH-7.
- [R2-EC-7] `false` (reject) — The story explicitly reserves Windows and macOS case variants, including existing non-Missing targets. Distinct-case paths on these platforms are intentionally conservative.
- [R2-EC-8] `low` (reject) — A native Windows junction, hard-link identities, and direct missing-parent alias checks exercise the mechanisms. An additional Windows 8.3 fixture would depend on the volume's short-name settings.
- [R2-VG-1] `medium` (patch) — Verification confirmed the allowed case did not use a reserved leaf in a different directory and would miss a mutation that removed the directory identity equality check.

## Verification

**2026-12-02 follow-up evidence**

- Closed all 13 recorded patch items. The follow-up review also added a final protection check before publishing a new result, checks the published profile after scanning temporary entries, refuses an incomplete directory scan, and validates the base identity of Windows stream aliases. The user-facing error and output contracts remain unchanged.
- Restore and Release solution build passed with zero warnings and errors. The six ordinary Linux suites passed with 2,468 successes, 27 skips, and zero failures (CLI 873, Core 984, Manifest 465, MCP 107, Abstractions 20, Analyzers 19). Native Windows output-contract tests passed with 100 successes, 32 skips, and zero failures. A macOS run and a live SMB share were not available.
- The new Windows relative-path case and the Linux symlink-chain, cross-volume, and stale-entry cases failed against the pre-fix product and passed on the updated product. Guard-removal checks also detected lexical parent normalization, missing-ancestor error propagation, hidden-file omission, and incorrect drive-colon handling.
- `python3 references/Hexalith.Builds/check.py` exited 1 at its clean-tree guard because this patch is uncommitted. No staging, commit, or push was requested. The story remains in review pending that check on a committed candidate.

**Commands:**
- `dotnet restore Hexalith.McpCli.slnx && dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror` -- expected: 0 warnings, 0 errors.
- `dotnet test tests/Hexalith.McpCli.Cli.Tests --no-build --configuration Release` -- expected: all CLI tests pass, including new Story 5.23 cases.
- `dotnet test tests/Hexalith.McpCli.Core.Tests --no-build --configuration Release` -- expected: all Core tests pass.
- `dotnet test tests/Hexalith.McpCli.Manifest.Tests --no-build --configuration Release` -- expected: all Manifest tests pass.
- `dotnet test tests/Hexalith.McpCli.Mcp.Tests --no-build --configuration Release` -- expected: all MCP tests pass.
- `dotnet test tests/Hexalith.McpCli.Abstractions.Tests --no-build --configuration Release` -- expected: all Abstractions tests pass.
- `dotnet test tests/Hexalith.McpCli.Analyzers.Tests --no-build --configuration Release` -- expected: all Analyzers tests pass.
- `python3 references/Hexalith.Builds/check.py` -- expected: passes.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R6 (FR-14), R10 (FR-18), R14 (NFR-5).

As an operator, I need a mistaken `--output` destination to leave my profiles readable and my selection intact. McpCli owns the CLI result writer and profile store. This addresses the profile overwrite recorded during Story 2.11. [AD-14](../../../architecture-mcpcli-2026-09-22/architecture-mcpcli-2026-09-22.md) · [Deferred-work ledger](../../../deferred-work.md)

- For every CLI verb that writes results to a file, reserve the selected profile path, its lock and its transaction temporary paths. Compare resolved paths for missing destinations and filesystem identities for existing files, including hard links.
- Refuse a collision before a profile mutation, Gateway submission or result write. Verify the actual write still targets an allowed file if the destination changes after preflight. A collision produces the ordinary `internal_error` document on stdout and exit code 2.
- Reproduce the collision with an isolated profile store. Exercise direct paths, aliases and a destination changed after preflight. Verify preflight refusals cause zero Gateway submissions and no profile mutation. Reopen the store and confirm its bytes, selected profile and permissions survived. An ordinary output destination must still receive the result.
