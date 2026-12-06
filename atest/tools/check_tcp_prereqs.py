#!/usr/bin/env python3
"""Verify TCP/IP prerequisites for disposable AmigaOS AE adoption."""

from __future__ import annotations

import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import diagnostics_dir, write_diagnostic_json  # noqa: E402

# AmiGent shell-route daemon on disposable WinUAE (published consumer pattern)
AMIGENT_HOST = "127.0.0.1"
AMIGENT_PORT = 16801
AE_LISTEN_PORT = 30302
AE_BROADCAST_PORT = 30301


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def probe(host: str, port: int, timeout: float = 1.0) -> dict:
    result = {"host": host, "port": port, "open": False, "error": None}
    try:
        with socket.create_connection((host, port), timeout=timeout):
            result["open"] = True
    except OSError as exc:
        result["error"] = str(exc)
    return result


def main() -> int:
    out_dir = diagnostics_dir("tcp_prereqs")
    amigent = probe(AMIGENT_HOST, AMIGENT_PORT)
    ae_listen = probe(AMIGENT_HOST, AE_LISTEN_PORT)
    # Broadcast is UDP; TCP probe expected closed — record for isolation baseline.
    ae_bcast_tcp = probe(AMIGENT_HOST, AE_BROADCAST_PORT)

    report = {
        "generated_at": _utc_now(),
        "amigent_shell_route": amigent,
        "ae_listen_tcp": ae_listen,
        "ae_broadcast_tcp_probe": ae_bcast_tcp,
        "prerequisites": {
            "loopback_amigent_reachable": amigent["open"],
            "ae_server_already_listening": ae_listen["open"],
            "notes": (
                "Disposable AE adoption requires AmiGent on 127.0.0.1:16801 after "
                "WinUAE restore. AE listen 30302 should be closed until session-owned "
                "server start. Non-loopback AE contact is refused by the consumer client."
            ),
        },
    }

    if not amigent["open"]:
        report["status"] = "prereq_missing"
        report["limitation_code"] = "DISPOSABLE_AMIGENT_NOT_REACHABLE"
        rc = 2
    elif ae_listen["open"]:
        report["status"] = "unexpected_listener"
        report["limitation_code"] = "AE_PORT_ALREADY_BOUND"
        report["detail"] = (
            "Port 30302 is already open on loopback. Adoption requires a session-owned "
            "server; an unrelated listener violates isolation. Refusing to proceed."
        )
        rc = 3
    else:
        report["status"] = "ready_for_session_start"
        rc = 0

    write_diagnostic_json(out_dir, "tcp_prereqs.json", report)
    print(json.dumps(report, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())
