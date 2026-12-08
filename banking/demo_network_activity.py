"""Send a fixed set of ordinary localhost reads and observe the real model update."""
import http.client
import time
import httpx

STATUS = "http://127.0.0.1:8012/bank-monitor/status"


def snapshot(client):
    response = client.get(STATUS)
    response.raise_for_status()
    network = response.json()["network"]
    if network.get("error"):
        raise RuntimeError(network["error"])
    return network


def main():
    with httpx.Client(trust_env=False, timeout=5) as client:
        before = snapshot(client)
        if len(before["outlook"]) != 5:
            raise SystemExit("Wait for 10 observed minutes in Banking API, then run again.")
        print("Waiting for a fresh capture minute…", flush=True)
        deadline = time.monotonic() + 75
        while time.time() % 60 > 4 or before["issued"] != int(time.time()//60)*60:
            if time.monotonic() > deadline:
                raise RuntimeError("The live forecast did not advance")
            time.sleep(.3)
            before = snapshot(client)
        # One closed TCP connection per HTTP read, always bound to the local demo.
        for _ in range(48):
            connection = http.client.HTTPConnection("127.0.0.1", 8011, timeout=3)
            try:
                connection.request("GET", "/", headers={"Connection":"close"})
                response = connection.getresponse()
                response.read()
                if response.status != 200:
                    raise RuntimeError(f"Bank returned HTTP {response.status}")
            finally:
                connection.close()
            time.sleep(.4)
        print("48 bank homepage reads completed. Waiting for the new outlook.", flush=True)
        for _ in range(90):
            after = snapshot(client)
            if after["issued"] and after["issued"] > before["issued"]:
                print("Captured packet increase:", after["packets"]-before["packets"])
                print("Classified flow increase:", after["flows"]-before["flows"])
                for old,new in zip(before["outlook"],after["outlook"]):
                    print(f"+{new['minute']} min: {old['score']:.4f} -> {new['score']:.4f}")
                return
            time.sleep(1)
        raise RuntimeError("No new forecast was issued")


if __name__ == "__main__":
    main()
