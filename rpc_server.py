"""
RPC Server & Server Stub built on Python standard library TCP sockets.

Unmarshals JSON-RPC requests, dispatches to registered procedures,
handles parameter validation and errors, and returns framed JSON-RPC responses.
"""

from __future__ import annotations

import argparse
import datetime
import json
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from rpc_protocol import (
    ERR_INTERNAL_ERROR,
    ERR_INVALID_PARAMS,
    ERR_INVALID_REQUEST,
    ERR_METHOD_NOT_FOUND,
    ERR_PARSE_ERROR,
    make_error,
    make_result,
    recv_frame,
    send_frame,
)


def _now_str() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]


# --- Sample Remote Procedures ---

STUDENTS_DB = {
    "N23DCCN034": {
        "student_id": "N23DCCN034",
        "full_name": "Pham Tuan Kiet",
        "email": "n23dccn034@student.ptithcm.edu.vn",
        "course": "INT1405 - Distributed Systems",
    }
}


def proc_add(a: float, b: float) -> float:
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        raise ValueError("Parameters 'a' and 'b' must be numbers")
    return a + b


def proc_divide(a: float, b: float) -> float:
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        raise ValueError("Parameters 'a' and 'b' must be numbers")
    if b == 0:
        raise ValueError("Division by zero is not allowed")
    return a / b


def proc_echo(message: str) -> Dict[str, Any]:
    if not isinstance(message, str):
        raise ValueError("Parameter 'message' must be a string")
    return {"echo": message, "server_time": _now_str()}


def proc_get_student_info(student_id: str) -> Dict[str, Any]:
    if not isinstance(student_id, str) or not student_id.strip():
        raise ValueError("Parameter 'student_id' must be a non-empty string")
    key = student_id.strip().upper()
    if key not in STUDENTS_DB:
        raise ValueError(f"Student '{key}' not found")
    return STUDENTS_DB[key]


def proc_slow_task(seconds: float = 1.0) -> Dict[str, Any]:
    if not isinstance(seconds, (int, float)) or seconds < 0:
        raise ValueError("Parameter 'seconds' must be a non-negative number")
    time.sleep(seconds)
    return {"completed_after_sec": seconds}


class RPCServerStub:
    """Server-side RPC stub: method registry, dispatching, and TCP server loop."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9000,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.host = host
        self.port = port
        self._methods: Dict[str, Callable[..., Any]] = {}
        self._sock: Optional[socket.socket] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._log_callback = log_callback or print
        self.logs: List[str] = []
        self._register_default_methods()

    def _log(self, msg: str) -> None:
        line = f"[{_now_str()}] [RPC-SERVER] {msg}"
        self.logs.append(line)
        self._log_callback(line)

    def register(self, name: str, func: Callable[..., Any]) -> None:
        self._methods[name] = func

    def _register_default_methods(self) -> None:
        self.register("add", proc_add)
        self.register("divide", proc_divide)
        self.register("echo", proc_echo)
        self.register("get_student_info", proc_get_student_info)
        self.register("slow_task", proc_slow_task)

    def dispatch(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and invoke a single JSON-RPC request dictionary."""
        req_id = request.get("id")
        if request.get("jsonrpc") != "2.0" or "method" not in request:
            return make_error(req_id, ERR_INVALID_REQUEST, "Invalid JSON-RPC 2.0 request")

        method_name = request["method"]
        params = request.get("params", {})

        func = self._methods.get(method_name)
        if func is None:
            return make_error(req_id, ERR_METHOD_NOT_FOUND, f"Method '{method_name}' not found")

        try:
            if isinstance(params, dict):
                result = func(**params)
            elif isinstance(params, list):
                result = func(*params)
            else:
                return make_error(req_id, ERR_INVALID_PARAMS, "Params must be a list or object")
            return make_result(req_id, result)
        except (TypeError, ValueError) as exc:
            return make_error(req_id, ERR_INVALID_PARAMS, str(exc))
        except Exception as exc:  # pragma: no cover
            return make_error(req_id, ERR_INTERNAL_ERROR, f"Internal error: {exc}")

    def _handle_client(self, conn: socket.socket, addr: tuple) -> None:
        with conn:
            conn.settimeout(10.0)
            while self._running:
                try:
                    request = recv_frame(conn)
                except ConnectionError:
                    break
                except socket.timeout:
                    break
                except (json.JSONDecodeError, ValueError) as exc:
                    err_resp = make_error(None, ERR_PARSE_ERROR, f"Parse error: {exc}")
                    try:
                        send_frame(conn, err_resp)
                    except OSError:
                        break
                    continue

                t0 = time.perf_counter()
                response = self.dispatch(request)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0

                status = "OK" if "result" in response else f"ERR({response['error']['code']})"
                self._log(
                    f"id={request.get('id')} client={addr[0]}:{addr[1]} "
                    f"method={request.get('method')} params={request.get('params')} "
                    f"=> {status} ({elapsed_ms:.2f} ms)"
                )
                try:
                    send_frame(conn, response)
                except OSError:
                    break

    def start(self, background: bool = False) -> None:
        """Bind and start accepting TCP connections."""
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.5)
        self._running = True
        self._log(f"Listening on {self.host}:{self.port} (methods: {', '.join(sorted(self._methods))})")

        if background:
            self._thread = threading.Thread(target=self._serve_loop, daemon=True)
            self._thread.start()
        else:
            try:
                self._serve_loop()
            except KeyboardInterrupt:
                self._log("Shutting down on KeyboardInterrupt...")
            finally:
                self.stop()

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while self._running:
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            worker = threading.Thread(target=self._handle_client, args=(conn, addr), daemon=True)
            worker.start()

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._log("Server stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the JSON-RPC TCP Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind IP address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=9000, help="Bind TCP port (default: 9000)")
    args = parser.parse_args()

    server = RPCServerStub(host=args.host, port=args.port)
    server.start(background=False)


if __name__ == "__main__":
    main()
