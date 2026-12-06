# ApolloExplorer disposable lifecycle adoption — progress

> **Status:** In progress under authorised objective
> `APOLLOEXPLORER_DISPOSABLE_LIFECYCLE_ADOPTION`  
> **Date:** 2026-12-06  
> **Framework tip used:** ATestFramework `docs/ae-lifecycle-adoption-objective`
> (lifecycle.application on `main` via PR #35)

## Completed

| Item | Evidence |
| --- | --- |
| Verified disposable recovery before re-admission | Measured recovery via ATestFramework `tools/verify_disposable_target_recovery.py`; historic TAINTED `e0186352` retained in `incomplete_run_ids` |
| SystemTags async handle-ownership fix | `atest/native/ae_lifecycle_launcher.c` — parent does **not** `Close` transferred `NIL:` handles after successful `SYS_Asynch` launch; rebuilt artefact SHA-256 updated |
| Consumer lifecycle adapter (not confined micro-app vehicle) | `atest/ae_application_lifecycle_adapter.py` — `observe_application_lifecycle` + durable artefacts; rejected `ae_lifecycle_adapter.py` retained as evidence |
| Adoption harness | `atest/tools/run_ae_lifecycle_adoption.py` — session ownership + CLEAN admission gate + LifecycleRunner |
| Rejected-run evidence preserved | `b70adab4` docs / review pack unchanged |

## Open blocker (honest)

Live disposable runs fail at launcher Shell-route **Execute delivery**:

`lost Return: command still pending after submit: 'C:Execute RAM:atest-apollo-behav/run'`

Framework delivery hardening (empty line / exact command / Return confirm /
enter retry) is in place; the Execute submit still does not clear the pending
line under this session. This is treated as **test-infrastructure failure**,
not ApolloExplorerSrv protocol failure. No genuine AE PASS is claimed.

Latest attempt summaries: `atest/evidence/adoption/AE_LIFECYCLE_ADOPTION_RUN.json`
(FAIL / SETUP_FAILED / TAINTED until next measured recovery).

## Bounds retained

- No physical ApolloOS contact
- No unrestricted EXEC / manufactured evidence / admission bypass
- Reclaim clamp 64 unchanged
- AE protocol knowledge remains in this consumer tree
- Final merges reserved for explicit operator authorisation
