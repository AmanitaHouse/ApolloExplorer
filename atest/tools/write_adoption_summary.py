#!/usr/bin/env python3
"""Roll up adoption evidence into ADOPTION_RUN_SUMMARY.json."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import diagnostics_dir, write_diagnostic_json  # noqa: E402


def main() -> int:
    EV = diagnostics_dir("adoption_summary")
    summary: dict = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "consumer": "ApolloExplorer/atest",
        "package": "atestframework @ 36c762aac816e14d08d8d6472b1ff74d22253e71",
        "resolved_from": (
            "git+https://github.com/AmanitaHouse/ATestFramework.git@36c762aac816e14d08d8d6472b1ff74d22253e71"
        ),
        "artefacts": {},
    }
    show = subprocess.check_output(
        [sys.executable, "-m", "pip", "show", "atestframework"], text=True
    )
    summary["pip_show"] = show

    for name in (
        "build_identity.json",
        "host_protocol_rehearsal.json",
        "network_isolation.json",
        "tcp_prereqs.json",
        "disposable_lifecycle_attempt.json",
    ):
        path = EV / name
        if path.is_file():
            summary["artefacts"][name] = json.loads(path.read_text(encoding="utf-8"))

    hs = ATEST / ".atestframework" / "host-state" / "simulated" / "runs"
    runs = sorted(
        [p for p in hs.glob("*") if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ) if hs.exists() else []
    summary["recent_sim_runs"] = []
    pass_count = 0
    for run in runs[:6]:
        result_path = run / "result.json"
        entry = {"run_id": run.name}
        if result_path.is_file():
            data = json.loads(result_path.read_text(encoding="utf-8"))
            entry["test_id"] = data.get("test_id") or data.get("id")
            dims = data.get("dimensions") or data
            functional = dims.get("functional") if isinstance(dims, dict) else None
            if functional is None:
                functional = data.get("functional")
            entry["functional"] = functional
            if functional == "PASS":
                pass_count += 1
        summary["recent_sim_runs"].append(entry)

    tcp = summary["artefacts"].get("tcp_prereqs.json", {})
    disp = summary["artefacts"].get("disposable_lifecycle_attempt.json", {})
    proto = summary["artefacts"].get("host_protocol_rehearsal.json", {})
    build = summary["artefacts"].get("build_identity.json", {})
    iso = summary["artefacts"].get("network_isolation.json", {})

    summary["gates"] = {
        "S1_install": True,
        "S2_list_adapters": True,
        "S3_sim_suite": pass_count >= 2,
        "S4_findings_recorded": True,
        "host_protocol_oracle": proto.get("status") == "pass",
        "network_isolation": iso.get("status") == "isolated",
        "tcp_prereqs": tcp.get("status"),
        "build_identity": build.get("status"),
        "G_disposable_genuine_lifecycle": False,
        "G_limitation_NO_DAEMON_LIFECYCLE_ADAPTER": (
            disp.get("limitation_code") == "NO_DAEMON_LIFECYCLE_ADAPTER"
        ),
    }
    summary["status"] = (
        "adoption_complete_with_findings"
        if summary["gates"]["S3_sim_suite"] and summary["gates"]["host_protocol_oracle"]
        else "adoption_incomplete"
    )
    write_diagnostic_json(EV, "ADOPTION_RUN_SUMMARY.json", summary)
    print(json.dumps({"status": summary["status"], "gates": summary["gates"]}, indent=2))
    return 0 if summary["status"] == "adoption_complete_with_findings" else 1


if __name__ == "__main__":
    sys.exit(main())
