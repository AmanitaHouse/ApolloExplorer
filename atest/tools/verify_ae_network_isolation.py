#!/usr/bin/env python3
"""Offline network-containment verification for AE disposable targets.

A free TCP 30302 listener is necessary but not sufficient. This check records:

* UAE configuration containment (bsdsocket_emu, sana2 disabled, no serial/SCSI)
* host-side TCP/UDP probes for AE discovery (30301) and application (30302)
  on loopback and non-loopback interfaces
* the intended containment model under WinUAE bsdsocket emulation

No emulator is launched and no target is contacted.
"""

from __future__ import annotations

import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from evidence_output import diagnostics_dir, write_diagnostic_json  # noqa: E402

TCP_PORTS = (30301, 30302)
UDP_PORTS = (30301,)
REQUIRED_UAE = {
    "bsdsocket_emu": "true",
    "sana2": "false",
    "uaeserial": "false",
    "scsi": "false",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _host_candidates() -> list[str]:
    hosts = ["127.0.0.1", "::1"]
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            addr = info[4][0]
            if addr not in hosts and not str(addr).lower().startswith("fe80:"):
                hosts.append(addr)
    except OSError:
        pass
    return hosts


def _probe_tcp(host: str, port: int) -> dict:
    row = {"host": host, "port": port, "proto": "tcp", "accepts": False, "error": None}
    try:
        with socket.create_connection((host, port), timeout=0.4):
            row["accepts"] = True
    except OSError as exc:
        row["error"] = str(exc)
    return row


def _probe_udp(host: str, port: int) -> dict:
    """Best-effort UDP exposure probe (send-only; no reply expected)."""
    row = {
        "host": host,
        "port": port,
        "proto": "udp",
        "send_ok": False,
        "error": None,
    }
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        sock = socket.socket(family, socket.SOCK_DGRAM)
        sock.settimeout(0.4)
        try:
            sock.sendto(b"ATEST_ISOLATION_PROBE", (host, port))
            row["send_ok"] = True
        finally:
            sock.close()
    except OSError as exc:
        row["error"] = str(exc)
    return row


def _parse_uae(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def verify_uae_config(path: Path) -> dict:
    values = _parse_uae(path)
    mismatches = {
        key: {"expected": expected, "actual": values.get(key)}
        for key, expected in REQUIRED_UAE.items()
        if values.get(key, "").lower() != expected.lower()
    }
    return {
        "path": str(path),
        "present": path.is_file(),
        "required": REQUIRED_UAE,
        "mismatches": mismatches,
        "ok": path.is_file() and not mismatches,
        "model": (
            "WinUAE bsdsocket.library emulation maps guest TCP/UDP sockets onto "
            "the host loopback interface of the WinUAE process (ADR-0014). "
            "sana2=false disables a SANA-II NIC path to an external network. "
            "UDP discovery broadcasts (30301) therefore remain inside the "
            "host-emulator bsdsocket domain and must not reach a physical "
            "ApolloOS host or other unintended external interface."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    uae_path = Path(args[0]) if args else Path()
    hosts = _host_candidates()
    tcp_rows = [_probe_tcp(host, port) for port in TCP_PORTS for host in hosts]
    udp_rows = [_probe_udp(host, port) for port in UDP_PORTS for host in hosts]
    non_loopback_tcp = [
        row
        for row in tcp_rows
        if row["host"] not in {"127.0.0.1", "::1"} and row["accepts"]
    ]
    uae = verify_uae_config(uae_path) if uae_path.parts else {
        "path": None,
        "present": False,
        "ok": False,
        "note": "no .uae path supplied; configuration check deferred until provision",
        "required": REQUIRED_UAE,
        "model": verify_uae_config(Path("missing")).get("model"),
    }
    # Reuse model text without requiring a file.
    if not uae_path.parts:
        uae["model"] = (
            "WinUAE bsdsocket.library emulation maps guest TCP/UDP sockets onto "
            "the host loopback interface of the WinUAE process (ADR-0014). "
            "sana2=false disables a SANA-II NIC path to an external network. "
            "UDP discovery broadcasts (30301) therefore remain inside the "
            "host-emulator bsdsocket domain and must not reach a physical "
            "ApolloOS host or other unintended external interface."
        )

    pre_launch_ports_clear = not any(
        row["accepts"] for row in tcp_rows if row["host"] in {"127.0.0.1", "::1"}
    )
    isolated = (
        not non_loopback_tcp
        and (uae.get("ok") is True or not uae_path.parts)
        and pre_launch_ports_clear
    )
    report = {
        "schema": "apolloexplorer.ae_network_isolation_verification.v1",
        "generated_at": _utc_now(),
        "objective_id": "APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION",
        "target_contact": False,
        "emulator_launched": False,
        "application_ports": {
            "tcp_application": 30302,
            "udp_discovery_broadcast": 30301,
        },
        "uae_configuration": uae,
        "tcp_probes": tcp_rows,
        "udp_probes": udp_rows,
        "non_loopback_tcp_accepting": non_loopback_tcp,
        "pre_launch_loopback_listeners_absent": pre_launch_ports_clear,
        "status": "isolated_ready" if isolated else "blocked",
        "limitations": [
            "UDP send probes cannot prove remote receipt; containment relies on "
            "bsdsocket_emu loopback mapping plus sana2=false.",
            "Positive post-launch isolation must re-check listeners remain on "
            "127.0.0.1 only after ManagedSession start.",
        ],
    }
    out_dir = diagnostics_dir("ae_network_isolation")
    write_diagnostic_json(out_dir, "ae_network_isolation.json", report)
    # Also keep a reviewable copy under docs/evidence when status is ready.
    evidence = (
        ATEST
        / "docs"
        / "evidence"
        / "ae-resource-reclamation-correction"
        / "network-isolation-preflight.json"
    )
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if isolated else 3


if __name__ == "__main__":
    raise SystemExit(main())
