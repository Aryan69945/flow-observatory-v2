"""Exercise the actual React controls in an isolated local Edge profile."""

import itertools
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx
from websockets.sync.client import connect


def wait(fn, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(0.2)
    raise TimeoutError("Browser condition timed out")


def main():
    edge = (
        Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe"
    )
    name = "ui-check-" + uuid4().hex + ".csv"
    base = "http://127.0.0.1:5173"
    tmp = Path(tempfile.mkdtemp())
    data = tmp / name
    data.write_text(
        "Flow Duration,Total Fwd Packets,Total Backward Packets,Total Length of Fwd Packets,Total Length of Bwd Packets,SYN Flag Count,ACK Flag Count,Destination Port,Protocol,minute\n"
        + "".join(
            f"1234,2,1,40,10,1,0,443,6,2020-01-01 12:{i:02}:00\n" for i in range(20)
        )
    )
    proc = subprocess.Popen(
        [
            str(edge),
            "--headless",
            "--disable-gpu",
            "--no-first-run",
            "--remote-debugging-port=0",
            "--user-data-dir=" + str(tmp / "edge"),
            base,
        ],
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        port_file = tmp / "edge/DevToolsActivePort"
        wait(port_file.exists)
        port = port_file.read_text().splitlines()[0]
        with httpx.Client(trust_env=False) as http:
            targets = http.get(f"http://localhost:{port}/json/list").json()
            target = next(
                t for t in targets if t["type"] == "page" and t["url"].startswith(base)
            )
            with connect(target["webSocketDebuggerUrl"], proxy=None) as ws:
                ids = itertools.count(1)

                def call(method, params=None):
                    i = next(ids)
                    ws.send(json.dumps(dict(id=i, method=method, params=params or {})))
                    while True:
                        r = json.loads(ws.recv(timeout=10))
                        if r.get("id") == i:
                            if "error" in r:
                                raise RuntimeError(r["error"])
                            return r["result"]

                def js(expr):
                    r = call(
                        "Runtime.evaluate", dict(expression=expr, returnByValue=True)
                    )
                    return r["result"].get("value")

                def click(text):
                    return js(
                        "(()=>{const b=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==="
                        + json.dumps(text)
                        + "&&!b.disabled);if(b){b.click();return true}})()"
                    )

                def contains(text):
                    return js(
                        "document.body.innerText.includes(" + json.dumps(text) + ")"
                    )

                wait(lambda: js("document.querySelector('#intro-title')?.textContent === 'Flow Observatory'"))
                assert not contains("Recent uploads")
                click("Banking API")
                wait(lambda: contains("Live website activity"))
                click("Overview")
                click("Upload dataset")
                wait(lambda: contains("Choose file"))
                root = call("DOM.getDocument")["root"]["nodeId"]
                node = call(
                    "DOM.querySelector", dict(nodeId=root, selector="input[type=file]")
                )["nodeId"]
                call("DOM.setFileInputFiles", dict(nodeId=node, files=[str(data)]))
                wait(lambda: contains("Dataset inspection"))
                assert not contains("Column mapping and units")
                assert not contains("Validate and save mapping")
                wait(lambda: click("Run both"))
                wait(lambda: contains("20 of 20 flows classified"))
                wait(lambda: click("forecasting"))
                wait(lambda: contains("target_observed"))
                assert contains("11 forecasts")
                click("Overview")
                wait(lambda: js("document.querySelector('#intro-title')?.textContent === 'Flow Observatory'"))
                click("Custom Data Simulation")
                wait(lambda: js("document.querySelector('h1')?.textContent === 'Custom Data Simulation'"))
                wait(lambda: click("Play"))
                wait(lambda: contains("Replay time at +1 minute: 2020-01-01 12:10"))
                assert contains("Attack risk at +1 minute")
                click("Pause")
                click("Reset")
                wait(lambda: contains("Recorded minute 1"))
                assert not click("Attack forecasting")
                click("Datasets")
                wait(lambda: click(name))
                wait(lambda: contains("20 of 20 flows classified"))
                assert not contains("CICIDS2017 benchmark") and not contains("Live capture")
                click("Banking API")
                wait(lambda: contains("Live website activity") and contains("Recent bank API requests"))
                assert not contains("Scenario replay")
                print("Edge verified dataset workflows and direct live banking navigation.")
    finally:
        # Clean up only the uniquely named fixture uploaded by this probe.
        with httpx.Client(base_url=base, trust_env=False) as api:
            for item in api.get("/api/datasets").json():
                if item["name"] == name:
                    api.delete("/api/datasets/" + item["id"]).raise_for_status()
        proc.terminate()
        proc.wait(timeout=15)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()


