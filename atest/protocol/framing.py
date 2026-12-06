"""Big-endian AE message framing (wire format matches Amiga / Qt client)."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from . import constants as C


HEADER_STRUCT = struct.Struct(">III")  # token, type, length


@dataclass(frozen=True)
class Header:
    token: int
    type: int
    length: int


def pack_header(msg_type: int, length: int) -> bytes:
    return HEADER_STRUCT.pack(C.MAGIC_TOKEN, msg_type, length)


def unpack_header(data: bytes) -> Header:
    if len(data) < HEADER_STRUCT.size:
        raise ValueError("truncated AE header")
    token, msg_type, length = HEADER_STRUCT.unpack_from(data)
    if token != C.MAGIC_TOKEN:
        raise ValueError(f"bad MAGIC_TOKEN: 0x{token:08x}")
    if length < HEADER_STRUCT.size or length > C.MAX_MESSAGE_LENGTH:
        raise ValueError(f"invalid AE length: {length}")
    return Header(token=token, type=msg_type, length=length)


def pack_simple(msg_type: int) -> bytes:
    return pack_header(msg_type, HEADER_STRUCT.size)


def pack_get_dir_list(path: str) -> bytes:
    path_bytes = path.encode("latin-1", errors="replace")
    if len(path_bytes) >= C.MAX_FILEPATH_LENGTH:
        raise ValueError("path too long for AE GET_DIR_LIST")
    # ProtocolMessageGetDirectoryList_t: header + uint32 length + path[1]
    body_len = 4 + len(path_bytes) + 1  # length field + path + NUL
    total = HEADER_STRUCT.size + body_len
    return (
        pack_header(C.PMT_GET_DIR_LIST, total)
        + struct.pack(">I", len(path_bytes) + 1)
        + path_bytes
        + b"\x00"
    )


def pack_new_client_port(port: int) -> bytes:
    total = HEADER_STRUCT.size + 2
    return pack_header(C.PMT_NEW_CLIENT_PORT, total) + struct.pack(">H", port)


def pack_version(major: int, minor: int, rev: int, release_type: int) -> bytes:
    total = HEADER_STRUCT.size + 4
    return pack_header(C.PMT_VERSION, total) + struct.pack(
        ">BBB", major, minor, rev
    ) + bytes([release_type & 0xFF])


DISCONNECT_MESSAGE_LEN = 128


def pack_disconnect(message: str = "Server is shutting down.") -> bytes:
    """Pack ProtocolMessageDisconnect_t (PMT_CLOSING + char message[128])."""
    raw = message.encode("latin-1", errors="replace")[: DISCONNECT_MESSAGE_LEN - 1]
    padded = raw + b"\x00" * (DISCONNECT_MESSAGE_LEN - len(raw))
    total = HEADER_STRUCT.size + DISCONNECT_MESSAGE_LEN
    return pack_header(C.PMT_CLOSING, total) + padded


def parse_disconnect(payload: bytes) -> str:
    """Decode ProtocolMessageDisconnect_t message field."""
    if not payload:
        return ""
    return payload[:DISCONNECT_MESSAGE_LEN].split(b"\x00", 1)[0].decode(
        "latin-1", errors="replace"
    )


def parse_dir_list(payload: bytes) -> tuple[int, list[tuple[int, int, str]]]:
    """Return (entry_count, [(type, size, filename), ...])."""
    if len(payload) < 4:
        raise ValueError("DIR_LIST missing entryCount")
    (entry_count,) = struct.unpack_from(">I", payload, 0)
    offset = 4
    entries: list[tuple[int, int, str]] = []
    for _ in range(entry_count):
        if offset + 12 > len(payload):
            raise ValueError("DIR_LIST truncated entry header")
        entry_size, ent_type, size = struct.unpack_from(">III", payload, offset)
        if entry_size < 12 or offset + entry_size > len(payload):
            raise ValueError("DIR_LIST bad entrySize")
        name_bytes = payload[offset + 12 : offset + entry_size]
        name = name_bytes.split(b"\x00", 1)[0].decode("latin-1", errors="replace")
        entries.append((ent_type, size, name))
        offset += entry_size
    return entry_count, entries


def build_dir_list(path: str, names: list[tuple[str, int, int]]) -> bytes:
    """Build PMT_DIR_LIST. names: (filename, type, size). First entry is path."""
    entries_bin = bytearray()
    # Root/path entry first (matches Amiga DirectoryList.c behaviour)
    all_entries = [(path, C.DET_ROOT, 0), *names]

    for filename, ent_type, size in all_entries:
        name_b = filename.encode("latin-1", errors="replace") + b"\x00"
        # ProtocolMessage_DirEntry_t: entrySize, type, size, filename[1...]
        entry_size = 12 + len(name_b)
        entries_bin += struct.pack(">III", entry_size, ent_type, size)
        entries_bin += name_b

    body = struct.pack(">I", len(all_entries)) + entries_bin
    total = HEADER_STRUCT.size + len(body)
    return pack_header(C.PMT_DIR_LIST, total) + body
