"""Read-only classifier diagnostics. Write Thursday evidence before querying Friday."""

import hashlib
import json
from pathlib import Path

import duckdb
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, f1_score, roc_auc_score
from prepare import FEATURES

OUT = Path("diagnostics/flow_errors")
MODEL = Path("data/models/detector.pkl")
OUT.mkdir(parents=True, exist_ok=True)


def table(frame):
    def cell(v):
        if pd.isna(v):
            return "—"
        if isinstance(v, (float, np.floating)):
            return f"{v:.4f}".rstrip("0").rstrip(".")
        return str(v)

    return "\n".join(
        [
            "| " + " | ".join(map(str, frame.columns)) + " |",
            "|" + "---|" * len(frame.columns),
            *[
                "| " + " | ".join(cell(v) for v in row) + " |"
                for row in frame.itertuples(index=False, name=None)
            ],
        ]
    )


def engineered(x):
    dur, fp, rp, fb, rb, syn, ack, _, _ = x[FEATURES].to_numpy(dtype=float).T

    def ratio(a, b):
        return np.divide(a, b, out=np.full_like(a, np.nan), where=b > 0)

    return pd.DataFrame(
        {
            "Forward packet share": ratio(fp, fp + rp),
            "Forward byte share": ratio(fb, fb + rb),
            "Packets/s": ratio(1e6 * (fp + rp), dur),
            "Payload bytes/s": ratio(1e6 * (fb + rb), dur),
            "Bytes/packet": ratio(fb + rb, fp + rp),
            "First SYN indicator/packets": ratio(syn, fp + rp),
            "First ACK indicator/packets": ratio(ack, fp + rp),
        },
        index=x.index,
    )


def live_check(model):
    from unittest.mock import patch
    from test_live_capture import packet
    from live_flows import FlowMeter

    meter = FlowMeter(model)
    with patch.object(model, "predict_proba", wraps=model.predict_proba) as call:
        for p in [
            packet(1, True, "S"),
            packet(2, False, "SA"),
            packet(3, True, "PA", b"GET"),
            packet(4, False, "FA", b"OK"),
        ]:
            meter.accept(p)
        measured = call.call_args.args[0]
    np.testing.assert_allclose(
        engineered(measured).iloc[0], [0.5, 0.6, 4e6 / 3, 5e6 / 3, 1.25, 0.25, 0]
    )
    assert engineered(measured.assign(**{"Flow Duration": 0}))["Packets/s"].isna().all()


def evaluate(name, frame, model, db, training):
    x = frame[FEATURES]
    y = frame.label
    pred = model.predict(x)
    labels = list(model.classes_) + sorted(set(y) - set(model.classes_))
    cm = confusion_matrix(y, pred, labels=labels)
    mat = pd.DataFrame(cm, index=labels, columns=labels)
    mat.to_csv(OUT / f"{name}_matrix.csv", index_label="Actual")
    pairs = pd.DataFrame({"actual": y, "predicted": pred})
    top = (
        pairs[pairs.actual != pairs.predicted]
        .value_counts()
        .rename("flows")
        .reset_index()
    )
    actual = cm.sum(1)
    called = cm.sum(0)
    tp = cm.diagonal()

    def div(a, b):
        return np.divide(a, b, out=np.full(len(b), np.nan), where=b > 0)

    per = pd.DataFrame(
        dict(
            category=labels,
            precision=div(tp, called),
            recall=div(tp, actual),
            F1=div(2 * tp, actual + called),
            support=actual,
            predicted=called,
            called_BENIGN=cm[:, 0],
        )
    )
    per.loc[0, "called_BENIGN"] = np.nan
    assert labels[0] == "BENIGN"
    groups = np.select(
        [
            (y == "BENIGN") & (pred == "BENIGN"),
            (y == "BENIGN") & (pred != "BENIGN"),
            (y != "BENIGN") & (pred == "BENIGN"),
            y == pred,
        ],
        ["TN", "FP", "FN", "Correct attack category"],
        default="Attack called another attack",
    )
    extended = pd.concat([x, engineered(x)], axis=1)
    quantiles = (
        extended.groupby(groups)
        .quantile([0.1, 0.5, 0.9])
        .rename_axis(["result", "quantile"])
    )
    quantiles.to_csv(OUT / f"{name}_quantiles.csv")
    ports = (
        pairs.assign(group=groups, port=x["Destination Port"], protocol=x.Protocol)
        .groupby("group")[["port", "protocol"]]
        .value_counts()
        .rename("n")
        .reset_index()
    )
    ports = ports.groupby("group", sort=False).head(3)
    # Exact feature equality, no hash approximation. Labels enter only post-prediction diagnostics.
    db.register("audit_day", frame)
    db.register("fit_sample", training)
    keys = ",".join('"' + f + '"' for f in FEATURES)
    collisions = db.sql(f"""with counts as(select {keys},label,count(*) n from audit_day group by all),
        g as(select {keys},sum(n) total,max(n) best,count(*) k from counts group by all)
        select coalesce(sum(total) filter(where k>1),0),sum(total-best) from g""").fetchone()
    overlap = db.sql(f"""select a.label,count(*) n from audit_day a semi join
        (select distinct {keys} from fit_sample where label='BENIGN') b using({keys})
        where a.label!='BENIGN' group by all order by n desc""").df()
    per.to_csv(OUT / f"{name}_per_class.csv", index=False)
    tn, fp, fn, hit = [
        int((groups == k).sum())
        for k in ["TN", "FP", "FN", "Attack called another attack"]
    ]
    hit += int((groups == "Correct attack category").sum())
    text = [
        f"## {name.title()} results",
        f"{len(y):,} flows. Binary counts are TN {tn:,}, FP {fp:,}, FN {fn:,}, TP {hit:,}. Exact category accuracy is {np.mean(y == pred):.2%}. Binary recall is {hit / (hit + fn):.2%}.",
        "### Per-class metrics",
        table(per),
        "Dashes indicate a missing denominator. Classes absent from both truth and predictions on this day have no measurable performance.",
        "### Full confusion matrix",
        "Rows are recorded classes and columns are predictions. The CSV preserves the full names and integer counts.",
        table(mat.rename_axis("Actual").reset_index()),
        "### Most frequent incorrect predictions",
        table(top.head(12)),
        "### Most frequent destination ports and protocols by outcome",
        table(ports),
        "### Measurements by outcome",
        "The table gives medians. The accompanying quantiles CSV contains the 10th, 50th and 90th percentiles for all nine inputs and seven derived measurements.",
        table(quantiles.xs(0.5, level=1).T.rename_axis("Feature").reset_index()),
        "### Exact feature overlap",
        f"{int(collisions[0]):,} flows shared their exact nine-feature vector with another recorded class on this day. Even an oracle choosing the most frequent label per vector would make at least {int(collisions[1]):,} category errors on these rows. This is a finite-sample lower bound. Sparse continuous durations can conceal near-overlap.",
        "Attack flows with an exact feature match to at least one BENIGN vector in the reconstructed capped training sample:",
        table(overlap) if len(overlap) else "None.",
    ]
    if name == "thursday":
        # Only benign vs attack is identifiable for held-out attack families.
        sample = frame.sample(n=100000, random_state=17)
        xx = sample[FEATURES]
        yy = sample.label.ne("BENIGN")
        base = f1_score(yy, model.predict(xx) != "BENIGN")
        rng = np.random.default_rng(17)
        imp = []
        for feature, importance in zip(FEATURES, model.feature_importances_):
            losses = []
            for _ in range(5):
                altered = xx.copy()
                altered[feature] = rng.permutation(xx[feature])
                losses.append(base - f1_score(yy, model.predict(altered) != "BENIGN"))
            imp.append([feature, importance, np.mean(losses), np.std(losses)])
        text += [
            "### Feature importance",
            f"Frozen forest impurity importance and Thursday binary F1 loss after shuffling one feature. Repeated five times on the same seeded uniform 100,000-flow sample ({yy.sum()} attacks, baseline F1 {base:.4f}). SD measures shuffle variation only.",
            table(
                pd.DataFrame(
                    imp, columns=["Feature", "Impurity share", "Mean F1 loss", "SD"]
                ).sort_values("Mean F1 loss", ascending=False)
            ),
            "Correlation and physically implausible shuffled combinations affect these values. Impurity importance can favor features with many possible split points. Neither statistic establishes causation.",
            "### Candidate measurements",
            "Single-feature ROC-AUC treats larger values as more attack-like. Values below 0.5 indicate a reversed association. AUC uses only defined values. These marginal associations do not establish incremental benefit.",
            table(
                pd.DataFrame(
                    [
                        [
                            f,
                            int(v.isna().sum()),
                            roc_auc_score(y[v.notna()] != "BENIGN", v.dropna()),
                        ]
                        for f, v in engineered(x).items()
                    ],
                    columns=["Feature", "Undefined", "Thursday AUC"],
                )
            ),
        ]
    path = OUT / f"{name}.md"
    path.write_text("\n\n".join(text) + "\n", encoding="utf-8")


def main():
    expected = json.loads(Path("model_contract.json").read_text(encoding="utf-8-sig"))[
        "files"
    ]["detector.pkl"]

    def verify():
        assert hashlib.sha256(MODEL.read_bytes()).hexdigest() == expected

    verify()
    model = joblib.load(MODEL)
    model.n_jobs = 2
    live_check(model)
    db = duckdb.connect()
    db.execute("create view flows as select * from 'data/flows.parquet'")
    training = db.sql(
        """select * from flows where minute<'2017-07-06' qualify row_number() over(partition by label order by hash(minute,"Flow Duration","Destination Port","Total Fwd Packets"))<=25000"""
    ).df()
    counts = db.sql(
        "select label,count(*) available, count(distinct cast(minute as date)) as training_days from flows where minute<'2017-07-06' group by label order by available desc"
    ).df()
    counts["fitted"] = counts.label.map(training.label.value_counts())
    counts.to_csv(OUT / "training_support.csv", index=False)
    evaluate(
        "thursday",
        db.sql(
            "select * from flows where minute>='2017-07-06' and minute<'2017-07-07'"
        ).df(),
        model,
        db,
        training,
    )
    print("Thursday diagnostics written", flush=True)
    verify()
    if __import__("sys").argv[1:] == ["--final"]:
        evaluate(
            "friday",
            db.sql("select * from flows where minute>='2017-07-07'").df(),
            model,
            db,
            training,
        )
        verify()


if __name__ == "__main__":
    main()

