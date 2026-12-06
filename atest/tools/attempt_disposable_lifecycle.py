#!/usr/bin/env python3
"""Attempt disposable AmigaOS AE lifecycle within published 0.1.0rc1 bounds.

Does not enable unrestricted EXEC, does not modify ATestFramework, and does not
contact physical ApolloOS. Where the published framework cannot start a
long-lived AE server, the limitation is recorded with evidence.
"""

from __future__ import annotations

import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
AMIGENT_PORT = 16801
sys.path.insert(0, str(ATEST))

from evidence_output import diagnostics_dir, write_diagnostic_json  # noqa: E402


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tcp_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> int:
    out_dir = diagnostics_dir("disposable_lifecycle_attempt")
    build = {}
    build_path = out_dir / "build_identity.json"
    if build_path.is_file():
        build = json.loads(build_path.read_text(encoding="utf-8"))

    report: dict = {
        "generated_at": _utc_now(),
        "kind": "disposable_lifecycle_attempt",
        "bounds": {
            "no_physical_apolloos": True,
            "no_unrestricted_exec": True,
            "no_framework_modifications": True,
            "no_catalogue_expansion": True,
            "published_package": "atestframework==0.1.0rc1",
        },
        "build_identity_status": build.get("status"),
        "steps": [],
    }

    def step(name: str, **kwargs) -> None:
        report["steps"].append({"name": name, **kwargs})

    # 1. TCP prereqs
    amigent_up = tcp_open("127.0.0.1", AMIGENT_PORT)
    ae_up = tcp_open("127.0.0.1", 30302)
    step(
        "tcp_prereqs",
        amigent_16801=amigent_up,
        ae_30302=ae_up,
    )

    if ae_up:
        report["status"] = "refused"
        report["limitation_code"] = "AE_PORT_ALREADY_BOUND"
        report["detail"] = (
            "Unrelated AE listener on 30302 — isolation failure; no contact attempted."
        )
        _write(out_dir, report)
        return 3

    if not amigent_up:
        step(
            "winuae_launch_not_attempted",
            reason=(
                "emulators are launched only by a harness-owned ManagedSession "
                "(tools/run_ae_lifecycle_adoption.py); this diagnostic never starts one"
            ),
        )
        report["status"] = "blocked"
        report["limitation_code"] = "DISPOSABLE_AMIGENT_NOT_REACHABLE"
        report["detail"] = (
            "Disposable AmiGent shell-route (127.0.0.1:16801) is not reachable. "
            "Cannot stage or observe on disposable AmigaOS without restoring WinUAE."
        )
        _write(out_dir, report)
        return 2

    step("amigent_reachable", port=AMIGENT_PORT)

    # 2. Assess published path for long-lived server start
    binary_ok = build.get("status") == "verified"
    step(
        "binary_binding_gate",
        verified=binary_ok,
        sha256=build.get("sha256"),
        limitation=None
        if binary_ok
        else build.get("limitation_code", "BINARY_IDENTITY_UNAVAILABLE"),
    )

    # Published confined_shell_app:
    # - transfers binary to RAM:
    # - executes via C:Execute and waits for completion
    # - oracles ATEST_APP_OK token
    # ApolloExplorerSrv is long-lived (main does not return until shutdown) and
    # does not emit ATEST_APP_OK. Using that adapter would hang or false-fail and
    # would not constitute honest session-owned daemon lifecycle support.
    report["limitation_code"] = "NO_DAEMON_LIFECYCLE_ADAPTER"
    report["status"] = "limitation_recorded"
    report["detail"] = (
        "Published atestframework 0.1.0rc1 provides confined Shell-route micro-app "
        "execution (observe_confined_shell_app) that waits for process completion and "
        "expects ATEST_APP_OK. ApolloExplorerSrv is a long-lived network service started "
        "with documented CLI (NAME/K,NOICON/s) and stopped via PMT_SHUTDOWN_SERVER or "
        "Ctrl-C. Starting it through the micro-app adapter would bypass honest lifecycle "
        "semantics (hang until timeout / wrong oracle). Unrestricted EXEC is refused by "
        "objective bounds. No silent bypass was performed."
    )
    report["retained_controls"] = [
        "no_amiga_exec",
        "no_framework_patch",
        "loopback_isolation_policy",
        "session_owned_shutdown_via_PMT_SHUTDOWN_SERVER_when_server_available",
    ]
    report["what_was_demonstrated_instead"] = [
        "simulated_lifecycle_wiring_via_consumer_extensions",
        "host_protocol_rehearsal_against_loopback_mock",
        "tcp_prereq_and_isolation_checks",
        "build_identity_attempt_with_limitation_evidence",
    ]
    step("daemon_lifecycle_gate", admitted=False, code="NO_DAEMON_LIFECYCLE_ADAPTER")

    # 3. If AE somehow becomes available later, consumer client is ready — probe only.
    if tcp_open("127.0.0.1", 30302):
        step("unexpected_ae_appeared", action="refusing_untracked_server")
        report["status"] = "refused"
        report["limitation_code"] = "AE_PORT_ALREADY_BOUND"

    _write(out_dir, report)
    # Exit 0 for honest limitation recording (adoption finding), not a silent pass.
    # Use 0 so orchestration continues; findings.md classifies this as a gap.
    return 0


def _write(out_dir: Path, report: dict) -> None:
    write_diagnostic_json(out_dir, "disposable_lifecycle_attempt.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    sys.exit(main())
