# Contained FreeArgs comparison — host containment gate

Attempt: `contained-freeargs-comparison-2026-12-08`  
Objective: `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`

## Verdict

**Blocked before provisioning.** No disposable targets were consumed. WinUAE
process count at completion and closeout confirmation: **0**. Temporary
`ATEST-AE-CONTAIN-*` rules: **0**. Unrelated host `WinUAE` firewall rule
identities preserved on comparable fields (6/6).

`contained_ready` was **not** claimed. The Windows Firewall Advanced Security
process-scoped backend is marked **unavailable for this host**.

## Precise blockers

1. **Pre-existing Public inbound Block Any** rules named `WinUAE` for
   `D:\Program Files\WinUAE\winuae64.exe` conflict with the required loopback
   Allow under Block-over-Allow. Authorisation forbids modifying unrelated
   rules.

2. **Local refuse-path not enforceable.** Program-scoped Block rules did not
   refuse same-host non-loopback TCP on controlled local endpoints. External
   hosts are forbidden, so the reviewed refuse-path probe cannot prove
   effective containment here.

Either blocker alone stops the attempt. The failed workstation firewall
experiment must not be repeated, and existing WinUAE firewall rules must not
be modified.

## Preserved observations

- Installation of tag `rrc-contained-control` after host-compat installer
  fixes (named parameters; policy v3).
- ActiveStore shape and PrimaryStatus observations (outbound Allows were
  `Inactive`; inbound Allows and all Blocks were `OK`).
- `verify_effective_policy` conflict against pre-existing WinUAE Blocks.
- Controlled probe baseline, isomorphic-rule exercise and cross-process
  refuse-path failures.
- Elevated rollback of all comparison tags; post-rollback ATEST rule count 0.
- Firewall before/after captures and
  `firewall-preservation-comparison.json` (Protocol/LocalPort unavailable in
  the after capture).

## Host-compat code retained (not a containment claim)

- Named-parameter installer calls.
- Policy v3: IPv4 loopback Allow only; full IPv6 Block span.
- `PrimaryStatus=Inactive` accepted **only** for enabled **outbound Allow**
  rules (redundant when default outbound is Allow). Inbound Allow and all
  Block rules must remain actively `OK`.

## Historical preservation (unchanged)

- Target A acceptance **REJECTED**, Δ**176**, disposition **TAINTED**
- Separate offline reassessment **DEFECT_DETECTION_DEMONSTRATED**
- Previous comparison closed **incomplete**; FreeArgs runtime **unmeasured**
- Reclamation tolerance remains **64** bytes
