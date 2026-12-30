"""Unit tests for INT1405 - Lab 02 (RPC & DNS)."""

from __future__ import annotations

import socket
import unittest

from dns_resolver import DNSResolver
from rpc_client import RPCClientStub
from rpc_protocol import (
    ERR_INVALID_PARAMS,
    ERR_METHOD_NOT_FOUND,
    RPCError,
    decode_message,
    encode_message,
)
from rpc_server import RPCServerStub


class TestDNSResolver(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver = DNSResolver()

    def test_iterative_a_record(self) -> None:
        resp = self.resolver.resolve("rpc.service.ptithcm.edu.vn", qtype="A", mode="iterative")
        self.assertEqual(resp.status, "NOERROR")
        self.assertEqual(resp.answers[-1].rtype, "A")
        self.assertEqual(resp.answers[-1].value, "127.0.0.1")
        self.assertEqual(len(resp.trace), 3)  # Root -> TLD -> Auth

    def test_recursive_cname_chain(self) -> None:
        resp = self.resolver.resolve("calc.ptithcm.edu.vn", qtype="A", mode="recursive")
        self.assertEqual(resp.status, "NOERROR")
        rtypes = [r.rtype for r in resp.answers]
        self.assertEqual(rtypes, ["CNAME", "CNAME", "A"])
        self.assertEqual(resp.answers[-1].value, "127.0.0.1")

    def test_mx_record(self) -> None:
        resp = self.resolver.resolve("ptithcm.edu.vn", qtype="MX", mode="iterative")
        self.assertEqual(resp.status, "NOERROR")
        self.assertEqual(resp.answers[0].value, "10 mail.ptithcm.edu.vn.")

    def test_nxdomain(self) -> None:
        resp = self.resolver.resolve("doesnotexist.ptithcm.edu.vn", qtype="A", mode="iterative")
        self.assertEqual(resp.status, "NXDOMAIN")
        self.assertEqual(resp.answers, [])


class TestRPCClientServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = RPCServerStub(host="127.0.0.1", port=0, log_callback=lambda _: None)
        cls.server.start(background=True)
        cls.client = RPCClientStub(
            service_host="api.ptithcm.edu.vn",
            port=cls.server.port,
            timeout=2.0,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.stop()

    def test_protocol_framing(self) -> None:
        msg = {"jsonrpc": "2.0", "id": 1, "method": "add", "params": {"a": 1, "b": 2}}
        frame = encode_message(msg)
        self.assertEqual(decode_message(frame[4:]), msg)

    def test_rpc_add_and_divide(self) -> None:
        self.assertEqual(self.client.add(10, 25), 35)
        self.assertEqual(self.client.divide(20, 4), 5.0)
        self.assertEqual(self.client.resolved_ip, "127.0.0.1")

    def test_rpc_invalid_params(self) -> None:
        with self.assertRaises(RPCError) as ctx:
            self.client.divide(10, 0)
        self.assertEqual(ctx.exception.code, ERR_INVALID_PARAMS)

    def test_rpc_method_not_found(self) -> None:
        with self.assertRaises(RPCError) as ctx:
            self.client.call("nonexistent", {})
        self.assertEqual(ctx.exception.code, ERR_METHOD_NOT_FOUND)

    def test_rpc_timeout(self) -> None:
        with self.assertRaises((socket.timeout, TimeoutError)):
            self.client.slow_task(0.8, timeout=0.15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
