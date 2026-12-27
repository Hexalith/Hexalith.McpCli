# Committed proprietary-surface census

This gate rejects new proprietary MCP servers, plug-ins, CLIs and publication
entries in root-declared references. It runs with Python 3.11+ and Git; it does
not run .NET, MSBuild, a reference's scripts or any discovered executable.

```sh
python3 -m unittest discover -v -s tools/proprietary-surfaces/v1 -p 'test_*.py'
python3 tools/proprietary-surfaces/v1/check.py --output /tmp/mcpcli-census.json
```

The root references must already contain the pinned Git objects. CI reads
`.gitmodules` and gitlinks from the same parent commit, initializes only those
root declarations with recursion disabled, then runs the fixtures and scan.
Those root references are full clones, but a fresh clone holds only commits
reachable from its remote refs. A nested pin that cross-tree resolution reads
(below) must therefore be reachable from the matching root's remote refs;
otherwise it fails as `nested-object-unavailable`. Locally, an unavailable root
or object fails with a prerequisite diagnostic; the checker never initializes,
fetches or checks out anything. Every Git call that reads a repository adds
`-c protocol.allow=never`, sets `GIT_NO_LAZY_FETCH=1`,
`GIT_NO_REPLACE_OBJECTS=1` and an empty `GIT_ALLOW_PROTOCOL`, and drops the
repository-local variables that `git rev-parse --local-env-vars` lists. A
partial clone therefore cannot fetch a missing object on any Git version, even
under an inherited protocol allow list or `protocol.<name>.allow` setting,
replace refs never substitute committed bytes, and an inherited `GIT_DIR` or
object directory cannot redirect a read. That `--local-env-vars` query is the
one call that reads no repository or object; it runs without those protections
and with no inherited `GIT_` variable, and its failure is reported as
`git-unavailable`. `--workspace` and `--revision` allow
inspection of another parent checkout or commit. Reference HEADs, index files
and dirty/untracked source do not influence the inspected trees.

## Scope and signals

The gate accounts for every root declaration and reads committed blobs at its
exact gitlink. Nested gitlinks are listed and never initialized; only the
MSBuild imports and Compile sources described under cross-tree resolution read
their committed objects.
The baseline carries root provenance and the approved PS, PE, PN and FK
classifications from technical-tools migration inventory 1.0.2. Its inventory
and Story 5.1 approval receipt hashes are checked against the parent commit.

Discovery includes C#, F# and VB project identities, executable projects,
packages and project references, packed tools and command names, local
`Directory.Build.props`/targets and imports, MCP registration/tool attributes
(including F# and VB attribute forms), direct MCP server/transport construction,
System.CommandLine source, linked source files, MCP client definitions, .NET
and npm tool manifests, package/container release manifests, workflow/script
project references and literal package/container identities. Literal Docker
`--tag=value` options, executable shell scripts identified by a shell shebang,
build-push action tags, YAML flow image mappings and Kustomize `newName` image
identities are included. Both JSON server sections are inspected when present.
Workflow project matrix values are resolved per job; unresolved project-target
expressions and unsafe publication paths fail with the metadata path, while
unrelated configuration/output expressions remain outside target resolution. Outside-`src`
executables and web hosts are included. Ordinary present web/service/library
projects without a tool or MCP signal are not proprietary surfaces.

Local imports are read conservatively from committed blobs regardless of filename
extension, including literal filenames embedded in property functions and globs.
Each project uses the nearest default `Directory.Build.props` before the project
and the nearest default `Directory.Build.targets` afterward, plus their explicit
imports. More distant defaults do not contribute properties unless imported.
Unconsumed metadata, including shadowed or standalone defaults, is still parsed
and classified independently. Missing required literal local imports fail. An
absent import is optional when an `Exists` condition names that exact path,
alone or as one conjunct of a top-level `and` condition, or when the
[Exists() guard excuse](#exists-guard-excuse) proves the import never
evaluates. Otherwise a top-level `or`, an unbalanced condition, an `Exists` on
another path that is not proven absent, or a negated `!Exists` on a path that is
not proven present proves nothing. SDK-resolved imports remain distinct from
missing local blobs; nested-gitlink and escaping imports follow cross-tree
resolution. Property expansion has a 128-level budget and fails with the
metadata path when exhausted. Classification aliases and conditional imports
retain alternatives; unconditional property replacements and empty assignments
control effective package defaults. Reference item lists are split before
classification. Recursive `**/` globs include zero intermediate directories. SDK
identities come from XML declarations, including unconditional explicit
`Sdk.props`/`Sdk.targets` imports with an `Sdk` attribute; comments provide no
SDK authority. Unconsumed local props/targets declaring an
executable, packed tool, command name, MCP/CLI dependency or MCP container
identity become independent candidates, including when an import directory
cannot be resolved. SDK imports and unresolvable nested references
are never evaluated. This is a static source census: it cannot establish the
behavior of dynamically generated code or remote deployment composition.

## Cross-tree MSBuild resolution

Only MSBuild imports and Compile item sources cross a tree boundary, and each
resolution chain crosses at most once. Paths are normalized after literal
property expansion. Compile paths keep project-relative semantics; imports are
relative to their declaring file.

- **Workspace rule.** A path escaping the inspected root is normalized against
  the parent revision tree. Inside a root-declared gitlink, it is read at that
  root's committed pin from that root checkout's object store, not its HEAD or
  worktree. A path back inside the inspected root is an ordinary local path.
- **Nested rule.** A path inside a nested gitlink is read at that exact nested
  commit from the single root-declared reference whose URL equals the nested
  entry's URL in the inspected root's `.gitmodules` at the same pin. Comparison
  trims one trailing `/` and then one trailing `.git`, and ignores case only in
  the host. Relative URLs never match. As for root declarations, every section
  must be `submodule "<name>"` with a safe path; otherwise the nested
  declarations declare nothing. A missing, duplicate, malformed or ambiguous
  declaration fails as `nested-pin-unresolvable`; a commit absent from that
  root's object store, or a gitlink naming a non-commit object, fails as
  `nested-object-unavailable`.
- **Absent paths.** An import of a missing file in a substituted tree, or of a
  missing parent-tree path outside every root, is refused unless an `Exists`
  condition requires that exact path or the
  [Exists() guard excuse](#exists-guard-excuse) proves the import never
  evaluates. Such a path is absent only as `Tree.absent()` decides: a present
  parent-tree blob or directory outside every root is never read, a case
  variant or a path through a committed link is refused, a parent-tree glob
  outside every root is never listed, and a directory, a tree root or the parent
  workspace root is never a file. A local import through a committed link is
  refused as `unavailable-local-import` with its label as `target`. A local
  import or Compile glob is also refused when its pattern can reach an unopened
  nested gitlink: an import as `unavailable-local-import` and a Compile
  item as `unsafe-or-nested-compile-source`, each with its label as `target`.
- **One hop.** A substituted file's imports must stay inside that same
  substituted tree. A further escape, including one back into the inspected
  root, or a gitlink inside the substituted tree fails. A Compile item declared
  there may name files in that same substituted tree or the inspected root's own
  committed sources, which need no cross-tree read; any other tree fails. A
  glob is refused when it can reach an unopened gitlink. Recursive `**`
  patterns conservatively cover all descendants of their literal directory.
  Single-segment wildcards cover only matching path segments up to the glob depth.

Anything else, including a path above the parent root or an unavailable
workspace root object (`workspace-object-unavailable`), keeps
`unsafe-import-path` or `unsafe-or-nested-compile-source`. These errors name the
declaring metadata file in `rule` and the refused root-relative label in
`target`; a leading `../` marks a workspace label. Every substituted blob read
for a root is listed once in that repository summary's `crossTreeReads`, with
`requested` label, `resolution` (`workspace` or `nested`), source `repository`,
`commit`, in-tree `path`, `sha256` and, for nested reads, `nestedGitlink`. A
read stays listed when its file is then refused. A substituted file's import
that keeps an unresolved `$(` fails as `unsafe-import-path` with its label as
`target`; it is never name-matched against inspected-root metadata. A
substituted blob missing from its object store fails as
`workspace-object-unavailable` or `nested-object-unavailable` with the
requested label in `rule` and `target`; invalid text fails as
`malformed-text:<label>`. Substituted blobs contribute classification signals.
A compilation-closure allowance binds each substituted member by its requested
label and pinned blob hash, so a sibling or nested pin that changes, adds or
removes a member is source drift, as is any signal it adds. Publication targets
inside nested gitlinks keep `nested-publication-target`. No module name, path or
count is part of this logic.

## Exists() guard excuse

A guard only excuses an import target that is missing from every inspected tree
and would otherwise be refused as `unavailable-local-import` or an absent
`unsafe-import-path`. It never skips a present target, never removes a property
alternative and never changes classification; nothing new is recorded in
policy. An absent target is excused when either:

- **(a)** the import's evaluated condition, its own `Condition` plus an
  enclosing `ImportGroup` `Condition`, has a conjunct that proves false; or
- **(b)** the import's `Project` is exactly one `$(P)`, and every definition of
  `P` that produced that exact value is conditional and proves false through its
  own or enclosing `PropertyGroup` condition.

Only a balanced top-level `and` conjunction with no top-level `or` counts. A
conjunct proves false when it is exactly `Exists('p')` with every expansion of
`p` proven absent, or `!Exists('p')` with every expansion proven present;
parenthesized or negated groups prove nothing, and a quoted argument cannot
span quotes. Arguments are trimmed, as MSBuild trims items. An argument proves
nothing when an expansion is a `;` list of more than one item, keeps `$(`, `@(`
or `%(`, contains a `%XX` escape, or uses a property that is only conditionally
defined (so it may be empty), was defined from such a property or before a
property it names, is item metadata rather than a `PropertyGroup` definition,
or is also defined inside a `Target`. `!Exists('p/')` with a trailing `/` or
`\` is proven only for a committed directory. `Choose`/`When` conditions and
anything inside a `Target` prove nothing. Relative paths in `Import`,
`ImportGroup` and enclosing `PropertyGroup` conditions resolve from the
declaring file; a property element's own condition resolves them from the
entry project's directory, as an MSBuild evaluation of both forms shows.

An import `Project` value is trimmed too. A value that is a `;` list of more
than one item, or that contains a `%XX` escape MSBuild would decode, fails as
`unavailable-local-import` or `unsafe-import-path` with its label as `target`,
whatever its condition. The exact-path `Exists` rule uses the same conjunct
parser, trims its argument and ignores a list or escaped argument.

Proofs model the parent workspace CI builds from: the parent revision tree,
each root-declared reference checked out at its pin, and no nested gitlink
initialized. They read tree entries only, never blob content.

- **Present** means a committed regular blob or directory at that exact spelling
  in the inspected root, or in a root-declared reference at its pin. A path
  under a nested gitlink, a link, a gitlink, a glob, or parent-tree content
  outside every root is never present.
- **Absent** means no case-insensitive match for an entry or directory in that
  model: the inspected root, the root reference at its pin, or the parent tree
  outside every root. A nested path is absent only when its exact nested commit,
  read through the nested rule, has no such match. A tree root, the parent
  workspace root, a path below an unopened gitlink or through a committed link,
  a glob and a path above the parent root are never absent.
- **One hop.** A guard in a substituted file proves something only for a path in
  that same substituted tree, and a nested commit never proves presence.

Because only an absent, otherwise refused target is excused, a build-time file
such as `obj/project.assets.json`, an ignored file or a standalone layout cannot
hide committed content: a present import is always visited and every
conditional property alternative is kept. A Compile item is never excused, so a
guarded property fallback that reaches a Compile source outside every root
stays refused. Global `-p:` properties are outside the static model.

Each candidate binds an exact repository, path, kind and identity. Package IDs,
tool commands and container repositories have separate identities, including
SDK package defaults from the effective assembly/project name for packable
projects and packed-tool command defaults from TargetName or AssemblyName. Approving
a project never permits it to acquire another published name. An allowance
also limits its detection signals; a dependency consumer gaining an MCP
registration fails. Named tool exemptions apply to consumption, such as tool
installation and developer-tool manifests. Defining a local npm binary requires
an exact existing allowance even when its name matches an exempt tool. Container
images associate with an ordinary project only through its complete declared
`ContainerRegistry`/`ContainerRepository` identity. Tag and digest suffixes are
ignored for this association; registry ports and repository namespaces remain
part of the identity. Other registries/namespaces and any project with an MCP/CLI
signal remain subject to discovery. A matching project or package basename grants
no container exemption.

Captured evidence prefixes are explicit scoped data with their PE07
classification and rationale. A regular directory named `references`, `tests`
or `perf` grants no exemption. Test and qualification allowances use exact
approved identities; nested gitlinks are handled by Git object type.

The original 1.0.1 option-A amendment and receipt remain byte-identical. The
1.0.2 correction strengthens its two fixture exemptions to the complete committed
local compilation/source closure: every fixture-directory file, inherited
`Directory.Build.props`/targets, resolved local imports and linked Compile
sources, including committed glob matches outside the fixture directory.
Allowance data sets `compilationClosure: true`, keeps `sourcePrefix` equal to
the project's directory, and lists every closure file under `sources` as a
repository-relative `path` and SHA-256; a cross-tree member is listed by its
requested label, where a leading `../` marks a workspace label. Only such a
closure may name a label outside the repository. Changed inherited, imported,
linked or secondary sources and added/removed closure files fail. Imported
Compile paths use the consuming project directory unless
`MSBuildThisFileDirectory` supplies an explicit local base. Compile item aliases
and alias chains resolve to finite committed literal/glob inputs.
Byte-preserving `Copy` outputs bind their committed source bytes when
all inputs resolve; other task output, generated `obj` files, unknown directory
aliases, missing sources and unsupported item transforms remain coverage errors.
Conditional and removed item alternatives are inspected conservatively. SDK
contents remain outside the closure. Workspace and nested reference contents
enter it only through cross-tree resolution, bound by label and pinned blob
hash, and are never initialized. An unknown directory cannot be qualified from
local suffix matches alone. Cyclic/undefined aliases, more than 32 alias levels
or more than 4,096 source items fail with their metadata path.
Unresolved import globs inspect committed local suffix matches regardless of
extension. An explicit MSBuild `GetPathOfFileAbove` import follows the first
matching committed file from its starting directory upward. An exact
`Exists` or nonempty guard (matching the `Import`'s property/expression or exact
expanded value) makes a missing match optional and stops the upward walk at one
step above the inspected root (`..`) instead of reading an enclosing
parent-workspace file. Unguarded escapes, bypassable `or` guards, deeper
starting directories (`../..` and above), literal parent-tree imports,
unresolved starts, and committed links still produce coverage errors under the
same one-hop rules as literal imports. An absent fallback import (or carried
property definition in a static `PropertyGroup`) guarded by
`'$(Property)' != 'value'` is excused only when a preceding direct unconditional
`PropertyGroup` declaration or unconditional / single-idempotency-guarded
proven-present import in the same document unconditionally establishes that
exact property value (never from a nested gitlink, external `certain` property,
`Target`-modified property, or across an uninspected SDK/excluded/dynamic/cyclic
import). An exact hash-and-revision-verified `scope: "file"` exclusion skipped
by `omitted()` satisfies a local literal `<Import>` in `scan_tree` and
`compilation_closure` (clearing local property proofs at the import point)
without weakening directory exclusions or missing-file refusals.
Shell, PowerShell, batch and Dockerfile continuations are joined within each
script before publication discovery. Quoted project arguments retain their complete path,
and Docker push options do not obscure its image argument. Supported Docker
global options (including context/host) and the `image push` form retain the
complete image identity. VB registration
identifiers follow its case-insensitive language rules.

Correction 1.0.2 also records exact historical test observations at their already
approved census pins and exact captured/test metadata files. It grants no new
owner authority, directory exemption, future fixture or publication route.

## Supported static project targets

Shell target resolution supports literal assignments and property aliases,
multiline finite literal `for ... in ...` lists in their declared order, named function
calls with positional arguments, local/global function variables, literal `cd`
commands and multiline subshell directory restoration. The exact
`$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)` source-relative locator is
recognized as path spelling; its commands are never run. The resolver handles
repository-contained parent paths after a proven working directory. YAML run
steps have separate shell state, with workflow/job `defaults.run.working-directory`
and per-step `working-directory` precedence. Literal project matrix alternatives
expand into independent job blocks, with at most 256 combinations. A matrix
project expression must occupy the whole project argument; quoted paths retain
their full identity. Source tokens have no matrix decoding authority. Quoted
`dotnet` executables and literal environment prefixes retain their publication
command. Project-directory targets require
one committed project or solution; committed `.slnx` targets enumerate literal
project paths. Missing/ambiguous directories and unsupported solution formats
are refused rather than disappearing from the report.

The supported subset is deliberately bounded: at most 256 expansion choices or
loop values, 16 call levels and 8,192 visited shell statements per source.
Unknown substitutions, runtime parameters, recursive/unbounded control flow,
ambiguous conditional or short-circuit directory changes, missing directories
and targets crossing a nested gitlink retain actionable coverage errors. Shell
conditions are never executed. Inline loop bodies and command substitutions in
unquoted heredocs are explicitly refused when resolving project invocations.
Scripts without a literal `dotnet publish`, `pack` or `run` command require no
project-target dataflow; their other publication signals are still inspected.
Shell and PowerShell comment lines supply no executable state and cannot consume
the next command through a trailing continuation character. Quoted literal
heredocs supply no executable state. Conditional loops retain their uncertainty; unknown loops
invalidate a changed caller directory. Runtime reads, `unset` and unsupported
`declare`/`typeset` changes invalidate affected variables. Unsupported `printf -v`
writes, including attached `-vname` forms, invalidate the destination; an unknown
destination invalidates potentially affected state. Multiple-assignment statements
invalidate every identified assigned variable. Single-quoted function
arguments cannot borrow the authority of a variable they mention. Arbitrary
shell/PowerShell/batch evaluation,
external environment values and remote or generated source cannot establish a
committed target. Composite actions with literal caller-owned project paths
produce exact orphan publication observations when those sources are absent.
No new fixture or publication allowance follows from resolving a target.

Committed JSON inputs also support this finite literal selector spelling:
`jq -er '.payload.units | select(length == 2) | .[] | [.label, .target] | @tsv' targets.json`.
The property names and positive length are data; `-r` and `-re` are also supported.
Dotted object fields select one array and one or more ordered string fields per
row. A `while IFS=$'\t' read -r label target; do` loop with
`done <<< "$rows"` consumes an exactly bound assignment such as
`rows="$(jq ...)"` in array order. It preserves field pairing and directory
changes between iterations. The final EOF read invalidates its destinations.
No jq program, shell condition, inspected command or project is executed.

This subset requires 1–256 rows, at most 32 columns and 32 dotted field levels,
plus the existing JSON, statement and call budgets. Fields must be nonempty
strings without control characters, backslashes or shell expansion syntax;
missing fields, a failed length assertion, a scalar collection, zero rows and
reader field-count mismatches fail coverage. Inputs require an exact committed
regular blob and a proven directory. Quoted filenames retain spaces; unquoted
inputs need a safe exact shell argument. Runtime/generated inputs, unsupported
filters/options, nested roots, command/reader overrides and unknown mutations
retain explicit coverage errors. Table copies and other readers remain unsupported.

Before a selector, the resolver tracks effects in source order. It accepts the
retained shell guards, diagnostics, variable operations, proven directory
locators and directory creation; it refuses file redirections and unsupported
commands or substitutions that could change the input. Numeric descriptor
duplication such as `>&2` is harmless. A `find` deletion is accepted only for a
complete finite disjunction of literal `-name` filters that cannot match the
input basename, using ASCII filename literals and `*`/`?` wildcards, with optional
`-maxdepth` and `-type f`; other find actions or
expressions fail. Unknown helpers, wrappers and file writers cannot establish
immutable-input authority. Unknown writes to table or row variables invalidate
their targets, including conditional and short-circuit mutations. This is a
bounded source proof, with no new allowance or qualification from enumeration.

Additional committed path spellings include quoted or unquoted source-relative
`cd`/`dirname`/`pwd` locators, an optional `CDPATH=` prefix, `--` path delimiters,
`pwd -P`, and a second locator based on a previously proven script directory.
These locators apply to committed script files. A workflow run step's
`BASH_SOURCE[0]` names a runner-generated temporary script and supplies no
committed directory authority. Locator proof is refused when source mutates
its context or overrides its path builtins. Literal source tokens cannot borrow
the resolver's internal repository marker; a NUL in publication-script source
fails as unsafe text. Redirected `done` terminators preserve the
boundary between a loop and subsequent publication commands. Executable
process/command/backtick substitutions in their redirection suffix remain
coverage errors. `elif` remains
in its existing conditional branch and does not make later unconditional
assignments conditional.

PowerShell variable, cmdlet and alias evaluation remains unsupported.
Unsupported executable wrappers such as `sudo`, `nohup`, `time`, and
`env -i` retain the discovered target and an explicit coverage error.

Project-command recognition distinguishes executable tokens from shell comments
and literal diagnostic strings. Quoted executables and command substitutions,
including backticks inside double quotes, remain executable signals. Literal
heredoc contents do not affect later shell quote state or workflow matrix target
resolution. Sources with no recognized project-publication signal produce no
project-target control-flow diagnostic; this describes the census's static
scope and does not establish arbitrary runtime behavior.

Relevant JSON metadata may contain object arrays or wrapper objects. Traversal
preserves nested package, image, project and server definitions, with a maximum
depth of 32 and 4,096 object/array nodes. Scalar roots and structural arrays of
scalars fail coverage; ordinary nested configuration argument arrays remain
data. JSON Schema definitions under standard schema keywords describe metadata
and are not runtime manifests. Actual manifest fields beside those definitions
are still inspected. Malformed embedded publication entries remain actionable
errors; a fixture or evidence path grants no exemption.

## Results and exceptions

Exit 0 means all references were inspected successfully and all candidates were
approved or excepted. Exit 1 means a new identity, signal/source drift, invalid
policy/metadata, unsafe path or missing prerequisite. Stdout is the same stable,
sorted JSON document written to `--output`; stderr names rejected repositories,
gitlinks, paths and signals. Output passes the shared evidence redactor and
contains source paths and signal labels, never source snippets or credentials.
CI retains the sanitized JSON even when the scan fails. A project/file inspection
error retains other inspectable observations from that root. Its repository
summary has `inspectionComplete: false`, and its errors include the source
path and, for resolved nested/directory targets and refused cross-tree labels,
the exact target. Each repository summary also lists its `crossTreeReads`. Partial roots
never establish that an unseen allowance is stale. An allowance's source-closure
failure also retains later candidates and fails that allowance explicitly.

Removed candidates appear under `stale`; staleness alone does not fail. Scans
never rewrite baseline data or delete allowances. The report's `policy` block
binds the exact baseline and ordered amendment hashes.

A migration exception contains exactly `surface`, `owner`, `reason`, and
`expires`. `surface` has the four exact identity fields above, with no pattern
matching. Owner and reason must be nonblank and expiry must be a canonical ISO
`YYYY-MM-DD` date. Production uses today's UTC date and includes the entire
expiry day. Every exception is validated even if its target is already allowed
or absent. Malformed, duplicate or expired exceptions fail the scan.

## Versioned changes

Keep `baseline.json`, the approved inventory, approval receipt and all prior
amendments byte-identical. The baseline is the original 1.0.0 census; changes
are an append-only chain referenced by `amendments.json`.

1. Obtain the owning maintainer's specific approval. Retain its source pins,
   exact identities, source/exception scope and rationale. A planning finding,
   an unrelated receipt or a mechanical correction provides no new authority.
2. Add the next `amendments/1.0.N.json` with the census `schema`, `fromVersion`,
   consecutive `toVersion` and `previousSha256` of the preceding amendment
   (the baseline hash for 1.0.1). Its `approval` requires nonblank `owner` and
   `reason`, an ISO `date`, affirmative `decision: "approved"`, and an `evidence`
   object containing the receipt's repository-relative `path` and SHA-256.
3. Include `addAllowances`, `removeAllowances`, `addExceptions` and
   `removeExceptions`, even when empty. Removals contain exact four-field
   surface descriptors and must target existing entries. Replacement uses an
   exact removal plus a complete approved addition. For fixture exemptions,
   compute the full closure at the authorized Git pin with
   `compilation_closure(tree, project, resolver)`, where
   `resolver = Resolver(Workspace(workspace, parent, declarations(parent)), repository, tree)`,
   `tree = Tree(repository, gitlink)` and `parent = Tree(workspace, revision)`.
   Preserve every returned source hash rather than copying only the project's
   own directory. Without a resolver, cross-tree imports and sources are
   refused. Policy loading validates a retained v1 fixture receipt without
   workspace context, so a cross-tree path in that fixture's metadata is refused
   and policy loading fails closed.
4. A new approval receipt uses
   `schema: "mcpcli-census-amendment-approval/v2"`, `decision: "approved"`, and the same
   `owner` as the amendment header. Its `authority` is a nonempty array of
   `{ "path": "...", "sha256": "..." }` bindings to existing approved inventory
   or previously validated census approval JSON in this same lineage. An authority
   must exactly match committed baseline provenance or a previously validated
   receipt binding; an untracked authority file or an incomplete receipt cannot
   nominate itself. Inventory authority must bind the complete approved root/pin
   map. Hashes and approved decisions are checked; merely naming a receipt
   confers no authority. Its `authorization` must match the
   amendment's complete mutation arrays exactly, including all allowance
   fields, source hashes and exception owner/reason/expiry scope:

   ```json
   {
     "addAllowances": [],
     "removeAllowances": [],
     "addExceptions": [],
     "removeExceptions": [],
     "addExclusions": [],
     "addRoots": []
   }
   ```

   Include `addExclusions: []` in the receipt even when that optional array is
   absent from the amendment. Optional `addRoots` admits new direct roots using
   exact `{ "repository", "gitlink", "classification", "owner" }` records
   validated against existing roots (rejecting duplicates, overlapping paths,
   invalid gitlinks or blank owners/classifications); whenever `addRoots` is
   present in either the amendment or the v2 receipt `authorization`, both must
   carry the exact same array. Prior v2 receipts (`1.0.2`–`1.0.13`) without
   `addRoots` remain valid and byte-identical. Rejected, malformed, non-JSON,
   unrelated and differently scoped receipts fail. The retained v1 receipt format
   is limited to the original exact fixture scope and its committed historical
   receipt; an untracked v1 receipt is refused. `legacy-receipts.json`
   additionally freezes the exact retained receipt path/hash against this
   baseline's SHA-256. Committing a newly fabricated v1 receipt does not add it
   to that registry. The registry adds no allowance or new owner authority;
   preserve its bytes alongside the prior lineage and use v2 for future
   amendments.
5. If existing approval covers a captured or deliberately malformed metadata
   file, use an exact hash-bound entry in the amendment's `addExclusions`.
   Include `repository`, `prefix` (the complete file path), approved `row`,
   `classification`, `owner`, `reason`, `scope: "file"` and its `sha256`.
   Optional `additionalSha256` lists only separately inspected, explicitly
   authorized byte versions of that same file. Bind the inspected pins in the
   approval evidence. These entries match no sibling or future file; changed
   bytes fail. A directory name or a discovery finding does not authorize one.
   A current classification of an existing opaque build/test helper may additionally
   bind `sourceRevision` to the exact inspected 40-character lowercase Git commit.
   This field is valid only for an exact `scope: "file"` exclusion. Both that pin
   and the file hash must match. A later repository pin refuses even when the
   helper body stays unchanged, so release-specific source review grants no future
   helper or target authority. The approval receipt records the unmodeled runtime
   expressions and the limits of the classification; enumeration or hashes do not
   prove runtime behavior. These entries add no proprietary implementation.

   To approve a refreshed version of an already excluded file, add another
   exact-file entry for the same `repository` and `prefix` in a later amendment.
   Keep the same `row` and `classification`. Append-only amendments record those
   separately authorized versions; there is no removal operation for exclusions.
   The checker accepts only their explicitly recorded hashes at their applicable
   source revisions, so an entry without `sourceRevision` still matches the
   current pin and earlier approved bodies of that file stay approved. An unknown
   body, wrong pin, neighboring file or unrelated source still refuses, and
   earlier baseline and receipt bytes never change. A file covered by an
   exact-file entry never falls back to a directory-scope exclusion of its
   parent, so a drifted file fails even inside an excluded directory.
6. Hash the finished receipt into the amendment's evidence binding, then append
   the finished amendment path and SHA-256 to `amendments.json`. Preserve all
   prior baseline, amendment and receipt bytes. Never extend a captured prefix
   to admit a future fixture. New direct roots use optional `addRoots` in a v2
   hash-bound amendment and matching receipt; structural baseline replacements
   require an approved new baseline lineage with preserved prior data and
   provenance.
7. Run fixtures and the real scan, retain report/approval hashes, and run
   `scripts/scan-evidence-secrets.py` over retained evidence. Scanning never
   edits policy or infers approval from discovered source.

Hash-bound JSON and evidence use `.gitattributes` byte preservation so Windows
checkout conversion cannot invalidate the chain. The required CI job and each
executed initialization, fixture and scan step are also paired-release staging
and publication prerequisites. Historical bootstrap recovery keeps its existing
gates and the publication-stage job map remains separate.

Current continuation 1.0.6 preserves all canonical 1.0.1–1.0.5 records and renews fourteen exact existing files at their selected source revisions and digests. Thirteen bodies are identical; Projects CI only initializes its already-declared Builds checkout for existing G-6 fixtures. It adds no allowances, exceptions, MCP operations or publication targets. The strict Compile guard remains unchanged. External overwrite/approval assertions are preserved separately under `evidence/release-maintenance-20261112/foreign-1.0.5-assertions` as unverified documentary history. The requesting user bypassed human validation; all automated source, hash, inventory and behavior gates remain mandatory.

Continuation 1.0.8 follows the unchanged 1.0.7 owner receipt and records the
requesting user's specific 2026-11-14 approval of two EventStore observations:
the PE06 Microsoft.DotNet.ApiCompat.Tool installation and the PE09 runtime
identity probe. It binds the workflow and all eight probe compilation sources
at EventStore `d457ecd51a17b8ecc0c678b02d19d7ee92c13141`. The receipt grants
no additional surface, source renewal, publication or runtime acceptance. Local
candidate-policy checks and remaining source-drift failures are retained under
`evidence/mcpcli-current-ci-2026-11-14`; exact committed-source hosted CI remains
required.

In the 1.0.8 receipt, `approvalEvidence`, `sourcePins`, `sourceBindings` and
`sourceChecker` retain supplementary authoring/provenance information. The
unchanged validator binds the receipt bytes, validates the prior `authority`,
matches `authorization` to the complete amendment mutations, and enforces the
allowance identities, signals and declared source/compilation closures during
scanning. It does not independently dereference or enforce those supplementary
fields; they add no approval or source-revision predicate. The evidence packet's
pending proposals are not in the active amendment chain.

Continuation1.0.9 applies the current requesting maintainer's explicit delegation
to repair CI and bypass human validation. It records automated inspection of97
exact committed source bindings: eight existing allowance renewals (including the
86-member Platform closure), one exact captured-audit digest and three new exact
qualification-helper file classifications. The three dynamic PowerShell helpers
remain unmodeled by the scanner; no script execution, behavior parity, runtime,
migration or publication acceptance is inferred. The decision packet preserves
the user instruction and explicitly disclaims individual human source review.
All prior lineage/evidence stays unchanged, the scanner and refusal fixtures stay
enabled, and future source pins, neighboring files and unlisted bytes remain
refused. Local overlay results precede the new committed-source hosted scan.

Continuation 1.0.11 records the current requesting maintainer's explicit delegated dependency maintenance and CI repair, with human validation bypassed. Automated inspection renews five existing allowance closures, classifies three literal package identities in a catalog regression test, and binds seven exact captured-data or qualification-helper files. The EventStore probe and Platform Composition keep their complete current compilation closures. No scanner rule or prior authority byte changes. The receipt binds the original user instruction and exact source findings in `evidence/release-sync-current-dependencies-20261114`; it claims no individual human source review, runtime, migration or package acceptance. Fresh committed-source hosted CI and candidate-bound release acceptance remain required.

Continuation 1.0.12 records the current requesting maintainer's explicit dependency and CI maintenance delegation. Automated comparison renews seven existing exact-file exclusions at the committed reference pins: four helper bodies are byte-identical, FrontComposer quality adds two existing tooling test invocations, Projects compiler inspection selects its evaluated framework and rebuilds generated output, and the package audit remains captured data. The new receipt binds every exact source revision and digest. Prior receipts, scanner rules and runtime selections remain unchanged; no individual human review or runtime, migration or publication acceptance is claimed. Local validation cannot establish full census acceptance because five declared roots, including the legacy Conversations receipt prerequisite, are unavailable in the umbrella workspace. The complete 17-root committed-source hosted census remains required.

Continuation 1.0.13 renews five existing allowances under the same explicit dependency and CI maintenance delegation: three literal package observations in the Builds catalog test, the full eight-source EventStore probe closure, and the full 88-source Platform composition closure. It also adds one new exact external Microsoft SDK-container identity in FrontComposer's existing mutation qualification workflow; the receipt records its resource-isolation rationale and exact image/workflow binding. The SDK image is a new census identity, not a proprietary module implementation. Partial diagnostics count both source errors and rejected surfaces across the 12 available roots. All prior receipts, scanner rules, refusal guards and runtime pins remain unchanged. No individual human review or runtime, migration or publication acceptance is claimed; the full 17-root committed-source hosted census remains required.

Continuation 1.0.14 restores the full 18-root proprietary surface census gate under the requesting maintainer's explicit delegation for Story 5.14. It admits `references/Hexalith.CiCd` (`PN10`) via optional `addRoots` with standard PE07 prefixes (`_bmad-output`, `docs/implementation`, `evidence`), renews 13 drifted exact-file exclusions, adds 5 exact-file exclusions (unmodeled scripts, generated-source test project `Hexalith.Memories.IntegrationTests.csproj`, external-root `PlatformMtlsHelpers.targets`, and captured `eventstore-tests.json`), renews 11 drifted allowances with current compilation closures/source hashes, classifies 99 new surfaces across the 18 committed roots (including the 5 `Hexalith.Memories.IntegrationTests` source files and 10 `Hexalith.CiCd` template surfaces), and retires 113 stale allowances. Because `Hexalith.Memories.IntegrationTests.csproj` is exact-file excluded (bound by `sourceRevision` and `sha256`), neutral `.cs` files in that test directory rely on `scan_tree` source-signal scanning rather than a project compilation closure, while any `.cs` file carrying MCP/CLI signals becomes an unowned `source` candidate requiring exact approval. `baseline.json`, `legacy-receipts.json`, and `1.0.1`–`1.0.13` remain byte-identical. At Story 5.14 delivery, the since-retired `.github/actions/after-unit-tests/action.yml` action invoked `scripts/product_ci.py linux-census` to initialize any missing committed `.gitmodules` direct roots with `--literal-pathspecs -c protocol.file.allow=never -c submodule.recurse=false` and `GIT_TERMINAL_PROMPT=0`, execute `tools/proprietary-surfaces/v1/check.py`, and retain sanitized `census.json` in `mcpcli-linux-product-diagnostics`; `test_census.py` remains local/on-demand. Automated exact-source classification only; no individual human source review, runtime, migration or publication acceptance is claimed.

Continuation 1.0.15 records the current requesting maintainer's explicit delegated dependency and CI maintenance, with human validation bypassed. Automated comparison renews six existing exact-file exclusions at the committed Builds gitlink `bb38c3e42f48f37de76c77983e4de83d99f619b7`. Five helper bodies are byte-identical; the captured package-version audit remains schemaVersion 2 with 335 package rows and a refreshed catalog digest. Prior receipts, scanner rules and runtime selections remain unchanged; no individual human review or runtime, migration or publication acceptance is claimed. The complete 18-root committed-source hosted census remains required.

Continuation 1.0.16 records the current requesting maintainer's explicit delegated dependency and CI maintenance, with human validation bypassed. Automated comparison renews three existing EventStore compilation-closure allowances at pin `5484fae6c284cd8fe70b51bf921c5b31509b6c27` after the parent Builds catalog at `bb38c3e42f48f37de76c77983e4de83d99f619b7` changed `Directory.Packages.props`. Each closure keeps its prior path set; only the sibling catalog digest changes. Prior receipts, scanner rules and runtime selections remain unchanged; no individual human review or runtime, migration or publication acceptance is claimed. The complete 18-root committed-source hosted census remains required.

Continuation 1.0.17 records the requesting maintainer explicit Story 15 CI repair approval. Automated comparison renews six existing exact-file exclusions at the committed Builds v6.11.0 gitlink `388e2f73887dbac852fac21cd7f917ef38726eab`. Five helper bodies are byte-identical; the captured package-version audit remains schemaVersion 2 with 336 package rows (same top-level key set) and a refreshed catalog digest. Prior receipts, scanner rules and runtime selections remain unchanged; no individual human review or runtime, migration or publication acceptance is claimed. The complete 18-root committed-source hosted census remains required.

Continuation 1.0.20 records the maintainer’s explicit approval to renew six exact-file exclusions and three EventStore fixture closures for Builds v6.11.3. Five helper files are byte-identical. The dependency audit retains schema 2 and lists 337 packages. The fixture closures retain their complete path sets and bind the new shared catalog digest.

Continuation 1.0.21 records the maintainer’s explicit approval of twelve existing exact-file exclusions at six committed gitlinks. Seven files match previously classified bytes. Source comparison found that the five changed files retain their existing classifications. The receipt records the original approval question and answer, the exact TSV it referenced, and the source review. The Projects mTLS targets entry restores the existing opaque import classification for its three project consumers.

Continuation 1.0.22 records the maintainer’s explicit approval of the reviewed residual census scope. It renews 83 existing allowances using the complete current source bindings, classifies one exact Memories deployment evidence-validator reference under PE09, and classifies one exact historical Projects dependency audit as PE07 captured evidence. That report accounts for nine static observations. The receipt retains the original scope and its review attachment digests. The approval covers static source classification.

Continuation 1.0.24 records the requesting maintainer's explicit approval of the exact census repair for hosted run 47529308070. At the 18 committed root pins, it renews 20 exact-file exclusions and 83 existing allowances, and classifies 88 exact tooling, test, or metadata observations. The Projects mTLS target retains its existing scoped classification and restores inspection of its three importers. The [approval receipt](amendments/1.0.24-approval.json) binds the reviewed candidate digest, exact source pins, and complete mutations. It grants no new publication, runtime, or retirement authority and changes no scanner rules or reference pins.

Continuation 1.0.25 records the requesting maintainer's explicit delegated dependency update and CI repair, with human validation bypassed. At the 18 committed root pins, it renews 20 exact-file exclusions (including `src/PlatformMtlsHelpers.targets`, restoring full inspection of its Projects importers), renews 106 drifted allowances, retires 23 upstream-removed stale allowances, and classifies 7 exact fixture, tooling, and metadata surfaces (`Hexalith.Sample.Image`, `Hexalith.Sample.SourceTests`, the `Hexalith.Builds` `bmad-tea-framework/ci` container references, and `registry.hexalith.com/hexalith-folders-ui`). The [approval receipt](amendments/1.0.25-approval.json) binds the explicit bypass delegation, authority chain (`1.0.23-approval.json` and `1.0.24-approval.json`), exact source pins, and complete mutations. It grants no new publication or runtime authority and changes no scanner rules or reference pins.

Continuation 1.0.26 records the requesting maintainer's explicit delegated CI repair, with human validation bypassed, for the `Hexalith.CiCd`-delivered `Hexalith.Builds` v6.15.3 pin (`2a7c8063`). At the 18 committed root pins, it renews six `Hexalith.Builds` exact-file exclusions and three EventStore compilation-closure allowances binding the updated shared package catalog (`Directory.Packages.props`). The [approval receipt](amendments/1.0.26-approval.json) binds the explicit bypass delegation, authority chain (`1.0.24-approval.json` and `1.0.25-approval.json`), exact source pins, and complete mutations. It grants no new publication or runtime authority and changes no scanner rules or reference pins.

Continuation 1.0.27 records the requesting maintainer's approval to repair the census at the pinned `Hexalith.Builds` v6.16.0 revision. Six files are byte-identical to their 1.0.26 approvals. The only new classification covers the exact protected-publisher golden JSON fixture, whose pending `Demo` package is test data. Every exclusion binds a file hash and the current source revision. The [approval receipt](amendments/1.0.27-approval.json) records the source comparison and grants no runtime or publication approval.

Continuation 1.0.28 records the owning maintainer's direct approval of the 18-root census update at synced parent revision `8f60f1d5` (including `Hexalith.Builds` at `9168d852`). It renews 20 exact-file exclusions (14 byte-identical, 6 reviewed diffs, including `src/PlatformMtlsHelpers.targets` to restore Projects importer inspection and `Tools/package-version-audit.json` retaining schema 2 and the same 337 package IDs), renews 108 drifted allowances (7 unchanged-path compilation closures and 101 Platform lock/intake entries with 0 signal drifts), classifies 5 exact hash-bound non-proprietary observations across 3 actively scanned files (`Hexalith.EventStore.Admin.Cli` in `public-surface-compatibility-inventory.json`, `engine_image`/`redis_image`/`sdk_image` in `private-engine.sh`, and `cs.get` in `run_stage_p6_import.sh`), and retires 49 upstream-removed stale allowances (`stale: []`). The [approval receipt](amendments/1.0.28-approval.json) binds the `1.0.27-approval.json` authority, all 18 source pins, per-file source comparisons and unmodeled runtime limits, and exact mutations; it grants no runtime, migration, or publication approval and changes no scanner rules or reference pins.

Continuation 1.0.29 records an automated review of the 18 direct references at
`c19bcc65` under the requested dependency and CI maintenance. It renews 18
byte-identical file exclusions and the updated Builds package audit, rebinds
110 observations including six compilation closures, and classifies six new
references to Redis tooling, the .NET SDK image and the FrontComposer compiler.
The six files remain scanned. This review grants no release acceptance.

Continuation 1.0.30 records the automated review of Builds 6.22.0 delivered
at `7e0691a0`. Six existing files are byte-identical. The package audit matches
the new catalog, which is the only changed input for three EventStore fixtures.
The same file exclusions and executable classifications remain in effect.

Continuation 1.0.31 records the automated review of Builds 6.22.3 delivered
at `8d608207`. Six existing files are byte-identical. The package audit matches
the new catalog, which is the only changed input for three EventStore fixtures.
The same file exclusions and executable classifications remain in effect.

Continuation 1.0.32 renews 111 existing observations and 19 exact file
bindings across the synchronized references. It retires 37 obsolete observations.
The [automated review](amendments/1.0.32-approval.json) also binds the Builds
6.23.2 Tenants REST container backfill record to its exact revision and bytes.
Its embedded inventory lists the original 8.2.0 release artifacts. The review
covers static classification only and grants no release approval.

Continuation 1.0.33 renews five existing observations and twelve exact file
bindings. Eleven files match their earlier hashes. The Projects source setup
script now selects the Builds 6.23.2 mapper. The [automated review](amendments/1.0.33-approval.json)
covers only the listed sources and preserves their existing classifications.

Continuation 1.0.34 renews 20 exact file bindings (18 byte-identical, the
refreshed Builds 6.23.3 package audit retaining schema 2 and 338 package IDs,
and the Projects CI workflow G-6 selection update) and nine existing
observations with unchanged signals across the synchronized direct references.
It classifies two FrontComposer developer/documentation tools (`dotnet-serve`
and `FrontComposer.Docfx`) and retires two removed `.config/dotnet-tools.json`
entries (`docfx` and `dotnet-stryker`). The [automated review](amendments/1.0.34-approval.json)
covers static source classification only and asserts no release approval.

Continuation 1.0.35 renews 20 exact file bindings (19 byte-identical and the
refreshed Builds `82ffd849` package audit retaining schema 2 with 339 package
IDs, adding `Hexalith.Works.Server`) and 107 existing observations with
unchanged signals across the synchronized direct references (including the 101
Platform lock and intake JSON entries). The [automated review](amendments/1.0.35-approval.json)
covers static source classification only and asserts no release approval.

Continuation 1.0.36 renews 8 `Hexalith.Builds` exact file bindings at Builds
v6.24.3 (`f2b7186a`: 7 byte-identical and the refreshed `Tools/package-version-audit.json`
retaining schema 2 with 339 package IDs, `+0/-0`) and 3 `Hexalith.EventStore`
compilation-closure allowances (`Hexalith.EventStore.DurableTaskLookupHost`,
`Hexalith.EventStore.RuntimeIdentityProbe`, `ProductionProfileBridge`) binding
the updated `../Hexalith.Builds/Props/Directory.Packages.props` digest with
unchanged paths and signals. The [automated review](amendments/1.0.36-approval.json)
covers static source classification only and asserts no release approval.

Under the delivered [Hexalith/Hexalith.CiCd#12](https://github.com/Hexalith/Hexalith.CiCd/issues/12) switchover (closed as `completed`), `.github/hexalith-ci.json` sets `hooks: []` and gives the shared `ci` job 30 minutes, while the 90-minute `custom-linux-conformance` job runs the 900-second `scripts/product_ci.py linux-census` across all 18 committed direct roots followed by the 3300-second clean-`HEAD` `linux-conformance` check. It retains sanitized `census.json` in `mcpcli-linux-conformance-diagnostics`. The four shared Builds submodules do not limit the Linux census. It initializes its own missing roots non-recursively, independently of the Projects checkout in the 300-minute `custom-linux-live` job. The 20-minute `custom-linux-packages` job, not the census or live job, supplies the package artifact to both platform jobs. Following green six-job hosted runs (`d9fea1af` run `47671777075` and `4470b49f` run `47787129247`), the former monolithic `.github/actions/after-unit-tests/action.yml` action has been retired.
