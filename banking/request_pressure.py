"""Forecast recorded login or quota rejection clusters from completed bank requests."""

import json
from pathlib import Path

MODEL = Path(__file__).with_name("request_pressure_model.json")
LOOKBACK = 10


def channel(route, status):
    if route == "/v1/login" and status == 401:
        return "login"
    if route == "/v1/demo/statement-preview" and status == 429:
        return "quota"
    return None


class PressureWindow:
    def __init__(self):
        self.latest = {}

    def observe(self, ended, route, status):
        kind = channel(route, status)
        if kind:
            self.latest.setdefault(kind, []).append(ended)
        for key, stamps in self.latest.items():
            self.latest[key] = [t for t in stamps if ended - LOOKBACK < t <= ended]
        count = max((len(stamps) for stamps in self.latest.values()), default=0)
        return count


class PressureForecast:
    def __init__(self):
        self.window = PressureWindow()
        self.scores = json.loads(MODEL.read_text())["scores"]
        self.current = None

    def observe(self, row, now):
        ended, route, status = row
        count = self.window.observe(ended, route, status)
        if 0 <= now - ended <= 2:
            self.current = {
                "issued": now,
                "expires": now + 60,
                "source_ended": ended,
                "score": self.scores[int(count >= 2)],
            }

    def snapshot(self, now):
        return self.current if self.current and now < self.current["expires"] else None
