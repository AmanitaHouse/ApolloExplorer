# ApolloExplorer disposable lifecycle adoption — progress

> **Status:** Executed on live disposable WinUAE under authorised objective
> `APOLLOEXPLORER_DISPOSABLE_LIFECYCLE_ADOPTION`; genuine `FAIL` recorded on
> post-cleanup memory reclamation (**no PASS claimed**)  
> **Date:** 2026-12-06  
> **Pinned installed framework commit:** `AmanitaHouse/ATestFramework@efae401eadb2113c0fa0c635186d8c4b2c927add`
> (non-editable `site-packages` install; no hardcoded `ATestFramework/src` dependency)

## Completed and independently verified

| Item | Evidence |
| --- | --- |
| Verified disposable recovery before re-admission | Measured recovery via ATestFramework `tools/verify_disposable_target_recovery.py`; historic TAINTED `e0186352` retained in `incomplete_run_ids` |
| SystemTags async handle-ownership fix | `atest/native/ae_lifecycle_launcher.c` — parent does **not** `Close` transferred `NIL:` handles after successful `SYS_Asynch` launch; zero `#80000008` observed |
| Shell-route `Execute` delivery | Resolved via `ATestFramework@efae401` (`deliver_shell_command` state classification + `Delay(250)`); launcher Shell-route completed cleanly (`PASS`, `ATEST_APP_OK`, `rc=0`, staging cleaned) |
| Pinned installed framework package only | `atest/pyproject.toml`, `atest/tools/run_ae_lifecycle_adoption.py`, `atest/tools/run_adoption.py`, `atest/tools/write_adoption_summary.py`, `atest/README.md` enforce non-editable `efae401` install from `site-packages` |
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
accounts for the leak directly:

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

Measured post-run recovery (`verify_disposable_target_recovery.py`) verified
`tasks` (17), `health` (`verified_healthy`), `filesystem` (`confirmed_absent`),
and `resources` (`reserve_ok`); `disposable-amigaos-a4000` remains intentionally
`TAINTED` (`recovery_verified: true`, `operator_confirmed: false`) pending
operator review.

## Bounds retained

- No physical ApolloOS contact
- No unrestricted EXEC / manufactured evidence / admission bypass
- Reclaim clamp 64 unchanged
- `ApolloExplorer/Amiga/` product source untouched pending explicit authorisation
- Final merges reserved for explicit operator authorisation
