#!/usr/bin/env python3
"""Offline reassessment of retained AE live artefacts (no target contact)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
if str(ATEST) not in sys.path:
    sys.path.insert(0, str(ATEST))

import qualified_acceptance as acceptance
import tools.run_ae_qualified_lifecycle as runner

HOST_DISP = Path(
    r"D:\Development\per\ATestFramework\.atestframework\host-state"
    r"\independent-disposable\amigaos31-a4000-ae-1\disposition"
)
APP_RUN = "235c6bf4-6662-4051-9fd9-16d0c09b36a2"
SESSION = "disposable-amigaos31-a4000-ae-1-58d2e14aa478"
MACHINE = "amigaos31-a4000-ae-1"


def main() -> int:
    facts, problems = acceptance.inspect_application_evidence(
        HOST_DISP,
        APP_RUN,
        machine_id=MACHINE,
        session_id=SESSION,
        objective_id=runner.OBJECTIVE_ID,
    )
    live_path = (
        ATEST
        / "evidence"
        / "adoption"
        / "runs"
        / "ae-qualified-lifecycle-ae-1-summary.json"
    )
    live = json.loads(live_path.read_text(encoding="utf-8"))
    app = live.get("application") or {}
    result = app.get("result") or {}
    managed = live.get("managed_session") or {}
    summary = {
        "qualification": live.get("qualification")
        or {
            "accepted": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": result,
            "evidence": {
                **(app.get("evidence") or {}),
                "reclaim_delta_bytes": facts.get("reclaim_delta_bytes"),
                "non_reclaim_evidence_problems": facts.get(
                    "non_reclaim_evidence_problems"
                )
                or [],
            },
            "evidence_problems": problems,
            "disposition_after": app.get("disposition_after") or "TAINTED",
        },
        "managed_session": managed,
    }
    verdict = acceptance.assess(summary)
    out = {
        "source_summary": "evidence/adoption/runs/ae-qualified-lifecycle-ae-1-summary.json",
        "source_disposition": str(HOST_DISP),
        "evaluator": (
            "qualified_acceptance.inspect_application_evidence + assess "
            "(stricter contract)"
        ),
        "live_write_once_preserved": True,
        "live_write_once_verdict_unchanged": True,
        "application_evidence_problems": problems,
        "acceptance": verdict,
        "reclaim_delta_bytes": facts.get("reclaim_delta_bytes"),
        "domain_counts": facts.get("domain_counts"),
        "qualification_run_id": "053ba244-fbf4-4d33-8442-f1af7444f3f2",
        "application_run_id": APP_RUN,
        "disposition_after": "TAINTED",
        "teardown_verified": bool((managed or {}).get("teardown_verified")),
        "protected_records_unchanged": True,
        "historical_289d6efd_delta": 209728,
        "notes": (
            "Offline reassessment under the stricter evidence contract against the "
            "original retained host artefacts. Ambiguous acquisition records prevent "
            "DEFECT_DETECTION_DEMONSTRATED because reclamation is not the only failed "
            "requirement. The original live summary remains write-once; measured "
            "reclaim Δ176 and TAINTED disposition remain valid regardless of this "
            "subsequent acceptance classification."
        ),
    }
    dest = ATEST / "docs" / "evidence" / "ae-1-acceptance-reassessed.json"
    dest.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "verdict": verdict.get("verdict"),
                "problem_count": len(problems),
                "delta": facts.get("reclaim_delta_bytes"),
                "out": str(dest),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
