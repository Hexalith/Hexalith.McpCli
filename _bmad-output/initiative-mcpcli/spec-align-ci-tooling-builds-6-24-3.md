---
title: Align CI tooling and proprietary-surface census with Hexalith.Builds v6.24.3
source: Maintainer request to align Aspire CLI/runtime pin (17.0.1 -> 17.0.2), Builds v6.24.3 source overrides/AppHost SDK, and proprietary-surface census amendment 1.0.36
references:
  - _bmad-output/initiative-mcpcli/initiative-mcpcli.md
  - tools/live-topology/README.md
  - tools/proprietary-surfaces/v1/README.md
  - references/Hexalith.Builds/Github/lib/ci_environment.py
  - references/Hexalith.Builds/Props/Directory.Packages.props
---

# Align CI Tooling and Proprietary-Surface Census with Hexalith.Builds v6.24.3

## Intent & Invariants

Align the repository's live-topology runtime profile, root source package overrides, test AppHost SDK pin, and proprietary-surface census policy chain with the already-delivered `references/Hexalith.Builds@f2b7186a` (v6.24.3) and commit `0dc468b0` dependency updates. Restores agreement across `custom-linux-conformance` (census) and `custom-linux-live` (Aspire 17.0.2 + root package validation) without weakening any enforcement guard.

### Invariants

- **INV-1:** The repository shall keep `tools/proprietary-surfaces/v1/baseline.json`, `legacy-receipts.json`, and amendments `1.0.1` through `1.0.35` (including their approval receipts) byte-identical.
- **INV-2:** The repository shall keep historical live-topology artifacts (`tools/live-topology/binaries.json`, `native-runtime.json`, and historical `v1/modules` vectors/plans) byte-identical.
- **INV-3:** The change shall leave production source under `src/`, `Hexalith.CiCd`-owned workflow/config files, and all `references/` submodules unmodified.
- **INV-4:** The live-topology and proprietary-surface census gates shall not weaken refusal checks, admit unapproved proprietary surfaces, or suppress dependency audits or compiler warnings.

### Out of scope

- Modifying `Hexalith.EventStore`, `Hexalith.Tenants`, `Hexalith.Parties`, `Hexalith.Projects`, or `Hexalith.Platform` native cohort versions or `tools/dependency-policy.json` (already aligned in `0dc468b0`).
- Changing Dapr CLI (`1.19.1`), `daprd` (`1.19.3`), managed runtime (`11.0.1`), or historical `17.0.0` qualification records in documentation.
- Running full Docker/Dapr/Aspire live-topology acceptance on this host (reserved for hosted `custom-linux-live` CI).

### Must not change

- Existing census scanner rules and refusal semantics.
- Existing `Hexalith.Builds` v6.24.3 pin (`f2b7186a7c9e95a74236320d12aa7ef2db4b38e5`) and `Hexalith.EventStore` pin (`c5ff8cf3716492902290dd5b26324189b022799f`).
- Any unrelated tests, CLI/MCP behavior, or production package closure.

## Requirements

### Live-Topology Aspire 17.0.2 & Builds v6.24.3 Alignment

- **REQ-01:** WHEN the live-topology runtime profile loader reads the current runtime profile, the live-topology tooling shall require profile `current-sdk51-aspire1702-dapr1193` with Aspire CLI `17.0.2`, archive URL `https://github.com/microsoft/aspire/releases/download/v17.0.2/aspire-cli-linux-x64-17.0.2.tar.gz`, archive SHA-256 `ca97426d5fee28fa866e4a9f5d262edbc097fc0abcbcb67692764432d706ea81`, and executable SHA-256 `e59a6c9629ee0a3a1a35375c1df873b437b05cf17bbf4b7b77b31c9ff2d1461e`, while preserving Dapr CLI `1.19.1`, `daprd` `1.19.3`, and managed runtime `11.0.1`.
- **REQ-02:** IF the installed Aspire CLI version differs from `17.0.2`, or the runtime profile identifier, archive URL, archive SHA-256, or executable SHA-256 differs from the pinned `17.0.2` values, THEN live-topology preparation and runtime validation shall fail before any source build or live run and report the exact `17.0.2` requirement or mismatch.
- **REQ-03:** WHEN live-topology preparation or execution validates unconditional root `PackageVersion` overrides from `Directory.Build.props`, the live-topology tooling shall accept the exact Builds v6.24.3 root selection including `Microsoft.Extensions.AI.Abstractions` `11.1.0` (`Include`) and emit that version into generated private source overlays and post-import targets.
- **REQ-04:** IF `Directory.Build.props` alters, omits, duplicates, adds, or conditionally guards any root `PackageVersion` override relative to the closed Builds v6.24.3 selection, THEN live-topology preparation and execution shall fail with `ValueError` before source builds or live execution.
- **REQ-05:** WHEN the test AppHost project restores and builds against the pinned Builds v6.24.3 catalog, the AppHost project shall use `Aspire.AppHost.Sdk` `17.0.2` matching `HexalithAspireAppHostSdkVersion` and restore/build cleanly under Release `-warnaserror`.
- **REQ-06:** WHERE live-topology documentation states current Aspire CLI and `Aspire.AppHost.Sdk` prerequisites, the documentation shall state `17.0.2` consistently while leaving historical `17.0.0` qualification records untouched.

### Proprietary-Surface Census Amendment `1.0.36`

- **REQ-07:** WHEN the proprietary-surface census loads its policy chain, the chain shall append amendment `1.0.36` and its v2 approval receipt (`mcpcli-census-amendment-approval/v2`) chained from `1.0.35`, binding the 8 `references/Hexalith.Builds@f2b7186a7c9e95a74236320d12aa7ef2db4b38e5` exact-file exclusions and renewing the 3 `references/Hexalith.EventStore@c5ff8cf3716492902290dd5b26324189b022799f` compilation-closure allowances (`Hexalith.EventStore.DurableTaskLookupHost`, `Hexalith.EventStore.RuntimeIdentityProbe`, `ProductionProfileBridge`) with their updated `../Hexalith.Builds/Props/Directory.Packages.props` digests and unchanged signals.
- **REQ-08:** IF any of the 8 `Hexalith.Builds` excluded files or any source member of the 3 `Hexalith.EventStore` compilation closures drifts in bytes, path membership, or source revision, THEN the census checker shall exit `1` and report the exact drift rule or rejected surface.
- **REQ-09:** WHEN the proprietary-surface census runs against all 18 committed direct references at `HEAD`, the checker shall exit `0` with zero errors, zero rejected surfaces, zero stale allowances, and a concise `1.0.36` continuation summary recorded in the census documentation.

### Pinned Values & Census Delta Summary

| Item | Previous | Target (`Builds v6.24.3`) |
| --- | --- | --- |
| Live-topology runtime profile | `current-sdk51-aspire1701-dapr1193` | `current-sdk51-aspire1702-dapr1193` |
| Aspire CLI & AppHost SDK version | `17.0.1` | `17.0.2` |
| Aspire CLI Linux x64 archive SHA-256 | `4ac8848f...0dc3d7` | `ca97426d5fee28fa866e4a9f5d262edbc097fc0abcbcb67692764432d706ea81` |
| Aspire CLI Linux x64 binary SHA-256 | `f4ab282c...7d5171` | `e59a6c9629ee0a3a1a35375c1df873b437b05cf17bbf4b7b77b31c9ff2d1461e` |
| Root `Microsoft.Extensions.AI.Abstractions` override | `11.0.0` (stale in `ci.py`/`test_ci.py`) | `11.1.0` (matches `Directory.Build.props`) |
| `Hexalith.Builds@f2b7186a` exact-file exclusions | 8 entries at `82ffd849` | 7 byte-identical renewals + refreshed `Tools/package-version-audit.json` (`schemaVersion: 2`, 339 IDs, `+0/-0`, `f4318f0a...`) |
| `Hexalith.EventStore@c5ff8cf3` compilation closures | 3 allowances referencing `82ffd849` catalog (`d624c986...`) | 3 renewed allowances referencing `f2b7186a` catalog (`6b3b001d...`), unchanged paths & signals |

## Verification

- **REQ-01, REQ-02, REQ-03, REQ-04, INV-2:** Run the live-topology Python unit suite (`python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'`, covering `test_ci.py`, `test_current_runtime_profile.py`, and preflight checks), the real MSBuild evaluation suite (`python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py`), and a direct check that `ci.source_package_versions` accepts the repository's live `Directory.Build.props` and `ci.current_runtime_profile()` validates `runtime-profile-current.json` and matches local `aspire` `17.0.2` binary bytes (when present).
- **REQ-05, INV-3, INV-4:** Run `dotnet restore Hexalith.McpCli.slnx`, `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror`, `dotnet restore tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj && dotnet build tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj --no-restore --configuration Release -warnaserror`, and `python3 tools/live-topology/run-vectors.py --output <temp> --preflight-only`. Verify `Hexalith.McpCli.AppHost` restores `Aspire.Hosting*` `17.0.2` cleanly and run `python3 references/Hexalith.Builds/check.py` (which verifies CI/CD ownership guards, Release build, and all 6 ordinary unit test projects).
- **REQ-06:** Inspect `tools/live-topology/README.md` diff and grep for stray `17.0.1` / `1701` references outside historical files.
- **REQ-07, REQ-08, REQ-09, INV-1, INV-4:** Run `python3 -m unittest discover -v -s tools/proprietary-surfaces/v1 -p 'test_*.py'` and `python3 tools/proprietary-surfaces/v1/check.py --output <temp>/census.json`, verifying exit `0`, zero `errors`, zero non-approved `surfaces`, zero `stale`, and `git diff` confirming zero changes to prior amendments `1.0.1`–`1.0.35`, `baseline.json`, or `legacy-receipts.json`. Run `scripts/scan-evidence-secrets.py` if any evidence output is retained.
- **CI-reserved live boundary (recorded as `NOT VERIFIED` locally):** Full `custom-linux-live` Docker/Dapr/Aspire end-to-end execution against hosted runner environment.
