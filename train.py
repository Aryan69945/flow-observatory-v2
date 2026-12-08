import json
from pathlib import Path

import duckdb
import joblib
import numpy as np
import pandas as pd
import torch
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from forecast import HORIZON, SIGNALS, WINDOW, TemporalModel, predict, scale, sequences
from prepare import FEATURES

OUT = Path("data/models")


def metrics(y, p, threshold):
    pred = (p >= threshold).astype(int)
    return dict(
        classes=classification_report(
            y,
            pred,
            labels=[0, 1],
            target_names=["Benign", "Attack"],
            output_dict=True,
            zero_division=0,
        ),
        matrix=confusion_matrix(y, pred, labels=[0, 1]).tolist(),
        auc=float(roc_auc_score(y, p)) if len(set(y)) > 1 else None,
    )


def train():
    torch.manual_seed(17)
    rng = np.random.default_rng(17)
    OUT.mkdir(exist_ok=True)
    db = duckdb.connect()
    db.execute("create view flows as select * from 'data/flows.parquet'")
    agg = db.sql("""select minute,count(*),sum("Total Fwd Packets"),sum("Total Backward Packets"),
        sum("Total Length of Fwd Packets"),sum("Total Length of Bwd Packets"),
        sum("SYN Flag Count"),sum("ACK Flag Count"),avg("Flow Duration"),countif(label!='BENIGN') from flows group by minute order by minute""").df()
    agg.columns = ["minute", *SIGNALS, "attack_count"]
    days = []
    for day, f in agg.set_index("minute").groupby(lambda t: t.date()):
        f = f.asfreq("min", fill_value=0)
        f["attack"] = (f.attack_count > 0).astype(int)
        days.append(f)
    if [f.index[0].day for f in days] != [3, 4, 5, 6, 7]:
        raise ValueError("Unexpected capture dates")
    minutes = pd.concat(days)
    minutes.to_parquet("data/minutes.parquet")
    windows = [sequences(f) for f in days]
    x, y = (np.concatenate([w[i] for w in windows[:3]]) for i in (0, 1))
    scaler = StandardScaler().fit(np.log1p(x).reshape(-1, len(SIGNALS)))
    joblib.dump(scaler, OUT / "scaler.pkl")
    x = scale(x, scaler)
    xv, yv = windows[3]
    xt, yt = windows[4]
    xv, xt = scale(xv, scaler), scale(xt, scaler)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    candidates = {
        "Logistic regression": LogisticRegression(max_iter=1000, random_state=17),
        "Random forest": RandomForestClassifier(
            n_estimators=100, min_samples_leaf=4, n_jobs=3, random_state=17
        ),
        "XGBoost": XGBClassifier(
            n_estimators=80, max_depth=3, n_jobs=3, random_state=17
        ),
        "LSTM": TemporalModel().to(device),
    }
    report = {}
    thresholds = np.arange(0.05, 0.96, 0.05)
    for name, model in candidates.items():
        if name == "LSTM":
            opt = torch.optim.Adam(model.parameters(), lr=0.003)
            tx, ty = (
                torch.tensor(x, device=device),
                torch.tensor(y, dtype=torch.float32, device=device),
            )
            for epoch in range(30):
                for batch in np.array_split(
                    rng.permutation(len(x)), max(1, len(x) // 64)
                ):
                    opt.zero_grad()
                    loss = torch.nn.functional.binary_cross_entropy_with_logits(
                        model(tx[batch]), ty[batch]
                    )
                    loss.backward()
                    opt.step()
            model.eval()
            torch.save(model.cpu().state_dict(), OUT / "LSTM.pt")
        else:
            model.fit(x.reshape(len(x), -1), y)
            joblib.dump(model, OUT / (name + ".pkl"))
        pv = predict(model, xv)
        threshold = float(
            max(thresholds, key=lambda t: f1_score(yv, pv >= t, zero_division=0))
        )
        report[name] = dict(
            threshold=threshold,
            validation=metrics(yv, pv, threshold),
            test=metrics(yt, predict(model, xt), threshold),
        )
    winner = max(
        report, key=lambda n: report[n]["validation"]["classes"]["Attack"]["f1-score"]
    )
    # Permute each signal's complete history across Thursday windows.
    baseline = report[winner]["validation"]["classes"]["Attack"]["f1-score"]
    importance = {}
    for i, signal in enumerate(SIGNALS):
        altered = xv.copy()
        altered[:, :, i] = altered[rng.permutation(len(xv)), :, i]
        importance[signal] = baseline - f1_score(
            yv,
            predict(candidates[winner], altered) >= report[winner]["threshold"],
            zero_division=0,
        )
    train_rows = db.sql(
        """select * from flows where minute < '2017-07-06' qualify row_number() over(partition by label order by hash(minute,"Flow Duration","Destination Port","Total Fwd Packets")) <= 25000"""
    ).df()
    detector = RandomForestClassifier(
        n_estimators=70, max_depth=18, n_jobs=3, random_state=17
    )
    detector.fit(train_rows[FEATURES], train_rows.label)
    joblib.dump(detector, OUT / "detector.pkl")
    test = db.sql("select * from flows where minute >= '2017-07-07'").df()
    predictions = detector.predict(test[FEATURES])
    labels = sorted(set(test.label) | set(detector.classes_))
    distribution = db.sql(
        "select label,count(*) as n from flows group by label order by n desc"
    ).df()
    data = dict(
        models=report,
        selected=winner,
        importance=importance,
        device=device,
        window=WINDOW,
        horizon=HORIZON,
        windows=[len(y), len(yv), len(yt)],
        distribution=dict(zip(distribution.label, distribution.n.astype(int).tolist())),
        detector=dict(
            labels=labels,
            classes=classification_report(
                test.label,
                predictions,
                labels=labels,
                output_dict=True,
                zero_division=0,
            ),
            matrix=confusion_matrix(test.label, predictions, labels=labels).tolist(),
        ),
        daily=[
            dict(
                date=str(f.index[0].date()),
                flows=int(f.Flows.sum()),
                attack=int(f.attack_count.sum()),
            )
            for f in days
        ],
    )
    (OUT / "report.json").write_text(json.dumps(data, indent=2))
    print(winner, report[winner]["test"], flush=True)


if __name__ == "__main__":
    train()
