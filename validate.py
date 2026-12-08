"""Run the fixed validation protocol. Original training artifacts are read-only."""

import hashlib
import json
from pathlib import Path

import duckdb
import joblib
import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from forecast import SIGNALS, WINDOW, HORIZON, TemporalModel, predict, scale, sequences
from prepare import FEATURES

OUT = Path("data/validation")
OLD = OUT / "original"
GRID = np.arange(0.05, 0.96, 0.05)


def summary(x):
    # Recent level, short and long means, and recent change reduce 80 lags to 32 predictors.
    a = np.log1p(x)
    return np.column_stack(
        [a[:, -1], a[:, -3:].mean(1), a.mean(1), a[:, -3:].mean(1) - a[:, :-3].mean(1)]
    )


def score(y, p, t):
    b = p >= t
    return dict(
        precision=precision_score(y, b, zero_division=0),
        recall=recall_score(y, b, zero_division=0),
        f1=f1_score(y, b, zero_division=0),
        ap=average_precision_score(y, p),
        auc=roc_auc_score(y, p),
        matrix=confusion_matrix(y, b, labels=[0, 1]).tolist(),
    )


def day_data(day, db):
    f = pd.read_parquet("data/minutes.parquet").loc[day]
    assert (
        f.index.is_unique
        and (f.index.to_series().diff().dropna() == pd.Timedelta(minutes=1)).all()
    )
    counts = db.execute(
        "select minute,label,count(*) n from 'data/flows.parquet' where cast(minute as date)=? group by all order by minute",
        [day],
    ).df()
    by = (
        counts.pivot(index="minute", columns="label", values="n")
        .reindex(f.index)
        .fillna(0)
    )
    np.testing.assert_array_equal(by.sum(axis=1), f.Flows)
    np.testing.assert_array_equal(by.drop(columns="BENIGN").sum(axis=1), f.attack_count)
    x, y = sequences(f)
    targets = f.index[WINDOW - 1 + HORIZON :]
    origins = f.index[WINDOW - 1 : -HORIZON]
    assert ((targets - origins) == pd.Timedelta(minutes=5)).all()
    longest = max(
        (len(g) for _, g in f[f.Flows.eq(0)].groupby((f.Flows.ne(0)).cumsum())),
        default=0,
    )
    audit = dict(
        start=str(f.index.min()),
        end=str(f.index.max()),
        empty=int((f.Flows == 0).sum()),
        longest_empty=longest,
        minutes=len(f),
        windows=len(y),
        positive=int(y.sum()),
        positive_minutes=int(f.attack.sum()),
        categories=by.sum().astype(int).to_dict(),
    )
    return x, y, by.loc[targets], origins, audit


def run():
    OUT.mkdir(exist_ok=True)
    if not OLD.exists():
        import shutil

        shutil.copytree("data/models", OLD)
    db = duckdb.connect()
    archive = json.loads((OLD / "report.json").read_text())
    scaler = joblib.load(OLD / "scaler.pkl")
    detector = joblib.load(OLD / "detector.pkl")
    days = [f"2017-07-0{i}" for i in range(3, 8)]
    audit = {}
    sets = []
    for day in days[:4]:
        *items, audit[day] = day_data(day, db)
        sets.append(items)
    x = np.concatenate([s[0] for s in sets[:3]])
    y = np.concatenate([s[1] for s in sets[:3]])
    np.testing.assert_allclose(
        scaler.mean_, np.log1p(x).reshape(-1, len(SIGNALS)).mean(0, dtype=np.float64)
    )
    runners = {}
    for name in archive["models"]:
        if name == "LSTM":
            model = TemporalModel()
            model.load_state_dict(
                torch.load(OLD / "LSTM.pt", weights_only=True, map_location="cpu")
            )
            model.eval()
        else:
            model = joblib.load(OLD / (name + ".pkl"))
        runners[name] = lambda x, m=model: predict(m, scale(x, scaler))
    candidates = {
        "Balanced logistic": LogisticRegression(
            class_weight="balanced", max_iter=1000, random_state=17
        ),
        "Compact MLP": MLPClassifier(
            hidden_layer_sizes=(12,), alpha=1, max_iter=400, random_state=17
        ),
    }
    for name, est in candidates.items():
        model = make_pipeline(StandardScaler(), est).fit(summary(x), y)
        joblib.dump(model, OUT / (name + ".pkl"))
        runners[name] = lambda x, m=model: m.predict_proba(summary(x))[:, 1]
    majority = int(y.mean() >= 0.5)

    def predictions(items, day):
        xx, yy, by, origins = items
        probs = {name: runner(xx) for name, runner in runners.items()}
        probs["Majority"] = np.full(len(yy), majority)
        flows = db.execute(
            "select * exclude(label) from 'data/flows.parquet' where cast(minute as date)=?",
            [day],
        ).df()
        # Persist the current detector flag forward five minutes. No annotations at inference.
        alerts = (
            pd.Series(detector.predict(flows[FEATURES]) != "BENIGN", index=flows.minute)
            .groupby(level=0)
            .any()
        )
        probs["Detector persistence"] = (
            alerts.reindex(origins, fill_value=False).astype(float).to_numpy()
        )
        return probs

    val = sets[-1]
    models = {}
    for name, p in predictions(val, days[3]).items():
        sweep = [dict(t=float(t), f1=float(f1_score(val[1], p >= t))) for t in GRID]
        t = max(sweep, key=lambda v: v["f1"])["t"] if name in runners else 0.5
        models[name] = dict(threshold=t, sweep=sweep, validation=score(val[1], p, t))
    winner = max(runners, key=lambda n: models[n]["validation"]["f1"])
    (OUT / "selection.json").write_text(
        json.dumps(dict(selected=winner, models=models), indent=2)
    )
    *test, audit[days[4]] = day_data(days[4], db)
    probs = predictions(test, days[4])
    for name, p in probs.items():
        t = models[name]["threshold"]
        models[name]["test"] = score(test[1], p, t)
        models[name]["category_hits"] = {}
        for label in test[2].columns.drop("BENIGN"):
            mask = test[2][label].to_numpy() > 0
            models[name]["category_hits"][label] = [
                int(((p >= t) & mask).sum()),
                int(mask.sum()),
            ]
        if name in archive["models"]:
            assert (
                models[name]["test"]["matrix"]
                == archive["models"][name]["test"]["matrix"]
            )
    report = dict(
        selected=winner,
        models=models,
        days=audit,
        original_sha256=hashlib.sha256((OLD / "report.json").read_bytes()).hexdigest(),
    )
    (OUT / "report.json").write_text(json.dumps(report, indent=2))
    print(winner)
    for n, r in models.items():
        print(n, r["threshold"], r["validation"]["f1"], r["test"])


if __name__ == "__main__":
    run()
