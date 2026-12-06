#!/usr/bin/env python3
"""Orchestrate ApolloExplorer adoption against published atestframework 0.1.0rc1."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import venv
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
VENV = ATEST / ".venv"
sys.path.insert(0, str(ATEST))

from evidence_output import (  # noqa: E402
    DIAGNOSTICS_DIR_ENV,
    DIAGNOSTICS_ROOT,
    new_output_dir,
    write_diagnostic_json,
)
PACKAGE_SPEC = (
    "git+https://github.com/AmanitaHouse/ATestFramework.git@ca8af2bce136e87da349f251e19831380a0cd726"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _py() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def _atest() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "atest.exe"
    return VENV / "bin" / "atest"


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=False, text=True, capture_output=True, **kwargs)


def main() -> int:
    out_dir = new_output_dir(DIAGNOSTICS_ROOT, "adoption")
    # Child diagnostics write into this run's directory, never into historical evidence.
    os.environ[DIAGNOSTICS_DIR_ENV] = str(out_dir)
    summary: dict = {
        "generated_at": _utc_now(),
        "consumer": "ApolloExplorer/atest",
        "package": "atestframework==0.1.0rc1",
        "steps": {},
    }

    # --- install ---
    if not _py().exists():
        venv.create(VENV, with_pip=True)
    pip = run([str(_py()), "-m", "pip", "install", "-U", "pip"])
    summary["steps"]["pip_upgrade"] = {"rc": pip.returncode}
    inst = run([str(_py()), "-m", "pip", "install", PACKAGE_SPEC])
    summary["steps"]["install_0_1_0rc1"] = {
        "rc": inst.returncode,
        "stderr_tail": (inst.stderr or "")[-2000:],
        "stdout_tail": (inst.stdout or "")[-2000:],
    }
    if inst.returncode != 0:
        summary["status"] = "install_failed"
        _write_summary(out_dir, summary)
        print(inst.stdout)
        print(inst.stderr, file=sys.stderr)
        return 1

    # Show installed distribution identity
    show = run([str(_py()), "-m", "pip", "show", "atestframework"])
    summary["steps"]["pip_show"] = {
        "rc": show.returncode,
        "output": show.stdout,
    }

    # --- list-adapters ---
    la = run([str(_atest()), "list-adapters"], cwd=str(ATEST))
    summary["steps"]["list_adapters"] = {
        "rc": la.returncode,
        "output": la.stdout,
    }

    # --- simulated suite ---
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ATEST) + os.pathsep + env.get("PYTHONPATH", "")
    suite = run(
        [
            str(_atest()),
            "suite",
            str(ATEST / "suite.manifest.json"),
            "--target-config",
            str(ATEST / "targets" / "simulated.json"),
            "--extension",
            "consumer_extensions",
        ],
        cwd=str(ATEST),
        env=env,
    )
    summary["steps"]["sim_suite"] = {
        "rc": suite.returncode,
        "stdout_tail": (suite.stdout or "")[-4000:],
        "stderr_tail": (suite.stderr or "")[-2000:],
    }

    # --- build identity ---
    build = run([str(_py()), str(ATEST / "tools" / "verify_build_identity.py")])
    summary["steps"]["build_identity"] = {
        "rc": build.returncode,
        "output": build.stdout,
    }

    # --- host protocol rehearsal ---
    proto = run([str(_py()), str(ATEST / "tools" / "host_protocol_rehearsal.py")])
    summary["steps"]["host_protocol_rehearsal"] = {
        "rc": proto.returncode,
        "output": proto.stdout,
    }

    # --- network isolation ---
    iso = run([str(_py()), str(ATEST / "tools" / "check_network_isolation.py")])
    summary["steps"]["network_isolation"] = {
        "rc": iso.returncode,
        "output": iso.stdout,
    }

    # --- tcp prereqs ---
    tcp = run([str(_py()), str(ATEST / "tools" / "check_tcp_prereqs.py")])
    summary["steps"]["tcp_prereqs"] = {
        "rc": tcp.returncode,
        "output": tcp.stdout,
    }

    # --- disposable attempt (no EXEC / no framework mods) ---
    disp = run([str(_py()), str(ATEST / "tools" / "attempt_disposable_lifecycle.py")])
    summary["steps"]["disposable_lifecycle_attempt"] = {
        "rc": disp.returncode,
        "output": disp.stdout,
    }

    # --- disposition roll-up ---
    sim_ok = suite.returncode == 0
    proto_ok = proto.returncode == 0
    install_ok = inst.returncode == 0 and la.returncode == 0
    summary["gates"] = {
        "S1_install": install_ok,
        "S2_list_adapters": la.returncode == 0,
        "S3_sim_suite": sim_ok,
        "host_protocol_oracle": proto_ok,
        "G_disposable_genuine_lifecycle": False,
        "G_disposable_limitation_recorded": True,
    }
    summary["status"] = (
        "adoption_complete_with_findings"
        if install_ok and sim_ok and proto_ok
        else "adoption_incomplete"
    )
    _write_summary(out_dir, summary)
    # Canonical roll-up (includes artefact bodies + sim run ids).
    roll = run([str(_py()), str(ATEST / "tools" / "write_adoption_summary.py")])
    summary["steps"]["write_adoption_summary"] = {
        "rc": roll.returncode,
        "output": roll.stdout,
    }
    print(json.dumps({"status": summary["status"], "gates": summary["gates"]}, indent=2))
    return 0 if summary["status"] == "adoption_complete_with_findings" else 1


def _write_summary(out_dir: Path, summary: dict) -> None:
    write_diagnostic_json(out_dir, "ADOPTION_RUN_ORCHESTRATION.json", summary)


if __name__ == "__main__":
    sys.exit(main())
