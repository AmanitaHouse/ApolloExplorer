#!/usr/bin/env python3
"""Best-effort recursive delete of confined Shell-route staging on disposable AmiGent."""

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
TARGETS = ("RAM:atest-apollo-behav", "RAM:atest-ae", "RAM:AEFixture")


def _delete_tree(ch, path: str, depth: int = 0) -> None:
    if depth > 8:
        return
    try:
        entries = ch.list_dir(path, recursive=False)
    except Exception as exc:  # noqa: BLE001
        print(f"list {path}: {exc}")
        entries = []
    for ent in entries or []:
        name = ent.get("name") if isinstance(ent, dict) else None
        kind = (ent.get("type") if isinstance(ent, dict) else "") or ""
        if not name or name in {".", ".."}:
            continue
        child = path.rstrip("/") + "/" + name
        if str(kind).upper() in {"DIR", "DRAWER", "USERDIR"}:
            _delete_tree(ch, child, depth + 1)
        try:
            ch.delete(child)
            print(f"deleted {child}")
        except Exception as exc:  # noqa: BLE001
            print(f"delete {child}: {exc}")
    try:
        ch.delete(path)
        print(f"deleted {path}")
    except Exception as exc:  # noqa: BLE001
        print(f"delete {path}: {exc}")


def main() -> int:
    os.environ["AMIGENT_TESTING"] = "1"
    os.environ["AMIGENT_TLS"] = "off"
    os.environ["AMIGENT_HOST"] = "127.0.0.1"
    key = KEY.read_text(encoding="utf-8").strip()
    os.environ["AMIGENT_KEY"] = key
    sys.path.insert(0, str(AMIGENT_SRC))
    from amigent import safety
    from amigent.channel import AmigaChannel

    safety.resume("127.0.0.1")
    time.sleep(0.3)
    ch = AmigaChannel("127.0.0.1", 16801, timeout=60.0, key=key, address="127.0.0.1")
    ch.connect()
    try:
        for path in TARGETS:
            _delete_tree(ch, path)
        print("RAM:", ch.list_dir("RAM:", recursive=False))
    finally:
        ch.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
