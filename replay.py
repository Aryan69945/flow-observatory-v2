import asyncio
import json
from collections import deque
from functools import lru_cache

import duckdb
import joblib
import numpy as np
import pandas as pd
import torch
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from forecast import HORIZON, SIGNALS, WINDOW, TemporalModel, predict, scale
from prepare import FEATURES
from train import OUT

router = APIRouter()


@router.get("/api/results")
def results():
    if not (OUT / "report.json").exists():
        raise HTTPException(503, "Training checkpoint unavailable")
    report = json.loads((OUT / "report.json").read_text())
    comparison = OUT.parent / "validation" / "report.json"
    if comparison.exists():
        report["validation"] = json.loads(comparison.read_text())
    return report


@lru_cache(maxsize=1)
def resources():
    report = results()
    name = report["selected"]
    if name == "LSTM":
        model = TemporalModel()
        model.load_state_dict(
            torch.load(OUT / "LSTM.pt", map_location="cpu", weights_only=True)
        )
        model.eval()
    else:
        model = joblib.load(OUT / (name + ".pkl"))
        if name == "Random forest":
            # Fixed tree accumulation order preserves tied risk ranks across batch sizes.
            model.n_jobs = 1
    return (
        model,
        joblib.load(OUT / "scaler.pkl"),
        joblib.load(OUT / "detector.pkl"),
        report["models"][name]["threshold"],
    )


def events(start=0):
    model, scaler, detector, threshold = resources()
    minutes = pd.read_parquet("data/minutes.parquet").loc["2017-07-07"]
    history = deque(maxlen=WINDOW)
    if not 0 <= start <= len(minutes):
        raise ValueError("Replay position is outside the recording")
    for _, prior in minutes.iloc[max(0, start-WINDOW+1):start].iterrows():
        history.append(prior[SIGNALS].to_numpy(dtype=np.float32))
    db = duckdb.connect()
    try:
        for index in range(start, len(minutes)):
            time = minutes.index[index]
            row = minutes.iloc[index]
            history.append(row[SIGNALS].to_numpy(dtype=np.float32))
            risk = None
            if len(history) == WINDOW and index + HORIZON < len(minutes):
                risk = float(predict(model, scale(np.array([history]), scaler))[0])
            flows = db.execute(
                "select * exclude(label) from 'data/flows.parquet' where minute = ?",
                [time],
            ).df()
            labels = detector.predict(flows[FEATURES]) if len(flows) else []
            classes = pd.Series(labels, dtype=str).value_counts().to_dict()
            alerts = len(labels) - classes.get("BENIGN", 0)
            techniques = set()
            for label in classes:
                if label in ("FTP-Patator", "SSH-Patator"):
                    techniques.add("T1110")
                if label in (
                    "DoS Hulk",
                    "DoS GoldenEye",
                    "DoS slowloris",
                    "DoS Slowhttptest",
                ):
                    techniques.add("T1499")
            yield dict(
                index=index,
                total=len(minutes),
                observed=("No labeled attack" if not row.attack else
                          "Active at capture start" if index == 0 else
                          "Continuing activity" if minutes.iloc[index-1].attack else "New positive interval"),
                time=time.isoformat(),
                target=(time + pd.Timedelta(minutes=HORIZON)).isoformat(),
                flows=len(labels),
                classes=classes,
                alerts=alerts,
                risk=risk,
                level="Elevated"
                if risk is not None and risk >= threshold
                else "Monitoring"
                if risk is not None
                else "Outside capture" if index + HORIZON >= len(minutes) else "Warming up",
                techniques=sorted(techniques),
            )
    finally:
        db.close()


@router.websocket("/api/replay")
async def replay(socket: WebSocket):
    await socket.accept()
    try:
        start = int(socket.query_params.get("start", "0"))
        speed = int(socket.query_params.get("speed", "1"))
        if speed not in (1, 8):
            raise ValueError
    except ValueError:
        await socket.close(code=1008, reason="Invalid replay settings")
        return
    stream = events(start)
    try:
        while True:
            event = await asyncio.to_thread(next, stream, None)
            if event is None:
                await socket.send_json({"complete": True})
                await socket.close()
                break
            await socket.send_json(event)
            await asyncio.sleep(0.35 / speed)
    except ValueError:
        await socket.close(code=1008, reason="Invalid replay position")
    except (FileNotFoundError, HTTPException, duckdb.Error, OSError):
        await socket.send_json({"error": "Replay checkpoint unavailable"})
    except WebSocketDisconnect:
        pass
    finally:
        stream.close()


