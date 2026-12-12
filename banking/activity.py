"""Observed website activity index for the live demo, sampled on a wall clock."""

from collections import Counter

from banking.request_pressure import channel


class ActivityWindow:
    def __init__(self):
        self.seconds = {}

    def observe(self, ended, route, status):
        tick = int(ended)
        counts = self.seconds.setdefault(tick, Counter())
        counts["requests"] += 1
        kind = channel(route, status)
        if route == "/v1/demo/signup-preview" and status == 422:
            kind = "signup"
        if kind:
            counts[kind] += 1

    def sample(self, now):
        tick = int(now)
        totals = Counter()
        for stamp in list(self.seconds):
            if stamp <= tick - 10:
                del self.seconds[stamp]
            elif stamp <= tick:
                totals.update(self.seconds[stamp])
        repeated = max(totals[kind] for kind in ("login", "quota", "signup"))
        score = max(0.01, (repeated - 1) / max(10, totals["requests"]))
        return {
            "issued": tick,
            "expires": tick + 3,
            "score": score,
            "requests": totals["requests"],
        }
