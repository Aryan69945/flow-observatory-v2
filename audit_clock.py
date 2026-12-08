"""Audit source clock order and independently reconstruct model signals."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from forecast import SIGNALS
from prepare import FEATURES


def run():
    out = {}
    for file in sorted(Path("data/csv").glob("*.csv")):
        series = pd.read_csv(
            file, encoding="latin1", dtype=str, low_memory=False, usecols=[" Timestamp"]
        )[" Timestamp"].str.strip()
        raw = pd.to_datetime(series, format="mixed", dayfirst=True, errors="coerce")
        clock = raw + pd.to_timedelta((raw.dt.hour < 8).astype(int) * 12, unit="h")
        out[file.name] = dict(
            start=str(clock.min()),
            end=str(clock.max()),
            unparseable=int(raw.isna().sum()),
            afternoon_adjustments=int((raw.dt.hour < 8).sum()),
            backward_steps=int((clock.diff() < pd.Timedelta(0)).sum()),
            minute_precision=int(series.str.count(":").eq(1).sum()),
        )
    frame = pd.read_parquet("data/minutes.parquet")
    with duckdb.connect() as db:
        fields = [f'sum("{name}")' for name in FEATURES[1:7]]
        query = (
            "select minute,count(*),"
            + ",".join(fields)
            + ',avg("Flow Duration") from read_parquet(?) group by minute order by minute'
        )
        agg = db.execute(query, ["data/flows.parquet"]).df().set_index("minute")
        agg.columns = SIGNALS
        assert agg.index.difference(frame.index).empty
        np.testing.assert_allclose(
            frame[SIGNALS], agg.reindex(frame.index, fill_value=0)
        )
    Path("data/validation/clock.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    run()
