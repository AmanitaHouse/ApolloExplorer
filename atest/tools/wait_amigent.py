#!/usr/bin/env python3
import socket
import sys
import time


def main() -> int:
    for i in range(90):
        s = socket.socket()
        s.settimeout(0.5)
        try:
            s.connect(("127.0.0.1", 16801))
            print(f"READY {i}")
            return 0
        except OSError:
            time.sleep(1)
        finally:
            s.close()
    print("TIMEOUT")
    return 1


if __name__ == "__main__":
    sys.exit(main())
