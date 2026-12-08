# Contained FreeArgs comparison — host containment gate

Attempt: `contained-freeargs-comparison-2026-12-08`  
Objective: `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`

## Verdict

**Blocked before provisioning.** No disposable targets were consumed. WinUAE
process count at completion: **0**. All temporary `ATEST-AE-CONTAIN-*` rules
were rolled back. Unrelated host `WinUAE` firewall rules were preserved.

## Precise blockers

1. **Pre-existing Public inbound Block Any** rules named `WinUAE` for
   `D:\Program Files\WinUAE\winuae64.exe` conflict with the required loopback
   Allow under Block-over-Allow. Authorisation forbids modifying unrelated
   rules, so `contained_ready` cannot be sealed for the registered executable.

2. **Local refuse-path not enforceable.** On this host, program-scoped Windows
   Firewall Block rules did not refuse same-host TCP to a local non-loopback
   address (inbound or outbound), including Block `RemoteAddress Any`
   outbound. External hosts are forbidden, so the reviewed controlled probe
   cannot establish the refused traffic path here.

Either blocker alone stops the attempt under the authorised gates.

## Host-compat fixes retained in this branch

- Named-parameter installer calls (positional `[string[]]` unrolling put `::1`
  into `LocalPort`).
- Policy v3: IPv4 loopback Allow only; full IPv6 Block span
  (`::-ffff:…`); `New-NetFirewallRule` rejects `::1` Allows on this host.
- Accept Enabled Allow rules with ActiveStore `PrimaryStatus=Inactive` (WFAS
  marks redundant outbound Allows inactive when default outbound is Allow).

## Historical preservation (unchanged)

- Target A acceptance **REJECTED**, Δ**176**, disposition **TAINTED**
- Separate offline reassessment **DEFECT_DETECTION_DEMONSTRATED**
- Previous comparison closed **incomplete**; FreeArgs runtime **unmeasured**
- Reclamation tolerance remains **64** bytes
