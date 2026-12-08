"""Single-process, loopback-only capture and bounded HTTP demonstration."""

import asyncio
import contextlib
import time
import socket
import hashlib
import json
from fastapi import Query
from traffic_lab import Lab, Scenario
from ctypes import byref, string_at
from functools import lru_cache
from pathlib import Path
from typing import Literal

import httpx
import joblib
from fastapi import APIRouter, Header, HTTPException, WebSocket, WebSocketDisconnect
from scapy.all import conf

from live_flows import FlowMeter, HOST, PORT

DEVICE = r"\Device\NPF_Loopback"
FILTER = f"ip and src host {HOST} and dst host {HOST} and (tcp or udp) and port {PORT}"
router = APIRouter(prefix="/api/live")


def interface():
    if not conf.use_pcap or not conf.use_npcap:
        raise OSError(
            "Npcap unavailable. Install the signed Windows Npcap driver, then restart Flow Observatory."
        )
    for iface in conf.ifaces.values():
        if iface.network_name.lower() == DEVICE.lower():
            return iface
    raise OSError(
        "Npcap loopback device unavailable. Check the Npcap service and restart the app."
    )


@lru_cache(maxsize=1)
def detector():
    path = Path("data/models/detector.pkl")
    contract = json.loads(Path("model_contract.json").read_text(encoding="utf-8-sig"))
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != contract["files"][path.name]:
            raise ValueError("Detector integrity check failed")
        f.seek(0)
        model = joblib.load(f)
    classes = {
        "BENIGN",
        "DoS GoldenEye",
        "DoS Hulk",
        "DoS Slowhttptest",
        "DoS slowloris",
        "FTP-Patator",
        "Heartbleed",
        "SSH-Patator",
    }
    if (
        set(model.classes_) != classes
        or list(model.feature_names_in_) != contract["detector_inputs"]
        or model.n_features_in_ != 9
    ):
        raise ValueError("Detector does not match its deployment contract")
    return model


def adapters():
    import ipaddress

    if not conf.use_pcap or not conf.use_npcap:
        return []
    return [
        a
        for a in conf.ifaces.values()
        if a.ip
        and isinstance(a.ip, str)
        and a.ip.count(".") == 3
        and not ipaddress.ip_address(a.ip).is_loopback
        and a.ip != "0.0.0.0"
    ]


@router.get("/adapters")
def list_adapters():
    return [dict(id=a.network_name, name=a.description, ip=a.ip) for a in adapters()]


class Demo:
    def __init__(self):
        self.lab = Lab()
        self.lock = asyncio.Lock()
        self.task = self.traffic = self.server = None
        self.meter = None
        self.adapter = None
        self.error = self.traffic_error = None
        self.requests = 0

    def snapshot(self):
        m = self.meter
        try:
            if self.adapter is None:
                interface()
            available = True
            detail = None
        except OSError as exc:
            available = False
            detail = str(exc)
        now = int(time.time())
        return dict(
            thresholds=dict(count=m.rules.threshold, window=m.rules.window)
            if m
            else None,
            lab_runs=list(self.lab.runs),
            receiver=self.lab.receiver_ip,
            local_ip=self.adapter.ip if self.adapter else HOST,
            alerts=list(m.alerts) if m else [],
            interface=self.adapter.network_name if self.adapter else DEVICE,
            available=available,
            error=self.error or detail,
            running=bool(self.task and not self.task.done()),
            traffic=bool(self.traffic and not self.traffic.done()),
            requests=self.requests,
            traffic_error=self.traffic_error,
            port=PORT,
            counts=dict(m.counts) if m else {},
            events=list(m.events) if m else [],
            activity=[
                dict(time=t, packets=m.activity[t]) for t in range(now - 29, now + 1)
            ]
            if m
            else [],
        )

    async def capture(self, sock):
        from scapy.libs.winpcapy import pcap_next_ex

        fd = sock.pcap_fd
        try:
            while True:
                for _ in range(128):
                    n = pcap_next_ex(fd.pcap, byref(fd.header), byref(fd.pkt_data))
                    if n == 0:
                        break
                    if n < 0:
                        raise OSError("Npcap capture interrupted")
                    h = fd.header.contents
                    try:
                        packet = sock.LL(string_at(fd.pkt_data, h.caplen))
                        from decimal import Decimal

                        packet.time = (
                            Decimal(h.ts.tv_sec) + Decimal(h.ts.tv_usec) / 1_000_000
                        )
                        self.meter.accept(packet)
                    except (ValueError, IndexError, TypeError):
                        self.meter.counts["malformed"] += 1
                self.meter.expire()
                await asyncio.sleep(0.025)
        except Exception as exc:
            self.error = str(exc)
        finally:
            sock.close()
            self.meter.expire(stop=True)

    async def start(self, adapter_id=None):
        async with self.lock:
            if self.task and not self.task.done():
                return
            sock = None
            try:
                adapter = (
                    interface()
                    if not adapter_id
                    else next(
                        (a for a in adapters() if a.network_name == adapter_id), None
                    )
                )
                if adapter is None:
                    raise OSError("Selected capture adapter is unavailable")
                meter = FlowMeter(detector(), adapter.ip if adapter_id else None)
                sock = conf.L2listen(
                    iface=adapter,
                    filter=(
                        f"ip and (tcp or udp) and host {adapter.ip}"
                        if adapter_id
                        else FILTER
                    ),
                    promisc=False,
                )
                sock.pcap_fd.setnonblock(True)
                self.adapter = adapter if adapter_id else None
                self.meter = meter
                self.task = asyncio.create_task(self.capture(sock))
                self.error = None
                await asyncio.sleep(0)
            except Exception as exc:
                if sock:
                    sock.close()
                self.error = str(exc)
                raise HTTPException(503, self.error) from exc

    async def serve(self, reader, writer):
        try:
            for _ in range(4):
                headers = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)
                if not headers.startswith(b"GET /demo HTTP/1.1\r\n"):
                    break
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
                await writer.drain()
        except (
            OSError,
            asyncio.TimeoutError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ):
            pass
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    async def generate(self, mode):
        try:
            async with asyncio.timeout(20):
                async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
                    for i in range(
                        {"ordinary": 1, "repeated": 8, "connections": 6, "mixed": 10}[
                            mode
                        ]
                    ):
                        fresh = mode == "connections" or (
                            mode == "mixed" and i % 2 == 0
                        )
                        url = f"http://{HOST}:{PORT}/demo"
                        if fresh:
                            async with httpx.AsyncClient(
                                trust_env=False, timeout=2
                            ) as single:
                                response = await single.get(url)
                        else:
                            response = await client.get(url)
                        response.raise_for_status()
                        self.requests += 1
                        await asyncio.sleep(0.5)
        except Exception as exc:
            self.traffic_error = str(exc)
        finally:
            if self.server:
                self.server.close()
                await self.server.wait_closed()
                self.server = None

    async def start_traffic(self, mode):
        async with self.lock:
            if self.traffic and not self.traffic.done():
                return
            try:
                self.server = await asyncio.start_server(
                    self.serve, HOST, PORT, limit=8192
                )
            except OSError as exc:
                raise HTTPException(409, f"Cannot bind demo service: {exc}") from exc
            self.requests = 0
            self.traffic_error = None
            self.traffic = asyncio.create_task(self.generate(mode))
            await asyncio.sleep(0)

    async def stop(self, traffic_only=False):
        async with self.lock:
            self.lab.close()
            for task in [self.traffic] if traffic_only else [self.traffic, self.task]:
                if task and not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task


demo = Demo()


def control(token):
    if token != "1":
        raise HTTPException(403, "Use the local dashboard to control capture")


@router.get("/status")
async def status():
    return demo.snapshot()


@router.post("/{action}")
async def command(
    action: Literal["start", "stop", "generate", "stop-traffic"],
    mode: Literal["ordinary", "repeated", "connections", "mixed"] = "ordinary",
    adapter_id: str | None = None,
    x_flow_demo: str = Header(default=""),
):
    control(x_flow_demo)
    if action == "start":
        await demo.start(adapter_id)
    elif action == "generate":
        await demo.start_traffic(mode)
    else:
        await demo.stop(action == "stop-traffic")
    return demo.snapshot()


@router.websocket("/ws")
async def updates(socket: WebSocket):
    origin = socket.headers.get("origin")
    if origin and origin not in {"http://127.0.0.1:5173", "http://localhost:5173"}:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            await socket.send_json(demo.snapshot())
            await asyncio.sleep(0.5)
    except (WebSocketDisconnect, OSError):
        pass


@router.post("/lab/run")
async def run_lab(spec: Scenario, x_flow_demo: str = Header(default="")):
    control(x_flow_demo)
    async with demo.lock:
        if not demo.task or demo.task.done() or demo.adapter:
            raise HTTPException(409, "Start local loopback capture first")
        if demo.lab.receiver or demo.traffic and not demo.traffic.done():
            raise HTTPException(409, "Stop the current generator or receiver first")
        guard = None
        try:
            if spec.pattern == "failed-connections":
                guard = socket.socket()
                guard.bind((HOST, PORT))
            else:
                await demo.lab.listen(HOST)
        except OSError as exc:
            if guard:
                guard.close()
            raise HTTPException(409, "Cannot reserve local lab port") from exc
        demo.traffic = asyncio.create_task(demo.lab.generate(demo, spec, guard))
        await asyncio.sleep(0)
        return demo.snapshot()


@router.post("/lab/receiver")
async def receiver(x_flow_demo: str = Header(default="")):
    control(x_flow_demo)
    async with demo.lock:
        if (
            not demo.task
            or demo.task.done()
            or demo.traffic
            and not demo.traffic.done()
        ):
            raise HTTPException(409, "Start capture and stop active generators first")
        try:
            await demo.lab.listen(demo.adapter.ip if demo.adapter else HOST)
        except OSError as exc:
            raise HTTPException(
                409, "Receiver could not bind the selected address and port"
            ) from exc
        return demo.snapshot()


@router.post("/lab/rules")
async def rules(
    threshold: int = Query(5, ge=2, le=32),
    window: int = Query(5, ge=1, le=60),
    x_flow_demo: str = Header(default=""),
):
    control(x_flow_demo)
    if not demo.meter:
        raise HTTPException(409, "Start capture first")
    book = demo.meter.rules
    book.threshold, book.window = threshold, window
    book.sources.clear()
    return demo.snapshot()


@router.post("/lab/review/{aid}")
async def review(aid: str, x_flow_demo: str = Header(default="")):
    control(x_flow_demo)
    for a in demo.meter.alerts if demo.meter else []:
        if a["id"] == aid:
            a["reviewed"] = True
            return demo.snapshot()
    raise HTTPException(404, "Alert expired")
