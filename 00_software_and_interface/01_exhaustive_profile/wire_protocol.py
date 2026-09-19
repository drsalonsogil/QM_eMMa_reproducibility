from __future__ import annotations

import json
import socket
import struct
from typing import Dict, Tuple

import numpy as np


MAGIC = b"G4P1"
PREFIX = struct.Struct("!4sQQ")  # magic, JSON bytes, binary bytes
MAX_JSON = 4 * 1024 * 1024
MAX_BLOB = 256 * 1024 * 1024


class ProtocolError(RuntimeError):
    pass


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    chunks = []
    got = 0
    while got < n:
        b = sock.recv(n - got)
        if not b:
            raise EOFError("Socket closed while receiving message")
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)


def encode_message(msg_type: str, meta=None, arrays=None) -> bytes:
    meta = {} if meta is None else dict(meta)
    arrays = {} if arrays is None else dict(arrays)

    binary_parts = []
    descriptors = []
    offset = 0

    for name, arr in arrays.items():
        a = np.ascontiguousarray(arr)
        # Network payloads are normalized to little-endian numeric arrays.
        if a.dtype.kind not in "fiu":
            raise TypeError(f"Array {name} has unsupported dtype {a.dtype}")
        if a.dtype.kind == "f":
            a = a.astype("<f8", copy=False)
        elif a.dtype.kind == "i":
            a = a.astype("<i8", copy=False)
        else:
            a = a.astype("<u8", copy=False)

        raw = a.tobytes(order="C")
        descriptors.append({
            "name": str(name),
            "dtype": a.dtype.str,
            "shape": list(a.shape),
            "offset": offset,
            "nbytes": len(raw),
        })
        binary_parts.append(raw)
        offset += len(raw)

    header = {
        "type": str(msg_type),
        "meta": meta,
        "arrays": descriptors,
    }
    h = json.dumps(header, separators=(",", ":")).encode("utf-8")
    blob = b"".join(binary_parts)

    if len(h) > MAX_JSON:
        raise ProtocolError(f"JSON header too large: {len(h)} bytes")
    if len(blob) > MAX_BLOB:
        raise ProtocolError(f"Binary payload too large: {len(blob)} bytes")

    return PREFIX.pack(MAGIC, len(h), len(blob)) + h + blob


def send_message(sock: socket.socket, msg_type: str, meta=None, arrays=None) -> int:
    data = encode_message(msg_type, meta=meta, arrays=arrays)
    sock.sendall(data)
    return len(data)


def recv_message(sock: socket.socket) -> Tuple[str, Dict, Dict[str, np.ndarray], int]:
    prefix = _recv_exact(sock, PREFIX.size)
    magic, njson, nblob = PREFIX.unpack(prefix)

    if magic != MAGIC:
        raise ProtocolError(f"Bad magic {magic!r}")
    if njson > MAX_JSON:
        raise ProtocolError(f"JSON header too large: {njson}")
    if nblob > MAX_BLOB:
        raise ProtocolError(f"Binary payload too large: {nblob}")

    hraw = _recv_exact(sock, njson)
    blob = _recv_exact(sock, nblob)

    header = json.loads(hraw.decode("utf-8"))
    arrays = {}

    for d in header.get("arrays", []):
        name = d["name"]
        dtype = np.dtype(d["dtype"])
        shape = tuple(d["shape"])
        off = int(d["offset"])
        nb = int(d["nbytes"])

        if off < 0 or nb < 0 or off + nb > len(blob):
            raise ProtocolError(f"Invalid binary slice for array {name}")

        a = np.frombuffer(blob, dtype=dtype, count=nb // dtype.itemsize, offset=off)
        a = a.reshape(shape).copy()
        arrays[name] = a

    total = PREFIX.size + njson + nblob
    return header["type"], header.get("meta", {}), arrays, total
