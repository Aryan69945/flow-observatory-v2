"""Measure frozen-model, real-clock forecast delivery under concurrent REST traffic."""

import json
import sqlite3
import time
from contextlib import closing

import httpx
import numpy as np

from banking.model import HOME
from banking.simulator import run


def main():
    runs = []
    for pattern, workers, pause in [
        ("cluster", 4, 0),
        ("single", 3, 0.3),
        ("intermittent", 3, 0.3),
    ]:
        start = time.monotonic()
        with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False) as bank:
            truth = run(
                bank,
                (HOME / "admin-password.txt").read_text().strip(),
                6,
                3,
                16,
                workers,
                134,
                pause,
                pattern,
            )
        elapsed = time.monotonic() - start
        with closing(sqlite3.connect(HOME / "bank.sqlite")) as db:
            high = db.execute("select max(id) from events").fetchone()[0]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            view = httpx.get(
                "http://127.0.0.1:8012/bank-monitor/status", timeout=10
            ).json()
            if view["processed"] >= high:
                break
            time.sleep(0.1)
        assert view["processed"] >= high
        served = []
        outcomes = []
        arrivals = {}
        first = set()
        warned = set()
        threshold = json.loads((HOME / "evaluation.json").read_text())["results"][0][
            "threshold"
        ]
        for a in truth:
            actor = a["actor"]
            records = arrivals.setdefault(
                actor,
                sorted(
                    [r for r in view["actors"][actor] if r["route"] != "/v1/login"],
                    key=lambda r: r["id"],
                ),
            )
            assert len(records) == 16
            i = a["index"]
            first_violation = a["malicious"] and actor not in first
            if a["malicious"]:
                first.add(actor)
            if i and records[i - 1]["scores"]:
                prev = records[i - 1]
                if prev["next_observed"]["issued_before_arrival"]:
                    alert = prev["scores"][0] >= threshold
                    outcomes.append((alert, a["malicious"]))
                    if first_violation and alert:
                        warned.add(actor)
                served.append(prev["next_observed"]["issued_before_arrival"])
        runs.append(
            dict(
                pattern=pattern,
                workers=workers,
                inter_request_pause_s=pause,
                actions=len(truth),
                processed_actions=sum(map(len, arrivals.values())),
                drain_delay_s=time.monotonic() - start - elapsed,
                p95_rest_ms=float(np.percentile([a["latency_ms"] for a in truth], 95)),
                eligible_next_requests=len(served),
                issued_in_time=sum(served),
                flagged_accounts=len(first),
                warned_first_onsets=len(warned),
                false_alarms=sum(int(pred and not label) for pred, label in outcomes),
                true_alerts=sum(int(pred and label) for pred, label in outcomes),
            )
        )
    (HOME / "load-check.json").write_text(json.dumps(runs, indent=2))
    print(json.dumps(runs, indent=2))


if __name__ == "__main__":
    main()
