# ApolloExplorer adoption findings — atestframework 0.1.0rc1

> **Assessment milestone:** `adoption_complete_with_findings` (wiring only)  
> **Claimed genuine PASS (`b70adab4`):** **REJECTED** — operator Software Failure
> `#80000008` + acceptance-contract defects  
> **Stop:** framework deficiency `DAEMON_LIFECYCLE_ACCEPTANCE_CONTRACT`

## Independently verified

| Item | Result |
| --- | --- |
| CrossDev | WSL `~/ApolloCrossDev` — `GCC-6.50-Stable` |
| Server / launcher builds | Produced and hash-recorded under `atest/artifacts/` |
| `b70adab4` framework result | Recorded PASS — **rejected as acceptance** |
| Adapter contract defects | Verified (port-only cleanup, synthesised `ATEST_APP_OK`, etc.) |

## F-REJECT — Withdrawn PASS / Software Failure

Operator observed Software Failure `#80000008` on disposable WinUAE.
Investigation: `docs/b70adab4-pass-rejection-and-crash-investigation.md`.
Strong infrastructure hypothesis: launcher closes `NIL:` handles after
`SystemTags(..., SYS_Asynch, TRUE)` — classic async handle ownership fault.
ApolloExplorerSrv root cause is **not assumed**.

## F1 — `ADMIT_CONSUMER_BEHAVIOURAL_OWNERSHIP`

Non-fictional custom behavioural ops are refused; only Echo/coverage/confined
micro-app ownership is admitted.

## F2 — `CONFINED_APP_ASSERTION_LOCK`

Confined-shell tests may only assert `ATEST_APP_OK` / return code — insufficient
for daemon health/cleanup oracles.

## F3 — `DAEMON_LIFECYCLE_ACCEPTANCE_CONTRACT` (stop)

Published extension surface cannot honestly carry daemon lifecycle acceptance
requiring Software Failure detection, crash-vs-orderly classification, verified
filesystem cleanup, baseline-relative reclaim, and fail-closed disposition
without concealing semantics behind micro-app admission.

**Smallest reusable improvement (proposal only):** first-class application
lifecycle ownership + mandatory health/cleanup evidence kinds (investigation §6).
Do **not** implement by stuffing protocol work into `observe_confined_shell_app`
and synthesising `ATEST_APP_OK`.
