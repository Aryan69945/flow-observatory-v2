import asyncio
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from scapy.layers.inet import IP,TCP
from scapy.packet import Raw

from backend import app
import live_capture as live
from live_flows import FlowMeter,HOST,PORT,MAX_AGE


def packet(n,forward,flags,payload=b""):
    a,b=(43001,PORT) if forward else (PORT,43001)
    p=IP(src=HOST,dst=HOST,id=n)/TCP(sport=a,dport=b,flags=flags,seq=n)
    if payload:
        p/=Raw(payload)
    p=IP(bytes(p))
    p.time=Decimal(1000)+Decimal(n)/1_000_000
    return p


def test_direction_schema_and_saved_inference():
    model=live.detector()
    meter=FlowMeter(model)
    with patch.object(model,"predict_proba",wraps=model.predict_proba) as predict:
        for p in [packet(1,True,"S"),packet(1,True,"S"),packet(2,False,"SA"),packet(3,True,"PA",b"GET"),packet(4,False,"FA",b"OK")]:
            meter.accept(p)
        assert predict.call_args.args[0].iloc[0].tolist()==[3,2,2,3,2,1,0,PORT,6]
        assert meter.counts["duplicates"]==1
        assert meter.counts["classified"]==1
        assert meter.events[0]["category"] in model.classes_
        assert 0<=meter.events[0]["score"]<=1
    meter.accept(packet(5,True,"A"))
    assert meter.counts["tail_packets"]==1


def test_partial_timeout_malformed_and_wrong_target():
    m=FlowMeter(live.detector())
    p=packet(1,True,"S")
    p[IP].dst="127.0.0.2"
    m.accept(p)
    assert not m.counts
    m.accept(packet(2,False,"A"))
    q=packet(3,True,"A")
    q.len=9000
    m.accept(q)
    m.expire(m.active[43001]["opened"]+MAX_AGE)
    assert m.counts["malformed"]==m.counts["unclassified"]==1
    assert m.counts["classified"]==0


def test_missing_driver_and_status_socket(monkeypatch, tmp_path):
    import upload_api
    monkeypatch.setattr(upload_api, "ROOT", tmp_path / "uploads")
    def missing():
        raise OSError("Npcap unavailable")
    monkeypatch.setattr(live,"interface",missing)
    with TestClient(app) as api:
        assert api.post("/api/live/start").status_code==403
        assert api.post("/api/live/start",headers={"x-flow-demo":"1"}).status_code==503
        with api.websocket_connect("/api/live/ws") as ws:
            assert not ws.receive_json()["available"]
        assert api.post("/api/live/stop",headers={"x-flow-demo":"1"}).is_success


def test_real_bounded_http_and_repeat_stop():
    async def run():
        demo=live.Demo()
        await demo.start_traffic("ordinary")
        first=demo.traffic
        await demo.start_traffic("mixed")
        assert first is demo.traffic
        await asyncio.wait_for(first,5)
        assert demo.requests==1 and demo.server is None
        await demo.start_traffic("connections")
        await demo.stop()
        await demo.stop()
        assert demo.server is None
    asyncio.run(run())


def test_single_capture_and_release(monkeypatch):
    from types import SimpleNamespace
    demo=live.Demo()
    closed=[]
    mock=SimpleNamespace(close=lambda:closed.append(True),pcap_fd=SimpleNamespace(setnonblock=lambda _:None))
    monkeypatch.setattr(live,"interface",lambda:"fixture")
    monkeypatch.setattr(live.conf,"L2listen",lambda **kw:mock)
    async def receive(socket):
        try:
            await asyncio.Event().wait()
        finally:
            socket.close()
    monkeypatch.setattr(demo,"capture",receive)
    async def run():
        await demo.start()
        first=demo.task
        await demo.start()
        assert first is demo.task
        await demo.stop()
        await demo.stop()
        assert closed==[True]
    asyncio.run(run())


