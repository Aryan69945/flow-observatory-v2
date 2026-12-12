"""Inputs for a one-minute denied-account-read forecast. History is oldest first."""

import json
from math import exp, log1p
from pathlib import Path

MODEL_PATH = Path(__file__).with_name("denial_model.json")
VARIED_PATH = Path(__file__).with_name("denial_model_varied.json")


def recent_operations(history, at):
    recent = []
    for r in reversed(history):
        if r["ended"] > at:
            continue
        if at - r["ended"] > 60 or r["route"] == "/v1/login":
            break
        if r["status"] == 403:
            return None
        if len(recent) < 8 and r["route"] in (
            "/v1/ledger",
            "/v1/accounts/{uid}",
            "/v1/transfers",
        ):
            recent.append(r)
    if not recent or at - recent[0]["ended"] > 3 or recent[0]["status"] != 200:
        return None
    return recent


def features(history, at):
    recent = recent_operations(history, at)
    if not recent:
        return None
    n = len(recent)
    return [
        log1p(n),
        log1p(recent[0]["ended"] - recent[-1]["ended"]),
        sum(r["route"] == "/v1/accounts/{uid}" for r in recent) / n,
        sum(r["route"] == "/v1/ledger" for r in recent) / n,
    ]


def payment_error_group(history, at):
    recent = recent_operations(history, at)
    if not recent:
        return None
    errors = sum(
        row["route"] == "/v1/transfers" and row["status"] == 422 for row in recent
    )
    return min(errors, 2)


def forecast_score(model, history, now):
    if model.get("kind") == "payment-error-frequency-v2":
        group = payment_error_group(history, now)
        return None if group is None else model["scores"][group]
    x = features(history, now)
    if x is None:
        return None
    logit = model["intercept"] + sum(
        w * (v - mu) / scale
        for v, w, mu, scale in zip(
            x, model["weights"], model["mean"], model["scale"], strict=True
        )
    )
    return 1 / (1 + exp(-logit))


class DenialForecast:
    """One prospective forecast for the most recently active holder."""

    def __init__(self, path=VARIED_PATH):
        self.model = json.loads(path.read_text())
        self.last_tick = self.last_event = self.current = None

    def observe(self, actors, now):
        if self.last_tick == int(now):
            return
        self.last_tick = int(now)
        newest = max(
            (
                (rows[0]["id"], actor, rows)
                for actor, rows in actors.items()
                if actor.startswith("account-") and actor != "account-1" and rows
            ),
            default=None,
        )
        if newest is None:
            return
        event, actor, rows = newest
        if event == self.last_event:
            return
        self.last_event = event
        row = rows[0]
        if (
            row["route"] == "/v1/transfers"
            and row["status"] == 422
            and self.current
            and self.current["actor"] == actor
            and not row.get("onset_blocked")
        ):
            return  # The prior forecast retains its original issue time and expiry.
        self.current = None
        if (
            row["reconstructed"]
            or row.get("onset_blocked")
            or row["status"] != 200
            or row["route"] not in ("/v1/accounts/{uid}", "/v1/ledger", "/v1/transfers")
        ):
            return
        score = forecast_score(self.model, list(reversed(rows)), now)
        if score is None:
            return
        self.current = {
            "issued": now,
            "expires": now + 60,
            "actor": actor,
            "event": event,
            "score": score,
        }

    def snapshot(self, now):
        return self.current if self.current and now < self.current["expires"] else None
