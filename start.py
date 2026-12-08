"""Start both local development servers. Run with the project's virtual environment."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    node = shutil.which("node") or Path(sys.base_prefix).parent / "node/bin/node.exe"
    children = []
    try:
        for command in ([sys.executable, "-m", "uvicorn", "backend:app", "--port", "8000"],
                        [str(node), "node_modules/vite/bin/vite.js"]):
            children.append(subprocess.Popen(command))
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        return next(child.returncode for child in children if child.returncode is not None)
    except KeyboardInterrupt:
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait()


if __name__ == "__main__":
    sys.exit(main())
