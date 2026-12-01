---
title: '5.20 Detect unsupported Linux process supervision'
type: 'bugfix'
created: '2026-12-01'
status: 'done'
baseline_commit: '4dea2534d4b5e20765acb16753f884e43bb6160d'
route: 'oneshot'
review_loop_iteration: 0
story_key: '5-20-detect-unsupported-linux-process-supervision'
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

`LinuxTree` in `scripts/product_process.py` silently returns an empty descendant set when Linux `/proc/<pid>/task/*/children` child lists are unavailable, allowing detached descendants of a timed-out product check to survive un-reaped.

Before launching a Linux product check, establish that `PR_SET_CHILD_SUBREAPER` and procfs descendant-ownership visibility (`/proc/<pid>/stat` and readable `/proc/<pid>/task/*/children` for the current process) are available. Given a Linux environment where those facilities are unavailable, when `product_process.run` is invoked, then it refuses before launch with an actionable diagnostic, launches and orphans no child, restores any subreaper state it modified, and records the refusal in `.command.json`. Given a running or timed-out check whose ownership visibility is lost during cleanup (supervisor or live owned descendant `/proc/<pid>/stat` or `/proc/<pid>/task/*/children` becomes unavailable or unreadable while the process still exists), when cleanup runs, then it reports a cleanup failure (`cleanup: 'failed'`, populated `cleanupError`, and raised `RuntimeError`), terminates any still-running direct child, and restores subreaper state; genuinely exited threads and descendants do not trigger false failures. Given an ordinary Linux environment with an inert detached grandchild and an unrelated process, when the check times out, then the detached grandchild is reaped and the unrelated process survives. Retain the normal timeout and exit-status tests and cover the unavailable-child-list refusal and cleanup visibility-loss cases deterministically.

</frozen-after-approval>

## Implementation Notes

- Updated `LinuxTree` in `scripts/product_process.py` with injectable `PROC_ROOT` (defaulting to `/proc`) so pre-launch and cleanup procfs checks are deterministic in tests while keeping the public `product_process.run(...)` API unchanged.
- Pre-launch (`LinuxTree.__init__`) now verifies `/proc/<pid>/stat` identity and readable `/proc/<pid>/task/*/children` (requiring the current thread's `children` file and refusing missing/unreadable `children` on live sibling threads) before enabling `PR_SET_CHILD_SUBREAPER`, then verifies `PR_GET_CHILD_SUBREAPER` reports active and restores the previous subreaper value if post-enable verification or baseline capture fails. Refusal occurs before `subprocess.Popen`, launches no child, and retains the actionable `.command.json` receipt.
- Cleanup (`LinuxTree.owned`, `LinuxTree.children`, `LinuxTree.identity`) now distinguishes vanished threads/descendants from lost ownership visibility: missing/unreadable/malformed `stat`, `task`, or `children` for the supervisor, an un-reaped direct child, or a still-live descendant raises `RuntimeError`, causing `product_process.run` to terminate any still-running direct child, restore subreaper state, record `cleanup: 'failed'` and `cleanupError` in `.command.json`, and raise `RuntimeError('Product process cleanup failed; see ...')`.
- Updated `scripts/tests/test_product_process.py` to stabilize the detached-grandchild readiness wait and add deterministic tests for unavailable child lists, missing/malformed stat, failed/ignored subreaper, baseline rollback, cleanup supervisor/descendant visibility loss (timeout and normal exit), and vanished-process/thread tolerance.
- After applying 9 Blind Hunter review patches (live non-direct descendant probe on missing `stat`, raw-bytes `stat` + `<pid> (` prefix + `/proc/self` symlink check, strict ASCII positive PID parsing, consistent `expected_identity` liveness checks, typed `ctypes` `prctl` signatures + `errno` reset + checked `restore()`, protected process-group fallback termination in `run()`, atomic marker write, and expanded receipt/guard tests), all 12 tests in `test_product_process.py`, 160/160 tests in `scripts/tests`, and 15/15 disposable guard-removal mutations passed.

## Review Triage Log

- High, patched. `LinuxTree.owned` now probes `os.kill(pid, 0)` when `/proc/<pid>/stat` returns `ENOENT`/`ESRCH` for a non-direct descendant, raising a cleanup visibility-loss error if the process is still alive (returns 0 or `PermissionError`) and ignoring only genuinely exited processes (`ProcessLookupError`); covered by live and permission-denied subtests.
- Medium, patched. `LinuxTree.identity` and `_parse_children` now read raw bytes, split `stat` on `b')'`, validate the `<pid> (` prefix and ASCII post-`)` fields, and verify `/proc/self` when present as a symlink so truncated multibyte `comm` names or non-UTF-8 bytes cannot raise unhandled `UnicodeDecodeError` or slip past validation.
- Medium, patched. `LinuxTree._parse_children` now requires strictly ASCII positive integer PIDs (rejecting `0`, negative values, and non-ASCII digits) and `task` directory and `starttime` checks enforce ASCII digits.
- Medium, patched. `LinuxTree.children` now uses `_descendant_alive` consistently whether `expected_identity` is provided or `None`, and tests now exercise mid-scan vanished descendants across both `iterdir()` and `read_bytes()` branches.
- Medium, patched. `LinuxTree` now configures `prctl` `argtypes`/`restype`, resets `errno` before calls, wraps missing `CDLL`/`prctl` errors with the unsupported-supervision diagnostic, separates post-set `PR_GET_CHILD_SUBREAPER` syscall failure from an ignored set, and checks `restore()` return codes in `close()` and post-`Popen`-failure cleanup.
- Medium, patched. `product_process.run`'s fallback termination in `finally:` now signals the child's session process group (`os.killpg(child.pid, signal.SIGKILL)`) and guards fallback kill/wait so `.stdout.txt`, `.stderr.txt`, and `.command.json` are always written and `cleanup_error` is never masked.
- Medium, patched. `test_lost_supervisor_child_list_during_cleanup_reports_failure` now uses `timeout=1.0`, atomically writes both parent and process-group member PID markers, unconditionally asserts both are terminated, checks `receipt['exitCode']` and `receipt['error']`, and cleans up markers in `finally:`.
- Medium, patched. Added `_assert_prelaunch_refusal_receipt` across every pre-launch refusal subtest and added direct coverage for missing `/proc/<self>/task`, initial/confirmation `PR_GET_CHILD_SUBREAPER` failure, missing `prctl`, truncated/non-numeric `starttime`, pre-launch missing sibling `children`, and `PermissionError` listing a descendant's `task` directory.
- Low, rejected. `LinuxTree.baseline` storing PIDs without start-time identities is pre-existing before Story 5.20 and requires PID wraparound across Linux's PID space during a single check to collide with a pre-existing child of the supervisor.
- Low, patched. `test_timeout_stops_and_reaps_detached_grandchild_while_preserving_foreign_process` now writes `child.pid` via a temporary file and `os.replace` to eliminate the non-atomic marker race.
