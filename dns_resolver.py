"""
DNS Hierarchical Resolver (Iterative & Recursive) with Query Trace Logging.

Loads hierarchical zone files (Root -> TLD -> Authoritative) from JSON
and simulates DNS name resolution supporting NS, A, CNAME, MX, and SRV records.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


DEFAULT_ZONES_DIR = Path(__file__).resolve().parent / "zones"
MAX_CNAME_DEPTH = 5


def normalize_name(name: str) -> str:
    """Normalize a domain name to lowercase FQDN ending with a dot."""
    cleaned = name.strip().lower()
    if not cleaned:
        return "."
    return cleaned if cleaned.endswith(".") else f"{cleaned}."


@dataclass
class DNSRecord:
    name: str
    rtype: str
    value: str
    ttl: int

    def __str__(self) -> str:
        return f"{self.name:<30} {self.ttl:<6} IN {self.rtype:<6} {self.value}"


@dataclass
class TraceStep:
    step: int
    mode: str
    sender: str
    target_ns: str
    target_ip: str
    query_name: str
    query_type: str
    status: str
    detail: str
    elapsed_ms: float

    def format_line(self) -> str:
        return (
            f"  [Step {self.step:02d} | {self.mode.upper():<9}] "
            f"{self.sender} -> {self.target_ns} ({self.target_ip}) | "
            f"Q: {self.query_name} ({self.query_type}) => "
            f"{self.status}: {self.detail} ({self.elapsed_ms:.2f} ms)"
        )


@dataclass
class DNSResponse:
    query_name: str
    query_type: str
    mode: str
    status: str  # NOERROR, NXDOMAIN, NODATA, CNAME_LOOP
    answers: List[DNSRecord] = field(default_factory=list)
    trace: List[TraceStep] = field(default_factory=list)

    def format_report(self) -> str:
        lines = [
            f"DNS Query: {self.query_name} | Type: {self.query_type} | Mode: {self.mode.upper()}",
            f"Status   : {self.status}",
            "Trace:",
        ]
        for step in self.trace:
            lines.append(step.format_line())
        lines.append("Answers:")
        if self.answers:
            for rec in self.answers:
                lines.append(f"  {rec}")
        else:
            lines.append("  (none)")
        return "\n".join(lines)


class NameServer:
    """Represents a single DNS nameserver authoritative for one zone."""

    def __init__(self, zone_file: Path) -> None:
        data = json.loads(zone_file.read_text(encoding="utf-8"))
        self.zone: str = normalize_name(data["zone"])
        self.nameserver: str = normalize_name(data["nameserver"])
        self.ip: str = data["ip"]
        self.records: List[DNSRecord] = [
            DNSRecord(
                name=normalize_name(r["name"]),
                rtype=r["type"].upper(),
                value=r["value"],
                ttl=int(r["ttl"]),
            )
            for r in data.get("records", [])
        ]

    def lookup(
        self, qname: str, qtype: str
    ) -> Tuple[str, List[DNSRecord], Optional[Tuple[str, str]]]:
        """
        Query this nameserver.
        Returns (status, records, referral) where:
          - status is one of: ANSWER, CNAME, REFERRAL, NODATA, NXDOMAIN
          - referral is (ns_name, ns_ip) when status == REFERRAL
        """
        qname = normalize_name(qname)
        qtype = qtype.upper()

        # 1. Direct match for requested record type
        exact_type = [r for r in self.records if r.name == qname and r.rtype == qtype]
        if exact_type:
            return "ANSWER", exact_type, None

        # 2. CNAME match (when not explicitly asking for CNAME)
        cnames = [r for r in self.records if r.name == qname and r.rtype == "CNAME"]
        if cnames:
            return "CNAME", cnames, None

        # 3. Check if this zone delegates a suffix of qname to a child nameserver
        best_ns: Optional[DNSRecord] = None
        for rec in self.records:
            if rec.rtype != "NS" or rec.name == self.zone:
                continue
            if qname == rec.name or qname.endswith("." + rec.name):
                if best_ns is None or len(rec.name) > len(best_ns.name):
                    best_ns = rec

        if best_ns is not None:
            ns_target = normalize_name(best_ns.value)
            glue = next(
                (r.value for r in self.records if r.name == ns_target and r.rtype == "A"),
                "unknown",
            )
            return "REFERRAL", [best_ns], (ns_target, glue)

        # 4. Domain exists in this zone with other record types -> NODATA
        any_match = [r for r in self.records if r.name == qname]
        if any_match:
            return "NODATA", [], None

        # 5. Domain does not exist -> NXDOMAIN
        return "NXDOMAIN", [], None


class DNSResolver:
    """Hierarchical DNS Resolver supporting Iterative and Recursive queries."""

    def __init__(self, zones_dir: Path = DEFAULT_ZONES_DIR) -> None:
        self.zones_dir = Path(zones_dir)
        self.servers_by_name: Dict[str, NameServer] = {}
        self.root_server: Optional[NameServer] = None
        self._load_zones()

    def _load_zones(self) -> None:
        for path in sorted(self.zones_dir.glob("*.json")):
            ns = NameServer(path)
            self.servers_by_name[ns.nameserver] = ns
            if ns.zone == ".":
                self.root_server = ns
        if self.root_server is None:
            raise RuntimeError(f"Root zone ('.') not found in {self.zones_dir}")

    def resolve(
        self, domain: str, qtype: str = "A", mode: str = "iterative"
    ) -> DNSResponse:
        mode = mode.lower()
        if mode not in ("iterative", "recursive"):
            raise ValueError("mode must be 'iterative' or 'recursive'")
        if mode == "iterative":
            return self.resolve_iterative(domain, qtype)
        return self.resolve_recursive(domain, qtype)

    def resolve_iterative(self, domain: str, qtype: str = "A") -> DNSResponse:
        """
        Iterative resolution: Local Resolver queries Root, gets referral to TLD,
        queries TLD, gets referral to Authoritative, and follows CNAME if needed.
        """
        qname = normalize_name(domain)
        qtype = qtype.upper()
        trace: List[TraceStep] = []
        answers: List[DNSRecord] = []
        visited_cnames = {qname}
        current_qname = qname

        for _ in range(MAX_CNAME_DEPTH + 1):
            current_ns = self.root_server
            assert current_ns is not None

            while True:
                t0 = time.perf_counter()
                status, records, referral = current_ns.lookup(current_qname, qtype)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0

                if status == "REFERRAL" and referral is not None:
                    next_ns_name, next_ns_ip = referral
                    trace.append(
                        TraceStep(
                            step=len(trace) + 1,
                            mode="iterative",
                            sender="LocalResolver",
                            target_ns=current_ns.nameserver,
                            target_ip=current_ns.ip,
                            query_name=current_qname,
                            query_type=qtype,
                            status="REFERRAL",
                            detail=f"Delegate to {next_ns_name} ({next_ns_ip})",
                            elapsed_ms=elapsed_ms,
                        )
                    )
                    next_server = self.servers_by_name.get(next_ns_name)
                    if next_server is None:
                        return DNSResponse(qname, qtype, "iterative", "NXDOMAIN", answers, trace)
                    current_ns = next_server
                    continue

                if status == "CNAME":
                    cname_rec = records[0]
                    answers.append(cname_rec)
                    target = normalize_name(cname_rec.value)
                    trace.append(
                        TraceStep(
                            step=len(trace) + 1,
                            mode="iterative",
                            sender="LocalResolver",
                            target_ns=current_ns.nameserver,
                            target_ip=current_ns.ip,
                            query_name=current_qname,
                            query_type=qtype,
                            status="CNAME",
                            detail=f"Alias -> {target} (re-querying)",
                            elapsed_ms=elapsed_ms,
                        )
                    )
                    if target in visited_cnames:
                        return DNSResponse(qname, qtype, "iterative", "CNAME_LOOP", answers, trace)
                    visited_cnames.add(target)
                    current_qname = target
                    break

                if status == "ANSWER":
                    answers.extend(records)
                    vals = ", ".join(r.value for r in records)
                    trace.append(
                        TraceStep(
                            step=len(trace) + 1,
                            mode="iterative",
                            sender="LocalResolver",
                            target_ns=current_ns.nameserver,
                            target_ip=current_ns.ip,
                            query_name=current_qname,
                            query_type=qtype,
                            status="ANSWER",
                            detail=vals,
                            elapsed_ms=elapsed_ms,
                        )
                    )
                    return DNSResponse(qname, qtype, "iterative", "NOERROR", answers, trace)

                # NODATA or NXDOMAIN
                trace.append(
                    TraceStep(
                        step=len(trace) + 1,
                        mode="iterative",
                        sender="LocalResolver",
                        target_ns=current_ns.nameserver,
                        target_ip=current_ns.ip,
                        query_name=current_qname,
                        query_type=qtype,
                        status=status,
                        detail="No matching record" if status == "NODATA" else "Domain not found",
                        elapsed_ms=elapsed_ms,
                    )
                )
                return DNSResponse(qname, qtype, "iterative", status, answers, trace)

        return DNSResponse(qname, qtype, "iterative", "CNAME_LOOP", answers, trace)

    def resolve_recursive(self, domain: str, qtype: str = "A") -> DNSResponse:
        """
        Recursive resolution: Each nameserver forwards the query down the hierarchy
        on behalf of its caller until the authoritative answer is returned.
        """
        qname = normalize_name(domain)
        qtype = qtype.upper()
        trace: List[TraceStep] = []
        answers: List[DNSRecord] = []
        visited_cnames = {qname}

        def _query_server(
            sender: str, server: NameServer, name: str, rtype: str
        ) -> str:
            t0 = time.perf_counter()
            status, records, referral = server.lookup(name, rtype)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            if status == "REFERRAL" and referral is not None:
                next_ns_name, next_ns_ip = referral
                trace.append(
                    TraceStep(
                        step=len(trace) + 1,
                        mode="recursive",
                        sender=sender,
                        target_ns=server.nameserver,
                        target_ip=server.ip,
                        query_name=name,
                        query_type=rtype,
                        status="FORWARD",
                        detail=f"Forwarding to {next_ns_name} ({next_ns_ip})",
                        elapsed_ms=elapsed_ms,
                    )
                )
                next_server = self.servers_by_name.get(next_ns_name)
                if next_server is None:
                    return "NXDOMAIN"
                return _query_server(server.nameserver, next_server, name, rtype)

            if status == "CNAME":
                cname_rec = records[0]
                answers.append(cname_rec)
                target = normalize_name(cname_rec.value)
                trace.append(
                    TraceStep(
                        step=len(trace) + 1,
                        mode="recursive",
                        sender=sender,
                        target_ns=server.nameserver,
                        target_ip=server.ip,
                        query_name=name,
                        query_type=rtype,
                        status="CNAME",
                        detail=f"Alias -> {target} (resolving recursively)",
                        elapsed_ms=elapsed_ms,
                    )
                )
                if target in visited_cnames or len(visited_cnames) > MAX_CNAME_DEPTH:
                    return "CNAME_LOOP"
                visited_cnames.add(target)
                assert self.root_server is not None
                return _query_server(server.nameserver, self.root_server, target, rtype)

            if status == "ANSWER":
                answers.extend(records)
                vals = ", ".join(r.value for r in records)
                trace.append(
                    TraceStep(
                        step=len(trace) + 1,
                        mode="recursive",
                        sender=sender,
                        target_ns=server.nameserver,
                        target_ip=server.ip,
                        query_name=name,
                        query_type=rtype,
                        status="ANSWER",
                        detail=vals,
                        elapsed_ms=elapsed_ms,
                    )
                )
                return "NOERROR"

            trace.append(
                TraceStep(
                    step=len(trace) + 1,
                    mode="recursive",
                    sender=sender,
                    target_ns=server.nameserver,
                    target_ip=server.ip,
                    query_name=name,
                    query_type=rtype,
                    status=status,
                    detail="No matching record" if status == "NODATA" else "Domain not found",
                    elapsed_ms=elapsed_ms,
                )
            )
            return status

        assert self.root_server is not None
        final_status = _query_server("ClientStub", self.root_server, qname, qtype)
        return DNSResponse(qname, qtype, "recursive", final_status, answers, trace)

    def resolve_host_ip(
        self, domain: str, mode: str = "iterative"
    ) -> Tuple[str, DNSResponse]:
        """Convenience helper: resolve domain to its first IPv4 A record."""
        resp = self.resolve(domain, qtype="A", mode=mode)
        if resp.status != "NOERROR":
            raise LookupError(f"DNS resolution failed for {domain}: {resp.status}")
        for rec in resp.answers:
            if rec.rtype == "A":
                return rec.value, resp
        raise LookupError(f"No A record found for {domain}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Hierarchical DNS Resolver (Iterative / Recursive)"
    )
    parser.add_argument("domain", help="Domain name to resolve (e.g. rpc.service.ptithcm.edu.vn)")
    parser.add_argument("--type", default="A", choices=["A", "NS", "CNAME", "MX", "SRV"], help="DNS record type")
    parser.add_argument("--mode", default="iterative", choices=["iterative", "recursive"], help="Resolution mode")
    args = parser.parse_args()

    resolver = DNSResolver()
    response = resolver.resolve(args.domain, qtype=args.type, mode=args.mode)
    print(response.format_report())
    return 0 if response.status == "NOERROR" else 1


if __name__ == "__main__":
    sys.exit(main())
