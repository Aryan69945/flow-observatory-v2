"""Capture once on Windows. Preserve original frames and a common Ethernet-framed comparator."""

import hashlib
import socket
import threading
import time
from pathlib import Path

from scapy.all import AsyncSniffer, Ether, IP, TCP, rdpcap, wrpcap
from live_capture import interface

OUT = Path("diagnostics/feature_parity")


def main():
    raw = OUT / "original.pcap"
    if raw.exists():
        raise FileExistsError(
            "Preserve existing capture; use a new output folder for another run"
        )
    ready = threading.Event()
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(2)
        port = srv.getsockname()[1]
        sniffer = AsyncSniffer(
            iface=interface(),
            filter=f"ip and tcp port {port} and net 127.0.0.0/8",
            store=True,
            started_callback=ready.set,
        )
        sniffer.start()
        try:
            assert ready.wait(5)
            for source, n, partial in [
                ("127.0.0.2", 2, False),
                ("127.0.0.1", 1, False),
                ("127.0.0.3", 1, False),
                ("127.0.0.2", 1, True),
            ]:
                client = socket.socket()
                client.settimeout(3)
                client.bind((source, 0))
                client.connect(srv.getsockname())
                peer, _ = srv.accept()
                peer.settimeout(3)
                try:
                    for _ in range(n):
                        req = b"GET /parity HTTP/1.1\r\nHost: localhost\r\n\r\n"
                        resp = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK"
                        client.sendall(req)
                        assert peer.recv(4096) == req
                        peer.sendall(resp)
                        assert client.recv(4096) == resp
                    if partial:
                        time.sleep(0.3)
                        packets = sniffer.stop()
                finally:
                    peer.close()
                    client.close()
                time.sleep(0.15)
        finally:
            if sniffer.running:
                sniffer.stop()
    wrpcap(str(raw), packets)
    frames = []
    for p in rdpcap(str(raw)):
        frame = (
            Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02", type=0x800)
            / p[IP].copy()
        )
        frame.time = p.time
        frames.append(frame)
    common = OUT / "shared.pcap"
    wrpcap(str(common), frames)
    for a, b in zip(rdpcap(str(raw)), rdpcap(str(common)), strict=True):
        assert bytes(a[IP]) == bytes(b[IP]) and a.time == b.time
    print(port, len(frames), hashlib.sha256(common.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
