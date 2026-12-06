# ApolloExplorer disposable lifecycle adoption — progress

> **Status:** Executed on live disposable WinUAE under authorised objective
> `APOLLOEXPLORER_DISPOSABLE_LIFECYCLE_ADOPTION`; genuine `FAIL` recorded on
> post-cleanup memory reclamation (**no PASS claimed**)  
> **Date:** 2026-12-06  
> **Pinned installed framework commit:** `AmanitaHouse/ATestFramework@36c762aac816e14d08d8d6472b1ff74d22253e71`
> (`main`, squash-merge of PR #36; non-editable `site-packages` install; no
> hardcoded `ATestFramework/src` dependency). Run `289d6efd` executed against
> `efae401`; `36c762a` adds harness-owned emulator sessions and reclaim-gated
> recovery bound to the tainting run.

## Completed and independently verified

| Item | Evidence |
| --- | --- |
| Verified disposable recovery before re-admission | Measured recovery via ATestFramework `tools/verify_disposable_target_recovery.py`; historic TAINTED `e0186352` retained in `incomplete_run_ids` |
| SystemTags async handle-ownership fix | `atest/native/ae_lifecycle_launcher.c` — parent does **not** `Close` transferred `NIL:` handles after successful `SYS_Asynch` launch; zero `#80000008` observed |
| Shell-route `Execute` delivery | Resolved via `ATestFramework@efae401` (`deliver_shell_command` state classification + `Delay(250)`); launcher Shell-route completed cleanly (`PASS`, `ATEST_APP_OK`, `rc=0`, staging cleaned) |
| Pinned installed framework package only | `atest/pyproject.toml`, `atest/tools/run_ae_lifecycle_adoption.py`, `atest/tools/run_adoption.py`, `atest/tools/write_adoption_summary.py`, `atest/README.md` enforce a non-editable pinned install from `site-packages` |
| Harness-owned WinUAE lifecycle | `run_ae_lifecycle_adoption.py` launches WinUAE only through `atestframework.session.ManagedSession`; teardown (process gone, descendants gone, endpoint `127.0.0.1:16801` released) is verified on success, failure, timeout, exception and cancellation, and acceptance requires `teardown_verified`. A TAINTED target is refused before any emulator is launched. See [`../AGENTS.md`](../AGENTS.md) |
| Write-once consumer evidence | `atest/evidence_output.py`: diagnostic tools write only to fresh `evidence/diagnostics/<run>/` directories, acceptance summaries to `evidence/adoption/runs/<run>/`; overwrites and writes into `evidence/adoption`, `evidence/review`, `evidence/raw` or `artifacts/` are refused, so historical acceptance evidence (including the `289d6efd` summary) cannot be overwritten |
| Disabled legacy adapter & preserved `b70adab4` evidence | `ae_disposable_lifecycle` unregistered & fails closed; `targets/disposable_lifecycle.json` & `tests/disposable_ae_lifecycle.json` disabled; `ae_genuine_lifecycle_ok` fails closed; `b70adab4` review pack & `GENUINE_LIFECYCLE_SUMMARY.json` preserved |
| Startup, readiness & DIR fixture (`289d6efd`) | TCP `30302` ready, handshake `1.3.0U`, `RAM:AEFixture` DIR match (`marker.txt`, `subdir`) |
| Documented protocol shutdown & task termination (`289d6efd`) | `PMT_SHUTDOWN_SERVER` → verified `PMT_CLOSING` (`0x00000008`, `"Server is shutting down."`) + peer socket EOF; port `30302` closed; zero `ApolloExplorerSrv` / `AEDiscoveryThread` / `AEClientThread` / interactive Shell tasks (steady-state `17` tasks) |
| Target health & filesystem cleanup (`289d6efd`) | `screen_text` `verified_healthy` (no Software Failure); `RAM:AEFixture`, `RAM:atest-ae`, `RAM:atest/ae-lifecycle/` `confirmed_absent`; session-created empty `RAM:atest` parent removed (`RAM:` clean); all 11 durable artefacts across 4 domains verified |

## Open blocker (honest `ApolloExplorerSrv` memory-reclaim defect)

Live run `289d6efd-47ce-4180-87c8-0d5f14abb998` (`AE_LIFECYCLE_ADOPTION_RUN.json`)
exercised every lifecycle stage cleanly and **failed honestly** on post-cleanup
resource reclamation (`cleanup: CLEANUP_FAILED`, `tainted: true`,
`post_run_disposition: TAINTED`):

- `baseline_free_bytes`: `9,468,088`
- `final_free_bytes`: `9,258,360`
- `reclaim_delta_bytes`: **`209,728` bytes** (exceeds the 64-byte clamp)

AmigaOS 3.1 does not automatically reclaim `AllocVec` / `ReadArgs` allocations
when a task exits. Inspection of `Amiga/` (`R1.3 - RC01`, untouched by this PR)
identifies the following defects; attributing the deficit to them is an
inference (`208,896` bytes accounted for, `832` unattributed). The separate
defect record is
[`ae-server-memory-reclaim-defect-289d6efd.md`](ae-server-memory-reclaim-defect-289d6efd.md).

1. `Amiga/DirectoryList.c` lines 29 & 101: `dirListMsg = AllocVec(MAX_MESSAGE_LENGTH * 5, ...)`
   (`174,080` bytes) is allocated on `PMT_GET_DIR_LIST` and never freed on normal
   exit (`FreeVec(dirListMsg)` appears only on an error branch at line 140).
2. `Amiga/SendFile.c` lines 201, 210 & 233–235: `context->startOfFilesendMessage`
   applies pointer arithmetic (`+ MAX_FILEPATH_LENGTH + 1`) to the `34,816`-byte
   `AllocVec` result before `freeFileSendContext()` passes the shifted pointer to
   `FreeVec` (reading a zeroed length word instead of the allocation size), and
   `freeFileSendContext()` omits `FreeVec(context)`.
3. `Amiga/ApolloExplorerServerAmiga.c` lines 101 & 109: `readArguments()` returns
   `TRUE` before `FreeArgs(rdargs)` is reached.

An earlier post-run recovery measurement verified `tasks` (17), `health`
(`verified_healthy`), `filesystem` (`confirmed_absent`) and `resources`
(`reserve_ok`), but it did not compare free memory with the tainting run's
baseline. Under `ATestFramework@36c762a` that is no longer sufficient: the
target record now carries `recovery_requirements: ["reclaim_verified"]`, the
reclaim baseline is taken only from the tainting run's own evidence, the
earlier verification has been invalidated (`recovery_verified: false`), and the
original taint reason (`free memory not restored to baseline`) is preserved.
`disposable-amigaos-a4000` remains **TAINTED**. Clearing it requires free memory
restored to `9,468,088` bytes within the 64-byte clamp, plus explicit operator
confirmation. The application having exited and its RAM paths being absent
does not qualify.

## Bounds retained

- No physical ApolloOS contact
- No unrestricted EXEC / manufactured evidence / admission bypass
- Reclaim clamp 64 unchanged
- `ApolloExplorer/Amiga/` product source untouched pending explicit authorisation
- Final merges reserved for explicit operator authorisation
