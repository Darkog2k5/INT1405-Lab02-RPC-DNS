"""
Automated Demo & Verification Script for INT1405 - Lab 02 (RPC & DNS).

Runs:
  Part 1 (--part dns): Hierarchical DNS resolution traces (A, CNAME, MX, NXDOMAIN)
                       in both Iterative and Recursive modes.
  Part 2 (--part rpc): End-to-end RPC Client-Server demo using DNS-resolved endpoint,
                       covering success calls, invalid params, unknown method, and timeout.

Usage:
  python run_demo.py              # Run both parts
  python run_demo.py --part dns   # Run DNS resolution trace only
  python run_demo.py --part rpc   # Run RPC client-server demo only
"""

from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path
from typing import List

from dns_resolver import DNSResolver
from rpc_client import RPCClientStub
from rpc_protocol import RPCError
from rpc_server import RPCServerStub

LOGS_DIR = Path(__file__).resolve().parent / "logs"


def run_dns_demo() -> str:
    lines: List[str] = []
    resolver = DNSResolver()

    lines.append("=" * 84)
    lines.append("PART 1: HIERARCHICAL DNS RESOLUTION TRACE (Root -> TLD .vn -> Auth ptithcm.edu.vn)")
    lines.append("=" * 84)

    test_cases = [
        ("Case 1.1: A Record (Iterative)", "rpc.service.ptithcm.edu.vn", "A", "iterative"),
        ("Case 1.2: CNAME Alias Chain (Recursive)", "api.ptithcm.edu.vn", "A", "recursive"),
        ("Case 1.3: MX Record (Iterative)", "ptithcm.edu.vn", "MX", "iterative"),
        ("Case 1.4: Non-Existent Domain - NXDOMAIN (Iterative)", "unknown.ptithcm.edu.vn", "A", "iterative"),
    ]

    for title, domain, qtype, mode in test_cases:
        lines.append("")
        lines.append(f"--- {title} ---")
        resp = resolver.resolve(domain, qtype=qtype, mode=mode)
        lines.append(resp.format_report())

    output = "\n".join(lines)
    print(output)
    LOGS_DIR.mkdir(exist_ok=True)
    (LOGS_DIR / "dns_trace.log").write_text(output + "\n", encoding="utf-8")
    return output


def run_rpc_demo(port: int = 9000) -> str:
    lines: List[str] = []

    def emit(msg: str) -> None:
        lines.append(msg)
        print(msg)

    emit("=" * 84)
    emit("PART 2: RPC CLIENT-SERVER STUB OVER DNS-RESOLVED ENDPOINT (JSON-RPC / TCP)")
    emit("=" * 84)

    server = RPCServerStub(host="127.0.0.1", port=port, log_callback=emit)
    server.start(background=True)
    actual_port = server.port

    try:
        client = RPCClientStub(
            service_host="api.ptithcm.edu.vn",
            port=actual_port,
            timeout=2.0,
            dns_mode="iterative",
        )
        ip = client.resolve_endpoint()
        emit("")
        emit(
            f"[RPC-CLIENT] Resolved 'api.ptithcm.edu.vn' via DNS -> {ip}:{actual_port} "
            f"(CNAME -> rpc.service.ptithcm.edu.vn -> {ip})"
        )
        emit("")

        # Case 2.1: Valid RPC - add
        emit("--- Case 2.1: RPC Success - add(15, 27) ---")
        res_add = client.add(15, 27)
        emit(f"[RPC-CLIENT] Result: {res_add}")

        # Case 2.2: Valid RPC - divide
        emit("")
        emit("--- Case 2.2: RPC Success - divide(100, 4) ---")
        res_div = client.divide(100, 4)
        emit(f"[RPC-CLIENT] Result: {res_div}")

        # Case 2.3: Valid RPC - get_student_info
        emit("")
        emit("--- Case 2.3: RPC Success - get_student_info('N23DCCN034') ---")
        res_stu = client.get_student_info("N23DCCN034")
        emit(f"[RPC-CLIENT] Result: {res_stu}")

        # Case 2.4: RPC Error - Invalid Params (division by zero)
        emit("")
        emit("--- Case 2.4: RPC Error - Invalid Params: divide(10, 0) ---")
        try:
            client.divide(10, 0)
        except RPCError as exc:
            emit(f"[RPC-CLIENT] Caught expected {exc}")

        # Case 2.5: RPC Error - Method Not Found
        emit("")
        emit("--- Case 2.5: RPC Error - Method Not Found: multiply(3, 4) ---")
        try:
            client.call("multiply", {"a": 3, "b": 4})
        except RPCError as exc:
            emit(f"[RPC-CLIENT] Caught expected {exc}")

        # Case 2.6: RPC Timeout Handling
        emit("")
        emit("--- Case 2.6: RPC Timeout Handling - slow_task(1.2s) with timeout=0.3s ---")
        try:
            client.slow_task(1.2, timeout=0.3)
        except (socket.timeout, TimeoutError):
            emit("[RPC-CLIENT] Caught expected TimeoutError (server took longer than 0.3s)")

        emit("")
    finally:
        server.stop()

    output = "\n".join(lines)
    LOGS_DIR.mkdir(exist_ok=True)
    (LOGS_DIR / "rpc_trace.log").write_text(output + "\n", encoding="utf-8")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Lab 02 (RPC & DNS) Demo")
    parser.add_argument(
        "--part",
        choices=["all", "dns", "rpc"],
        default="all",
        help="Which part of the demo to run (default: all)",
    )
    parser.add_argument("--port", type=int, default=9000, help="TCP port for RPC server (default: 9000)")
    args = parser.parse_args()

    if args.part in ("all", "dns"):
        run_dns_demo()
        if args.part == "all":
            print("")
    if args.part in ("all", "rpc"):
        run_rpc_demo(port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
