# Successor proposal after RRC Target A stop / offline reassessment

Status: **proposal only** — not authorised for live execution.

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

## Network containment limitation

Target A did **not** retain positively enforced host containment. WinUAE
`bsdsocket_emu` shares the host Winsock stack; guest `INADDR_ANY` binds are
host-visible unless a process-scoped boundary is enforced. Firewall rule
installation on this host requires elevation (Access denied without admin).
Do not claim Target A was network-isolated.

## Smallest useful next live validation

Because Target A is TAINTED and its network containment was not established,
it cannot support a valid one-sided correction comparison under the revised
contract.

**Propose:** a new bounded two-target control-versus-correction comparison
under:

1. Corrected consumer evaluator + disposition record verification.
2. Positively verified WinUAE process-scoped firewall containment
   (`contained_ready`) before any ManagedSession launch.
3. Framework pin at merged `8e54de2` (or later authorised revision).
4. Control binary `a0a164b7…`; FreeArgs-corrected binary `9427c666…`
   (or a separately recorded rebuild if product include extraction changes
   the image).
5. At most two fresh disposable AmigaOS 3.1 A4000 targets; one session each;
   decision branches unchanged; 64-byte tolerance unchanged.

Upstream FreeArgs contribution remains required if the correction resolves
reclaim relative to control; do not submit upstream before authorisation.

Neither this proposal nor Target B is authorised for live execution yet.
