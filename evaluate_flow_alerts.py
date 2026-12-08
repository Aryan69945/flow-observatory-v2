"""Evaluate binary alert decisions for completed flows. Keep the category model frozen."""

import json
from pathlib import Path

import duckdb
import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_recall_curve

from prepare import FEATURES
from validate import score

OUT = Path("data/experiments/flow_alert_v1")


def metrics(labels, ranks, predictions):
    result = score(labels, ranks, 0.5)
    tn, fp, fn, tp = map(
        int, np.bincount(2 * labels.astype(int) + predictions.astype(int), minlength=4)
    )
    result.update(
        matrix=[[tn, fp], [fn, tp]],
        accuracy=(tn + tp) / len(labels),
        precision=tp / max(tp + fp, 1),
        recall=tp / max(tp + fn, 1),
        f1=2 * tp / max(2 * tp + fp + fn, 1),
    )
    return result


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect()
    db.execute("create view flows as select * from 'data/flows.parquet'")
    detector = joblib.load("data/models/detector.pkl")
    detector.n_jobs = 1
    benign = list(detector.classes_).index("BENIGN")
    train = db.sql("""select * from flows where minute<'2017-07-06' and label='BENIGN'
                    order by hash(minute,"Flow Duration","Total Fwd Packets","Destination Port") limit 60000""").df()
    novelty = IsolationForest(
        n_estimators=64, max_samples=512, random_state=17, n_jobs=2
    ).fit(np.log1p(train[FEATURES]))

    def evaluate_day(day):
        frame = db.execute(
            "select * from flows where cast(minute as date)=?", [day]
        ).df()
        x = frame[FEATURES]
        probs = detector.predict_proba(x)
        risk = 1 - probs[:, benign]
        anomaly = -novelty.score_samples(np.log1p(x))
        return (
            frame.label.ne("BENIGN").to_numpy(),
            probs.argmax(1) != benign,
            {"forest": risk, "hybrid": 0.8 * risk + 0.2 * anomaly},
        )

    y, original, scores = evaluate_day("2017-07-06")
    baseline = metrics(y, scores["forest"], original)
    budget = baseline["matrix"][0][1]
    choices = {}
    for name, ranks in scores.items():
        p, r, t = precision_recall_curve(y, ranks)
        ordered = np.sort(ranks[~y])
        allowed = len(ordered) - np.searchsorted(ordered, t) <= budget
        f = 2 * p[:-1] * r[:-1] / np.maximum(p[:-1] + r[:-1], 1e-12)
        cut = float(t[np.argmax(np.where(allowed, f, -1))])
        choices[name] = dict(threshold=cut, validation=metrics(y, ranks, ranks >= cut))
    winner = max(choices, key=lambda k: choices[k]["validation"]["f1"])
    report = dict(
        validation_baseline=baseline, validation_candidates=choices, selected=winner
    )
    (OUT / "selection.json").write_text(json.dumps(report, indent=2))
    cut = choices[winner]["threshold"]
    y, original, scores = evaluate_day("2017-07-07")
    report.update(
        friday_baseline=metrics(y, scores["forest"], original),
        friday_candidate=metrics(y, scores[winner], scores[winner] >= cut),
    )
    if winner == "hybrid":
        joblib.dump(novelty, OUT / "benign_isolation_forest.pkl")
    (OUT / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
