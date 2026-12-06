"""Host-side ApolloExplorer protocol client (independent behavioural oracle)."""

from __future__ import annotations

import socket
import struct
import time
from dataclasses import dataclass

from . import constants as C
from . import framing


@dataclass(frozen=True)
class DirEntry:
    entry_type: int
    size: int
    filename: str


@dataclass(frozen=True)
class ServerVersion:
    major: int
    minor: int
    rev: int
    release_type: str


@dataclass(frozen=True)
class ShutdownAck:
    msg_type: int
    message: str
    socket_closed: bool


class ApolloExplorerClient:
    """Connect → NEW_CLIENT_PORT reconnect → GET_VERSION readiness."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        listen_port: int = C.MAIN_LISTEN_PORTNUMBER,
        *,
        timeout: float = 5.0,
    ) -> None:
        if host not in {"127.0.0.1", "::1", "localhost"}:
            # Isolation: consumer oracle defaults to loopback only.
            raise ValueError(
                "ApolloExplorerClient refuses non-loopback hosts "
                f"({host!r}); bind disposable servers to 127.0.0.1"
            )
        self.host = "127.0.0.1" if host == "localhost" else host
        self.listen_port = listen_port
        self.timeout = timeout
        self._sock: socket.socket | None = None
        self.session_port: int | None = None
        self.version: ServerVersion | None = None
        self.last_shutdown_ack: ShutdownAck | None = None

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def __enter__(self) -> ApolloExplorerClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def connect_and_ready(self) -> ServerVersion:
        self.close()
        bootstrap = socket.create_connection(
            (self.host, self.listen_port), timeout=self.timeout
        )
        bootstrap.settimeout(self.timeout)
        try:
            header, payload = self._recv_message(bootstrap)
            if header.type != C.PMT_NEW_CLIENT_PORT or len(payload) < 2:
                raise RuntimeError(
                    f"expected NEW_CLIENT_PORT, got type=0x{header.type:x}"
                )
            (port,) = struct.unpack_from(">H", payload, 0)
            self.session_port = int(port)
        finally:
            bootstrap.close()

        self._sock = socket.create_connection(
            (self.host, self.session_port), timeout=self.timeout
        )
        self._sock.settimeout(self.timeout)
        self._send(framing.pack_simple(C.PMT_GET_VERSION))
        header, payload = self._recv_message(self._sock)
        if header.type != C.PMT_VERSION or len(payload) < 4:
            raise RuntimeError(f"expected VERSION, got type=0x{header.type:x}")
        major, minor, rev = struct.unpack_from(">BBB", payload, 0)
        rel = payload[3:4].decode("ascii", errors="replace") if len(payload) >= 4 else "?"
        self.version = ServerVersion(
            major=major,
            minor=minor,
            rev=rev,
            release_type=rel,
        )
        return self.version

    def list_directory(self, path: str) -> list[DirEntry]:
        if self._sock is None:
            raise RuntimeError("not connected")
        self._send(framing.pack_get_dir_list(path))
        header, payload = self._recv_message(self._sock)
        if header.type == C.PMT_FAILED:
            msg = payload.split(b"\x00", 1)[0].decode("latin-1", errors="replace")
            raise RuntimeError(f"GET_DIR_LIST failed: {msg}")
        if header.type != C.PMT_DIR_LIST:
            raise RuntimeError(f"expected DIR_LIST, got type=0x{header.type:x}")
        _count, raw = framing.parse_dir_list(payload)
        return [DirEntry(entry_type=t, size=s, filename=n) for t, s, n in raw]

    def shutdown_server(self) -> ShutdownAck:
        """Send PMT_SHUTDOWN_SERVER and verify documented PMT_CLOSING + EOF.

        Matches Amiga ``AEClientThread.c`` (`PMT_CLOSING` disconnect notice
        followed by `CloseSocket(newClientSocket)`). Fails closed if the server
        omits ``PMT_CLOSING`` or keeps the session socket open.
        """
        if self._sock is None:
            raise RuntimeError("not connected")
        self.last_shutdown_ack = None
        self._send(framing.pack_simple(C.PMT_SHUTDOWN_SERVER))
        deadline = time.monotonic() + self.timeout
        disconnect_msg: str | None = None
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("timed out waiting for PMT_CLOSING after shutdown")
            self._sock.settimeout(remaining)
            header, payload = self._recv_message(self._sock)
            if getattr(C, "PMT_PING", 0x00000022) == header.type:
                continue
            if header.type != C.PMT_CLOSING:
                raise RuntimeError(
                    f"expected PMT_CLOSING (0x{C.PMT_CLOSING:x}) after shutdown, "
                    f"got type=0x{header.type:x}"
                )
            disconnect_msg = framing.parse_disconnect(payload)
            break

        # Confirm the server independently closes the session socket after PMT_CLOSING.
        socket_closed = False
        eof_deadline = min(deadline, time.monotonic() + min(self.timeout, 5.0))
        while time.monotonic() < eof_deadline:
            rem = max(0.05, eof_deadline - time.monotonic())
            self._sock.settimeout(rem)
            try:
                extra = self._sock.recv(1)
            except (ConnectionResetError, BrokenPipeError):
                socket_closed = True
                break
            except TimeoutError:
                break
            if extra == b"":
                socket_closed = True
                break
        self.close()
        if not socket_closed:
            raise RuntimeError(
                "server sent PMT_CLOSING but did not close the session socket"
            )
        ack = ShutdownAck(
            msg_type=C.PMT_CLOSING,
            message=disconnect_msg or "",
            socket_closed=True,
        )
        self.last_shutdown_ack = ack
        return ack

    def _send(self, data: bytes) -> None:
        assert self._sock is not None
        self._sock.sendall(data)

    def _recv_exact(self, sock: socket.socket, n: int) -> bytes:
        buf = bytearray()
        deadline = time.monotonic() + self.timeout
        while len(buf) < n:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("AE protocol recv timed out")
            sock.settimeout(remaining)
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("AE connection closed")
            buf.extend(chunk)
        return bytes(buf)

    def _recv_message(self, sock: socket.socket) -> tuple[framing.Header, bytes]:
        hdr_bytes = self._recv_exact(sock, framing.HEADER_STRUCT.size)
        header = framing.unpack_header(hdr_bytes)
        payload_len = header.length - framing.HEADER_STRUCT.size
        payload = self._recv_exact(sock, payload_len) if payload_len else b""
        return header, payload
