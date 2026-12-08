"""External, bounded HTTP client for Juniper Bank on this computer."""

import argparse
from collections import Counter
from http.client import HTTPConnection
from pathlib import Path
import httpx
import json
import time
from uuid import uuid4


def demo_session():
    path = Path(__file__).resolve().parents[1] / "data/banking/demo-logins.json"
    if not path.exists():
        from banking.demo_accounts import main as provision

        provision()
    accounts = json.loads(path.read_text(encoding="utf8"))
    name = "juniper-alice"
    with httpx.Client(
        base_url="http://127.0.0.1:8011", trust_env=False, timeout=4
    ) as bank:
        login = bank.post(
            "/v1/login", json={"name": name, "password": accounts[name]["password"]}
        )
        login.raise_for_status()
        session = login.json()
    return (
        session["token"],
        session["account"]["id"],
        accounts["juniper-bob"]["account_id"],
    )


def run(case):
    results = Counter()
    identity = "invalid-demo-" + uuid4().hex
    count, delay = {
        "normal": (6, 0.8),
        "account-denied": (6, 0.8),
        "busy-normal": (48, 0.4),
        "failed-login": (8, 0.7),
        "capacity": (12, 0.4),
        "web": (9, 0.6),
    }[case]
    headers = {"Content-Type": "application/json", "Connection": "close"}
    if case in ("normal", "busy-normal", "account-denied"):
        token, own_id, other_demo_id = demo_session()
        headers["Authorization"] = "Bearer " + token
    for i in range(count):
        method, path, payload = (
            "POST",
            "/v1/demo/check-reference",
            {"reference": "INV-101"},
        )
        if case in ("normal", "busy-normal"):
            method, path, payload = (
                "GET",
                ("/v1/ledger" if i % 2 else f"/v1/accounts/{own_id}"),
                None,
            )
        elif case == "account-denied":
            method, path, payload = "GET", f"/v1/accounts/{other_demo_id}", None
        elif case == "failed-login":
            path, payload = (
                "/v1/login",
                {"name": identity, "password": "same-invalid-fixture"},
            )
        elif case == "capacity":
            method, path, payload = "GET", "/v1/demo/statement-preview", None
        elif case == "web":
            payload = {"reference": ["INV-101", "O'Neil", "<invoice>"][i % 3]}
        conn = HTTPConnection("127.0.0.1", 8011, timeout=4)
        try:
            conn.request(
                method,
                path,
                json.dumps(payload) if payload else None,
                headers,
            )
            response = conn.getresponse()
            response.read()
            results[response.status] += 1
            print(
                f"{i + 1:2}/{count}  {method} {path}  HTTP {response.status}",
                flush=True,
            )
        finally:
            conn.close()
        if i + 1 < count:
            time.sleep(delay)
    print("Responses:", dict(results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case",
        choices=[
            "account-denied",
            "normal",
            "busy-normal",
            "failed-login",
            "capacity",
            "web",
        ],
    )
    run(parser.parse_args().case)
