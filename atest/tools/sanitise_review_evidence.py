#!/usr/bin/env python3
"""Copy raw evidence aside and write a sanitised review pack (no secrets/paths).

Write-once: an existing review pack or raw copy is never replaced or deleted,
so the preserved ``b70adab4`` review evidence cannot be regenerated over.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import EvidenceOverwriteRefused, write_once_json  # noqa: E402

RAW_ROOT = ATEST / "evidence" / "raw"
REV = ATEST / "evidence" / "review"
ADOPT = ATEST / "evidence" / "adoption"
PASS_RUN = (
    ATEST
    / ".atestframework"
    / "host-state"
    / "disposable-lifecycle"
    / "runs"
    / "b70adab4-5f59-4098-b741-23eb62ed2621"
)


def main() -> int:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    outputs = [REV / n for n in (
        "GENUINE_LIFECYCLE_SUMMARY.json", "genuine_lifecycle_detail.json", "build_identity.json",
    )]
    existing = [str(p) for p in outputs if p.exists()]
    if existing:
        raise EvidenceOverwriteRefused(f"review pack already exists; not regenerating: {existing}")
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    REV.mkdir(parents=True, exist_ok=True)
    if ADOPT.exists():
        shutil.copytree(ADOPT, RAW_ROOT / f"adoption-{stamp}")  # fails if present
    if PASS_RUN.exists():
        run_dest = RAW_ROOT / "pass-run-b70adab4"
        if not run_dest.exists():
            shutil.copytree(PASS_RUN, run_dest)

    detail = json.loads((ADOPT / "genuine_lifecycle_detail.json").read_text(encoding="utf-8"))
    build = json.loads((ADOPT / "build_identity.json").read_text(encoding="utf-8"))
    summary = {
        "milestone": "genuine_disposable_lifecycle_pass",
        "assessment_prior": "adoption_complete_with_findings",
        "package": "atestframework==0.1.0rc1",
        "run_id": "b70adab4-5f59-4098-b741-23eb62ed2621",
        "functional": "PASS",
        "infrastructure": "COMPLETED",
        "genuine_lifecycle": {
            "shell_route_outcome": detail["shell_route"]["outcome"],
            "ae_port_ready": detail["ae_port_ready"],
            "version": detail["version"],
            "dir_match": detail["dir_match"],
            "dir_names_sorted": sorted(detail["dir_names"]),
            "listen_port_reclaimed": detail["listen_port_reclaimed"],
        },
        "build": {
            "status": build.get("status"),
            "crossdev": "GCC-6.50-Stable under WSL home ApolloCrossDev",
            "server_sha256": build.get("sha256"),
            "server_size": build.get("size_bytes"),
            "launcher_sha256": (build.get("launcher") or {}).get("sha256"),
        },
        "gaps_retained": [
            "ADMIT_CONSUMER_BEHAVIOURAL_OWNERSHIP",
            "CONFINED_APP_ASSERTION_LOCK",
        ],
        "notes": (
            "Absolute host paths and secrets omitted. "
            "Raw evidence retained under evidence/raw/ (local / gitignored)."
        ),
    }
    write_once_json(REV / "GENUINE_LIFECYCLE_SUMMARY.json", summary)
    write_once_json(REV / "genuine_lifecycle_detail.json", detail)
    sb = {
        k: v
        for k, v in build.items()
        if k not in {"amiga_dir", "path", "staged_path", "candidates_checked"}
    }
    if isinstance(sb.get("launcher"), dict):
        sb["launcher"] = {k: v for k, v in sb["launcher"].items() if k != "path"}
    write_once_json(REV / "build_identity.json", sb)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
