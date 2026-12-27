# Disposable live topology runtime

Run the live Gateway smoke and semantic cases only through `run-isolated.py`. It creates fresh Linux
user, PID, network and mount namespaces, a private Redis, Dapr Sentry, placement
and scheduler, fresh mTLS credentials and disposable state. After checking all
four namespace identities, it sets `MCPCLI_ISOLATED_TOPOLOGY=1` for its child.
The integration fixture and live AppHost refuse execution without that sentinel;
non-launching AppHost preflight and composition inspection remain available.

Requirements: Linux amd64, Python 3.11.4 or later,
GNU or uutils coreutils `timeout`, `unshare`, `ip`, OpenSSL 3 (`libssl.so.3` and `libcrypto.so.3`),
zlib (`libz.so.1`) and zstd (`libzstd.so.1`) shared libraries,
Docker with a successful `docker info`, Aspire CLI 17.0.2 with its DCP and dashboard
bundle in `~/.aspire/bundle` (`AspireUseCliBundle=true` and Aspire.AppHost.Sdk 17.0.2, with Hosting packages selected by the pinned Builds catalog),
Dapr CLI 1.19.1 and runtime 1.19.3 at
`~/.dapr/bin/daprd`. User namespaces and network namespace creation must be
permitted. For direct wrapper runs, install Dapr independently without
initializing or changing a user environment. The canonical lane uses the exact public packages and qualified source selection
through the CI hooks below; ordinary source builds do not establish that profile.

From the repository root, create a new task-owned directory and extract the four
native binaries from digest-pinned official images. The bootstrap verifies each
SHA-256 in `binaries-current.json`, refuses existing destination directories, and removes
only its own never-started extraction containers by exact ID. Docker pulls have
a 300-second bound; create, copy and removal commands have separate bounds.
Both pulled images remain in the host Docker store; remove them when no longer
needed with `docker image rm daprio/dapr@sha256:06e325497e887fb2f410ac5f398dc8f48d54673a7a60d536ceaddf0fc56618fa redis@sha256:c35b83ce044bb6d148c484d36e059ad28e02d5714ba6731fb55b6421e2ed0ccf`.

If bootstrap fails, choose a fresh task-owned directory before retrying, for
example by rerunning `private_runtime="$(mktemp -d)/runtime"`. A failed destination
is deliberately non-reusable; bootstrap continues to refuse existing directories
and never overwrites their contents.

```sh
private_runtime="$(mktemp -d)/runtime"
timeout --signal=TERM --kill-after=20s 900 \
  python3 tools/live-topology/bootstrap-runtime.py "$private_runtime"
```

Low-level wrapper invocations also require the source/package-qualified native
profile and environment provided by `ci.py`; the bootstrap alone is insufficient.
`MCPCLI_ISOLATED_RUNTIME_DIR` must explicitly name the prepared directory; an
unset or empty value is refused before creating files. `-failSkips` makes a
skipped smoke fail with `FAIL_SKIP`, preserving the prerequisite diagnostic.

The wrapper records the command, both output channels, service diagnostics,
namespace identities and exit codes under `$private_runtime/runs/`. It enforces
a separate 900-second child deadline and stops only its own process groups.
Private signing keys are removed during cleanup and certificate contents are
withheld from result files. An outer process deadline remains mandatory because
the shared platform fixture's pre-existing file-lock wait precedes its startup
timeout. Never use a host Redis or user Dapr environment for this smoke.

These maintained tools are shared by later live-semantic and CI work. The
original qualified copies and receipts remain unchanged in the story 4.12
evidence directory. Non-live checks require the root-declared Builds checkout
and a restored, built production adapter. From the repository root, restore and
build the Integration.Tests project; this also builds its production
ConformanceHost dependency and provides the restore assets used by the Python
preflight tests. These checks run without starting source servers or Docker:

```sh
dotnet restore tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj
dotnet build tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj --no-restore --configuration Release -warnaserror
python3 -m pip install -r tools/conformance-vectors/v1/requirements.txt
python3 -m unittest discover -v -s tools/live-topology -p 'test_*.py'
```

The default Python suite checks the generated build props and targets as XML, dispatches unmodified CI fixture stubs in-process while keeping dedicated shell, `PATH`, venv, and `SIGTERM` checks on real subprocesses, and batches read-only Core validation calls. Measured locally on 2026-12-13, the default discovery suite dropped from 29m 04.88s (415 tests) / ~23–27m serial (424 tests) to **1m 44.29s** (104.11s, 431 tests, 0 skips) while staying outside `scripts/product_ci.py` Linux conformance.
Run the eight checks that evaluate those props and targets through the installed
.NET SDK separately from the repository root (measured 20.13s, 8 tests, 0 skips):

```sh
python3 -m unittest -v tools/live-topology/msbuild_evaluation_tests.py
```

## Complete semantic lane

After successful qualified preparation, `run-ci.sh` invokes `run-vectors.py`
with the inherited native profile and fresh package cache. It preflights the entire
production-enrolled set, runs the shared-head boundary in a fresh isolated process,
then launches one new isolated process per approved live vector and each post-vector
independent case (`projects-qualification` and `smoke`).
A failed early boundary stops before the vector sweep. Each case runs once.
The current live plans cover `tenants.update-tenant`, `tenants.get-tenant-audit`,
`tenants.list-tenants`, `tenants.get-tenant`, `parties.update-party`,
`parties.get-party`, `parties.list-parties` and `projects.list`, while
`independent-live-proofs-current.json` declaratively binds `projects.describe` to
the independent `projects-qualification` case so every declared Operation Shape across
Tenants, Parties and Projects has verified live coverage. The Tenants
audit and list plans exercise the FR-20 filters and paging. The Tenants and
Parties update plans create an aggregate, submit an update with a caller-supplied
canonical ULID idempotency key and read back the persisted change. The
[loopback gate](../conformance-vectors/v1/README.md) replays all 25 approved vectors.

The qualified CI hooks formally retain `--max-workers 1` (one full vector
topology at a time) on 4-vCPU / 16 GiB hosted `ubuntu-latest` runners to
protect five-host startup headroom and memory margin within the 360-second
fixture deadline. In the 2026-12-13 Spike 6 4-vCPU (`taskset -c 0-3`)
qualification across all eight companion plans, repeated `--max-workers 2`
sweeps passed with 100% pass rate, zero cleanup errors, distinct private
`TMPDIR`s, and zero concurrent namespace collisions, but run 1 breached the
`>= 25%` (`<= 270.0s`) five-host startup headroom bar (`277.2s` and `280.7s`,
`22.04%` min headroom). Although external load on the shared dev host also
spiked local `serial-w1` to `290.21s` (`19.39%` headroom) while quieter
`parallel-w2-run2` stayed at `193.3–228.2s` (`36.62%` min headroom), two
concurrent workers unconfoundedly doubled active sweep-tree RSS from
`5.44 GiB` (47 processes) to `10.54–10.67 GiB` (89 processes); combined with
tight startup margin under contention, that makes `--max-workers 2` unsafe on
16 GiB hosted runners ahead of Folders enrollment. Direct `run-vectors.py`
invocations default to two workers on Linux when at least four CPUs are
available and one elsewhere (`default_workers()` checks OS and CPU affinity
only and does not probe RAM; pass `--max-workers 1` on memory-constrained
16 GiB Linux hosts). Use `--max-workers` to set a positive diagnostic worker
limit. Each wrapper puts `TMPDIR`, `TEMP` and `TMP` in its own runtime
directory so fixture locks are private to that run. Use a short path for
`RUNNER_TEMP` when overriding it so that Aspire can create its Unix logging
socket in the case's temporary directory. All three independent cases keep
separate runtimes: `boundary` executes before the vector sweep, and
`projects-qualification` and `smoke` execute after it.

Use the bounded preparation/execution hooks
below; direct default/native launches do not establish the canonical profile.
If Aspire reports the private Gateway proxy as `localhost`, the vector runner
uses `127.0.0.1` with the same port and path for authenticated HTTP calls.

Each vector child retains its independent 960-second bound. The wrapper retains its existing 900-second child bound. The selected
Python runner has an eight-minute process budget, each CLI process a maximum of
30 seconds, and each read observation a 45-second deadline. Only Queries poll;
declared Command steps are submitted once, including intentional repeated
business actions declared as distinct vector steps. The independent smoke is not substituted for a vector.

Once the AppHost has started, the fixture watches declared project resources
for terminal failures while it waits for their running states, endpoints and
liveness, and for sidecar HTTP readiness. The watch ends when readiness returns,
before the test body and normal teardown.

The qualified shared-head boundary run at
`91afb0e6eca101dd2f539391d1bbde88754b8901` passed its single case with zero skips
and verified owned cleanup. It used Aspire 17.0.0, CommunityToolkit Aspire Dapr
`17.0.0-preview.1.261120-0454`, Dapr CLI 1.19.1 and Dapr runtime 1.19.2.
`ResourceNotificationService` recorded `Starting`, `Waiting` and `Running`
for all five `*-dapr-cli` executables. Their recorded states stayed nonterminal
through normal teardown. The hidden `*-dapr` model resources emitted no
text-state transitions. This qualifies the healthy lifecycle of the pinned
profile. A fail-fast watch for sidecar executables would also need qualified
fault evidence from a sidecar failure while startup is in progress.

The fixtures bootstrap `mcpcli-live-admin` through the existing authenticated
Development bootstrap, using the same fresh signing key as the Gateway. Before
executing any vector, a bounded privileged `get-global-administrators` Query must
return that persisted administrator. The independent smoke uses this same read barrier
before its single final usability Query, because resource liveness can precede
handler capability readiness. Aspire allocates the proxied sidecar targets below the default Linux ephemeral
range. The AppHost assigns each internal gRPC listener a different fixed port
below Aspire's target-port pool. Before smoke or vector traffic, the fixture
checks every sidecar's HTTP health at its actual Dapr-registered port.
The same smoke case also sends one valid signed nonmember
administrator hint through the real owner command boundary. It requires the exact
permission rejection and independently reads the target tenant as the persisted
administrator before and after to prove it remains absent. Anonymous and forged
requests still require 401; the selection includes every approved live vector plus all three independent cases (shared-head boundary, Projects read qualification, and authenticated smoke). This infrastructure proof does not enroll
the excluded Query in the Catalog. The shared composition binds the finite actual
SDK domain-service route inventory to EventStore's real sidecar identity and the
required bound-bootstrap, stream-read and query routes to their actual peer
identities. Authentication, mTLS and default deny remain required.

Before starting any application, the wrapper verifies `DBSIZE=0` and saves an
actual provider-native Redis RDB backup. It retains immutable backup bytes and a
SHA-256 receipt outside the repository. After proving persisted administrator
authority, the fixture invokes the existing authenticated platform writer-v2
activation endpoint once and observes `/ready`. The backup and private
namespaces establish a fresh store with no old writers or retry workers; no
domain data or control-plane state is written directly. The lane binds each
activation receipt to that child's genesis backup, rereads its retained RDB bytes
and verifies the SHA-256 and owned location before accepting the child. This prerequisite enables
Parties' SDK named projections; a legacy `actor-not-found-infrastructure` query
error can mean a missing SDK read model rather than actor routing.

`plans-current/*.json` are test-only companions bound to exact approved vector SHA-256
digests. `independent-live-proofs-current.json` (kept directly under
`tools/live-topology/`, outside `plans-current/`) is a closed-schema manifest that
declaratively binds any approved vector covered by an independent CI case
(`ci.INDEPENDENT_CASES`) to its exact case, class, method and approved vector SHA-256
without overlapping `plans-current/`. An approved live vector is an approved vector
with a companion plan; a vector without one runs in loopback only unless covered by a
verified independent live proof. The preflight freezes `independent-live-proofs-current.json`
under `inputs/`, fails any plan or independent proof that has no approved vector,
fails missing, malformed, duplicate, mismatched-hash, unknown-case or plan-overlapping
independent proofs, fails a module unless every Operation kind it declares has at
least one plan-backed live vector, and fails a module unless every declared Operation
Shape has either a companion live plan or a verified independent live proof. It
validates every approved vector against the restored package and its Operation Shapes,
and binds each selection to the restored package version and archive hash. A version difference or an operation that no
inventory row mentions is reported as a `reported: …` stderr line and in the
`reported` array of `live-lane.json`; it never changes the exit code. Every original step occurs once in the original order. Read barriers
check persisted state after Commands. A repeated idempotent Command step is
proven by its single accepted submission plus unchanged persisted state; all
original static assertions remain.
Scripted cursor assertions explicitly capture nonempty returned cursors and bind
the later continuation call. The audit plan captures real event timestamps and
probes category exclusion, inclusive lower/upper bounds, and windows before and
after matching events. Every original, observation and resolved dynamic call
passes production Core validation without contacting a Gateway before dispatch.
Malformed CLI output, mismatched response identities and missing Query documents
fail immediately; they are not read-convergence conditions.
There are no module-specific runner branches or direct state-store mutations.

For diagnostics, these commands still preflight the complete approved set:

```sh
python3 tools/live-topology/run-vectors.py --output /tmp/mcpcli-live-preflight --preflight-only
```

A preflight-only receipt and a successful selected subset always retain
`fullLiveAccepted: false`. An empty `--operation` is refused; a live run without
`MCPCLI_ISOLATED_RUNTIME_DIR` fails before preflight. Each invocation invalidates `live-lane.json` first
and uses a new generation directory for child outputs. The lane requires exactly
one passing, unskipped Operation-labelled xUnit case, a matching fresh semantic
receipt and successful owned infrastructure cleanup for each child. A missing
prerequisite, skipped case, timeout, assertion mismatch or incomplete run cannot
grant full acceptance. Standard platform prerequisite diagnostics remain in
child logs. Receipts record complete coverage and every attempted outcome; by
default `--max-failures 2` aborts the remaining sweep after two normal vector
failures (or immediately on exit `124` or wrapper/fixture initialization
failure), marking remaining entries `skipped-fail-fast` with
`fullLiveAccepted: false` and exit `1` (`--max-failures 0` disables threshold and
artifact-classified fail-fast for ordinary child failures). Unconfirmed process-group
teardown (`ProcessGroupTeardownError`) or a direct child-launch exception always
preserves any attempted child `exitCode` and triggers immediate infrastructure
fail-fast with zero subsequent vector launches (even under `--max-failures 0`, while
a final-vector fault fails the run cleanly without `failFastTriggered`).
The lane stops scheduling on fail-fast or SIGTERM and terminates its active
process groups. Receipt updates are serialized and atomic. SIGTERM seals a
non-accepting receipt and makes the vector supervisor exit `143`.
`live-result.json` retains the Operation, phase,
assertion path, query attempts, sanitized documents and immutable input bindings;
credentials are excluded. Failed vectors also print their sanitized phase and
assertion diagnostics so they appear in the selected test failure. Namespace and service cleanup details remain under
`$private_runtime/runs/`. The non-live CI job discovers every approved live vector case plus
all three independent cases (shared-head boundary, Projects read qualification, and authenticated smoke); the required CI lane executes them through the hooks below.

## Required CI lane

In the active 6-job split workflow, `.github/hexalith-ci.json` excludes
`tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj`
from the shared `ci` job (`tests.exclude` -> `linux-live`) and runs the six
ordinary Release test projects in `ci` ahead of the dedicated `custom-linux-live`
job (`.github/actions/linux-live/action.yml`). That job sets up Aspire and Dapr
CLI 1.19.1/runtime 1.19.3, prepares the shared Release build and four case-safe
direct submodules, initializes `references/Hexalith.Projects` non-recursively,
and then runs preparation and both split live phases. Linux amd64, Python 3.11.4+
with `venv` and `ensurepip` support, OpenSSL 3, zlib/zstd, Docker,
GNU or uutils coreutils `timeout`, Git, curl, `unshare`, `ip` and working
user/PID/network/mount namespaces are required. The hooks name missing tools,
sources, namespace permissions and source-build commands before live acceptance.
They never initialize nested dependencies or change host Redis/Dapr services.
The SDK is selected by `global.json`, including its `latestPatch` roll-forward
policy. Preparation records both the declared policy and selected SDK version;
an SDK-resolution failure stops preparation before source builds.
When the initial namespace probe is denied on a disposable GitHub-hosted runner,
preparation uses bounded noninteractive `sudo sysctl` to permit unprivileged
user namespaces, then repeats the actual probe before building sources.
This follows [Ubuntu's user-namespace configuration](https://ubuntu.com/blog/ubuntu-23-10-restricted-unprivileged-user-namespaces).
Local and self-hosted environments retain operator-managed namespace permissions.
Every live child still proves all four private namespaces; setup or probe failure
fails preparation.

`prepare-ci.sh` authenticates the complete native runtime selection in
`native-runtime-current.json`: exact public EventStore **7.6.0** archives, public Tenants
**8.2.5** archives and their embedded repository commits, plus the separately
qualified Parties, Projects and Platform source revisions. Parties source commit
`11f8a6cba608ef79a5c8fe96c789c3fe6ab66b05` matches public Contracts and Aspire
helpers **4.0.3**. Tenants 8.2.5 binds
`4d460262b5fc404652529b2c42b7802c04987197`. Projects source commit
`a01e5cf0919a366b2ee0a19e1ceefdb811633a69` aligns with public Contracts **2.2.0**
and supplies the `ListProjects.v2` handler used by the live list vector. The current
Testing.Integration **7.6.0** package consumes Platform descriptors. This isolated
suite retains ownership of its AppHost through Aspire’s public testing API,
with bounded startup, named endpoint discovery, liveness and independent cleanup.
The product, current fixture hosts and selected owner exports target `net11.0`.
The current fixture requires the shared .NET **11.0.1** runtime through
`McpCliCurrentNativeProfile=true`. All five isolated resource launch
environments select `DOTNET_ROLL_FORWARD=Disable`. The Gateway and private owner builds set
`TargetLatestRuntimePatch=true` to target the SDK patch in each runtime configuration. Preparation and every
execution recheck require the highest installed Core and ASP.NET runtime to be
exactly 11.0.1, and no resource may substitute another runtime version. The actual
fixture and AppHost require `JsonElement` to come from the trusted shared-runtime
directory. A single runtime keeps the SDK's compiled owner schemas identical to
the running owners; its loader, operation digests and inventory checks remain
required. This configuration grants no acceptance before the full live lane.

The fixture pairs EventStore 7.6.0 with Tenants 8.2.5 (which includes the SDK
proof issuer introduced in `87146c86d9dd2703d0bbda51d4d65639f0498558` required
for EventStore 7.1.0+ administrator bootstrap).

The historical `native-runtime.json` and its vectors, plans and receipts retain
their original bindings.
Current vectors retain their bound Tenants 7.0.7 version; the ordinary conformance gate reports
the restored 8.2.5 difference. RefreshTenantAccess shares an approved
Operation Shape; its omitted inventory row is reported, and no live repair-semantics proof is claimed.

Generic CLI and MCP query requests preserve every descriptor-declared
`projectionActorType`, when the current owner declares one. The current Parties annotations omit the
deprecated compatibility hint and retain the same domain-service projection target. SDK
7.6.0 supplies the exact owner-enrolled selector policy. The immutable Parties
source selection includes its three digest-bound compatibility bindings; foreign
selectors remain refused. The committed catalog chooses the actual receiver.
Fresh complete native CI remains required for this selected cohort; offline
scripted parity, owner compilation and preflight do not establish live acceptance.

Missing public packages, hash or source mismatches, wrong repository identities,
linked or dirty owned checkouts refuse before source selection. Only disposable
GitHub-hosted CI may fetch and detach a declared root checkout at its exact
qualified commit; local revisions and nested dependencies are never updated.

All builds and nested preparation processes inherit a fresh task-owned
`NUGET_PACKAGES`. The actual gateway, domain hosts, separate Parties adapter and
Integration.Tests/AppHost are built with the public SDK cohort. Parties uses the current root catalog’s published dependency selections. Before importing
that catalog, the overlay sets `HexalithTenantsVersion` to the native Tenants **8.2.5** cohort,
which must equal the root pin. Tenants derives its assembly version from the same property.
The private overlay sets `HexalithFoldersVersion` to **2.7.4** for all Folders
packages managed by that property. The Projects fixture restores the `Hexalith.Folders.Client` and `Hexalith.Folders.Contracts` pair for the isolated build. This selection does not change the production package catalog. Source hosts and
the separate adapter use the root McpCli 6.0.3 pin so their Abstractions identity
matches the AppHost, including later SDK/Aspire rebuilds. Published Parties **4.0.3**
requires the compatibility constants for the explicitly selected EventStore **7.6.0** SDK. `Microsoft.Common.targets` imports `CustomAfterMicrosoftCommonTargets` before
that frozen `Directory.Build.targets`, so preparation also sets
`CustomAfterDirectoryBuildTargets` to a private late import that enables the
catalog constants for the isolated owners and replaces the owner's catalog-SDK and canonical-boundary
Error targets. Isolated Parties still imports `Hexalith3BuildPackageProps`
without `Exists()`; preparation points that property, plus Hexalith1/2 and
`HexalithBuildPackageVersions1`, at the same overlay so the missing nested
Builds path is never evaluated. The same overlay catalog and
`ContainerProvenance.targets` are also copied to
`<private>/Hexalith.Builds/Props/`, two levels above each source fixture root,
so the SDK's unparameterized `dotnet build` during owner preparation resolves
that relative Hexalith3 path without rewriting the sealed Git copy. The native
AppHost keeps launched Tenants `SuppressBuild` and prepares catalog metadata
from an explicit-start clone of the same `.csproj`, then binds the catalog owner
back to the launched receiver. The current Tenant
source build uses the standard `LoggerMessage` generator from the exact
`Microsoft.NETCore.App.Ref` 11.0.1 targeting pack. The telemetry replacement generator emits its two nested
`Log` types in an unstable order, changing DLL/PDB hashes on an unchanged rebuild.
The private post-import target requires exactly one logging generator from
`Microsoft.Extensions.Telemetry.Abstractions` 11.1.0 and exactly one from the
11.0.1 targeting pack with its framework metadata. The target removes the
telemetry logging replacement and retains the metrics generator and all
runtime and reference packages. This configuration is
sealed before execution and inherited by the ordinary SDK preparation and Aspire
rebuilds. Historical profiles remain unchanged. The Parties
adapter remains a separate compiled library. Its ordinary build uses
`CopyLocalLockFileAssemblies=true` to materialize the genuine package runtime
closure; every deployed SDK DLL must match its public archive before preparation
is accepted. Online source, AppHost and client builds explicitly audit all dependencies with warnings as errors.
Preparation requires low-level auditing without advisory exclusions or NU19xx warning suppression and retains the effective restore policy. Source restores and module audits download packages from `api.nuget.org` and use the official audit-only service at `data.nuget.org`. Source-fixture graphs are restored first and their advisory pages are compared immediately with single independent HTTP requests to that same audit service, then reused for module audits. Every advisory comparison writes a diagnostic record into task-owned evidence (`source-advisories-diagnostic.json` and `module-audit-<i>-advisory-diagnostic.json`) capturing page identities (`@name`, `@id`, `@updated`, SHA-256, HTTP status and response headers), cache and online UTC retrieval times, semantic diff with restored-package intersection, recovery attempt, and exact classification (`match`, `confirmed_rotation`, `unavailable`, `persistent_mismatch`, or `advisory_affecting_graph`), while the proven advisory snapshot is hash-sealed in `preparation.json` and `native-reader-audit.json`. Rotation is confirmed only when cached and live indexes are valid official `data.nuget.org` indexes, the live index and every live page return HTTP 200 valid JSON, at least one page `@updated` strictly advances with zero regressions, and every page with unchanged `@id` and `@updated` matches the cache. On `confirmed_rotation`, preparation (or a module audit) executes at most one fresh isolated restore in brand new empty package and HTTP caches (`packages-retry-1` / `source-http-retry-1` or `module-audit-<i>-retry-1`), re-verifies policy, package bytes, and live advisory equality before acceptance, and binds the winning caches to builds and `run-ci.sh`. Unavailable feeds, persistent mismatches, second mismatches after the single retry, and vulnerable or policy-violating dependencies (`NU1900`–`NU1904`) fail closed without retrying. Owner compiles use `--no-restore` to preserve the proven snapshot. After each owner’s host and companion project builds, preparation checks that the cache still matches its original proven index and pages. Missing, ambiguous or changed cache data fails preparation and saves `source-advisories-post-build-diagnostic.json` alongside the original proof. Isolated SDK and Aspire rebuilds inherit the same private, hash-checked restore configuration and winning source cache.
`native-reader-audit.json` binds both NuGet content hashes and actual archive SHA512 values, plus exact project, Program.cs and every other CatalogBuilder compile source present in the frozen Platform revision (including OwnerPackageLock.cs and any PublishedCatalogArtifactCohort.cs) input hashes, before the vector lane and each independent case. The private reader also binds the actual direct root-declared Builds catalog, forces that path without sibling fallback, disables reader-only automatic Directory.Build/Packages imports and the inherited source-host post-import hook, and preserves that hook for source owners. Expected project/bindings/source/SDK-policy digests come from sealed in-memory bytes before writing. It copies the audited source files present in the frozen Platform revision, refuses extra source files regardless of extension case, and rechecks seals before compilation, immediately after build before generation, and after generation. Safe preparation evidence retains separate original and copied source digests. Each private reader restores first,
checks every package archive and extracted asset against that proof, then builds with
`--no-restore`. Only the isolated advisory-feed refresh is disabled; native evidence
retains the exact audited graph.

The preparation hook exports Tenants and Projects owner metadata and runs the
Platform reader for Parties once. It seals the resulting bundle's location and
manifest SHA-256 as `nativeCatalogBundle` in `preparation.json`. The live hooks
pass both `MCPCLI_NATIVE_CATALOG_BUNDLE_PATH` and
`MCPCLI_NATIVE_CATALOG_BUNDLE_SHA256` to each AppHost. Each AppHost verifies
the manifest and complete file inventory, checks SDK byte equality, and loads
the prepared metadata. A partial environment binding, changed bundle file,
symlink or unexpected file fails startup. When both variables are absent, a
direct local run prepares the metadata in-process. Every live run still
creates its own route catalog, custody keys and genesis Redis backup.

The source catalog retains the pinned root-declared Builds revision and every validated root
package selection, including the Google.Protobuf and gRPC transitive pins. The
post-import hook adds missing selections and updates existing ones so later owner
rebuilds use the same graph as the isolated reader. The selected owners use their native .NET 11 framework and
current package graph. No .NET 10 compatibility packages, logging reference metadata
or package-pruning settings are injected. Preparation and execution validate the
exact finite unconditional root PackageVersion rows, including their Include/Update
form, so an extra row or a changed version cannot silently change source qualification.
Missing, changed, conditional, duplicate or unknown root
package overrides refuse preparation and execution. A task-owned MSBuild
post-import override also reaches SDK
owner preparation and later Aspire child rebuilds, clearing owner-appended
`WarningsNotAsErrors` exemptions so their compiler policy and deterministic bytes
match preparation. Preparation hashes both private
catalog files and the pinned catalog; execution rejects source or file drift
before each independent case (`boundary`, `projects-qualification`, and `smoke`),
before vectors, and after the post-vector independent cases pass. Server build commands retain their
separate 300-second bounds. The owned gateway's mandatory
configuration snapshot is verified against native source commit
`7642e92e54ded6f5337a0ab8f86929b34c1ce515`, matching the public 7.6.0 archive
metadata; normal overrides, real JWT validation and sidecar tokens remain active.

The selected Projects adapter directly references the patched
`Microsoft.Bcl.Cryptography` 11.0.1 with `PrivateAssets="all"`. Its own restore
assets remain subject to the strict audit policy. The fixture verifies the
Projects revision against the root gitlink when CI has no Projects checkout.

Before creating any digest material or catalog authority, the AppHost verifies
the genuine empty pre-application Redis backup. The selected Tenants host uses
SDK preparation of its real Contracts/Server artifacts and dependency closure. Projects uses
its compiled Contracts declarations and separate EventStoreExtensions adapters. The
separately audited Projects worker consumes actual Tenant events and writes the
access projection required by the Projects list query.
Parties preserves its separate EventStoreExtensions artifact: the existing
qualified Platform CatalogBuilder prepares and checks its actual adapter factory,
compiled declarations and policies without adding a server dependency edge.
The shared `AddEventStoreDevelopmentRouteCatalog` composes the real five-host
model, actual sidecar identities, finite native receiver traffic and run-private
custody. Its SDK model observer and actual hosts perform prepare/ready/commit;
all five persisted readbacks must agree before the administrator barrier. Tenants starts its administrator
bootstrap after the other peers publish their pre-commit observations, so their
cold startup does not consume its finite readiness budget.
Composition and metadata ownership remain alive until the application stops;
private digest custody is then removed through its ownership marker.

Tenants receives a fresh run-owned bound-stream proof key, with matching gateway
trust limited to `tenants` and `global-administrators`, plus its existing
owner-bound bootstrap settings. The bootstrap query uses
`platform:global-administrators`; smoke lists `platform:tenants`. Fixture JWTs
carry the signed `eventstore:surface`, exact platform permissions and normal
tenant grants, with no reserved `system` tenant grant or human authority shortcut.
The excluded administrator barrier uses its actual UI-only eligibility through
a separate exact read identity; it is not exposed to the agent Catalog.
Anonymous/forged credentials still require 401. Internal storage namespaces and
publisher topics remain unchanged. The persisted administrator, authenticated
writer-v2 activation, readiness, persisted effects and owned cleanup remain
independent gates.

Preparation seals actual archive hashes, all deployed host DLL/JSON hashes,
selected sources and used settings/sidecar configurations. Execution rechecks
those identities before each independent case (`boundary`, `projects-qualification`,
and `smoke`), before vectors, and after the post-vector independent cases pass.
The `head-catalog.json` receipt also captures discovery from those compiled CLI
and MCP heads, requiring equal documents, and records SHA-256 for every head DLL
and each module's exact `list_operations` structured content. Its full Catalog digest
hashes the module-name-to-structured-content map. All Catalog digests use sorted
keys, compact separators and UTF-8 JSON with `ensure_ascii=false`. Discovery
submits no Command or Query. Preparation binds the receipt's exact file hash;
the capture refuses binary drift while reading discovery. The sanitized
`native-catalog.json` records the source-selection/preparation digests,
actual SDK artifacts and matching credential-free peer readback. Private custody,
keys, RDB bytes and raw operational state remain outside uploaded evidence.
This is infrastructure for native acceptance; public artifact approval and a
complete successful remote vector and independent-case lane remain separate requirements.

The shared Builds setup verifies the official Linux x64 Aspire CLI 17.0.2
archive and executable against their pinned SHA-256 values. It extracts the
embedded DCP/dashboard bundle twice and supplies a Python virtual environment.
McpCli preparation checks the installed tools and compares the complete installed
bundle with the independent extraction. The runtime bootstrap extracts
the four digest-pinned, SHA-256-verified binaries into a new runtime beneath
`RUNNER_TEMP` (the system temporary directory locally). McpCli records the
private runtime path in the preparation receipt. The run step reads it from
the same task-owned evidence directory and refuses overrides. Source SHAs and Git
status, each host's selected `HexalithEventStoreVersion`, gateway provenance,
tool versions and executable hashes are retained. The Gateway receipt also
binds the native .NET apphost alongside the managed assemblies and configuration. Source-checkout commits record
the domain code; the snapshot manifest records its exact configuration source.
The separate gateway package source commit identifies the deployed gateway
implementation.

For a local run, first place each clean direct root checkout for
`Hexalith.EventStore`, `Hexalith.Tenants`, `Hexalith.Parties`,
`Hexalith.Projects` and `Hexalith.Platform` at its exact selected commit in
[`native-runtime-current.json`](native-runtime-current.json). A normal root submodule
initialization follows the root gitlinks, which can differ from these qualified
runtime selections. The local hook refuses to change source revisions; only
disposable GitHub-hosted CI selects them automatically. Keep nested submodules
uninitialized.

For local preparation, complete the focused Release checks and use an
isolated environment with Dapr runtime 1.19.3 initialized. Put the verified
Aspire CLI 17.0.2 on `PATH` and install its bundle in `~/.aspire/bundle`.
Export `HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE` pointing to the `bundle`
directory from a separate extraction of that CLI. Export `HEXALITH_CI_PYTHON`
pointing to the absolute path of the virtual environment's Python interpreter
with `jsonschema==4.26.0`. Keep both available through execution.
Run both hooks from the repository root.

```sh
ASPIRE_EVIDENCE_PATH=TestResults/live-ci bash tools/live-topology/prepare-ci.sh
ASPIRE_EVIDENCE_PATH=TestResults/live-ci bash tools/live-topology/run-ci.sh
```

For the supplemental, pre-exposure Parties C03–C05 qualification, set
`MCPCLI_QUALIFY_PARTIES_C05=1` on `prepare-ci.sh` and use the same evidence
directory for `run-ci.sh`. Preparation builds the legacy Parties HTTP MCP
host from the selected private owner checkout and seals its outputs along
with the current SDK. Execution enables the supplemental cases only for the
boundary run, from the sealed preparation selection. The legacy tool and
both generic heads go through the same real Gateway. The test restores a
previously persisted detail snapshot for a dedicated synthetic party in the
private Dapr store and separately reads the aggregate event stream. It never
rewrites aggregate state or synthesizes a Gateway reply.

See the `partiesC05` and `partiesCompositeBounds` sections in
`boundary-result.json`. The delete journal records actual legacy Query
dispatch, Command disposition and event deltas. An accepted stale-active
Command must reach terminal completion with zero events before it is counted
as a NoOp. C05 remains `partial` until the erased-detail case has a qualified
persisted erasure fixture.

For each composite, the bounds journal compares raw 512/513-unit values
across both generic heads and the equivalent whitespace-padded legacy
arguments. It separately exercises the typed 4096/4097-unit payloads, with
repeated nested entries and update removal IDs. The legacy flat arguments
cannot represent that typed payload. A rejected write must preserve the
business projection and may only append the validation rejection event.
Both sections are `unresolved` when the supplemental run is not selected.
These observations do not approve the bounds difference, close C05, or
change exposure or retirement.

The preparation hook has a 2280-second outer deadline.
Its prepared runtime must
have no previous runs and still contain the qualified binaries. The standalone
`run-ci.sh` (`ci.py run`) hook has a 13800-second outer deadline, giving
`run-vectors.py` the outer budget minus 960 seconds for each independent case and
600 seconds of provenance/cleanup headroom (10320 seconds). In the active split
live CI hook (`.github/actions/linux-live/action.yml`), `ci.py run-boundary` runs first
(1080-second outer deadline, writing
hash-bound `boundary-receipt.json` with `fullLiveAccepted: false`), followed directly by
`ci.py run-remaining` (12840-second outer deadline, giving
`run-vectors.py` 12840 minus 960 each for `projects-qualification` and `smoke` minus 600 headroom = 10320 seconds).
Preparation records the clean McpCli root checkout SHA, and both live phases
require that SHA and a clean root on entry and exit. The standalone `run-ci.sh`
is the local invocation, not the split CI entry point.
If boundary output redaction fails, the boundary remains failed. Cleanup retries
redaction for diagnostics only. If that retry also fails, the raw generation
stays outside the upload tree even if removing it fails. The failed phase report
remains available separately.
The remaining phase verifies the sealed boundary artifacts before
vectors and again before granting full live acceptance. It also requires a
fresh boundary-only runtime before vectors. After smoke, the run directories
must match the verified receipts for every approved live vector and independent
case, with one directory per case. A symbolic link at `ci-live.json` causes the
live phase to refuse the run and preserve the link and its destination.
All three independent wrappers, `SharedHeadBoundaryTests`, `ProjectsReadQualificationTests`,
and `GatewaySmokeTests`, get
960 seconds with `-failSkips`. Each owns a separate isolated runtime.
The vector runner's 960-second child and wrapper's 900-second command limits
remain enforced. Under the delivered 6-job parallel split from
[Hexalith/Hexalith.CiCd#12](https://github.com/Hexalith/Hexalith.CiCd/issues/12) (closed as `completed`),
`.github/hexalith-ci.json` sets `hooks: []` and gives the shared `ci` job a 30-minute budget
(replacing the retired 360-minute monolithic `ci` job).
`custom-linux-live` verifies that `HEXALITH_CI_PYTHON` is executable and has
`jsonschema==4.26.0`. After Builds prepares the four shared direct roots
(EventStore, Tenants, Parties, and Platform), the Linux live action initializes
`references/Hexalith.Projects` at its committed gitlink without recursion
(300 seconds). This lets the hosted job select the qualified revision instead
of falling back to `GITLINK_ONLY` and keeps the case-colliding Projects checkout
off Windows and macOS. It runs `prepare-ci.sh` (2280 seconds),
`ci.py run-boundary` (1080 seconds), and `ci.py run-remaining` (12840 seconds)
under `TestResults/live-ci`, preserving clean root-checkout SHA binding and
guarded `finally` sealing. Its 300-minute job budget covers about 283 minutes
of setup, inner deadlines, and 30-second kill graces.

`custom-linux-conformance` runs `linux-census` (900 seconds) and
`linux-conformance` (3300 seconds against clean `HEAD`, verifying the clean root
checkout SHA on entry and exit) in its own 90-minute job. Conformance runs the
strict 500 ms cold Catalog benchmark before the remaining checks and retains its
source-bound acceptance receipt under the diagnostic upload. On failure it
retains redacted test output without publishing a timing acceptance receipt. `custom-linux-packages`
runs `linux-packages` (300 seconds) in its own 20-minute job. Their diagnostic
artifacts are `mcpcli-linux-conformance-diagnostics` and
`mcpcli-linux-packages-diagnostics`. The live job uploads
`mcpcli-linux-live-diagnostics`. The platform jobs
`windows-windows-product` and `windows-macos-product` depend on
`[ci, custom-linux-packages]`.

The former monolithic `.github/actions/after-unit-tests/action.yml` hook and
`--live-preparation` conformance flag in `scripts/product_ci.py` have been
retired after green six-job hosted runs (`d9fea1af` run `47671777075` and
`4470b49f` run `47787129247`) confirmed the split workflow.
The vector aggregate may time out before the sum of every
child's maximum budget; that is a failed lane, with partial evidence retained.
Each outer hook (`action.yml`, `run-ci.sh`, `prepare-ci.sh`) uses a 30-second kill grace
inside its Actions step deadline, while `ci.py`'s `bounded()` wrapper enforces a matching
30-second inner kill-after bound (`BOUNDED_KILL_AFTER_SECONDS = 30`) around each child
command. Shutdown budgets are strictly nested across all three layers:
`run-isolated.py` allocates 10 seconds after TERM plus 5 seconds after KILL (15 seconds)
to stop owned services; `run-vectors.py` allocates 17 seconds after TERM plus 4 seconds
after KILL (21 seconds) to stop its detached child process group; and on cancellation,
`ci.py` waits at most 25 seconds after TERM (`BOUNDED_CLEANUP_GRACE_SECONDS = 25`),
leaving 4 seconds of cancellation-sealing headroom so `run-vectors.py` can seal
`live-lane.json` even after consuming its full 21-second teardown grace, before killing
the owned process group and waiting at most 1 more second (`BOUNDED_KILL_REAP_SECONDS = 1`)
for its supervisor so the hook can retain its failure receipt within the 30-second outer bound.

`ASPIRE_EVIDENCE_PATH` must be a repository-relative directory without traversal
or symbolic links. Its default is `TestResults/live-ci`.
Preparation requires an absent or empty evidence directory, and records an
ownership marker before writing its receipts. A retry needs a fresh evidence
directory, for example `ASPIRE_EVIDENCE_PATH=TestResults/live-ci-retry`, supplied
to both hooks; existing user files are refused and left unchanged. Use a
Git-ignored directory for generated evidence so the root remains clean. Builds rejects
nonempty evidence before enabling its upload. `RUNNER_TEMP` must be outside the
evidence upload directory. Failed preparation retains its owned private directory
path for cleanup. Nested Python processes inherit the prepared virtual environment.
Every file in a fresh extraction from the selected qualified Aspire CLI must
match the installed bundle; mismatched installed bytes are refused.
GitHub-hosted runners first refresh the complete installed bundle with the pinned
CLI's `setup --force`, including its managed launcher, before this hash comparison.

Each run invalidates `ci-live.json` before execution and writes its generation
in a private directory outside the upload tree. The hook atomically moves the
generation into the evidence directory on the same filesystem only after
redaction succeeds. Acceptance
requires every approved live vector outcome to pass, complete coverage, fresh matching
semantic receipts, successful cleanup and separate one-case, unskipped passing
authenticated smoke, Projects read qualification, and shared-head boundary XML. Each declared Query observation runs through CLI and MCP; MCP never submits a vector Command. The early boundary already has its own result before vectors;
vector assertion failures still allow the post-vector independent cases (`projects-qualification` and `smoke`) to run. No independent case nor preflight/subset evidence can replace vectors.
Each independent child receives its current generation's `boundary/`, `projects-qualification/`, or `smoke/` directory as
`MCPCLI_LIVE_OUTPUT` for the writer-bootstrap receipt, after inherited live and
Gateway settings have been removed.
Pending Operations marked `running` at a deadline or cancellation are retained
as interrupted Operations and named in stderr. On cancellation, including when
smoke is interrupted after a vector failure, `ci.py` exits 143 and `ci-live.json`
records `SystemExit: 143`. The hook's own `timeout` then exits 143 under GNU
coreutils and 124 under uutils.
The runner refuses reused private runtimes. Rerun preparation to retry a lane.

The `mcpcli-linux-live-diagnostics` artifact is uploaded on success and failure
from `TestResults/live-ci/` (excluding `**/private/**`). It contains
`preparation.json`, `boundary-receipt.json`, per-command sanitized stdout/stderr
and exit/deadline records, `ci-live.json`, generation-specific vector receipts
and XML for all three independent cases (`boundary`, `projects-qualification`,
and `smoke`), and allowlisted runtime logs
under `<generation>/runtime-diagnostics/`. Runtime keys, certificate material,
Redis RDB files and scheduler data are excluded; JWTs, opaque Bearer credentials,
complete or truncated PEM material and known credential values are redacted from
diagnostic text by `scripts/evidence_redaction.py`. Private settings are redacted
in escaped JSON, malformed XML, and command arguments. The hook redacts separate
argument values before joining them for display. It omits an entire stdout or
stderr channel above 4 MiB and records its byte count in the command receipt.
Commands whose stdout supplies machine input fail if that channel exceeds the
limit. The per-vector runner also applies the limit before reading the wrapper's
stdout for its isolation receipt. The evidence copy omits oversized runtime
logs. Raw private runtime
state stays outside uploaded evidence. Keep its location from `preparation.json` until
diagnostics are complete, then remove only that task-owned directory.

## Scanning an evidence packet

Before recording Story 5.4's final evidence, sanitize the retained diagnostics
with the shared redactor and scan the complete final packet from the repository
root. Choose a new receipt path; the scanner never overwrites a receipt or edits
source evidence:

```sh
python3 scripts/scan-evidence-secrets.py \
  _bmad-output/implementation-artifacts/evidence/story-5-4 \
  --receipt _bmad-output/implementation-artifacts/evidence/story-5-4/secret-scan.json
```

Exit 0 means clean under `mcpcli-evidence-redaction/v1`; exit 1 means recognized
sensitive content was detected; exit 2 means the packet could not be completely
scanned or its receipt could not be written. Findings contain only relative file
names and rule identifiers, without source snippets or credential values. A
finding applies to the whole file, including decoded JSON/XML diagnostics.

The JSON receipt is also printed to stdout. It binds every input's relative path,
byte length and SHA-256, a digest of that sorted manifest, the redaction policy
and SHA-256 hashes of the scanner and redactor implementations. Output and ordering
are deterministic for identical input bytes and environment. Known values from
credential environment variables are checked as well; only their count is
recorded. Structured evidence producers and the scanner refuse a nonblank known
credential shorter than eight characters. The scanner exits 2 without a receipt
and reports the refusal on stderr without the variable name or value. Diagnostic
logging still redacts known values of every length. Check credential-related
environment variables before retrying with a valid environment.

The receipt itself is the only excluded path when it is created inside
the packet. Freeze all other packet files before scanning. Any edit or added file
requires another scan with a new receipt destination; compare the receipt's
manifest with the final packet.

There are no extension or hidden-file exclusions. Inputs must be UTF-8 text or
BOM-marked UTF-16 text; unsupported binary/archive formats, invalid encodings,
non-whitespace C0 controls and DEL, links, special files, unreadable inputs and
empty packets fail closed. The packet root itself must be a directory reached
without a symbolic link in any ancestor and without a `..` step; otherwise the
scan fails with `root-path-not-canonical`. Pass a resolved path, for example
from `realpath`, when the temporary directory is itself a link. Render terminal controls as plain text first. Extract
archives and select the sanitized text packet before scanning; record binary and
downloaded artifact hashes in the packet. This policy detects the credential and
private-key forms covered by the shared redactor, rather than arbitrary unknown
secret strings. Retention-policy changes and a general repository scanning hook
remain separate work. A clean receipt establishes neither live acceptance nor an
owner verdict.

Paired package publication requires exact-source CI, a successful staged pair,
candidate-bound acceptance and production approval; see
`docs/release/operator-setup-checklist.md`.

The 2026-11-14 delegated maintenance renews the root Builds catalog and reusable CI/commitlint executor identities to `99f7c86072ca7b35e3fbbaee4606a559a847805a`. The strict workflow-reference guard retains exact mode, object type, path and complete reference-list checks. Both reusable workflow bodies equal the previously approved executor bytes. The [exact renewal record](../../evidence/release-sync-current-dependencies-20261114/builds-reference-renewal.json) binds that comparison and the requesting maintainer's delegation; native runtime, package and owner-source selections remain unchanged.

The 2026-11-15 delegated dependency maintenance aligns the source-catalog guard with the already recorded Builds gitlink `73e60af8a1fcdf3f06726d5d1b6e1199cce778ee`. The reusable CI and commitlint executor remains `99f7c86072ca7b35e3fbbaee4606a559a847805a`. The guard continues to check both identities independently, including negative controls for catalog and executor drift. This maintenance grants no new runtime qualification, census acceptance or owner approval; the earlier renewal record remains historical evidence.
