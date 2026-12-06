#!/usr/bin/env python3
"""Orderly shutdown of a stray loopback ApolloExplorerSrv via PMT_SHUTDOWN_SERVER."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from protocol.client import ApolloExplorerClient  # noqa: E402
from protocol.constants import MAIN_LISTEN_PORTNUMBER  # noqa: E402


def main() -> int:
    try:
        with ApolloExplorerClient(
            host="127.0.0.1", listen_port=MAIN_LISTEN_PORTNUMBER, timeout=5.0
        ) as client:
            ver = client.connect_and_ready()
            print(f"connected version={ver.major}.{ver.minor}.{ver.rev}")
            client.shutdown_server()
            print("shutdown sent")
    except Exception as exc:  # noqa: BLE001
        print(f"shutdown_failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
