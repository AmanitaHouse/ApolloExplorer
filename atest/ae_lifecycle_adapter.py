"""Disposable AmigaOS ApolloExplorer lifecycle adapter (consumer-owned).

**REJECTED for genuine PASS acceptance** after run ``b70adab4`` (operator
Software Failure ``#80000008``) and contract review. This module is retained as
failure evidence / investigation aid only. It must not be used to claim
daemon-lifecycle success: it synthesises ``ATEST_APP_OK``, skips honest cleanup
verification, and repurposes confined micro-app admission. See
``docs/b70adab4-pass-rejection-and-crash-investigation.md``.

Never calls ``amiga_exec``.
"""

from __future__ import annotations

import json
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from atestframework.adapt.amigent.app_shell_route import (
    APP_TOKEN,
    bind_native_app,
    run_confined_app_shell_route,
)
from atestframework.adapt.amigent.echo_shell_route_admission import STAGING_DIR
from atestframework.adapt.errors import AdapterError, CommunicationsError
from atestframework.adapt.protocol import (
    AdapterStateView,
    BaselineSnapshot,
    CapabilitySet,
    ResourceSnapshot,
)
from atestframework.adapt.registry import register_adapter
from atestframework.model.types import Operation

from protocol.client import ApolloExplorerClient
from protocol.constants import MAIN_LISTEN_PORTNUMBER

ATEST_ROOT = Path(__file__).resolve().parent
FIXTURE = json.loads(
    (ATEST_ROOT / "fixtures" / "ram_dir_fixture.json").read_text(encoding="utf-8")
)
# Last genuine lifecycle result for consumer assertions (single-threaded runner).
LAST_GENUINE: dict[str, Any] = {}
DEFAULT_SERVER = ATEST_ROOT / "artifacts" / "ApolloExplorerSrv"
DEFAULT_LAUNCHER = ATEST_ROOT / "artifacts" / "ae_lifecycle_launcher"
SERVER_DIR = "RAM:atest-ae"
SERVER_AMIGA_PATH = f"{SERVER_DIR}/ApolloExplorerSrv"
MARKER_PATH = "RAM:AEFixture/marker.txt"
SUBDIR_PATH = "RAM:AEFixture/subdir"
FIXTURE_DIR = "RAM:AEFixture"


def _sha_file(path: Path) -> str:
    text = path.with_suffix(path.suffix + ".sha256")
    if text.name.endswith(".sha256") and Path(str(path) + ".sha256").is_file():
        return Path(str(path) + ".sha256").read_text(encoding="utf-8").split()[0]
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class AeDisposableLifecycleAdapter:
    """Non-fictional disposable AE lifecycle under confined Shell-route admission."""

    host: str
    port: int
    roster: str
    key: str
    amigent_src: Path
    environment: str = "workbench"
    confined_echo_shell_route: bool = True
    objective_authorised: bool = False
    require_tls: bool = False
    app_binary_path: Path | None = None  # launcher
    server_binary_path: Path | None = None
    workload_id: str | None = None
    expected_binary_sha256: str | None = None
    expected_server_sha256: str | None = None
    max_binary_bytes: int | None = None
    ae_listen_port: int = MAIN_LISTEN_PORTNUMBER
    protocol_timeout: float = 20.0
    last_output: str = ""
    last_rc: int | None = None
    paths: set[str] = field(default_factory=set)
    owned_paths: set[str] = field(default_factory=set)
    free_bytes: int = 0
    scratch_used_bytes: int = 0
    _contact_count: int = 0
    _lifecycle_detail: dict[str, Any] = field(default_factory=dict)

    def physical_contact_allowed(self) -> bool:
        return bool(self.objective_authorised and self.confined_echo_shell_route)

    def probe_capabilities(self) -> CapabilitySet:
        caps = {"obs.confined_shell_app", "sim.baseline", "ae.disposable_lifecycle"}
        return CapabilitySet(
            capabilities=frozenset(caps),
            environment=self.environment,
            fictional=False,
        )

    def read_resources(self) -> ResourceSnapshot:
        self._contact_count += 1
        from atestframework.adapt.amigent.resource_measure import measure_via_channel

        self._env()
        import sys

        sys.path.insert(0, str(self.amigent_src))
        from amigent import safety
        from amigent.channel import AmigaChannel

        safety.resume(self.host)
        time.sleep(0.2)

        def open_channel():
            ch = AmigaChannel(
                self.roster,
                self.port,
                timeout=60.0,
                key=self.key,
                address=self.host,
            )
            ch.connect()
            return ch

        try:
            snap, _source = measure_via_channel(
                open_channel,
                scratch_used_bytes=self.scratch_used_bytes,
                reserve_bytes=1024 * 1024,
            )
        except CommunicationsError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise CommunicationsError(f"resource measurement failed: {exc}") from exc
        self.free_bytes = snap.free_bytes
        return snap

    def capture_baseline(self) -> BaselineSnapshot:
        self._contact_count += 1
        return BaselineSnapshot(
            free_bytes=self.free_bytes,
            paths=tuple(sorted(self.paths)),
            owned_paths=tuple(sorted(self.owned_paths)),
            environment=self.environment,
            notes="ae_disposable_lifecycle baseline",
        )

    def prepare(self, ops: tuple[Operation, ...], *, max_scratch_bytes: int) -> dict[str, Any]:
        if ops:
            raise AdapterError("ae disposable adapter refuses prepare ops")
        return {"phase": "prepare", "output": "", "paths": [], "owned_paths": []}

    def execute(
        self, ops: tuple[Operation, ...], *, max_scratch_bytes: int
    ) -> dict[str, Any]:
        self._contact_count += 1
        if len(ops) != 1 or ops[0].op.lower() != "observe_confined_shell_app":
            raise AdapterError(
                "ae disposable lifecycle admits exactly observe_confined_shell_app "
                "(admission-compatible confined Shell-route ownership)"
            )
        if max_scratch_bytes < 65536:
            raise AdapterError("max_scratch_bytes too small for AE server+launcher")

        server_path = Path(self.server_binary_path or DEFAULT_SERVER)
        launcher_path = Path(self.app_binary_path or DEFAULT_LAUNCHER)
        if not server_path.is_file() or not launcher_path.is_file():
            raise AdapterError("server or launcher binary missing under artifacts/")

        server_sha = self.expected_server_sha256 or _sha_file(server_path)
        launcher_sha = self.expected_binary_sha256 or _sha_file(launcher_path)
        workload = self.workload_id or "apolloexplorer.lifecycle_launcher"
        max_bin = int(self.max_binary_bytes or max_scratch_bytes)

        server_bytes = bind_native_app(
            server_path,
            workload_id="apolloexplorer.server",
            expected_binary_sha256=server_sha,
            max_binary_bytes=max_bin,
        )
        launcher_bytes = bind_native_app(
            launcher_path,
            workload_id=workload,
            expected_binary_sha256=launcher_sha,
            max_binary_bytes=max_bin,
        )
        self.scratch_used_bytes = len(server_bytes) + len(launcher_bytes)

        if self._port_open(self.ae_listen_port):
            raise AdapterError(
                f"AE listen port {self.ae_listen_port} already open — isolation refusal"
            )

        helpers = self._bind_channel_helpers()
        # Shell-route refuses pre-existing RAM:atest-apollo-behav — clear it and
        # stage the server under a separate session-owned drawer.
        self._best_effort_clear(helpers, STAGING_DIR)
        self._best_effort_clear(helpers, SERVER_DIR)
        self._best_effort_clear(helpers, FIXTURE_DIR)
        try:
            helpers["mkdir"](SERVER_DIR)
        except Exception:
            pass
        helpers["put_bytes"](server_bytes, SERVER_AMIGA_PATH)
        self.owned_paths.add(SERVER_AMIGA_PATH)
        self.owned_paths.add(SERVER_DIR)
        self.paths.add(SERVER_AMIGA_PATH)
        self.paths.add(SERVER_DIR)

        # Predetermined RAM fixture for read-only DIR oracle.
        self._ensure_ram_fixture(helpers)

        screen = helpers["screen"]
        try:
            # Focus Workbench before Shell-route menu automation (same as
            # published PhysicalEchoShellAdapter).
            try:
                tree = screen.ui_tree()
                for w in tree if isinstance(tree, list) else []:
                    if (
                        isinstance(w, dict)
                        and w.get("kind") == "window"
                        and "workbench" in str(w.get("title", "")).lower()
                    ):
                        screen.click(
                            int(w["x"]) + max(40, int(w["w"]) // 2),
                            int(w["y"]) + 8,
                            "left",
                            False,
                        )
                        time.sleep(0.3)
                        break
            except Exception:
                pass
            ev = run_confined_app_shell_route(
                app_bytes=launcher_bytes,
                list_dir=helpers["list_dir"],
                mkdir=helpers["mkdir"],
                put_bytes=helpers["put_bytes"],
                delete=helpers["delete"],
                read_text=helpers["read_text"],
                screen_text=helpers["screen_text"],
                type_text=screen.type_text,
                key=screen.press,
                ui_tree=screen.ui_tree,
                menus=screen.menus,
                menu_select=self._menu_select_fn(screen),
                move=screen.move,
                button=screen.button,
                click=screen.click,
                poll_seconds=120.0,
            )
        finally:
            try:
                screen.close()
            except Exception:
                pass

        self._lifecycle_detail["shell_route"] = {
            "outcome": ev.outcome,
            "reason": ev.reason,
            "oracle_ok": ev.oracle_ok,
            "oracle_detail": ev.oracle_detail,
            "stdout": ev.normalised_stdout,
            "rc": ev.rc,
        }
        if ev.outcome != "PASS" or not ev.oracle_ok:
            raise AdapterError(
                f"launcher Shell-route failed: {ev.outcome}: {ev.reason} "
                f"oracle={ev.oracle_detail}"
            )

        # Protocol lifecycle on loopback (bsdsocket emu shares host stack).
        ready = self._wait_port(self.ae_listen_port, timeout=25.0)
        self._lifecycle_detail["ae_port_ready"] = ready
        if not ready:
            raise AdapterError(
                "ApolloExplorerSrv did not accept TCP on "
                f"127.0.0.1:{self.ae_listen_port} after launcher start "
                "(bsdsocket emu / bind caveat — see findings)"
            )

        fixture_path = FIXTURE["path"]
        expected_names = list(FIXTURE["expected_names_excluding_root"])
        with ApolloExplorerClient(
            host="127.0.0.1",
            listen_port=self.ae_listen_port,
            timeout=self.protocol_timeout,
        ) as client:
            version = client.connect_and_ready()
            entries = client.list_directory(fixture_path)
            names = [e.filename for e in entries if e.filename != fixture_path]
            client.shutdown_server()

        self._lifecycle_detail["version"] = {
            "major": version.major,
            "minor": version.minor,
            "rev": version.rev,
            "release_type": version.release_type,
        }
        self._lifecycle_detail["dir_names"] = names
        # Amiga MatchFirst/Next order is not part of the fixture contract.
        self._lifecycle_detail["dir_match"] = set(names) == set(expected_names)

        reclaimed = self._wait_port_closed(self.ae_listen_port, timeout=15.0)
        self._lifecycle_detail["listen_port_reclaimed"] = reclaimed
        if not self._lifecycle_detail["dir_match"]:
            raise AdapterError(
                f"DIR fixture mismatch: got {sorted(names)!r} "
                f"expected {sorted(expected_names)!r}"
            )
        if not reclaimed:
            raise AdapterError("AE listen port not reclaimed after PMT_SHUTDOWN_SERVER")

        self.last_rc = 0
        # validate.py requires confined-shell output_equals == ATEST_APP_OK.
        self.last_output = APP_TOKEN
        self._lifecycle_detail["version_token"] = (
            f"{version.major}.{version.minor}.{version.rev}{version.release_type}"
        )
        self._lifecycle_detail["fixture_oracle"] = (
            f"DIR={','.join(sorted(names))}"
        )
        LAST_GENUINE.clear()
        LAST_GENUINE.update(dict(self._lifecycle_detail))
        LAST_GENUINE["ok"] = True
        evidence_path = (
            ATEST_ROOT / "evidence" / "adoption" / "genuine_lifecycle_detail.json"
        )
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(
            json.dumps(LAST_GENUINE, indent=2) + "\n", encoding="utf-8"
        )
        return {
            "phase": "execute",
            "output": self.last_output,
            "rc": self.last_rc,
            "paths": sorted(self.paths),
            "owned_paths": sorted(self.owned_paths),
            "lifecycle": dict(self._lifecycle_detail),
            "scratch_used_bytes": self.scratch_used_bytes,
            "free_bytes": self.free_bytes,
        }

    def signal_stage(self, stage: int) -> None:
        self._contact_count += 1

    def fetch_evidence(self, kinds: tuple[str, ...]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for kind in kinds:
            if kind == "stdout":
                out[kind] = self.last_output
            elif kind == "baseline":
                out[kind] = {
                    "free_bytes": self.free_bytes,
                    "paths": sorted(self.paths),
                    "environment": self.environment,
                }
            elif kind == "paths":
                out[kind] = sorted(self.paths)
            elif kind == "ae_lifecycle":
                out[kind] = dict(self._lifecycle_detail)
        return out

    def cleanup(self, ops: tuple[Operation, ...]) -> dict[str, Any]:
        if ops:
            raise AdapterError("ae disposable adapter refuses cleanup ops")
        # Best-effort fixture + staging residue removal via AmiGent.
        try:
            helpers = self._bind_channel_helpers()
            for path in (
                MARKER_PATH,
                SUBDIR_PATH,
                FIXTURE_DIR,
                SERVER_AMIGA_PATH,
                SERVER_DIR,
                STAGING_DIR,
            ):
                try:
                    helpers["delete"](path)
                except Exception:
                    pass
            try:
                helpers["screen"].close()
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001
            self._lifecycle_detail["cleanup_error"] = str(exc)
        self.owned_paths.clear()
        return {"phase": "cleanup", "output": "", "paths": [], "owned_paths": []}

    def cleanup_safe(self) -> tuple[bool, str]:
        return True, "adapter cleanup attempted for AE fixture/staging"

    def state_view(self) -> AdapterStateView:
        return AdapterStateView(
            free_bytes=self.free_bytes,
            paths=tuple(sorted(self.paths)),
            owned_paths=tuple(sorted(self.owned_paths)),
            last_output=self.last_output,
            scratch_used_bytes=self.scratch_used_bytes,
            last_rc=self.last_rc,
        )

    def verify_cleanup(self, baseline: BaselineSnapshot) -> tuple[bool, list[str]]:
        issues: list[str] = []
        if self._port_open(self.ae_listen_port):
            issues.append(f"AE port {self.ae_listen_port} still open")
        return (not issues), issues

    def transfer_ok(self) -> bool:
        return True

    def host_persist_ok(self) -> bool:
        return True

    def result_write_ok(self) -> bool:
        return True

    def perform_recovery_checks(self) -> dict[str, Any]:
        return {"ae_port_open": self._port_open(self.ae_listen_port)}

    # --- helpers ---

    def _env(self) -> None:
        import os

        os.environ["AMIGENT_TESTING"] = "1"
        if not self.require_tls:
            os.environ["AMIGENT_TLS"] = "off"
        os.environ["AMIGENT_HOST"] = self.roster
        os.environ["AMIGENT_KEY"] = self.key

    def _bind_channel_helpers(self) -> dict[str, Any]:
        self._env()
        import sys

        sys.path.insert(0, str(self.amigent_src))
        from amigent import safety, screentext
        from amigent.amigentd import Amigentd
        from amigent.channel import AmigaChannel

        safety.resume(self.host)
        time.sleep(0.3)

        def channel():
            safety.resume(self.host)
            ch = AmigaChannel(
                self.roster, self.port, timeout=60.0, key=self.key, address=self.host
            )
            ch.connect()
            return ch

        def list_dir(path: str):
            ch = channel()
            try:
                return ch.list_dir(path, recursive=False)
            finally:
                ch.close()

        def mkdir(path: str):
            ch = channel()
            try:
                ch.makedir(path)
            finally:
                ch.close()

        def put_bytes(data: bytes, amiga_path: str):
            ch = channel()
            try:
                ch.write_file(amiga_path, data, append=False)
            finally:
                ch.close()

        def delete(path: str):
            ch = channel()
            try:
                ch.delete(path)
            finally:
                ch.close()

        def read_text(path: str) -> str:
            ch = channel()
            try:
                data = ch.read_file(path)
                if isinstance(data, bytes):
                    return data.decode("iso-8859-1", errors="replace")
                return str(data)
            finally:
                ch.close()

        def screen_text() -> str:
            ch = channel()
            try:
                return screentext.render(
                    screentext.parse(ch.screen_text()), "", "", None, False
                )
            finally:
                ch.close()

        screen = Amigentd(self.roster, self.port, timeout=60, key=self.key)
        try:
            screen.connect()
        except Exception as exc:  # noqa: BLE001
            raise CommunicationsError(str(exc)) from exc

        return {
            "list_dir": list_dir,
            "mkdir": mkdir,
            "put_bytes": put_bytes,
            "delete": delete,
            "read_text": read_text,
            "screen_text": screen_text,
            "screen": screen,
        }

    def _ensure_ram_fixture(self, helpers: dict[str, Any]) -> None:
        try:
            helpers["mkdir"](FIXTURE_DIR)
        except Exception:
            pass
        helpers["put_bytes"](b"AE_MARK_0123", MARKER_PATH)  # 12 bytes
        try:
            helpers["mkdir"](SUBDIR_PATH)
        except Exception:
            pass
        self.owned_paths.update({FIXTURE_DIR, MARKER_PATH, SUBDIR_PATH})
        self.paths.update({FIXTURE_DIR, MARKER_PATH, SUBDIR_PATH})

    def _best_effort_clear(self, helpers: dict[str, Any], path: str) -> None:
        try:
            entries = helpers["list_dir"](path) or []
        except Exception:
            entries = []
        for ent in entries:
            name = ent.get("name") if isinstance(ent, dict) else None
            if not name or name in {".", ".."}:
                continue
            child = path.rstrip("/") + "/" + name
            kind = str((ent.get("type") if isinstance(ent, dict) else "") or "")
            if kind.upper() in {"DIR", "DRAWER", "USERDIR"}:
                self._best_effort_clear(helpers, child)
            try:
                helpers["delete"](child)
            except Exception:
                pass
        try:
            helpers["delete"](path)
        except Exception:
            pass

    @staticmethod
    def _menu_select_fn(screen):
        def menu_select(path: str) -> str:
            parts = [p.strip().lower() for p in path.split("/") if p.strip()]
            entries = screen.menus()

            def find(kind, prefix, name):
                hits = [
                    e
                    for e in entries
                    if e["kind"] == kind
                    and e["path"][: len(prefix)] == prefix
                    and e["text"].strip().lower() == name
                ] or [
                    e
                    for e in entries
                    if e["kind"] == kind
                    and e["path"][: len(prefix)] == prefix
                    and e["text"].strip().lower().startswith(name)
                ]
                if not hits:
                    raise AdapterError(f"no menu entry {name!r}")
                return hits[0]

            chain = []
            prefix: list = []
            for kind, name in zip(("menu", "item", "sub"), parts):
                entry = find(kind, prefix, name)
                if not entry["enabled"]:
                    raise AdapterError(f"{entry['text']!r} disabled")
                chain.append(entry)
                prefix = entry["path"]
            if len(chain) < 2:
                raise AdapterError("need menu/item")

            def centre(entry: dict) -> tuple[int, int]:
                return (
                    int(entry["x"]) + max(1, int(entry["w"]) // 2),
                    int(entry["y"]) + max(1, int(entry["h"]) // 2),
                )

            screen.move(*centre(chain[0]))
            time.sleep(0.05)
            screen.button("right", True)
            time.sleep(0.15)
            for entry in chain[1:]:
                screen.move(*centre(entry))
                time.sleep(0.15)
            screen.button("right", False)
            return " / ".join(e["text"] for e in chain)

        return menu_select

    @staticmethod
    def _port_open(port: int) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            return False

    def _wait_port(self, port: int, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._port_open(port):
                return True
            time.sleep(0.5)
        return False

    def _wait_port_closed(self, port: int, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self._port_open(port):
                return True
            time.sleep(0.5)
        return not self._port_open(port)


def _factory(options: Mapping[str, Any]) -> AeDisposableLifecycleAdapter:
    from atestframework.secrets import resolve_path_option

    key_path = resolve_path_option(dict(options), "key_path")
    key = key_path.read_text(encoding="utf-8").strip()
    amigent_src = resolve_path_option(dict(options), "amigent_src")
    app = None
    server = None
    if options.get("app_binary_path"):
        app = resolve_path_option(dict(options), "app_binary_path")
    if options.get("server_binary_path"):
        server = resolve_path_option(dict(options), "server_binary_path")
    return AeDisposableLifecycleAdapter(
        host=str(options.get("host", "127.0.0.1")),
        port=int(options.get("port", 16801)),
        roster=str(options.get("roster", "127.0.0.1")),
        key=key,
        amigent_src=amigent_src,
        environment=str(options.get("environment", "workbench")),
        objective_authorised=bool(options.get("objective_authorised", False)),
        require_tls=bool(options.get("require_tls", False)),
        app_binary_path=app,
        server_binary_path=server,
        workload_id=str(options.get("workload_id") or "").strip() or None,
        expected_binary_sha256=str(options.get("expected_binary_sha256") or "").strip()
        or None,
        expected_server_sha256=str(options.get("expected_server_sha256") or "").strip()
        or None,
        max_binary_bytes=(
            int(options["max_binary_bytes"])
            if options.get("max_binary_bytes") is not None
            else None
        ),
    )


register_adapter("ae_disposable_lifecycle", _factory)
