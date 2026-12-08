# Successor validation after RRC Target A stop / offline reassessment

Status: **authorised new bounded execution attempt** under ADR-0012
(2026-12-08), governed by the
[contained comparison plan](../ae-resource-reclamation-correction-contained-comparison-plan.md).
This document is no longer proposal-only. No live execution is recorded by
this status change, and upstream submission remains separately gated.

## Retained Target A facts (unchanged)

| Item | Value |
| --- | --- |
| Run | `2bc72b2c-c00a-4c94-ac7e-d6318ce58ed8` |
| Original acceptance | **REJECTED** (write-once; preserved) |
| Measured reclaim | **Δ176** |
| Disposition | **TAINTED** (preserved; contact still refused) |
| Teardown | verified |
| Offline reassessment | **DEFECT_DETECTION_DEMONSTRATED** |
| Ownership path mismatch | confirmed; reassessment clears it without rewriting evidence |

FreeArgs runtime effect remains **unmeasured**. Target B was not provisioned.
The prior comparison is closed incomplete; the authorised successor is a new
attempt with new identities, not a continuation or reopening of Target A.

## Network containment limitation

Target A did **not** retain positively enforced host containment. WinUAE
`bsdsocket_emu` shares the host Winsock stack; guest `INADDR_ANY` binds are
host-visible unless a process-scoped boundary is enforced. Firewall rule
installation on this host requires elevation (access was denied without
administrator rights). Do not claim Target A was network-isolated.

## Authorised bounded successor

The contained comparison plan authorises at most two new, sequential, fresh
AmigaOS 3.1 A4000 disposable targets under
`APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`, with:

1. the corrected consumer evaluator and disposition-record verification;
2. positively verified WinUAE process-scoped firewall containment
   (`contained_ready`) before and throughout each managed session;
3. framework pin
   `8e54de252c8d9b790f66914f718671d52637111b`;
4. control binary
   `a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f`
   and FreeArgs-corrected binary
   `9427c6663d494890530ace72c89bff039948064ef65d8eb6f87d0eeca0fecb3f`;
5. one boot and one `ManagedSession` per target, unchanged ADR-0015
   qualification, the same `NOICON` lifecycle and the unchanged 64-byte
   tolerance; and
6. the control-first stop/continue decision and preservation requirements in
   the governing plan.

The correction target is not a retry. It is not provisioned or consumed
unless the control outcome satisfies the plan's explicit evidence and
disposition gate.

## Upstream boundary

Upstream FreeArgs contribution preparation is permitted only if the
correction recovers relative to the control under the unchanged contract. Do
not submit upstream yet; submission requires separate operator authorisation.
