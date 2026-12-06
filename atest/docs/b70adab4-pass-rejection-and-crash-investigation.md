# Rejection of b70adab4 PASS and crash investigation

> **Status:** PASS **rejected** (operator-confirmed Software Failure `#80000008`)  
> **Run:** `b70adab4-5f59-4098-b741-23eb62ed2621`  
> **Epistemic:** Distinguish operator-confirmed crash, independently verified
> evidence defects, and hypotheses about root cause.

## 1. Rejection

The functional PASS for disposable AE lifecycle run `b70adab4` is **withdrawn**.
An AmigaOS Software Failure requester (`#80000008`) was observed on the
disposable WinUAE target. A target that faults during or after the claimed
lifecycle cannot be accepted as successful genuine adoption.

Preserved failed-state / claim evidence:
`atest/evidence/raw/crash-reject-b70adab4/` (local; gitignored).

## 2. Independently verified acceptance-contract defects

These defects are verified in `ae_lifecycle_adapter.py` as merged into the
consumer claim — independent of whether ApolloExplorerSrv itself faulted:

| Defect | Observation |
| --- | --- |
| `verify_cleanup` port-only | Checks TCP `30302` closed; no filesystem or memory baseline delta |
| `cleanup` suppresses errors | Best-effort deletes; failures ignored; then `owned_paths.clear()` |
| `cleanup_safe` always True | Returns `(True, …)` unconditionally |
| Synthesised micro-app oracle | Sets `last_output = ATEST_APP_OK` / `last_rc = 0` after host protocol work so confined-shell validation passes |
| No Software Failure / health gate | No screen/alert scan; no refuse on requester |
| No crash vs orderly stop distinction | Port closed ⇒ treated as reclaim; crash can also drop the listener |
| Pre-existing staging wipe | `_best_effort_clear` recursively deletes `RAM:atest-apollo-behav`, `RAM:atest-ae`, `RAM:AEFixture` without proving session ownership |
| Cleanup dimension skipped | Result shows `cleanup: CLEANUP_NOT_REQUIRED` / stage 8 skipped — owned RAM paths never forced through framework cleanup gates |

**Conclusion:** Even without the Software Failure, the PASS was **not** an honest
daemon-lifecycle acceptance under the corrected contract.

## 3. Timeline correlation (from preserved evidence)

Approximate order for `b70adab4` (host wall ~20s):

1. **Admission / baseline** — non-fictional confined-shell ownership; resources measured (`free_bytes` ≈ 9.4 MiB in execute payload).
2. **Pre-clear** — recursive delete of staging/fixture drawers if present.
3. **Stage server** — put `ApolloExplorerSrv` → `RAM:atest-ae/ApolloExplorerSrv`.
4. **Create fixture** — `RAM:AEFixture/{marker.txt,subdir}`.
5. **Confined Shell-route** — run `ae_lifecycle_launcher`; route reports `ATEST_APP_OK`, staging cleaned, outcome PASS.
6. **Host protocol** — connect `127.0.0.1:30302`, version 1.3.0U, DIR list match, `PMT_SHUTDOWN_SERVER`, port reported reclaimed.
7. **Synthesise** — overwrite assertion oracle to `ATEST_APP_OK` / rc 0; write side JSON `genuine_lifecycle_detail.json`.
8. **Framework cleanup** — **skipped** (`CLEANUP_NOT_REQUIRED`).
9. **Record PASS** — `functional=PASS`, `tainted=false`.

Operator Software Failure observation is **not** timestamped in framework
evidence. It may have occurred during steps 5–6, during teardown after 6, or
asynchronously after the host already recorded PASS. Fail-closed policy: any
Software Failure in the session window invalidates the PASS.

## 4. Launcher / SystemTags hypotheses (not assumed ApolloExplorer root cause)

### H1 — Async `SystemTags` handle ownership (infrastructure / launcher) — **strong**

`ae_lifecycle_launcher.c` opens `NIL:` for `SYS_Input` / `SYS_Output`, starts
`SystemTags(..., SYS_Asynch, TRUE)`, then **`Close`s both handles** before
`Delay` / exit.

Under AmigaDOS, asynchronous `System()`/ `SystemTags` transfers those handles
to the new process. Closing them in the parent while the child still uses them
is a classic fault source and can produce CPU/alert failures including
`#80000008`-class Software Failures. This implicates **test infrastructure
(launcher)**, not necessarily ApolloExplorerSrv application logic.

### H2 — Race: Shell-route EndShell / staging cleanup vs async server

Launcher returns `ATEST_APP_OK` after only `Delay(150)` (~3s). Shell-route then
tears down its Shell and deletes its staging. Concurrent server init (bsdsocket
bind) may still be incomplete. Uncertain contribution.

### H3 — `PMT_SHUTDOWN_SERVER` / process teardown

Orderly protocol shutdown was reported (`listen_port_reclaimed: true`). A
Software Failure could still occur in teardown paths after the listen socket
closes. Unverified without alert capture at that instant.

### H4 — ApolloExplorerSrv latent defect

Possible but **not assumed**. Requires reproduction with a launcher that does
not close async handles and with Software Failure capture wired into the
acceptance gate.

## 5. Why confined micro-app admission cannot be the acceptance vehicle

Corrected contract requires:

- Detect Software Failure / target-health loss
- Distinguish orderly termination from crash
- Verify filesystem cleanup and baseline-relative resource reclaim
- Persist failed/uncertain disposition
- Refuse PASS when mandatory health/cleanup evidence is missing

Published `0.1.0rc1` confined-shell behavioural validation **locks** assertions to
`ATEST_APP_OK` / `return_code_equals` and admits non-fictional ownership only for
that op class. Expressing daemon lifecycle by stuffing host protocol work into
`observe_confined_shell_app` and synthesising the micro-app token **conceals**
unsupported daemon semantics. That approach is **rejected**.

## 6. Framework deficiency (stop condition)

**Gap ID:** `DAEMON_LIFECYCLE_ACCEPTANCE_CONTRACT`

**Missing (smallest reusable improvement — proposal only):**

1. First-class **application lifecycle** ownership admission for consumer
   adapters (not Echo micro-app token reuse), still refusing unrestricted EXEC.
2. Mandatory evidence kinds for lifecycle runs: target-health / alert scan,
   process/port disposition with crash-vs-orderly classification, filesystem
   cleanup verification against owned paths, baseline-relative memory reclaim.
3. Fail-closed disposition when health or cleanup evidence is absent or
   Software Failure is detected.

Until that contract exists (or an equivalent honest out-of-band harness is
separately authorised), disposable “genuine PASS” for ApolloExplorerSrv must
not be claimed via confined micro-app admission.

## 7. Consumer actions under this rejection

- Withdraw PASS from PR review text and findings.
- Mark run `b70adab4` as **REJECTED_PASS** in review evidence.
- Retain crash-preservation pack; do not treat TCP reclaim as success.
- Do not merge PR #1 as a successful genuine adoption.
