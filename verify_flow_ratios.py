"""Verify the diagnostic ratios on an actual isolated loopback transfer."""

import threading
import socket
from unittest.mock import patch
import numpy as np
from scapy.all import AsyncSniffer
from live_capture import interface, detector
from live_flows import FlowMeter, HOST
from diagnose_flow_errors import engineered


def main():
    model = detector()
    meter = FlowMeter(model)
    ready = threading.Event()
    complete = threading.Event()
    with socket.socket() as server:
        server.bind((HOST, 0))
        port = server.getsockname()[1]
        server.listen(1)

        def accept(p):
            meter.accept(p)
            if meter.counts["classified"]:
                complete.set()

        sniffer = AsyncSniffer(
            iface=interface(),
            filter=f"ip and tcp port {port}",
            promisc=False,
            store=False,
            prn=accept,
            started_callback=ready.set,
        )
        with (
            patch("live_flows.PORT", port),
            patch.object(model, "predict_proba", wraps=model.predict_proba) as call,
        ):
            sniffer.start()
            try:
                assert ready.wait(5)
                with socket.create_connection((HOST, port), timeout=3) as client:
                    with server.accept()[0] as peer:
                        client.sendall(b"abc")
                        assert peer.recv(3) == b"abc"
                        peer.sendall(b"ok")
                        assert client.recv(2) == b"ok"
                assert complete.wait(5)
            finally:
                sniffer.stop()
            x = call.call_args.args[0]
            dur, fp, rp, fb, rb, syn, ack, _, _ = x.iloc[0]
            assert (fb, rb, syn, ack) == (3, 2, 1, 0)
            derived = engineered(x).iloc[0]
            np.testing.assert_allclose(
                derived,
                [
                    fp / (fp + rp),
                    0.6,
                    1e6 * (fp + rp) / dur,
                    5e6 / dur,
                    5 / (fp + rp),
                    1 / (fp + rp),
                    0,
                ],
            )
            print(x.to_string(index=False))
            print(derived.to_string())


if __name__ == "__main__":
    main()
