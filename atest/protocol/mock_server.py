"""Loopback-only mock AE server for host protocol rehearsal (not Amiga)."""

from __future__ import annotations

import socket
import threading
from typing import Callable

from . import constants as C
from . import framing


class MockApolloExplorerServer:
    """Session-owned mock that binds only to 127.0.0.1."""

    def __init__(
        self,
        *,
        listen_port: int = 0,
        fixture_path: str = "RAM:AEFixture",
        fixture_names: list[tuple[str, int, int]] | None = None,
        on_shutdown: Callable[[], None] | None = None,
    ) -> None:
        self.fixture_path = fixture_path
        self.fixture_names = fixture_names or [
            ("marker.txt", C.DET_FILE, 12),
            ("subdir", C.DET_USERDIR, 0),
        ]
        self.on_shutdown = on_shutdown
        self._listen = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listen.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listen.bind(("127.0.0.1", listen_port))
        self._listen.listen(5)
        self.listen_port = int(self._listen.getsockname()[1])
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.shutdown_requested = False
        self.clients_served = 0

    def start(self) -> None:
        self._thread = threading.Thread(target=self._serve, name="ae-mock", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            # Unblock accept
            with socket.create_connection(("127.0.0.1", self.listen_port), timeout=0.5):
                pass
        except OSError:
            pass
        try:
            self._listen.close()
        except OSError:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def __enter__(self) -> MockApolloExplorerServer:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def _serve(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    self._listen.settimeout(0.5)
                    conn, _addr = self._listen.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                threading.Thread(
                    target=self._handle_bootstrap, args=(conn,), daemon=True
                ).start()
        finally:
            try:
                self._listen.close()
            except OSError:
                pass

    def _handle_bootstrap(self, conn: socket.socket) -> None:
        session = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        session.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        session.bind(("127.0.0.1", 0))
        session.listen(1)
        port = int(session.getsockname()[1])
        try:
            conn.sendall(framing.pack_new_client_port(port))
        finally:
            conn.close()
        session.settimeout(5.0)
        try:
            client, _ = session.accept()
        except OSError:
            session.close()
            return
        finally:
            session.close()
        self.clients_served += 1
        self._handle_client(client)

    def _handle_client(self, sock: socket.socket) -> None:
        sock.settimeout(5.0)
        try:
            while not self._stop.is_set():
                header, payload = self._recv(sock)
                if header.type == C.PMT_GET_VERSION:
                    sock.sendall(
                        framing.pack_version(
                            C.VERSION_MAJOR,
                            C.VERSION_MINOR,
                            C.VERSION_REVISION,
                            C.RELEASE_TYPE,
                        )
                    )
                elif header.type == C.PMT_GET_DIR_LIST:
                    # length-prefixed path in payload
                    if len(payload) < 4:
                        break
                    path = payload[4:].split(b"\x00", 1)[0].decode(
                        "latin-1", errors="replace"
                    )
                    if path != self.fixture_path:
                        fail = b"That path doesn't exist."
                        body = fail + b"\x00"
                        msg = (
                            framing.pack_header(
                                C.PMT_FAILED, framing.HEADER_STRUCT.size + len(body)
                            )
                            + body
                        )
                        sock.sendall(msg)
                    else:
                        sock.sendall(
                            framing.build_dir_list(path, self.fixture_names)
                        )
                elif header.type == C.PMT_SHUTDOWN_SERVER:
                    self.shutdown_requested = True
                    try:
                        sock.sendall(
                            framing.pack_disconnect("Server is shutting down.")
                        )
                    except OSError:
                        pass
                    if self.on_shutdown:
                        self.on_shutdown()
                    self._stop.set()
                    break
                else:
                    break
        except OSError:
            pass
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def _recv(self, sock: socket.socket) -> tuple[framing.Header, bytes]:
        hdr = self._recv_exact(sock, framing.HEADER_STRUCT.size)
        header = framing.unpack_header(hdr)
        need = header.length - framing.HEADER_STRUCT.size
        payload = self._recv_exact(sock, need) if need else b""
        return header, payload

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf.extend(chunk)
        return bytes(buf)
