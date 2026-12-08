# ApolloExplorer × ATestFramework — independent consumer

ApolloExplorer-owned `atest/` directory. Consumes an **installed**
`atestframework` package pinned to a specific reviewed commit; keeps suites,
oracles, evidence and disposition **outside** the ATestFramework repository.

## Bounds

- Disposable AmigaOS before any physical ApolloOS (physical contact: **out of scope**).
- No unrestricted EXEC; no hardcoded `ATestFramework/src` source-tree imports.
- Consumer-specific protocol knowledge stays in this tree (`protocol/`, extensions,
  `ae_application_lifecycle_adapter.py`).
- Legacy `ae_disposable_lifecycle` (`ae_lifecycle_adapter.py` + `targets/disposable_lifecycle.json`)
  is **disabled** after run `b70adab4` rejection (retained as historical evidence only).
- Historical `tools/run_ae_lifecycle_adoption.py` is retained as forensic
  context, and run `289d6efd` remains unchanged evidence for the closed cold
  objective.

## Quick start

```bash
cd atest
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv-win\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install "git+https://github.com/AmanitaHouse/ATestFramework.git@<PINNED_FRAMEWORK_COMMIT>"
```

For `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`, `<PINNED_FRAMEWORK_COMMIT>`
is `8e54de252c8d9b790f66914f718671d52637111b` (ATestFramework PR #52
squash-merged to `main`), enforced by
`tools/run_ae_resource_reclamation_correction.py`. Target A live execution used
historical revision `9bbc5ea87914285380ded6095df1f68f11548ed7`. Historical
qualified-lifecycle live run `235c6bf4` used
`e05575f25bdce78c28340e94e3c2e1079c0192de`; those execution identities remain
preserved in their evidence packages.

## Qualified lifecycle objective

The current path is `tools/run_ae_qualified_lifecycle.py`: ADR-0015
qualification and ApolloExplorer application observation run in one
registered-target `ManagedSession`, with a sealed application-ready baseline.
It does not close the boot Shell before the cold baseline and has no fixed-port
or unregistered fallback.

Host-only preflight (no emulator launch):

```powershell
python tools/run_ae_qualified_lifecycle.py preflight `
  --amigent D:\Development\per\amigent\src `
  --server artifacts\builds\d6b8583-a0a164b7571c\ApolloExplorerSrv `
  --launcher artifacts\ae_lifecycle_launcher `
  --expected-server-sha256 <64-hex> `
  --expected-launcher-sha256 <64-hex> `
  --out evidence\diagnostics\qualified-preflight.json
```

Add `--target <fresh-registration>` after the framework provisioner supports
`APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE` and permits
`ae_application_lifecycle`. See
[`docs/ae-qualified-lifecycle-acceptance-plan.md`](docs/ae-qualified-lifecycle-acceptance-plan.md).

## Historical disposable WinUAE adoption

```powershell
$env:ATEST_WINUAE_EXE = "C:\path\to\winuae.exe"
$env:ATEST_HOST_STATE_ROOT = "D:\path\to\ATestFramework\.atestframework\host-state"
python tools/run_ae_lifecycle_adoption.py
```

The harness owns the emulator session lifecycle. It is a **standing
requirement** (see [`AGENTS.md`](AGENTS.md)), enforced by the harness rather
than by operator or agent recollection:

1. The authoritative disposition must be CLEAN; otherwise the harness refuses
   **before** launching WinUAE.
2. The harness launches WinUAE (`-f <disposable .uae>`, which must set
   `use_gui=no` and `bsdsocket_emu=true`) as an ATestFramework
   `ManagedSession`. If `127.0.0.1:16801` is already in use it refuses and
   never terminates the other instance.
3. It waits for Workbench, closes the boot `ATEST` Shell, then runs the
   lifecycle test.
4. WinUAE is always torn down: on success, failure, timeout
   (`--max-duration`, default 900 s), exception and cancellation (Ctrl+C,
   termination signals). If the harness process dies, the operating system
   kills WinUAE (Windows job object), and the next session start reaps the
   orphaned record.
5. The run is reported complete only after WinUAE termination and release of
   `16801` are verified (`session.teardown` in
   `evidence/adoption/AE_LIFECYCLE_ADOPTION_RUN.json`). **PASS requires
   verified teardown.**

Leaving a test-owned emulator running requires explicit operator
authorisation. Never start WinUAE by hand for adoption runs, and never use
name-based kills (`Get-Process winuae | Stop-Process`, `taskkill /IM`).

## RRC process-scoped network containment

The resource reclamation runner requires fresh `contained_ready` evidence
bound to the registered target, objective, WinUAE executable and digest, UAE
config and digest, intended loopback endpoint, and the exact firewall policy.
A free AE port alone is not containment.

Installation and rollback require an operator-authorised elevated PowerShell;
the scripts refuse and never attempt self-elevation. The narrow authorisation
ask is one invocation affecting only the named
`ATEST-AE-CONTAIN-<tag>-*` rules:

```powershell
# Explicit elevated operator action (transactional; removes the tag on failure)
.\tools\install_ae_winuae_containment.ps1 -Action Install `
  -ProgramPath "D:\Program Files\WinUAE\winuae64.exe" -Tag rrc `
  -AmiGentPorts <registered-endpoint-port>

# Non-elevated effective-policy verification; output is write-once
.\tools\install_ae_winuae_containment.ps1 -Action Verify `
  -ProgramPath "D:\Program Files\WinUAE\winuae64.exe" -Tag rrc `
  -AmiGentPorts <registered-endpoint-port> -Target <registered-target> `
  -UaeConfig <registered-uae-path> -EvidenceOut <fresh-evidence.json>

# Explicit elevated operator action; removes only this tag
.\tools\install_ae_winuae_containment.ps1 -Action Rollback -Tag rrc
```

Pass the fresh evidence to both RRC entry points with
`--containment-evidence <fresh-evidence.json>`. `preflight` requires its
`contained_ready` check for `live_launch_ready`; `run` independently checks
the current effective policy immediately before `ManagedSession`, and the
inner path polls it during each target-contacting stage.

An optional controlled probe is provided as
`tools/ae_containment_probe.cs`. Its build command is in the source header.
Install the same rule shape for the compiled probe under `rrc-probe`, then
pass `--probe-exe` to the Python verifier. It uses only loopback and an address
assigned to the local host; it never probes a physical or external host.

Or run stages individually:


```bash
atest list-adapters
PYTHONPATH=. atest suite suite.manifest.json \
  --target-config targets/simulated.json \
  --extension consumer_extensions
python tools/verify_build_identity.py
python tools/host_protocol_rehearsal.py
python tools/check_network_isolation.py
python tools/check_tcp_prereqs.py
python tools/attempt_disposable_lifecycle.py
```

## Layout

| Path | Role |
| --- | --- |
| `targets/` | Adapter / machine / key refs (no secrets in JSON) |
| `tests/` + `suite.manifest.json` | Simulated lifecycle wiring |
| `fixtures/` | Predetermined RAM DIR oracle |
| `protocol/` | AE TCP client + loopback mock (app-owned) |
| `consumer_extensions.py` | Trusted sim ops/assertions for AE lifecycle |
| `tools/` | Build identity, TCP/isolation, disposable attempt, orchestration |
| `evidence/adoption/` | Findings artefacts (local; gitignored runs) |
| `.atestframework/` | Framework-managed results / evidence / disposition |

## Documented application lifecycle

Amiga server CLI (`ReadArgs`): `NAME/K,NOICON/s`. Session start for headless
adoption uses `NOICON`. Orderly stop: `PMT_SHUTDOWN_SERVER` (or Ctrl-C / BREAK
path in the Amiga sources). Network: listen `30302`, discovery `30301`.

## Review

See [`REVIEW.md`](REVIEW.md) and [`findings.md`](findings.md).
