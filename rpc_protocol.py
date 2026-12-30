"""
JSON-RPC 2.0-style Framing, Marshalling, and Error Codes over TCP Socket.

Wire format: [4-byte big-endian unsigned int length][UTF-8 JSON payload]
"""

from __future__ import annotations

import json
import socket
import struct
from typing import Any, Dict, Optional

HEADER_FORMAT = "!I"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAX_FRAME_BYTES = 1024 * 1024  # 1 MiB safety limit

# Standard JSON-RPC 2.0 error codes
ERR_PARSE_ERROR = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL_ERROR = -32603


class RPCError(Exception):
    """Raised when an RPC call returns a protocol or application error."""

    def __init__(self, code: int, message: str, request_id: Optional[int] = None) -> None:
        super().__init__(f"RPCError({code}): {message}")
        self.code = code
        self.message = message
        self.request_id = request_id


def encode_message(payload: Dict[str, Any]) -> bytes:
    """Marshal a dictionary into a length-prefixed UTF-8 JSON frame."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise ValueError(f"Payload too large: {len(body)} bytes")
    return struct.pack(HEADER_FORMAT, len(body)) + body


def decode_message(raw_body: bytes) -> Dict[str, Any]:
    """Unmarshal UTF-8 JSON bytes into a dictionary."""
    data = json.loads(raw_body.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON-RPC message must be a JSON object")
    return data


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly n bytes from a TCP socket, or raise ConnectionError on EOF."""
    chunks = []
    remaining = n
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("Socket closed before receiving complete frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def send_frame(sock: socket.socket, payload: Dict[str, Any]) -> None:
    """Send a framed JSON-RPC message over a TCP socket."""
    sock.sendall(encode_message(payload))


def recv_frame(sock: socket.socket) -> Dict[str, Any]:
    """Receive and unmarshal a framed JSON-RPC message from a TCP socket."""
    header = _recv_exact(sock, HEADER_SIZE)
    (length,) = struct.unpack(HEADER_FORMAT, header)
    if length == 0 or length > MAX_FRAME_BYTES:
        raise ValueError(f"Invalid frame length: {length}")
    body = _recv_exact(sock, length)
    return decode_message(body)


def make_request(request_id: int, method: str, params: Any) -> Dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
        "params": params,
    }


def make_result(request_id: Optional[int], result: Any) -> Dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": result,
    }


def make_error(request_id: Optional[int], code: int, message: str) -> Dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }
