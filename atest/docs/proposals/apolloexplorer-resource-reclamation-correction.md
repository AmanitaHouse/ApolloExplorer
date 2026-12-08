# Proposal: `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`

Status: **proposal only** — not authorised for product-source modification or
live re-test under the current instruction.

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

## Regression coverage

Offline and target-validation coverage should include:

- no arguments;
- `NAME` only;
- `NOICON` only;
- `NAME` plus `NOICON`;
- malformed or unsupported arguments causing `ReadArgs` failure;
- repeated successful invocation in a fresh corrected lifecycle;
- unchanged discovery name and Workbench-icon semantics; and
- the same protocol handshake, directory oracle, orderly shutdown,
  termination, health, filesystem and 64-byte reclaim checks used by the
  qualified lifecycle objective.

The source revision, compiler identity, flags, output size and SHA-256 must be
recorded. The corrected binary must use a new revision-specific artefact path;
it must not replace either the historical
`12b837d0d83ad696153d9714e86e862e0ddc4be9676b305d966bcc26509d929d`
binary or the qualified-run build
`a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f`.

## Measured runtime context (do not over-claim)

| Item | Value |
| --- | --- |
| Run | `235c6bf4-6662-4051-9fd9-16d0c09b36a2` |
| Binary | `a0a164b7…` built from `d6b8583` (retained under `atest/artifacts/builds/`) |
| Framework at execution | `e05575f` |
| Functional assertions | passed |
| Reclaim delta | **176** bytes (tolerance 64) |
| Disposition | TAINTED |

Consumer-owned cleanup gaps (session parent ownership verification) were
identified offline and corrected in the consumer tree; their contribution to
the 176-byte figure was **not** independently quantified from retained
observations (parent absence was not recorded in post-cleanup filesystem
artefacts). Do not attribute the entire shortfall to product code until a
corrected consumer cleanup path is re-validated on a fresh target.

## Proposed subsequent live validation (separate authorisation)

1. Build a fresh corrected binary and record its complete identity.
2. Provision a fresh independently qualified AmigaOS 3.1 disposable target
   (not `ae-1`, not `qualified-3`).
3. Run the same environment qualification and ApolloExplorer lifecycle
   (`NOICON`, DIR fixture, `PMT_SHUTDOWN_SERVER`).
4. Keep the application-ready baseline boundary and 64-byte reclaim
   tolerance unchanged.
5. Require the same independently verified managed-session teardown and full
   retained-evidence contract.
6. Compare against retained `235c6bf4` without reclassifying it.

Only that fresh run may establish whether the correction restores reclaim
within 64 bytes. The historical 176-byte result and its binary identity remain
unchanged.

## Upstream contribution (post-validation)

If the FreeArgs correction is subsequently validated and the reclaim failure
is resolved under the unchanged contract, prepare a **focused** pull request
against the original upstream repository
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
