---
title: 'Stage live generations privately until redaction succeeds'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Raw diagnostics are written inside the upload tree during each live run. If redaction and subsequent quarantine or removal fail, the upload can still include the raw generation.

**Approach:** Stage all live generations outside the upload tree and publish a complete generation by atomic rename only after redaction succeeds. Preserve final evidence paths, boundary seals, ordinary failure diagnostics where redaction succeeds, cancellation precedence, and final report rollback. Use synthetic fault tests to prove that failed redaction and cleanup cannot expose raw generation files. Leave the live case sequence and owned CI configuration unchanged.

</frozen-after-approval>

## Implementation Notes

- The three live entry points keep runner output and the allowlisted runtime diagnostic copies in an exclusive private workspace outside both the configured evidence root and the default upload root. The workspace and generation identities are checked before diagnostic redaction, publication, and cleanup.
- After successful redaction, descriptor-relative no-clobber rename publishes the directory at the original run ID path. A cross-filesystem or existing-destination failure never falls back to copying. Boundary and lane receipts keep their retained paths, while command receipts still preserve the literal arguments executed.
- An ordinary live failure can still publish its sanitized diagnostics. The boundary retry can salvage diagnostics but cannot change the failing verdict. Incomplete redaction never publishes the generation, and cleanup failure leaves it private instead of making it uploadable.
- Verification passed 15 distinct focused `test_ci.py` cases via `run-with-temp python3 -m unittest discover -v -s tools/live-topology -p test_ci.py` with case selectors. This includes the corrected split success case and the separately rerun secondary-note canary. The prior 17-case run also passed, including single-read sealing and final-report rollback. Full module and topology attempts were stopped under host contention and do not count as passing suites. No native live lane was run.

## Review Triage Log

- Medium, patched. Publication binds the originally opened destination directory, and staging validates canonical ancestry before allocation. Tests refuse an evidence-directory substitution and a nested alias into the default upload root.
- Medium, patched. Entry refuses an existing generation destination before starting any child. Promotion still uses atomic no-replace semantics for a later collision.
- Medium, patched. Cancellation after creating a staging child cleans the partially initialized private workspace. A cleanup interruption does not replace an earlier phase control exception, and a late cleanup error remains visible in the failed phase report.
- Medium, patched. Vector and independent failure diagnostics link to retained evidence after promotion. Command receipts retain their literal executed arguments.
- False within the owned runner boundary. The source name at publication is within the exclusive mode-0700 directory after owned children return, with its source and parent identities checked. A concurrent same-UID writer with arbitrary workspace access could also directly write to the upload tree and is not isolated by a diagnostic filesystem wrapper.
- Medium, deferred as a separate pre-existing issue. The redactor recognizes the declared stdout/stderr and XML channels, and retains structured receipts and byte-bound preflight inputs. An interrupted `run_live.py` checkpoint can leave `live-result.tmp` containing structured diagnostics not covered by the final channel redaction. Redact structured live-case evidence in its producer before writing either temporary or final receipt bytes. Keep byte-bound preflight inputs unchanged.
