"""Prepare a freshly booted, harness-owned disposable WinUAE session for adoption.

A fresh boot of the disposable image reaches Workbench with an ``ATEST`` boot
Shell window open. The baseline must be taken without it, so the Shell is
closed with ``EndShell`` through the framework's hardened Shell delivery.
Only called inside a managed session opened by the adoption harness.
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable

BOOT_SHELL_TITLE = "ATEST"


def _amigent_env(host: str, key: str) -> None:
    os.environ["AMIGENT_TESTING"] = "1"
    os.environ["AMIGENT_TLS"] = "off"
    os.environ["AMIGENT_HOST"] = host
    os.environ["AMIGENT_KEY"] = key


def wait_for_workbench(
    *, host: str, port: int, key: str, timeout: float = 240.0, poll: float = 2.0
) -> dict[str, Any]:
    """Wait until Workbench menus are queryable through AmiGent."""
    _amigent_env(host, key)
    from amigent import safety
    from amigent.amigentd import Amigentd

    deadline = time.monotonic() + timeout
    attempts = 0
    last_error = ""
    while time.monotonic() < deadline:
        attempts += 1
        screen = Amigentd(host, port, timeout=30, key=key)
        try:
            safety.resume(host)
            screen.connect()
            menus = screen.menus() or []
            texts = [str(e.get("text", "")).lower() for e in menus if isinstance(e, dict)]
            if any("workbench" in t for t in texts):
                return {"status": "ready", "attempts": attempts}
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                screen.close()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(poll)
    return {"status": "timeout", "attempts": attempts, "last_error": last_error[:300]}


def close_boot_shell(*, host: str, port: int, key: str) -> dict[str, Any]:
    """Close the boot ``ATEST`` Shell window with EndShell; report if none is open."""
    _amigent_env(host, key)
    from amigent import safety, screentext
    from amigent.amigentd import Amigentd
    from amigent.channel import AmigaChannel
    from atestframework.adapt.amigent.shell_command_delivery import deliver_shell_command

    def open_channel() -> AmigaChannel:
        safety.resume(host)
        ch = AmigaChannel(host, port, timeout=30.0, key=key, address=host)
        ch.connect()
        return ch

    def with_channel(fn: Callable[[AmigaChannel], Any]) -> Any:
        ch = open_channel()
        try:
            return fn(ch)
        finally:
            ch.close()

    safety.resume(host)
    scr = Amigentd(host, port, timeout=60, key=key)
    scr.connect()
    try:
        tree = scr.ui_tree() or []
        shell_win = next(
            (
                w
                for w in tree
                if isinstance(w, dict)
                and w.get("kind") == "window"
                and BOOT_SHELL_TITLE in str(w.get("title", ""))
            ),
            None,
        )
        if shell_win is None:
            return {"status": "no_boot_shell"}
        res = deliver_shell_command(
            command="EndShell",
            screen_text=lambda: with_channel(
                lambda c: screentext.render(screentext.parse(c.screen_text()), "", "", None, False)
            ),
            type_text=scr.type_text,
            key=scr.press,
            shell=shell_win,
            click=scr.click,
            tasks=lambda: with_channel(lambda c: c.tasks()),
            allow_window_close=True,
        )
    finally:
        scr.close()
    time.sleep(1.0)
    scr2 = Amigentd(host, port, timeout=60, key=key)
    scr2.connect()
    try:
        still_open = any(
            isinstance(w, dict)
            and w.get("kind") == "window"
            and BOOT_SHELL_TITLE in str(w.get("title", ""))
            for w in (scr2.ui_tree() or [])
        )
    finally:
        scr2.close()
    return {
        "status": "closed" if not still_open else "still_open",
        "submission_state": getattr(res, "submission_state", None),
        "notes": list(getattr(res, "notes", []) or [])[:10],
    }
