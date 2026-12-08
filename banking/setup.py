"""One-time local setup. Fetch the pinned encoder, then build isolated training fixtures."""

import hashlib
import subprocess
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/google/bert_uncased_L-2_H-128_A-2/resolve/30b0a37ccaaa32f332884b96992754e246e48c5f/"
FILES = {
    "config.json": "508e1f01aae55d73355cbdd82609be2f43ba5a0d3428837adbe56cf8391f8b39",
    "model.safetensors": "7fb69ad9f6866d8983183c930e33828f326470bf6ad8bbb2ad4ed957a92e9414",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}
home = Path("data/banking")
if __name__ == "__main__":
    folder = home / "encoder"
    folder.mkdir(parents=True, exist_ok=True)
    for name, checksum in FILES.items():
        path = folder / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == checksum:
            continue
        tmp = path.with_suffix(".download")
        urllib.request.urlretrieve(BASE + name, tmp)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != checksum:
            raise ValueError(name + " failed integrity check")
        tmp.replace(path)
    if not all(
        (home / n).exists() for n in ("heads.joblib", "temporal.pt", "evaluation.json")
    ):
        for split in ("train", "validation", "test"):
            subprocess.run([sys.executable, "-m", "banking.dataset", split], check=True)
        subprocess.run([sys.executable, "-m", "banking.train"], check=True)

    world = home / "network-world"
    if not all((world / name).exists() for name in ("world.pt","report.json")) and all(
        Path("data", name).exists() for name in ("minutes.parquet","flows.parquet")
    ):
        subprocess.run([sys.executable,"-m","banking.train_network"],check=True)
