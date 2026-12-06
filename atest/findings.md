# ApolloExplorer adoption findings — atestframework 0.1.0rc1

> **Assessment milestone:** `adoption_complete_with_findings` (wiring only)  
> **Genuine disposable milestone:** `genuine_disposable_lifecycle_pass`  
>   (run `b70adab4-5f59-4098-b741-23eb62ed2621`)

## Independently verified this session

| Item | Result |
| --- | --- |
| CrossDev on WSL | `/home/ami/ApolloCrossDev` — `GCC-6.50-Stable` / `Dev` (Makefile `Patched` absent) |
| Also present | `/mnt/d/temp/ApolloCrossDev` (scripts tree) |
| `ApolloExplorerSrv` SHA-256 | `12b837d0d83ad696153d9714e86e862e0ddc4be9676b305d966bcc26509d929d` |
| Launcher SHA-256 | `101aa5e2c54564332848d77043c778b180c2cd9adb6159fa54b85e7257df1428` |
| Genuine disposable lifecycle | PASS — start → ready → DIR → shutdown → reclaim |

## F1 — No first-class consumer behavioural ops on non-fictional adapters

| Field | Value |
| --- | --- |
| Code | `ADMIT_CONSUMER_BEHAVIOURAL_OWNERSHIP` |
| Evidence | `docs/register_adapter_lifecycle_assessment.md` |

`register_adapter` works, but `admit_capabilities` only admits non-fictional
ownership for formal-observation leases or the hard-coded confined Echo /
coverage / `observe_confined_shell_app` op set. Custom `ae_*` ops fail closed.

**Workaround used:** consumer adapter `ae_disposable_lifecycle` implements the
lifecycle inside `observe_confined_shell_app` (admission-compatible).

## F2 — Confined-shell assertion lock

| Field | Value |
| --- | --- |
| Code | `CONFINED_APP_ASSERTION_LOCK` |

`validate.py` requires `output_equals == ATEST_APP_OK` and refuses unrelated
assertions. DIR/shutdown/reclaim oracles are enforced inside the consumer
adapter and written to `evidence/adoption/genuine_lifecycle_detail.json`.

## F3 — Simulated workspace prefix (from assessment milestone)

Sim mkdir must use `RAM:atest/…` while product fixture identity remains
`RAM:AEFixture`.

## F4 — Install URL form

Bare `pip install git+https://…@v0.1.0rc1` works; PEP 508 direct-reference form
failed in this environment.

## Smallest reusable framework improvements (proposal only)

See `docs/register_adapter_lifecycle_assessment.md` §5. Not implemented in
ATestFramework under this objective.
