---
title: 'Protect profile credential entry and transport'
type: 'feature'
created: '2026-11-25'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
context: []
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
