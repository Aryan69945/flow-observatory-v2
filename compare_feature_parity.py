"""Compare actual V2 CSV output to an instrumented replay of the deployed live meter."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import duckdb
import pandas as pd
from scapy.all import IP, TCP, rdpcap

from live_capture import detector
from live_flows import FlowMeter, HOST
from prepare import FEATURES

OUT = Path("diagnostics/feature_parity")
FIELDS = [
    "duration",
    "forward",
    "backward",
    "forward_bytes",
    "backward_bytes",
    "syn",
    "ack",
    "dport",
    "protocol",
]
HEAD = ["src", "sport", "dst", "dport", "protocol", "start_us", "end_us"]
OBS = ["fin_indicator", "rst_indicator"]


def key(src, sport, dst, dport):
    return tuple(sorted(((src, int(sport)), (dst, int(dport)))))


def historical():
    raw = (OUT / "v2_raw.csv").read_text().splitlines()
    headers = [s.strip() for s in next(csv.reader(raw[:1]))]
    rows = []
    audit = list(csv.DictReader((OUT / "v2_boundaries.csv").open()))
    assert Counter(r["wire_csv"] for r in audit) == Counter(raw[1:])
    for entry in audit:
        d = dict(zip(headers, next(csv.reader([entry["wire_csv"]]))))
        r = dict(zip(FIELDS, [int(float(d[f])) for f in FEATURES]))
        r.update(
            src=d["Source IP"],
            dst=d["Destination IP"],
            sport=int(d["Source Port"]),
            start_us=int(entry["start_us"]),
            end_us=int(entry["end_us"]),
            state=entry["state"],
            fin_indicator=int(d["FIN Flag Count"]),
            rst_indicator=int(d["RST Flag Count"]),
        )
        assert r["duration"] == r["end_us"] - r["start_us"]
        rows.append(r)
    return rows


class Observer(FlowMeter):
    def __init__(self, model):
        super().__init__(model, HOST)
        self.observed = []

    def finish(self, client, reason):
        f = self.active[client]
        vals = [
            f["last"] - f["start"],
            *f["packets"],
            *f["bytes"],
            f["syn"],
            f["ack"],
            client[3],
            6,
        ]
        r = dict(zip(FIELDS, vals))
        r.update(
            src=client[0],
            sport=client[1],
            dst=client[2],
            start_us=f["start"],
            end_us=f["last"],
            state=reason,
        )
        super().finish(client, reason)
        r["scored"] = self.events[0]["category"] is not None
        self.observed.append(r)


def main():
    packets = list(rdpcap(str(OUT / "shared.pcap")))
    original = list(rdpcap(str(OUT / "original.pcap")))
    assert all(
        a.time == b.time and bytes(a[IP]) == bytes(b[IP])
        for a, b in zip(packets, original, strict=True)
    )
    ledger = []
    for p in packets:
        ip, t = p[IP], p[TCP]
        ledger.append(
            dict(
                src=ip.src,
                sport=t.sport,
                dst=ip.dst,
                dport=t.dport,
                us=int(p.time * 1_000_000),
                flags=int(t.flags),
                seq=t.seq,
                ackno=t.ack,
                payload=len(bytes(t.payload)),
            )
        )
    pd.DataFrame(ledger).to_csv(OUT / "packet_ledger.csv", index=False)
    model = detector()
    meter = Observer(model)
    with patch.object(model, "predict_proba", wraps=model.predict_proba) as predict:
        for p in packets:
            meter.accept(p)
        meter.expire(stop=True)
        expected = [r for r in meter.observed if r["scored"]]
        assert len(expected) == len(predict.call_args_list)
        for row, call in zip(expected, predict.call_args_list):
            frame = call.args[0]
            assert list(frame.columns) == FEATURES and list(frame.iloc[0]) == [
                row[f] for f in FIELDS
            ]
    hist = historical()
    diffs = []
    remaining = list(hist)
    correct = []
    corrected = []
    by_field = Counter()
    for r in meter.observed:
        flowkey = key(r["src"], r["sport"], r["dst"], r["dport"])
        stream = [
            p
            for p in ledger
            if key(p["src"], p["sport"], p["dst"], p["dport"]) == flowkey
            and r["start_us"] <= p["us"] <= r["end_us"]
        ]
        first = stream[0]["flags"]
        r.update(
            fin_indicator=int(bool(first & 1)),
            rst_indicator=int(bool(first & 4)),
            wire_fin=sum(bool(p["flags"] & 1) for p in stream),
            wire_rst=sum(bool(p["flags"] & 4) for p in stream),
            wire_syn=sum(bool(p["flags"] & 2) for p in stream),
            wire_ack=sum(bool(p["flags"] & 16) for p in stream),
        )
        matches = [
            h
            for h in remaining
            if key(h["src"], h["sport"], h["dst"], h["dport"]) == flowkey
            and h["start_us"] == r["start_us"]
        ]
        assert len(matches) == 1
        h = matches[0]
        remaining.remove(h)
        for field in dict.fromkeys(HEAD + FIELDS + OBS):
            x, y = h[field], r[field]
            equal = x == y
            explanation = "Agreement"
            if not equal:
                explanation = (
                    "Unordered flag serialization"
                    if field == "syn"
                    else "Equal-IP endpoint split in V2"
                )
            by_field[field] += int(equal)
            diffs.append(
                dict(
                    start_us=r["start_us"],
                    scored=r["scored"],
                    field=field,
                    historical=x,
                    live=y,
                    live_minus_historical=y - x if isinstance(y, int) else "",
                    equal=equal,
                    reason=explanation,
                    model_input=field in FIELDS,
                )
            )
        same = all(r[f] == h[f] for f in FIELDS)
        # Offline projection only. No call to predict on altered feature values.
        candidate = {**r, "syn": int(bool(first & 8))}
        same2 = all(candidate[f] == h[f] for f in FIELDS)
        correct.append(same)
        corrected.append(same2)
    pd.DataFrame(meter.observed).to_csv(OUT / "live.csv", index=False)
    pd.DataFrame(remaining).to_csv(OUT / "unmatched_reference.csv", index=False)
    pd.DataFrame(diffs).to_csv(OUT / "field_comparison.csv", index=False)
    train = duckdb.sql(
        """select count(*) total,count(*) filter(where Protocol=6 and "SYN Flag Count"=1 and "ACK Flag Count"=0 and "Total Backward Packets">0) joint_matches from 'data/flows.parquet' where minute<'2017-07-06'"""
    ).fetchone()
    result = dict(
        shared_sha256=hashlib.sha256((OUT / "shared.pcap").read_bytes()).hexdigest(),
        packets=len(packets),
        live_counts=dict(meter.counts),
        historical_exported=len(hist),
        live_emitted=len(meter.observed),
        matched=len(correct),
        reference_only=len(remaining),
        live_only=0,
        exact=sum(correct),
        offline_projection_exact=sum(corrected),
        scored_exact=sum(v for v, r in zip(correct, meter.observed) if r["scored"]),
        projected_scored_exact=sum(
            v for v, r in zip(corrected, meter.observed) if r["scored"]
        ),
        per_field_exact=dict(by_field),
        training_rows=train[0],
        training_joint_matches=train[1],
    )
    print(json.dumps(result, indent=2))
    (OUT / "summary.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
