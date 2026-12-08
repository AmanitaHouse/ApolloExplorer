# Contained control-versus-FreeArgs comparison plan

Status: **blocked attempt preserved; WFAS process-scoped backend unavailable
for this host; `contained_ready` not claimed.** Closeout evidence:
`atest/docs/evidence/ae-resource-reclamation-correction/contained-freeargs-comparison-2026-12-08/`.
Isolated-guest feasibility:
`atest/docs/ae-resource-reclamation-correction-isolated-execution-feasibility.md`.

## 1. Identity and scope

- Objective: `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`
- Attempt: `contained-freeargs-comparison-2026-12-08`
- Framework pin:
  `8e54de252c8d9b790f66914f718671d52637111b`
- Platform profile: fresh disposable AmigaOS 3.1 A4000 targets only

This is a **new bounded execution attempt**. It does not reopen, overwrite,
continue or reclassify the previous Target A run. It creates new target,
session, run, evidence and disposition identities.

## 2. Previous comparison is closed incomplete

The previous comparison is closed as **incomplete**:

- Target A remains **REJECTED**, with measured reclaim **Δ176** and preserved
  **TAINTED** disposition.
- The separate offline reassessment remains
  **DEFECT_DETECTION_DEMONSTRATED**. It does not rewrite the live acceptance
  record.
- The runtime contribution of `FreeArgs` remains **unmeasured**.
- Positively enforced host network containment was not established for
  Target A. No retrospective network-isolation claim is permitted.
- The unused correction side of that comparison is not revived as Target B.

All previous evidence, registrations, dispositions and protected records
remain immutable inputs to preservation checks, not execution inputs.

## 3. Fixed binaries and framework

The following files existed and were independently SHA-256 verified on disk
before this plan was written:

| Role | Required path | Required and observed SHA-256 |
| --- | --- | --- |
| Control | `atest/artifacts/builds/d6b8583-a0a164b7571c/ApolloExplorerSrv` | `a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f` |
| Control rebuild cross-check | `atest/artifacts/builds/control-rebuild-d6b8583/ApolloExplorerSrv` | `a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f` |
| FreeArgs correction | `atest/artifacts/builds/freeargs-correction/ApolloExplorerSrv` | `9427c6663d494890530ace72c89bff039948064ef65d8eb6f87d0eeca0fecb3f` |

The control path is present on the `origin/main` base. The control-rebuild and
correction paths were verified immediately before this plan branch was
created, while the retained PR #5 consumer branch was checked out. They are
not materialised by this deliberately main-based documentation branch. The
reviewed PR #5 artefacts are therefore mandatory execution-tree dependencies,
and must be present and reverified before any provisioning.

The control run uses the first path, not the rebuild cross-check path. The
rebuild match corroborates the retained control identity but does not create
an interchangeable runtime input. Recalculate and retain all three digests in
preflight; any absence or mismatch stops the attempt before provisioning or
launch.

Install and execute only the non-editable ATestFramework revision
`8e54de252c8d9b790f66914f718671d52637111b`. Consumer code, launcher,
qualification profile, workload and evaluation contract are held constant;
only the server binary differs between the two roles.

## 4. Target and session budget

- At most **two fresh**, independently registered disposable AmigaOS 3.1 A4000
  targets: one control target and, only if admitted by section 7, one
  correction target.
- Allocate distinct registered loopback endpoint ports. Record both target
  and endpoint identities in write-once evidence.
- Execute strictly sequentially: control first, correction second.
- Each target permits exactly one `ManagedSession` and one boot.
- No parallel execution, reboot, retry, replacement target, recovery, hold
  clearance or reuse of any historical target.
- A target is consumed once its sole managed session is launched, regardless
  of outcome.

Provisioning and all live execution remain outside this plan-writing change.

## 5. Network-containment gate and sequential policy transitions

Use only the reviewed containment implementation:

- `atest/tools/install_ae_winuae_containment.ps1`
- `atest/tools/verify_ae_network_isolation.py`
- `atest/tools/ae_network_containment.py`

The execution tree must contain the reviewed versions from the consumer work
associated with PR #5. This plan neither merges PR #5 nor authorises bypassing
that dependency.

Pre-register these separate policy tags:

- control: `rrc-contained-control`, bound to the control target's one
  registered AmiGent endpoint port;
- correction: `rrc-contained-correction`, bound to the correction target's one
  registered AmiGent endpoint port.

Apply the following transition for each role, never both at once:

1. Establish that WinUAE process count is zero and that no stale rule under
   either comparison tag remains.
2. Install the six-rule, process-scoped policy transactionally for the exact
   registered WinUAE executable and that role's single endpoint port.
3. Use the verifier to interrogate `ActiveStore`, active profiles, conflicting
   policies, executable and UAE-configuration digests, registration,
   objective, loopback endpoint and least-privilege port binding. Retain fresh,
   sealed `contained_ready` evidence.
4. Revalidate the same binding immediately before `ManagedSession` launch and
   continuously during every target-contacting stage. Stale, changed, missing
   or ineffective containment is a mandatory stop.
5. After verified managed-session teardown and endpoint release, establish
   zero WinUAE processes, roll back that exact tag, and verify that its policy
   is absent before any next transition.

The control tag must be rolled back and zero WinUAE positively established
before the correction tag may be installed. After the final session, roll
back the correction tag and verify its absence. An install, verification,
monitoring or rollback failure is an infrastructure/containment failure; it
cannot be treated as application evidence or repaired by consuming the other
target.

## 6. Qualification and unchanged application contract

For each admitted target, in its sole boot and `ManagedSession`:

1. Retain the independent cold Stage 3 baseline.
2. Execute the bounded ADR-0015
   `Q-amigaos31-a4000-workbench-newshell` profile: one separately measured
   initialisation cycle followed by **five** complete measured qualification
   cycles.
3. Require complete durable per-cycle evidence, independently verified
   cleanup, per-cycle and cumulative Chip/Fast/total variation within 64
   bytes, and all other ADR-0015 stability and binding requirements.
4. After passing qualification, capture one fresh application-ready baseline
   in the same boot and session, bound to the retained qualification evidence.
5. Run the same ApolloExplorer `NOICON` lifecycle used by the prior
   comparison, including the same fixture/protocol assertions, orderly
   `PMT_SHUTDOWN_SERVER` termination, ownership verification and cleanup.
6. Assess application reclaim against the application-ready baseline with the
   unchanged **64-byte** tolerance.

Cold-start, initialisation, qualification, application, disposition and
teardown results remain separately reported. Qualification cannot conceal a
cold result, legitimise the unidentified initialisation allocation or relax
the application tolerance.

## 7. Control-first decision gate

Complete the control target, preserve its full evidence and disposition, and
verify managed teardown, endpoint release, zero WinUAE and policy rollback
before deciding whether to provision or launch the correction target.

The correction target may proceed only when the control outcome is either:

1. genuine `FUNCTIONAL_PASS`; or
2. an authentic **reclamation-only** failure under the unchanged contract,
   with all functional assertions passed, complete and internally consistent
   evidence, verified ownership and cleanup, a verified disposition, and
   verified teardown.

Stop the attempt without provisioning or consuming the correction target if
the control has any containment, admission, qualification, ownership,
evidence-integrity, infrastructure, disposition-verification or teardown
failure. The same stop rule applies to any failure to create or verify the
contemporaneous protected snapshot. Do not retry the control or substitute a
replacement target.

If the correction target is admitted, preserve its actual result and
disposition under the same fail-closed rules. It receives no retry or
replacement.

## 8. Comparison interpretation and upstream boundary

- A correction result within the 64-byte reclaim tolerance after an authentic
  control reclamation-only failure demonstrates recovery relative to the
  control under this bounded comparison.
- If the control is `FUNCTIONAL_PASS`, do not attribute the historical Δ176
  to `FreeArgs`; the correction run can validate compatibility but cannot
  manufacture a demonstrated recovery.
- If the correction does not recover relative to the control, record that
  result without causal overstatement or baseline adjustment.

Only if the correction recovers relative to the control may a focused
upstream FreeArgs contribution be prepared. Preparation must retain the exact
before/after identities and evidence and exclude consumer-only changes. Do
**not** submit an upstream pull request yet; submission requires separate
operator authorisation.

## 9. Evidence and preservation

Immediately before any provisioning, capture a contemporaneous protected-state
snapshot with digests covering historical registrations, disposition records,
holds, retained evidence, protected target records, binary artefacts and
relevant authority/provenance anchors. Verify it after the control session,
before any correction provisioning, and after the final rollback. Any
unexpected change is a mandatory stop.

Use write-once, attempt-specific evidence paths. Preserve every actual
preflight, policy transition, qualification, application, disposition,
session-envelope and teardown result, including failures.

Positively establish **zero WinUAE processes** before the first session,
after control teardown and rollback, before any correction launch, and after
the final teardown and rollback. Zero WinUAE between sessions is a hard gate,
not an inferred consequence of a session status.
