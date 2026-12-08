# Conformance vector contract v1

This directory is the McpCli-owned, test-only contract for Module conformance vectors. Only `formatVersion: 1` is supported. `schema.json` defines structural rules; `validate.py` applies them with strict integer typing and adds cross-field consistency and artifact identity checks. Authors and runners must use this shared validator for the complete approval rules; schema validation alone is insufficient. Production code never loads these files. An incompatible format needs a new versioned directory and an explicit validator update. Tightening validation of malformed v1 inputs does not introduce a new format.

Each vector names one canonical decorated Operation, its owning Contracts **package ID** and the **version** it was authored against. Package IDs compare case-insensitively, and a different package ID fails. The version is informational: it compares exactly, without case folding or version normalization, and a difference from the release artifact or the restored package is reported, not failed, and needs no re-approval. A vector is stale only when its Operation is absent from the restored Catalog or Core rejects its inputs. A module's vectors together cover every [Operation Shape](#operation-shape-coverage) in its Catalog, not every Operation. The owning Module repository stores and approves its real vectors. The three `sample-*.json` vectors cover the local synthetic Contracts fixture; they do not enroll a production Module.

## Operation Shape coverage

An Operation Shape is the module-scoped tuple of routing and envelope fields that McpCli's generic translation branches on. Payload role bindings (actor, tenant and idempotency-key properties) and envelope-filled members are not shape components; Core executor tests cover them, not vectors. The components are:

| Component | Values |
| --- | --- |
| `kind` | `command`, `query` |
| `identifierKind` | `ulid`, `string` (the Module's Identifier Kind) |
| `wireTypeConvention` | `explicit`, `fullTypeName`, `kebabCase` |
| `tenantSource` | `platformScope` (the operation's exact declared scope), `fixedTenant` (the Module's), `public` |
| `aggregateIdSource` | `property`, `constant`, `none` |
| `projectionSelector` | `projectionActorType`, `projectionType`, `none` |
| `idempotencyKey` | `required`, `optional` |

Only `tests/Hexalith.McpCli.Core.Tests/OperationShape.cs` derives a shape, from Catalog descriptors; its key reads like `kind=query;identifierKind=string;…`. The ConformanceHost compiles that file and emits each operation's `shape` from `--manifest-catalog`; every Python gate treats the key as an opaque string. A shape that no approved vector covers fails with `<module>: Operation Shape '<key>' has no approved vector (operations: <names>).` A duplicate or stale vector also fails. `EnrolledModuleCoverageTests` applies the same uncovered-shape rule to the production Catalog, counting only vectors whose bytes match `vectorFilesSha256`, and writes each covered shape to the test output. It ignores other vector files. Only the Python gates fail a duplicate, stale, unlisted or changed vector file. No gate pins the number of shapes; the 21 Parties and Tenants vectors cover six, three per module.

A report is a non-failing observation: a vector or receipt version that differs from the restored package, or a cataloged operation that no inventory row mentions. Each report appears on stderr as a `reported: …` line and in the `reported` array of `enrolled.json`, `verification.json` and the live lane's `live-lane.json`. A report never changes an exit code.

## Contract rules

Create a vector using `schema.json` and the synthetic examples. `prerequisites` are generic calls run before the invocation; `postconditions` are generic calls run after it. Every call fixes an Operation, kind, Payload, Envelope, Gateway request expectation, scripted response, and result assertions. Command Payload roots are objects. Query Payload roots may be any finite JSON value: object, array, string, number, boolean, or null. The invocation's Operation and kind must match the vector header. Canonical names contain exactly two dot-separated lowercase ASCII alphanumeric kebab-case parts, including digit-leading parts such as `1-module.2-operation`.

The root, package, call, Envelope, Gateway expectation, scripted response, assertion, and Gateway request-body objects reject unknown fields. Call `payload`, the nested Gateway `payload`, and `scriptedResponse.body` remain Module-owned JSON data, as do assertion values. Arbitrary fields and nested JSON are allowed there; duplicate JSON keys and nonfinite numbers (`NaN`, `Infinity`, or numeric overflow) are rejected. Tenants use the runtime Gateway grammar: 1–64 lowercase ASCII letters, digits, or hyphens, starting and ending with a letter or digit. Required routing strings and supplied actor, aggregate ID, entity ID, and cursor strings cannot be blank. Caller-supplied correlation and idempotency identifiers use the v1 ULID pattern. Envelope identifiers are independent of the Module's payload Identifier Kind.

Contract integer fields (`formatVersion`, `pageSize`, `offset`, `statusCode`, and `arrayLength` values) require integer JSON tokens: `1.0`, `1e0`, and booleans are invalid even when Python would compare them equal to integers. Query offsets range from 0 through 2147483647. Validation and replay preserve the numeric value of accepted Module-owned JSON, including decimal digits and exponents that would round or underflow in binary floating point. Nonzero values whose exponents exceed the Python decimal representation fail validation.

Query cursors may contain at most 4096 UTF-16 code units. A character outside the Basic Multilingual Plane counts as two units. Every cursor must be valid Unicode text without a NUL character so both heads can replay it.

Command extensions follow Core's fixed restrictions, including the key grammar, case-insensitive uniqueness, reserved keys, and the value checks for unsafe characters, control characters and injection patterns. Each call can supply up to 32 extensions, with at most 100 characters per key, 1000 UTF-16 code units per value, and 4096 UTF-8 bytes across keys and values. The synthetic create-item and rename-item vectors use `Trace-Id` and `trace-id`. Replay uses a single case-insensitive allowlist entry and verifies the original keys and values in each head's Gateway requests.

`expectedGateway.body` is the complete captured Gateway request body, including all emitted routing, Envelope, submitted Payload, and paging fields; unknown, missing, and mistyped Gateway-owned fields are rejected. The runner compares it completely with each Head's captured body. Every Command includes `messageId`, `correlationId`, and an object `payload`. Every Query includes `projectionType`; the synthetic Query pins it to `sample-items`. A non-null Query Payload is emitted, while a JSON null Query Payload is omitted from the wire body. The submitted Payload can differ from the input Payload where Core fills or removes envelope-owned properties. Supplied extensions and paging must match the expected request exactly, including paging value types. A supplied extensions map cannot be empty; omit it to supply none. Core omits empty maps from both heads' Gateway requests, and omission is the single canonical vector form. When those inputs are absent, their request fields must be absent too. Command-only and Query-only inputs and Gateway request fields cannot be mixed. A Query cannot combine cursor and offset.

`maskGenerated` may name only a generated Command `/messageId` or `/correlationId`, with `<generated>` at that location in the expected body. Caller-supplied identifiers, especially an idempotency key, remain exact. `echoRequestFields` tells the loopback script to copy selected request identifiers into its response: a Command response must echo correlation ID and may echo message ID. A Query has no request identifiers to mask or echo; its response may still contain a scripted correlation ID supplied by the Module.

Assertion paths are RFC 6901 JSON Pointers into the canonical result document; the empty pointer addresses the whole result. The operators are `equals` (JSON structural equality), `exists` (boolean value), `arrayLength` (nonnegative integer value), and `contains` (array member, object field subset, or string fragment). JSON equality compares integer, decimal and exponent encodings by numeric value and distinguishes booleans from numbers. Every assertion requires a value and every call needs at least one assertion. A Command can assert `/status` and a postcondition Query can assert actual `/document` content. Paging cases should request a non-default page size and subsequent cursor and assert contents, not just a successful status.

## Offline sample gate

Install the test tooling dependency with `python3 -m pip install -r tools/conformance-vectors/v1/requirements.txt` (use a virtual environment if required). The repository's pinned .NET SDK and root-declared Builds submodule must be available for packing. From the repository root:

```sh
# Local development defaults to Debug.
bash tools/conformance-vectors/v1/run-sample-validation.sh

# The independent conformance-vector-contract CI job uses Release.
bash tools/conformance-vectors/v1/run-sample-validation.sh Release
```

Build the solution in the selected configuration before running this gate. The script packs the existing sample Contracts build into a temporary workspace without restoring it, runs the validator and runner tests, then validates all three examples against the packed `Hexalith.McpCli.Sample.Contracts` version `1.0.0` artifact and expected identity. It prints the result and artifact SHA-512 as `sha512-` plus base64, matching the runner's NuGet restored-package hash format. On POSIX, the fallback test runs two isolated NuGet restores from temporary local feeds. The gate needs no running Gateway or AppHost.

For the focused Python checks alone:

```sh
python3 -m unittest discover -s tools/conformance-vectors/v1 -p 'test_*.py'
```

## Module author approval

1. Store the vector set in the owning Module repository and name the owning Contracts package ID, and the version you authored against, in every vector. Use postcondition Queries to assert a Command's observable effect without submitting that live Command twice.
2. Cover every Operation Shape your Catalog uses, give each Operation kind you declare at least one live vector with a companion plan in `tools/live-topology/plans-current/<operation>.json`, and ensure every declared Operation Shape has live coverage through either a companion plan in `tools/live-topology/plans-current/` or a verified declarative independent-proof binding in `tools/live-topology/independent-live-proofs-current.json` (bound to an entry in `ci.INDEPENDENT_CASES` and the approved vector's exact SHA-256). Test each Operation's handler semantics, routing strings and wire types in your Module repository. Decorate only Operations you consent to expose to agents and operators without human confirmation; never decorate UI-only or confirmation-required operations.
3. For a new enrollment, the live Command vector must:
   - create an aggregate in a prerequisite;
   - submit a second Command to it with a caller-supplied idempotency key;
   - read the effect back with a postcondition Query.

   The CI gate checks that each declared Operation kind has a plan-backed live vector and that every declared Operation Shape has either a companion live plan or a verified independent live proof binding in `tools/live-topology/independent-live-proofs-current.json`. The second-Command scenario is an authoring and approval rule. The current `parties.update-party` and `tenants.update-tenant` vectors use canonical caller-supplied ULIDs and assert the exact key in the Gateway request and both heads' results.
4. Obtain that immutable artifact and run the shared validator against it. No Head, Catalog assembly loading, Gateway, or AppHost is required for author approval:

   ```sh
   python3 tools/conformance-vectors/v1/validate.py \
     --artifact /path/to/Owner.Contracts.1.2.3.nupkg \
     --expected-package-id Owner.Contracts \
     --expected-package-version 1.2.3 \
     /path/to/module/vectors/*.json &&
   python3 - /path/to/Owner.Contracts.1.2.3.nupkg <<'PY'
   import base64
   import hashlib
   import sys
   from pathlib import Path

   artifact = Path(sys.argv[1])
   digest = base64.b64encode(hashlib.sha512(artifact.read_bytes()).digest()).decode("ascii")
   print(f"sha512-{digest}  {artifact}")
   PY
   ```

5. Resolve every finding and rerun until exit 0. Invalid or incompatible vectors exit 1, with source, location, and reason diagnostics; reports print as `reported: …` stderr lines without changing the exit code. CLI usage errors exit 2. Package identity comes from the artifact's root `.nuspec`, never a project file.
6. Record maintainer approval with `formatVersion: 1`, the vector repository revision, validator revision, owning package ID and the version the vectors were authored against, the validated artifact location and NuGet-compatible `sha512-` base64 hash, exact validation command, successful output/exit code, and approving maintainer. That hash is author evidence only: McpCli's `approval.json` binds the inventory and vector hashes and must not bind an artifact hash. Re-approval is needed only when vector bytes or the inventory change. The temporary sample artifact is illustrative evidence only.

The current Parties and Tenants receipts retain their initial owner approval
references and link to the approved Story 5.27 scope for the two keyed vector
amendments.

Approval establishes format, script consistency, and artifact identity compatibility. It does not establish that an Operation exists in the owning Catalog, that its kind or Payload matches the decorated Contracts schema, or that a handler produces the scripted semantic result. Those checks belong to the downstream gates below.

## Runner handoff

The reusable entry point `validate_vectors(paths, artifact, expected_package, expected_shapes, reports)` applies the same schema, consistency, and artifact checks as the CLI. `expected_shapes` maps each canonical restored Catalog operation name to its Operation Shape key; the validator fails an uncovered shape, a duplicate vector and a vector whose operation is absent, and appends version differences to `reports`. On the CLI, `--operations-file` takes the same JSON object; the former array of names is refused with exit 1. The validator itself has no production Catalog dependency and never derives a shape.

**Story 4.11** implements production restored-package rechecks and deterministic cross-head parity. Before execution, the runner supplies the restored flagged production package ID and version to the shared validator (`--expected-package-id` and `--expected-package-version` on the CLI), checks shape coverage and kinds against the owning Catalog, and checks Payload compatibility. A different package ID fails; a different version is reported. The runner also verifies that the immutable artifact matches the package restored into the host.

The Linux conformance lane runs the sample parity gate, which is also available as `bash tools/conformance-vectors/v1/run-sample-loopback.sh`. It packs the sample and Abstractions into a temporary feed, generates nuspecs in that workspace, and restores and builds the test-only host with private build outputs. It validates all three vectors and executes each through separate CLI and MCP stdio processes. The generated manifest contains only the flagged sample package. The test host invokes the actual CLI/MCP composition through a reflection adapter. The runner compares the immutable artifact's SHA-512 with the package restored into that host.

Sample, process-fixture and standalone candidate restores write into a private
`NUGET_PACKAGES` directory and reuse the configured global package cache as a
NuGet fallback. The normal HTTP cache and dependency audit settings apply. If a
local feed package would collide with a cached archive of different bytes, the
POSIX fallback overlay omits the entire package ID. Platforms without the
symlink overlay can restore entirely into the private cache. A missing global
cache also uses private restore. A byte-identical archive can be resolved from
the fallback and must pass the same assets, metadata and archive hash checks.

`run_loopback.py` drives both Heads out of process. For every vector it compares discovery documents, invokes each prerequisite, invocation, and postcondition against separately reset HTTP response scripts, checks semantic result assertions, compares complete captured Gateway requests and their required fields, and checks malformed-Payload error parity without a Gateway request. Only generated Command message and correlation ULIDs are masked; caller-supplied values remain exact. The single-package entry point supports standalone candidate replay. Enrollment invokes `run_catalog` once against the complete production manifest with every approved vector. All prerequisite, invocation and postcondition kinds, payload schemas, envelope arguments and complete expected requests pass Core validation before a replay gateway starts. Payload JSON has Core's depth limit of 64, counted independently of the vector framing. An isolated profile allowlists only the vector extension keys. Required success/error result fields, supplied identifiers and key omission are checked independently of head equality. Passing offline author approval does not require running this parity gate.

After preflight, replay runs up to three independent vectors at a time. Each vector owns its Gateway scripts and evidence files. Generated Command message IDs must be unique across the full replay, and success lines follow input order.

**Story 4.13** owns the separate live EventStore/Aspire semantic lane. It rechecks the approved vectors against the restored owning package using the shared validator, runs each approved live vector (one with a companion plan) once, and verifies actual Query contents and persistent Command effects. Each module needs at least one plan-backed live vector per declared Operation kind, and live coverage for every declared Operation Shape through either a companion plan in `tools/live-topology/plans-current/` or a verified declarative binding in `tools/live-topology/independent-live-proofs-current.json` (bound to `ci.INDEPENDENT_CASES` and the approved vector's exact SHA-256); an additional vector without a plan runs in loopback only, and any orphan plan or missing, malformed, mismatched, duplicate, overlapping or orphan independent proof fails the live preflight. The synthetic sample's scripted Query response illustrates assertions; it does not prove a real handler's persistent effect. Live Commands are not submitted twice solely for cross-head byte equality.

The active cohort replays all 25 approved vectors through both heads. Eight of those vectors have [current live companion plans](../../live-topology/README.md#complete-semantic-lane), and `projects.describe` is accounted for by a verified independent live proof binding to `projects-qualification` in `tools/live-topology/independent-live-proofs-current.json`.

## Exact artifact and enrolled-module gates

`verify_artifact.py --artifact <Contracts.nupkg> --output <evidence-directory>
[--inventory <approved-inventory.json>] [--expected-hash <sha512-of-a-candidate>]
[--accepted-lint <module>-accepted-lint.json]
<vector.json>...` creates an isolated generic host around that exact package.
The verifier uses the Builds catalog declared by the owning root. In a
superproject, its root-declared catalog takes precedence over a nested tree.
It verifies restored bytes, Operation Shape coverage from the host's
`--manifest-catalog`, strict discovery, every operation's description lint, and
complete CLI/MCP replay without removing Query postconditions. The optional
`--expected-hash` checks a standalone candidate; enrollment never passes one.
`verification.json` records artifact dependency versions, the evidence limit,
each covered `shapes` entry (module, opaque key, operations and covering vectors)
and the `reported` array; candidate dependency overrides do not enroll a package.
An optional inventory runs the same strict C# coverage checker as Core.Tests; its
`reported: …` stderr lines join the receipt's reports.

The `enrolled-module-conformance` CI job evaluates every flagged production
PackageReference, requires its exact restored `.nupkg`, and calls
`check_enrolled.py`. Each package needs a directory
`tools/conformance-vectors/v1/current/modules/<PackageId>/` containing complete
`*.vector.json` files and `approval.json` with `packageId`, `version` (the
version the vectors were approved against), `module` and an owning-maintainer
`approvalReference`, plus `inventorySha256` (the lowercase SHA-256 of the exact
approved inventory input) and `vectorFilesSha256`: an exact map of relative
`*.vector.json` names (including subdirectories) to lowercase SHA-256 hex digests.
Added, removed, renamed or changed vectors require fresh approval. A receipt with
a top-level `artifactHash` fails: an ignored field would look like a binding, so
the receipt binds only the inventory and vector hashes. Restored-package integrity
is the artifact binding: the NuGet restore content hash must match
`project.assets.json` and cache metadata, and differing archive bytes need a
matching `.nupkg.sha512` sidecar. A receipt `version` that differs from the restored
package is reported and the vectors still run. The module also needs its approved
release inventory under `tools/inventory-coverage/v1/<module>-approved.json`.
Missing vectors, receipt, inventory, shape coverage or approval fail; the dependency
gate remains independent. Inventory bytes must match the approved digest before
verification, and the verifier checks that digest again when freezing its input.
Package IDs and their approval directory names compare case-insensitively.
`enrolled.json` lists every package's covered `shapes` and a deduplicated
`reported` array; `check_enrolled.py` prints each report it adds as a `reported: …`
stderr line, and its summary names the shape and report counts.
`Hexalith.Parties.Contracts` 1.5.1 has all seven vectors and its approval receipt
under `modules/Hexalith.Parties.Contracts/`. `Hexalith.Tenants.Contracts`
7.0.5 has fourteen vectors with only package-version metadata refreshed and its
approval receipt under `modules/Hexalith.Tenants.Contracts/`. That receipt links the
[automated 7.0.5 approval evidence](../../../evidence/release-maintenance-20261106/tenants-7.0.5/approval.json);
the [7.0.4 approval evidence](../../../_bmad-output/implementation-artifacts/evidence/story-4-18/tenants704-public-artifact/approval.json)
records the exact source, archive, inventory and vector hashes, strict validator
result, authenticated account and delegated Codex identity. The approval evidence
files keep the archive hashes they recorded; the receipts no longer bind them. The user explicitly
authorized bypass of human validation; no separate human review or actual
operator-client session is claimed. Historical local-candidate hashes and sources
remain identified as historical evidence.

Tenants commands and cross-tenant reads (`tenants.list-tenants` and
`tenants.get-user-tenants`) declare `platform:tenants`. Single-tenant reads
(`tenants.get-tenant`, `tenants.get-tenant-users` and `tenants.get-tenant-audit`)
use an explicit canonical tenant matching the payload's `TenantId` aggregate;
an explicitly supplied aggregate must match that payload value. The current
module has no fixed `system` scope. These scopes come from the built catalog;
Gateway authorization and persistent effects retain their separate live gates.
The former 5.10.0 enrollment and separate normal 5.10.1 provenance-repair release
remain historical evidence.

Passing replay establishes transport envelopes and result/error parity against
a scripted Gateway. It supplies no live authorization, domain-effect or retirement
approval. Protected publication and verification of published bytes precede
production enrollment.

The replay host check uses its restore assets (the default project `obj/` path,
or explicit `--assets`) to bind the NuGet restore-content hash in `.deps.json`
to cache metadata. It independently compares the cached archive bytes with the
supplied immutable artifact. Both checks apply when repository signing makes
the restore-content hash differ from the archive-byte hash.

Previously accepted lint can be supplied to `verify_artifact.py` with
`--accepted-lint <module>-accepted-lint.json`; enrolled checks select that file
from the inventory directory when present. Acceptance is exact by operation,
code and property, with a required approval reference. New findings and stale
exceptions fail. This preserves the eight accepted Tenants paging-member findings
from Story 4.8 while Parties continues to require an empty lint set.

Choose an evidence directory outside the repository's `bin` and `obj` trees.
Only one verification run can write to a given output directory at a time.
Enrollment also locks its package subdirectories through receipt publication.
Each artifact verification starts with `result: pending` and removes the old
success hash receipt. Failures retain `result: failed` and captured subprocess
logs; useful captured diagnostics also appear in CI output. Verification retains
exact inventory/lint input copies with SHA-256 hashes and records every actual
restored package identity/version, NuGet assets/cache content hashes and exact
archive SHA-512 hashes. Repository signatures can make the archive-byte hash
differ from the restore content hash; each retains its own meaning. When they
differ, the cached archive must also have an independently matching `.nupkg.sha512`
sidecar. Content metadata alone cannot authorize changed signed archive bytes.

Artifact, vector, inventory and lint input bytes are captured into retained
snapshots before host checks. Standalone candidate restore and build also use
the frozen feed. Before host checks and replay, standalone verification rechecks
the recorded NuGet package identities, archive hashes, and restore content
hashes against the pre-build receipt. This check does not inspect the built
assemblies. Receipts retain original paths, filenames and hashes. The standalone
verifier binds its host checks and replay to the captured vector digests and
rechecks the retained vectors and candidate archive before sealing its receipt.
Enrollment checks the captured vector and inventory bytes against their approved
digests before using them. Core preflight and replay use the same verified vector
bytes. Enrollment rechecks the retained inputs before sealing the child receipts.
The verification output retains local archive copies
named by `retainedInputs.artifact`;
`.gitignore` excludes these `.nupkg` files from committed evidence. Git evidence
retains artifact hashes and published package IDs/versions instead. Every
enrollment attempt invalidates previous child success/hash receipts before its
preflight. CI always uploads `enrolled-evidence`, including failed receipts,
retained inputs and subprocess diagnostics; an absent directory produces a warning.

The existing sample loopback CI path also runs `run_packaged_process_fixture.py`.
It creates a temporary repository with one flagged packaged sample and synthetic
fixture-only inventory/receipt, exercises nonempty enrollment through complete
verification/replay, verifies offline Core rejection of incompatible steps in every
position, then combines the real production enrollment with the temporary sample
and proves complete combined-manifest replay using each fixture's own build.
Standalone verification rejects a pending inventory decision through the real C#
checker before replay. A structurally valid vector with a false semantic assertion
fails with replay diagnostics and invalidates stale success.
Synthetic authority and enrollment data never enter the production repository.

## Production parity and first-construction gate

From the repository root, after installing `requirements.txt`:

```bash
dotnet restore Hexalith.McpCli.slnx
dotnet build Hexalith.McpCli.slnx --no-restore --configuration Release -warnaserror
python3 tools/conformance-vectors/v1/check_enrolled.py --output /tmp/mcpcli-story411-evidence
MCPCLI_BENCHMARK_REQUIRE_V1=true MCPCLI_BENCHMARK_OUTPUT=/tmp/mcpcli-story411-evidence/catalog-benchmark.json \
  dotnet tests/Hexalith.McpCli.Core.Tests/bin/Release/net11.0/Hexalith.McpCli.Core.Tests.dll \
  -method Hexalith.McpCli.Core.Tests.CatalogPerformanceTests.ColdConstructionProducesValidCatalogAndEnforcesSelectedBudget
```

`check_enrolled.py` uses the already-built Release ConformanceHost and its
`obj/project.assets.json`. For each package it checks the restored archive,
its static managed assembly references, full-Catalog diagnostics, strict
discovery, the owning manifest's description lint and Operation Shapes, and the
approved inventory. Managed references in each package's portable runtime
assemblies must be available in the .NET shared framework or through that
package's own resolved runtime dependency graph. This catches a missing
declaration that the combined host would otherwise satisfy from another package.
The check uses versions from the combined restore and reads static references
from the enrolled assemblies. A RID-specific provider counts only when the
running .NET host selected its file. Standalone candidate verification still
uses an independent restore, build, and replay. Enrollment verifies shared
`bin/` and `obj/` contents remain identical. The host defaults to
`ConformanceProduction=true` and reads the tool's generated manifest. The
sample script explicitly builds its fixture with `ConformanceProduction=false`.
Production replay consumes the retained artifact and vector snapshots, rechecks
their identity and bytes against the production host restore, and records complete
success documents and captured requests under `production-observations/`, including
partial observations when an assertion fails. Each head's `stderr` array preserves
redacted diagnostics in call order, including MCP startup messages from the process
that ran the call. Discovery and malformed-Payload probes also retain per-head
diagnostics, including when replay stops at a failed probe. A quiet call has an empty
string. The runner drains stderr and uses an omission marker for streams over 64 KiB.
It rejects duplicate object members at any depth in a captured Gateway request
before the request can consume a scripted response.
Standalone `run_loopback.py --evidence-dir <directory>` produces the same observations
in a new or empty directory. To bind a direct replay to known hashes, repeat
`--expected-vector-sha256 <digest>` once per distinct vector path in the same order
as the paths. Each digest must contain 64 lowercase hexadecimal characters.
Malformed or incomplete digest arguments are usage errors. If the bytes do not
match, verification fails before validation.
Standalone artifact verification records its observation directory as
`replayObservations` in `verification.json`. The root `enrolled.json` retains
completed package checks and shapes if a later package fails. Enrollment writes
the child `result: passed` and `artifact.sha512` after combined replay and the
applicable scope checks pass.

`v1-scope.json` requires `parties` and `tenants`. A missing required module fails
the default production replay command and the strict benchmark even if all
available packages pass. `check_enrolled.py --local --output <directory>` collects
available-package evidence with `result: local-only` and `fullV1Accepted: false`.
Omitting `MCPCLI_BENCHMARK_REQUIRE_V1` measures the local population and records
missing modules without enforcing the 500 ms budget or claiming full acceptance.
Hosted unit tests still verify fresh Catalog construction, required scope and
declaration diagnostics. Failures surface through the test runner without a timing
acceptance receipt. The isolated `ubuntu-latest` conformance job runs both strict
gates and retains the source-bound benchmark receipt on success. Each `fullV1Accepted` flag
in `enrolled.json` and `catalog-benchmark.json` covers only that file's replay or
construction gate. Full-v1 acceptance requires both flags to be `true` and the
enclosing CI job to pass for the same source SHA.

The benchmark starts a fresh test process, loads the production manifest assemblies
and exactly one Ulid sample assembly, and times that process's first
`CatalogBuilder.Build`. Process startup and loading those top-level assemblies are
excluded. Dependencies loaded on demand inside `Build`, construction, first-use
schema work and diagnostics remain included. There are no
warm-up builds or retries. Evidence records the assembly/module/operation population,
identifier kinds, elapsed milliseconds, 500 ms limit, missing modules and diagnostics.
The existing isolated String-kind Catalog test remains part of Core.Tests.

Current enrollment selects the authentic signed Tenants 8.1.0 Contracts artifact and
retains all fourteen approved vectors and the twenty inventory decisions byte for
byte. Version differences and the unmentioned `tenants.refresh-tenant-access`
operation are reported without failure. The new operation shares an already
approved Operation Shape, so no per-operation vector is added. Scripted replay
establishes transport parity for the approved vectors; it does not prove the new
operation's downstream repair semantics. Full remote isolated live acceptance, actual operator-client acceptance,
privacy sanitization, persisted effects and legacy retirement retain their
separate gates.

Historical qualification of Tenants 5.10.0 and the separate normal 5.10.1
five-package/container provenance repair remains bound to those versions. The
original 5.10.0 container's malformed labels remain historical failures. The
historical Ubuntu strict gate passed all 21 operations and measured first Catalog
construction plus exactly one Ulid sample at 194.5002 ms against the 500 ms limit.
The [artifact and matrix audit](../../../_bmad-output/implementation-artifacts/evidence/story-4-11/publication-20261021/parent-root-review-fixed-ubuntu-acceptance-audit.json)
binds that source, those artifacts and the named passing regressions. The earlier
Story 4.8 scratch package and 5.9.0 pin are historical and do not authorize current
published bytes.

Computed domain Query vectors may omit both `projectionType` and `projectionActorType` in the expected Gateway body. An explicit selector keeps its existing strict type and grammar checks; JSON null is not an emitted selector. The C# Catalog remains the source of Operation Shapes, including the `none` selector shape.
