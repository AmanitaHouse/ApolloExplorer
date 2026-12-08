# Isolated Windows execution environment — feasibility

Attempt context: closeout of blocked
`contained-freeargs-comparison-2026-12-08` under
`APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`.

Scope of this investigation: **read-only** host capability discovery only. No
Hyper-V install, VM create/start, software purchase, host-network change,
privilege acquisition, emulator launch, target provisioning or authority
establishment was performed.

## Verdict

**No suitable genuinely isolated Windows execution environment is available
on this workstation today.**

The simplest path that could become available later is a dedicated **Hyper-V
Windows guest with no external connectivity**, but that path is not presently
ready: full Hyper-V management is not installed, no Windows guest image or VM
exists, and a new guest would be a **separate execution host** requiring
explicit onboarding authorisation. Do not begin a speculative infrastructure
development cycle under this report.

## Actual host observations

| Item | Observation |
| --- | --- |
| Host OS | Windows 11 Enterprise 10.0.22631, licensed (VOLUME_MAK, LicenseStatus 1) |
| Hardware | Intel NUC11PHi7, i7-1165G7, 8 logical CPUs, ~64 GiB RAM |
| Free disk | C: ~63 GiB; D: ~560 GiB |
| HypervisorPresent | true (host compute / WSL2 platform) |
| `vmcompute` | Running (`vmcompute.exe` present) |
| Full Hyper-V role | **Not available**: `vmms.exe` absent, Hyper-V PowerShell module absent, `Get-VM` / `vmconnect` unavailable |
| Optional feature query | Requires elevation (not performed) |
| Existing Hyper-V VMs | None discoverable |
| VMware / VirtualBox / Docker | Not present |
| WSL | Debian WSL2 **Running** (Linux guest only; not a WinUAE host) |
| Windows guest VHD/ISO | **None found** (only WSL/scratch VHDX/VHD artefacts) |
| WinUAE on workstation | Present at registered path; SHA-256 `f3e55700…3123` |
| Active adapters | Ethernet Up; multiple ZeroTier virtual ports Up; Wi-Fi disconnected |

Raw discovery artefact (local, uncommitted):
`.atestframework/ae-rrc-isolation-feasibility-raw.json` on the ATestFramework
workstation tree.

## Why current options are not suitable

1. **Workstation WFAS process-scoped containment** — already marked
   **unavailable for this host** by the blocked attempt. Must not be repeated;
   existing WinUAE firewall rules must not be modified.
2. **WSL2 Debian** — cannot host WinUAE / AmiGent Windows helpers / the AE
   Windows consumer as the isolated execution guest.
3. **Host compute without Hyper-V management** — a hypervisor is detected and
   `vmcompute` runs (consistent with WSL2), but there is no usable Windows VM
   management surface and no guest image.
4. **Third-party hypervisors** — not installed.

## If a dedicated Hyper-V guest were later authorised

Containment would need to be provided by the **isolated guest environment
itself** (no externally connected virtual NIC; account for forwarding,
proxies, device redirection and other egress paths), not by a claim about
process firewall rules on the current workstation.

### Prerequisites (operator decisions required)

- Explicit authorisation to install/enable full Hyper-V management tools
  (elevation).
- A suitable **licensed Windows guest** image/ISO or golden VHD (none on disk
  now). Host Enterprise licensing does not by itself materialise a guest.
- Explicit authorisation to **onboard a new independent execution host**
  authority. Do **not** copy, relocate, reset or replace the workstation
  authority anchor; do **not** transfer historical targets to evade
  dispositions.
- Guest installation of WinUAE, Python, ATestFramework pin, AmiGent host
  helpers and the ApolloExplorer consumer; graphics/display path sufficient
  for disposable WinUAE ManagedSession work.
- Host↔guest orchestration without external network (for example PowerShell
  Direct / VMBus) plus evidence export that preserves write-once integrity.
- Persistent guest storage for registrations, dispositions and evidence that
  belong to the **new** host authority only.

### Rough resource estimate

- Guest: 4–8 vCPU, 8–16 GiB RAM, ≥80 GiB VHDX on D: (host has headroom).
- No external vSwitch / no shared physical NIC; prefer Offline or Private
  switch only if an adapter must exist for guest-local stack reasons, with
  egress proven absent.

### Unchanged application validation contract

Retain exactly:

- Control binary `a0a164b7…`; correction `9427c666…`
- Identical consumer and execution configuration
- Independent ADR-0015 qualification
- Same substantive NOICON server lifecycle
- Unchanged 64-byte reclamation tolerance
- At most two fresh sequential targets
- Upstream contribution preparation only if recovery is demonstrated; no
  upstream submission without separate authorisation

## Authority integrity

Historical registrations, dispositions, held targets and evidence on the
current workstation remain authoritative there. A new isolated guest, if
ever authorised, is a new execution host and must be onboarded as such.

## Recommendation

Stop infrastructure speculation. Preserve the blocked attempt record. Await
explicit operator decisions on: (1) Hyper-V enablement, (2) Windows guest
image/licensing, (3) new host-authority onboarding, before any further
contained FreeArgs live comparison planning.
