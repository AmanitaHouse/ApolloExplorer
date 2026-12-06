#!/usr/bin/env python3
"""Host-side AE protocol rehearsal against a loopback mock (independent oracle).

This does not claim disposable AmigaOS genuineness. It proves the consumer-owned
protocol client can: ready → DIR fixture → orderly shutdown → port reclaim.
"""

from __future__ import annotations

import json
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ATEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ATEST))

from protocol.client import ApolloExplorerClient  # noqa: E402
from protocol.constants import DET_FILE, DET_USERDIR, PMT_CLOSING  # noqa: E402
from protocol.mock_server import MockApolloExplorerServer  # noqa: E402

EVIDENCE = ATEST / "evidence" / "adoption"
FIXTURE = json.loads(
    (ATEST / "fixtures" / "ram_dir_fixture.json").read_text(encoding="utf-8")
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    fixture_path = FIXTURE["path"]
    names = [
        (e["filename"], e["type_code"], e["size"])
        for e in FIXTURE["entries"]
        if e["filename"] != fixture_path
    ]
    # Prefer DET constants over JSON type_code for clarity in mock
    names = [("marker.txt", DET_FILE, 12), ("subdir", DET_USERDIR, 0)]

    report: dict = {
        "generated_at": _utc_now(),
        "kind": "host_protocol_rehearsal",
        "fixture_path": fixture_path,
    }

    with MockApolloExplorerServer(
        listen_port=0, fixture_path=fixture_path, fixture_names=names
    ) as server:
        report["listen_port"] = server.listen_port
        assert port_open(server.listen_port)

        with ApolloExplorerClient(
            host="127.0.0.1", listen_port=server.listen_port, timeout=5.0
        ) as client:
            version = client.connect_and_ready()
            report["version"] = {
                "major": version.major,
                "minor": version.minor,
                "rev": version.rev,
                "release_type": version.release_type,
            }
            entries = client.list_directory(fixture_path)
            report["dir_entries"] = [
                {"filename": e.filename, "type": e.entry_type, "size": e.size}
                for e in entries
            ]
            got_names = [e.filename for e in entries if e.filename != fixture_path]
            expected = FIXTURE["expected_names_excluding_root"]
            report["dir_match"] = got_names == expected
            if got_names != expected:
                report["status"] = "dir_fixture_mismatch"
                report["expected_names"] = expected
                report["got_names"] = got_names
                (EVIDENCE / "host_protocol_rehearsal.json").write_text(
                    json.dumps(report, indent=2) + "\n", encoding="utf-8"
                )
                print(json.dumps(report, indent=2))
                return 1

            ack = client.shutdown_server()
            report["shutdown_requested_by_client"] = True
            report["shutdown_ack"] = {
                "msg_type": ack.msg_type,
                "msg_type_hex": f"0x{ack.msg_type:08x}",
                "message": ack.message,
                "socket_closed": ack.socket_closed,
            }

        # Allow mock server thread to independently terminate & close listen port
        # before the context manager exits.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and port_open(server.listen_port):
            time.sleep(0.05)

        report["mock_shutdown_flag"] = server.shutdown_requested
        report["clients_served"] = server.clients_served
        report["listen_port_closed_before_ctx_exit"] = not port_open(server.listen_port)

    # After context exit, listen socket must remain closed (reclaim).
    time.sleep(0.1)
    still_open = port_open(report["listen_port"])
    report["listen_port_reclaimed"] = not still_open

    ack_ok = (
        report.get("shutdown_ack", {}).get("msg_type") == PMT_CLOSING
        and bool(report.get("shutdown_ack", {}).get("message"))
        and bool(report.get("shutdown_ack", {}).get("socket_closed"))
    )
    ok = (
        report.get("dir_match")
        and ack_ok
        and report.get("mock_shutdown_flag")
        and report.get("listen_port_closed_before_ctx_exit")
        and report.get("listen_port_reclaimed")
    )
    report["status"] = "pass" if ok else "fail"
    (EVIDENCE / "host_protocol_rehearsal.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
