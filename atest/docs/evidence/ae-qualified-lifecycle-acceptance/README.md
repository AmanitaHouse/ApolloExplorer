# ApolloExplorer qualified lifecycle review evidence

This package was assembled offline from host-retained records for objective
`APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`. It did not contact a target.

## Live result vs offline reassessment

- `files/live_summary_write_once.json` is the original immutable live summary.
- `files/acceptance_reassessment.json` is a separate offline reassessment under
  the stricter evaluator. It does not rewrite the live result.
- Measured reclaim Δ176 and the TAINTED disposition remain valid regardless of
  the subsequent acceptance classification.

## Artefacts

Application and qualification durable stores include both metadata (`.json`)
and observation payloads (`.bin`) when present on the host. Missing payloads
are listed in `MANIFEST.json` limitations.

## Preservation

`preservation/protected-state-comparison.json` follows the ATestFramework
PR #49 comparison approach: authority anchor at
`%LOCALAPPDATA%\ATestFramework\host-admission-authority.json`, disposition and
registry records identified by authoritative path (including the original
`disposable-amigaos-a4000` disposition, its preserved historical copy, and
`apollo-v4-sa-phys-1`), and local/remote release-tag object identities.
Comparison against PR #49 digests is retrospective; no contemporaneous AE
pre-objective snapshot was available.

The authority anchor was verified only; it was not recreated or relocated.
