from datetime import timedelta
import numpy as np
import pandas as pd
import pytest
from forecast import sequences, predict, scale
from replay import resources
from upload_engine import (
    FLOW,
    MINUTE,
    FEATURES,
    SIGNALS,
    CLOCK,
    SESSION,
    inspect_file,
    compatibility,
    run,
)


def inspect(tmp, frame, kind="csv"):
    tmp.mkdir(exist_ok=True)
    if kind == "csv":
        frame.to_csv(tmp / "source", index=False)
    else:
        frame.to_parquet(tmp / "source", index=False)
    return inspect_file(tmp, "." + kind)


def profile(fields, minute=False):
    m = {f: f for f in fields if f in SIGNALS + FEATURES}
    if "minute" in fields:
        m[CLOCK] = "minute"
    if "session" in fields:
        m[SESSION] = "session"
    return dict(
        profile=MINUTE if minute else FLOW,
        mapping=m,
        confirmed=True,
        coverage=True,
        duration_unit="us",
    )


def execute(tmp, frame, modes, kind="csv", batch=32):
    meta = inspect(tmp, frame, kind)
    cfg = profile(frame.columns, "Flows" in frame)
    assert all(not compatibility(meta, cfg)[k] for k in modes)
    out = tmp / "out"
    out.mkdir()
    return run(tmp, out, cfg, modes, meta, batch)


def test_friday_parity(tmp_path):
    frame = pd.read_parquet("data/minutes.parquet").loc["2017-07-07"]
    unlabeled = frame[SIGNALS].reset_index().sample(frac=1, random_state=17)
    summary = execute(tmp_path, unlabeled, ["forecasting"], "parquet")
    scores = pd.read_parquet(tmp_path / "out/forecasts.parquet")
    model, scaler, _, _ = resources()
    reference = predict(model, scale(sequences(frame)[0], scaler))
    assert summary["forecasts"] == 474
    np.testing.assert_allclose(
        scores.loc[scores.target_observed, "risk"], reference, rtol=0, atol=1e-12
    )
    assert (~scores.target_observed).sum() == 5


def test_flow_modes(tmp_path):
    frame = pd.DataFrame([[1000, 4, 2, 100, 20, 1, 1, 443, 6]] * 21, columns=FEATURES)
    frame.loc[3, "Protocol"] = 300
    meta = inspect(tmp_path, frame)
    cfg = profile(frame.columns)
    assert compatibility(meta, cfg)["forecasting"]
    assert compatibility(meta, {**cfg, "confirmed": False})["classification"]
    s = execute(tmp_path / "a", frame, ["classification"])
    assert s["excluded"] == 1
    f = pd.read_parquet(tmp_path / "a/out/flows.parquet")
    assert f.source_row.tolist() == list(range(1, 22))
    assert pd.isna(f.iloc[3].prediction)
    frame["minute"] = pd.date_range("2020-01-01", periods=21, freq="min")
    s = execute(tmp_path / "b", frame, ["classification", "forecasting"], batch=3)
    assert s["forecasts"] == 12
    assert pd.read_parquet(tmp_path / "b/out/flows.parquet").equals(f)


def test_intervals_sessions_and_prefix(tmp_path):
    frame = pd.DataFrame(np.ones((24, 8)), columns=SIGNALS)
    frame["minute"] = pd.date_range("2020-01-01", periods=24, freq="min")
    frame["session"] = "a"
    frame.loc[22:, "session"] = "b"
    frame = frame.drop(index=10)
    first = execute(tmp_path / "a", frame, ["forecasting"], batch=2)
    assert first["forecasts"] == 3
    frame.loc[frame.index >= 15, "Flows"] = 100
    execute(tmp_path / "b", frame, ["forecasting"], batch=11)
    a, b = [
        pd.read_parquet(tmp_path / f"{d}/out/forecasts.parquet") for d in ("a", "b")
    ]
    assert a.risk[0] == b.risk[0]
    assert (
        (pd.to_datetime(a.target) - pd.to_datetime(a.issue))
        .eq(timedelta(minutes=5))
        .all()
    )


@pytest.mark.parametrize("data", [b"", b"x,y\n1\n", b'x\n"unterminated', b"a,a\n1,2"])
def test_bad_csv(tmp_path, data):
    import csv

    (tmp_path / "source").write_bytes(data)
    with pytest.raises((ValueError, csv.Error)):
        inspect_file(tmp_path, ".csv")


def test_availability_and_unknown_clock(tmp_path):
    frame = pd.DataFrame([[50, 1, 0, 40, 0, 1, 0, 443, 6]] * 10, columns=FEATURES)
    frame["minute"] = pd.date_range("2020-01-01 10:00:31", periods=10, freq="min")
    meta = inspect(tmp_path, frame)
    cfg = profile(frame.columns)
    out = tmp_path / "out"
    out.mkdir()
    assert run(tmp_path, out, cfg, ["inspect"], meta)["unknown_clock_rows"] == 10
    cfg["clock_mode"] = "flow_available"
    assert run(tmp_path, out, cfg, ["inspect"], meta)["eligible_windows"] == 1
    run(tmp_path, out, cfg, ["forecasting"], meta)
    forecast = pd.read_parquet(out / "forecasts.parquet").iloc[0]
    assert forecast.issue == "2020-01-01T10:10:00" and not forecast.target_observed


def test_duplicate_aggregate_and_short_history(tmp_path):
    frame = pd.DataFrame(np.ones((11, 8)), columns=SIGNALS)
    frame["minute"] = pd.date_range("2020-01-01", periods=11, freq="min")
    frame.loc[5, "minute"] = frame.loc[4, "minute"]
    s = execute(tmp_path, frame, ["forecasting"])
    assert s["invalid_minutes"] == 1 and s["forecasts"] == 0
