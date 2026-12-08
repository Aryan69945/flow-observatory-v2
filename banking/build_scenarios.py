"""Build deterministic banking replay clips from original CICIDS2017 flow exports."""

import json
from collections import Counter, deque
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
from banking.network_world import Predictor, WINDOW

# These periods cover the labelled episodes and include preceding traffic.
CLIPS = {
    "normal": ("2017-07-03 10:00", 16),
    "ddos": ("2017-07-07 15:55", 26),
    "guessing": ("2017-07-04 09:16", 25),
    "web": ("2017-07-06 10:14", 33),
}
OUT = Path(__file__).with_name("recordings")


def clip(db, predictor, start, length):
    minute = timedelta(minutes=1)
    first = start - (WINDOW - 1) * minute
    results = db.execute(
        """
        SELECT minute,label,"Protocol","Destination Port",count(*),
        sum("Total Fwd Packets"),sum("Total Backward Packets"),
        sum("Total Length of Fwd Packets"),sum("Total Length of Bwd Packets"),sum("Flow Duration")
        FROM 'data/flows.parquet' WHERE minute BETWEEN ? AND ?
        GROUP BY ALL ORDER BY minute,label,"Protocol","Destination Port"
    """,
        [first, start + (length - 1) * minute],
    ).fetchall()
    groups = {}
    for timestamp, *row in results:
        groups.setdefault(timestamp, []).append(row)
    history = deque(maxlen=WINDOW)
    frames = []
    for i in range(length + WINDOW - 1):
        timestamp = first + i * minute
        labels, protocols = Counter(), Counter()
        flows = fwd = back = sent = received = duration = service = 0
        for label, protocol, port, n, pf, pb, bf, bb, us in groups.get(timestamp, []):
            flows += n
            fwd += pf
            back += pb
            sent += bf
            received += int(bb)
            duration += us
            labels[label] += n
            protocols[
                {6: "TCP", 17: "UDP", 0: "IP protocol 0"}.get(protocol, str(protocol))
            ] += n
            if protocol == 6 and port in (21, 22):
                service += n
        history.append(
            [flows, fwd, back, sent, received, duration / flows if flows else 0]
        )
        if timestamp < start:
            continue
        outlook = predictor.forecast(list(history))
        frames.append(
            dict(
                time=timestamp.isoformat(),
                flows=flows,
                packets=fwd + back,
                bytes=sent + received,
                benign=labels["BENIGN"],
                labels=labels,
                protocols=protocols,
                login_service_flows=service,
                forecast=[
                    dict(minute=v["minute"], score=v["score"], state=v["state"])
                    for v in outlook
                ],
            )
        )
    return dict(source="CICIDS2017 labelled flow replay", frames=frames)


def main():
    OUT.mkdir(exist_ok=True)
    model = Predictor()
    with duckdb.connect() as db:
        for name, (start, length) in CLIPS.items():
            data = clip(db, model, datetime.fromisoformat(start), length)
            (OUT / (name + ".json")).write_text(
                json.dumps(data, separators=(",", ":")), encoding="utf8"
            )
            counts = Counter()
            for f in data["frames"]:
                counts.update(f["labels"])
            print(name, counts)


if __name__ == "__main__":
    main()
