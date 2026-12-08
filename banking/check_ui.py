"""Reproduce a local banking UI / analyst UI / WebSocket demonstration."""

import itertools
import json
import os
import subprocess
import tempfile
from pathlib import Path

import httpx
from websockets.sync.client import connect

from check_upload_ui import wait


def main():
    base = "http://127.0.0.1:5173"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        edge = (
            Path(os.environ["ProgramFiles(x86)"])
            / "Microsoft/Edge/Application/msedge.exe"
        )
        proc = subprocess.Popen(
            [
                str(edge),
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--remote-debugging-port=0",
                "--user-data-dir=" + td,
                base,
            ],
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            portfile = Path(td) / "DevToolsActivePort"
            wait(portfile.exists)
            port = portfile.read_text().splitlines()[0]
            targets = httpx.get("http://localhost:" + port + "/json/list").json()
            target = next(
                t for t in targets if t["type"] == "page" and t["url"].startswith(base)
            )
            with connect(target["webSocketDebuggerUrl"], proxy=None) as ws:
                ids = itertools.count()

                def js(expr):
                    i = next(ids)
                    ws.send(
                        json.dumps(
                            dict(
                                id=i,
                                method="Runtime.evaluate",
                                params=dict(expression=expr, returnByValue=True),
                            )
                        )
                    )
                    while True:
                        r = json.loads(ws.recv(timeout=10))
                        if r.get("id") == i:
                            return r["result"]["result"].get("value")

                wait(
                    lambda: js(
                        "[...document.querySelectorAll('button')].some(b=>b.textContent==='Banking API')"
                    )
                )
                js(
                    "[...document.querySelectorAll('button')].find(b=>b.textContent==='Banking API').click()"
                )
                wait(
                    lambda: js(
                        "document.body.innerText.includes('Connected')&&document.body.innerText.includes('Five-minute outlook')"
                    )
                )
                print(
                    "Dashboard displayed connected bank feed, actor selection and scored outlook"
                )
                js("location.href='http://127.0.0.1:8011'")
                wait(lambda: js("!!document.querySelector('#login')"))
                pwd = Path("data/banking/admin-password.txt").read_text().strip()
                js(
                    "login.elements.name.value='admin';login.elements.password.value="
                    + json.dumps(pwd)
                    + ";login.requestSubmit()"
                )
                wait(
                    lambda: js(
                        "!document.querySelector('#desk').hidden && who.textContent.includes('admin')"
                    )
                )
                print(
                    "Bank UI completed real JWT sign-in and rendered the admin ledger"
                )
                accounts = json.loads(Path("data/banking/demo-logins.json").read_text())
                js("document.querySelector('#logout').click()")
                wait(
                    lambda: js(
                        "document.querySelector('#sign') && !document.querySelector('#sign').hidden"
                    )
                )
                js(
                    "login.elements.name.value='juniper-alice';login.elements.password.value="
                    + json.dumps(accounts["juniper-alice"]["password"])
                    + ";login.requestSubmit()"
                )
                wait(lambda: js("who.textContent.includes('juniper-alice')"))
                js(
                    "pay.elements.recipient.value="
                    + str(accounts["juniper-bob"]["account_id"])
                    + ";pay.elements.cents.value=1;pay.requestSubmit()"
                )
                wait(
                    lambda: js(
                        "document.querySelector('#msg').textContent==='Transfer recorded'"
                    )
                )
                print(
                    "Holder UI completed a one-cent demo transfer and refreshed the ledger"
                )
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
