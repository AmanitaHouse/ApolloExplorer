# ApolloExplorer qualified lifecycle acceptance — status

Objective: `APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`

Status: **offline corrections in progress for merge review** — live budget
exhausted; PR #3 merge held pending independent re-review.

## Executed live result (unchanged)

- Framework at execution: `e05575f25bdce78c28340e94e3c2e1079c0192de`
- Current consumer pin (post ATF PR #50/#51 merge): `42fdcdf52993885b1658d06f528a4951c5e5b0c7`
- Product source: `d6b85835022412310aa33d293f4f7ea6f3f0e0c8`
- Qualified server build: SHA-256 `a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f` under `atest/artifacts/builds/d6b8583-a0a164b7571c/`
- Historical tracked `atest/artifacts/ApolloExplorerSrv`: restored SHA-256 `12b837d0…` (run `289d6efd` identity)
- Target: `amigaos31-a4000-ae-1` :16815 — **TAINTED** (preserved)
- Session: `disposable-amigaos31-a4000-ae-1-58d2e14aa478` teardown verified
- Qual run `053ba244` ACCEPT; app run `235c6bf4` assertions OK; Stage 8 reclaim **FAIL Δ176**
- Verdict: **DEFECT_DETECTION_DEMONSTRATED** (not FUNCTIONAL_PASS)
- Historical `289d6efd` Δ 209728 unreclassified; `qualified-3` preserved

## Subsequent offline corrections (this update)

- Strengthened `qualified_acceptance.py` (measured reclaim required for FUNCTIONAL_PASS; DEFECT_DETECTION requires non-reclaim requirements passed; foreign artefacts refused; trusted machine vs workload binding).
- Consumer workspace ownership/cleanup aligned with framework fail-closed parent ownership; investigation note recorded — parent contribution to 176 bytes **not** quantified.
- Historical binary restored; new build relocated.
- Review evidence package under `docs/evidence/ae-qualified-lifecycle-acceptance/`.
- Product-correction proposal (+ upstream PR gate after validation) under `docs/proposals/`.

## CI availability

ApolloExplorer PR #3 currently reports **no GitHub Actions checks** on the
feature branch. Offline pytest is the consumer compatibility gate until CI is
configured.

## Safety

No new emulator launch, provisioning, recovery or hold clearance under the
current instruction. Confirm WinUAE not left running after local work.
