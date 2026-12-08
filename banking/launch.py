"""Start local banking, monitoring and dashboard services. Reuse healthy instances."""

import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx


def main():
    py = sys.executable
    node = shutil.which("node") or str(
        Path(sys.base_prefix).parent / "node/bin/node.exe"
    )
    jobs = [
        (
            8011,
            "/openapi.json",
            [py, "-m", "uvicorn", "banking.app:app", "--port", "8011"],
        ),
        (
            8012,
            "/bank-monitor/status",
            [py, "-m", "uvicorn", "banking.monitor:app", "--port", "8012"],
        ),
        (8000, "/openapi.json", [py, "-m", "uvicorn", "backend:app", "--port", "8000"]),
        (5173, "/", [node, "node_modules/vite/bin/vite.js"]),
    ]
    children = []
    subprocess.run([py, "-m", "banking.setup"], check=True)
    try:
        for port, path, cmd in jobs:
            try:
                if httpx.get(f"http://127.0.0.1:{port}{path}", timeout=3).is_success:
                    continue
            except httpx.HTTPError:
                pass
            children.append(subprocess.Popen(cmd))
        print(
            "Bank http://127.0.0.1:8011   Observatory http://127.0.0.1:5173 (Banking API)"
        )
        while children and all(child.poll() is None for child in children):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait()


if __name__ == "__main__":
    main()
