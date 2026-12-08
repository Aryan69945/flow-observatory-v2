"""Measure completed bank TCP flows. Only complete observed minutes enter the LSTM."""

import asyncio
import time
from collections import Counter, deque
from pathlib import Path

from scapy.all import conf
from live_capture import Demo, detector, interface
from live_flows import FlowMeter
from banking.network_world import Predictor, WINDOW


class MinuteHistory:
    def __init__(self, now):
        self.start = int(now // 60) + 1
        self.bucket = self.start
        self.states = deque(maxlen=WINDOW)
        self.total = [0] * 6
        self.issued = None
        self.outlook = []

    def advance(self, now, predictor):
        minute = int(now // 60)
        if minute <= self.bucket:
            return
        # A sleeping machine or stalled reader cannot attest to intervening minutes.
        if minute > self.bucket + 1:
            self.__init__(now)
            return
        values = self.total.copy()
        if values[0]:
            values[-1] /= values[0]
        self.states.append(values)
        self.total = [0] * 6
        self.bucket = minute
        if len(self.states) == WINDOW:
            self.outlook = predictor.forecast(list(self.states))
            self.issued = minute * 60

    def add(self, now, features):
        if int(now // 60) == self.bucket:
            for i, x in enumerate(features):
                self.total[i] += x


class BankMeter(FlowMeter):
    def __init__(self, predictor):
        super().__init__(detector(), local_ip="127.0.0.1")
        self.categories = Counter()
        self.payload_bytes = 0
        self.predictor = predictor
        self.history = MinuteHistory(time.time())
        self.last_tick = time.time()

    def tick(self):
        now = time.time()
        if now - self.last_tick > 5 or now < self.last_tick:
            self.history = MinuteHistory(now)
        self.last_tick = now
        self.history.advance(now, self.predictor)
        return now

    def finish(self, client, reason):
        flow = self.active[client]
        super().finish(client, reason)
        if self.events[0]["category"] is not None:
            self.categories[self.events[0]["category"]] += 1
            self.payload_bytes += sum(flow["bytes"])
            self.history.add(
                self.tick(),
                [1, *flow["packets"], *flow["bytes"], flow["last"] - flow["start"]],
            )

    def expire(self, now=None, stop=False):
        self.tick()
        super().expire(now, stop)


class NetworkFeed:
    def __init__(self):
        self.reader = Demo()
        self.report = None
        self.task = None
        self.error = None

    async def start(self):
        sock = None
        try:
            predictor = Predictor()
            self.report = predictor.report
            self.reader.meter = BankMeter(predictor)
            sock = conf.L2listen(
                iface=interface(),
                filter="ip and tcp and src host 127.0.0.1 and dst host 127.0.0.1 and port 8011",
                promisc=False,
            )
            sock.pcap_fd.setnonblock(True)
            self.reader.meter.history = MinuteHistory(time.time())
            self.task = asyncio.create_task(self.reader.capture(sock))
        except Exception as exc:
            if sock:
                sock.close()
            self.error = f"Network forecast unavailable: {exc}"

    async def stop(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    def snapshot(self):
        error = self.error or self.reader.error
        if error or not self.task or self.task.done():
            return dict(error=error or "Capture stopped")
        m = self.reader.meter
        return dict(
            port=8011,
            packets=m.counts["packets"],
            flows=m.counts["classified"],
            categories=dict(m.categories),
            payload_bytes=m.payload_bytes,
            latest_flow=m.events[0] if m.events else None,
            minutes=len(m.history.states),
            issued=m.history.issued,
            outlook=m.history.outlook,
            evaluation=self.report["horizons"][-1],
        )
