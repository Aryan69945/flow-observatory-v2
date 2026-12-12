"""Observe prospective bank trials on the actual dashboard in headless Edge."""

import base64
import itertools
import json
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
from websockets.sync.client import connect

from banking.check_early_warning import run
from check_upload_ui import wait


def run_trials(ws, output):
    ids = itertools.count(1)

    def call(method, **params):
        key = next(ids)
        ws.send(json.dumps({"id": key, "method": method, "params": params}))
        while True:
            response = json.loads(ws.recv(timeout=8))
            if response.get("id") == key:
                return response["result"]

    def js(expression):
        response = call("Runtime.evaluate", expression=expression, returnByValue=True)
        if "exceptionDetails" in response:
            raise RuntimeError(response["exceptionDetails"]["text"])
        return response["result"].get("value")

    wait(
        lambda: (
            js("""(()=>{const b=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='Banking API');
                       if(b){b.click();return true}})()""")
        )
    )
    wait(
        lambda: (
            js("""(()=>{const s=document.querySelector('[aria-label="Website risk trend"] select');
                       if(s){s.value='bank';s.dispatchEvent(new Event('change',{bubbles:true}));return true}})()""")
        )
    )
    wait(
        lambda: js(
            "document.body.innerText.includes('+1 minute denied-read risk score') && document.body.innerText.includes('Connected')"
        )
    )
    results = {}
    with ThreadPoolExecutor(max_workers=1) as pool:
        for case in (
            "early-warning-control",
            "early-warning",
            "early-warning-recovery",
        ):
            job = pool.submit(run, case)
            observations, screenshots = {}, {}
            while not job.done():
                sample = js("""(()=>{const el=document.querySelector('[aria-label="Website risk trend"] strong[data-issued]');
                        return el && document.querySelector('.recharts-line-curve') && [Number(el.dataset.issued),el.textContent]})()""")
                if sample:
                    issued, score = sample
                    now = time.time()
                    observations.setdefault(issued, [now, score])
                    if issued not in screenshots and 3 < now - issued < 9:
                        image = call("Page.captureScreenshot", format="png")["data"]
                        screenshots[issued] = (time.time(), image)
                time.sleep(0.18)
            result = job.result()
            for forecast in result["checkpoints"]:
                observed_at, display = observations[forecast["issued"]]
                if (
                    observed_at >= result["started"]
                    or display != f"{forecast['score']:.3f}"
                ):
                    raise AssertionError(
                        "Pre-outcome chart value did not match the issued forecast"
                    )
            captured, image = screenshots[result["forecast"]["issued"]]
            if captured >= result["started"]:
                raise AssertionError("Screenshot was not prospective")
            (output / (case + ".png")).write_bytes(base64.b64decode(image))
            result["browser_scores"] = [
                observations[f["issued"]] for f in result["checkpoints"]
            ]
            results[case] = result
            (output / "results.json").write_text(json.dumps(results, indent=2))
            print(f"Graph verified for {case}.", flush=True)


def main():
    base = "http://127.0.0.1:5173"
    output = Path("data/banking") / ("denial-graph-" + uuid4().hex[:8])
    output.mkdir()
    print(f"Evidence: {output.resolve()}", flush=True)
    edge = (
        Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe"
    )
    profile = Path(tempfile.mkdtemp())
    browser = subprocess.Popen(
        [
            str(edge),
            "--headless",
            "--disable-gpu",
            "--no-first-run",
            "--window-size=1360,1000",
            "--remote-debugging-port=0",
            "--user-data-dir=" + str(profile),
            base,
        ],
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        endpoint = profile / "DevToolsActivePort"
        wait(endpoint.exists)
        port = endpoint.read_text().splitlines()[0]
        with httpx.Client(trust_env=False) as http:

            def target():
                return next(
                    (
                        r["webSocketDebuggerUrl"]
                        for r in http.get(f"http://127.0.0.1:{port}/json/list").json()
                        if r["type"] == "page" and r["url"].startswith(base)
                    ),
                    None,
                )

            with connect(wait(target), proxy=None) as ws:
                run_trials(ws, output)
    finally:
        browser.terminate()
        browser.wait(timeout=15)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
