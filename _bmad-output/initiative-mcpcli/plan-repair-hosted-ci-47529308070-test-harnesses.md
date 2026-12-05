---
title: 'Repair the hosted live discovery and macOS test harnesses'
type: bugfix
ticket: ''
created: '2026-12-05'
status: built
baseline_revision: '438351e3296766c75ceb6aeeb34bfac4f67a8b8b'
route: oneshot
route_source: auto
risk: low
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Hosted run 47529308070 did not start its Linux live tests because xUnit appended an ANSI reset to discovery JSON. The two macOS CLI assertions also supplied or expected a lexical temporary path where the test contract uses a physical path.

**Approach:** Request uncolored xUnit discovery while still parsing one complete JSON document. Use the existing independent physical-path fixture utility in the two platform tests without changing CLI output protection or weakening assertions. Success is discovering the same approved live cases and passing the two fixtures under a linked temp path, with macOS's case-variant branch checked on a hosted rerun.

</frozen-after-approval>

## Implementation Notes

- The changes are small and test-only. Use the pinned xUnit runner's `-nocolor` flag as documented in [xUnit issue 3667](https://github.com/xunit/xunit/issues/3667), with a runner stub that emits the observed suffix when the flag is missing.
- Share `tests/fixtures/PhysicalFixturePath.cs` between CLI.Tests and Manifest.Tests to resolve only the two affected CLI fixture roots independently of the CLI under test. The shared namespace avoids shadowing the existing Manifest fixture in CLI.Tests. Keep the existing platform exclusions and all assertions.
- The package job passed on an unchanged hosted retry. Conformance remains a separate ownership decision. The census reported 171 rejected surfaces and 23 source errors. Do not change any policy, pins or approval records without a reviewed exact scope and specific maintainer approval.

## Plan Change Log

## Review Triage Log


| Finding | Verdict | Route | Evidence |
| --- | --- | --- | --- |
| The supplied diff showed a Builds gitlink delta | false | reject | The delta is the pre-existing clean submodule checkout at `222c9fbdc12a2380583b3bd62c12e55e05c4b2bd`, not a product edit. The proof snapshot used the unchanged committed `f484b4f1f0b0c614ceca920e11a34cc46b4f9a51` pin. The index is untouched. |
| macOS case-variant proof remains open | medium | defer | Linux exercises the linked-path setup and all applicable CLI cases. The platform-specific theory row remains a required macOS check on a published patch. |
| Verification links use ignored local files | low | patch | The evidence links are labeled as workspace-only. Neither the artifacts nor new approval records are tracked. |

## Verification

**Commands:**

- Run the controlled Python discovery regression and existing malformed-discovery tests from `tools/live-topology/test_ci.py`.
- Restore and build the Release CLI, Integration, and Manifest test projects against the committed Builds pin. Under a linked `TMPDIR`, invoke the two CLI xUnit methods directly and verify the Integration test runner returns exactly the approved discovery JSON with `-nocolor`. Check the existing Manifest AppHost preparation tests with the moved helper. The macOS case-variant invocation is host-specific.
- Run `git diff --check` and the instruction-sync check.


**Results:** The Release builds and full Linux CLI suite passed (1,024 passed, 23 platform or conditional skips). Linked-temp testing passed both applicable CLI cases plus four AppHost preparation and 45 native catalog runtime cases. The macOS/Windows case-variant branch was skipped on Linux as before. Real pinned xUnit discovery returned exactly the 11 expected cases under a GitHub Actions-style environment. Both Python discovery regressions passed, and removing the no-color switch in memory reproduced the runner's ANSI JSON failure. Instruction sync and diff whitespace checks passed. Workspace-only evidence (not retained in a fresh clone) is available in [local checks](../../TestResults/hosted-ci-47529308070-repair/harness-checks.tsv) · [Unapproved census review scope](../../TestResults/hosted-ci-47529308070-repair/census-review-scope.json)
