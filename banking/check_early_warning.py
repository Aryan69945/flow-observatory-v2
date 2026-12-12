"""Prospective, bounded check against the two local demo bank services."""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx

from banking.collect_denial_sessions import (
    admin_headers,
    fresh_holder,
    rejected_payment,
)


def events(actor, since):
    path = Path(__file__).resolve().parents[1] / "data/banking/bank.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(
            "select id,started,status from events where actor=? and started>=? order by id",
            (actor, since),
        ).fetchall()


def forecast_for(monitor, actor, event):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        response = monitor.get("/bank-monitor/status")
        response.raise_for_status()
        forecast = response.json().get("denial")
        if forecast and forecast["actor"] == actor and forecast["event"] == event:
            return forecast
        time.sleep(0.15)
    raise ValueError("The live bank monitor did not score the expected request.")


def run(case="early-warning"):
    if case not in ("early-warning", "early-warning-control", "early-warning-recovery"):
        raise ValueError("Unknown prospective scenario")
    control = case != "early-warning"
    start = time.time()
    home = Path(__file__).resolve().parents[1] / "data/banking"
    # This existing fixture belongs to the demo bank. Only the built-in access check is exercised.
    if not (home / "demo-logins.json").exists():
        from banking.demo_accounts import main as provision

        provision()
    other = json.loads((home / "demo-logins.json").read_text())["juniper-bob"][
        "account_id"
    ]
    with (
        httpx.Client(
            base_url="http://127.0.0.1:8012", trust_env=False, timeout=4
        ) as monitor,
        httpx.Client(
            base_url="http://127.0.0.1:8011",
            trust_env=False,
            timeout=4,
        ) as bank,
    ):
        own, auth = fresh_holder(bank, admin_headers(bank, home))
        bank.headers.update(auth)
        actor = f"account-{own}"
        balance = f"/v1/accounts/{own}"
        for path in (balance, "/v1/ledger", balance, "/v1/ledger"):
            bank.get(path).raise_for_status()
            time.sleep(0.65)
        baseline = forecast_for(monitor, actor, events(actor, start)[-1][0])
        print(f"{actor} after normal browsing: {baseline['score']:.4f}", flush=True)
        checkpoints = [baseline]
        for path in (balance, "/v1/ledger", balance):
            time.sleep(1.8)
            if case == "early-warning-control":
                bank.get("/v1/ledger").raise_for_status()
            else:
                rejected_payment(bank, auth, own)
            bank.get(path).raise_for_status()
            checkpoints.append(
                forecast_for(monitor, actor, events(actor, start)[-1][0])
            )
            step = len(checkpoints) - 1
            label = (
                "ordinary read pair"
                if case == "early-warning-control"
                else "payment validation and own read"
            )
            print(f"Step {step} {label}: {checkpoints[-1]['score']:.4f}", flush=True)
        prefix = events(actor, start)
        if [status for _, _, status in prefix].count(422) != (
            0 if case == "early-warning-control" else 3
        ) or any(status not in (200, 422) for _, _, status in prefix):
            raise ValueError("Unexpected response in the precursor session.")
        before = checkpoints[-1]
        print(
            f"Before the final request: {before['score']:.4f}. Watch Banking API now.",
            flush=True,
        )
        time.sleep(10)
        final = bank.get(balance if control else f"/v1/accounts/{other}")
        expected = 200 if control else 403
        observed = events(actor, start)
        _, started, status = observed[-1]
        if (
            final.status_code != expected
            or status != expected
            or len(observed) != len(prefix) + 1
            or not before["issued"] < started <= before["expires"]
        ):
            raise ValueError(
                "The logged outcome or forecast timing did not match this run."
            )
        print(
            f"The bank {'approved' if control else 'denied'} the read {started - before['issued']:.2f}s after the forecast.",
            flush=True,
        )
        if control:
            time.sleep(max(0, before["expires"] - time.time()) + 0.3)
            if any(
                status == 403 and started <= before["expires"]
                for _, started, status in events(actor, start)
            ):
                raise ValueError(
                    "A denied request occurred during the control follow-up."
                )
            print(
                "Full 60-second control window finished without a denial.", flush=True
            )
        return {
            "baseline": baseline,
            "checkpoints": checkpoints,
            "forecast": before,
            "started": started,
            "status": status,
        }
