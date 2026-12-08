"""Exercise the running Vite proxy, API and entire recording without modifying artifacts."""
import json
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, roc_auc_score
from websockets.sync.client import connect
from websockets.exceptions import ConnectionClosedError


def check():
    base="http://127.0.0.1:5173"
    with httpx.Client(base_url=base,timeout=15) as client:
        assert client.get("/").is_success
        assert client.get("/api/health").json()["status"]=="ready"
        results=client.get("/api/results").raise_for_status().json()
        expected=json.loads(Path("data/models/report.json").read_text())
        assert results.pop("validation")==json.loads(Path("data/validation/report.json").read_text())
        assert results==expected
        assert client.post("/api/uploads",files={"file":("sample.txt",b"test")}).json()=={"bytes":4}
        assert client.post("/api/uploads").status_code==422
    url=base.replace("http","ws")+"/api/replay"
    with connect(url+"?start=-1") as bad:
        try:
            bad.recv(timeout=10)
            raise AssertionError("Invalid cursor accepted")
        except ConnectionClosedError as exc:
            assert exc.rcvd.code==1008
    friday=pd.read_parquet("data/minutes.parquet").loc["2017-07-07"]
    actual=[]
    # Disconnect twice including immediately before the first score, then resume.
    for start,stop in [(0,9),(9,31),(31,len(friday))]:
        with connect(f"{url}?start={start}&speed=8") as ws:
            for i in range(start,stop):
                v=json.loads(ws.recv(timeout=30))
                assert v["index"]==i and v["total"]==len(friday)
                assert pd.Timestamp(v["time"])==friday.index[i]
                assert v["flows"]==friday.Flows.iloc[i]==sum(v["classes"].values())
                assert v["alerts"]==v["flows"]-v["classes"].get("BENIGN",0)
                expected_interval=("No labeled attack" if not friday.attack.iloc[i] else
                    "Active at capture start" if i==0 else
                    "Continuing activity" if friday.attack.iloc[i-1] else "New positive interval")
                assert v["observed"]==expected_interval
                if 9<=i<len(friday)-5:
                    assert pd.Timestamp(v["target"])==friday.index[i+5]
                    actual.append(v["risk"])
                else:
                    assert v["risk"] is None
            if stop==len(friday):
                assert json.loads(ws.recv(timeout=10))=={"complete":True}
    model=expected["models"][expected["selected"]]
    truth=friday.attack.iloc[14:].to_numpy()
    assert confusion_matrix(truth,np.array(actual)>=model["threshold"]).tolist()==model["test"]["matrix"]
    assert np.isclose(roc_auc_score(truth,actual),model["test"]["auc"])
    with connect(url) as ws:
        assert json.loads(ws.recv(timeout=10))["index"]==0
    print(f"Verified {len(friday)} batches, {len(actual)} forecasts, two resumes, reset and original Friday metrics.")


if __name__=="__main__":
    check()
