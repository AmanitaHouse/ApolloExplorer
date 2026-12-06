# Review — ApolloExplorer disposable adoption (PASS withdrawn)

## Verdict

**Rejected.** Run `b70adab4-5f59-4098-b741-23eb62ed2621` must **not** be treated
as genuine disposable lifecycle success.

Operator-confirmed AmigaOS Software Failure `#80000008` on disposable WinUAE,
combined with independently verified acceptance-contract defects in the consumer
adapter, withdraws the PASS claim.

Prior `adoption_complete_with_findings` remains only an **assessment / wiring**
milestone.

## Do not merge as successful genuine adoption

PR publication may retain the consumer scaffolding for review of the failure
analysis, but must not claim live disposable PASS.

## Artefacts

| Artefact | Path |
| --- | --- |
| Rejection + crash investigation | [`docs/b70adab4-pass-rejection-and-crash-investigation.md`](docs/b70adab4-pass-rejection-and-crash-investigation.md) |
| Updated summary | [`evidence/review/GENUINE_LIFECYCLE_SUMMARY.json`](evidence/review/GENUINE_LIFECYCLE_SUMMARY.json) |
| Findings | [`findings.md`](findings.md) |
| register_adapter assessment | [`docs/register_adapter_lifecycle_assessment.md`](docs/register_adapter_lifecycle_assessment.md) |
| Preserved failed claim (local) | `evidence/raw/crash-reject-b70adab4/` |

## Framework stop condition

Honest daemon-lifecycle acceptance (Software Failure detection, crash vs
orderly stop, filesystem + memory reclaim, fail-closed disposition) is **not**
supported by repurposing confined micro-app admission in `0.1.0rc1`.

**Gap:** `DAEMON_LIFECYCLE_ACCEPTANCE_CONTRACT` — see investigation §6.
