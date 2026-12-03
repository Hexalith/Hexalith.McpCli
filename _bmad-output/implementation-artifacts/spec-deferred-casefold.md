---
title: 'Qualify missing profile output reservations on case-folding Linux filesystems'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The Story 5.23 deferred finding asks whether an absent output name can alias a protected profile or transaction filename on a case-folding Linux filesystem.

**Approach:** Qualify lookup on a real privately tested Linux-visible case-folding filesystem. If confirmed, protect the reserved names before any write or mutation and keep ordinary output usable. Test profile, lock and temporary names under the relevant lookup conditions.

</frozen-after-approval>

## Implementation Notes

- On Linux, compare missing-candidate profile, lock, and temporary leaves with ordinal case-insensitive matching only when the parent directories have the same filesystem identity. The early leaf check reserves those spellings before link resolution or target inspection, including a distinct pre-existing case variant on a case-sensitive Linux mount. The full-path and existing-file identity comparisons stay unchanged. These checks do not claim to implement every filesystem's Unicode alias rules.
- On a private WSL scratch directory on the 9p mount, two ASCII case spellings of a harmless probe shared file identity. The focused CLI contract regression passed both there and on native Linux temp storage. It checks full stdout failure documents, empty stderr, no store entries, and successful unrelated output. The positive controls compare complete file output to the same invocation on stdout. The all-result-verb case-variant matrix checks both temporary spellings remain absent.
- `run-with-temp dotnet build tests/Hexalith.McpCli.Cli.Tests/Hexalith.McpCli.Cli.Tests.csproj --configuration Release --no-restore -warnaserror` passed with zero warnings and errors. Before the review-only test refinements, `run-with-temp dotnet test tests/Hexalith.McpCli.Cli.Tests --no-build --configuration Release` passed 954 tests with 23 skips for platform or capability requirements. The focused test failed at its direct no-write assertion when the Linux leaf guard was removed in a disposable copy.

Exact WSL control and regression command, run together under the same disposable root:

```bash
TMPDIR=/mnt/c/temp run-with-temp bash -eu -o pipefail -c '
findmnt -T "$TMPDIR" -n -o FSTYPE,TARGET
printf "%s\n" note > "$TMPDIR/CaseFoldProbe"
test "$TMPDIR/CaseFoldProbe" -ef "$TMPDIR/casefoldprobe"
rm -- "$TMPDIR/CaseFoldProbe"
test ! -e "$TMPDIR/casefoldprobe"
dotnet tests/Hexalith.McpCli.Cli.Tests/bin/Release/net11.0/Hexalith.McpCli.Cli.Tests.dll -method "*LinuxMissingProfileTransactionCaseVariantsAreReservedAsync"'
```

The mount was `9p /mnt/c`, the identity and removal checks passed, and the focused regression passed with no skips.

## Review Triage Log

- Medium, patched: document the exact same-directory ordinal case reservation, including known conservative refusal of pre-existing distinct case variants. Qualify ASCII folding on 9p without claiming every Unicode lookup equivalence.
- Medium, patched: the result-verb matrix checks both canonical and actual case-variant names remain absent, and both ordinary output controls are checked against the expected modules result.
- Medium, verified: the 9p command binds the control and contract test to the same private temporary root, and the spec records the exact selector and device/inode check.
