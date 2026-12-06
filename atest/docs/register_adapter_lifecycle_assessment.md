# Assessment — `register_adapter` vs application-server lifecycle (0.1.0rc1)

> **Epistemic status:** Independently verified against the installed
> `atestframework==0.1.0rc1` package sources under the consumer venv.  
> **Does not** modify ATestFramework.

## 1. What the public extension surface provides

| API | Package location | Capability |
| --- | --- | --- |
| `register_adapter(name, factory)` | `atestframework.adapt.registry` / `adapt.factory` | Consumer may register a named `TargetAdapter` factory loaded via `--extension` |
| `register_operation` / `register_assertion` | `atestframework.extensions` | Consumer ops/assertions for **simulated** (and validation) paths |
| `TargetAdapter` protocol | `atestframework.adapt.protocol` | Full lifecycle hooks: probe, prepare, execute, evidence, cleanup, disposition helpers |

**Verdict on registration alone:** Feasible. A consumer can register
`ae_disposable_lifecycle` without editing the framework factory module.

## 2. Admission gate that blocks first-class custom lifecycle ops

`admit_capabilities` (`atestframework.admit.gates`) refuses **non-fictional**
adapters unless one of:

1. Verified formal-observation execution lease ownership, or  
2. Confined Echo Shell-route ownership (`confined_echo_shell_route=True` **and**
   execute is exactly one of:
   - `observe_amiga_dos_command` (locked Echo),
   - `observe_amiga_dos_regression`,
   - `observe_apolloos_native_coverage`,
   - `observe_confined_shell_app` with `app_binary_path` set).

Custom operations such as `ae_start_session_server` / `ae_protocol_ready` on a
non-fictional disposable adapter therefore fail closed at admission — even if
registered via `register_operation` and implemented on a `register_adapter`
target.

**Independently verified implication:** `register_adapter` is necessary but
**not sufficient** for an honest, first-class application-server lifecycle
expressed as consumer-defined behavioural ops on disposable AmigaOS.

## 3. Feasible bounded pattern within 0.1.0rc1 (consumer-side)

Keep framework admission by implementing a disposable adapter that:

1. Sets `confined_echo_shell_route=True`, `objective_authorised=True`, `fictional=False`.
2. Exposes a single execute op `observe_confined_shell_app` (admission-compatible).
3. Inside that execute (adapter-owned, still no `amiga_exec`):
   - hash-bind and `amiga_put` `ApolloExplorerSrv` into Shell-route staging;
   - hash-bind and run a small launcher micro-app via the published confined
     Shell-route (oracle token `ATEST_APP_OK`);
   - launcher starts `ApolloExplorerSrv NOICON` asynchronously on-target;
   - host-side AE protocol client (loopback) performs ready → DIR fixture →
     `PMT_SHUTDOWN_SERVER` → reclaim probes;
   - returns a structured stdout oracle for assertions;
   - cleanup deletes staging; disposition remains framework-managed.

Protocol knowledge stays in ApolloExplorer. This stretches the *name*
`observe_confined_shell_app` to mean “confined shell-route owned AE lifecycle
workload” — acceptable as a **bounded consumer adapter**, not as a silent
framework change.

## 4. Additional validation lock on confined-shell behavioural tests

Even when admission is satisfied via `observe_confined_shell_app`,
`validate.py` requires:

- `output_equals` value exactly `ATEST_APP_OK`
- only `return_code_equals` / `output_equals` assertions (custom consumer
  assertions refused)

Therefore independent DIR/shutdown/reclaim oracles cannot be expressed as
first-class suite assertions under this op class; the consumer adapter must
enforce them internally (fail closed in `execute`) and write side evidence.

**Gap ID (related):** `CONFINED_APP_ASSERTION_LOCK`

## 5. Missing framework contract (if first-class ops are required)

**Gap ID:** `ADMIT_CONSUMER_BEHAVIOURAL_OWNERSHIP`

**Precise missing contract:** Admission should allow a non-fictional consumer
adapter to declare verified application-lifecycle ownership (objective-scoped,
no general EXEC) for **consumer-registered** behavioural operation names, not
only the four hard-coded Echo/coverage ops.

**Smallest reusable improvement (proposal only — not implemented here):**

1. Add an optional adapter marker, e.g. `application_lifecycle_route: bool`,
   plus `physical_contact_allowed()` already used by Echo.
2. Extend `_verified_echo_shell_route_ownership` (or sibling) to admit execute
   ops whose capability is registered by the consumer **and** listed on the
   adapter as `admitted_lifecycle_ops`, still refusing `amiga_exec` /
   unrestricted EXEC.
3. Document that daemon start/stop/reclaim remain adapter responsibilities;
   the framework continues to own admission, evidence, cleanup dimension, and
   disposition.

No catalogue expansion required.

## 6. Related environmental notes

| Item | Observation |
| --- | --- |
| ApolloCrossDev | Present at `/home/ami/ApolloCrossDev` (WSL); `GCC-6.50-Stable` and `GCC-6.50-Dev` provide `m68k-amigaos-gcc`. Makefile’s `GCC-6.50-Patched` path absent — Stable used for 68040 AE server build. Mirror also at `/mnt/d/temp/ApolloCrossDev` (scripts; Compilers via home tree). |
| WinUAE `bsdsocket_emu=true` | Disposable shell-route image enables bsdsocket emulation (shared host IP). Server bind on `30302` may be reachable on host loopback; reliability of servers under bsdsocket emu is a known emulator caveat — record actual result. |
