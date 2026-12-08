"""Feature extraction for short, witnessed HTTP connections on the demo port."""

from collections import Counter, deque
from datetime import datetime, timezone
import hashlib
import time

import numpy as np
import pandas as pd
from scapy.layers.inet import IP, TCP, UDP
from uuid import uuid4
from live_rules import RuleBook

from prepare import FEATURES

HOST = "127.0.0.1"
PORT = 18765
MAX_AGE = 120


class FlowMeter:
    def __init__(self, detector, local_ip=None):
        if list(detector.feature_names_in_) != FEATURES:
            raise ValueError(
                "Saved classifier feature order differs from training schema"
            )
        self.detector = detector
        self.local_ip = local_ip
        self.datagrams = {}
        self.alerts = deque(maxlen=60)
        self.rules = RuleBook(self.alerts)
        self.active = {}
        self.closed = {}
        self.counts = Counter()
        self.events = deque(maxlen=60)
        self.activity = Counter()
        self.previous = None

    def finish(self, client, reason):
        f = self.active.pop(client)
        stamp = f["last"]
        if len(self.closed) >= 8192:
            self.closed.pop(next(iter(self.closed)))
        self.closed[client] = time.monotonic()
        peer, client_port, dst, service = (
            client if self.local_ip else (HOST, client, HOST, PORT)
        )
        row = dict(
            time=datetime.fromtimestamp(stamp / 1e6, timezone.utc).isoformat(),
            id=f["id"],
            started=f["start"] / 1e6,
            protocol="TCP",
            destination=dst,
            duration_us=stamp - f["start"],
            packets=list(f["packets"]),
            peer=peer,
            client=client_port,
            server=service,
            category=None,
            score=None,
            reason=reason,
        )
        if reason == "FIN":
            self.counts["completed"] += 1
        if reason == "FIN" and f["valid"] and f["synack"] and all(f["packets"]):
            values = [
                stamp - f["start"],
                *f["packets"],
                *f["bytes"],
                f["syn"],
                f["ack"],
                service,
                6,
            ]
            try:
                frame = pd.DataFrame([values], columns=FEATURES)
                if not np.isfinite(frame).all().all() or (frame < 0).any().any():
                    raise ValueError("Invalid measurement")
                probabilities = self.detector.predict_proba(frame)[0]
                index = int(np.argmax(probabilities))
                row.update(
                    category=str(self.detector.classes_[index]),
                    score=float(probabilities[index]),
                )
                self.counts["classified"] += 1
                self.counts["benign" if row["category"] == "BENIGN" else "attack"] += 1
            except Exception as exc:
                row["reason"] = f"Inference failed: {exc}"
        elif reason == "FIN":
            row["reason"] = "Incomplete handshake or packet measurements"
        if row["category"] is None:
            self.counts["unclassified"] += 1
            self.counts["incomplete"] += int(
                reason != "FIN" or not (f["synack"] and f["valid"])
            )
        if row["category"] and row["category"] != "BENIGN":
            self.alerts.appendleft(
                dict(
                    id=uuid4().hex,
                    method="ML classification",
                    severity="warning",
                    reviewed=False,
                    peer=peer,
                    destination=dst,
                    time=row["time"],
                    flows=[f["id"]],
                    reason="Random Forest predicted " + row["category"],
                )
            )
        self.events.appendleft(row)

    def expire(self, now=None, stop=False):
        now = time.monotonic() if now is None else now
        for key, f in list(self.datagrams.items()):
            if stop or now - f["seen"] >= 5 or now - f["opened"] >= MAX_AGE:
                del self.datagrams[key]
                self.counts["unclassified"] += 1
                self.events.appendleft(
                    dict(
                        id=f["id"],
                        started=f["start"] / 1e6,
                        peer=key[0],
                        client=key[1],
                        destination=key[2],
                        server=key[3],
                        protocol="UDP",
                        time=datetime.fromtimestamp(
                            f["last"] / 1e6, timezone.utc
                        ).isoformat(),
                        duration_us=f["last"] - f["start"],
                        packets=f["packets"],
                        category=None,
                        score=None,
                        reason="UDP observation ended; exporter flow boundaries unverified",
                    )
                )
        for port, f in list(self.active.items()):
            if stop or now - f["opened"] >= MAX_AGE:
                self.finish(port, "Capture stopped" if stop else "120 s timeout")
            elif now - f["seen"] >= 60:
                self.finish(port, "60 s idle timeout")
        self.closed = {p: t for p, t in self.closed.items() if now - t < MAX_AGE}
        self.activity = Counter(
            {t: n for t, n in self.activity.items() if t >= int(time.time()) - 60}
        )

    def accept(self, packet):
        if IP not in packet:
            return
        ip = packet[IP]
        if ip.proto == 17 and isinstance(ip.payload, UDP):
            udp = ip.payload
            if self.local_ip and self.local_ip not in (ip.src, ip.dst):
                return
            if not self.local_ip and (
                (ip.src, ip.dst) != (HOST, HOST) or PORT not in (udp.sport, udp.dport)
            ):
                return
            if (
                ip.frag
                or int(ip.flags) & 1
                or udp.len is None
                or udp.len < 8
                or len(bytes(udp)) < udp.len
            ):
                self.counts["malformed"] += 1
                return
            key = (ip.src, int(udp.sport), ip.dst, int(udp.dport))
            rev = key[2:] + key[:2]
            side = int(rev in self.datagrams)
            if side:
                key = rev
            fingerprint = (
                int(packet.time * 1_000_000),
                hashlib.blake2s(bytes(ip), digest_size=12).digest(),
            )
            if fingerprint == self.previous:
                self.counts["duplicates"] += 1
                return
            self.previous = fingerprint
            self.counts["packets"] += 1
            self.activity[int(time.time())] += 1
            stamp = int(packet.time * 1_000_000)
            now = time.monotonic()
            if key not in self.datagrams:
                if len(self.datagrams) >= 4096:
                    self.counts["capacity_drops"] += 1
                    return
                self.datagrams[key] = dict(
                    id=uuid4().hex, start=stamp, opened=now, packets=[0, 0]
                )
            f = self.datagrams[key]
            f.update(last=stamp, seen=now)
            f["packets"][side] += 1
            return
        if ip.proto != 6 or not isinstance(ip.payload, TCP):
            return
        tcp = ip.payload
        if self.local_ip:
            if self.local_ip not in (ip.src, ip.dst):
                return
            key = (ip.src, int(tcp.sport), ip.dst, int(tcp.dport))
            reverse = key[2:] + key[:2]
            forward = reverse not in self.active and reverse not in self.closed
            if int(tcp.flags) & 18 == 2:
                forward = True
            client = key if forward else reverse
        else:
            if ip.src != HOST or ip.dst != HOST or PORT not in (tcp.sport, tcp.dport):
                return
            forward = tcp.dport == PORT
            client = int(tcp.sport if forward else tcp.dport)
        self.counts["packets"] += 1
        self.activity[int(time.time())] += 1
        try:
            stamp = int(packet.time * 1_000_000)
            flags = int(tcp.flags)
            size = int(ip.len) - 4 * (int(ip.ihl) + int(tcp.dataofs))
            if size < 0 or ip.frag or int(ip.flags) & 1 or len(bytes(ip)) < ip.len:
                raise ValueError
            fingerprint = (stamp, hashlib.blake2s(bytes(ip), digest_size=12).digest())
        except (TypeError, ValueError, OverflowError):
            self.counts["malformed"] += 1
            if client in self.active:
                self.active[client]["valid"] = False
            return
        if fingerprint == self.previous:
            self.counts["duplicates"] += 1
            return
        self.previous = fingerprint
        syn = bool(flags & 2 and not flags & 16 and forward)
        if client in self.closed and not syn:
            self.counts["tail_packets"] += 1
            return
        if syn:
            self.closed.pop(client, None)
        if client not in self.active:
            if len(self.active) >= 4096:
                self.counts["capacity_drops"] += 1
                return
            self.active[client] = dict(
                id=uuid4().hex,
                opened=time.monotonic(),
                start=stamp,
                last=stamp,
                valid=syn,
                packets=[0, 0],
                bytes=[0, 0],
                syn=int(bool(flags & 2)),
                ack=int(bool(flags & 16)),
                synack=False,
            )
        f = self.active[client]
        f["seen"] = time.monotonic()
        if syn and not any(f["packets"]):
            for kind in ("new connections", "distinct ports"):
                self.rules.observe(kind, ip.src, ip.dst, tcp.dport, stamp, f["id"])
        if flags & 4 and not forward and f["valid"]:
            self.rules.observe(
                "reset connections", ip.dst, ip.src, tcp.sport, stamp, f["id"]
            )
        if (
            forward
            and tcp.dport == PORT
            and not f.get("test_marker")
            and bytes(tcp.payload).startswith(b"GET /demo/security-test HTTP/1.1\r\n")
        ):
            f["test_marker"] = True
            self.counts["test_markers"] += 1
            self.alerts.appendleft(
                dict(
                    id=uuid4().hex,
                    method="Test marker",
                    severity="informational",
                    reviewed=False,
                    flows=[f["id"]],
                    destination=ip.dst,
                    peer=ip.src,
                    time=datetime.fromtimestamp(stamp / 1e6, timezone.utc).isoformat(),
                    reason="Simulation marker observed in HTTP request",
                )
            )
        f["valid"] &= f["last"] <= stamp and stamp - f["start"] < MAX_AGE * 1_000_000
        f["synack"] |= not forward and flags & 18 == 18
        side = 0 if forward else 1
        f["packets"][side] += 1
        f["bytes"][side] += size
        f["last"] = stamp
        if flags & 4:
            self.finish(client, "Reset connection")
        elif flags & 1:
            self.finish(client, "FIN")
