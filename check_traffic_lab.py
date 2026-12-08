"""Physical Npcap acceptance probe. Run with the local dashboard up and capture idle."""

import json
import time
import httpx
from websockets.sync.client import connect


def main():
    with httpx.Client(
        base_url="http://127.0.0.1:5173/api/live/",
        trust_env=False,
        headers={"X-Flow-Demo": "1"},
        timeout=20,
    ) as c:
        if c.get("status").json()["running"]:
            raise RuntimeError("Stop current capture before starting acceptance probe")
        for scenario, n in [
            ("ordinary", 2),
            ("repeated", 3),
            ("small-transfer", 2),
            ("short-connections", 3),
            ("modest-stream", 4),
            ("connection-burst", 8),
            ("failed-connections", 6),
        ]:
            c.post("start").raise_for_status()
            try:
                with connect("ws://127.0.0.1:5173/api/live/ws", proxy=None) as ws:
                    run_id = (
                        c.post(
                            "lab/run",
                            json={"pattern": scenario, "volume": n, "duration": 25},
                        )
                        .raise_for_status()
                        .json()["lab_runs"][0]["id"]
                    )
                    until = time.monotonic() + 40
                    while time.monotonic() < until:
                        state = json.loads(ws.recv(timeout=6))
                        if (
                            not state["traffic"]
                            and state["lab_runs"]
                            and state["lab_runs"][0]["id"] == run_id
                        ):
                            break
                    else:
                        raise AssertionError("Generator failed to finish")
                    run = state["lab_runs"][0]
                    print(
                        json.dumps(dict(run=run, capture=state["counts"])), flush=True
                    )
                    assert run["observed"] and run["state"] == "finished"
                    if scenario != "failed-connections":
                        assert run["success"] == n and run["classified"] > 0
                    else:
                        assert run["refused"] == n and not run["classified"]
                    if scenario == "connection-burst":
                        assert run["behaviour"] and len(run["rules"]) == 1
                        aid = next(
                            a["id"]
                            for a in state["alerts"]
                            if a["method"] == "Behavioural rule"
                        )
                        assert any(
                            a["id"] == aid and a["reviewed"]
                            for a in c.post("lab/review/" + aid).json()["alerts"]
                        )
            finally:
                c.post("stop").raise_for_status()


if __name__ == "__main__":
    main()
