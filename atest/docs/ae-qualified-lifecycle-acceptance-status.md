# ApolloExplorer qualified lifecycle acceptance — status

Objective: `APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`

Status: **offline corrections complete for merge review** — live budget
exhausted; PR #3 merge held pending explicit operator authorisation.

## Executed live result (unchanged)

- Framework at execution: `e05575f25bdce78c28340e94e3c2e1079c0192de`
- Current consumer pin (post ATF PR #50/#51 merge): `42fdcdf52993885b1658d06f528a4951c5e5b0c7`
- Product source: `d6b85835022412310aa33d293f4f7ea6f3f0e0c8`
- Qualified server build: SHA-256 `a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f` under `atest/artifacts/builds/d6b8583-a0a164b7571c/`
- Historical tracked `atest/artifacts/ApolloExplorerSrv`: restored SHA-256 `12b837d0…` (run `289d6efd` identity)
- Target: `amigaos31-a4000-ae-1` :16815 — **TAINTED** (preserved)
- Session: `disposable-amigaos31-a4000-ae-1-58d2e14aa478` teardown verified
- Qual run `053ba244` ACCEPT; app run `235c6bf4` assertions OK; Stage 8 reclaim **FAIL Δ176**
- Original live verdict: **DEFECT_DETECTION_DEMONSTRATED** (write-once; preserved)
- Stricter offline reassessment against retained artefacts: **REJECTED**
  (two ambiguous acquisitions; reclamation is not the sole failed requirement)
- Measured Δ176 and TAINTED disposition remain valid regardless of the
  subsequent acceptance classification
- Historical `289d6efd` Δ 209728 unreclassified; `qualified-3` preserved

## Final offline corrections (review follow-up)

- Preservation comparison follows ATestFramework PR #49 approach:
  authority at `%LOCALAPPDATA%\ATestFramework\host-admission-authority.json`
  (SHA-256 `d4fa3f88…3577` verified; not recreated), dispositions identified by
  authoritative path including original `disposable-amigaos-a4000`, its
  preserved copy, and `apollo-v4-sa-phys-1`, retrospective comparison to PR #49
  digests (no contemporaneous AE pre-objective snapshot), local/remote release
  tag object identities unchanged.
- Offline pytest: **32 passed** against checkout with installed framework pin
  `42fdcdf` (see `docs/evidence/ae-offline-verification-final.json`).
- Durable evidence contract exercises consumer retain, framework lifecycle
  validation and the acceptance evaluator; ownership regressions cover
  parent-only cleanup, durable retention failure, partial marker creation,
  refused unowned deletion and unexpected-child preservation.
- Evidence package includes application and qualification `.bin` observation
  payloads; network isolation limitation recorded (TCP 30302 only; discovery
  traffic isolation not independently evidenced).
- Product proposal revised for a two-target control/correction comparison;
  live execution of that comparison is **not** authorised.

## CI availability

ApolloExplorer PR #3 currently reports **no GitHub Actions checks** on the
feature branch. Offline pytest is the consumer compatibility gate until CI is
configured.

## Safety

No new emulator launch, provisioning, recovery, hold clearance, product
`Amiga/` edits or upstream submission under the current instruction. Confirm
WinUAE not left running after local work.
