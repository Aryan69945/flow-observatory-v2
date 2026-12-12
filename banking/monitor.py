"""Local analyst service. Reads redacted event records from the bank."""

import asyncio
import json
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, closing

import numpy as np
import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from banking.outcomes import OutcomeWindow
from banking.activity import ActivityWindow
from banking.request_pressure import PressureForecast
from banking.denial_features import DenialForecast
from banking.network_capture import NetworkFeed
from banking.model import HOME, NAMES, Runtime, window


class Monitor:
    def __init__(self):
        self.runtime = Runtime()
        self.network = NetworkFeed()
        self.cursor = 0
        self.outcomes = OutcomeWindow()
        self.pressure = PressureForecast()
        self.activity = ActivityWindow()
        self.activity_sample = None
        self.bank_seen = None
        self.denial = DenialForecast()
        self.outcome_summary = None
        self.rows = defaultdict(lambda: deque(maxlen=32))
        self.histories = defaultdict(lambda: deque(maxlen=32))
        self.error = None
        self.backlog = 0
        self.replay_until = None

    def poll(self):
        with closing(
            sqlite3.connect(
                (HOME / "bank.sqlite").resolve().as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            newest = db.execute("select coalesce(max(id),0) from events").fetchone()[0]
            if self.replay_until is None:
                self.replay_until = newest
            events = db.execute(
                "select id,actor,started,ended,status,document from events where id>? order by id limit 64",
                (self.cursor,),
            ).fetchall()
        for eid, actor, started, ended, status, raw in events:
            doc = json.loads(raw)
            hist = self.histories[actor]
            eligible = actor not in ("account-1", "anonymous-local") and doc[
                "route"
            ] in ("/v1/accounts/{uid}", "/v1/transfers", "/v1/ledger")
            scores = None
            reason = None
            anomaly = None
            if eligible:
                if hist and ended - hist[-1][0] > 600:
                    hist.clear()
                v = self.runtime.measure(
                    doc, status, ended - hist[-1][0] if hist else 0
                )
                anomaly = round(v[-1], 3)
                hist.append((ended, v))
                x = window(hist, ended)
                if x[:, -1].sum() >= 3:
                    variants = np.repeat(x[None], len(NAMES) + 1, axis=0)
                    for j in range(len(NAMES)):
                        variants[j + 1, :, j] = 0
                    raw_scores = self.runtime.scores(variants)
                    scores = raw_scores[0].tolist()
                    diff = scores[0] - raw_scores[1:, 0]
                    j = int(np.abs(diff).argmax())
                    reason = f"{NAMES[j]} (removing this signal changes the score by {abs(float(diff[j])):.3f})"
            previous = self.rows[actor][0] if self.rows[actor] else None
            if previous and previous["scores"]:
                previous["next_observed"] = dict(
                    route=doc["route"],
                    status=status,
                    issued_before_arrival=previous["issued"] < started
                    and not previous["reconstructed"],
                )
            self.rows[actor].appendleft(
                dict(
                    id=eid,
                    onset_blocked=bool(
                        (status == 403 and doc["route"] == "/v1/accounts/{uid}")
                        or (previous and previous.get("onset_blocked") and
                            doc["route"] != "/v1/login" and ended - previous["ended"] <= 60)
                    ),
                    route=doc["route"],
                    method=doc["method"],
                    ended=ended,
                    status=status,
                    anomaly=anomaly,
                    scores=scores,
                    reason=reason,
                    issued=time.time(),
                    reconstructed=eid <= self.replay_until,
                    state="Scored"
                    if scores
                    else "Gathering history"
                    if eligible
                    else "Outside training scope",
                )
            )
            self.outcomes.observe(ended, doc['route'], status)
            if ended >= time.time() - 10:
                self.activity.observe(ended, doc["route"], status)
            if eid > self.replay_until:
                self.pressure.observe((ended, doc["route"], status), time.time())
            else:
                self.pressure.window.observe(ended, doc["route"], status)
            self.cursor = eid
        self.backlog = newest - self.cursor
        self.outcome_summary = self.outcomes.snapshot(time.time()) if not self.backlog else None
        if not self.backlog:
            self.denial.observe(self.rows, time.time())
            self.activity_sample = self.activity.sample(time.time())

    def snapshot(self):
        return dict(
            activity=self.activity_sample if not self.error and not self.backlog and
                     self.bank_seen is not None and time.monotonic() - self.bank_seen < 4 else None,
            pressure=None if self.error or self.backlog else self.pressure.snapshot(time.time()),
            denial=None if self.error or self.backlog else self.denial.snapshot(time.time()),
            network=self.network.snapshot(),
            outcomes=self.outcome_summary,
            error=self.error,
            processed=self.cursor,
            backlog=self.backlog,
            actors={
                k: list(v)
                for k, v in self.rows.items()
                if time.time() - v[0]["ended"] <= 3600
            },
        )


async def work(app):
    while True:
        try:
            await asyncio.to_thread(app.state.monitor.poll)
            app.state.monitor.error = None
        except sqlite3.Error as exc:
            app.state.monitor.error = f"Bank feed unavailable: {exc}"
        await asyncio.sleep(0.15)


async def watch_bank(monitor):
    async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
        while True:
            try:
                response = await client.get("http://127.0.0.1:8011/health")
                response.raise_for_status()
                monitor.bank_seen = time.monotonic() if response.json().get("service") == "juniper-bank" else None
            except (httpx.HTTPError, ValueError, AttributeError):
                monitor.bank_seen = None
            await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    app.state.monitor = Monitor()
    await app.state.monitor.network.start()
    task = asyncio.create_task(work(app))
    health_task = asyncio.create_task(watch_bank(app.state.monitor))
    yield
    await app.state.monitor.network.stop()
    task.cancel()
    health_task.cancel()
    await asyncio.gather(task, health_task, return_exceptions=True)


app = FastAPI(lifespan=lifespan)


@app.get("/bank-monitor/status")
async def status():
    return app.state.monitor.snapshot()


@app.get("/bank-monitor/evaluation")
def evaluation():
    return json.loads((HOME / "evaluation.json").read_text())


@app.websocket("/bank-monitor/ws")
async def feed(ws: WebSocket):
    if ws.headers.get("origin") not in (
        None,
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        while True:
            await ws.send_json(app.state.monitor.snapshot())
            await asyncio.sleep(0.6)
    except (WebSocketDisconnect, OSError):
        pass
