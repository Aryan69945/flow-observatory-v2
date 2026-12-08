"""Local-only traffic fixtures and independent run-level evaluation."""

import asyncio
import contextlib
import ipaddress
import socket
import time
from collections import deque
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from live_flows import HOST, PORT


class Scenario(BaseModel):
    pattern: Literal[
        "ordinary",
        "repeated",
        "small-transfer",
        "short-connections",
        "modest-stream",
        "connection-burst",
        "failed-connections",
    ]
    volume: int = Field(8, ge=1, le=24)
    duration: int = Field(10, ge=2, le=60)


class Lab:
    def __init__(self):
        self.runs = deque(maxlen=32)
        self.receiver = None
        self.receiver_ip = None
        self.timer = None
        self.clients = set()

    async def serve(self, reader, writer):
        if len(self.clients) >= 8:
            writer.close()
            return
        self.clients.add(writer)
        try:
            async with asyncio.timeout(6):
                for _ in range(24):
                    header = await reader.readuntil(b"\r\n\r\n")
                    path = header.split(b"\r\n", 1)[0]
                    if path not in (
                        b"GET /demo HTTP/1.1",
                        b"GET /demo/data HTTP/1.1",
                        b"GET /demo/security-test HTTP/1.1",
                    ):
                        break
                    body = b"x" * 1024 if b"/data " in path else b"OK"
                    writer.write(
                        b"HTTP/1.1 200 OK\r\nContent-Length: "
                        + str(len(body)).encode()
                        + b"\r\n\r\n"
                        + body
                    )
                    await writer.drain()
        except (OSError, EOFError, ValueError, TimeoutError, asyncio.LimitOverrunError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()

    async def listen(self, ip):
        addr = ipaddress.IPv4Address(ip)
        if not any(
            addr in ipaddress.ip_network(net)
            for net in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ):
            raise HTTPException(422, "Choose a loopback or private LAN interface")
        if self.receiver:
            raise HTTPException(409, "Lab receiver already active")
        self.receiver = await asyncio.start_server(
            self.serve, ip, PORT, limit=4096, backlog=8
        )
        self.receiver_ip = ip
        self.timer = asyncio.get_running_loop().call_later(90, self.close)

    def close(self):
        if self.timer:
            self.timer.cancel()
        if self.receiver:
            self.receiver.close()
        self.receiver = self.receiver_ip = None
        for w in list(self.clients):
            w.close()

    async def generate(self, demo, spec, guard):
        pattern = spec.pattern
        run = dict(
            id=uuid4().hex,
            pattern=pattern,
            test=pattern in ("connection-burst", "failed-connections"),
            start=time.time(),
            threshold=demo.meter.rules.threshold,
            window=demo.meter.rules.window,
            state="running",
            attempts=0,
            success=0,
            refused=0,
        )
        self.runs.appendleft(run)
        ports = set()
        loop = asyncio.get_running_loop()
        writer = None
        interval = {
            "ordinary": 2,
            "repeated": 1,
            "small-transfer": 1.5,
            "modest-stream": 0.6,
            "short-connections": 1.25,
            "connection-burst": 0.25,
            "failed-connections": 0.25,
        }[pattern]
        try:
            async with asyncio.timeout(spec.duration):
                for i in range(spec.volume):
                    run["attempts"] += 1
                    if writer is None:
                        sock = socket.socket()
                        sock.setblocking(False)
                        try:
                            sock.bind((HOST, 0))
                            ports.add(sock.getsockname()[1])
                            try:
                                await loop.sock_connect(sock, (HOST, PORT))
                            except ConnectionRefusedError:
                                if guard is None:
                                    raise
                                run["refused"] += 1
                            else:
                                reader, writer = await asyncio.open_connection(
                                    sock=sock
                                )
                                sock = None
                        finally:
                            if sock:
                                sock.close()
                    if writer:
                        path = "/demo/data" if pattern == "small-transfer" else "/demo"
                        writer.write(
                            f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode()
                        )
                        await writer.drain()
                        await reader.readuntil(b"\r\n\r\n")
                        await reader.readexactly(
                            1024 if pattern == "small-transfer" else 2
                        )
                        run["success"] += 1
                        if (
                            pattern not in ("repeated", "modest-stream")
                            or (i + 1) % (3 if pattern == "repeated" else 5) == 0
                        ):
                            writer.close()
                            await writer.wait_closed()
                            writer = None
                    if i + 1 < spec.volume:
                        await asyncio.sleep(interval)
            run["state"] = "finished"
        except TimeoutError:
            run["state"] = "duration reached"
        except asyncio.CancelledError:
            run["state"] = "stopped"
            raise
        except Exception as exc:
            run.update(state="failed", error=str(exc))
        finally:
            if writer:
                writer.close()
            self.close()
            if guard:
                guard.close()
            # Capture drains asynchronously. Match observed endpoints and timestamps only after inference.
            await asyncio.sleep(0.5)
            rows = [
                e
                for e in demo.meter.events
                if e["client"] in ports
                and e["peer"] == HOST
                and e["server"] == PORT
                and e["started"] >= run["start"] - 0.01
            ]
            ids = {r["id"] for r in rows}
            alerts = [
                a
                for a in demo.meter.alerts
                if a["method"] == "Behavioural rule" and ids.intersection(a["flows"])
            ]
            scored = [r for r in rows if r["category"]]
            from datetime import datetime

            def latency(times):
                return (
                    round(
                        max(
                            0,
                            min(datetime.fromisoformat(t).timestamp() for t in times)
                            - run["start"],
                        ),
                        3,
                    )
                    if times
                    else None
                )

            ml = [r for r in scored if r["category"] != "BENIGN"]
            run.update(
                observed=len(rows),
                packets=sum(sum(r["packets"]) for r in rows),
                classified=len(scored),
                predictions=[r["category"] for r in scored],
                rules=[a["reason"] for a in alerts],
                ml=bool(ml) if scored else None,
                behaviour=bool(alerts) if rows else None,
                ml_latency=latency([r["time"] for r in ml]),
                rule_latency=latency([a["time"] for a in alerts]),
            )
            for key in ("ml", "behaviour"):
                # Abstain from negative judgements if a generated connection was not observed/scored.
                if run[key] is False and (
                    len(scored) if key == "ml" else len(rows)
                ) < len(ports):
                    run[key] = None
