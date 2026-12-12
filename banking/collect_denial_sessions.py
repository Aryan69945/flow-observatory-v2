"""Collect real HTTP sessions from an isolated instance of the demo bank on loopback."""

import argparse
import json
import os
import random
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from uuid import uuid4

import httpx


def admin_headers(client, home):
    body = {
        "name": "admin",
        "password": (home / "admin-password.txt").read_text().strip(),
    }
    login = client.post("/v1/login", json=body)
    login.raise_for_status()
    return {"Authorization": "Bearer " + login.json()["token"]}


def fresh_holder(bank, admin):
    credentials = {
        "name": "trial-" + uuid4().hex[:12],
        "password": secrets.token_urlsafe(18),
    }
    bank.post("/v1/accounts", json=credentials, headers=admin).raise_for_status()
    login = bank.post("/v1/login", json=credentials)
    login.raise_for_status()
    data = login.json()
    return data["account"]["id"], {"Authorization": "Bearer " + data["token"]}


def rejected_payment(bank, headers, own):
    # The bank rejects a self-transfer; no money moves.
    r = bank.post(
        "/v1/transfers",
        headers=headers,
        json={"cents": 1, "recipient": own, "request_id": uuid4().hex},
    )
    if r.status_code != 422:
        raise RuntimeError(
            "The bank did not return the expected self-transfer validation error."
        )


def collect_fold(bank, admin, recipient, repeats, seed):
    # Mix includes both kinds of counterexample. Assignments stay evaluator-side.
    cases = (
        ["browse"] * 17
        + ["one-mistake"] * 4
        + ["recover"] * 2
        + ["denial-after-errors"] * 8
        + ["unexpected-denial"]
    ) * repeats
    random.Random(seed).shuffle(cases)
    # Interleave independent sessions while giving SQLite one HTTP writer at a time.
    request_lock = Lock()

    def session(task):
        index, case = task
        rng = random.Random(seed + 101 * index)
        with request_lock:
            own, headers = fresh_holder(bank, admin)
        pace = rng.uniform(0.25, 0.9)

        def read():
            route = rng.choice(["/v1/ledger", f"/v1/accounts/{own}"])
            with request_lock:
                bank.get(route, headers=headers).raise_for_status()
            time.sleep(pace * rng.uniform(0.6, 1.4))

        for _ in range(rng.randint(3, 8)):
            read()
        if rng.random() < 0.35:
            with request_lock:
                bank.post(
                    "/v1/transfers",
                    headers=headers,
                    json={
                        "cents": rng.randint(1, 20),
                        "recipient": recipient,
                        "request_id": uuid4().hex,
                    },
                ).raise_for_status()
        mistakes = (
            1
            if case == "one-mistake"
            else rng.randint(2, 4)
            if case in ("recover", "denial-after-errors")
            else 0
        )
        for _ in range(mistakes):
            with request_lock:
                rejected_payment(bank, headers, own)
            read()
        for _ in range(rng.randint(1, 3)):
            read()
        time.sleep(rng.uniform(1.5, 4.5))
        denied = case in ("denial-after-errors", "unexpected-denial")
        with request_lock:
            outcome = bank.get(
                f"/v1/accounts/{recipient if denied else own}", headers=headers
            )
        if outcome.status_code != (403 if denied else 200):
            raise RuntimeError(f"Unexpected outcome {outcome.status_code}")
        return own

    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(session, enumerate(cases)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="New private local output directory"
    )
    home = parser.parse_args().directory.resolve()
    home.mkdir(parents=True, exist_ok=False)
    address = "http://127.0.0.1:18011"
    with (
        (home / "server.log").open("w") as log,
        httpx.Client(base_url=address, trust_env=False, timeout=12) as bank,
    ):
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "banking.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "18011",
                "--no-access-log",
            ],
            env={**os.environ, "BANK_HOME": str(home)},
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("The collection server exited. See server.log.")
                if (home / "admin-password.txt").exists():
                    try:
                        if bank.get("/openapi.json").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                time.sleep(0.2)
            admin = admin_headers(bank, home)
            recipient, _ = fresh_holder(bank, admin)
            manifest = {}
            for name, repeats, seed in [
                ("train", 2, 104729),
                ("validation", 1, 200017),
            ]:
                ids = collect_fold(bank, admin, recipient, repeats, seed)
                print(
                    f"{name}: {len(ids)} sessions finished. Observing the full forecast horizon.",
                    flush=True,
                )
                time.sleep(61)
                bank.get("/openapi.json").raise_for_status()
                manifest[name] = {"accounts": ids, "through": time.time()}
                (home / "cohorts.json").write_text(json.dumps(manifest, indent=2))
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
