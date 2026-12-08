"""Capture-time rules. Only observed packet metadata enters this module."""

from collections import deque
from datetime import datetime, timezone
from uuid import uuid4


class RuleBook:
    def __init__(self, alerts, threshold=5, window=5):
        self.alerts = alerts
        self.threshold = threshold
        self.window = window
        self.sources = {}

    def observe(self, kind, src, dst, port, stamp, flow_id):
        key = kind, src
        if key not in self.sources:
            if len(self.sources) >= 4096:
                self.sources.pop(next(iter(self.sources)))
            self.sources[key] = (deque(maxlen=64), 0)
        samples, last = self.sources[key]
        samples.append((stamp, flow_id, port))
        while samples and stamp - samples[0][0] > self.window * 1_000_000:
            samples.popleft()
        distinct = len({x[2] for x in samples})
        count = distinct if kind == "distinct ports" else len(samples)
        if count < self.threshold or stamp - last < self.window * 1_000_000:
            return
        self.sources[key] = samples, stamp
        self.alerts.appendleft(
            dict(
                id=uuid4().hex,
                method="Behavioural rule",
                severity="high" if kind == "reset connections" else "warning",
                reviewed=False,
                peer=src,
                destination=dst,
                time=datetime.fromtimestamp(stamp / 1e6, timezone.utc).isoformat(),
                reason=f"{count} {kind} within {self.window} s (threshold {self.threshold})",
                flows=list(dict.fromkeys(x[1] for x in samples)),
            )
        )
