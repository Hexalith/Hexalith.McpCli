---
title: 'Redact live semantic receipts before writing the checkpoint'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The live case producer only removes literal occurrences of its live bearer token from semantic receipt text. Other known credentials and structured private content from adapters may reach a final receipt or an interrupted temporary checkpoint.

**Approach:** Redact decoded receipt snapshots before serializing either output and apply the shared text redactor to emitted diagnostics. Build failure diagnostics from safe structured information without feeding sanitized data to business assertions. Keep the existing binding, receipt format, pass/fail behavior and output channels. Test completed and interrupted writes with synthetic credentials.

</frozen-after-approval>

## Implementation Notes

- The final `run-with-temp python3 -m unittest discover -s tools/live-topology -p test_live_runner.py` run passed all 34 tests, including built Core-host checks and the hard-termination fixture.

- `run_live.py` applies structured redaction to the decoded report before its UTF-8 bytes reach the temporary checkpoint. The final receipt atomically replaces from those same sanitized bytes. Exact known numeric values are also masked without rounding or quoting ordinary Decimal values. Business assertions and retry eligibility still inspect the untouched observations.
- Failed Gateway evidence retains structured code and status but not opaque upstream `detail`. Preflight, Core compatibility, malformed adapter and timeout errors retain stage, phase, transport or type without copying raw child representations. Assertion and capture failures retain their declared path and useful safe context. The shared text redactor protects both ordinary stdout lines without changing exit status or the short-credential refusal before receipt creation.
- `run-with-temp env PYTHONPATH=tools/live-topology python3 -B -m unittest test_live_runner.RunnerTests` passed all 24 cases. Ten private-copy guard mutations were rejected by their intended regressions. The interrupted-write test inspects the actual temporary bytes before replacement, while the completed receipt is accepted by the existing semantic phase verifier.

## Review Triage Log

- Medium, patched. Opaque preflight and Core validation child results no longer escape through retained exception text. Malformed adapter output has a stable live diagnostic rather than a repr fallback.
- Medium, patched. The producer fails closed before it can claim success if redaction would change required receipt identifiers, bindings or phase proof.
- Medium, patched. Exact numeric copies of known credentials are masked locally. The shared redaction API is unchanged.
- Medium, patched. A failed Gateway observation’s opaque problem detail is withheld before the first checkpoint or any formatted failure can expose it. Structured code and status still explain rejection and determine normal retry behavior.
- Low, patched. The timestamp regression expects the same `VectorError` and repeat count as the real capture validator.
