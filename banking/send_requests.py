"""External, bounded HTTP client for Juniper Bank on this computer."""

import argparse
from http.client import HTTPConnection
from pathlib import Path
import httpx
import json
import time
from uuid import uuid4


def demo_session(mistype=False):
    path = Path(__file__).resolve().parents[1] / "data/banking/demo-logins.json"
    if not path.exists():
        from banking.demo_accounts import main as provision

        provision()
    accounts = json.loads(path.read_text(encoding="utf8"))
    name = "juniper-alice"
    with httpx.Client(
        base_url="http://127.0.0.1:8011", trust_env=False, timeout=4
    ) as bank:
        if mistype:
            first = bank.post("/v1/login", json={"name": name, "password": accounts[name]["password"] + "x"})
            if first.status_code != 401:
                raise ValueError("Expected one rejected demo sign-in.")
            print("Sign-in rejected. Retrying with the corrected password.", flush=True)
            time.sleep(2)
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


def network_sample(monitor):
    response = monitor.get("/bank-monitor/status")
    response.raise_for_status()
    network = response.json()["network"]
    if network.get("error"):
        raise ValueError(network["error"])
    score = next((row["score"] for row in network["outlook"] if row["minute"] == 1), None)
    issued = network["issued"]
    if score is None or issued is None or not 0 <= time.time() - issued < 60:
        return None
    return issued, score, network["flows"]


def account_session():
    # One ordinary keep-alive client. All banking operations after login are reads.
    with httpx.Client(base_url="http://127.0.0.1:8012", trust_env=False, timeout=4) as monitor:
        sample = network_sample(monitor)
        if sample is None:
            raise ValueError("Wait for the dashboard's first current forecast after ten complete capture minutes.")
        _, baseline, flows_before = sample
        print(f"Before session: +1 minute risk {baseline:.3f}", flush=True)
        token, own_id, _ = demo_session()
        with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False, timeout=4,
                          headers={"Authorization": "Bearer " + token}) as bank:
            for i in range(12):
                path = "/v1/ledger" if i % 2 else f"/v1/accounts/{own_id}"
                response = bank.get(path)
                response.raise_for_status()
                print(f"{i + 1}  GET {path}", flush=True)
                if i < 11:
                    time.sleep(2)
        ended = time.time()
        deadline = time.monotonic() + 70
        print("Session closed. Waiting for the next completed-minute forecast...", flush=True)
        while time.monotonic() < deadline:
            time.sleep(1)
            sample = network_sample(monitor)
            if sample is not None and sample[0] > ended:
                _, score, flows = sample
                print(f"After session: +1 minute risk {score:.3f} (change {score-baseline:+.3f}).")
                print(f"Completed classified flows on the bank port during the observation: {flows-flows_before}.")
                return
        raise ValueError("The monitor did not issue a fresh forecast within 70 seconds.")


def branch_browsing():
    """Sample three live minute boundaries during ordinary sequential visits."""
    with (
        httpx.Client(base_url="http://127.0.0.1:8012", trust_env=False, timeout=4) as monitor,
        httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False, timeout=4) as bank,
    ):
        baseline = network_sample(monitor)
        if baseline is None:
            raise ValueError("Wait for a current network forecast before starting.")
        last_issue, initial_score, initial_flows = baseline
        print(f"Before browsing: {initial_score:.3f}", flush=True)
        next_visit = time.monotonic()
        deadline = next_visit + 195
        scores = []
        visits = 0
        while len(scores) < 3 and time.monotonic() < deadline:
            if time.monotonic() >= next_visit:
                bank.get("/").raise_for_status()
                bank.post("/v1/demo/check-reference", json={"reference": "INV-101"}).raise_for_status()
                visits += 1
                next_visit = time.monotonic() + 8
            sample = network_sample(monitor)
            if sample and sample[0] > last_issue:
                last_issue, score, flows = sample
                scores.append(score)
                stamp = time.strftime("%H:%M:%S", time.localtime(last_issue))
                print(f"{stamp}  +1 minute score {score:.3f} | {visits} visits | "
                      f"{flows-initial_flows} newly classified flows on the bank port", flush=True)
            time.sleep(1)
        if len(scores) < 3:
            raise ValueError("Three fresh forecasts were not available within the observation period.")
        print(f"Observed peak {max(scores):.3f}; final score {scores[-1]:.3f}.")


def homepage_round():
    """Read the local bank landing page over 45 seconds of a complete capture minute."""
    with httpx.Client(base_url="http://127.0.0.1:8012", trust_env=False, timeout=4) as monitor:
        before = network_sample(monitor)
        if before is None:
            raise ValueError("Wait for a current network forecast, then try again.")
        print("Waiting for the next complete capture minute to start...", flush=True)
        time.sleep(max(0, before[0] + 61 - time.time()))
        start = network_sample(monitor)
        if start is None or start[0] <= before[0]:
            raise ValueError("A new network forecast was unavailable at the start of the run.")
        print(f"Baseline +1 minute score: {start[1]:.3f}", flush=True)
        with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False, timeout=4,
                          headers={"Connection": "close"}) as bank:
            for i in range(45):
                bank.get("/").raise_for_status()
                if i < 44:
                    time.sleep(1)
        ended = time.time()
        print("45 homepage reads succeeded. Waiting for the completed-minute forecast...", flush=True)
        deadline = time.monotonic() + 70
        while time.monotonic() < deadline:
            after = network_sample(monitor)
            if after and after[0] > ended:
                print(f"Live +1 minute score: {after[1]:.3f} (change {after[1]-start[1]:+.3f}).")
                print(f"New classified flows on the bank port: {after[2]-start[2]}.")
                return
            time.sleep(1)
        raise ValueError("No fresh forecast arrived after the reads.")


def run(case):
    if case == "sign-in-typo":
        demo_session(mistype=True)
        print("Signed in successfully.")
        return
    if case in ("early-warning", "early-warning-control", "early-warning-recovery"):
        from banking.check_early_warning import run as check_warning
        return check_warning(case)
    if case == "friday-window":
        return friday_window()
    if case == "homepage-round":
        return homepage_round()
    if case == "branch-browsing":
        return branch_browsing()
    if case == "account-session":
        return account_session()
    identity = "invalid-demo-" + uuid4().hex
    count, delay = {
        "normal": (6, 0.8),
        "account-denied": (6, 0.8),
        "busy-normal": (48, 0.4),
        "brute-force": (55, 0.5),
        "failed-signup": (55, 0.5),
        "ddos": (55, 0.5),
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
        elif case == "brute-force":
            path, payload = (
                "/v1/login",
                {"name": identity, "password": "same-invalid-fixture"},
            )
        elif case == "ddos":
            method, path, payload = "GET", "/v1/demo/statement-preview", None
        elif case == "failed-signup":
            path, payload = "/v1/demo/signup-preview", {"name": "", "password": "demo-form-fixture"}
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
            if response.status >= 500:
                raise ValueError(f"The bank could not process {method} {path}.")
            if case == "failed-signup" and response.status != 422:
                raise ValueError("The sign-up preview did not return the expected validation error.")
            print(f"{i + 1}  {method} {path}", flush=True)
        finally:
            conn.close()
        if i + 1 < count:
            time.sleep(delay)
    print(f"Sent {count} requests.")


def friday_window():
    """Downsample the CSV's ten flow counts to a paced, local balance-reading session."""
    # Counts grouped by completed minute, July 7 15:59 through 16:08 inclusive.
    # Source: CICIDS2017-Friday-afternoon-unlabeled.csv
    # SHA-256: c8612e148b0b372bf3e7fb37b1fbe34b51d71d2e4a170ee13c18b8cc7e80a54d
    counts = (9766, 9579, 9525, 9132, 9359, 8422, 8785, 8125, 8539, 8118)
    reads_per_minute = [round(count / 500) for count in counts]
    with httpx.Client(base_url="http://127.0.0.1:8012", trust_env=False, timeout=4) as monitor:
        if network_sample(monitor) is None:
            raise ValueError("Wait for a current network forecast before starting.")
        token, own_id, _ = demo_session()
        boundary = (int(time.time()) // 60 + 1) * 60

        def forecast_at(stamp):
            time.sleep(max(0, stamp - time.time()))
            for _ in range(8):
                sample = network_sample(monitor)
                if sample and sample[0] == stamp:
                    return sample
                time.sleep(0.5)
            raise ValueError("Missing live forecast for a scheduled minute.")

        print("Waiting for the minute boundary. The live observation takes ten minutes.", flush=True)
        _, baseline, initial_flows = forecast_at(boundary)
        print(f"Baseline +1 minute score {baseline:.4f}", flush=True)
        scores = []
        with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False, timeout=4,
                          headers={"Authorization": "Bearer " + token, "Connection": "close"}) as bank:
            for minute, count in enumerate(reads_per_minute, start=1):
                for index in range(count):
                    due = boundary + 5 + index * 50 / count
                    time.sleep(max(0, due - time.time()))
                    if time.time() > due + 2:
                        raise ValueError("Read schedule interrupted. Stopping without catching up.")
                    bank.get(f"/v1/accounts/{own_id}").raise_for_status()
                boundary += 60
                _, score, flows = forecast_at(boundary)
                scores.append(score)
                print(f"Minute {minute:2}: {count} successful reads | "
                      f"live +1 minute score {score:.4f}", flush=True)
        print(f"Peak {max(scores):.4f} | final {scores[-1]:.4f} | "
              f"{flows - initial_flows} newly classified flows across the bank port.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case",
        choices=[
            "sign-in-typo",
            "early-warning",
            "early-warning-control",
            "early-warning-recovery",
            "friday-window",
            "homepage-round",
            "branch-browsing",
            "account-session",
            "account-denied",
            "normal",
            "busy-normal",
            "brute-force",
            "failed-signup",
            "ddos",
            "web",
        ],
    )
    try:
        run(parser.parse_args().case)
    except httpx.HTTPStatusError as exc:
        parser.exit(1, f"Scenario stopped. The service could not fulfill {exc.request.method} {exc.request.url.path}.\n")
    except (ValueError, httpx.HTTPError) as exc:
        parser.exit(1, f"Scenario stopped: {exc}\n")
