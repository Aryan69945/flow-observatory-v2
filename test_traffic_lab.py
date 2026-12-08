from scapy.layers.inet import IP, TCP, UDP
import live_capture as live
from live_flows import FlowMeter
from live_rules import RuleBook
from collections import deque


def test_rules_deduplicate_and_expire():
    alerts = deque()
    rules = RuleBook(alerts, threshold=3, window=2)
    for t in [10, 10.2, 10.4, 10.6, 14, 14.1, 14.2]:
        rules.observe("new connections", "a", "b", 80, int(t * 1e6), str(t))
    assert len(alerts) == 2 and len(alerts[-1]["flows"]) == 3


def test_udp_observation_and_outbound_tcp():
    src, dst = "192.168.1.2", "192.168.1.3"
    m = FlowMeter(live.detector(), src)
    for layer, forward in [
        (UDP, True),
        (UDP, False),
        (TCP, True),
        (TCP, False),
        (TCP, True),
    ]:
        a, b = (src, dst) if forward else (dst, src)
        args = dict(sport=32001 if forward else 8080, dport=8080 if forward else 32001)
        if layer is TCP:
            args["flags"] = (
                "S" if forward and not m.active else "FA" if forward else "SA"
            )
        m.accept(IP(bytes(IP(src=a, dst=b) / layer(**args))))
    m.expire(stop=True)
    udp, tcp = m.events
    assert (
        udp["protocol"] == "UDP"
        and udp["category"] is None
        and udp["packets"] == [1, 1]
    )
    assert tcp["peer"] == src and tcp["destination"] == dst and tcp["server"] == 8080
    assert tcp["category"] in m.detector.classes_
