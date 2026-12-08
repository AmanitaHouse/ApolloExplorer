# AGENTS.md: ApolloExplorer consumer testing (`atest/`)

Applies to everything under `atest/`, in addition to the repository root
`AGENTS.md`. Execution instructions are in [`README.md`](README.md).

## Emulator session lifecycle (standing requirement)

Test-owned emulators must never be left running after testing. This is
enforced by the harness, not by agent recollection:

- Run the current qualified objective only through
  `tools/run_ae_qualified_lifecycle.py`, which delegates launch to the pinned
  installed framework's `session.cli run` / `ManagedSession`. The historical
  `tools/run_ae_lifecycle_adoption.py` remains forensic evidence for its
  closed objective, not an alternative execution path. Do not start WinUAE by
  hand, with `Start-Process` or with ad hoc scripts.
- The harness tears WinUAE down on success, failure, timeout, exception and
  cancellation; if the harness process dies, the operating system kills the
  emulator, and the next session start reaps any orphaned record.
- A run is reported complete only after WinUAE process termination and
  release of the independently registered session endpoint are verified.
  Unverified teardown is a failure, never a pass.
- Unrelated emulator instances are never terminated: an occupied endpoint
  causes refusal. Never use name-based kills (`Get-Process winuae |
  Stop-Process`, `taskkill /IM`).
- Leaving a test-owned emulator running requires explicit operator
  authorisation.

## Scope

- Do not modify ApolloExplorer product code (`Amiga/`, PC clients) under
  consumer testing objectives. Record product defects in `docs/` and
  `findings.md` instead.
- Do not clear disposable-target taint because the application exited and RAM
  paths are absent: recovery requires measured reclaim to the tainting run's
  pre-run baseline and explicit operator confirmation.
