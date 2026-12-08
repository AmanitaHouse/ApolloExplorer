# Offline investigation: workspace ownership vs reclaim Δ176 (run `235c6bf4`)

Target contact: **none**. Sources are host-retained disposition artefacts only.

## What the retained evidence shows

Application-ready baseline (sealed admission) free total: **9,555,040** bytes at
`2026-12-08T01:17:28Z`, before prepare.

Prepare payload owned only:

- `RAM:atest/ae-lifecycle/`
- `RAM:atest/ae-lifecycle/owned-marker`

It does **not** record whether `RAM:atest` was created by the run or
pre-existed. The adapter used `_created_session_parent` in-memory only; that
flag was not durably retained.

Execute filesystem artefacts:

- Session leaf acquisition: present.
- `RAM:atest-ae` / `RAM:AEFixture` acquisitions retained with
  `presence_status: error` / `empty_listing_ambiguous` after mkdir — ownership
  was claimed despite ambiguous post-create listing.
- Mid-execute owned set: `RAM:AEFixture`, `RAM:atest-ae`,
  `RAM:atest/ae-lifecycle/`.

Post-cleanup filesystem artefact:

- Those three paths: `confirmed_absent`.
- **`RAM:atest` parent was not observed** in the post-cleanup owned-path set.
- Cleanup verify messages contain only the reclaim delta (176), not a parent
  absence failure — because verify_cleanup did not require parent absence.

Resource observations:

| Stage | Baseline | Final | Delta |
| --- | ---: | ---: | ---: |
| Execute | 9,555,040 | 9,515,384 | 39,656 |
| Post-cleanup | 9,555,040 | 9,554,864 | **176** |

## Contribution of a retained `RAM:atest` parent

A prior AmigaOS 3.1 measurement associated ~120 bytes with a retained parent
directory. That figure is **not** re-measured here and must not be assumed to
apply unchanged.

From this run alone:

- It is **possible** the parent was created (prepare logic creates it when
  confirmed absent) and removed without verification, or retained silently.
- It is **not demonstrated** that a retained parent accounts for 176 bytes,
  120 bytes, or any specific share of the shortfall.
- Functional residual after removing AE trees is 176 bytes; product-side
  unfreed `RDArgs` (D3) remains an unmeasured candidate as well.

## Consumer correction directed by this investigation

The adapter now:

- tracks `owned_workspace_parent` with explicit acquire/release events;
- refuses ambiguous ownership before mutation;
- verifies owned parent absence in `verify_cleanup`;
- fails closed on incomplete cleanup / unestablished ownership;
- acquires application directories only from confirmed absence.

These corrections are offline/regression-validated only. They do not alter the
historical `235c6bf4` disposition or reclassify its reclaim failure.
