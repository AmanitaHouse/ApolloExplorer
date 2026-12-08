# ApolloExplorer qualified lifecycle acceptance plan

Status: **implemented offline; live execution not yet provisioned**

Objective: `APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`

Framework pin: `e05575f25bdce78c28340e94e3c2e1079c0192de`
(ATestFramework PR #51 head: merged PR #49 tree plus the narrow
`APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE` / `ae_application_lifecycle`
admission allowlist.)

## Scope and invariants

This objective runs one fresh, independently registered disposable AmigaOS
3.1 target in one framework `ManagedSession`. The cold Stage 3 baseline is
captured before environment initialisation: the boot Shell and warm
environment must not be closed or otherwise prepared first. Qualification
uses the ADR-0015
`Q-amigaos31-a4000-workbench-newshell` profile. Only an accepted, digest-bound
same-session qualification may establish the fresh application-ready baseline
used for ApolloExplorer reclaim assessment.

The application phase uses the consumer-owned
`ae_application_lifecycle` adapter and protocol oracle. It prepares
`RAM:atest/ae-lifecycle/`, starts the identity-bound server and launcher,
checks handshake and the `RAM:AEFixture` DIR result, requests
`PMT_SHUTDOWN_SERVER`, requires `PMT_CLOSING` plus socket closure, then removes
the session path. The historical `run_ae_lifecycle_adoption.py` remains
forensic evidence for the closed cold objective and is not an alternative
runner.

There is no fixed-port fallback, registration bypass, unrestricted EXEC,
physical-target contact, product-source modification, recovery, hold
clearance or retrospective reclassification. Historical run `289d6efd`
(reclaim delta 209,728 bytes) remains a negative reference.

## Admission and framework dependency

ATestFramework PR #51 (`e05575f`) supplies the narrow reusable admission
extension: the objective is included in
`QUALIFIED_APPLICATION_LIFECYCLE_OBJECTIVES`, and fresh targets under that
objective permit both `disposable_lifecycle` and `ae_application_lifecycle`.
The consumer preflight checks both adapters and both specifications against
that grant and fails closed. PR #51 must remain unmerged until operator
authorisation; live execution installs that reviewed head as a non-editable
package.

Although `DisposableTargetRegistry.register(..., allow_update=True)` supports
updates to a CLEAN registration, this consumer does not automatically rewrite
host admission. Provisioning the complete registration is the preferred
atomic path and avoids turning consumer execution into an authority mutation.

## Offline and live sequence

1. Install the exact VCS revision non-editably into `atest/.venv-win`.
2. Run offline pytest.
3. Run preflight without `--target`; this checks framework provenance,
   imports, AmiGent source, binary identities and TCP 30302 isolation without
   launching an emulator.
4. After the framework admission allowlist is installed (PR #51 head),
   provision one fresh target for this exact objective.
5. Run registered-target preflight. It additionally checks the adapter
   allowlist, objective scope, outside-session refusal and endpoint isolation.
6. Run the workflow. `session.cli run` owns the one boot. Qualification runs
   first; any failed result, evidence mismatch or non-CLEAN disposition blocks
   ApolloExplorer contact.
7. Build the qualified-environment admission from the retained qualification
   profile and cold Stage 3 provenance.
8. Run the ApolloExplorer specification with explicit expected SHA-256 values.
9. Reload the 11 durable artefacts, derive the disposition-aware verdict, and
   require verified process teardown and a free endpoint.

## Product source inspection at `d6b8583`

These are source-inspection findings, not new runtime results:

- **D1 appears fixed:** `DirectoryList.c` allocates each directory-list
  message per call, and caller ownership/freeing is documented. The former
  file-scope 174,080-byte allocation is absent.
- **D2 appears fixed:** `SendFile.c` allocates
  `startOfFilesendMessage` at the block base and `freeFileSendContext()` frees
  that base plus the context. The former interior-pointer free is absent.
- **D3 remains:** `ApolloExplorerServerAmiga.c::readArguments()` returns from
  both `ReadArgs` branches before `FreeArgs(rdargs)`, leaving that call
  unreachable.

No claim is made that D1 or D2 is runtime-verified by this objective until the
qualified live run is completed. D3 is recorded only; `Amiga/` is deliberately
unchanged.

## Stop conditions

Stop before application contact on any qualification failure, binding
mismatch, missing durable evidence, non-CLEAN disposition or admission
refusal. A reclaim failure remains a genuine negative result and TAINTED
disposition; it is not converted into a pass by orderly application shutdown
or absent RAM paths.
