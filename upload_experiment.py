"""Fixed feature ablation, distinct from deployed inference. No deployment writes."""

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import f1_score
from validate import GRID, score, summary
from replay import resources
from forecast import sequences, scale, predict
from prepare import FEATURES


def flow_features(x):
    a = x[FEATURES].to_numpy(float)
    return np.column_stack(
        [
            a,
            np.log1p(a[:, 3]) - np.log1p(a[:, 4]),
            np.log1p(a[:, 1]) - np.log1p(a[:, 2]),
            (a[:, 3] + a[:, 4]) / (1 + a[:, 1] + a[:, 2]),
        ]
    )


def temporal(x):
    a = x.astype(float)
    b = np.log1p(a)
    ratios = np.stack(
        [
            b[:, :, 3] - b[:, :, 4],
            b[:, :, 1] - b[:, :, 2],
            np.log1p((a[:, :, 1] + a[:, :, 2]) / (1 + a[:, :, 0])),
            np.log1p((a[:, :, 3] + a[:, :, 4]) / (1 + a[:, :, 0])),
            a[:, :, 5] / (1 + a[:, :, 0]),
            a[:, :, 6] / (1 + a[:, :, 0]),
        ],
        axis=-1,
    )
    return np.column_stack(
        [summary(x), ratios[:, -1], ratios.mean(1), b.std(1), b[:, -1] - b[:, -2]]
    )


def main():
    db = duckdb.connect()
    db.execute("create view flows as select * from 'data/flows.parquet'")
    train = db.sql(
        """select * from flows where minute<'2017-07-06' qualify row_number() over(partition by label order by hash(minute,"Flow Duration","Destination Port","Total Fwd Packets"))<=25000"""
    ).df()
    m = RandomForestClassifier(
        n_estimators=70, max_depth=18, n_jobs=3, random_state=17
    ).fit(flow_features(train), train.label)
    forest, scaler, detector, cutoff = resources()
    frame = pd.read_parquet("data/minutes.parquet")
    days = [sequences(g) for _, g in frame.groupby(frame.index.date)]
    x, y = map(np.concatenate, zip(*days[:3]))
    lr = make_pipeline(
        StandardScaler(),
        LogisticRegression(class_weight="balanced", max_iter=1000, random_state=17),
    ).fit(temporal(x), y)
    result = {}
    for idx, day in [(3, "validation"), (4, "test")]:
        f = db.execute(
            "select * from flows where cast(minute as date)=?", [f"2017-07-0{idx + 3}"]
        ).df()
        yy = (f.label != "BENIGN").to_numpy()
        for name, model, features, n in [
            ("Original detector", detector, f[FEATURES], 9),
            ("Ratio detector", m, flow_features(f), 12),
        ]:
            # Collapse the actual multiclass decision to attack/benign. Rank with summed attack mass.
            p = model.predict_proba(features)
            benign = list(model.classes_).index("BENIGN")
            ranks = 1 - p[:, benign]
            decisions = p.argmax(1) != benign
            metric = score(yy, decisions.astype(float), 0.5)
            ranking = score(yy, ranks, 0.5)
            metric.update(ap=ranking["ap"], auc=ranking["auc"])
            result.setdefault(name, {"features": n})[day] = metric
        xx, yy = days[idx]
        for name, p, n in [
            ("Original forecast", predict(forest, scale(xx, scaler)), 80),
            (
                "Ratio trend forecast",
                lr.predict_proba(temporal(xx))[:, 1],
                temporal(xx).shape[1],
            ),
        ]:
            r = result.setdefault(name, {"features": n})
            if day == "validation":
                r["threshold"] = (
                    cutoff
                    if name == "Original forecast"
                    else float(
                        max(GRID, key=lambda t: f1_score(yy, p >= t, zero_division=0))
                    )
                )
            r[day] = score(yy, p, r["threshold"])
        Path("upload_experiment_results.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
