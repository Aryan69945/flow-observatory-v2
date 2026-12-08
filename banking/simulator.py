"""Bounded localhost banking clients. Labels are evaluator-side only."""

import argparse
import concurrent.futures
import random
import secrets
import statistics
import time
from pathlib import Path
from uuid import uuid4

import httpx


def run(
    client,
    password,
    users=8,
    flagged=3,
    steps=30,
    concurrency=2,
    seed=42,
    pause=0.0,
    pattern="cluster",
):
    if not (
        2 <= users <= 96
        and 0 <= flagged <= users
        and 1 <= steps <= 120
        and 1 <= concurrency <= 8
    ):
        raise ValueError("Use 2–96 users, up to 120 actions each and 1–8 workers")

    def login(name, pwd):
        r = client.post("/v1/login", json={"name": name, "password": pwd})
        r.raise_for_status()
        return {"Authorization": "Bearer " + r.json()["token"]}

    admin = login("admin", password)
    accounts = []
    for _ in range(users):
        name, pwd = "member-" + uuid4().hex[:12], secrets.token_urlsafe(16)
        r = client.post(
            "/v1/accounts", headers=admin, json={"name": name, "password": pwd}
        )
        r.raise_for_status()
        accounts.append((r.json()["id"], login(name, pwd)))
    assignments = set(random.Random(seed).sample(range(users), flagged))

    def session(i):
        rng = random.Random(seed * 10000 + i)
        uid, headers = accounts[i]
        other = accounts[(i + 1) % users][0]
        first = rng.randrange(max(1, steps // 4), max(2, 2 * steps // 3))
        rows = []
        clock = 0
        for k in range(steps):
            # Case labels describe intent. Ordinary users can make the same denied request.
            if pattern == "single":
                violation = i in assignments and k == first
            elif pattern == "intermittent":
                violation = i in assignments and k in (first, first + 3, first + 7)
            else:
                violation = (
                    i in assignments and first <= k < first + 8 and rng.random() < 0.78
                )
            roll = rng.random()
            url = "/v1/ledger"
            payload = None
            if violation or roll < 0.035:
                url = f"/v1/accounts/{other}"
            elif roll < 0.37:
                url = f"/v1/accounts/{uid}"
            elif roll < 0.58:
                url = "/v1/transfers"
                payload = {
                    "recipient": other,
                    "cents": rng.randrange(1, 90),
                    "request_id": uuid4().hex,
                }
            start = time.perf_counter()
            r = client.request(
                "POST" if payload else "GET", url, headers=headers, json=payload
            )
            latency = 1000 * (time.perf_counter() - start)
            if r.status_code not in (200, 403):
                raise RuntimeError(f"Unexpected bank response {r.status_code}")
            clock += rng.randint(18, 52)
            rows.append(
                dict(
                    actor=f"account-{uid}",
                    index=k,
                    malicious=int(violation),
                    seconds=clock,
                    latency_ms=latency,
                )
            )
            if pause:
                time.sleep(pause)
        return rows

    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        return [row for group in pool.map(session, range(users)) for row in group]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k, v in dict(users=6, flagged=2, steps=24, concurrency=2, seed=42).items():
        p.add_argument("--" + k, type=int, default=v)
    p.add_argument("--pause", type=float, default=0.5)
    p.add_argument(
        "--pattern", choices=("cluster", "single", "intermittent"), default="cluster"
    )
    args = p.parse_args()
    with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False) as c:
        rows = run(
            c, Path("data/banking/admin-password.txt").read_text().strip(), **vars(args)
        )
    print(
        f"{len(rows)} actions; {sum(x['malicious'] for x in rows)} scripted violations; median HTTP latency {statistics.median(x['latency_ms'] for x in rows):.1f} ms"
    )
