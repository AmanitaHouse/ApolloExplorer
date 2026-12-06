#!/usr/bin/env python3
"""Confirm AE adoption oracle binds/contacts loopback only; flag foreign listeners."""

from __future__ import annotations

import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import diagnostics_dir, write_diagnostic_json  # noqa: E402

AE_PORTS = (30301, 30302)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def listeners_on(port: int) -> list[dict]:
    """Best-effort: try connecting to common non-loopback addresses (should fail)."""
    findings: list[dict] = []
    # Probe wildcard-style by attempting 0.0.0.0 connect (not meaningful) —
    # instead attempt the machine's hostname resolution and primary iface guess.
    candidates = ["127.0.0.1"]
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM):
            addr = info[4][0]
            if addr not in candidates and not addr.startswith("fe80:"):
                candidates.append(addr)
    except OSError:
        pass

    for host in candidates:
        entry = {"host": host, "port": port, "accepts_tcp": False, "error": None}
        try:
            with socket.create_connection((host, port), timeout=0.5):
                entry["accepts_tcp"] = True
        except OSError as exc:
            entry["error"] = str(exc)
        findings.append(entry)
    return findings


def main() -> int:
    out_dir = diagnostics_dir("network_isolation")
    port_reports = {str(p): listeners_on(p) for p in AE_PORTS}

    non_loopback_open = []
    for port, rows in port_reports.items():
        for row in rows:
            if row["host"] not in {"127.0.0.1", "::1"} and row["accepts_tcp"]:
                non_loopback_open.append(row)

    report = {
        "generated_at": _utc_now(),
        "policy": (
            "Adoption oracle and mock server bind 127.0.0.1 only. "
            "Unrelated network clients must not reach the disposable AE server."
        ),
        "ports": port_reports,
        "non_loopback_open": non_loopback_open,
        "status": "isolated" if not non_loopback_open else "exposure_detected",
    }
    if non_loopback_open:
        report["limitation_code"] = "AE_PORT_EXPOSED_NON_LOOPBACK"
        rc = 3
    else:
        rc = 0

    write_diagnostic_json(out_dir, "network_isolation.json", report)
    print(json.dumps(report, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())
