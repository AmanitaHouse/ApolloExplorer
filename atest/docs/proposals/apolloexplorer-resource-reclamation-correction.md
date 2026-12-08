# Proposal: `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`

Status: **proposal only** — not authorised for product-source modification or
live re-test under the current instruction. The two-target comparison below is
**not** authorised for live execution until the operator explicitly authorises
it.

## Established source defect (inspection)

In `Amiga/ApolloExplorerServerAmiga.c::readArguments()` at ApolloExplorer
`d6b8583`, successful argument consumption returns `TRUE` before
`FreeArgs(rdargs)`:

```c
                return TRUE;
        }
        else
        {
                printf( "Failed to read command line arguments.\n" );
                return FALSE;
        }

        FreeArgs(rdargs);

        return TRUE;
```

`FreeArgs` is therefore unreachable on both the success and failure paths after
`ReadArgs` returns a non-NULL `rdargs`. This is an established **source**
defect (previously labelled D3). Its contribution to the measured 176-byte
application reclaim shortfall on run `235c6bf4` is **unmeasured** and must not
be asserted as the exclusive cause.

## Proposed product correction (narrow)

1. Initialise the `struct RDArgs *` to `NULL`.
2. Call `ReadArgs(ARGS_TEMPLATE, result, NULL)`.
3. If `ReadArgs` fails, report failure and return `FALSE` without calling
   `FreeArgs`.
4. If it succeeds, consume `NAME/K` and `NOICON/S` exactly as today. Preserve
   the current `g_UseArgsName`, `g_ArgsName` and `g_ShowWBIcon` behaviour.
5. Call `FreeArgs(rdargs)` once, after all successful argument consumption and
   before returning `TRUE`.
6. On `ReadArgs` success followed by any early error before arguments are
   fully consumed, still `FreeArgs(rdargs)` before returning failure.

The correction must not free a failed, null or uninitialised `RDArgs`, and
must not retain pointers into the `ReadArgs` allocation after `FreeArgs`.
`NAME` therefore remains copied into the existing owned `g_ArgsName` buffer
before the free.

Do **not** mix this change with ATestFramework consumer integration.

## Distinguish consumer cleanup from the product correction

Offline consumer work under ApolloExplorer PR #3 strengthened workspace
ownership tracking and fail-closed cleanup. Those consumer improvements are
**separate** from the FreeArgs product correction:

| Concern | Channel |
| --- | --- |
| Session parent / leaf ownership, durable acquisition retention, refused unowned deletes | Consumer adapter / AE `atest/` only |
| Unreachable `FreeArgs` after `ReadArgs` success | Product `Amiga/` source only |

A reclaim improvement observed after changing only the consumer cannot be
attributed to FreeArgs. A reclaim improvement observed after changing only the
product binary, with the consumer held constant, is the comparison that can
speak to FreeArgs.

## Measured runtime context (do not over-claim)

| Item | Value |
| --- | --- |
| Run | `235c6bf4-6662-4051-9fd9-16d0c09b36a2` |
| Binary | `a0a164b7…` built from `d6b8583` (retained under `atest/artifacts/builds/`) |
| Framework at execution | `e05575f` |
| Functional assertions | passed |
| Reclaim delta | **176** bytes (tolerance 64) |
| Disposition | TAINTED |

Ambiguous directory acquisition observations and the absence of independent
`RAM:atest` parent verification on that live run remain part of the retained
evidence. Do not claim that FreeArgs accounts for 176 bytes unless later
controlled measurements support that conclusion.

## Proposed controlled comparison (separate authorisation; not yet live)

Use **two** fresh independently qualified AmigaOS 3.1 disposable targets
(not `ae-1`, not `qualified-3`), identical corrected consumer code, identical
lifecycle workload (`NOICON`, DIR fixture, `PMT_SHUTDOWN_SERVER`), identical
build configuration for the shared baseline tree, identical qualification
profile, identical application-ready measurement boundaries and the unchanged
64-byte reclaim tolerance:

1. **Control** — corrected consumer with the existing verified `d6b8583`
   server binary (`a0a164b7…`). Isolates consumer-cleanup behaviour without
   the FreeArgs source change.
2. **Correction** — identical corrected consumer with a freshly built server
   containing **only** the isolated FreeArgs correction. Record complete
   binary identity (source revision, toolchain, flags, size, SHA-256) on a
   new revision-specific artefact path. Do not replace the historical
   `12b837d0…` binary or the qualified-run `a0a164b7…` build.

Capture separate application preparation, startup, shutdown and cleanup
measurements on each target. Preserve all actual results and dispositions.
Compare reclaim outcomes without reclassifying `235c6bf4`.

Only that pair of runs may establish whether the FreeArgs correction restores
reclaim within 64 bytes relative to the control. If the control already
reclaims within tolerance, FreeArgs is not demonstrated as the cause of the
historical shortfall.

## Upstream contribution (post-validation)

If the FreeArgs correction is subsequently validated and reclaim recovery is
demonstrated under the unchanged contract relative to the control, prepare a
**focused** pull request against
[`WDrijver/ApolloExplorer`](https://github.com/WDrijver/ApolloExplorer)
(`upstream` remote).

Upstream PR bounds:

- Limited to the product correction and appropriate regression coverage.
- Exclude fork-specific ATestFramework integration, local configuration and
  unrelated changes.
- Include reproducible before/after measurements, tested binary identities and
  supporting evidence.
- Do not overstate causal attribution beyond the measurements.

Return that upstream PR for **operator authorisation before submission**.
Routine branch preparation, compatibility checks and draft PR operations may
proceed autonomously once the correction is validated; submission remains
gated.
