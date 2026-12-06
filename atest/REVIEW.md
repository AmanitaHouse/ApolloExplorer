# Review — ApolloExplorer genuine disposable adoption of 0.1.0rc1

## Verdict

**Genuine disposable AmigaOS lifecycle demonstrated** under ADR-0012 bounds
(no ATestFramework modifications, no unrestricted EXEC, no physical ApolloOS).

Prior `adoption_complete_with_findings` remains the **assessment** milestone
(simulation/wiring). This review covers the follow-on genuine execution gate.

## Evidence (sanitised)

| Artefact | Path |
| --- | --- |
| Summary | [`evidence/review/GENUINE_LIFECYCLE_SUMMARY.json`](evidence/review/GENUINE_LIFECYCLE_SUMMARY.json) |
| Lifecycle detail | [`evidence/review/genuine_lifecycle_detail.json`](evidence/review/genuine_lifecycle_detail.json) |
| Build identity | [`evidence/review/build_identity.json`](evidence/review/build_identity.json) |
| Assessment | [`docs/register_adapter_lifecycle_assessment.md`](docs/register_adapter_lifecycle_assessment.md) |
| Findings | [`findings.md`](findings.md) |

Raw host evidence (absolute paths, run trees) is preserved locally under
`evidence/raw/` and `.atestframework/` (gitignored).

## Pass run

- **run_id:** `b70adab4-5f59-4098-b741-23eb62ed2621`
- **functional:** PASS / **infrastructure:** COMPLETED
- Shell-route launcher → `ApolloExplorerSrv NOICON` → protocol ready (1.3.0U) →
  DIR fixture `{marker.txt, subdir}` → `PMT_SHUTDOWN_SERVER` → port reclaimed

## Consumer design

- `register_adapter("ae_disposable_lifecycle")` in `ae_lifecycle_adapter.py`
- Admission via confined Shell-route ownership (`observe_confined_shell_app`)
- Protocol client remains ApolloExplorer-owned (`protocol/`)
- Framework retains admission, evidence, disposition; adapter owns AE lifecycle

## Open framework proposals (not in this PR’s scope to implement upstream)

1. `ADMIT_CONSUMER_BEHAVIOURAL_OWNERSHIP`
2. `CONFINED_APP_ASSERTION_LOCK`
