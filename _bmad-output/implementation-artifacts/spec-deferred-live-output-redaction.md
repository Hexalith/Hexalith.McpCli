---
title: 'Bound retained live output redaction to regular files'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Live diagnostics redaction opens and rewrites retained output by path after evidence validation. An unsafe output can block cleanup or redirect a write, and the diagnostics tree is uploadable even when a phase fails.

**Approach:** Keep the existing capture cap and credential sanitizers. Read only regular, unlinked diagnostics inside the generation without blocking, publish sanitized bytes without writing through an existing path, and withhold a generation that cannot be safely sanitized. Cover ordinary output and unsafe filesystem entries using private, synthetic fixtures, without changing receipt schemas, cancellation priorities, or CI workflows.

</frozen-after-approval>

## Implementation Notes

- Retained stdout, stderr, and XML are opened relative to directory descriptors with no-follow and nonblocking flags. The opened descriptor must be a one-link regular file. Channel limits and XML/text sanitizers are unchanged. Sanitized content replaces the leaf from a newly created private file without writing through the old inode.
- The runtime-diagnostic allowlist retains its existing selection and shares the same safe, bounded reads and atomic publication. Unrelated receipts, unselected source files, and earlier generations are not copied or rewritten.
- An unsafe tree fails redaction and is withheld from upload. Boundary retry still salvages safe diagnostics without changing the failed verdict. A missing generation after creation prevents full or remaining acceptance. Earlier setup failures still do not attempt to redact a generation that did not exist. A withholding interruption cannot replace an earlier control exception, but still takes precedence over an ordinary diagnostic failure.
- Ten focused `CiHooksTests` passed via `run-with-temp`, covering safe text/XML redaction and oversize omission, runtime-copy destination protection, static linked and nonregular trees, descriptor-bound flags and hard-link rejection, a vanished generation, early setup failure, and cancellation ordering.
- The existing boundary retry/withholding and full/remaining diagnostic cancellation scenarios also passed. Together with the early setup regression, this targeted phase run passed all three tests in 54.654 seconds. The candidate-directory refusal also passed when rechecked separately.

## Review Triage Log

- Medium, deferred: if both quarantine and removal fail, the present upload layout can still retain the failed generation. Eliminating that dependency would require keeping all raw generation output outside the upload tree until successful redaction.
- Medium, patched for the affected diagnostic tree: open the generation relative to its no-follow parent and anchor descendant traversal, copy destinations, and withholding to directory descriptors. The validated workspace and its outer ancestors remain the runner's ownership boundary.
- Medium, patched: a previously created generation is required during redaction, so disappearance in a would-be success fails the full and remaining phases. If setup failed before creation, there is nothing to redact.
- Medium, patched: apply the existing first-control-exception precedence when withholding itself is interrupted.
- Low, patched: the direct descriptor test rejects a regular file with multiple links independent of the traversal check.
