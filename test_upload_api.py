import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect, Request

import upload_api as api
from backend import app
from upload_engine import FEATURES


def test_library_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ROOT", tmp_path)
    with TestClient(app) as client:
        path = "/api/datasets"

        def put(name, data):
            return client.post(path, params={"name": name}, content=data)

        assert put("bad.pdf", b"abc").status_code == 415
        assert put("empty.csv", b"").status_code == 422
        assert put("broken.parquet", b"CSV data").status_code == 422
        assert (
            client.post(
                path + "?name=x.csv", headers={"content-length": str(api.LIMIT + 1)}
            ).status_code
            == 413
        )
        assert (
            client.post(
                path + "?name=x.csv", headers={"origin": "https://example.org"}
            ).status_code
            == 403
        )
        a = (
            put("../outside.csv", b"minute,label\n2020-01-01,attack\n")
            .raise_for_status()
            .json()
        )
        assert a["compatibility"]["classification"]
        src = a["id"]
        assert not (tmp_path.parent / "outside.csv").exists()
        n = 100001
        b = (
            put(
                "flows.csv",
                (",".join(FEATURES) + "\n" + "10,1,0,0,0,1,0,80,6\n" * n).encode(),
            )
            .raise_for_status()
            .json()
        )
        assert b["duplicates"] == n - 1
        d = path + "/" + b["id"]
        jpath = d + "/analyses"
        assert client.post(jpath, json={"modes": ["classification"]}).status_code == 422
        cfg = b["config"]
        cfg["confirmed"] = True
        assert client.put(d + "/profile", json=cfg).is_success
        job = (
            client.post(jpath, json={"modes": ["classification"]})
            .raise_for_status()
            .json()
        )
        j = jpath + "/" + job["id"]
        assert client.delete(d).status_code == 409
        for _ in range(180):
            status = client.get(j).json()
            if status["state"] != "running":
                break
            time.sleep(0.5)
        assert status["state"] == "complete", status
        assert client.get(j + "/flows?offset=100000").json()[0]["source_row"] == n
        assert client.get(j + "/forecasts").status_code == 404
        assert (
            client.get(path + "/" + src + "/analyses/" + job["id"]).status_code == 404
        )
    with TestClient(app) as client:
        assert len(client.get(path).json()) == 2
        assert sum(client.get(j + "/analytics").json()["classes"].values()) == n
        for key in [b["id"], src]:
            assert client.delete(path + "/" + key).is_success
            assert not (tmp_path / key).exists()
        assert client.get(j).status_code == 404


def test_disconnect_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ROOT", tmp_path)
    api.init()
    events = iter(
        [
            {"type": "http.request", "body": b"a\n", "more_body": True},
            {"type": "http.disconnect"},
        ]
    )

    async def receive():
        return next(events)

    request = Request({"type": "http", "headers": []}, receive)
    with pytest.raises(ClientDisconnect):
        asyncio.run(api.upload(request, "test.csv"))
    assert not api.listing() and not api.gate.locked()
    assert not any(p.is_dir() for p in tmp_path.iterdir())
