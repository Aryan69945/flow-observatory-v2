"""Frozen chronological protocol. Test is evaluated after model and threshold selection."""

import json
from collections import defaultdict

import joblib
import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from banking.model import (
    HOME,
    Encoder,
    Temporal,
    features,
    flat,
    representation,
    window,
)


def load(split):
    return json.loads((HOME / (split + ".json")).read_text())


def samples(rows, e, center, scale):
    groups = defaultdict(list)
    for r in rows:
        groups[r["actor"]].append(r)
    xs, ys, meta = [], [], []
    for actor, rs in groups.items():
        hist = []
        for i, r in enumerate(rs[:-1]):
            t = r["seconds"]
            gap = t - rs[i - 1]["seconds"] if i else 0
            v = features(
                r["doc"], r["status"], gap, representation(e, r["doc"]), center, scale
            )
            hist.append((t, v))
            if i < 2:
                continue
            target = [rs[i + 1]["malicious"]]
            for k in range(1, 6):
                target.append(
                    int(
                        any(
                            a["malicious"]
                            and t + 60 * (k - 1) < a["seconds"] <= t + 60 * k
                            for a in rs[i + 1 :]
                        )
                    )
                    if t + 60 * k <= rs[-1]["seconds"]
                    else -1
                )
            xs.append(window(hist, t))
            ys.append(target)
            meta.append((actor, t, rs[i + 1]["seconds"]))
    return np.array(xs), np.array(ys), meta


def main():
    torch.manual_seed(17)
    e = Encoder()
    train = load("train")
    normal = np.asarray(
        [representation(e, r["doc"]) for r in train if not r["malicious"]]
    )
    center = normal.mean(0)
    scale = normal.std(0).clip(0.02)
    x, y, _ = samples(train, e, center, scale)
    net = Temporal()
    opt = torch.optim.Adam(net.parameters(), lr=0.008)
    for epoch in range(14):
        for ids in torch.randperm(len(x)).split(96):
            target = torch.tensor(y[ids], dtype=torch.float32)
            logits = net(torch.from_numpy(x[ids]))
            mask = target >= 0
            loss = torch.nn.functional.binary_cross_entropy_with_logits(
                logits[mask], target[mask]
            )
            opt.zero_grad()
            loss.backward()
            opt.step()

    def logistic(structured):
        a = flat(x)
        if structured:
            a = np.delete(a, [11, 23, 35], axis=1)
        return [
            make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)).fit(
                a[y[:, k] >= 0], y[y[:, k] >= 0, k]
            )
            for k in range(6)
        ]

    lr = logistic(False)
    st = logistic(True)

    def predict(xx):
        a = flat(xx)
        with torch.no_grad():
            out = net(torch.from_numpy(xx)).sigmoid().numpy()
        return dict(
            lstm=out,
            logistic=np.stack([m.predict_proba(a)[:, 1] for m in lr], 1),
            structured=np.stack(
                [m.predict_proba(np.delete(a, [11, 23, 35], axis=1))[:, 1] for m in st],
                1,
            ),
            recent_denial=np.repeat(xx[:, -1, 0, None], 6, axis=1),
        )

    vx, vy, _ = samples(load("validation"), e, center, scale)
    vp = predict(vx)
    selected = []
    thresholds = []
    for k in range(6):
        mask = vy[:, k] >= 0
        best = max(
            ("structured", "logistic", "lstm"),
            key=lambda n: average_precision_score(vy[mask, k], vp[n][mask, k]),
        )
        p, r, t = precision_recall_curve(vy[mask, k], vp[best][mask, k])
        selected.append(best)
        thresholds.append(float(t[np.argmax((2 * p * r / (p + r + 1e-9))[:-1])]))
    joblib.dump(
        dict(
            selected=selected,
            lr=lr,
            structured=st,
            center=center,
            scale=scale,
            thresholds=thresholds,
        ),
        HOME / "heads.joblib",
    )
    torch.save(net.state_dict(), HOME / "temporal.pt")
    test = load("test")
    tx, ty, meta = samples(test, e, center, scale)
    tp = predict(tx)
    report = []
    for k in range(6):
        mask = ty[:, k] >= 0
        truth = ty[mask, k]
        pr = tp[selected[k]][mask, k] >= thresholds[k]
        tn, fp, fn, tpos = confusion_matrix(truth, pr, labels=[0, 1]).ravel().tolist()
        report.append(
            dict(
                target="next request" if not k else f"minute +{k}",
                head=selected[k],
                support=len(truth),
                positives=int(sum(truth)),
                average_precision={
                    n: round(float(average_precision_score(truth, v[mask, k])), 4)
                    for n, v in tp.items()
                },
                threshold=thresholds[k],
                precision=tpos / max(1, tpos + fp),
                recall=tpos / max(1, tpos + fn),
                false_alarms_per_1000_normal=1000 * fp / max(1, tn + fp),
                confusion=[[tn, fp], [fn, tpos]],
            )
        )
    onsets = {}
    for row in test:
        if row["malicious"]:
            onsets.setdefault(row["actor"], row["seconds"])
    lead = [
        next_t - t
        for (actor, t, next_t), p in zip(meta, tp[selected[0]][:, 0])
        if onsets.get(actor) == next_t and p >= thresholds[0]
    ]
    out = dict(
        train_actors=48,
        validation_actors=24,
        test_actors=28,
        encoder_parameters=e.model.num_parameters(),
        temporal_parameters=sum(p.numel() for p in net.parameters()),
        device=e.device,
        bf16=e.bf16,
        first_onsets=len(onsets),
        warned_next_request_onsets=len(lead),
        median_onset_lead_s=float(np.median(lead)) if lead else None,
        peak_cuda_allocated_mib=torch.cuda.max_memory_allocated() / 2**20
        if e.device == "cuda"
        else None,
        results=report,
    )
    (HOME / "evaluation.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out)[:950])


if __name__ == "__main__":
    main()
