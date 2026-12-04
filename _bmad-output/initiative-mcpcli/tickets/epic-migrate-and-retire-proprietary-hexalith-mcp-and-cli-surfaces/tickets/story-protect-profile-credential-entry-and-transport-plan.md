---
title: 'Protect profile credential entry and transport'
type: feature
created: '2026-11-25'
status: done
route: 'oneshot'
review_loop_iteration: 0
context: []
ticket: 16
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

Close the Story 2.3 credential-entry deferral through approved Story 5.16. Give profile creation and rotation explicit non-echoing terminal and redirected stdin modes. Keep rotation in the locked store transaction and preserve unrelated settings. Refuse bearer credentials on non-loopback HTTP for both heads and on profile mutation. Update operator procedures and verify the successful and rejected paths with synthetic credentials.

</frozen-after-approval>

## Implementation Notes

- Creation and rotation use `--token-input prompt|stdin`. Rotation checks the Gateway URL again under the profile lock and observes cancellation before atomic replacement.
- The two heads require HTTPS or a loopback IP address for a bearer credential. Credentialed HTTP bypasses proxies.
- The Release solution build, focused CLI process tests, and Core profile tests passed. A Linux pseudoterminal verified successful non-echoing entry and Ctrl+C preservation.
- The review follow-up limits private input to visible ASCII and checks EOF after an optional line ending on stdin. Rotation rejects incompatible flags before reading input. The README documents legacy profile recovery and prompt cancellation.
- Transaction tests cancel rotation after a failed lock acquisition and cancel a write during serialization. The original profile bytes and Unix file mode survive cancellation, with no temporary file left behind.
- The CLI tests exercise HTTPS and numeric IPv6 loopback profiles, plus refusal of credentialed `localhost` with zero requests to a listening Gateway. The Linux terminal regression at `tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py` exercises no-echo entry, cancellation, terminal stdin refusal, and NUL rejection.
- Follow-up verification passed the warning-as-error Release solution build, all six ordinary test projects (2,272 passed and 15 platform or capability skips), and the standalone Linux terminal regression. Pinned commitlint 21.2.4 accepted the full breaking-change message with zero problems and warnings.

- The 2026-11-29 follow-up wires the Linux pseudoterminal regression into the ordinary CLI suite. It exercises hidden entry, modified navigation, literal Tab and NUL rejection, terminal stdin refusal, and cancellation with profile bytes and mode preserved.
- The CLI fixture cancels both private mutations after the store retries a held lock. The tests require exit 130, empty output streams, unchanged profile bytes and no temporary file. Additional assertions cover pre-input argument validation, output preflight, idle prompt polling, literal and IPv4-mapped loopback addresses, and Windows ACL preservation on cancelled replacement.
- The README states the accepted credentialed URLs, describes source-pairing privacy and validation order, and gives recovery commands for all saved fields. The Windows ACL assertion compiles in Release and requires Windows for runtime verification.

- The warning-as-error Release solution build and all six ordinary test projects passed on Linux (2,350 passed, 15 platform or capability skips). The CLI suite passed again after the final process-test changes. Commitlint 21.3.0 accepted the complete follow-up message with zero problems and warnings.

- The pass 3 follow-up maps console I/O failures to `configuration_invalid`, still attempts to finish the stderr prompt line after a failed console-mode restoration, and preserves caller cancellation. The Linux pseudoterminal regression closes its master after the prompt and verifies both verbs preserve the profile bytes and mode.
- The CLI suite checks bare CR and DEL on redirected input, rotation's exact table output, and refusal of the profile file as an output destination before either private mutation reads input. CLI help and the operator guide cover the credential transport rule and private entry.
- The warning-as-error Release build and all six ordinary Linux test projects passed with 2,355 passing tests and 15 skips. The final CLI rerun passed all 794 runnable tests. The built CLI showed the credential guidance on all 16 command paths. The `v6.11.3` guard's pinned commitlint 21.3.0 accepted `fix(cli): handle terminal failures during private token entry` with zero problems and warnings.

## Review Triage Log

- High, patched. Credentialed HTTP bypasses proxies and the HTTP exception accepts only loopback IP addresses.
- High, patched. The locked replacement refuses a changed Gateway URL during rotation.
- Medium, patched. Lock acquisition and file replacement observe cancellation.
- Medium, patched. Private add validates the URL before requesting input and checks UTF-8 and line endings without echoing credential content.
- Medium, verified. Tests exercise real process input, a proxy decoy, both startup channels, and preservation of profile state. The Linux PTY check covers interactive success and cancellation.
- Medium, patched. A Linux terminal reports Ctrl+@ as a NUL character with a Control modifier. The prompt now rejects it on submission while accepting ordinary navigation keys as non-text input.
- Medium, patched. Redirected input rejects a non-visible character when read. A process regression leaves the input pipe open to verify immediate refusal.
- Medium, patched. A repeatable Linux terminal regression checks the terminal transcript, full CLI results, and profile bytes and mode for successful entry and prompt cancellation.
- Medium, patched. The same regression starts both private-input verbs with terminal stdin and verifies the full refusal and untouched profile.
- Medium, patched. The contention test calls `ProfileStore.RotateToken` and cancels only when the transaction retries the held lock.
- Medium, patched. The transaction delays changes to the old target's Windows ACL until replacement and uses the already-private temporary file for Unix replacement. The serialization cancellation test verifies the original Unix mode.
- Low, patched. The operator guide describes source pairing for `config profile add` separately from commands that resolve a selected profile.
- Medium, patched. The recovery procedure uses the private executable and existing `MCPCLI_HOME`, reads saved settings before replacement, and restores the saved format and operator fields.

### Build review, 2026-11-29

- Medium, patched. A real xterm Shift+Tab event carries NUL with `ConsoleKey.Tab`. The prompt ignores that event. The terminal regression covers Shift+Tab, a modified arrow, and literal Tab refusal.
- Medium, patched. The recovery instructions clear inherited settings, put leading-hyphen names after `--`, and require shell quoting for values such as an actor name with spaces. A replay restored all saved fields on a legacy profile named `--help`.
- Medium, patched. The terminal regression cancels both verbs against an existing profile and checks the full result, transcript, file bytes, and Unix mode.
- Medium, patched. Both test process cleanup waits have a five-second deadline after killing a child.
- Low, patched. Documented Python and xterm terminfo for the Linux CLI suite. Unit cases also pin modified Insert and Delete handling.
- Low, patched. The option precedence paragraph names the early argument refusals on both verbs. Thirteen built CLI checks passed with malformed `EVENTSTORE_READ_ONLY`. This covers the action already tracked at `deferred-work.md:1836`.
- Low, rejected. Splitting a navigation escape sequence with a 100 ms gap reproduces the existing Esc cancellation behavior. Changing the console parser to wait for arbitrarily delayed sequence bytes would also change the response to a standalone Esc.
- Verified. The lock test uses the fixture to cancel at a deterministic retry point. An independent probe sent SIGINT to each shipped verb under a held Linux lock and observed exit 130 and empty output streams.
- Existing deferral. The separate Windows ACL operation after successful replacement is tracked at `deferred-work.md:1785`. This follow-up verifies the ACL on cancellation before replacement.

### Pass 3 follow-up review, 2026-11-29

- Medium, patched. A controlling-terminal hangup can terminate the process with SIGHUP. The README describes the structured error for I/O failures the CLI encounters. The pseudoterminal regression exercises this exception path.
- Low, patched. A prompt writer can fail with a healthy input terminal. The error names both the terminal and stderr as possible sources.
- Medium, verified. A Linux fault-injection probe failed the next console-mode restoration after SIGINT. Both verbs returned 130, wrote only the prompt and its terminating newline to stderr, and preserved the saved profile bytes and mode.
- Low, patched. Global help scopes the URL and token pairing to connection resolution. Profile creation help explicitly pairs `--url` with `--token-input` for private entry.

## Review Findings

### Code review, 2026-11-28

Scope: code-only `5a0922ba` (`src/`, `tests/`, `README.md`; 9 files, 902 lines). Four layers returned. Locations are at HEAD `8b81ee03`, which also contains `f7b70e1a`.

- [x] [Review][Decision] Mark the stored-profile break as a breaking change — After 5.16, a stored profile that pairs a token with remote HTTP or `http://localhost` fails in `config current`, both heads, `config set` and `rotate-token`. `config profile add` is the only recovery and clears tenant, actor and other fields. `5a0922ba` is `feat(cli)` with no `BREAKING CHANGE`, and no release since `v3.0.0` contains it, so the next release would be a minor version. The Story 5.3 precedent used `feat(settings)!`. Resolved 2026-11-28: option 1, mark it breaking (now a patch).

- [x] [Review][Patch] Treat DEL (0x7F) as Backspace at the hidden prompt; today any corrected typo fails as a control character (verified under a PTY by three layers) [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:97`]
- [x] [Review][Patch] Refuse stdin input that has data after the first line ending; `first\nsecond` stores `first` with exit 0 and replaces a working token [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:52`]
- [x] [Review][Patch] Limit `--token-input` tokens to visible ASCII; a UTF-8 BOM, spaces and non-ASCII are stored as-is, and the 16,384 limit counts UTF-16 code units [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:20`]
- [x] [Review][Patch] Refuse `--url`, `--tenant`, `--actor` and `--allow-tenant-override` on `rotate-token` as `add` does; today they are silently dropped with exit 0 [`src/Hexalith.McpCli/Cli/CliRunner.cs:599`]
- [x] [Review][Patch] Commit the stored-profile behavior-change README patch as `feat(cli)!:` with a `BREAKING CHANGE:` footer naming the refused stored profiles, so the next release is v4.0.0 [`README.md:353`]
- [x] [Review][Patch] Document the stored-profile behavior change and its recovery (re-add with HTTPS or `http://127.0.0.1:PORT`, then reapply tenant and actor); add a setup-failure row for the new message [`README.md:353`]
- [x] [Review][Patch] Repeat the `export DOTNET_ROOT=… MCPCLI_HOME=…` line in the quick-start rotation block; a fresh terminal targets the default home and reports a missing profile [`README.md:217`]
- [x] [Review][Patch] Prefix the private-profile rotation command with `"$operator_root/tools/hexalith"` [`README.md:326`]
- [x] [Review][Patch] Document that Ctrl+C, Ctrl+D or Esc at the prompt returns `configuration_invalid` "Token input was cancelled." with exit 2, not the documented 130 [`README.md:624`]
- [x] [Review][Patch] Check the `--token-input` value before profile validation and preflight and report `invalid_arguments` instead of `configuration_invalid` [`src/Hexalith.McpCli/Cli/CliRunner.cs:643`]
- [x] [Review][Patch] Report a missing `rotate-token` name as `argument: "name"` ("profile name is required"), separately from the token-source conflict [`src/Hexalith.McpCli/Cli/CliRunner.cs:604`]
- [x] [Review][Patch] Mention `--token-input` in the `config profile add` description [`src/Hexalith.McpCli/Cli/CliRunner.cs:581`]
- [x] [Review][Patch] Test the store-level refusal of a remote-HTTP token on mutation (seeded legacy profile with `config set`, plus `ProfileStore.Add`); the existing theory is refused earlier by `SettingsResolver` [`src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:440`]
- [x] [Review][Patch] Test that `add --url http://remote --token-input stdin|prompt` is refused before input is read [`src/Hexalith.McpCli.Core/Settings/ProfileStore.cs:209`]
- [x] [Review][Patch] Add `rotate-token` cases for `--token` conflict, missing name or mode, and `--output` preflight to the existing theories [`src/Hexalith.McpCli/Cli/CliRunner.cs:604`]
- [x] [Review][Patch] Test stdin rejections: 16,385 characters, a lone CR, a tab, invalid UTF-8, an unknown mode, and non-redirected stdin, asserting the full document and unchanged bytes [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:28`]
- [x] [Review][Patch] Make the prompt's key source injectable and test Enter, Backspace (`\b` and 0x7F), Ctrl+C, Ctrl+D, Esc and the length limit [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:68`]
- [x] [Review][Patch] Cancel only after the rotation is blocked in the lock-retry loop, and fix the "second process" summary [`tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:38`]
- [x] [Review][Patch] Test cancellation from the serialization probe before replacement: original bytes kept, no temporary file left [`src/Hexalith.McpCli.Core/Settings/ProfileFileTransaction.cs:51`]
- [x] [Review][Patch] Add `http://[::1]:PORT` acceptance with a token [`src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:151`]
- [x] [Review][Patch] Prove zero requests for a refused credentialed `http://localhost:PORT` against a listening `ScriptedGateway` (epic AC) [`tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:357`]

Rejected:

- Prompt does not name the profile or Gateway (`blind-hunter`) — `low`: rotation checks the named profile before prompting and `add` names its URL on the command line; the fix adds output.
- `config use` selects a stored unsafe profile (`acceptance-auditor`) — `low`: only pre-5.16 or hand-edited profiles; the next verb fails with the HTTPS message; the fix adds a guard.
- MCP-head proxy bypass untested (`acceptance-auditor`) — `false`: both heads build the Gateway client in `HostFactory`, and `CredentialedLoopbackBypassesHttpProxyAsync` fails without `UseProxy = false`.
- HTTPS-with-token acceptance untested (`acceptance-auditor`) — `false`: existing `ConfigCommandTests` resolve `https://gateway.example/` profiles with tokens (`:42`, `:1817`).

### Code review, 2026-11-29

Scope: code-only `5a0922ba` followed by `20d7a4e2` (`src/`, `tests/`, `README.md`; 1,932 diff lines). Four layers returned. Locations are at HEAD `d0eeb35b`. Both commits shipped in v4.0.0.

- [x] [Review][Patch] Run `profile-token-terminal.py` from a Linux-only `Hexalith.McpCli.Cli.Tests` test against the built CLI. Loop the prompt read until all of `Token: ` arrives, and fail explicitly instead of with `assert`. Today no verification path runs it, so an echoing prompt or a Ctrl+C that exits 130 passes all six projects (`deferred-work.md:1790`, `:1826`) [`tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py:36`]
- [x] [Review][Patch] Cancel a CLI `add` and `rotate-token` while another holder keeps the profile lock, then assert exit 130, empty output and the original bytes after release. Only the store-level tests observe the token, so passing `CancellationToken.None` from the CLI goes unnoticed [`src/Hexalith.McpCli/Cli/CliRunner.cs:704`]
- [x] [Review][Patch] State in the quick-start inputs and the environment-owner prerequisites that the Gateway URL must be HTTPS or a numeric loopback address such as `http://127.0.0.1:PORT`. A handed-over `http://localhost:PORT` fails quick-start step 3 [`README.md:235`]
- [x] [Review][Patch] Ignore character-less navigation and function keys whatever their modifiers, while still refusing the Ctrl+@ NUL chord. Shift+Arrow appends NUL and the token fails at Enter (`deferred-work.md:1821`) [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:120`]
- [x] [Review][Patch] Feed empty stdin to the rotation argument theory, so that reading before the flag checks would produce a different error. The valid `new-token` input hides a read-first regression [`tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:414`]
- [x] [Review][Patch] Add an `add --token-input prompt --output <missing>/result.json` case to the rotation preflight test. Nothing pins the preflight before the token read on `add` [`src/Hexalith.McpCli/Cli/CliRunner.cs:697`]
- [x] [Review][Patch] Add `rotate-token` to the shared management matrices: invalid, blank, nonexistent and newline-suffixed names, and a missing selection. Its pre-input name and existence checks have no test [`tests/Hexalith.McpCli.Cli.Tests/ConfigCommandTests.cs:1979`]
- [x] [Review][Patch] Test `RequiresHttps` directly. Accept `127.0.0.2` and `[::ffff:127.0.0.2]`; refuse `[::ffff:10.0.0.1]`, `0.0.0.0` and `[::]`. Removing the IPv4-mapped branch fails no test [`src/Hexalith.McpCli.Core/Settings/SettingsResolver.cs:168`]
- [x] [Review][Patch] Test the prompt with a key source that first returns `null`, and with cancellation while the prompt waits. The polling path is never exercised [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:99`]
- [x] [Review][Patch] Assert the original Windows ACL after the cancelled replacement; the test checks only the Unix mode (`deferred-work.md:1811`) [`tests/Hexalith.McpCli.Core.Tests/ProfileStoreTests.cs:88`]
- [x] [Review][Patch] Restore the dropped guarantees in the same-source paragraph: the message names both sources and never the token, and the check applies on every verb that resolves settings, including `send` and `query` [`README.md:407`]
- [x] [Review][Patch] Say in the upgrade paragraph that `--url`/`--token` flags and `EVENTSTORE_URL`/`EVENTSTORE_TOKEN` with remote HTTP or `http://localhost` are refused as well. The `BREAKING CHANGE` footer and this paragraph mention only stored profiles [`README.md:409`]
- [x] [Review][Patch] Give the exact `config set` commands for the saved override and extension allowlist, and make the troubleshooting row point to the full restore instead of "tenant and actor" [`README.md:508`]
- [x] [Review][Patch] Warn that a `--token` argument is visible to other local processes and point to `--token-input`. The quick-start sentence that said so was removed with the old procedure [`README.md:603`]
- [x] [Review][Defer] Align PRD and addendum "non-loopback" wording with the loopback-IP rule [`_bmad-output/initiative-mcpcli/prd-mcpcli-2026-09-21/prd-mcpcli-2026-09-21.md:335`] — deferred: the fix edits other planning documents.

Rejected:

- Pasted text after Enter or cancel reaches the parent shell (`blind-hunter`, `edge-case-hunter`) — `false`: a pseudoterminal probe against the Release build ran a multi-line paste and a 16,400-character paste. Bash received neither remainder. The probe also showed that a multi-line paste keeps its first line with exit 0. This is `low` and is not patched: tokens are single-line, and refusing it needs a new pending-key guard.
- Prompt cancellation contradicts the 130 rule (`blind-hunter`) — `false`: `README.md:645` covers caller cancellation. Prompt keys are input under `TreatControlCAsInput`, and `README.md:679` documents their exit 2, as the 2026-11-28 review decided.
- Quick start no longer warns that re-adding clears fields (`blind-hunter`) — `false`: the expired-token block now runs `rotate-token`, which keeps them, and `README.md:670` documents the replacement by `add`.
- Rotation compares only the URL under the lock (`blind-hunter`) — `false`: by design, rotation updates the latest locked record. The URL check keeps the credential on the same Gateway.
- `add` checks the token-source conflict after the HTTPS check (`blind-hunter`) — `low`: both paths refuse without writing, and reordering changes documented error precedence.
- `rotate-token` accepts an inherited `EVENTSTORE_TOKEN` (`edge-case-hunter`, `acceptance-auditor`) — `low`: the rotation stores the right token. Later verbs name the environment source, and the quick start requires an empty `EVENTSTORE_*` environment. The fix adds a guard.
- The HTTPS refusal does not name its source (`edge-case-hunter`) — `low`: the follow-up `add` names `EVENTSTORE_TOKEN` in the pairing error. The fix changes a test-pinned message on both heads and in the store.
- `rotate-token` stores a token in a URL-less profile (`edge-case-hunter`) — `low`: only hand-edited or API-created profiles have no URL, and their token cannot reach a Gateway. The fix adds a guard.
- Troubleshooting still edits the private file by hand (`acceptance-auditor`) — `false`: the Story 5.3 row renames an invalid profile key, not a credential, and no verb can read that document.

### Code review, 2026-11-29 (pass 3)

Scope: code-only `5a0922ba` + `20d7a4e2` + `e7373c29` (`src/`, `tests/`, `README.md`; 15 files, 2,577 diff lines). Four layers returned. Locations are at HEAD `3a39e29f`.

- [x] [Review][Patch] Guard `ProfileTokenInput.ReadTerminalAsync` against terminal disconnect or missing console handles so `Console.TreatControlCAsInput` restoration in `finally` cannot mask `OperationCanceledException` or skip the stderr newline, and convert terminal I/O setup/read failures to `configuration_invalid` (`edge-case-hunter+blind-hunter`, medium) [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:77`]
- [x] [Review][Patch] Add `[InlineData("first\rsecond\n")]` to `InvalidStdinTokenDoesNotChangeProfileAsync` to protect the `|| character[0] != '\n'` bare-CR guard (`verification-gap`, medium) [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:38`]
- [x] [Review][Patch] Add `[InlineData("synthetic\u007fvalue\n")]` to `InvalidStdinTokenDoesNotChangeProfileAsync` to protect the `<= '~'` visible-ASCII upper boundary on redirected stdin (`verification-gap`, medium) [`src/Hexalith.McpCli/Cli/ProfileTokenInput.cs:143`]
- [x] [Review][Patch] Add a `--format table` test for `config profile rotate-token` asserting `FIELD\tVALUE` rows for `name` and `activeProfile` and empty stderr (`verification-gap+blind-hunter`, medium) [`src/Hexalith.McpCli/Cli/CliRunner.cs:638`]
- [x] [Review][Patch] Extend `ProfileMutationPreflightsOutputBeforeReadingInputAsync` to assert preflight refusal when `--output` targets `store.ProfilePath`, protecting `_profileStore.ProfilePath` forwarding on `rotate-token` and `add` (`verification-gap`, medium) [`src/Hexalith.McpCli/Cli/CliRunner.cs:633`]
- [x] [Review][Patch] Remove the stale Windows PowerShell `python`/`python3` clause from "Install into an isolated directory" after removing `set-private-token.py` (`acceptance-auditor+blind-hunter`, low) [`README.md:334`]
- [x] [Review][Patch] Change `verb[3]` to `verb[4]` in `profile-token-terminal.py` failure messages so errors report `add` or `rotate-token` instead of `profile` (`edge-case-hunter`, low) [`tests/Hexalith.McpCli.Cli.Tests/profile-token-terminal.py:112`]
- [x] [Review][Patch] Mention the HTTPS/loopback-IP requirement on `--url` and local process-argument visibility / `--token-input` preference on `--token` in CLI `--help` (`blind-hunter`, low) [`src/Hexalith.McpCli/Cli/GlobalOptionsBinding.cs:10`]

Rejected:

- Null `token` passed to internal `ProfileStore.RotateToken` (`edge-case-hunter`) — `low`: `RotateToken` is `internal` with a non-nullable `string` parameter under `TreatWarningsAsErrors`, and its sole caller passes `ProfileTokenInput.ReadAsync`; fixing it adds a guard for an unreached state.
- `ReadRedirectedAsync` ignores caller cancellation while blocked on stdin and omits `leaveOpen: true` (`blind-hunter`) — `low`: CLI cancellation timeout (`130`/`143`) is documented at `README.md:656`, `ConsoleStream.Dispose` does not close fd 0, and making synchronous stdin reads cancellable adds orphaned-thread or platform-specific complexity.
- `ReadKeysAsync` truncates multi-line pastes and leaves unread terminal input (`blind-hunter`) — `low`: shell spill was disproved in the 2026-11-29 PTY probe and bracketed paste is never enabled; refusing multi-line pastes requires a new pending-key guard.
- `IsNonTextKey` omits rare modified non-text keys such as `Alt+Enter` or `Ctrl+Pause` (`blind-hunter`) — `low`: unlikely in everyday token entry, fails safely without modifying the profile, and expanding the allowlist adds branches for untested terminal chords.
- Inconsistent argument-validation order on `add` and inherited `EVENTSTORE_*` env interference (`blind-hunter`) — `low`: `add` conflict precedence was already rejected on 2026-11-29 (`spec-5-16:126`), and `ResolvePresentation` validating inherited `EVENTSTORE_*` variables is intentional documented behavior (`README.md:407`).
- `ProfileFileTransaction` uses `Thread.Sleep(25)`, creates `.lock` before `update(read())`, and leaves `File.Delete` unguarded in `finally` (`blind-hunter`) — `low`: acquiring `.lock` before `read()`/`update()` is required for transaction consistency (`false`); the 25 ms retry delay and `finally` `File.Delete` failure are negligible/unlikely and add guards.
- `ProfileStore.Remove`, `Use`, and `SetField` do not forward `CancellationToken` (`blind-hunter`) — `low`: pre-existing outside Story 5.16 scope, rare lock contention, and fixing it adds new overloads/parameters.
- Token syntax differs between `--token`/`EVENTSTORE_TOKEN` and `--token-input`, and `RotateToken` allows URL-less profiles (`blind-hunter`) — `low`: URL-less profiles were rejected on 2026-11-29 (`spec-5-16:129`), and `--token`/environment validation is pre-existing where adding a guard risks breaking legacy inputs.
- `HostFactory` leaves `AllowAutoRedirect = true` and lacks a redundant loopback check (`blind-hunter`) — `low`: `CreateHost` is private behind `SettingsResolver.RequiresHttps` (`false`), .NET `SocketsHttpHandler` strips `Authorization` on any host/port/scheme change, and `AllowAutoRedirect` is the pre-existing default across HTTPS too.
- Missing coverage for env-source HTTPS branch, MCP proxy bypass, inactive-profile rotation, and macOS PTY (`blind-hunter`) — `false`: `SettingsResolver.cs:98` has no env-specific branch, both heads share `HostFactory.cs:75` (rejected on 2026-11-28), inactive-profile rotation is already tested at `profile-token-terminal.py:97`, and macOS PTY cannot be validated on Linux.
- Internal `onLockRetry` constructor seam and `StdioHost/Program.cs:31` `profilePath!` (`blind-hunter`) — `false`: the internal seam exposes no public API and enables deterministic lock-cancellation testing with no named harm; `McpStdioProcessTests.Start` always sets `MCPCLI_STDIO_PROFILE_PATH` and `ProfileStore(string?)` handles `null`.

### Code review, 2026-11-29 (pass 4)

Scope: code-only `5a0922ba` + `20d7a4e2` + `e7373c29` + `1de1218f` (`src/`, `tests/`, `README.md`; 16 unique files, 2,854 diff lines). Four layers returned (`acceptance-auditor`: 0, `verification-gap`: 0, `edge-case-hunter`: 1, `blind-hunter`: 12). Locations are at HEAD `ebfc01b0`.

- [x] [Review][Patch] Clarify that a token source is optional on `config profile add`: change `"Supply one token source when adding a profile."` to `"Supply at most one token source when adding a profile."` (`blind-hunter`, low) [`README.md:692`]

Rejected:

- `ProfileTokenInput.ReadAsync` does not check `cancellationToken` before mode checks or prompt output (`edge-case-hunter`) — `low`: requires cancellation in the sub-millisecond window between startup and `ReadAsync` (unlikely in everyday use), and fixing it adds a guard and console-mocking test surface.
- Conflicting `--token` and `--token-input` on `config profile add` checked after `ResolvePresentation` (`blind-hunter`) — `low`: both paths refuse safely with exit 2 without writing, `README.md:624` documents the exact early-refusal list for `add` vs. `rotate-token`, and reordering alters documented precedence (previously rejected in passes 2 and 3).
- `ProfileTokenInput.ReadRedirectedAsync` does not catch `IOException` (`blind-hunter`) — `low`: normal pipe close returns EOF and `configuration_invalid`; an OS-level stdin `IOException` is rare in everyday use, already fails safely as sanitized `internal_error` without modifying the profile, and converting it adds a catch branch and new message.
- `ProfileTokenInput.ReadRedirectedAsync` decodes 1024-byte `StreamReader` chunks eagerly (`blind-hunter`) — `low`: simultaneous invalid UTF-8 and visible-ASCII/length violations in the same chunk are unlikely in everyday use, both fail with exit 2 `configuration_invalid` without leaking or writing, and incremental byte decoding adds complexity.
- `ProfileTokenInput.ReadTerminalAsync` `finally` can mask `InvalidDataException` and omits `cancellationToken` on stderr writes (`blind-hunter`) — `low`: line 102 already preserves `OperationCanceledException`; masking an `InvalidDataException` with the terminal-I/O `InvalidDataException` requires a simultaneous `finally` failure (still exit 2 `configuration_invalid` with untouched profile), `Console.Error` sync writes do not cancel blocked writes, and tracking prompt state adds branches.
- `ProfileTokenInput.ReadKeysAsync` trailing paste bytes and incomplete `IsNonTextKey` filter (`blind-hunter`) — `low`: shell spill was already disproved by the 2026-11-29 PTY probe (`spec-5-16:133`), unmodified non-text keys are already ignored by `key.Key != 0 && key.Modifiers == 0`, and handling rare modified non-text keys or multi-line pastes adds untested branches/guards.
- Token syntax/length rules not enforced for `--token`, `EVENTSTORE_TOKEN`, `ProfileStore.Add`, or `RotateToken` (`blind-hunter`) — `low`: `--token`/environment validation is pre-existing outside Story 5.16's `--token-input` scope where stricter guards risk breaking legacy inputs, and internal `RotateToken` receives `ProfileTokenInput.ReadAsync` output (previously rejected in pass 3).
- `ProfileStore.ValidateRotation`/`RotateToken` allow storing a token on a URL-less profile (`blind-hunter`) — `low`: `config profile add` requires `--url`, so URL-less profiles only arise from hand-editing or direct API use and their token can never reach a Gateway; adding a refusal adds a guard for an unreached CLI state (previously rejected in passes 2 and 3).
- `ProfileFileTransaction.AcquireLock` uses `Thread.Sleep(25)` and `DateTime.UtcNow`, and `Remove`/`Use`/`SetField` omit `CancellationToken` (`blind-hunter`) — `low`: 25 ms sleep latency and 10 s wall-clock drift are negligible, and `Remove`/`Use`/`SetField` are pre-existing outside Story 5.16 scope where adding cancellation overloads adds API/code surface (previously rejected in pass 3).
- `HostFactory.CreateHost` overwrites primary handler, keeps `AllowAutoRedirect`, and lacks MCP/IPv6 proxy tests (`blind-hunter`) — `false`: `AddEventStoreGatewayClient` (`EventStoreServiceCollectionExtensions.cs:32-55`) configures no primary handler to overwrite, .NET `SocketsHttpHandler` strips `Authorization` on cross-origin redirects, and both heads share `HostFactory.cs:72-76` where `UseProxy = false` checks only `Scheme == "http"`.
- Missing test coverage for env HTTPS, uppercase `HTTP://`, legacy `list`, stdin `add`, concurrent rotation, and `rotate-token --help` (`blind-hunter`) — `false`: `SettingsResolver.cs:98` has no env-specific branch, `Uri` normalizes scheme casing, `add` and `rotate-token` share `ProfileTokenInput.ReadAsync`, `ProfileStoreTests:15` covers concurrent URL change, and Verification Gap Reviewer independently confirmed zero verification gaps.
- Pseudoterminal and signal-cancellation test gaps (`blind-hunter`) — `false`: macOS PTY cannot be verified on Linux, test tokens (~25 bytes) cannot fill the PTY buffer, empty/over-limit/cancel keys are covered in `ProfileTokenInputTests.cs:58-93`, PTY disconnect exercises the terminal `IOException` catch, and lock cancellation intentionally uses the deterministic retry hook (independent SIGINT probe recorded at `spec-5-16:64`).

## Migrated v6 epic acceptance and intent

Epic requirement trace: R5 (FR-13), R10 (FR-18), R14 (NFR-5).

As an operator, I need to enter or rotate a token privately through the CLI and send it only to an appropriate Gateway. McpCli owns the CLI, shared settings and operator guide. This follows the Story 2.3 credential deferral.

- Provide an explicit token-input mode for profile creation and rotation, with a non-echoing terminal prompt and an opt-in stdin path for automation. Keep token bytes out of arguments, stdout, stderr and diagnostics on this path. Use the existing locked private-file transaction, preserve unrelated settings on rotation, and prevent conflicting token sources. Ordinary commands and MCP stdio must keep control of their input.
- Require HTTPS for a bearer token sent to a non-loopback Gateway. Validate the effective URL/token pair for both heads before transport and reject unsafe stored combinations on profile mutation. Cover HTTPS, remote HTTP rejection with zero requests, and the documented private loopback port-forward. Preserve the existing URL/token source-pairing rule.
- Replace the README procedures that put the token in a process argument or edit the private file externally. Exercise both new entry paths with a synthetic token, including cancellation or empty input, and verify the original profile and its permissions survive a failed rotation.
