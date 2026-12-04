---
title: 'Keep CLI Output and Exit Codes Predictable'
type: feature
created: '2026-10-09'
status: done
baseline_commit: '52cf2aa31e40b04d2defaa39818e8a53c5eadbee'
route: 'dispatch'
review_loop_iteration: 6
context:
  - '_bmad-output/initiative-mcpcli/archive-v6/epic-2-context.md'
ticket: 11
baseline_revision: 52cf2aa31e40b04d2defaa39818e8a53c5eadbee
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Parser errors print usage and exit 1, breaking the Epic 2 script contract. Empty tables contain a spurious row, HTTP refusal omits the release cue, and bad result paths can fail after a Gateway call or profile mutation.

**Approach:** Route parser failures through the existing error writer, fix tables and HTTP wording, and preflight predictable output failures before side effects. Test and document the cross-verb contract.

## Boundaries & Constraints

**Always:** Exit 0 means result, 1 means only `describe --lint` findings, and 2 means no result. Non-MCP errors are one `{ "error": ... }` JSON object on stdout, regardless of format/output; pre-request MCP errors use stderr and leave stdout empty. Parse failures use safe `invalid_arguments` messages without raw token values. Preserve help/version. JSON uses the canonical serializer; only discovery/config displays use tables. Diagnostics and format notes use stderr. Preflight predictable output failures before Gateway calls or profile mutations while preserving file, link, permission, and device behavior. Document residual runtime write failures.

**Never:** Change Core records, Gateway semantics, Profile transactions, MCP JSON-RPC, or `references/`. Preserve JSON escaping and Story 2.2's explicit `activeProfile: null` clear result.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|---------------|---------------------------|----------------|
| Parse | Unknown verb/option, surplus config token, missing value, invalid/overflowing number | No action, help, token echo, Gateway request, or profile write | `invalid_arguments`, exit 2; MCP startup uses stderr |
| Result | Discovery, config, describe, send, query; default or `--output` | Canonical document on stdout or file; file output leaves stdout empty | No-result failure leaves existing file intact |
| Table | Empty/nonempty discovery, config, JSON-only verbs | Header plus actual rows; JSON-only verbs emit JSON and one stderr note | Same exit, including lint exit 1 |
| Preflight | Unusable output path on send/query/config mutation | No Gateway request/profile change; target intact | Safe `internal_error`, exit 2 |
| Catalog/MCP | Diagnostics, `--strict`, HTTP transport | Diagnostics on stderr; HTTP refused before Catalog | Strict `catalog_invalid`; HTTP `unsupported_transport` and next-release cue on stderr, empty stdout |

</frozen-after-approval>

## Code Map

- `src/Hexalith.McpCli/Program.cs`, `Cli/CliRunner.cs` -- direct `Parse(...).InvokeAsync()` bypasses errors; add checked invocation. Classify unknown single- and double-dash option tokens against the selected command and inherited globals, even when System.CommandLine consumes them as optional positional arguments or transport values; honor `--` as the end of option parsing. Derive help aliases, including `/h` and `/?`, from the root `HelpOption`; reject attached values on valueless help/version flags. Bare help consists only of the command path and help aliases before `--`; any other token mixed with help returns safe `invalid_arguments` on the ordinary channel (stderr for MCP). Bare root, parent, and verb help and normal version still succeed. A discovery/config operation that has already determined it will return no result must preserve that error regardless of an unusable output path. Preserve response-file policy, lint status, and transport-first check.
- `src/Hexalith.McpCli/Cli/GlobalOptionsBinding.cs` -- map known parse failures, including malformed Boolean flags whose parser error has no `OptionResult`, to public argument names from recognized original option tokens without token echo.
- `src/Hexalith.McpCli/Cli/CliOutput.cs` -- reuse serializer/writer; fix `FormatTable` empty rows and escape structural characters in raw module/operation cells while preserving config cells' already serialized JSON escapes. Add nonmutating output preflight for both new and existing destinations, including the writer's system-temp staging/backup location and file-type-specific direct writes. Check effective Unix write permission for FIFOs/devices without mistaking unrelated mode bits for access or rejecting a valid named POSIX ACL grant; keep platform native stat offsets correct.
- `src/Hexalith.McpCli/Cli/OutputFileType.cs`, a separate file for any new enum, and `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs` -- isolate nonblocking native file-type inspection in one CLI type, obey the one-C#-type-per-file baseline, and expose read-only profile validation for CLI error precedence; leave existing profile transactions unchanged. On Windows, distinguish an inaccessible existing target from a genuinely missing one without relying on `File.Exists`'s false-on-error behavior.
- `src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs` and its interface or a narrow equivalent seam -- place the same nonmutating output preflight after Core has identified every no-result catalog, lookup, and validation failure, but immediately before the real Gateway call. Avoid a second validation pass, duplicate message IDs, module-specific logic, or changed Gateway semantics. A failed preflight must never submit a request; a no-result Core error must never inspect the output destination.
- `src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs`, `Core/Catalog/CatalogProvider.cs` -- existing format/configuration/strict rules; do not duplicate.
- `tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs`, `DiscoveryCommandTests.cs`, `ExecutionFailureCommandTests.cs`, `QueryCliHarness.cs` -- stream capture, fixture Catalog, loopback count, file checks, MCP seams.
- `README.md` -- update the parser exception and exit/channel contract.

## Tasks & Acceptance

**Execution:**
- [x] `src/Hexalith.McpCli/Cli/CliRunner.cs`, `src/Hexalith.McpCli/Program.cs`, and `GlobalOptionsBinding.cs` -- route parser failures to safe `invalid_arguments`, including single/double-dash and parser-declared slash help aliases, attached flag values, malformed Boolean flags, options from another verb, and literal values after `--`. Map known malformed option names to public arguments. Preserve bare help/version; reject every operand or option mixed with help as safe `invalid_arguments` on the ordinary channel, including the MCP stderr channel. Refuse plain `mcp --transport http` with `unsupported_transport` and a next-release cue on stderr. Preserve no-result discovery/config errors independent of `--output`.
- [x] `src/Hexalith.McpCli/Cli/CliOutput.cs`, `CliRunner.cs`, and `OutputFileType.cs` -- render empty tables without phantom rows and escape structural characters in raw discovery cells while retaining config JSON escapes. Preflight predictable new/existing-file, link, staging/backup, permission, file-type, and sharing failures before side effects. On Windows, an access-denied existing path must fail instead of being classified missing. Check effective Unix access with POSIX ACL grants; permit usable devices and pipes without blocking preflight.
- [x] `src/Hexalith.McpCli/Cli/OutputFileType.cs`, a separate enum file, `src/Hexalith.McpCli.Core/Settings/ProfileStore.cs`, and the Core execution seam -- classify Unix file types without opening them, add nonmutating profile validation, and invoke output preflight after all Core no-result catalog/lookup/validation outcomes but before the real Gateway call. Preserve ProfileStore transactions byte-for-byte, Core records, Gateway semantics, one message ID per call, and the one-type-per-file rule.
- [x] `tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs` -- cover every matrix row through the CLI entry path, including unknown and unrelated-verb options, all help aliases and malformed attached/Boolean values, literal `--help` after `--`, partial/blank operation and profile operands, invalid URL/format/config values with help, HTTP plus help, and safe argument names. Assert no-result discovery/send/query errors keep their documents with bad `--output`, while predictable bad output blocks real Gateway calls and all four profile mutations. Cover existing regular-file and valid symlink output success, new-file and existing-file staging, occupied sockets, invalid proc fds, unusable links, FIFO permissions, Windows inaccessible/read-only targets, and invalid add/remove operands crossed with bad output. Keep successful send/query file results, lint/strict, Catalog diagnostics, current-build executable tests, and safe Windows fixture cleanup.
- [x] `tests/Hexalith.McpCli.Cli.Tests/DiscoveryCommandTests.cs` -- assert empty tables have a header and no blank data row; cover module and operation descriptions containing tab and newline without extra table columns or rows, and ensure config table JSON escapes remain parseable.
- [x] `README.md` -- document JSON/error routing, formats, exits 0/1/2 (including help, version, and normal MCP shutdown exceptions), diagnostics, `--strict`, HTTP refusal, and residual write-failure risk.

**Acceptance Criteria:**
- Given any non-MCP result or no-result failure, when a shell script captures stdout, stderr, status, and an optional output file, then exactly the documented destination contains the document and status is 0, 1, or 2 according to the result contract.
- Given a malformed invocation, when parsing fails, then no verb action runs and the invocation exits 2 with one safe addendum §G `invalid_arguments` document.
- Given `mcp --transport http`, when the CLI parses transport before Catalog construction, then stderr contains `unsupported_transport` and a next-release message, stdout is empty, and status is 2.

## Implementation Notes

- The final parser patch rejects leading directive-shaped tokens before invoking a verb. The CLI-entry regression test checks that profile bytes remain unchanged. The README now documents attached option-like values and slash help-alias forms.
- The table fixture exercises tab, newline, carriage return, and backslash descriptions through `modules` and `operations`. The Release CLI suite passed 451 tests with two Windows-only skips. Parse, result, table, preflight, and Catalog/MCP matrix rows are covered by passing CLI tests in `CliOutputContractTests`, `DiscoveryCommandTests`, and `ExecutionFailureCommandTests`.
- The Builds submodule already pinned EventStore 3.119.0 while `tools/dependency-policy.json` still allowed 3.117.1. Aligning its two existing policy entries made the fresh-restore Manifest suite pass; no package reference or submodule pointer changed in this run.

## Spec Change Log

- 2026-10-09 review loop 7: Replaced the duplicated help semantic validator with the approved bare-help rule. Help aliases come from `HelpOption`; supplied operands or options mixed with help produce safe `invalid_arguments`. The implementation also adds a stable preflight failure message, portable Linux `statx` inspection, parser option and Boolean fixes, checked test/conformance entry paths, and regression coverage for runtime writes, device and pipe output, precedence, and cleanup. The six test projects and conformance loopback passed on Linux; Windows and non-Linux native branches remain deferred for platform runs.
- 2026-10-09 review loop 1: B2-B7, E1-E4/E6, and V2 exposed incomplete parser precedence, table-cell, and output-path guidance. The Code Map, tasks, and Design Notes now require malformed help to fail, config operand errors before destination errors, all writer staging locations and file types to be preflighted, and one physical row per table item. The known-bad state was a successful `--help --bogus`, profile mutation or Gateway call before predictable output failure, rejection of usable FIFOs, and multiline table rows. KEEP: canonical safe error serialization and stderr routing; `activeProfile: null`; the existing result writer's symlink/permission/device semantics; empty table header without a phantom row; HTTP next-release cue; focused contract tests, all project suites, CRLF, and README explanation. V1 also requires a symlink preflight regression test. B1 is a pre-existing profile/output path collision and is not solved by changing Profile transactions.
- 2026-10-09 review loop 2: R2-B1/B2/B5/B8 exposed incomplete help/version and config-validation precedence and platform test guidance. The Code Map, tasks, and Design Notes now distinguish bare help/version from malformed mixtures, require all config validation before preflight, and make the isolated staging test use the current build and platform home/temp settings. The known-bad state was exit 2 for bare help, exit 0 for malformed version, an output-path error masking an invalid profile field, and a stale or platform-ineffective process test. KEEP: the prior loop's safe error and output behavior; working temporary-stage/socket/symlink/proc-fd/FIFO preflight; lint and strict behavior; table row escaping without double-escaping serialized config values; HTTP next-release cue; clean build and per-project suites. R2-E2 requires FreeBSD `st_mode` at the verified struct offset; R2-B3/E3 require a mode check for devices. R2-V2/V3/V4 and R2-E6 require the additional direct regression cases.
- 2026-10-09 review loop 3: R3-B1-B4/B8 and R3-E3 showed System.CommandLine may consume unknown options as values, no-result validation can be masked by output preflight, Unix any-write-bit checks can accept a mode-denied FIFO, and Windows environment overrides cannot safely isolate the production profile path. The Code Map, tasks, and Design Notes now require explicit token classification, all-verb validation precedence, an effective nonblocking Unix permission probe, and Windows process-home test gating. The known-bad state was `catalog_empty`/`unsupported_transport`/help instead of `invalid_arguments`, mutation before a mode-denied FIFO failure, and a Windows test touching a real profile. KEEP: original profile transactions byte-for-byte; read-only validators; successful bare help/version; safe parser documents; table escaping and config JSON; system-temp/socket/symlink/proc-fd/FIFO preflight; lint/strict channels; current-build executable tests; CRLF and all project suites. R3-V1/V2 require new staging and invalid-value tests. R3-B5/B6 are deferred pre-existing FIFO wait and proc pseudo-file behavior.
- 2026-10-09 review loop 4: R4-B1-B6/B9, R4-E1-E4, and R4-V2/V3 exposed command-agnostic option collection, unchecked single-dash tokens, invalid attached help/version values, mishandled `--`, partial-operand help suppression, ACL-hostile permission checking, and output preflight masking a known discovery error. The Code Map, tasks, and Design Notes now require selected-command option classification, safe short-option and flag parsing, end-of-options handling, no-result error precedence, and ACL-aware effective access. The known-bad state was `catalog_empty`, `unsupported_transport`, or help for malformed tokens; `internal_error` replacing a known discovery error; and refusal of an ACL-writable output. KEEP: the previous loop's nonmutating ProfileStore validators and unchanged transactions; safe JSON/stderr channels; table/config serialization; stage/socket/symlink/proc-fd/FIFO checks; effective owner denial; lint/strict outcomes; current-build and isolated-process tests; all suites and CRLF. R4-B12/B13 and R4-V1 require successful send/query file tests, a separate enum file, and `allowedExtensions` precedence coverage. The pre-existing profile/output collision and proc pseudo-file behavior remain deferred; the rare Unicode display issue remains rejected.
- 2026-10-09 review loop 5: R5-B1-B8, R5-E1-E5/E7-E9, and R5-V3 exposed fragmented help validation, including the slash alias, malformed Boolean values, literal help after `--`, blank or missing names, invalid URL, HTTP refusal, and an output check that can mask Core no-result errors; Windows `File.Exists` can hide an inaccessible existing target. The Code Map, tasks, and Design Notes now require one semantic validation path for every supplied option/operand before help, a Core pre-Gateway preflight seam after all no-result checks, and a Windows attributes probe that distinguishes missing from inaccessible. The known-bad state was exit 0/help for malformed commands, `internal_error` instead of an available no-result error, or a profile/Gateway side effect before a predictable Windows output failure. KEEP: v4's selected-command scanner, literal `--` support, ACL-aware effective permission, nonmutating profile validators and unchanged transactions, correct discovery error precedence, table/config JSON, stage/socket/symlink/proc-fd/FIFO preflight, lint/strict channels, successful send/query file results, current-build tests, CRLF, and all project suites. R5-B10/B12 and R5-V1/V2 require known Boolean argument names, README exit-zero exceptions, and crossed existing-file/link and add/remove tests after loopback. The profile/output collision and proc pseudo-file behavior remain deferred; rare Unicode display and runtime format-note issues remain rejected.

## Review Triage Log

| Finding | Verdict | Evidence and route |
| --- | --- | --- |
| B1 profile path as output | medium | `config use --clear` writes its result over the profile path. The writer allowed this before Story 2.11; defer this pre-existing profile/output collision. |
| B2 existing-file staging directory | high | Preflight checks the destination but `WriteResultFileAsync` stages existing files in `Path.GetTempPath()`. A missing temporary directory permits mutation before exit 2; bad_spec. |
| B3 Unix socket destination | high | `File.Exists` returns false for an occupied socket path, so the action runs before `File.Move` fails; bad_spec. |
| B4 invalid operands versus output path | medium | `config set --output /tmp` currently reports `internal_error` before the missing-operand `invalid_arguments`; bad_spec. |
| B5 help plus malformed option | medium | `modules --help --bogus` exits 0 with help; the malformed option is ignored; bad_spec. |
| B6 failed or unavailable `statx` | medium | A non-Linux or failed `statx` check leaves `knownRegular` false and skips the regular-file access probe; bad_spec. |
| B7 tab or newline in table description | medium | Catalog validates non-whitespace descriptions but permits tab and newline, which the table writer emits as extra columns or rows; bad_spec. |
| B8 gitlink changes in baseline diff | false | The three gitlink moves are already in committed HEAD `bfb2ae3`, after the preserved `baseline_commit`; Story 2.11 did not change them. |
| E1 invalid proc fd | medium | `IsProcFdPath` returns before validating the descriptor, so an invalid fd can fail only after an action; bad_spec. |
| E2 temporary staging directory | high | Same outcome as B2: existing-file preflight omits the writer's temporary staging directory; bad_spec. |
| E3 write-only FIFO on non-Linux/fallback | medium | Without a file-type result, mode checking rejects a write-only FIFO although the direct writer can use it; bad_spec. |
| E4 Windows sharing mode | medium | The preflight probe uses `FileShare.ReadWrite` while the later destination update uses `FileShare.Read`; an existing writer can pass the first and block the second; bad_spec. |
| E5 Windows read-only test cleanup | low | `BadConfigOutputPathPreventsProfileMutationAsync` leaves a read-only file for recursive directory deletion; direct test cleanup patch after loopback. |
| E6 existing-file staging claim | high | Same demonstrated omission as B2 and E2; bad_spec. |
| V1 symlink side-effect coverage | medium | The gap reviewer found no preflight test through a symlink to an unusable target; add a profile-mutation regression case after loopback. |
| V2 temporary staging directory | high | The gap reviewer reproduced profile creation followed by `internal_error` with an existing output file and missing `TMPDIR`; bad_spec. |
| R2-B1 plain help | high | Reparse without help treats bare `--help` and parent `config --help` as missing-command errors; reproduced root `--help` exiting 2. Bad_spec. |
| R2-B2 malformed version | medium | `--version --bogus-secret` exits 0 because version suppresses parser errors; reproduced in the built CLI. Bad_spec. |
| R2-B3 device permissions | medium | The character/block-device branch returns without checking write permission, so a mode-denied device can fail after an action. Patch via the existing mode helper. |
| R2-B4 profile path as output | medium | Carried B1: the same pre-existing profile/output collision remains; retain its defer route and do not defer again. |
| R2-B5 invalid config field precedence | medium | `config set` checks only missing operands before preflight; `_profileStore.Set` validates the field afterward. Bad_spec. |
| R2-B6 config table JSON escaping | medium | `TableCell(JsonSerializer.Serialize(...))` doubles backslashes already escaped by JSON; reproduced with a tenant containing a backslash. Direct patch. |
| R2-B7 hardcoded Debug executable | medium | A Release test launches a Debug path, which can be stale or absent. Direct test patch. |
| R2-B8 Windows temp environment | medium | The isolated process sets only Unix `TMPDIR`/`HOME`, whereas Windows uses `TEMP`/`TMP` and a Windows home source. Bad_spec for cross-platform test setup. |
| R2-B9 console parallelism | false | `tests/Hexalith.McpCli.Cli.Tests/AssemblyInfo.cs` sets xUnit v3 parallelization to None for the whole test assembly. |
| R2-E1 malformed version | medium | Same demonstrated bad outcome as R2-B2; bad_spec. |
| R2-E2 FreeBSD stat offset | medium | FreeBSD's current `struct stat` places `st_mode` after device, inode, and link count; the 16-byte read selects link count, misclassifying regular files. Direct offset patch. |
| R2-E3 device permissions | medium | Same missing write-permission check as R2-B3; patch. |
| R2-E4 seekable device outside `/dev` | maybe-false | The writer's direct-device branch depends on nonseekability or a `/dev` path; a reachable seekable device elsewhere was not demonstrated. Defer this unverified medium risk pending a concrete mounted-device path. |
| R2-E5 vertical-tab or terminal escapes | low | A trusted Contracts description can contain these control characters; terminal display can be disturbed, but this is rare and full control-character encoding adds complexity. Reject. |
| R2-E6 lint/diagnostic assertions | medium | The new contract test file contains no lint, strict, or Catalog diagnostic case although its task requires them; add focused assertions. Patch. |
| R2-V1 stale executable | medium | Preverified: the Release suite can run a stale Debug CLI. Patch to launch the current build output. |
| R2-V2 remove/use/set preflight coverage | medium | Preverified: all three new mutation preflight sites lack bad-output regression cases. Add parameterized tests. Patch. |
| R2-V3 operation table escaping coverage | medium | Preverified: only a module table row uses structural characters in tests. Add an operation row assertion. Patch. |
| R2-V4 executable parser wiring | medium | Preverified: the new parser tests call the runner directly, so reverting `Program.Main` would go undetected. Add a malformed process invocation. Patch. |
| R3-B1 unknown option as positional | high | `operations --bogus-secret` can bind the optional module argument, and `query --help --bogus-secret` can succeed as help; bad_spec. |
| R3-B2 missing MCP transport value | medium | `mcp --transport --bogus-secret` treats the option-like token as a value and reports `unsupported_transport`; bad_spec. |
| R3-B3 discovery validation precedence | medium | `operations --output <directory>` preflights before the missing-module check and reports `internal_error`; bad_spec. |
| R3-B4 Unix permission class | high | Mode `0002` passes an any-write-bit check for the file owner, then the writer fails after profile mutation; bad_spec. |
| R3-B5 FIFO without reader | medium | The blocking FIFO open is pre-existing direct-write behavior. A reader may connect later; absence at preflight is transient, so defer this runtime wait rather than reject an otherwise usable pipe. |
| R3-B6 proc pseudo-regular destination | medium | `/proc/self/comm` reports a regular type but truncates/reshapes the result. The writer had this behavior before Story 2.11; defer unsupported pseudo-files with an explicit follow-up guard. |
| R3-B7 profile path as output | medium | Carried B1: the same pre-existing collision remains, so retain its defer route without adding another entry. |
| R3-B8 Windows process home isolation | high | Existing Windows tests skip environment-based home overrides; `USERPROFILE` may not redirect `GetFolderPath`, so the subprocess can touch a real profile. Bad_spec. |
| R3-B9 Windows environment key casing | medium | Removing only uppercase `EVENTSTORE_` keys leaves lowercase equivalents on Windows; direct test helper patch. |
| R3-B10 duplicated profile setting logic | false | `Set` and `ValidateSet` currently accept the same fields and validations; future divergence is hypothetical. Existing transaction code is intentionally preserved byte-for-byte. |
| R3-E1 FIFO without reader | medium | Same pre-existing blocking-writer behavior as R3-B5; defer. |
| R3-E2 Unicode line separator | low | U+2028/U+2029 can affect terminal display, but a tab-separated reader still sees one LF-delimited row. Reject the rare display issue. |
| R3-E3 Unix permission class | high | Same mode `0002` defect as R3-B4; bad_spec. |
| R3-V1 new-file staging test | medium | Preverified: no test makes a new destination's parent unwritable before a profile mutation. Add a regression case. |
| R3-V2 invalid supported profile value test | medium | Preverified: `ValidateSet` could omit value validation without failing a current bad-output precedence test. Add an invalid `allowTenantOverride` value with bad output. |
| R3-V3 denied device test | low | The device branch shares the Unix write-mode guard already exercised by read-only regular output and the nonregular path by FIFO tests. An owned denied character-device fixture requires special OS privileges; reject this extra fixture. |
| R4-B1 option from another verb | medium | Reproduced `operations --clear` returning `catalog_empty`: collecting every command's options lets another verb's flag become the optional module. Bad_spec: resolve against the selected verb and inherited globals. |
| R4-B2 unknown short option | high | Reproduced `operations -x` returning `catalog_empty` rather than `invalid_arguments`; short option-shaped tokens are unchecked. Bad_spec. |
| R4-B3 malformed help plus short option | medium | Reproduced `operations --help -x` exiting 0 with help; the same unchecked short token is suppressed by help. Bad_spec, grouped with R4-B2. |
| R4-B4 short transport value | medium | Reproduced `mcp --transport -x` returning `unsupported_transport`; the transport value guard sees only double-dash tokens. Bad_spec, grouped with R4-B2. |
| R4-B5 end-of-options separator | medium | Reproduced `config set dev tenant -- --foo` returning `invalid_arguments`; the scanner treats a literal value after `--` as an option. Bad_spec. |
| R4-B6 attached flag values | medium | Reproduced `--version=foo` and `--help=foo` exiting 0. These malformed flag invocations bypass parser errors. Bad_spec. |
| R4-B7 profile path as output | medium | Carried B1: `config use --clear --output <profile path>` can overwrite the profile. Pre-existing writer behavior; defer once after loopback. |
| R4-B8 proc pseudo-file output | medium | Carried R3-B6: `/proc/self/comm` is a pseudo-regular target that does not retain the result. Pre-existing writer behavior; defer once after loopback. |
| R4-B9 POSIX ACL grant | medium | A named ACL can grant the current nonowner write access even when the other-class mode bits are clear; `faccessat` accounts for that grant, but the subsequent manual class check rejects it. Bad_spec: make the effective access probe authoritative for normal principals while preserving mode-denied behavior. |
| R4-B10 Unicode/control display | low | Carried R3-E2 for Unicode line separators; additional terminal control characters can disturb display but not LF-delimited rows. Reject the rare display issue because broad encoding adds complexity. |
| R4-B11 HTTP cue for ftp | false | The message says HTTP is planned and only stdio is currently available; both statements remain true when `ftp` is requested. It does not identify ftp as HTTP. |
| R4-B12 send/query file success test | medium | Existing tests cover failures with `--output`, but none checks a successful send or query file result. Add a direct cross-verb success regression after loopback. |
| R4-B13 nested Kind enum | medium | The required Hexalith baseline says each C# type, including enums, gets its own file; `OutputFileType.Kind` violates that rule. Move it to its own named file after loopback. |
| R4-E1 unknown single-dash operand/transport | high | Same reproduced defect as R4-B2/B4; bad_spec. |
| R4-E2 unrelated verb option | medium | Same reproduced defect as R4-B1 (`operations --transport` is accepted as an optional module); bad_spec. |
| R4-E3 end-of-options terminator | medium | Same reproduced defect as R4-B5; bad_spec. |
| R4-E4 partial operands plus help | medium | `config set dev tenant --help` exits 0 although the supplied config set invocation lacks a value; unlike bare verb help, partial operands should be validated. Bad_spec. |
| R4-E5 macOS real/effective credentials | maybe-false | `access(2)` uses real credentials on macOS, so a process with different effective credentials may be misclassified. No switched-credential macOS run or reachable target was supplied; defer this unverified medium portability risk pending such a fixture. |
| R4-E6 Unicode line separators | low | Carried R3-E2: U+2028/U+2029 do not create LF-delimited rows; reject the rare display issue. |
| R4-E7 new-file temp staging claim | false | The writer stages new files beside their destination; the test exercises an unusable new-file parent. Only existing files use `Path.GetTempPath()`, so the cited test matches the actual writer path. |
| R4-V1 allowedExtensions precedence test | medium | Preverified gap: malformed `allowedExtensions` plus bad output is not asserted; add a case so omitting `ValidateProfile` in the new validator fails a test. |
| R4-V2 short option scanning | high | Same reproduced `operations -x` and `mcp --transport -x` defect as R4-B2/B4; bad_spec. |
| R4-V3 no-result error masked by output | medium | Reproduced `operations missing` returning `catalog_empty` with a valid output path but `internal_error` with `--output /tmp`. A known no-result discovery failure should keep its error regardless of output path. Bad_spec. |
| R5-B1 slash help alias | medium | Reproduced `operations sample --kind bad /?` and `/?=foo` exiting 0. The slash help alias bypasses the option scanner and malformed-help validation; bad_spec. |
| R5-B2 malformed Boolean plus help | medium | Reproduced `modules --strict=foo --help` exiting 0 although the Boolean conversion fails without help; bad_spec. |
| R5-B3 literal help after separator | medium | `HasHelpValidationFailure` removes every `--help` token, including a literal positional value after `--`; `config set dev actor --help -- --help` then loses the required value. Bad_spec. |
| R5-B4 blank names plus help | medium | Reproduced blank `operations`, `describe`, and `send` names exiting 0 with help although the supplied name is invalid. Bad_spec. |
| R5-B5 invalid URL plus help | medium | Reproduced `modules --url ftp://bad.example/ --help` exiting 0 while normal settings resolution rejects the URL. Bad_spec. |
| R5-B6 HTTP plus help | medium | Reproduced `mcp --transport http --help` exiting 0 with help on stdout, bypassing the spec's transport-first refusal and stderr channel. Bad_spec. |
| R5-B7 execution no-result precedence | medium | `send` and `query` preflight before Core can return catalog, unknown-operation, or payload-validation errors; a bad destination can replace those no-result documents with `internal_error`. Bad_spec; preserve those errors before preflight while still probing before a Gateway request. |
| R5-B8 Windows inaccessible existing file | high | Windows `File.Exists` can return false when attributes are inaccessible, classifying an occupied target as missing; a writable parent can then pass preflight before a profile mutation or Gateway call. Bad_spec. |
| R5-B9 profile path as output | medium | Carried B1: a config result can overwrite its own profile file. This is pre-existing writer behavior; defer once after loopback. |
| R5-B10 malformed Boolean argument name | medium | Reproduced `--read-only=bad` returning `argument: arguments` because the parse error is not attached to an `OptionResult`. Map the known flag from the safe original option token; direct patch after loopback. |
| R5-B11 format note before runtime write failure | low | `CliOutput.WriteAsync` already emitted the JSON-only format note before a later file write in the baseline. A runtime failure can make the note misleading, but the rare pre-existing ordering is outside this change; reject the low-impact issue. |
| R5-B12 exit-zero README wording | low | The new README says exit 0 means a result although help, version, and normal MCP shutdown also exit 0. Clarify those documented exceptions with a direct text correction after loopback. |
| R5-E1 literal help after separator | medium | Same verified defect as R5-B3; bad_spec. |
| R5-E2 invalid Boolean plus help | medium | Same reproduced defect as R5-B2; bad_spec. |
| R5-E3 send/query payload without operation plus help | medium | Reproduced `send --payload {} --help` and `query --payload {} --help` exiting 0 despite missing required operation. Bad_spec. |
| R5-E4 config use clear=false plus help | medium | Reproduced `config use --clear=false --help` exiting 0, while the selected false flag and absent name cannot produce a result. Bad_spec. |
| R5-E5 Windows inaccessible existing file | high | Same File.Exists classification defect as R5-B8; bad_spec. |
| R5-E6 non-Linux effective credentials | maybe-false | Carried R4-E5 for macOS and extended to FreeBSD: `access(2)` uses real IDs, but no switched-credential target was demonstrated. Defer the unverified medium portability risk pending a platform fixture. |
| R5-E7 separator claim | medium | Same verified literal-help defect as R5-B3; bad_spec. |
| R5-E8 malformed help and partial operands claim | medium | Same outcomes as R5-B2 and R5-E3; bad_spec. |
| R5-E9 Windows preflight claim | high | Same File.Exists classification defect as R5-B8; bad_spec. |
| R5-E10 effective principal claim | maybe-false | Carried R4-E5/R5-E6; defer once after loopback with evidence needed for macOS or FreeBSD. |
| R5-V1 existing file/link success test | medium | Preverified gap: CLI success tests write new files; direct writer tests bypass new preflight for existing files and links. Add command-level success cases after loopback. |
| R5-V2 add/remove error precedence test | medium | Preverified gap: invalid add/remove operands are tested only with usable output, and bad output only with valid operands. Add crossed cases after loopback. |
| R5-V3 invalid URL plus help | medium | Same reproduced defect as R5-B5; bad_spec. |
| R6-B1 malformed help alias as option value | medium | Reproduced `modules --token /?=secret` and `operations sample --kind -?=secret` exiting 0 with help: the option scanner skips the following token before checking whether it is a malformed help alias. Direct parser patch after loopback. |
| R6-B2 missing payload file plus help | medium | Reproduced `send sample.create-item --payload @/path/does/not/exist --help` exiting 0, while the supplied file fails without help. `ValidateHelp` checks only payload presence and bypasses payload loading; bad_spec under the supplied-operand validation rule. |
| R6-B3 malformed extension plus help | medium | Reproduced `send sample.create-item --payload '{}' --extension invalid --help` exiting 0, while ordinary execution rejects the supplied extension. Core extension validation is absent from the help path; bad_spec, grouped with R6-B2. |
| R6-B4 invalid payload and paging plus help | medium | Reproduced malformed JSON and `query ... --page-size 0 --help` exiting 0; Core payload and paging validators run only during execution. Bad_spec, grouped with R6-B2. |
| R6-B5 unknown catalog name plus help | medium | Reproduced `operations missing --help` exiting 0 although ordinary discovery returns a no-result catalog error; help validation checks name presence but skips Catalog lookup. Bad_spec, grouped with R6-B2. |
| R6-B6 separated malformed Boolean argument | medium | Reproduced `modules --read-only maybe` returning safe `invalid_arguments` with `argument: arguments`; the parser supplies no OptionResult and the fallback recognizes only `--flag=value`. Direct parser patch after loopback. |
| R6-B7 profile path as output | medium | Carried B1/R5-B9: a config result can overwrite its own profile file. Pre-existing writer behavior; retain the prior defer route and do not append it again. |
| R6-B8 proc pseudo-file output | medium | Carried R3-B6/R5-B8: `/proc/self/comm` is accepted as a pseudo-regular target but does not retain the JSON result. Pre-existing writer behavior; retain the prior defer route and do not append it again. |
| R6-B9 staging create/delete rights | maybe-false | `ProbeStagingDirectory` creates a file and `TryDelete` suppresses deletion errors, but a Windows create-allowed/delete-or-rename-denied ACL fixture was not run; that fixture must show whether a later `File.Move` fails after an action. Potential unverified medium issue; defer only after loopback. |
| R6-B10 named POSIX ACL grant test | low | No CLI test grants a named ACL to a nonowner and asserts a successful result, so that uncommon permission path has regression risk. Establishing a second identity and ACL fixture adds substantial test setup; reject the low-impact test-only finding. |
| R6-B11 Windows staging ACL test | maybe-false | No Windows fixture exercises create permission without delete or rename permission; the ACL fixture described for R6-B9 would settle whether the claimed post-action failure is reachable. Potential unverified medium issue; grouped with R6-B9 after loopback. |
| R6-B12 strict diagnostics/lint coverage | false | `DiscoveryCommandTests.DiagnosticsAffectOnlyStrictAccessAsync` and `LintFlagChangesOnlyExitAndTableFallbackKeepsJsonAsync` already exercise CLI strict diagnostics and describe lint; coverage is not confined to `CliOutputContractTests`. |
| R6-E1 supplied send/query values plus help | medium | Same reproduced payload, paging, and catalog-bypass outcomes as R6-B2/R6-B4/R6-B5; `ValidateHelp` does not execute the Core validation path. Bad_spec. |
| R6-E2 wrong Boolean argument name | medium | Reproduced `modules --strict=true --read-only=bad` returning `argument: strict` even though the invalid value belongs to `readOnly`; `ParseFailure` takes the first recognized attached Boolean token. Direct parser patch after loopback. |
| R6-E3 staging permission probe | maybe-false | Same create-without-delete-or-rename Windows ACL claim as R6-B9; no permission fixture demonstrates the later failure. Potential unverified medium issue; defer only after loopback. |
| R6-V1 conformance host bypasses checked parser | medium | Preverified: `ConformanceHost/Program.cs` reflects `Parse` and calls raw `ParseResult.InvokeAsync`, while production calls `CliRunner.InvokeAsync`; malformed conformance invocations can have a different exit/channel contract. Direct adapter patch and malformed-command assertion after loopback. |
| R7-B1 profile path as output | medium | Carried B1: a config result can overwrite its profile; the pre-existing writer behavior remains deferred. |
| R7-B2 proc pseudo-file output | medium | Carried R3-B6: `/proc/self/comm` does not retain the result; the pre-existing writer behavior remains deferred. |
| R7-B3 fresh profile directory output | low | Preflight rejects a result beneath a not-yet-created `~/.eventstore/` directory. This rare path was already rejected as a low-impact special case; no new branch is warranted. |
| R7-B4 Windows staging ACL | maybe-false | Carried R6-B9: a create-only ACL might allow the probe but block a later move; a Windows ACL fixture is still needed to establish reachability. |
| R7-B5 probe cleanup failure | low | `TryDelete` can leave a probe if deletion fails, but surfacing a cleanup error after a valid check would add a new failure path for a negligible residue. Reject. |
| R7-B6 empty modules table test | low | The empty `ModulesDocument` rendering branch has no direct assertion; add a header-only case to the focused table test. Patch. |
| R7-B7 named POSIX ACL grant test | low | Carried R6-B10: no named-grant success fixture exists, but the multi-principal setup is disproportionate to this uncommon path. Reject. |
| R7-B8 Windows named-pipe test | maybe-false | No reachable single-instance Windows pipe outcome was shown; a Windows pipe server and CLI run would settle whether preflight disrupts it. Reject this low-impact exotic test request. |
| R7-B9 macOS and ARM CI | medium | Carried the existing `[Review][Defer]` decision and deferred-work entry: the shared CI workflow has only Ubuntu x64 coverage. Do not append another entry. |
| R7-B10 gitlinks | false | Carried B8: the six pointer moves are already committed between the preserved baseline and current HEAD; this story made no gitlink edit. |
| R7-B11 terminal controls | low | Carried R4-B10: controls other than tab and line endings may affect terminal display, but broad encoding is outside the accepted table contract. Reject. |
| R7-B12 review metadata | low | The change log's loop-7 label and frontmatter counter differ, but the requested fix edits this build's spec; reject under the review rule. |
| R7-B13 deferred platform evidence | low | The deferred-work evidence still describes Linux architecture-specific `stat` offsets after the switch to fixed-layout `statx`; correct that sentence directly. Patch. |
| R7-E1 dash-prefixed output value | false | `--output -x` treats `-x` as a valid relative filename, like other deliberately accepted dash-prefixed option values; a temporary-directory run exited 0 and created that file. |
| R7-E2 device outside /dev | maybe-false | The writer stages a seekable device path outside `/dev` while preflight accepts its device type, but no reachable such target was demonstrated. A privileged device-node or bind-mount fixture with `CanSeek` true would settle the potential post-mutation failure. Defer. |
| R7-E3 device claim | maybe-false | Same unverified device-path claim as R7-E2; group under its deferred fixture, without a second entry. |
| R7-V1 config preflight message | medium | Preverified gap: config mutation tests assert `internal_error` and unchanged profile bytes but never the promised stable message; add an exact assertion. Patch. |
| R7-V2 macOS inspection coverage | medium | Same CI gap as R7-B9, already deferred in this story; do not add another ledger entry. |
| R8-B1 attached invalid Boolean as positional | medium | Reproduced `operations --strict=bad` and `describe --lint=bad` returning `catalog_empty`; the scanner accepts a recognized option name without checking its attached Boolean value when parsing binds it as a positional. Patch the checked parse and test its public argument name. |
| R8-B2 profile path as output | medium | Carried R7-B1: an output/profile collision overwrites the profile. It is pre-existing and already deferred. |
| R8-B3 fresh profile directory output | low | Carried R7-B3: a result beneath a new profile directory is refused. Reject the rare special case as previously decided. |
| R8-B4 proc pseudo-file output | medium | Carried R7-B2: a proc pseudo-file can report success without retaining JSON. This pre-existing writer behavior remains deferred. |
| R8-B5 lost identifiers after runtime write failure | medium | Carried the 2026-10-10 deferred finding: the `/dev/full` test shows one accepted request and only a generic error. The contract change is already in deferred-work.md. |
| R8-B6 FIFO without reader | medium | Carried R3-B5: opening a named FIFO can wait after a mutation. The pre-existing behavior is already tracked in deferred-work.md. |
| R8-B7 seekable device outside /dev | maybe-false | Carried R7-E2: no reachable seekable device outside `/dev` was demonstrated; a privileged device fixture would settle the deferred claim. |
| R8-B8 statx syscall unavailable | low | `Inspect` has no fallback after a failed `statx`, but an old syscall filter or kernel is uncommon for this .NET 10 baseline; a fallback adds branches. Reject as previously decided. |
| R8-B9 macOS and ARM CI | medium | Carried R7-B9: native inspection has no normal CI run on those platforms, and the existing deferred-work entry owns the matrix. |
| R8-B10 preflight probe deletion | low | Carried R7-B5: `TryDelete` can leave a probe, but a new cleanup failure path is disproportionate to this negligible residue. Reject. |
| R8-B11 README file-integrity guarantee | low | The unconditional claim that a failed invocation leaves an existing result file unchanged conflicts with the documented interruption/restoration risk in the next paragraph. Qualify the sentence directly. |
| R8-B12 literal slash help aliases in README | low | `/h` and `/?` are help aliases before `--`, so a literal positional value needs the separator. Extend the existing `--` guidance with one direct example. |
| R8-E1 literal suggest value | medium | Reproduced `config set dev actor [suggest]` returning `invalid_arguments` before any profile lookup. Directive rejection applies to every token although only a directive position needs it; patch and test a literal setting value. |
| R8-E2 profile path as output | medium | Carried R7-B1 and R8-B2: the same pre-existing output/profile collision is already deferred. |
| R8-E3 seekable device outside /dev | maybe-false | Carried R7-E2 and R8-B7: the privileged fixture remains needed; retain the existing defer route. |
| R8-E4 non-Linux effective credentials | maybe-false | Carried R4-E5/R5-E6: `access(2)` may use real rather than effective IDs on macOS or FreeBSD, but a switched-credential target is needed to show a bad write outcome. Retain the prior defer route. |
| R8-V1 macOS and ARM CI | medium | Carried R7-B9 and R8-B9: the normal CI matrix omits these branches, and the existing deferred-work entry already records the gap. |
| R9-B1 profile output collision | medium | Carried R8-B2: output can overwrite the profile file; it is pre-existing and already deferred. |
| R9-B2 lost accepted-command identifiers | medium | Carried R8-B5: a runtime output failure returns only the generic error after an accepted send; the pre-existing contract gap is already deferred. |
| R9-B3 readerless FIFO | medium | Carried R8-B6: the writer can wait after a side effect; its pre-existing behavior is already deferred. |
| R9-B4 seekable device outside /dev | maybe-false | Carried R8-B7: a privileged seekable-device fixture is still needed to establish the claimed writer failure; retain the existing deferral. |
| R9-B5 proc pseudo-file result | medium | Carried R8-B4: a proc pseudo-file can report success without retaining JSON; the pre-existing writer behavior remains deferred. |
| R9-B6 executor binary signature | low | The CLR signature changed, but this pre-v1 Core interface has no supported external implementers or compiled callers. An overload would add public surface for a speculative compatibility need; reject. |
| R9-B7 callback cancellation | low | A callback that throws cancellation is mapped to `internal_error`, but the only production callback is synchronous and does not throw cancellation. The generic executor catch also predates this story; adding a cancellation branch for hypothetical callers is disproportionate; reject. |
| R9-B8 macOS and ARM native gate | medium | Carried R8-B9: shared CI omits those native branches and the existing deferred-work entry owns their platform run. |
| R9-B9 console parallelism | false | `tests/Hexalith.McpCli.Cli.Tests/AssemblyInfo.cs` disables parallelization for the entire xUnit v3 assembly, so the alleged cross-class capture race cannot occur in this suite. |
| R9-B10 profile preflight document assertions | medium | The config mutation test checks code/message/profile bytes but discards stderr and extra error members. A leak could pass; patch the test with an exact document and empty-stderr assertion. |
| R9-E1 profile output collision | medium | Carried R9-B1 and R8-B2: the same pre-existing profile collision remains deferred. |
| R9-E2 seekable device outside /dev | maybe-false | Carried R9-B4 and R8-B7: a reachable seekable device outside `/dev` is still needed; retain the existing deferral. |
| R9-E3 repeated help | false | The frozen intent defines bare help as the command path plus help aliases. Repeating a help alias adds no operand or other option, so help with exit 0 is allowed. |
| R9-V1 profile preflight document assertions | medium | Preverified gap: the profile mutation test discards stderr and does not assert the entire error document. Group with R9-B10 for a direct test patch. |
| R9-V2 FreeBSD native gate | maybe-false | The shared CI lacks a FreeBSD x64 run, but a wrong `st_mode` offset and rejected valid target were not demonstrated. Defer the unverified medium portability risk until a FreeBSD x64 existing-file mutation run is available. |
| R10-B1 profile output collision | medium | Carried R9-B1: an output/profile collision overwrites the profile file; this predates the story and is already deferred. |
| R10-B2 lost accepted-command identifiers | medium | Carried R9-B2: a result write can fail after accepted submission, leaving only a generic error; the pre-existing contract gap is deferred. |
| R10-B3 readerless FIFO | medium | Carried R9-B3: direct writing to a FIFO can wait after a side effect; the pre-existing behavior is deferred. |
| R10-B4 proc pseudo-file result | medium | Carried R9-B5: a pseudo-regular proc target may not retain JSON; the pre-existing writer behavior is deferred. |
| R10-B5 parse error write failure | low | Carried the earlier rejection: a failing stdout can escape the direct parse-error writer, but this requires a broken output stream and a new catch path; reject. |
| R10-B6 preflight opens target | low | Carried the earlier rejection: the read-write open takes the writer's sharing lock and changes no contents; a watcher notification is negligible, while removing it loses sharing-conflict detection. Reject. |
| R10-B7 probe cleanup failure | low | Carried R7-B5: failed cleanup can leave a probe file, but adding an action-failing cleanup path is disproportionate to that residue. Reject. |
| R10-B8 duplicate Boolean value | low | Carried the earlier rejection: value-based matching can blame the wrong argument for duplicate text, while the error code and status remain correct; position tracking adds complexity. Reject. |
| R10-B9 terminal controls | low | Carried R4-B10: uncommon control characters can alter display, but broad escaping exceeds the accepted table contract. Reject. |
| R10-B10 incomplete error assertions | medium | Some new parser and send tests still check only the error code, so message or extra-member regressions pass. Patch the affected contract tests with exact documents and both channels. |
| R10-B11 successful file stderr | medium | New file-output success tests discard stderr, allowing an unexpected note or diagnostic. Patch them to assert the expected channel. |
| R10-B12 native platform runs | medium | Carried R7-B9: the native macOS and FreeBSD branches have no ordinary CI run; platform verification is already deferred. |
| R10-E1 root-prefixed help/version | low | Carried the prior rejection: the internal root name before bare help/version causes exit 2, but normal tool and DLL invocations do not pass it and a fix adds root-stripping branches. Reject. |
| R10-E2 additional table controls | low | Carried R10-B9 and R4-B10: vertical tab, form feed and Unicode separators affect rare display cases; broad encoding is disproportionate. Reject. |
| R10-V1 Windows inaccessible target run | medium | Carried the existing Story 4.16 deferral: the test is skipped on Ubuntu CI, so the Windows access-denied branch needs a Windows run. |
| R10-V2 macOS and FreeBSD runs | medium | Carried R7-B9/R9-V2: Ubuntu CI cannot verify native mode inspection on macOS or FreeBSD; existing platform deferrals own those runs. |
| R10-V3 root mode guard | medium | Carried the prior review's deferred finding: the privileged mode-bit guard has no running test because the fixture skips root, while non-root fails earlier at effective access. |
| R11-B1 profile output collision | medium | Carried R10-B1: an output path that aliases profile storage can overwrite it; the pre-existing behavior is already deferred. |
| R11-B2 lost accepted-command identifiers | medium | Carried R10-B2: a result write failure after acceptance loses the generated identifiers; the pre-existing contract gap is deferred. |
| R11-B3 unwritable stdout | low | Carried R10-B5: a broken stdout can escape the safe error writer, but this rare terminal failure needs a new catch path; reject. |
| R11-B4 readerless FIFO | medium | Carried R10-B3: direct writing to a FIFO without a reader can wait after a side effect; the pre-existing behavior is deferred. |
| R11-B5 proc pseudo-file result | medium | Carried R10-B4: a pseudo-regular proc target may not retain JSON; the pre-existing writer behavior is deferred. |
| R11-B6 seekable device outside `/dev` | maybe-false | Carried R9-E2: no reachable seekable device at that path was demonstrated; the existing deferral records the privileged fixture needed to settle it. |
| R11-B7 native platform runs | medium | Carried R10-B12: ordinary CI does not execute macOS, FreeBSD, or Linux ARM native inspection; existing platform deferrals own those runs. |
| R11-B8 privileged mode guard | medium | Carried R10-V3: the root-only mode-bit refusal has no running privileged test; its existing deferral owns that coverage. |
| R11-B9 agent output summary | medium | Carried the existing `[Review][Defer]` decision: the managed agent-context block misstates table, file, and MCP channels; correct it in a bmad-project-context refresh. |
| R11-B10 agent version-one list | medium | Carried the existing `[Review][Defer]` decision: the managed agent-context block omits non-goals and mislabels the OAuth section; correct it in a bmad-project-context refresh. |
| R11-B11 agent regex scope | medium | Carried the existing `[Review][Defer]` decision: the managed `\\z` advice needs .NET scope so it is not applied to JSON Schema patterns; correct it in a bmad-project-context refresh. |
| R11-B12 missing CLI descriptions | medium | Carried DW-2: the CLI-wide missing-description check and remaining descriptions are already recorded as deferred work. |
| R11-B13 trailing-newline profile name | medium | Carried the existing `[Review][Defer]` decision: the pre-existing `$` regex accepts a trailing newline and is already tracked in the ledger and DW-1. |
| R11-E1 repeated help aliases | false | Carried R9-E3: the frozen intent allows the command path plus help aliases, so repeating a help alias is still bare help and exit 0 is expected. |
| R11-V1 Windows inaccessible target run | medium | Carried R10-V1: the Windows-only test is skipped by Ubuntu CI; the existing Story 4.16 deferral owns a Windows run. |
| R12-B1 interleaved help | medium | `--help modules` exits 0 although README says help follows the complete command path. Direct parser and regression-test patch. |
| R12-B2 dash-prefixed option value wording | low | `modules --token -x` reaches the catalog error, so the README's attachment instruction is stricter than the parser. Direct wording patch to describe attachment as the unambiguous form. |
| R12-B3 profile output collision | medium | Carried R11-B1: the pre-existing profile/output collision remains deferred in the ledger; no duplicate entry. |
| R12-B4 readerless FIFO | medium | Carried R11-B4: the pre-existing FIFO open can wait after an action; already deferred. |
| R12-B5 proc pseudo-file result | medium | Carried R11-B5: a pseudo-regular proc target may not retain JSON; already deferred. |
| R12-B6 lost accepted-command identifiers | medium | Carried R11-B2: a runtime result-write failure loses generated identifiers after acceptance; already deferred. |
| R12-B7 unlisted native ABI | low | Carried the prior rejection of unlisted ABIs: verified native layouts fail explicitly, while adding an unverified branch for an uncommon ABI adds risk. |
| R12-B8 privileged mode guard | medium | Carried R11-B8: the root-only mode-bit refusal has no running privileged test; already deferred. |
| R12-B9 native platform CI | medium | Carried R11-B7: macOS, FreeBSD, and Windows native branches lack ordinary CI runs; existing platform deferrals own them. |
| R12-B10 agent output summary | medium | Carried R11-B9: the managed agent-context block misstates table, file, and MCP channels; agent-context edit already deferred. |
| R12-B11 agent version-one list | medium | Carried R11-B10: the managed block omits non-goals and mislabels the OAuth section; agent-context edit already deferred. |
| R12-B12 agent regex scope | medium | Carried R11-B11: the managed `\\z` advice needs .NET scope; agent-context edit already deferred. |
| R12-B13 loopback malformed document | low | Carried the prior rejection of this loopback smoke-check gap: CLI entry tests already assert the complete safe document and channels; widening the separate packaged-host smoke check adds little protection. |
| R12-E1 interleaved or repeated help | medium | `--help modules` is the verified interleaving defect grouped with R12-B1; carried R9-E3 refutes the repeated-alias part because aliases alone remain bare help. |
| R12-E2 profile output collision | medium | Carried R11-B1 and R12-B3: the same pre-existing profile/output collision is deferred. |
| R12-E3 device outside /dev | maybe-false | Carried R11-B6: a privileged seekable-device fixture is needed to show a post-action write failure; already deferred. |
| R12-V1 Windows inaccessible target run | medium | Carried R11-V1: Ubuntu CI skips the Windows ACL test; Story 4.16 owns the Windows run. |

### Review Findings

Code review 2026-10-09 of `52cf2aa..fbc7684`, excluding `references/` gitlinks and `_bmad-output/` (Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor; no layer failed). Runtime claims were reproduced against Debug builds of HEAD and of baseline `52cf2aa`. This pass reviews the same implementation commit (`1d8ce67`) as loop 6, so the R6 items it re-found are marked "carried".

- [x] [Review][Patch] Help combined with supplied arguments relies on a hand-written copy of each verb's validation, which drifts from the real checks. Decision 2026-10-09: allow help only when bare (the command path plus help aliases before `--`); any other token mixed with help returns safe `invalid_arguments`, exit 2, on the ordinary channel (stderr for `mcp`). Remove `ValidateHelp`, update the Code Map, Task 1 and Design Notes help wording, and record it in the Spec Change Log. This resolves the carried R6-B2–B5/R6-E1 items, the `send`/`query` payload `null == 0` guard, and the `mcp` and `profile add` precedence drift. [src/Hexalith.McpCli/Cli/CliRunner.cs:234]
- [x] [Review][Patch] A predictable `--output` failure caught by preflight looks the same as a failure that may follow submission. Decision 2026-10-09: keep code `internal_error` but give preflight failures one dedicated, stable message, "The result destination cannot be written; no request was sent.", with no new members, for every verb that preflights. Let the Core `beforeSubmit` seam return that error instead of throwing into the executor's catch-all, and document the message in the README. [src/Hexalith.McpCli.Core/Execution/OperationExecutor.cs:232]
- [x] [Review][Patch] Raw libc `stat` P/Invoke breaks every `--output` on glibc < 2.33 and misreads `st_mode` on several supported ABIs, with no fallback. `stat` is exported only as `stat@@GLIBC_2.33` (checked with `nm -D`), so RHEL 8, Ubuntu 20.04 and Debian 11 throw `EntryPointNotFoundException`; `Preflight` runs `Inspect` for every target, so every `--output` returns `internal_error`. The offsets are wrong for macOS x64 (legacy `stat` symbol, `st_mode` at 8), linux-arm32 (16), riscv64 and loongarch64 (16), and big-endian 4-byte `mode_t`. Use Linux `statx` (fixed layout on every architecture, glibc ≥ 2.28), select `stat$INODE64` on macOS x64, and fail with an explicit error, never a misread, on any unverified ABI. [src/Hexalith.McpCli/Cli/OutputFileType.cs:40]
- [x] [Review][Patch] `/h`, System.CommandLine 2.0.12's fifth help alias, bypasses all help validation and attached-value checks. `mcp --transport http /h`, `operations "" /h`, `modules --url ftp://bad.example/ /h` and `/h=secret` exit 0 with usage on stdout. Take help aliases from the root `HelpOption` so the scanner and the help detector cannot drift from the parser. [src/Hexalith.McpCli/Cli/CliRunner.cs:98]
- [x] [Review][Patch] The option scanner rejects the parser's valid `--option:value` form, a regression from baseline. `--tenant:foo config current` and `config current --read-only:true` exit 0 at `52cf2aa` but now return `invalid_arguments` "unknown or malformed option". `--page-size:abc` and `--strict:secret` also lose their argument names. Split on the first `=` or `:` in `FindInvalidOption`, the `--transport` value check, the attached help/version check and the `ParseFailure` fallback. [src/Hexalith.McpCli/Cli/CliRunner.cs:181]
- [x] [Review][Patch] Carried R6-B1, still open: a malformed help alias in an option-value position is skipped as that option's value. `modules --token /?=secret` and `operations sample --kind -?=secret` exit 0 with help. Check help/version aliases, bare or with an attached value, before consuming the next token as a value. [src/Hexalith.McpCli/Cli/CliRunner.cs:203]
- [x] [Review][Patch] Carried R6-B6/R6-E2, still open: the malformed-Boolean argument name comes from the first attached Boolean token, whatever its value. `modules --strict=true --read-only=bad` reports `strict`, and `modules --read-only maybe` reports `arguments`. Pick the flag whose value fails Boolean parsing (attached or separated), and stop scanning at `--`. [src/Hexalith.McpCli/Cli/CliRunner.cs:219]
- [x] [Review][Patch] Carried R6-V1, plus six more harnesses: callers still bypass the checked entry point through `CliRunner.Parse(...).InvokeAsync()`:
  - `tests/Hexalith.McpCli.ConformanceHost/Program.cs:38-41`
  - `DiscoveryCommandTests.cs:692`, which also carries the lint/strict/diagnostic coverage
  - `ConfigCommandTests.cs:683`
  - `ConfigCommandTests.cs:1940`
  - `QueryCommandTests.cs:131`
  - `CliMcpDiscoveryParityTests.cs:86`
  - `CliMcpQueryParityTests.cs:91`
  - `CliMcpCommandParityTests.cs:111`

  These test or vector-check a parser path production no longer uses. Switch each to `CliRunner.InvokeAsync`. [tests/Hexalith.McpCli.ConformanceHost/Program.cs:38]
- [x] [Review][Patch] No CLI-level test remains for an accepted `send` whose `--output` write fails at runtime. `AcceptedCommandOutputFailureReportsErrorAfterOneRequestAsync` became a preflight test, but the README still documents exit 2 with no resubmission. Add a Linux `/dev/full` case through `InvokeGatewayAsync` that asserts exit 2, `internal_error` "The CLI action failed." and exactly one Gateway request. [tests/Hexalith.McpCli.Cli.Tests/ExecutionFailureCommandTests.cs:134]
- [x] [Review][Patch] Two permission fixtures assume a non-root user. Under root, `faccessat(AT_EACCESS)` allows the `0002` FIFO, so the profile is added and the reader-less FIFO open hangs the test. Root can also create the probe in the `r-x` parent, so the new-file case exits 0. Skip both when `Environment.IsPrivilegedProcess`. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:503]
- [x] [Review][Patch] Preflight acceptance of character devices and proc-fd pipes has no CLI test; the existing device and pipe tests call `CliOutput.WriteAsync` directly and skip `Preflight`. Add Linux `config current --output /dev/null` and an anonymous-pipe `/proc/self/fd/N` case through `CliRunner.InvokeAsync`, each asserting exit 0 and empty stdout. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:470]
- [x] [Review][Patch] Error precedence over bad output is untested for `config use missing` and for a malformed profile file during `profile add` / `use --clear`. Removing `ValidateUse` or `ValidateAdd`'s `Read()` would change `configuration_invalid` to `internal_error` without failing a test. Add these to the precedence loop. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:213]
- [x] [Review][Patch] The help path's profile, `profile add` and `mcp` format/output rejections have no tests. `config profile remove missing --help`, `config use missing -h`, `config set dev badfield x --help`, `config profile add dev --help` and `mcp --format table --help` are each unpinned. Under the bare-help decision, assert `invalid_arguments`, exit 2, no usage and the right channel. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:69]
- [x] [Review][Patch] The executor's pre-submit hook is only tested against invalid JSON and a valid call. Add a valid-JSON call that fails a later envelope check (an invalid correlation ULID or a mismatched aggregate identifier) with a throwing hook, and assert `validation_failed` and zero hook calls. [tests/Hexalith.McpCli.Core.Tests/OperationExecutorTests.cs:26]
- [x] [Review][Patch] Preflight runs on side-effect-free verbs. `modules`, `operations`, `describe`, `config current` and `config profile list` preflight although there is no Gateway call or profile mutation to protect, and the writer already leaves the target intact on failure. Each run creates and deletes a probe file in the destination or temp directory, and any `Inspect` portability failure also breaks discovery output. Remove those five calls. [src/Hexalith.McpCli/Cli/CliRunner.cs:394]
- [x] [Review][Patch] Probe cleanup is never asserted after a successful write. Removing `TryDelete` would leave `.mcpcli-probe-*` files without failing a test. After the existing-file and new-file success cases, assert that no probe remains in the target directory or in `Path.GetTempPath()`. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:265]
- [x] [Review][Patch] Table escaping of `\r` and backslash is untested; only tab and newline are covered. Add both to the module and operation row cases. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:427]
- [x] [Review][Patch] The README says "Failure output, including parse failures, is one JSON object on stdout", but `mcp` parse and transport failures (for example `mcp --transport -x`) go to stderr with empty stdout. State that `mcp` failures before request serving, including parse failures, use stderr. [README.md:93]
- [x] [Review][Patch] The Unix socket fixture path is longer than macOS's 104-byte `sun_path` limit: `$TMPDIR/mcpcli-output-contract-<32 hex>/occupied-socket` makes the bind throw before any assertion. Bind under a short directory. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:479]
- [x] [Review][Patch] The child-process tests read stdout to the end before stderr, which can deadlock if the child fills the stderr pipe. Read both streams concurrently in the staging and current-executable tests. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:411]
- [x] [Review][Defer] CI never runs the new macOS, arm64 or arm32 native file-type branches [.github/workflows/ci.yml:18] — deferred: the shared `domain-ci.yml` runs only on `ubuntu-latest` x64, and its platform matrix lives in Hexalith.Builds. The Windows part is already tracked (`deferred-work.md:184`, Story 4.16), so no new entry was added for it; the macOS/arm part got a new ledger entry.

Rejected:

- `low` `--extension` argument naming differs (`extension` from the parser, `extensions` from the duplicate-key check). The fix adds a special-case branch, and scripts rarely key on this distinction.
- `low` A probe file can stay behind if deletion fails or the process dies between create and delete. The window is negligible, and the Windows create-without-delete ACL variant is already the deferred R6-B9.
- `low` Vertical tab, form feed, U+0085/U+2028/U+2029 and terminal escapes are not escaped in table cells. This was already rejected as R2-E5, R3-E2, R4-B10 and R4-E6.
- `low` The five Boolean flag names are hard-coded in both the scanner and `ParseFailure`. This matters only when a new `Option<bool>` is added, and the fix is a refactor.
- `false` Duplicated write-error ternaries, `CommandDepth` versus `CommandPath`, and the `ValidateUse` branches. No caller or rule was named that would diverge.
- `low` `IOperationExecutor.ExecuteAsync` takes `beforeSubmit` after the `CancellationToken`. The spec allows changing the interface for this hook, and there are no external implementers before v1.
- `low` (unverified) A Windows `\\.\pipe\` output might be opened by preflight and use up a single-instance pipe. It would need a Windows run against a single-instance pipe server, and it is an exotic target even if true.
- `low` `--output` under `~/.eventstore/` on a fresh home now fails preflight, where baseline let the mutation create the directory. Confirmed, but rare, and the fix needs a special case.
- `low` The table-escaping test is in `CliOutputContractTests` rather than `DiscoveryCommandTests` and builds its documents by hand. It still covers the same `FormatTable` path that the verbs call.

### Review Findings

Code review 2026-10-10 of `52cf2aa..872745e`, excluding `references/` gitlinks and `_bmad-output/` (Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor; no layer failed). This pass covers the loop-7 patch commit `872745e`. Runtime claims were reproduced against a Debug build of HEAD with an isolated `HOME`.

- [x] [Review][Patch] No test pins that later Core validation stages win over a bad `--output`. Existing hook tests cover only malformed JSON, an invalid correlation ULID, an unknown operation and payload `{`. Merging the two `beforeSubmit` blocks above line 197, or moving the query hook above paging validation, would turn `--page-size 0`, an invalid query `--aggregate-id` or a mismatched send `--aggregate-id` into `internal_error` without failing a test (R5-B7 regression). Add those three cases with bad output, asserting `validation_failed` and zero hook or Gateway calls. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:404]
- [x] [Review][Patch] The query preflight message is not asserted. `QueryPreflightRunsAfterNoResultChecksAsync` checks only `internal_error` and zero calls. If the query hook threw instead of returning, the executor would answer "Operation execution failed." and the test would still pass; the Core test also checks only a throwing hook. Assert `The result destination cannot be written; no request was sent.` on the query failure. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:426]
- [x] [Review][Patch] Carried R6-V1 item still open: `ConfigCommandTests.cs:683` still runs `.Parse(["mcp", "--read-only"]).InvokeAsync(...)`, although loop 7 checked off switching it. It is the last raw `ParseResult.InvokeAsync` in the tests. Switch it to `CliRunner.InvokeAsync`. [tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:683]
- [x] [Review][Patch] The separated-Boolean fallback added in loop 7 blames a flag that is followed by a valid positional. Reproduced: `operations --read-only sample extra` reports `argument: readOnly` and `describe --strict sample.create-item extra` reports `strict`, while `operations sample extra` reports `arguments`. Blame the flag only when its following token is in `parsed.UnmatchedTokens`. [src/Hexalith.McpCli/Cli/CliRunner.cs:251]
- [x] [Review][Patch] The `[suggest]` directive bypasses the checked parse and exits 0 without a result. Reproduced: `[suggest] unknown-verb-secret` and `[suggest] mcp --transport http` exit 0 with empty stdout, and `[suggest:3] con` prints `config`; `[bogus] modules` already returns `invalid_arguments`. Nothing registers shell completion, so remove the root's default `SuggestDirective` and pin `[suggest]` as `invalid_arguments`, exit 2. [src/Hexalith.McpCli/Cli/CliRunner.cs:281]
- [x] [Review][Patch] The README does not document the new parser rules. Help must be bare (`hexalith send --help`), `--version` must be the only argument, and an operand beginning with `-` must follow `--` (`config set dev actor -- -bob`). Reproduced: `config set dev actor -bob` now returns `invalid_arguments`. [README.md:93]
- [x] [Review][Patch] The README lists "a pipe without a reader" as a runtime failure, but a named FIFO without a reader blocks in `open(2)` until one connects (tracked at `deferred-work.md:344`). Say that it waits. [README.md:97]
- [x] [Review][Patch] The README omits the table escaping added by this story. `NAME`, `KIND` and `DESCRIPTION` cells write `\` as `\\`, tab as `\t`, CR as `\r` and LF as `\n`, while configuration `VALUE` cells hold serialized JSON. [README.md:91]
- [x] [Review][Patch] The README's 0/1/2 contract omits System.CommandLine's termination exits. With the default 2-second `ProcessTerminationTimeout`, an action that does not stop after Ctrl+C or SIGTERM returns 130 or 143. Add one clause. [README.md:93]
- [x] [Review][Defer] An accepted `send` whose runtime `--output` write fails loses its `messageId` and generated `correlationId`, because `RunAsync`'s catch-all writes only "The CLI action failed." [src/Hexalith.McpCli/Cli/CliRunner.cs:712] — deferred: pre-existing (baseline `AcceptedCommandOutputFailureReportsErrorAfterOneRequestAsync` asserted the same document). Reporting identifiers needs a new error member or channel; new ledger entry.
- [x] [Review][Defer] `--output` naming the profile file overwrites it with the result. Reproduced: `config use dev --output ~/.eventstore/mcpcli.json` exits 0, leaves `{"activeProfile":"dev"}`, and the next `config current` returns `configuration_invalid`. [src/Hexalith.McpCli/Cli/CliRunner.cs:624] — deferred: pre-existing writer behavior (carried B1/R2-B4/R3-B7/R4-B7/R5-B9/R6-B7/R7-B1). Earlier loops said "defer once after loopback", but the ledger never received an entry, so one was added now.
- [x] [Review][Defer] A named FIFO without a reader passes preflight, then the result write blocks after the Gateway call or profile mutation [src/Hexalith.McpCli/Cli/CliOutput.cs:145] — deferred: pre-existing, already tracked (`deferred-work.md:344`); no new ledger entry. A preflight refusal for an absent reader contradicts the Design Notes.
- [x] [Review][Defer] (unverified, medium if true) A character device outside `/dev` passes device preflight, but a seekable handle is then staged as a regular file [src/Hexalith.McpCli/Cli/CliOutput.cs:54] — deferred: already tracked (`deferred-work.md:372`, carried R2-E4/R7-E2); no new ledger entry.
- [x] [Review][Defer] (unverified, medium if true) `WindowsInaccessibleExistingOutputPreventsProfileMutationAsync` denies only `ReadAttributes`, but .NET's Windows attribute lookup falls back to `FindFirstFile` on access denied, so the setup assertion `Should.Throw<UnauthorizedAccessException>(File.GetAttributes)` may fail on Windows. The production `Inspect` path still fails closed later. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:793] — deferred: needs a Windows run of the CLI suite, which Story 4.16 owns (`deferred-work.md:184`); no new ledger entry.

Rejected:

- `false` Bad `--output` messages differ by verb (`config current` versus `config use`). The README scopes the stable preflight message to verbs that preflight before a Gateway request or profile mutation; loop 7 deliberately removed preflight from side-effect-free verbs.
- `false` The preflight message says "no request was sent" for config mutations and has no `argument: output`. The 2026-10-09 decision fixed this exact message for every preflighting verb with no new members; changing it means editing the spec.
- `false` The `beforeSubmit` call is duplicated in the send and query branches. The copies are identical and adjacent, and no caller or rule was named that would diverge.
- `false` Unverified-ABI inspection throws `PlatformNotSupportedException`. The Design Notes require other native layouts to "be verified or fail explicitly".
- `low` `statx` failing with EPERM or ENOSYS under an old seccomp profile blocks `--output`. Every .NET 10 Linux baseline has `statx`, and a managed fallback adds branches.
- `false` A block device is accepted as a device target. The user names the device explicitly, the baseline writer wrote to it the same way, and neither the spec nor the README promises refusal.
- `false` A probe file in the destination or temp directory is undocumented. The README already says staging files are created beside new destinations and in the temp directory, so watchers are already warned.
- `false` The loopback guard can time out with a traceback. `subprocess.TimeoutExpired` is caught by `main`'s top-level handler.
- `false` The loopback guard does not assert no echo. The host now reflects into `CliRunner.InvokeAsync`, whose no-echo contract is asserted at `CliOutputContractTests.cs:58,210,858`.
- `low` The loopback guard raises `AttributeError` on non-object JSON stdout. The run still fails, and the fix adds a type guard.
- `low` The FIFO preflight success test has no timeout. A regression would hang CI instead of failing it; a sync xUnit v3 test needs restructuring to bound the blocking `open`.
- `low` The post-accept runtime write failure is now tested only on Linux (`/dev/full`). The failure path is platform-neutral C# and CI is Linux-only; a portable fixture needs new setup.
- `low` The `--extension` argument is named `extension` by the parser and `extensions` by the duplicate-key check. Carried from the loop-7 rejection.
- `low` Boolean flag names are hard-coded twice. Carried from the loop-7 rejection.
- `low` `beforeSubmit` comes after the `CancellationToken`. Carried from the loop-7 rejection.
- `low` (unverified) A Windows `\\.\pipe\` target might be consumed by preflight. Carried from the loop-7 rejection.
- `low` Vertical tab, form feed, U+0085/U+2028/U+2029 and terminal escapes are unescaped in table cells. Carried (R2-E5, R3-E2, R4-B10, R4-E6).
- `low` A failed probe deletion leaves a stray file. Carried from R7-B5 and the loop-7 rejection.
- `false` A dash-leading positional value is rejected without `--` (`config set dev actor -bob`). The Design Notes require literal dash values only after `--`; the documentation gap is the README patch above.

### Review Findings

Code review 2026-10-10 of `52cf2aa..5bc23e5`, excluding `references/` gitlinks and `_bmad-output/` (Blind Hunter, Edge Case Hunter, Verification Gap, Acceptance Auditor; no layer failed; Verification Gap reported no gaps). This pass covers the patch commit `5bc23e5` for the previous review. Runtime claims were reproduced against a Debug build of HEAD with an isolated `HOME`.

- [x] [Review][Patch] Removing the root `SuggestDirective` makes System.CommandLine silently drop every unknown leading directive-shaped token, so a malformed invocation runs its verb (AC2 regression from `5bc23e5`). Reproduced: `[x] config set dev actor bracket` exits 0 and sets the actor, `[bogus] config profile remove dev` exits 0 and deletes the profile, `[x:secret] config current` and `[bogus] [suggest] config current` exit 0, and `Hexalith.McpCli [bogus] config current` (root name first) also exits 0. With the directive registered, the baseline reported `[bogus]` as unrecognized, which was the premise of the previous review's patch. Generalize the index-0 `[suggest]` check in `FindInvalidOption`: in the leading run of tokens, skip root-command name tokens and reject any token the tokenizer treats as a directive (length > 2, starts with `[`, second character neither `]` nor `:`, ends with `]`). Keep later literal values such as `config set dev actor [x]` and `[suggest]` (R8-E1) valid. Add `[bogus] modules`, `[x] config set …` with unchanged-profile assertions, `[bogus] [suggest] config current`, and a root-name-prefixed case to `ParserFailuresUseSafeDocumentsAsync`. [src/Hexalith.McpCli/Cli/CliRunner.cs:170]
- [x] [Review][Patch] The README does not say how to pass an option value that looks like an option or a help alias. Reproduced: `config current --token --abc` and `config current --token -h` return `invalid_arguments`, while `--token=--abc` and `--token=-h` succeed. The README's `--` advice covers only positional values, and `--` cannot help with option values. Positional values with an attached slash-alias form such as `/h:x` also need `--`, and the README's "matching a slash help alias" wording misses that. Add one sentence telling users to attach such option values with `=` or `:`, and widen the positional rule to cover attached help-alias forms. [README.md:93]
- [x] [Review][Defer] (unverified, medium if true) Preflight classifies targets with `OutputFileType.Inspect`, while the writer still decides between a direct and a staged write using `CanSeek` and `IsSpecialDevicePath`. A seekable character device outside `/dev` would pass device preflight and then be staged as a regular file after the side effect. [src/Hexalith.McpCli/Cli/CliOutput.cs:147] — deferred: already tracked (`deferred-work.md:372`, carried R2-E4/R7-E2/R8-B7 and the previous review); no new ledger entry. Settling it needs a privileged fixture with a mounted seekable device outside `/dev`.

Rejected:

- `false` The preflight message says "no request was sent" for config mutations. Carried from the previous review: the 2026-10-09 decision fixed this message for every verb that preflights, so changing it means editing the spec.
- `false` The same bad `--output` gives different messages for `config current` and `config profile add`. Carried: loop 7 deliberately removed preflight from side-effect-free verbs, and the README scopes the stable message to verbs that preflight before a Gateway request or profile mutation.
- `false` The README's "Unexpected failures return a fixed `internal_error` message" contradicts preflight's use of `internal_error`. The README's output paragraph separately documents the preflight `internal_error` and its stable message, and the 2026-10-09 decision settled the code.
- `low` Block devices are accepted as device targets, and the README lists only character devices, pipes and FIFOs. Carried: the user must name the device explicitly, and the baseline writer wrote to it the same way.
- `low` The five Boolean flag names are hard-coded three times. Carried from the loop-7 and previous-review rejections.
- `false` Config verbs and `send`/`query` reach the same preflight document through different paths (exception catch and `PreflightError`). Both produce the identical `OperationError`; no divergent caller or broken rule was named.
- `false` The duplicated `beforeSubmit` block in `OperationExecutor`. Carried from the previous review.
- `low` `beforeSubmit` comes after the `CancellationToken` and adds a CLI-only concern to Core's interface. Carried; the Code Map authorizes this Core seam.
- `false` The Core hook test only uses a throwing preflight. `BadCommandOutputPathPreventsRequestAsync` and `QueryPreflightRunsAfterNoResultChecksAsync` assert the exact preflight message and zero Gateway calls through the real executor, so dropping a returned error or skipping the query hook fails them.
- `false` The `ProfileStore.Validate*` methods have no Core tests proving the file is untouched, and `ValidateUse` is convoluted. These methods call only `ValidateName`, `ValidateProfile` and `Read()`; `Read()` has no write path and returns an empty snapshot for a missing file. No harm was named for the branch style.
- `low` On Unix, preflight opens an existing result file read-write, which fires a close-after-write notification, and the Design Notes say checks "must not open or alter" the target's contents. The open mirrors the writer's destination open (`CliOutput.cs:190`, `ReadWrite`/`FileShare.Read`), which on Unix also takes .NET's advisory `flock`. Limiting it to Windows would drop Unix sharing-conflict detection, a required preflight category. The only cost is a no-change notification, and rewording the spec is a spec edit.
- `low` Preflight's catch-all reports a missing `statx`, an unlisted ABI or `DllNotFoundException` as an unwritable destination. Carried (R8-B8 and the previous review): every supported .NET 10 Linux baseline has `statx`, and an unverified ABI fails explicitly by design.
- `low` The FIFO preflight test and the child-process tests can hang rather than fail. Carried from the previous review's FIFO-timeout rejection.
- `false`/`low` The `run_loopback.py` guard does not assert no echo, raises `AttributeError` on non-object JSON, and does not convert `TimeoutExpired`. Carried from the previous review.
- `false` Multi-hyphen argument names (`allowTenantOverride`, `clear`) are untested. The `readOnly` and `pageSize` cases exercise the same per-part capitalization loop in `PublicArgumentName`; a longer name only adds iterations.
- `low` A `.mcpcli-probe-*` file stays behind if deletion fails or the process dies. Carried (R7-B5, R8-B10).
- `low` `--output` under a fresh `~/.eventstore/` fails preflight. Carried from the 2026-10-09 rejection.
- `low` Vertical tab, form feed, Unicode line separators and terminal escapes are unescaped in table cells. Carried (R2-E5 and later).
- `low` A parse-failure error write that throws a non-EPIPE `IOException` (for example, stdout on a full disk) escapes `Program.Main` and crashes instead of exiting 2. Verified that `WriteDirectErrorAsync` and `Program.Main` have no catch. It needs a failing stdout, and the fix adds a guard.
- `low` `ParseFailure` matches the flag's following token against `UnmatchedTokens` by value, so `operations --read-only foo foo` blames `readOnly` instead of `arguments`. It needs duplicated positional text, only the `argument` hint is wrong (code and exit stay `invalid_arguments`/2), and the fix needs position tracking.
- `low` `--extension` is named `extension` by the parser and `extensions` by the duplicate-key check. Carried.
- `low` The post-accept runtime write failure is tested only on Linux (`/dev/full`). Carried from the previous review.
- `false` Parse-failure argument names (`readOnly`, `arguments`) are not §E names. `readOnly` matches `config current`'s `readOnly` member and `sources.readOnly`, and the Design Notes prescribe the `arguments` fallback. Reconciling these with addendum §G means editing the spec.

### Review Findings

Code review 2026-10-10 of `52cf2aa..faf55bf`. Excluded: `references/` gitlinks, `_bmad-output/`, and the `AGENTS.md`/`CLAUDE.md`/copilot-instructions context refresh. Layers: Blind Hunter, Edge Case Hunter, Verification Gap and Acceptance Auditor; none failed. This pass covers patch commits `c1bb86f` and `53077b4`. Runtime claims were reproduced against a Debug build of HEAD with an isolated `HOME`.

- [x] [Review][Patch] The root-name directive case never reaches the guard it was added for. In-process, System.CommandLine names the root after the test host, `Hexalith.McpCli.Cli.Tests`. So `["Hexalith.McpCli", "[bogus]", "config", "current"]` fails as an unmatched command through `ParseFailure`, with the same code and argument the test asserts. If the root-name skip (`CliRunner.cs:162-165`) were deleted, the suite would stay green. Production `Hexalith.McpCli [bogus] config profile remove dev` would then drop `[bogus]` and delete the profile. Reproduced: the built CLI returns the scanner's "The command contains an unknown or malformed option." for that prefix. Fix: build the case from `RootCommand.ExecutableName`, add a mutating `<root> [bogus] config profile remove dev` case with the unchanged-profile assertion, and assert the scanner message. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:59]
- [x] [Review][Patch] New error-path tests assert only `error.code` and discard stderr, although the repository rule requires the full error document and both channels. Affected lines:
  - `:318`, `:351`, `:364`: discovery and `configuration_invalid` precedence
  - `:467`, `:472`, `:477`: query precedence
  - `:522`: later Core validation
  - `:689`, `:786`, `:825`: special targets, FIFO, denied parent

  The child-process staging test (`:611`) captures stderr but never asserts it or the preflight message. A regression that leaked to stderr, or answered `:689`/`:786`/`:825` through the generic "The CLI action failed." catch, would still pass. Fix: assert the exact documents and an empty stderr. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:351]
- [x] [Review][Patch] The README's attached-value escape for option values has no test. Examples are `--token=--abc` and `--token=-h`; the built CLI accepts both. Today the attached-dash refusal (`CliRunner.cs:219`) is limited to `--transport`. Widening it to every option would refuse the documented form with every test green. Fix: extend `ColonAttachedOptionsRemainValidAsync` with a dash-prefixed token and a help-alias-shaped value, each attached with `=` and with `:`. Assert exit 0, empty stderr and the resolved values, with the token masked. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:109]
- [x] [Review][Patch] Bare and parent invocations give no path to help. Reproduced: `hexalith`, `hexalith config` and `hexalith config profile` return `invalid_arguments` "The command arguments are missing or invalid." with exit 2. The baseline printed usage, and an unknown verb gets the same message. Fix: append a fixed hint such as "Run with --help for usage." to both parse-failure messages (`CliRunner.cs:83` and `:290`). The hint echoes nothing the user supplied. Update the pinned message assertion and the README. [src/Hexalith.McpCli/Cli/CliRunner.cs:290]
- [x] [Review][Patch] The help-alias set re-derives slash forms that `HelpOption` already declares. System.CommandLine 2.0.12's `HelpOption` declares `--help`, `-h`, `/h`, `-?` and `/?`, yet `CliRunner.cs:77-79` adds `/h` and `/?` again. The Design Notes require the set to come from `HelpOption` alone. If a parser version dropped the slash aliases, the scanner would refuse a literal `/h` value that the parser accepts. Fix: delete the `.Concat(...)` derivation. [src/Hexalith.McpCli/Cli/CliRunner.cs:77]
- [x] [Review][Patch] The conformance host keeps an orphaned `using System.CommandLine;` and a direct `System.CommandLine` `PackageReference`. Both existed only for the removed `ParseResult` cast, and nothing else in the host uses them. Fix: remove both. The package still flows through the `Hexalith.McpCli` project reference. Rerun the conformance loopback afterwards. [tests/Hexalith.McpCli.ConformanceHost/Program.cs:1]
- [x] [Review][Patch] The README output-contract paragraph is now one block of about 2,300 characters. It mixes channels, parse rules, the `--` and attached-value escapes, exits 0/1/2/130/143, file-integrity guarantees, the error-code list and MCP. It also repeats the previous paragraph's `describe` format-note statement. Fix: split it into a short exit-code and channel list and a parse-rules list without changing any claim. [README.md:93]
- [x] [Review][Defer] Only root can reach the existing-file mode-bit preflight guard, and no running test exercises it [src/Hexalith.McpCli/Cli/CliOutput.cs:67] — deferred. As a non-root user, which is how CI runs, `RequireAccess` rejects a 0400 file before this guard. As root, `DeniedRegularAndNewFileParentPreventMutationAsync` is skipped entirely (`CliOutputContractTests.cs:811`), although only its new-file-parent half needs the skip. Covering it needs a privileged CI run. Splitting the existing-file case out of the root skip would cover root developer runs. New ledger entry.
- [x] [Review][Defer] `--output` naming the profile file overwrites the profile store [src/Hexalith.McpCli/Cli/CliRunner.cs:624] — deferred: pre-existing, already tracked (`deferred-work.md:386`).
- [x] [Review][Defer] Profile names accept a trailing newline because the validation regex ends in `$` [src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:364] — deferred: pre-existing, already tracked (`deferred-work.md:217`, plus the DW-1 regex gate).
- [x] [Review][Defer] (unverified, medium if true) Preflight classifies the target with `OutputFileType.Inspect`, while the writer picks a direct or staged write from `CanSeek` and `IsSpecialDevicePath` [src/Hexalith.McpCli/Cli/CliOutput.cs:147] — deferred: already tracked (`deferred-work.md:377`). A privileged fixture with a seekable device outside `/dev` would settle it.

Rejected:

- `low` A block device is accepted as a device target. Carried: the user must name the device explicitly, and the baseline writer wrote to it the same way.
- `low` A `statx` call that is missing or blocked (ENOSYS, EPERM) refuses every `--output`. Carried (R8-B8): every .NET 10 Linux baseline has `statx`.
- `low` The parser names the `--extension` argument `extension`, and the duplicate-key check names it `extensions`. Carried.
- `low` A root-name-prefixed bare help or version request (`Hexalith.McpCli --help`, `Hexalith.McpCli --version`) is refused with `invalid_arguments`. Reproduced, but nobody types the internal root name: dotnet tool and `dotnet <dll>` invocations never pass it. The fix adds root-stripping branches to the help and version checks. Raised by both the Edge Case Hunter and the Acceptance Auditor.
- `low` A probe file stays behind if deletion fails or the process dies. Carried (R7-B5, R8-B10).
- `low` Vertical tab, form feed, Unicode line separators and terminal escapes are not escaped in table cells. Carried (R2-E5 and later).
- `low` The loopback guard raises `AttributeError` on stdout that is JSON but not an object. Carried.
- `low` The probe-cleanup test compares a snapshot of the shared temp directory. It could flake only if another mcpcli process ran at the same time, and the Cli.Tests assembly disables parallelization. The fix needs a child process with a private `TMPDIR`.
- `low` The FIFO preflight test can hang rather than fail. Carried.
- `false` `Directives.OfType<SuggestDirective>().Single()` and `OfType<HelpOption>().Single()` could crash after a System.CommandLine bump. The version is pinned through Builds, and such a bump would fail every CLI test loudly before release.
- `low` The dependency-policy bump is outside this story's scope, landed after its gitlink move (`dcd4dc1`), and rewrote the file from CRLF to LF. The spec's Implementation Notes acknowledge the bump, the earlier commit is history, and the line-ending churn is cosmetic and has no repository rule.
- `false` The parser hardening is too large and repeats its scan of the arguments. No divergence between the three passes was named. `PublicArgumentName` receives option names that its callers have already split on `=` or `:`.
- `false` The `beforeSubmit` contract and the `ProfileStore.Validate*` methods are under-documented. The only hook caller returns its error, as required, and the existing `Add`/`Remove`/`Use`/`Set` methods likewise carry no `<exception>` tags.
- `low` `OutputFileType` uses unnamed native constants and `DllImport` rather than `LibraryImport`. The offsets and flags match the `statx`, macOS `stat64` and FreeBSD `stat` layouts, and the `LibraryImport` analyzer is informational.
- `low` Two `[Fact]`s loop over many cases, so the first failing case hides the rest. Converting them to theories is a restructure.
- `low` The conformance host's reflection lookup uses `!`, so a signature change surfaces as a `NullReferenceException`. It still fails loudly at that line, and the fix adds a guard for a rare rename.
- `low` A symlinked profile lock makes a bad `--output` report the preflight `internal_error` instead of `configuration_invalid`. Both paths exit 2 without mutation, the setup is hostile and rare, and the fix adds a lock check to every validator.

### Review Findings

Code review 2026-10-10 of the refreshed baseline diff used Blind Hunter, Edge Case Hunter, and Verification Gap. R10-B10 and R10-B11 were patched in `CliOutputContractTests`: parser, help, transport, version, send, and file-output cases now check complete documents and the expected stdout and stderr channels. The remaining findings repeat previously deferred platform or writer behavior, or previously rejected low-impact cases; the R10 rows above preserve each verdict. The seven open patches from the preceding review are also verified and checked off.

### Review Findings

Code review 2026-10-10 of `52cf2aa..b1fd464`, excluding this spec file. Layers: Blind Hunter, Edge Case Hunter, Verification Gap and Acceptance Auditor; none failed, and Verification Gap reported no gaps. Runtime claims were reproduced against a Debug build of HEAD with an isolated `HOME`. The Acceptance Auditor found all three acceptance criteria met.

- [x] [Review][Patch] The preflight sharing-conflict open has no test that fails when it is removed. Every existing-file failure test is refused earlier, by `RequireAccess`, the read-only attribute or `Inspect`, and every success test passes through the open. Reproduced: with `flock -x` held on the target, `config set dev actor locked --output locked.json` returns the preflight document with exit 2, and the profile and target are unchanged. Add a test that holds the target with `FileShare.None` and asserts the full document, empty stderr, unchanged profile bytes and an unchanged target. [src/Hexalith.McpCli/Cli/CliOutput.cs:74]
- [x] [Review][Patch] `InvokeGatewayAsync` discards stderr, so the new send output tests never assert it, against the repository rule; R10-B11 patched only `CliOutputContractTests`. Affected: `BadCommandOutputPathPreventsRequestAsync`, `AcceptedCommandDeviceWriteFailureReportsAfterOneRequestAsync` and `AcceptedCommandWritesExistingResultFileAsync`. The first also checks only that the occupied directory still exists, not that it stayed empty. Return stderr from the helper and assert it. [tests/Hexalith.McpCli.Cli.Tests/ExecutionFailureCommandTests.cs:1031]
- [x] [Review][Patch] The Story 2.11 ledger anchors point at the wrong lines or have none. `CliRunner.cs:712` should be the `RunAsync` catch-all at `:797`; `CliRunner.cs:624` should be the `config use` preflight at `:648`; `CliOutputContractTests.cs:811` should be the root skip at `:874`. The two 2026-10-09 entries cite `OutputFileType.cs`, `ci.yml`, `CliOutput.Preflight` and `WriteResultFileAsync` with no line. [_bmad-output/implementation-artifacts/deferred-work.md:385]
- [x] [Review][Patch] The spec-2-8 canonical-ULID ledger entry contradicts its new `seen-again` line. Its summary still says agent guidance prescribes `Ulid.TryParse`, and its evidence still lists `AGENTS.md:85`, `CLAUDE.md:85` and `.github/copilot-instructions.md:85`, which the refresh fixed. Narrow the summary and evidence to the planning and architecture citations and drop the annotation. [_bmad-output/implementation-artifacts/deferred-work.md:297]
- [x] [Review][Patch] The README says "The safe message points to `--help` for usage", but `Help must be requested without arguments or options.` and `Version must be requested alone.` do not. Limit the claim to the unknown-option and invalid-argument messages. [README.md:107]
- [x] [Review][Patch] The README says `describe`, `send` and `query` emit a format note whenever table format is requested, but `CliOutput.WriteAsync` writes it only for a result; a failed `send --format table` writes nothing to stderr. [README.md:95]
- [x] [Review][Patch] Everything after the parsing bullets now sits under `### Parsing and help`: Gateway error fields, `--output` preflight and restoration, Catalog diagnostics, `config profile add` and the MCP tools. "The restoration risks described below" therefore points into that section. Add a heading before the `gateway_error.status` paragraph. [README.md:112]
- [x] [Review][Patch] The README parse rules omit three user-visible behaviors. Parse failures name the option in `argument` (`pageSize`, `readOnly`) or fall back to `arguments`. Leading `[...]` directive tokens are now refused, including `[suggest]`, which worked at the baseline. After `--`, every token is positional, so options must come before it. [README.md:105]
- [x] [Review][Defer] The agent-instruction channel summary says "CLI results and errors both go to stdout as JSON", but `--format table` writes tab-separated discovery and config results, `--output` writes results to a file, and `mcp` failures use stderr [AGENTS.md:110] — deferred: the fix edits the managed agent-context block in all three entry points; correct it in the next bmad-project-context refresh.
- [x] [Review][Defer] The "Out of version one (PRD §8.2)" line files §8.3's OAuth non-goal under §8.2. It omits query correlation and extensions, search, filter, order-by and freshness arguments, command status lookup, and §8.3's rule against calling a Module's REST or Dapr API [AGENTS.md:86] — deferred: agent-context edit.
- [x] [Review][Defer] The `\z` pitfall has no scope. `SchemaDeriver.UlidPattern` (`src/Hexalith.McpCli.Core/Schema/SchemaDeriver.cs:18`) is an ECMA-262 JSON Schema `pattern` sent to clients, where `\z` is not an end anchor, so applying the pitfall there would break client-side ULID validation [AGENTS.md:120] — deferred: agent-context edit; limit the line to .NET `Regex` and `[GeneratedRegex]`.

Rejected:

- `false` `modules --strict=bad --help` reports `argument: arguments` rather than `strict`. The reported failure is the help mixture, which the Design Notes classify as command syntax (`arguments`); `CliOutputContractTests.cs:47` pins this deliberately.
- `low` An unwritable stdout escapes to System.CommandLine's default exception handler: `config current >/dev/full` exits 1 with a stack trace, and `config >/dev/full` aborts with 134. Reproduced, but it predates the story (the baseline invoked the parse result the same way) and needs a broken output stream; a new catch path is disproportionate. Carried R10-B5; raised by the Blind Hunter and the Acceptance Auditor.
- `low` Sprint status says `review` while this spec says `done`. The fix is a status edit, which this review's closing step makes.
- `false` DW-1 and DW-2 use the canonical ledger format. They carry no `gate:`, so `bmad-loop validate` adds no hard gate; canonical entries use `origin` and `location` rather than `source_spec`. No migration-numbering collision was shown.
- `low` `tools/dependency-policy.json` moved from CRLF to LF without an end-of-line rule. Carried: cosmetic, and no repository rule exists.
- `low` The Implementation Notes say no submodule pointer moved, but `dcd4dc1` moved `Hexalith.Builds`, and the matching policy update landed in a later commit. Correcting the note edits this spec, and the commits are history.
- `maybe-false` On macOS or FreeBSD, `--output /dev/fd/N` naming a write-only regular file may fail the preflight read-write reopen although the writer's direct write would succeed. A macOS run would settle it; even if true, it is low, because `--output /dev/stdout` is unusual and the fix adds a branch.
- `low` ABIs other than Linux, macOS x64 and arm64, FreeBSD x64 and Windows refuse every `--output`. .NET 10's supported platforms are covered, and a fallback adds branches.
- `low` A block device outside `/dev` passes preflight, after which the writer stages a backup and fails. Creating such a node needs root. It shares the root cause of the seekable-device deferral (`deferred-work.md:377`), and a new branch is disproportionate.
- `low` A new target name that its filesystem rejects (`:` on vfat, `?` on Windows) passes the fixed-name staging probe and fails at `File.Move` after a side effect. This is a rare typo, and probing at the target path changes the probe's semantics.
- `low` Vertical tab, form feed, U+0085, U+2028, U+2029 and ESC are not escaped in table cells. Carried (R4-B10, R10-E2).
- `low` Help or version prefixed by the internal root name is refused. Carried (R10-E1).
- `low` `describe --strict x x` blames `strict` for the surplus positional. Carried (R10-B8).
- `low` The parser names `--extension` failures `extension`, while Core uses `extensions`. Carried.

### Review Findings

Code review 2026-10-10 of `52cf2aa..9d97232`, excluding this spec file and the `references/` gitlinks. Layers: Blind Hunter, Edge Case Hunter, Verification Gap and Acceptance Auditor; none failed. This pass covers test commit `9d97232`. Runtime claims were reproduced against a Debug build of HEAD with an isolated `HOME`. The Acceptance Auditor found no code-level violation of AC1–AC3.

- [x] [Review][Patch] No preflight test covers an existing result file in a directory the user cannot write. For an existing file, preflight probes only the system temp directory (matching the writer, which stages there). `ExistingFileWorksInUnwritableDirectoryAsync` covers the case through `CliOutput.WriteAsync`, which skips preflight, and every preflight success test uses a writable directory. A destination-directory probe added beside the temp probe would refuse every such `send`, `query` and config mutation with the suite still green. Add a Unix case (skipped on Windows): an existing 0600 file in a 0500 directory, `config set dev actor x --output <file>`, asserting exit 0, empty stdout and stderr, the updated actor and the result JSON in the file. [src/Hexalith.McpCli/Cli/CliOutput.cs:78]
- [x] [Review][Patch] The matrix Result and Table rows are not exercised on every verb they list. No test writes a successful `modules`, `operations` or `describe` result to `--output` with stdout left empty, or checks that `describe --lint --output <file>` with findings exits 1 with the document in the file. No successful `send` or `query` runs with `--format table`, so the README's format-note claim for them (`README.md:95`) is unpinned; only `describe` asserts the note (`DiscoveryCommandTests.cs:340`). Task 4 requires every matrix row through the CLI entry path, and the Implementation Notes say the Result row is covered. Add these cases, asserting the file contents, empty stdout, the exact stderr (one format note for table-requested `send`/`query`) and the exit code. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:421]
- [x] [Review][Patch] `AssertGatewayDiagnostics` checks only that stderr contains five HTTP log phrases and lacks two strings. An extra warning, a stack trace or a leaked value on stderr still passes the send and Gateway-error tests that the previous patch meant to tighten. Count every stderr line, as `QueryCliHarness.AssertDiagnostics` does. [tests/Hexalith.McpCli.Cli.Tests/ExecutionFailureCommandTests.cs:1051]
- [x] [Review][Patch] The README omits the uncertain outcome of an interrupted `send` that does stop. The EventStore client propagates caller cancellation unchanged (`EventStoreGatewayClient.SendTranslatingAsync`), so the executor's catch-all (`OperationExecutor.cs:39`) returns `internal_error` "Operation execution failed." with exit 2, even after the request reached the Gateway. The README's do-not-retry warnings cover only `gateway_error` and a failed `--output` write. Add one sentence to the interruption paragraph: an interrupted `send` can exit 2 with `internal_error` after the Gateway accepted it, so do not retry it without a trusted idempotency mechanism. [README.md:101]
- [x] [Review][Patch] Ledger entries this story resolved or explicitly declined are still open. Reproduced on HEAD:
  - Parse failures and unknown verbs return `invalid_arguments` with exit 2 (`deferred-work.md:189`, `:344`).
  - `config set dev actor x --output <missing dir>/f.json` returns the preflight error and leaves the profile unchanged (`:211`).
  - Predictable output failures are refused before a Gateway call (`:156`); runtime write failures remain tracked at `:383`.
  - Empty tables print only the header (`:248`).
  - The README documents error codes and exits (`:237`).

  Add `status: resolved in Story 2.11 (2026-10-10)` lines with this evidence, as at `:171`. Also record that the spec keeps the explicit `activeProfile: null` (`:205`). Note under `:233` that Story 2.11 declined the encoder change ("Preserve JSON escaping"), so that entry has no owner. [_bmad-output/implementation-artifacts/deferred-work.md:156]
- [x] [Review][Patch] Three ledger anchors that this story wrote or edited do not match the files:
  - `deferred-work.md:298` cites `OperationExecutor.cs:331` for `IsCanonicalUlid`, which this diff's `beforeSubmit` blocks moved to `:361`.
  - `:378` cites `CliOutput.cs:34` for `CliOutput.Preflight`, which is at `:17`; `:34` is `PreflightCore`, and device acceptance is at `:54`.
  - `:391` cites the pinned `references/Hexalith.Builds/.github/workflows/domain-ci.yml:208`, while `ci.yml:18` runs `domain-ci.yml@main`, as the entry at `:374` says.

  [_bmad-output/implementation-artifacts/deferred-work.md:298]
- [x] [Review][Defer] The managed agent-instruction block still carries three lines the ledger records as wrong: the channel summary, the version-one refusal list and the unscoped `\z` pitfall [AGENTS.md:110] — deferred: agent-context edit; already tracked (`deferred-work.md:398`, `:402`, `:406`).

Rejected:

- `false` `deferred-work.md:395` cites `CliOutput.cs:67-72` for the mode-bit guard. Those lines hold the guard's condition, its throw and the enclosing block's brace, so the anchor matches.
- `low` Sprint status says `review` while this spec says `done`. This review's closing step sets both. Carried.
- `low` A root-name-prefixed help request (`Hexalith.McpCli config --help`) is refused. Carried (R10-E1).
- `low` Vertical tab, form feed, U+0085, U+2028 and U+2029 are not escaped in table cells, so Unicode-aware line splitters can see extra rows. Carried (R2-E5 and later).
- `low` A missing or blocked `statx`, or an unlisted ABI, refuses every preflighted `--output`. Carried (R8-B8).
- `low` A probe file stays behind if deletion fails or the process dies. `DeleteOnClose` would need a new parameter on the shared temporary-file helper. Carried (R7-B5).
- `false` The `ProfileStore.Validate*` methods are public without need. They mirror the class's existing public `Add`, `Remove`, `Use` and `Set`, which are equally CLI-only; no consumer or rule was named that this harms.
- `false` `ValidateSet` duplicates `Set`. Carried (R3-B10): both accept the same fields and validation today, and no diverging caller was named.
- `low` Preflight repeats the writer's read-only and mode-bit checks. The copies are identical today; extracting a shared helper is a refactor for a hypothetical divergence.
- `false` `RequireAccess` is redundant for regular files. It and the later read-write open refuse the same targets with the same preflight message, so the duplicate changes no outcome.
- `false` Bare help for `send`, `query`, `describe` and `mcp` is untested. The help path is generic (`CommandPath` plus the `HelpOption` aliases) with no verb-specific branch. It is pinned at root, parent, leaf and positional depths, and the built CLI prints usage with exit 0 for all four verbs.
- `false` No test uses a relative `--output`. The shared `ResolveFinalSymlink`, which predates this story, makes the path absolute before any preflight branch; `config set dev actor bob --output rel.json` writes `rel.json` in the working directory.
- `false` The config table escaping test uses only a backslash. `VALUE` cells are JSON-serialized, which always escapes tab and newline, and the test parses the cell as JSON, so emitting raw text would fail it.

### Review Findings

Code review 2026-10-10 of `52cf2aa..86f8a58`, limited to `src/`, `tests/`, `README.md`, `Hexalith.McpCli.slnx` and `tools/`; the last story code commit is `57e9d39`, and later commits change only BMAD tooling. Layers: Blind Hunter, Edge Case Hunter, Verification Gap and Acceptance Auditor; none failed. The Acceptance Auditor found no code-level violation of AC1–AC3 or of the Always/Never constraints, reproducing its claims on a current Debug build with an isolated `HOME`.

- [x] [Review][Patch] The README does not warn that a config change can already be saved when its result write fails at runtime. `config set dev actor changed --output /dev/full` exits 2 with `internal_error` "The CLI action failed.", yet the stored actor is `changed`; a retried `config profile remove` would then fail as "does not exist". The residual-risk sentence names only `send`. Add one sentence: a `config profile add`/`remove`, `config use` or `config set` change may already be saved when a later runtime `--output` write fails, so check `config current` or `config profile list` before retrying. [README.md:118]
- [x] [Review][Patch] No test reaches the bare `-` positional guard in `FindInvalidOption`. Every existing `-` follows `--payload`, which the scanner consumes as that option's value. Deleting `|| token == "-"` makes `config set dev actor -` return `invalid_arguments` with the suite still green. Add a CLI case asserting exit 0, the complete `{"profile":"dev","field":"actor"}` stdout document, empty stderr and a stored actor of `-`; removing the guard fails the new case on its exit code. [src/Hexalith.McpCli/Cli/CliRunner.cs:175]
- [x] [Review][Patch] The literal `config set dev actor -- --help` success case asserts only exit 0, no `Usage:` and the stored actor. Unlike its neighbours, it never checks stderr or the stdout document, so an added diagnostic or a wrong result shape passes. Assert empty stderr and the complete `{"profile":"dev","field":"actor"}` document. [tests/Hexalith.McpCli.Cli.Tests/CliOutputContractTests.cs:236]
- [x] [Review][Patch] Three Story 2.11 ledger anchors went stale in `57e9d39`:
  - `deferred-work.md:392` cites `CliRunner.cs:797` for the `RunAsync` catch-all, now at `:794`.
  - `:395` cites `CliRunner.cs:648` for the `config use` preflight, now at `:645`.
  - `:403` cites `CliOutputContractTests.cs:874` for the root skip, now at `:969` after this review's test additions.

  [_bmad-output/implementation-artifacts/deferred-work.md:392]
- [x] [Review][Defer] The Windows, macOS and FreeBSD preflight inspection branches never run in CI [src/Hexalith.McpCli/Cli/OutputFileType.cs:13] — deferred: already tracked (`deferred-work.md:187`, `:381`, `:398`).
- [x] [Review][Defer] The existing-file mode-bit preflight guard is the only refusal for root, whose test run is skipped [src/Hexalith.McpCli/Cli/CliOutput.cs:64] — deferred: already tracked (`deferred-work.md:402`).
- [x] [Review][Defer] `--output` naming the profile file overwrites the profile store after the mutation [src/Hexalith.McpCli/Cli/CliOutput.cs:34] — deferred: pre-existing writer behavior; already tracked (`deferred-work.md:394`).
- [x] [Review][Defer] Profile names accept a trailing newline because `ProfileNamePattern` ends in `$`, and the new `Validate*` methods reuse it [src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:364] — deferred: pre-existing (Story 2.2); already tracked (`deferred-work.md:222`).

Rejected:

- `low` A first `config profile add --output` inside a not-yet-created `~/.eventstore` is now refused by the parent-directory probe. Writing a result into the profile directory before it exists is contrived, and the fix adds a special-case branch.
- `low` An unlisted ABI refuses every preflighted `--output` (Edge Case Hunter). Failing explicitly is the Design Notes rule. Carried (R8-B8).
- `low` `Preflight` maps every exception, including `PlatformNotSupportedException` and a missing native entry point, to the destination message (Blind Hunter). No request is sent either way; narrowing the catch adds branches for the same carried R8-B8 case.
- `low` A root-name-prefixed help or version request is refused. Carried (R10-E1).
- `low` Vertical tab, form feed, U+0085, U+2028, U+2029 and ESC are not escaped in table cells. Carried.
- `low` A probe file stays behind if its deletion fails. Carried (R7-B5).
- `low` `run_loopback.py` raises a traceback instead of `VectorError` when the host prints non-object JSON or times out. The gate still fails; only the message differs, and the fix adds guards.
- `low` `beforeSubmit` follows the `CancellationToken`. Carried.
- `false` The `beforeSubmit` block is duplicated in the send and query branches. Carried; the copies are identical and adjacent.
- `low` The five Boolean flag names are hard-coded three times. Carried.
- `low` An attached and a separated bad Boolean value produce different messages. Both carry the same code and `argument`; unifying them adds a branch.
- `false` A bad `--output` on `modules`, `operations`, `describe`, `config current` or `config profile list` returns the generic message. The README scopes the stable preflight message to Gateway requests and profile mutations, and documents the fixed `internal_error` message for other unexpected failures.
- `low` No test pins that the `ProfileStore.Validate*` messages match the mutations' messages. Every config mutation runs its validator first, and the CLI tests pin the `configuration_invalid` code and unchanged bytes, so divergence could change only message text. Carried (R3-B10).
- `false` `ValidateUse` readability. No caller or rule was named. Carried.
- `false` No test writes a successful table result to `--output`. `WriteAsync` formats the text before choosing the destination, so a combined test would exercise no additional branch.
- `false` The README omits header-only empty tables and `FIELD` escaping. A header-only empty table follows from the documented columns, and `FIELD` names are fixed property names that never contain escaped characters.
- `low` Test housekeeping: `unknown-verb` appears in two loops, a helper sits between tests, and child-process setup is repeated. No test outcome changes.
- `false` `FindInvalidOption` returns the raw token. No caller echoes it; the harm is hypothetical.
- `false` The Core hook test covers only a throwing hook. `BadCommandOutputPathPreventsRequestAsync` and `QueryPreflightRunsAfterNoResultChecksAsync` pin a returned preflight error with the exact message and zero Gateway calls on both branches.
- `false` The "Execution, configuration, and MCP" heading does not match its content. The section holds the Gateway error, `--output`, `config profile add` and MCP tool paragraphs.
- `low` The exit list omits an MCP failure after serving starts. This is pre-existing behavior consistent with "Exit 2 means no result", and the protocol and diagnostic channels are already documented.
- `false` Control characters in Contracts descriptions should be linted. That is a new analyzer outside this story; JSON output already escapes them.

## Design Notes

Map recognized option failures to their public argument (`pageSize`, `offset`, `tenant`, etc.); use `arguments` for unmatched command syntax. Never include `ParseError.Message` verbatim because it can contain a token or secret. Preflight detects ordinary path/permission failures before an action; it cannot promise that a later disk or device write succeeds. Keep Story 2.2's explicit null for `config use --clear`; addendum §G lists generic tool documents, not config management result shapes.

The result writer stages new regular files beside the destination and existing regular files, plus their backups, under `Path.GetTempPath()`. Preflight must probe the location the writer will actually use. A path occupied by an unsupported file type, an invalid proc fd, or an unusable symlink target must fail before a request or mutation. Distinguish regular files from pipes/devices without opening a FIFO in blocking mode, including when a platform-specific file-type call is unavailable; do not reject a write-only FIFO solely because it lacks read permission. Match the writer's Windows sharing requirements for existing regular files. These checks must not open or alter the requested result target's contents. Test unavailable staging in an isolated process so a temporary-directory environment override cannot affect parallel tests.

System.CommandLine may suppress other parser errors when help or version is present. Bare help at the root or any command depth and bare `--version` keep their successful output; any supplied operand or option mixed with help returns safe `invalid_arguments`, without duplicating each verb's semantic validator. Do not infer missing-subcommand errors from a reparse after removing help/version. ProfileStore validation includes supplied names, fields, values, and profile records, not just missing operands; a failing config call produces its own error before result-path checks. For table output, escape raw text cells and leave JSON-serialized configuration values unchanged so consumers can parse them. Linux uses fixed-layout `statx` for target inspection; other native layouts must be verified or fail explicitly. A device with no write permission must be refused before mutation. The staging process test must launch the executable beside the currently running test assembly and set the platform's actual temporary-directory and user-profile variables.

Inspect original argument tokens as well as parser errors: System.CommandLine can bind an unknown option-shaped token to an optional positional argument or as a missing option's value. Recognized option names must come from the command tree, not a substring check that mistakes a payload value for a flag. A missing `operations` module or other argument that guarantees no result must retain its `invalid_arguments` response even with an unusable output path. On Unix, permission bits from another identity class do not grant access to the current owner. For FIFOs, a nonblocking access probe may distinguish permission denial from a temporarily absent reader; absence of a reader is runtime pipe behavior and must not turn a potentially usable pipe into a preflight failure. Do not write any bytes during the probe. Existing Windows tests establish that setting `HOME`/`USERPROFILE` does not reliably redirect `ProfileStore`'s production path; use injected stores for mutation tests on Windows and skip an isolated child-process mutation test there unless it can select an exact private profile path.

Option scanning must follow the selected command and inherited globals. Treat unknown single- and double-dash tokens as malformed when they stand alone, occupy an optional positional, or supply an invalid transport; preserve existing dash-prefixed values for recognized options such as `--tenant -a`, `--aggregate-id -a`, and `--entity-id -a`. After the explicit `--` end-of-options marker, dash-prefixed positional values are literal. A valueless help/version flag with an attached value is malformed. Bare help at each command depth remains valid; any other token mixed with help is invalid. Output preflight is needed before side effects, but a discovered no-result error must be emitted without consulting `--output`; `--output` is only a successful result destination. Linux effective access checks account for POSIX ACL grants, so a separate owner/group/other bit test must not contradict a successful ACL-aware probe. The baseline requires each new enum in its own `.cs` file.

Use one checked parse path for every alias supplied by the root `HelpOption`, including `--help`, `-h`, `-?`, `/h`, and `/?`. Identify help only before `--`; a positional value after it remains literal. Bare help contains no operands or values, and any other token mixed with help returns one `invalid_arguments` document without echoing values. MCP parse failures use stderr; plain unsupported HTTP transport uses `unsupported_transport` there. Known option names with malformed Boolean values must be reported using their public argument names even when System.CommandLine has no `OptionResult` for the error.

The Core executor performs catalog lookup, availability checks, payload and envelope validation, then calls the Gateway. Insert a narrow optional pre-submit preflight callback at that single boundary so a no-result Core error wins without probing `--output`, and a valid send/query checks the destination before calling the Gateway. Do not run Core validation twice, regenerate identifiers, or move a Gateway call. Existing CLI discovery/config no-result checks retain the same precedence. On Windows, `File.Exists` does not distinguish missing from access denied; use an attributes probe that treats only confirmed not-found states as missing, and fail closed on denied or unknown states without touching the target. Add CLI-level existing-file and valid-link success cases, plus invalid add/remove with bad destination, so preflight cannot silently reject valid targets or mask profile errors.

## Verification

**Commands:**
- `dotnet build tests/Hexalith.McpCli.Cli.Tests/Hexalith.McpCli.Cli.Tests.csproj --configuration Debug` -- zero warnings/errors.
- `dotnet tests/Hexalith.McpCli.Cli.Tests/bin/Debug/net10.0/Hexalith.McpCli.Cli.Tests.dll` -- CLI suite passes, including focused Story 2.11 cases.
- Build and run each other test project individually, then `git diff --check` -- existing suites and whitespace pass; changed C# files retain CRLF.
- 2026-10-10 patch verification: Debug CLI build passed with zero warnings/errors; Debug and Release CLI suites each ran 453 tests (451 passed, two Windows-only skips). Fresh restore and Release solution build passed with zero warnings/errors. Release Abstractions (20), Analyzers (19), Core (558 passed, two Windows-only skips), MCP (6), and Manifest (8) suites passed individually. The earlier implementation run passed the Python conformance checks (67) and all three sample loopback vectors.

## Migrated v6 epic acceptance and intent

Epic requirement trace: R5 (FR-12), R6 (FR-13), R7 (FR-14), R13 (NFR-4).

As a shell user,
I want a stable output and exit-code contract across verbs,
So that scripts can distinguish results, lint findings, and failures.

**Requirements:** FR12, FR13, FR14, NFR4

**Acceptance Criteria:**

**Given** a successful non-MCP verb,
**When** I use the default format or `--output <file>`,
**Then** the canonical JSON result goes to stdout or the chosen file respectively,
**And** logs, Catalog diagnostics, and format notes go only to stderr.

**Given** `--format table`,
**When** I run `modules`, `operations`, or a `config` display verb,
**Then** the supported table is rendered,
**And** `describe`, `send`, and `query` still emit JSON with one stderr note and unchanged exit behavior.

**Given** a successful result, a `describe --lint` result with findings, or any no-result failure,
**When** the CLI exits,
**Then** it uses code 0, 1, or 2 respectively,
**And** normal Catalog diagnostics do not alter that code unless `--strict` was requested.

**Given** a missing required CLI argument, unsupported format, or invalid setting,
**When** input binding or configuration fails,
**Then** the CLI emits the matching addendum §G error document with exit code 2,
**And** it does not emit a partial result.

**Given** `hexalith mcp --transport http`,
**When** the verb parses the transport before Catalog construction,
**Then** it exits 2 with `unsupported_transport` and a message naming the next release,
**And** because the server has not started serving MCP requests, the structured error goes to stderr with zero stdout bytes.
