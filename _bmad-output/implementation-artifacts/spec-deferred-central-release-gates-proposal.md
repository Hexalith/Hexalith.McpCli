---
title: 'Propose central release qualification and verification gates'
type: 'chore'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Story 5.15 left two central release gaps. Windows and macOS CI test fixture archives instead of the original final pair, and a passing central verification receipt is not a dependency before the publication job enters its environment.

**Approach:** Record a proposal for the Hexalith.CiCd owners that qualifies the exact original final archive pair on Linux, Windows and macOS and gates entry to `hexalith-release` on the same candidate’s authenticated passing receipt and human decision. Preserve the stable hold, the separate environment-reviewer item, existing publication checks and CiCd ownership. Document the proposal without implementing or dispatching it.

</frozen-after-approval>

## Implementation Notes

- [Proposal](../../docs/release/central-release-gates-proposal.md) describes the two separately enforceable controls, their evidence and the non-publishing delivery cases. No workflow, configuration, source code, environment or release artifact was changed.
- `git ls-tree HEAD references/Hexalith.Builds` and `git -C references/Hexalith.Builds rev-parse 'refs/tags/v6.13.0^{commit}'` both identified `46ccf74424acb17366f556aec3222ad2b6c8d99f`. Read-only `git show` at that pin confirmed the Linux audited build, create and complete draft paths, original artifact authentication and existing publication handoff. The committed module wrapper and the product actions confirmed the verification gap and fixture-versus-final distinction.
- The pinned Builds `Github/lib/release_outcome.py:158` suppresses the outcome upload on a successful draft handoff. CiCd at its committed `d62076ce58d0b323a53526ace0c1187f3f5e1eba` expects one correlated outcome per completed attempt and uses `ready` to finalize a GitHub draft. The proposal keeps approval-pending and denied outcomes distinct from that publication path.
- Checked all eight relative proposal links and anchored headings, the spec link, and whitespace in both new files. No runtime gate was implemented or exercised.

## Review Triage Log

- Medium, patched. The verifier consumes one complete authenticated receipt set from a designated job. Other required OS results remain separately authenticated, preventing a mixed receipt set.
- Medium, patched. The gate emits the candidate tuple and evidence digest for comparison with the actual publisher handoff before deployment. An apparently successful gate with missing, malformed or mismatched inputs still refuses publication.
- Medium, patched. Persist the original qualification while awaiting the decision, teach the nightly collector to recognize pending and denied, and require a new handoff on an authorized complete-mode attempt without changing existing disabled or no-op behavior.
- Medium, patched. The authenticated companion approval hashes the strict acceptance document, candidate tuple and CI and OS receipts. The gate requires release run and artifact digest equality to the authenticated Builds outputs.
- Medium, patched. Authenticate each native OS job’s identity and conclusion, require the smoke receipt’s native OS and all hashes to agree with the job, and cover Linux relabeling and stale handoff records in the refusal cases.
