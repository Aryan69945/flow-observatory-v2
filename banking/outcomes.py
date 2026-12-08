"""Conditional one-minute forecast of repeated server rejections."""

from collections import Counter
from math import exp


class OutcomeWindow:
    def __init__(self):
        self.buckets = {}

    def observe(self, ended, route, status):
        bucket = self.buckets.setdefault(int(ended), Counter())
        bucket["requests"] += 1
        if route == "/v1/login" and status == 401:
            bucket["login"] += 1
        if status == 429:
            bucket["limited"] += 1
        if status == 422:
            bucket["invalid"] += 1

    def snapshot(self, now):
        end = int(now)
        counts = Counter()
        for tick in list(self.buckets):
            if tick <= end - 60:
                del self.buckets[tick]
            elif tick <= end:
                counts.update(self.buckets[tick])
        # Poisson continuation baseline. Estimate lambda from the last 60 seconds.
        rate = counts["login"] + counts["limited"]
        score = (
            1 - exp(-rate) * (1 + rate + rate * rate / 2)
            if counts["requests"]
            else None
        )
        return dict(
            time=end,
            requests=counts["requests"],
            login=counts["login"],
            limited=counts["limited"],
            invalid=counts["invalid"],
            score=score,
        )
