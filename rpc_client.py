"""
RPC Client Stub with integrated Hierarchical DNS Resolution.

Resolves the target service hostname via DNSResolver -> IP:Port,
marshals JSON-RPC requests over TCP, and unmarshals responses or raises RPCError.
"""

from __future__ import annotations

import argparse
import itertools
import socket
from typing import Any, Dict, Optional

from dns_resolver import DNSResolver, DNSResponse
from rpc_protocol import RPCError, make_request, recv_frame, send_frame


class RPCClientStub:
    """Client-side RPC stub that hides DNS lookup, framing, and socket I/O."""

    def __init__(
        self,
        service_host: str,
        port: int = 9000,
        timeout: float = 3.0,
        dns_mode: str = "iterative",
        resolver: Optional[DNSResolver] = None,
    ) -> None:
        self.service_host = service_host
        self.port = port
        self.timeout = timeout
        self.dns_mode = dns_mode
        self.resolver = resolver or DNSResolver()
        self._id_counter = itertools.count(1)
        self.resolved_ip: Optional[str] = None
        self.last_dns_response: Optional[DNSResponse] = None

    def resolve_endpoint(self) -> str:
        """Resolve service_host to an IPv4 address using the hierarchical DNS resolver."""
        ip, resp = self.resolver.resolve_host_ip(self.service_host, mode=self.dns_mode)
        self.resolved_ip = ip
        self.last_dns_response = resp
        return ip

    def call(
        self,
        method: str,
        params: Any = None,
        timeout: Optional[float] = None,
    ) -> Any:
        """Invoke a remote procedure by name and return its unmarshalled result."""
        if self.resolved_ip is None:
            self.resolve_endpoint()

        req_id = next(self._id_counter)
        payload = make_request(req_id, method, {} if params is None else params)
        effective_timeout = self.timeout if timeout is None else timeout

        with socket.create_connection(
            (self.resolved_ip, self.port), timeout=effective_timeout
        ) as sock:
            sock.settimeout(effective_timeout)
            send_frame(sock, payload)
            response = recv_frame(sock)

        if "error" in response:
            err = response["error"]
            raise RPCError(
                code=int(err.get("code", -1)),
                message=str(err.get("message", "Unknown RPC error")),
                request_id=response.get("id"),
            )
        return response.get("result")

    # --- Typed Proxy Methods ---

    def add(self, a: float, b: float) -> float:
        return self.call("add", {"a": a, "b": b})

    def divide(self, a: float, b: float) -> float:
        return self.call("divide", {"a": a, "b": b})

    def echo(self, message: str) -> Dict[str, Any]:
        return self.call("echo", {"message": message})

    def get_student_info(self, student_id: str) -> Dict[str, Any]:
        return self.call("get_student_info", {"student_id": student_id})

    def slow_task(self, seconds: float, timeout: Optional[float] = None) -> Dict[str, Any]:
        return self.call("slow_task", {"seconds": seconds}, timeout=timeout)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run sample RPC calls via DNS-resolved endpoint")
    parser.add_argument(
        "--host",
        default="api.ptithcm.edu.vn",
        help="Service domain name to resolve via DNS (default: api.ptithcm.edu.vn)",
    )
    parser.add_argument("--port", type=int, default=9000, help="RPC server TCP port (default: 9000)")
    parser.add_argument("--mode", default="iterative", choices=["iterative", "recursive"], help="DNS mode")
    args = parser.parse_args()

    client = RPCClientStub(service_host=args.host, port=args.port, dns_mode=args.mode)
    ip = client.resolve_endpoint()
    print(f"[RPC-CLIENT] DNS resolved '{args.host}' -> {ip}:{args.port} (mode={args.mode})")

    print(f"[RPC-CLIENT] add(15, 27)                  => {client.add(15, 27)}")
    print(f"[RPC-CLIENT] divide(100, 4)               => {client.divide(100, 4)}")
    print(f"[RPC-CLIENT] get_student_info(N23DCCN034) => {client.get_student_info('N23DCCN034')}")
    print(f"[RPC-CLIENT] echo('Hello INT1405')        => {client.echo('Hello INT1405')}")


if __name__ == "__main__":
    main()
