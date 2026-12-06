# ApolloExplorer adoption findings — atestframework 0.1.0rc1 / ADR-0013

> **Assessment milestone:** `adoption_complete_with_findings` (`b70adab4` PASS **rejected**); ADR-0013 live verification surfaced `ApolloExplorerSrv` memory-reclaim defect (`289d6efd`)  
> **Claimed genuine PASS (`b70adab4`):** **REJECTED** — operator Software Failure
> `#80000008` + acceptance-contract defects (legacy adapter now **disabled**)  
> **Pinned framework commit:** `AmanitaHouse/ATestFramework@36c762aac816e14d08d8d6472b1ff74d22253e71`
> (`main`, squash-merge of PR #36; run `289d6efd` executed against `efae401`; `36c762a` adds managed
> emulator sessions and reclaim-gated recovery bound to the tainting run)

## Independently verified

| Item | Result |
| --- | --- |
| CrossDev | WSL `~/ApolloCrossDev` — `GCC-6.50-Patched` / `GCC-6.50-Stable` |
| Server / launcher builds | Produced and SHA-256 recorded under `atest/artifacts/` |
| `b70adab4` framework result | Recorded PASS — **rejected as acceptance**; legacy `ae_disposable_lifecycle` disabled |
| Pinned installed package | Non-editable `atestframework@36c762a` in consumer `.venv-win` (no `ATestFramework/src` path); `direct_url.json` `commit_id` verified |
| Write-once consumer evidence | Diagnostic tools write only to fresh `evidence/diagnostics/<run>/` directories; acceptance summaries go to `evidence/adoption/runs/<run>/`; overwrites and writes into `evidence/adoption`, `evidence/review`, `evidence/raw` or `artifacts/` are refused (`atest/evidence_output.py`) |
| Emulator lifecycle | WinUAE launched only through the framework `ManagedSession`; verified teardown is required for acceptance (live teardown checks passed for success, timeout, failed command and harness hard-kill, with no AE workload) |
| ADR-0013 live run `289d6efd` | Launcher (`Delay(250)`), TCP `30302` (`1.3.0U`), DIR fixture (`marker.txt`, `subdir`), `PMT_SHUTDOWN_SERVER` → `PMT_CLOSING` + EOF, task & port termination, `verified_healthy`, and filesystem cleanup (`confirmed_absent`) all passed; **post-cleanup reclaim failed (`Δ = 209,728` bytes > 64-byte clamp)** |

## F-REJECT — Withdrawn PASS / Software Failure (`b70adab4`)

Operator observed Software Failure `#80000008` on disposable WinUAE.
Investigation: `docs/b70adab4-pass-rejection-and-crash-investigation.md`.
Launcher `SystemTags(..., SYS_Asynch, TRUE)` async handle-ownership defect was
**corrected** in `native/ae_lifecycle_launcher.c` (no parent `Close` after
successful async launch); no `#80000008` recurred under ADR-0013 runs
(`20d9365e`, `289d6efd`). Legacy `ae_disposable_lifecycle` and its configurations
are disabled fail-closed while preserving `b70adab4` evidence.

## F-RECLAIM — `ApolloExplorerSrv` (`R1.3 - RC01`) unfreed AmigaOS allocations (`289d6efd`)

With launcher, Shell `Execute` delivery, protocol shutdown (`PMT_CLOSING`), and
session cleanup verified cleanly on live disposable WinUAE, `ATestFramework`
honestly caught a deterministic **`209,728`-byte** post-cleanup memory-reclaim
deficit (`baseline=9,468,088`, `final=9,258,360` vs 64-byte clamp) and marked
`disposable-amigaos-a4000` `TAINTED`.

The deficit is measured; its attribution to the following `Amiga/` allocations is
an **inference from source inspection** (`174,080 + 34,816 = 208,896` bytes;
`832` bytes unattributed):

1. `Amiga/DirectoryList.c` lines 29 & 101 — `dirListMsg` (`174,080` bytes) never
   freed on normal exit.
2. `Amiga/SendFile.c` lines 201, 210 & 233–235 — shifted `startOfFilesendMessage`
   pointer passed to `FreeVec` (`34,816` bytes) and `context` not freed.
3. `Amiga/ApolloExplorerServerAmiga.c` lines 101 & 109 — `readArguments()`
   returns before `FreeArgs(rdargs)`.

Product code is not modified under the consumer testing objective. Upstream
`main` has since changed items 1 and 2 (not re-tested); item 3 remains. The
target stays `TAINTED` until free memory is shown restored to the baseline
(`reclaim_verified`) and the operator confirms. The dedicated
defect record is
[`docs/ae-server-memory-reclaim-defect-289d6efd.md`](docs/ae-server-memory-reclaim-defect-289d6efd.md).

## F1–F3 — Prior `0.1.0rc1` adoption findings (resolved on framework `main` via ADR-0013)

- **F1 (`ADMIT_CONSUMER_BEHAVIOURAL_OWNERSHIP`):** Addressed by `lifecycle.application`
  contract (`ADR-0013`, PR #33 / PR #35 / PR #36).
- **F2 (`CONFINED_APP_ASSERTION_LOCK`):** Addressed by external sealed
  `LifecycleObjectiveAuthorisation` and consumer `observe_application_lifecycle`.
- **F3 (`DAEMON_LIFECYCLE_ACCEPTANCE_CONTRACT`):** Addressed by mandatory
  durable evidence across `target_health`, `process_termination`, `filesystem`,
  and `resources` with fail-closed `DispositionStore` gating.
