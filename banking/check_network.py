"""Verify a real ten-minute Npcap bank capture through the dashboard WebSocket."""

import json
import time
import httpx
from websockets.sync.client import connect


def main():
    deadline = time.monotonic() + 720
    with connect("ws://127.0.0.1:5173/bank-monitor/ws", proxy=None) as ws:
        initial = json.loads(ws.recv(timeout=10))["network"]
        before = initial.get("packets", 0)
        last_request = 0
        while time.monotonic() < deadline:
            if time.monotonic() - last_request > 20:
                # Each short HTTP connection finishes with FIN; no database mutation.
                httpx.get(
                    "http://127.0.0.1:8011/", headers={"Connection": "close"}
                ).raise_for_status()
                last_request = time.monotonic()
            network = json.loads(ws.recv(timeout=15))["network"]
            if network.get("error"):
                raise RuntimeError(network["error"])
            outlook = network["outlook"]
            if (
                len(outlook) == 5
                and network["packets"] > before
                and network["flows"] > 0
            ):
                assert network["minutes"] == 10
                for row in outlook:
                    assert 0 <= row["score"] <= 1
                    assert (
                        abs(
                            row["baseline"]
                            + sum(row["contributions"].values())
                            - row["score"]
                        )
                        < 1e-5
                    )
                print(
                    json.dumps(
                        {
                            k: network[k]
                            for k in ("minutes", "packets", "flows", "issued")
                        }
                    )
                )
                print(
                    "Five live forecast scores:",
                    [round(row["score"], 4) for row in outlook],
                )
                return
    raise TimeoutError("No complete live outlook within 12 minutes")


if __name__ == "__main__":
    main()
