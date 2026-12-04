# AI Assistant Instructions

This is a location-independent baseline. Its normalized text is intentionally
shared by Codex, Claude, Cursor, and GitHub Copilot entry points in the
superproject and its root-declared submodules. It contains shared safeguards
only; repository documentation and configuration remain authoritative for
repository-specific rules.

## Required Hexalith LLM Baseline

Before working in a Hexalith repository, locate, read, and follow
`hexalith-llm-instructions.md`.

- If the current repository contains that file at its root, read that copy.
- Otherwise, use `git rev-parse --show-superproject-working-tree` to locate an
  enclosing superproject. When it returns no path, use the current repository
  root as the workspace. Then read
  `<workspace>/references/Hexalith.AI.Tools/hexalith-llm-instructions.md`.
- Before using that workspace copy, confirm its root `.gitmodules` declares
  `references/Hexalith.AI.Tools` as a root submodule.
- Do not initialize or update a nested submodule to locate this file. If no
  permitted location exists, stop and report the missing baseline as a blocker.

## Working in a Repository

- Work from the repository that owns the change.
- Before changing code, configuration, data, or documentation, inspect the
  relevant tracked repository guidance and configuration, including build files,
  `.editorconfig`, `.gitattributes`, tests, and architecture documentation.
- Preserve user changes. Do not revert, overwrite, clean, stage, commit, push,
  branch, or update dependencies unless the task explicitly requires it.
- Validate changes with the narrowest relevant checks and report any blocker
  with the exact command and result.

## Agent Skills

- A repository-local agent skill is a `SKILL.md` manifest and its supporting
  files.
- Never discover, load, or execute an agent skill located in a repository's
  `references/` directory. This restriction does not prevent reading ordinary
  source files or documentation in that directory when the task requires it.
- If a requested skill is available only from `references/`, explain that it is
  unavailable and use an allowed alternative.

## Git and Submodules

- Before Git work, inspect the current repository's branch, working tree,
  remotes, and recent history.
- Any commit message an assistant creates, suggests, or uses, including Claude,
  Codex, Cursor, GitHub Copilot, and supported Visual Studio Copilot commit-message
  generation, must follow Conventional Commits and satisfy both the owning
  repository's effective commitlint policy and its tracked Git guidance.
- Before presenting or using a message, an assistant capable of running repository tooling must validate the exact full candidate with the owning repository's pinned commitlint CLI and preserve successful validation evidence.
  If validation rejects the candidate, report the rule violations, revise the message, and revalidate it; if the validator cannot run, report the exact command and blocker and do not present or use the candidate until validation succeeds. Never bypass commit validation.
- When repository instructions are enabled, Visual Studio 2026 version 18.6 and later reads `.github/copilot-instructions.md`; older, disabled, or unsupported cases are not controlled by this file.
  These instructions guide generation but cannot execute commitlint or guarantee compliance; the installed commit-message hook and blocking CI commitlint gate remain enforcement layers.
- In an umbrella workspace, initialize or update only dependencies declared by
  the top-level workspace `.gitmodules` file.
- Never initialize or update a submodule's nested submodules unless the user
  explicitly requests that nested work. Never use recursive or remote submodule
  updates by default.
- If nested submodules were initialized accidentally, deinitialize them before
  continuing.

## Shared Entry Points

- Keep `AGENTS.md`, `CLAUDE.md`, and `.github/copilot-instructions.md`
  synchronized as normalized text when intentionally updating this shared
  baseline.
- Keep repository-specific instructions in repository documentation or
  configuration, not in these universal entry points.

<!-- bmad:context -->
<!-- Verified 2026-12-04 against a55643b8e903be076fb25f31823d35f9375fedcd. Managed by bmad-project-context; edits inside this block are replaced on refresh. Keep anything you want preserved outside the markers. -->

## Hexalith.McpCli

One generic MCP server and one thin CLI, both driven by a catalog of commands and queries discovered from decorated `*.Contracts` assemblies (reconciled with Gateway routing catalog metadata when connected) and submitted through the EventStore gateway client. .NET 11 targets with SDK 11.0.100 minimum, ModelContextProtocol 2.4.0, System.CommandLine 3.0.0, xUnit v3; package versions use the central catalog in `references/Hexalith.Builds/Props/Directory.Packages.props`, with EventStore, Projects, McpCli, Parties, PartiesAspire, and Tenants pins set first in root `Directory.Build.props`. Planning (brief, PRD, architecture spine, epics) lives in `_bmad-output/planning-artifacts/`; story specs and the deferred-work ledger in `_bmad-output/implementation-artifacts/`.

## Policy

- Stay simple, pragmatic, and infrastructure-agnostic: keep production `src/` on the EventStore Gateway client boundary and rely on DAPR abstractions in platform/test layers rather than coupling to backing infrastructure. Never re-implement features already owned by other Hexalith modules (`EventStore`, `Memories`, `FrontComposer`, etc.); reuse them or execute through the Gateway. Consult official DAPR documentation (`https://docs.dapr.io/`) and Microsoft Learn (`https://learn.microsoft.com/`) rather than guessing platform APIs.
- Dependency allowlist: `tools/dependency-policy.json` (approved production packages, the exact restored closure, enrolled modules, and separate `testPackages` allowances), enforced by `DependencyPolicyTests` in `tests/Hexalith.McpCli.Manifest.Tests`. Never reference another module's aggregate, projection, handler, client, or server project or package from production `src/`. Test projects may reference approved packages and repository-owned projects. The test AppHost uses published server-free Aspire helpers, and the integration fixture has a separately reviewed package closure. At runtime the AppHost can launch the Tenants checkout with `AddProject`. The qualified native lane launches prepared Gateway, Tenants, Parties and Projects resources. The source cohort and fixture preparation in `tools/live-topology/` are test-only composition and may identify the qualified owner repositories. Keep vector selection and invocation generic. These launches add no sibling MSBuild `ProjectReference`.
- Zero module-specific implementation in production `src/`. Test-only composition in `tests/Hexalith.McpCli.AppHost` and assertions in `tests/Hexalith.McpCli.Integration.Tests` may name EventStore, Tenants, Parties, and Projects. Keep the runners in `tools/live-topology/` generic; change module behavior upstream.
- Enrollment requires a versionless `PackageReference` marked `HexalithContracts="true"` in `src/Hexalith.McpCli/Hexalith.McpCli.csproj`, its exact version under `modules` in `tools/dependency-policy.json`, a release inventory at `tools/inventory-coverage/v1/<module>-approved.json`, and vectors that cover every Operation Shape, with `tools/conformance-vectors/v1/current/modules/<PackageId>/approval.json` binding only the inventory and vector hashes (a top-level `artifactHash` fails; restored-package integrity binds the artifact). The original `v1/modules`, `plans`, `native-runtime.json` and gateway provenance remain historical; the current cohort has separate vectors, plans, native selection and provenance. Only `tests/Hexalith.McpCli.Core.Tests/OperationShape.cs` derives a shape; Python treats its key as opaque. An uncovered shape, duplicate or stale vector fails; a version difference or an operation no inventory row mentions is reported (`reported: …` on stderr and a `reported` array), never failed. Each declared Operation kind needs at least one approved vector with a hash-bound companion plan in `tools/live-topology/plans-current/`; a vector without a plan is loopback-only and a plan without a vector fails. Decoration is the owner's consent to expose an operation without human confirmation; never enforce it with name heuristics. Follow README "Gateway boundary" and the inventory/vector tool READMEs for approval, the new-enrollment live Command scenario and v1 scope-count updates; never pin a shape or module count in gate code.
- Connected discovery and execution gate through fresh `GET /api/v1/routing/catalog` (closed schema v3, 4 MiB cap): whenever a gateway is bound, discovery (`modules`/`operations`/`describe` and MCP equivalents) and every `send`/`query` fetch uncached catalog metadata and fail closed with zero offline fallback (`unauthorized`, `gateway_unavailable`, `invalid_metadata`, `not_served`, `eligibility_denied`, `digest_mismatch`). Unbound runs stay offline with zero network calls and mark operations `executable: false, nonExecutableReason: "offline"`.
- Tenant comes from the envelope, never from payload: an operation's exact declared `PlatformScope` first, else the Module's exact `FixedTenant`, else the canonical public session/per-call tenant. A platform scope cannot coexist with `FixedTenant`; any per-call value must exactly match either declaration, and the session tenant is ignored for that operation. For variable-scope operations, reject non-ASCII session and MCP per-call tenant input before lowercasing. Lowercase the accepted input invariantly without trimming before selection and override comparison. Apply the same ASCII-before-lowercasing order when validating profile tenant writes. A differing per-call tenant replaces a configured session only under `allow-tenant-override`; with no session, use the canonicalized per-call value. Refuse public variable-scope `system`. Never accept caller-supplied `actor` or `surface` (CLI flags, env vars, profile fields, or MCP arguments); derive `ActorProperty` solely from the authenticated compact JWS bearer token's `sub` claim (fail closed with `unauthorized` on opaque tokens or `alg: none`). Future HTTP transport requires token exchange and authenticated actor/origin attestation; never forward inbound bearer tokens or trust caller-supplied identity headers (PRD §8.2, AD-22, AD-23).
- Every ULID the tool accepts (correlation and idempotency keys, ULID-kind aggregate and marked identifiers, `Ulid` properties) must be canonical uppercase: check with `OperationExecutor.IsCanonicalUlid` (schemas: `SchemaDeriver.UlidPattern`), never bare `Ulid.TryParse` (it accepts lowercase and O/I/L/U; this overrides the shared baseline's `Ulid.TryParse` rule), never `Guid.TryParse`. Payload identifiers follow the Module's declared Identifier Kind (`Ulid` or `String`), never a name suffix.
- PRD §8.2 defers shared HTTP transport to the next release and legacy server/CLI deletion to the per-module migration. V1 defers Query correlation IDs and extensions, generic Query arguments for search, filters, ordering, freshness and entity scoping beyond `entityId`, and Gateway Command status lookup. Module-defined Payload fields can express these semantics when FR-21 evidence establishes the corresponding handler behavior.
- §8.2 also parks Contracts plug-in loading, typed per-operation tools, generated per-operation CLI subcommands, shell completion, executor retries, event stream reading, and MCP resources and prompts.
- PRD §8.3 puts EventStore infrastructure administration in the successor migration and excludes operating an OAuth or identity server from v1 and the next release. McpCli executes Module operations exclusively through the Gateway. Direct Module REST and Dapr calls fall outside its contract.
- `references/` holds read-only submodules of sibling repos; change them upstream, never here.
- `AGENTS.md`, `CLAUDE.md`, and `.github/copilot-instructions.md` must stay byte-identical; edit `AGENTS.md`, copy it to the other two, and run `scripts/check-agent-instructions-sync.sh`.

## Where things are

- EventStore gateway client and envelopes: `references/Hexalith.EventStore/src/Hexalith.EventStore.Client/` and `references/Hexalith.EventStore/src/Hexalith.EventStore.Contracts/Commands/` plus `Queries/`. That checkout can be newer than the compiled package (`HexalithEventStoreVersion` is pinned in root `Directory.Build.props` before the Builds import); confirm a member exists in the effective restored version before using it.
- MCP tools are registered in `src/Hexalith.McpCli.Mcp`, which has no `Program.cs`; the stdio host is `hexalith mcp --transport stdio` (`src/Hexalith.McpCli/Hosting/HostFactory.cs`).
- Connected catalog client and execution gating: `src/Hexalith.McpCli.Core/Catalog/GatewayCatalogMetadataClient.cs` and `src/Hexalith.McpCli.Core/Catalog/ExecutionAvailability.cs`; actor `sub` extraction: `src/Hexalith.McpCli.Core/Execution/JwtSubjectExtractor.cs`.
- Product CI orchestration (packages, proprietary-surface census, conformance, platform parity): `scripts/product_ci.py` (invoked by `.github/actions/*/action.yml`).

## Running and verifying

- Restore needs `references/Hexalith.Builds` checked out; it supplies the central package catalog, and without it restore fails with NU1010. Root `Directory.Build.props` sets the module version pins before importing that catalog. This repository validates locally with the same packaged dependencies and Release settings as CI, overriding the shared baseline's local project-reference/Debug default: `dotnet restore Hexalith.McpCli.slnx`, then `dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror`.
- Run ordinary test projects one at a time: `dotnet test tests/<Project> --no-build --configuration Release` for Abstractions, Analyzers, Core, Manifest, Cli, and Mcp tests. Run times vary by machine and CI load.
- A new test project needs a name ending in `Tests` and an entry in `Hexalith.McpCli.slnx` (ordinary `IsTestProject=true` projects are auto-discovered by shared CI). Special exclusions such as `tests/Hexalith.McpCli.Integration.Tests` live in `.github/hexalith-ci.json` (`tests.exclude`, owned by `Hexalith.CiCd`) and run in `.github/actions/linux-live/action.yml` via `tools/live-topology/prepare-ci.sh`, `ci.py run-boundary`, and `ci.py run-remaining` (`run-ci.sh` is the standalone local hook).
- Live Integration.Tests require the private runtime and `tools/live-topology/run-isolated.py`. In the full live lane, `run-vectors.py` invokes the wrapper once per approved vector with a hash-bound companion plan. The active eight plans preserve per-kind coverage, the Tenants and Parties shapes, keyed update Commands, Tenants FR-20 audit/paging and Projects list. Approved vectors without a plan run only in loopback. CI seals the native catalog bundle once in `preparation.json`, and every AppHost verifies it before per-run composition. Workers use private temp directories. Linux defaults to two workers on four or more available CPUs, with `--max-workers 1` for a serial run. Follow `tools/live-topology/README.md` for prerequisites and deadlines. Keep these tests in the isolated Aspire tier.
- For non-live topology checks, restore/build the Integration.Tests project and install `tools/conformance-vectors/v1/requirements.txt`, then run `python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'` and `python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only`. Custom CI product checks also run `scripts/tests/` (`python3 -m unittest discover -v -s scripts/tests -p 'test_*.py'`), the cold Catalog benchmark, and `tools/proprietary-surfaces/v1/check.py` via `scripts/product_ci.py`. These checks do not start source services or establish full live acceptance.
- After the normal solution restore/Release build and installing `tools/conformance-vectors/v1/requirements.txt`, check enrollment with `dotnet tests/Hexalith.McpCli.Core.Tests/bin/Release/net11.0/Hexalith.McpCli.Core.Tests.dll -class Hexalith.McpCli.Core.Tests.EnrolledModuleCoverageTests` and `python3 tools/conformance-vectors/v1/check_enrolled.py --output /tmp/mcpcli-enrolled-evidence`. The coverage test checks release inventories and Operation Shape coverage; the Python gate verifies restored-artifact integrity, approved vectors, shape coverage and CLI/MCP replay. Use a task-owned evidence directory; see the tool READMEs for the full sequence and separate performance/live gates.
- Run a fresh `dotnet restore Hexalith.McpCli.slnx` before Manifest.Tests: `DependencyPolicyTests` compares `src/Hexalith.McpCli/obj/project.assets.json` with the current NuGet restore inputs before checking the pinned graph. After a `Hexalith.CiCd`-delivered `references/Hexalith.Builds` update lands, restore, run Manifest.Tests, and update every changed version in `tools/dependency-policy.json` in the same product fix.
- When Core validation, `Sample.Contracts`, or gateway wire output changes, also run CI's conformance gates: `bash tools/conformance-vectors/v1/run-sample-validation.sh Release` and `bash tools/conformance-vectors/v1/run-sample-loopback.sh` (Python `jsonschema==4.26.0`). The loopback builds its sample host from a private source copy with private build outputs and a private package cache.

## Conventions that differ from defaults

- Flat layout like the sibling modules: `src/Hexalith.McpCli.*` and `tests/Hexalith.McpCli.*.Tests`, not the nested `src/libraries/...` layout the shared instructions describe.
- The stdio MCP server reserves stdout for JSON-RPC. Startup errors go to stderr with exit 2. Once serving, request failures travel in the protocol. A serving-process fault writes `MCP server stopped unexpectedly.` to stderr and exits 2. `mcp` rejects `tokenSource: bearer-stdin`, `--format table`, and `--output`. Send logs to stderr and avoid `Console.WriteLine`.
- CLI results default to JSON on stdout. `--format table` produces tab-separated output for `modules`, `operations` and config displays. On success, `describe`, `send` and `query` emit JSON and write a format note to stderr when table output is requested. `--output` directs a result to the file, leaves stdout empty, and refuses paths aliasing the profile store, `.lock`, or `.tmp-*` files (including symlinks, hard links, and Linux case-folded names in the profile directory). Non-MCP failures emit one `{"error": …}` object on stdout with exit 2, even with `--output` or table format; caller cancellation exits 130 (timeout 143) with no error object. Exit 1 is reserved for `describe --lint` findings. See README "Output and exit codes" and `CliOutputContractTests`.
- Read-only mode and connected gating run through `ExecutionAvailability.EvaluateConnected` (`ReasonFor` is session-level only): discovery reports `executable`, `nonExecutableReason` (`offline`, `not_served`, `digest_mismatch`, `eligibility_denied`, `unknown_operation`, `read_only`), `servedEligibility`, and `contractDigestMatch`. Non-executable writes stay listed with `executable: false`, never filtered out; MCP stdio omits `send_command` in read-only mode.
- Each Command gets a generated message ID. Its correlation ID defaults to that message ID unless the caller supplies one. Only the caller can supply an idempotency key. It is optional unless the operation requires one.
- Profiles use v2 atomic schema (`ProfileSnapshot.CurrentVersion = 2`; retired v1 files fail with `configuration_invalid`) and default to `<user-profile>/.eventstore/mcpcli.json`. An explicit `ProfileStore` constructor file path wins; otherwise an absolute `MCPCLI_HOME` selects `<MCPCLI_HOME>/.eventstore/mcpcli.json` on each OS, and an unset override retains the default. Empty, whitespace-only, relative, control-character-containing or existing-file overrides fail safely as `configuration_invalid` without exposing the supplied path or falling back to the real home. Connection settings `(gateway, issuer, audience, tokenSource)` are atomic from one source (flags, env, or profile — never mixed); plaintext tokens are allowed only on loopback gateways (`loopback-token`), `bearer-stdin` is disallowed on MCP stdio and with `--payload -`, and `oidc` is schema-accepted but returns `configuration_invalid` until Slice 2. Both reads and writes enforce a 1 MiB UTF-8 size cap, atomicity, permissions/ACLs, link refusal, and admin-profile isolation. Never read the admin CLI's `profiles.json`.

## Known pitfalls

- Every new guard needs a test that fails when the guard is removed; assert the full error document and both stdout and stderr, not only the exit code. Reviews keep finding guards no test protects.
- Update `README.md` in the same change as any user-visible CLI or MCP behavior (options, error codes, precedence, output channels, exit codes), and check each new claim against the built CLI on every verb it covers.
- The shipped CLI and `tests/Hexalith.McpCli.ConformanceHost` default to the enrolled production Contracts packages (`ConformanceProduction=true`). For isolated-module or empty-catalog tests, inject fixture assemblies or an empty list through `CliRunner`'s `manifest` delegate AND pass an isolated `ProfileStore` plus env delegate (`_ => null`) so tests never read the host `~/.eventstore/mcpcli.json`. For the sample process host, use `tools/conformance-vectors/v1/run-sample-loopback.sh`, which restores and builds the private fixture with `-p:ConformanceProduction=false`.
- Tests that bind any gateway must serve `GET /api/v1/routing/catalog` (closed schema v3), supply a complete atomic v2 connection 4-tuple from one source, and provide a compact JWS bearer token with a `sub` claim for any command declaring `ActorProperty`; opaque tokens and partial gateway flags fail closed.
- For whole-string .NET `Regex` and `[GeneratedRegex]` validation, use `\z` to require the absolute end of input. A final `$` can match before a trailing newline. JSON Schema `pattern` uses ECMA-262 syntax. The exported ULID schema pairs `SchemaDeriver.UlidPattern` with a length of exactly 26.
- In `_bmad-output/implementation-artifacts/deferred-work.md`, grep before appending: a deferral already there goes only in the spec's `[Review][Defer]` row as "already tracked (`deferred-work.md:<line>`)", never as a reconfirmation entry. A spec row saying "defer after loopback" does not prove the entry exists; append it when the grep finds none.
- File new ledger entries under their source spec's heading, with a repo-relative `source_spec` and `path:line` anchors that match the current files.

<!-- /bmad:context -->
<!-- hexalith-cicd:begin -->
CI/CD is owned by Hexalith.CiCd.

Hexalith.CiCd owns `.github/workflows/**`, `.github/hexalith-ci.json`,
`.github/dependabot.yml`, the `references/Hexalith.Builds` gitlink and its
`.gitmodules` section, the delivered CI/CD instruction blocks in `AGENTS.md`,
`CLAUDE.md` and `.github/copilot-instructions.md`, and the required
`permissions.deny` entries in `.claude/settings.json`. Do not edit those owned
files or portions from a module. Propose policy changes in Hexalith.CiCd.
Preserve instructions, settings and submodule sections outside those portions.

At the repository root, the guard forbids release configuration
(`.releaserc*`, `release.config.*`) and commitlint configuration
(`commitlint.config.*`, `.commitlintrc*`). In the root `package.json` it forbids the
top-level `release` and `commitlint` keys and dependency entries for
`semantic-release`, `@semantic-release/*` and `@commitlint/*` under
`dependencies`, `devDependencies`, `optionalDependencies` and
`peerDependencies`. It also forbids commitlint lines in `.husky/commit-msg`
and files matching `**/Directory.Build.rsp` or `**/bmad-testarch-ci/**`
throughout the repository.

When CI fails, fix the product code, tests or dependencies. If the pipeline is
defective, report the failure and run link to Hexalith.CiCd without working
around it. Before every push, run `python3 references/Hexalith.Builds/check.py`
from the module root and require success. Do not disable or suppress dependency
audits, skip or filter out test projects, weaken checks, or add CI skip markers
(including `[skip ci]` variants) or `skip-checks` commit trailers. Do not write
tests that assert workflow YAML text.

Keep product gates: compilation, tests, security and dependency scans, commit
format and package publishing. Module-specific product checks belong in custom
actions enabled through Hexalith.CiCd. Checks of CI itself, agent tooling, story
evidence or workflow YAML do not belong in module CI. Releases follow the
centrally scheduled nightly process.

Start each product branch from current `main`: fetch `origin main` immediately
before creating the branch from `origin/main`. Do not reuse an older base that
predates delivered CI/CD changes. Use the restricted module credential. Report
permission refusals without switching credentials or broadening access.
GitHub permits PR Update branch with the restricted module credential even
when it imports changed workflows. Do not use it to import owned CI/CD changes.
Fetch current `main`, create a new product branch, and reapply only product
changes instead.

Launch Claude Code from the module root. The project-local `Edit` deny rules
protect the whole-owned workflow/config files and Builds subtree while keeping
reads available. File rules cannot target JSON keys or instruction marker
ranges: these instructions and the shared guard protect the owned portions of
settings, instruction files and `.gitmodules`. Never install these denies in
machine-wide settings or work around them through another tool.
<!-- hexalith-cicd:end -->
