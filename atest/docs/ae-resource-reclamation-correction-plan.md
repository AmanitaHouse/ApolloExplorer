# Controlled comparison plan — `APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION`

Status: pre-registered offline before any new target provisioning.

## Purpose

Establish whether the isolated FreeArgs correction improves ApolloExplorer
resource reclamation relative to an identical corrected consumer running the
verified original `d6b8583` server binary. Distinguish product effect from
consumer cleanup improvements already merged in PR #3.

## Binaries

| Role | Source | SHA-256 | Path |
| --- | --- | --- | --- |
| Control | `d6b8583` (verified; offline rebuild matched) | `a0a164b7571c…12fb4f` | `atest/artifacts/builds/d6b8583-a0a164b7571c/` |
| Correction | `d6b8583` + FreeArgs-only diff | `9427c6663d49…fecb3f` | `atest/artifacts/builds/freeargs-correction/` |

Historical `12b837d0…` remains untouched.

## Targets (at most two)

- Fresh independently provisioned disposable AmigaOS 3.1 A4000 targets only.
- Do **not** reuse `ae-1`, `qualified-3`, or any historical target.
- Target A: corrected consumer + control binary.
- Target B: identical corrected consumer + FreeArgs-corrected binary.
- One ManagedSession and one boot each. No parallel execution, reboot,
  replacement or automatic retry.

## Held constant

Framework pin `9bbc5ea87914285380ded6095df1f68f11548ed7` (ATestFramework
PR #52 head), consumer code, OS image, ADR-0015 qualification profile,
NOICON lifecycle workload, network containment model, application-ready
measurement boundary, and 64-byte reclaim tolerance.

## Decision branches

1. Complete Target A and verify teardown before considering Target B.
2. If A is `FUNCTIONAL_PASS`, retain that outcome; do not attribute the
   historical 176-byte failure to FreeArgs; B may still proceed to validate
   the source correction.
3. If A is an authentic reclamation-only failure with complete evidence and
   verified teardown, B may proceed; A remains held under its disposition.
4. If A fails admission, qualification, isolation, ownership, evidence
   integrity or teardown, **stop**; do not consume B as a retry.

## Upstream

If the correction resolves reclaim relative to the control under the unchanged
contract, prepare a focused upstream contribution against
`WDrijver/ApolloExplorer` and return it for operator authorisation before
submission (no draft PR without authorisation).

## Target A result (executed 2026-12-08; stop before Target B)

| Item | Value |
| --- | --- |
| Target | `amigaos31-a4000-rrc-a` :16816 |
| Session | `disposable-amigaos31-a4000-rrc-a-0117f0b279d4` `COMPLETED_TEARDOWN_VERIFIED` |
| Binary | control `a0a164b7…` (`d6b8583`) |
| Framework pin | `9bbc5ea` |
| Qualification | PASS / CLEAN |
| Application run | `2bc72b2c-…` Stage 8 reclaim **FAIL Δ176** |
| Disposition | TAINTED |
| Acceptance | **REJECTED** (workspace parent ownership/release evidence missing or inconsistent) |
| Protected records | unchanged (`ae-1`, `qualified-3`) |

Decision branch applied: evidence-integrity / ownership failure on Target A
**stops** the objective. Target B was **not** provisioned or launched (must not
be consumed as a retry). Control+corrected-consumer still exhibits the
historical 176-byte reclaim shortfall; FreeArgs attribution remains
**unmeasured** under this objective.
