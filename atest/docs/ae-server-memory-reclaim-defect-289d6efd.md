# `ApolloExplorerSrv` memory-reclaim failure — run `289d6efd`

> **Status:** open product defect, recorded only. ApolloExplorer product code
> (`Amiga/`) is **not** modified under the consumer testing objective.
> **Target disposition:** `disposable-amigaos-a4000` remains **TAINTED**.
> **Sanitised summary:** [`evidence/review/AE_RECLAIM_DEFECT_289d6efd.json`](../evidence/review/AE_RECLAIM_DEFECT_289d6efd.json)

## 1. Measured failure (independently verified)

| Item | Value |
| --- | --- |
| Run id | `289d6efd-47ce-4180-87c8-0d5f14abb998` |
| Test | `lifecycle.ae.disposable.minimal` (ADR-0013 `lifecycle.application`) |
| Framework | installed `atestframework@efae401eadb2113c0fa0c635186d8c4b2c927add` |
| Server binary | `atest/artifacts/ApolloExplorerSrv`, SHA-256 `12b837d0d83ad696153d9714e86e862e0ddc4be9676b305d966bcc26509d929d` (`R1.3 - RC01` sources, base `c8876b3`) |
| Baseline free memory (stage 3) | `9,468,088` bytes |
| Final free memory (post-cleanup) | `9,258,360` bytes |
| Reclaim deficit | **`209,728` bytes** (clamp `64` bytes, unchanged) |
| Result | `functional=FAIL`, `cleanup=CLEANUP_FAILED`, `tainted=true` |

Everything else in the lifecycle passed on the same run: launcher start,
TCP `30302` readiness (`1.3.0U`), DIR fixture listing, `PMT_SHUTDOWN_SERVER` →
`PMT_CLOSING` plus EOF, task and port termination, `verified_healthy` target
health, and filesystem cleanup (`confirmed_absent`). The application exiting
and its RAM paths being absent did **not** restore free memory.

Preserved evidence (local, not committed):

- `atest/evidence/adoption/AE_LIFECYCLE_ADOPTION_RUN.json` and
  `atest/evidence/adoption/artefacts/289d6efd-…/` (durable artefacts in all four
  domains), with a copy under `atest/evidence/raw/reclaim-fail-289d6efd-20261206T041750Z/`.
- Framework disposition store run record `runs/289d6efd-…/` (`result.json`,
  `marker.json`, `evidence/03_baseline.json`) and a timestamped snapshot of the
  whole disposition directory.

## 2. Source defects identified by inspection (attribution not measured)

The following were identified by reading the `R1.3 - RC01` sources that built the
tested binary. They account for most of the deficit by arithmetic, but no
per-allocation measurement was taken; the attribution is an **inference**.

| # | Location (base `c8876b3`) | Defect | Bytes |
| --- | --- | --- | --- |
| D1 | `Amiga/DirectoryList.c` lines 29–30, 101–102 | `dirListMsg` is a file-scope buffer allocated once with `AllocVec(MAX_MESSAGE_LENGTH*5)` on the first `PMT_GET_DIR_LIST` and never freed before server exit (also shared between concurrent client threads). | `174,080` (`0x8800 × 5`) |
| D2 | `Amiga/SendFile.c` lines 201–210, 226–236 | `startOfFilesendMessage` is `AllocVec(MAX_MESSAGE_LENGTH)` **plus** `MAX_FILEPATH_LENGTH + 1` applied to a struct pointer; `freeFileSendContext()` passes that interior pointer to `FreeVec()`, so the block is not released (and the free list may be corrupted). `context` itself is never freed. | `34,816` (`0x8800`) + `sizeof(FileSendContext_t)` |
| D3 | `Amiga/ApolloExplorerServerAmiga.c` `readArguments()` (lines ~101–109) | `return TRUE` / `return FALSE` precede `FreeArgs(rdargs)`, which is unreachable. | small (`RDArgs`) |

D1 + D2 (message buffers only) = `208,896` bytes; the remaining `832` bytes are
**unattributed**. Candidates are the unfreed `FileSendContext_t`, the unfreed
`RDArgs` and allocator overhead; none has been measured.

## 3. Upstream status (observed in `origin/main` `c28805d`, not re-tested)

Reading `origin/main` after merging it into the consumer branch:

- **D1:** changed by upstream — `dirListMsg` is now allocated per call with
  the exact message size and the caller `FreeVec`s it after sending.
- **D2:** changed by upstream (`92af1f4`) — the interior-pointer arithmetic is
  removed and `freeFileSendContext()` now frees `context`.
- **D3:** still present — `FreeArgs(rdargs)` remains unreachable.

Whether these upstream changes remove the measured deficit is **unverified**:
no live run has been made with a server built from `origin/main`, and none is
required by the current objective. A future verification would rebuild the
server from the merged sources, record its build identity, and re-run the
adoption inside a harness-owned managed session.

## 4. Disposition consequences

- The failed run and the authoritative **TAINTED** disposition are preserved.
- Taint is **not** cleared because the application exited and RAM paths are
  absent. ATestFramework now requires recovery evidence to show free memory
  restored to this run's pre-run baseline (`9,468,088` bytes) within the
  64-byte clamp (`reclaim_verified`), recorded as a `DispositionStore` recovery
  requirement and re-checked at `clear_taint`, plus explicit operator
  confirmation.
- The reclaim tolerance is unchanged (`64` bytes).
