"""Isolated counterfactual packet/clock fixtures derived from one captured connection."""

from decimal import Decimal
import os
import subprocess
from unittest.mock import patch
import pandas as pd
from scapy.all import IP, TCP, wrpcap, rdpcap

from compare_feature_parity import OUT, Observer
from live_capture import detector


def main():
    from pathlib import Path

    b = Path(".tools/parity-build").resolve()
    n = Path(".tools/parity-cic/jnetpcap/win/jnetpcap-1.4.r1425").resolve()
    j = next(b.glob("zulu*/bin/java.exe"))
    env = dict(os.environ)
    env["PATH"] = (
        str(Path(os.environ["SystemRoot"]) / "System32/Npcap")
        + ";"
        + str(n)
        + ";"
        + env["PATH"]
    )
    all_packets = rdpcap(str(OUT / "shared.pcap"))
    first = all_packets[0][TCP].sport
    stream = [p for p in all_packets if first in (p[TCP].sport, p[TCP].dport)]
    at = next(i for i, p in enumerate(stream) if len(bytes(p[TCP].payload)))
    records = []
    for name in [
        "control",
        "identical_record",
        "repeated_segment",
        "61s_idle",
        "121s_age",
    ]:
        target = OUT / "sensitivity" / name
        target.mkdir(parents=True, exist_ok=True)
        frames = [p.copy() for p in stream]
        if name in ("identical_record", "repeated_segment"):
            extra = frames[at].copy()
            if name == "repeated_segment":
                extra.time += Decimal(".000001")
            frames.insert(at + 1, extra)
        if name.endswith(("idle", "age")):
            for p in frames[at:]:
                p.time += 61 if name == "61s_idle" else 121
        wrpcap(str(target / "input.pcap"), frames)
        subprocess.run(
            [
                str(j),
                "-Djava.library.path=" + str(n),
                "-cp",
                f"{b};{n}/jnetpcap.jar;{b}/v2.jar",
                "V2Probe",
                str(target / "input.pcap"),
                str(target),
            ],
            check=True,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        meter = Observer(detector())
        for p in rdpcap(str(target / "input.pcap")):
            with patch(
                "live_flows.time.monotonic", return_value=float(p.time - frames[0].time)
            ):
                meter.expire()
                meter.accept(p)
        meter.expire(stop=True)
        h = pd.read_csv(target / "v2_raw.csv", skipinitialspace=True)
        pd.DataFrame(meter.observed).to_csv(target / "live.csv", index=False)
        r = meter.observed[0]
        records.append(
            dict(
                fixture=name,
                records=len(frames),
                historical_rows=len(h),
                live_rows=len(meter.observed),
                live_scored=sum(row["scored"] for row in meter.observed),
                first_reference_forward=int(h.iloc[0]["Total Fwd Packets"]),
                first_live_forward=r["forward"],
                first_ref_bytes=h.iloc[0]["Total Length of Fwd Packets"],
                first_live_bytes=r["forward_bytes"],
                first_live_end=r["state"],
            )
        )
    df = pd.DataFrame(records)
    df.to_csv(OUT / "sensitivity.csv", index=False)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
