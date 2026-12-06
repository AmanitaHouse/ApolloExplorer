#!/usr/bin/env python3
import socket
import sys

port = int(sys.argv[1]) if len(sys.argv) > 1 else 30302
try:
    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
        print("OPEN")
        raise SystemExit(0)
except OSError as exc:
    print(f"CLOSED {exc}")
    raise SystemExit(1)
