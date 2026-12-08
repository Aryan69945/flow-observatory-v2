"""End-to-end localhost probe. Stop an existing session before running this check."""
import json
import time

import httpx
from websockets.sync.client import connect


def check():
    with httpx.Client(base_url="http://127.0.0.1:5173/api/live/",trust_env=False,
                      headers={"X-Flow-Demo":"1"}, timeout=10) as api:
        initial=api.get("status").raise_for_status().json()
        if initial["running"] or initial["traffic"]:
            raise RuntimeError("A session is already active")
        started=api.post("start")
        if started.status_code!=503:
            started.raise_for_status()
        try:
            with connect("ws://127.0.0.1:5173/api/live/ws") as ws:
                api.post("generate",params={"mode":"mixed"}).raise_for_status()
                end=time.monotonic()+25
                while time.monotonic()<end:
                    state=json.loads(ws.recv(timeout=5))
                    if state["requests"]==10 and not state["traffic"]:
                        break
                else:
                    raise RuntimeError("Bounded traffic run did not finish")
                time.sleep(1)
        finally:
            final=api.post("stop").raise_for_status().json()
        print(json.dumps({k:final[k] for k in ("interface","available","error","requests","counts","events")},indent=2))
        if not started.is_success:
            raise SystemExit("Live packet test blocked: "+started.json()["detail"])
        if not final["counts"].get("classified"):
            raise SystemExit("No eligible completed flow reached the saved classifier")


if __name__=="__main__":
    check()
