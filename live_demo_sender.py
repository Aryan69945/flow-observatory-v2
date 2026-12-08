"""Bounded HTTP demonstration. Run directly for same-laptop loopback traffic."""

import argparse
import ipaddress
import threading
import time
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 18765
PATHS = [
    "/demo",
    "/demo",
    "/demo/security-test",
    "/demo",
    "/demo/security-test",
    "/demo",
]


class Receiver(BaseHTTPRequestHandler):
    timeout = 3

    def do_GET(self):
        self.send_response(204 if self.path in PATHS else 404)
        self.end_headers()

    def log_message(self, *args):
        pass


def receive(server):
    end = time.monotonic() + 90
    server.timeout = 1
    while time.monotonic() < end and not server.finished.is_set():
        server.handle_request()


def send(host):
    for path in PATHS:
        with_connection = HTTPConnection(host, PORT, timeout=4)
        try:
            with_connection.request("GET", path)
            response = with_connection.getresponse()
            response.read()
            if response.status not in (200, 204):
                raise RuntimeError("Unexpected response from demo receiver")
        finally:
            with_connection.close()
        print(path, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["local", "receive", "send"], default="local", nargs="?"
    )
    parser.add_argument(
        "address",
        type=ipaddress.IPv4Address,
        default=ipaddress.IPv4Address("127.0.0.1"),
        nargs="?",
    )
    args = parser.parse_args()
    if not any(
        args.address in ipaddress.ip_network(n)
        for n in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        parser.error("Use loopback or a private LAN receiver")
    host = str(args.address)
    if args.mode == "send":
        send(host)
    else:
        if args.mode == "local":
            host = "127.0.0.1"
        with HTTPServer((host, PORT), Receiver) as server:
            server.finished = threading.Event()
            if args.mode == "receive":
                print(f"Listening on {host}:{PORT} for 90 seconds", flush=True)
                receive(server)
            else:
                thread = threading.Thread(target=receive, args=(server,), daemon=True)
                thread.start()
                try:
                    send(host)
                finally:
                    server.finished.set()
                    thread.join()
