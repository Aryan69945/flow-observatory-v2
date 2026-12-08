"""Fit Mon–Wed, choose alert thresholds on Thu and evaluate once on Fri."""

import json
import duckdb
import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    precision_recall_curve,
    confusion_matrix,
)
from banking.network_world import DIRECTORY, World, SIGNALS, WINDOW, HORIZON


def samples(days):
    x, future, labels, previous = [], [], [], []
    for day in days:
        values = day[SIGNALS].to_numpy(dtype="float32")
        state = day["state"].to_numpy()
        for end in range(WINDOW, len(day) - HORIZON + 1):
            x.append(values[end - WINDOW : end])
            future.append(values[end : end + HORIZON])
            labels.append(state[end : end + HORIZON])
            previous.append(state[end - 1])
    return np.stack(x), np.stack(future), np.stack(labels), np.asarray(previous)


def main():
    torch.set_num_threads(2)
    torch.manual_seed(23)
    df = pd.read_parquet("data/minutes.parquet").sort_index()
    by_label = (
        duckdb.sql("""select minute,
        max(case when label like 'DoS %' or label='DDoS' then 3 when label like '%Patator' then 2
        when label!='BENIGN' then 1 else 0 end) as code
        from 'data/flows.parquet' group by minute""")
        .df()
        .set_index("minute")
    )
    df["state"] = by_label.code.map({3: 1, 2: 2, 1: 3, 0: 0}).reindex(
        df.index, fill_value=0
    )
    assert ((df.state > 0) == df.attack.astype(bool)).all()
    days = [d for _, d in df.groupby(df.index.date)]
    assert [d.index[0].day for d in days] == [3, 4, 5, 6, 7]
    x, y, c, _ = samples(days[:3])
    observed = np.log1p(pd.concat(days[:3])[SIGNALS].to_numpy(dtype="float32"))
    center = torch.tensor(observed.mean(0))
    scale = torch.tensor(observed.std(0)).clamp_min(0.01)

    def normalize(a):
        return (torch.from_numpy(np.log1p(a)) - center) / scale

    x = normalize(x)
    y = normalize(y)
    c = torch.tensor(c)
    net = World()
    opt = torch.optim.Adam(net.parameters(), lr=0.003)
    for _ in range(35):
        for ix in torch.randperm(len(x)).split(96):
            states, logits = net(x[ix])
            loss = torch.nn.functional.smooth_l1_loss(
                states, y[ix]
            ) + torch.nn.functional.cross_entropy(logits.flatten(0, 1), c[ix].flatten())
            opt.zero_grad()
            loss.backward()
            opt.step()
    baseline = [
        LogisticRegression(max_iter=1000).fit(x.flatten(1), c[:, k] > 0)
        for k in range(5)
    ]

    def predict(day):
        xx, _, yy, prev = samples([day])
        xx = normalize(xx)
        with torch.no_grad():
            world = 1 - net(xx)[1].softmax(-1)[:, :, 0].numpy()
        lr = np.stack([m.predict_proba(xx.flatten(1))[:, 1] for m in baseline], 1)
        return yy > 0, prev > 0, {"world": world, "logistic": lr}

    def threshold(y, p):
        prec, rec, t = precision_recall_curve(y, p)
        return float(t[np.argmax((2 * prec * rec / (prec + rec + 1e-9))[:-1])])

    vy, _, vp = predict(days[3])
    thresholds = {
        n: [threshold(vy[:, k], p[:, k]) for k in range(5)] for n, p in vp.items()
    }
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    torch.save(
        dict(weights=net.state_dict(), center=center, scale=scale),
        DIRECTORY / "world.pt",
    )
    ty, prev, tp = predict(days[4])
    report = []
    for k in range(5):
        row = {}
        for n, p in tp.items():
            alarm = p[:, k] >= thresholds[n][k]
            target = ty[:, k]
            tn, fp, fn, tpos = (
                confusion_matrix(target, alarm, labels=[0, 1]).ravel().tolist()
            )
            onset = (~prev) & (~ty[:, :k].any(axis=1)) & target
            row[n] = dict(
                ap=float(average_precision_score(target, p[:, k])),
                threshold=thresholds[n][k],
                matrix=[[tn, fp], [fn, tpos]],
                precision=tpos / max(1, tpos + fp),
                recall=tpos / max(1, tpos + fn),
                f1=2 * tpos / max(1, 2 * tpos + fp + fn),
                false_alarm_rate=fp / max(1, fp + tn),
                advance_minutes=k + 1,
                onsets=int(onset.sum()),
                warned_onsets=int((onset & alarm).sum()),
            )
        report.append(row)
    out = dict(
        parameters=sum(p.numel() for p in net.parameters()),
        windows=len(ty),
        horizons=report,
    )
    (DIRECTORY / "report.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(report[-1]))


if __name__ == "__main__":
    main()
