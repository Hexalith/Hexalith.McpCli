---
title: 'Require typed vector writer bootstrap evidence'
type: 'bugfix'
created: '2026-12-03'
status: 'done'
route: 'oneshot'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The live-vector runner accepts a Boolean or floating-point value as one writer activation and checks only the length of the source commit value.

**Approach:** Require exactly integer one for activation, and a string in the producer's canonical 40-character lowercase hexadecimal commit format. Retain the successful result, readiness and exact genesis backup binding checks. Test valid evidence and reject invalid types and noncanonical commit strings in the actual standalone vector path.

</frozen-after-approval>

## Implementation Notes

- The standalone runner requires exactly JSON integer `1` for `activationCount` and exactly 40 lowercase ASCII hexadecimal characters in the string `sourceCommit`, matching `ProjectionWriterBootstrap.cs`. Bootstrap and ownership receipts share the bounded unique-member JSON reader. Duplicate activation or source members are refused even when the last value is valid, and the ownership diagnostic is unchanged.
- The lane acceptance regression exercises Boolean, floating-point, string and incorrect integer activations. It accepts a valid lowercase commit and rejects 39- and 41-character lowercase hexadecimal strings as well as uppercase, non-hexadecimal, Unicode, newline-bearing and wrong-type values. Existing strict readiness and genesis-backup binding are verified by truthy non-Boolean values and a different filename with the correct digest and identical bytes. Each refused writer receipt has the expected diagnostic and cannot grant full live acceptance.
- Nine regression subcases failed with the original parser in a disposable copy. The trailing-newline subcase failed when the new full-string match was replaced with a prefix match. Four additional isolated guard mutations failed in the expected seven subcases for duplicate members, exact hexadecimal length, Boolean readiness and exact backup filename. `run-with-temp python3 -m unittest discover -s tools/live-topology -p test_lane.py -v` passed all 38 tests on the final change. The tests exercise the standalone lane and enumerate the built selector cases without starting real topology services.

## Review Triage Log

- Medium, patched: reject ambiguous duplicate members in the bounded writer receipt, including invalid-first activation and source fields.
- Low, patched: check both shorter and longer otherwise-valid lowercase hexadecimal commit identities.
- Medium, patched: prove that truthy non-Boolean readiness fails without changing the existing requirement.
- Medium, patched: prove the validator binds the entire backup reference, not only its digest.
