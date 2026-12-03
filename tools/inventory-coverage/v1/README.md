# Inventory coverage v1

This test-only format checks declared migration scope against the built Catalog.
The artifact and checker stay outside production source and configuration. They
are never read at runtime and do not enroll modules. The existing Core.Tests CI
lane executes the sample gate against fixture declarations and checks the
production manifest separately; neither check needs a Gateway.

Run from the repository root after the normal solution restore and Release build:

```sh
dotnet test tests/Hexalith.McpCli.Core.Tests --no-build --configuration Release
```

The project copies `sample-approved.json` to the test output. The test resolves it
from `AppContext.BaseDirectory`, so discovery does not depend on the process CWD.

## JSON v1 fields

Files use strict UTF-8, with an optional UTF-8 byte order mark. Invalid byte
sequences fail before JSON validation. Every field below is required. Objects
reject unknown fields and duplicate JSON keys at every depth. Strings must be
nonempty without surrounding whitespace; arrays must be nonempty. JSON comments and trailing commas are not accepted.

| Location | Fields and meaning |
| --- | --- |
| Root | `formatVersion`: integer `1`; `module`: canonical lowercase kebab-case module; `purpose`: `fixture` or `release`; `targets`: normalized target array; `legacyRows`: source decision array. |
| Target | `id`: stable unique target ID; `name`: unique canonical `module.operation` name; `contractType`: unique exact CLR `Type.FullName`. Names and CLR identities are compared ordinally, with no casing or whitespace normalization. |
| Legacy row | `id`: stable unique row ID; `legacyOperation`: source tool, resource, CLI operation or inventoried variant; `targetIds`: references to normalized targets; `disposition`: `replace`, `withdraw`, or `defer`; `coverage`: `include` or `exclude`; `rationale`: explicit decision reason; `approval`: decision evidence. |
| Approval | `status`: must be `approved`; `authority`: `owning-maintainer` or `synthetic-fixture`; `reference`: an evidence reference, independently verified by the owner/reviewer. |

`include` requires approved `replace`. `exclude` requires approved `withdraw` or
`defer`. An excluded target records the exact intended name and CLR identity that
must remain absent, even if that contract has never been implemented. Every
target needs at least one row reference. Multiple legacy rows may share a target;
a row cannot repeat a reference and shared rows cannot disagree about coverage.
A legacy workflow can reference multiple targets without duplicating target rows.
An exclusion does not confer permission to delete a legacy surface.

`scope-only` authority is rejected: a requesting user's scope decision cannot
establish owning-maintainer release readiness. `synthetic-fixture` authority is
accepted only for `purpose: "fixture"`; it cannot certify a release inventory.
`owning-maintainer` records the claimed owner decision, not proof of authenticity.
A passing gate proves names/types and explicit recorded decisions only. It cannot
prove source-surface completeness, approval authenticity, behavior parity,
authorization, publication readiness or retirement permission. Independent owner
evidence must establish completeness and authentic approvals; conformance vectors
cannot substitute for this coverage gate.

## Synthetic fixture certification

The approvals in `sample-approved.json` are deliberately synthetic test fixture
certifications, recorded here for this fixture alone. They certify the expected
three sample declarations, a shared read reference, and two absent synthetic
exclusions. They do not represent approvals by any domain maintainer. The two
excluded CLR names are synthetic absent types. No Parties intent, source, package,
approval or release claim is delivered or altered by this fixture.

## Comparison and diagnostics

`InventoryCoverageGate.CheckFile(path, catalog, provider, reports)` loads strict JSON,
validates scope, calls unfiltered public `ICatalog.ListOperationsAsync(module)`, and
independently reads `provider.Get(false)` for internal descriptors. Every included
name must appear once publicly and once internally with exactly the recorded
`OperationDescriptor.ContractType.FullName`. Excluded (`withdraw` or `defer`)
names/types must be absent. The inventory gates retirement, not exposure:
decorating a type is the owning maintainer's consent to expose it to agents
without human confirmation, so a cataloged operation that no inventory row
mentions is reported, never failed, when it is present on both surfaces. An
unmentioned public name with no internal descriptor, or an unmentioned internal
descriptor absent from public discovery, still fails. An operation counts as
mentioned when its name, or its descriptor's CLR type, matches any target. Any Catalog declaration error fails,
even if the surviving operations match, and the check is global: a declaration
error in any enrolled module fails every module's gate. Internal comparison uses
`CatalogProvider.Get(false)` and rejects only error diagnostics. A warnings-only
Catalog can pass when the caller supplies usable non-strict public discovery.
A strict `CatalogService` uses
`CatalogProvider.GetForDiscovery(true, availability.HasGatewayUrl)` and rejects
any diagnostic, including warnings, so its public discovery failure also fails
the gate. `EnrolledModuleCoverageTests` retains this strict public discovery policy
for the production manifest.
The test also checks that public module, list and describe JSON expose neither
contract-type fields nor mapped full CLR names.

Findings are ordinally sorted strings. Every finding begins with the supplied
file path/label followed by `:` and one of these location prefixes:

| Location prefix | Finding |
| --- | --- |
| `$:` or a JSON path such as `$.targets[0].name:` | File reading, UTF-8, JSON syntax, Unicode, document shape, field or canonical module validation. |
| `row <ID>:` | Scope decisions, approval fields, or duplicate/dangling target references. |
| `row <ID> ($.legacyRows[<index>].id):` | A duplicate row ID, with the first source location in the message. |
| `target <ID>:` | Canonical names, duplicate names/types, orphan/conflicting references, or public/internal coverage mismatches. |
| `target <ID> ($.targets[<index>].id):` | A duplicate target ID, with the first source location in the message. |
| `catalog:` | An unavailable internal Catalog, including its access error code and message. |
| `catalog <TypeName>:` | A Catalog declaration error, including its diagnostic category and message. |
| `public:` | A `ListOperationsAsync` error, missing public document, or mismatched document module. |
| `public operation <name>:` | A duplicate public entry, or an unmentioned public name absent from the internal Catalog. |
| `internal operation <name>:` | An unmentioned internal descriptor absent from public discovery, including its CLR identity. |

Messages identify the field, conflicting identity, or expected and actual value.
Invalid documents fail before comparison; malformed JSON reports
zero-based line and byte positions. Empty findings mean the recorded scope matches.
Examples from separate checks, shown in ordinal order:

```text
inventory.json:row L01: dangling target reference 'T99'.
inventory.json:target T01: public name expected 'sample.create-item' once; actual missing.
```

Reports never fail. When the caller supplies a `reports` collection, the gate adds
one ordinally sorted, file-qualified report per surface for each cataloged operation
that no row mentions and that both surfaces list:

```text
inventory.json:internal operation sample.rename-item: reported, not failed; no inventory row mentions this cataloged operation / 'Hexalith.McpCli.Sample.Contracts.RenameItemCommand'.
inventory.json:public operation sample.rename-item: reported, not failed; no inventory row mentions this cataloged operation.
```

`EnrolledInventoryCoverageGate` forwards each module's reports, and
`EnrolledModuleCoverageTests` writes them to the test output. The ConformanceHost
`--inventory <path>` adapter keeps its stdout JSON array of findings and exit code
(0 when empty, 1 otherwise) and writes each report to stderr as a `reported: …`
line; `verify_artifact.py` and the live preflight copy those lines into their
`reported` arrays.

## Future owner handoff

Keep existing Markdown inventories and session decisions as their authoritative
human evidence. Independently enumerate every source surface and variant, obtain
owning-maintainer decisions, and transcribe them into a new versioned JSON artifact
outside `src/` without inventing approvals. Intended target names alone do not
establish delivery, coverage or release readiness.

For a later owner-approved module, supply its decorated Contracts assembly to the
existing `CatalogProvider`/`CatalogService`, copy the new inventory into test output,
and call the same checker with that module's artifact. No module-specific checker
branch is needed. Use `purpose: "release"` and genuine `owning-maintainer` evidence
for release coverage; synthetic fixture authority is rejected there. Verify
approval references and source completeness separately. Enrollment, published
Contracts pins, Gateway behavior and retirement gates remain separate work.

## Enrolled production modules

`EnrolledModuleCoverageTests` reads the built production manifest and checks every
module with the generic `EnrolledInventoryCoverageGate`. Each requires
`<module>-approved.json`, purpose `release`, recorded `owning-maintainer`
decisions and exact public-name/internal-type coverage of every `include` row;
a cataloged operation that no row mentions is reported, not failed. A missing
inventory fails independently of the dependency-policy gate; synthetic fixture
approval cannot authorize shipping. The same test class runs the generic
`ShapeCoverageGate`, which requires a hash-approved vector for every Operation
Shape of each enrolled module (see the
[conformance vector contract](../../conformance-vectors/v1/README.md#operation-shape-coverage)).
The shipped manifest enrolls the verified `Hexalith.Parties.Contracts` 1.5.1
artifact. Its seven operations are checked against `parties-approved.json`.

`parties-candidate.json` transcribes the seven A1 intended targets for review. Its
five rows explicitly remain `pending` / `scope-only`, so it fails the gate. It is
not copied as an approved inventory, supplies no fresh maintainer approval and
does not replace the authoritative Markdown inventory or its N01–N04 exclusions.
Complete artifact/vector and release-scope approval is required before converting
it into a release inventory. Approval authenticity remains an owner responsibility.

`parties-approved.json` transcribes the requesting user's 2026-10-20 approval of
the exact reviewed seven-operation candidate, vectors and release inventory.
Its rows reference `evidence/story-4-10/candidate-approval.json` under the
implementation artifacts. The original pending candidate remains unchanged as
historical input. The approval retains A1's N01–N04 exclusions and C01–C08
compatibility obligations in the authoritative Markdown inventory; it does not
certify publication, live execution or legacy-host retirement. Production
enrollment uses the 2026-10-21 refreshed candidate decision and successful
protected publication, followed by verification of the exact published package
and seven mechanically version-rebound vectors. The binding and verification
receipts are linked from `tools/conformance-vectors/v1/modules/Hexalith.Parties.Contracts/approval.json`.

Description lint is checked against exact operation/code/property acceptances in
`<module>-accepted-lint.json`, each with an approval reference. New findings and
stale exceptions both fail. `tenants-accepted-lint.json` transcribes only the eight
paging-member findings already accepted in Story 4.8; it grants no new approval.
Parties has no accepted-lint file and therefore requires empty lint.
Operation-level findings without a property cannot be accepted by this format;
they must be corrected in the owning Contracts. Member exceptions do not waive
operation-level description or example requirements.
