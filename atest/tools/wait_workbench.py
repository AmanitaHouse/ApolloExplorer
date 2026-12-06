#!/usr/bin/env python3
"""Wait until Workbench menus are queryable on disposable AmiGent."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

KEY = Path(
    "/mnt/d/Development/per/ATestFramework/.atestframework/host-state/"
    "physical-enablement/disposable-r92-a4000/evidence/shell-route-rehearsal/"
    "disposable-shell-route.key"
)
AMIGENT_SRC = Path("/tmp/amigent-areac-c-req3/src")


def main() -> int:
    os.environ["AMIGENT_TESTING"] = "1"
    os.environ["AMIGENT_TLS"] = "off"
    os.environ["AMIGENT_HOST"] = "127.0.0.1"
    key = KEY.read_text(encoding="utf-8").strip()
    os.environ["AMIGENT_KEY"] = key
    sys.path.insert(0, str(AMIGENT_SRC))
    from amigent.amigentd import Amigentd

    for i in range(60):
        screen = Amigentd("127.0.0.1", 16801, timeout=30, key=key)
        try:
            screen.connect()
            menus = screen.menus() or []
            texts = [str(e.get("text", "")).lower() for e in menus if isinstance(e, dict)]
            if any("workbench" in t for t in texts):
                print(f"WB_READY {i}")
                return 0
        except Exception as exc:  # noqa: BLE001
            print(f"wait {i}: {exc}")
        finally:
            try:
                screen.close()
            except Exception:
                pass
        time.sleep(2)
    print("WB_TIMEOUT")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
