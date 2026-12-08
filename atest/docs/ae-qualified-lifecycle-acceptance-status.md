# ApolloExplorer qualified lifecycle acceptance — status

Objective: `APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`

- Framework revision: `e05575f25bdce78c28340e94e3c2e1079c0192de` (PR #51 allowlist on PR #49 tree)
- Product source revision: `d6b85835022412310aa33d293f4f7ea6f3f0e0c8`
- Server binary SHA-256: `a0a164b7571c8f3c8c2c22e845d1674afe79b7e82c2f63f02131a1667412fb4f` (size 37192)
- Launcher SHA-256: `ac5956afad504efc1161c83a1c52342f4d76bb92ee301c9feffa5af48a733088`
- Target: `amigaos31-a4000-ae-1` at `127.0.0.1:16815` (fresh; `qualified-3` preserved)
- Session: `disposable-amigaos31-a4000-ae-1-58d2e14aa478` (`COMPLETED_TEARDOWN_VERIFIED`)
- Qualification run: `053ba244-fbf4-4d33-8442-f1af7444f3f2` — PASS / CLEAN / profile ACCEPT
- Application run: `235c6bf4-6662-4051-9fd9-16d0c09b36a2` — stages 1–7 complete (assertions satisfied); Stage 8 reclaim **FAIL**
- Application-ready baseline free: `9,555,040`; final free: `9,554,864`; reclaim delta **176** (tolerance 64)
- Disposition: **TAINTED** (not cleared; not reclassified)
- Acceptance verdict: **`DEFECT_DETECTION_DEMONSTRATED`** (qualified environment; not FUNCTIONAL_PASS)
- Historical run `289d6efd` (Δ **209,728**) retained unreclassified; different binary / environment / measurement boundary
- Protected records (`qualified-1/2/3`) unchanged; 0 WinUAE left running
- Live run was not repeated under this objective

## Source inspection at `d6b8583` (not runtime attribution)

- D1 (DirectoryList file-scope buffer): appears fixed in source
- D2 (SendFile interior FreeVec): appears fixed in source
- D3 (`FreeArgs` unreachable after early returns): still present

Do not attribute the measured 176-byte deficit to D3 without further evidence.
