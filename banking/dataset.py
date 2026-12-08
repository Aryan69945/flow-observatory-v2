"""Build each split through an independent, real FastAPI/SQLite bank."""

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from banking.simulator import run


def main(split):
    spec = {"train": (48, 21, 17), "validation": (24, 10, 57), "test": (28, 12, 98)}[
        split
    ]
    with tempfile.TemporaryDirectory() as td:
        os.environ["BANK_HOME"] = td
        from banking.app import app, engine

        with TestClient(app) as c:
            annotations = run(
                c,
                Path(td, "admin-password.txt").read_text().strip(),
                spec[0],
                spec[1],
                40,
                3,
                spec[2],
            )
        with sqlite3.connect(Path(td, "bank.sqlite")) as con:
            events = con.execute(
                "select actor,document,status from events order by id"
            ).fetchall()
        con.close()
        engine.dispose()
        groups = {}
        for actor, doc, status in events:
            d = json.loads(doc)
            if actor != "account-1" and d["route"] != "/v1/login":
                groups.setdefault(actor, []).append((d, status))
        for row in annotations:
            row["doc"], row["status"] = groups[row["actor"]][row["index"]]
        assert len(annotations) == sum(map(len, groups.values()))
        Path("data/banking", split + ".json").write_text(json.dumps(annotations))


if __name__ == "__main__":
    main(sys.argv[1])
