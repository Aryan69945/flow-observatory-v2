"""Train the website forecast on chronological, separated local bank log sessions."""

import argparse
import json
import sqlite3
from bisect import bisect_right
from contextlib import closing
from pathlib import Path

from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from banking.request_pressure import MODEL, PressureWindow, channel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/banking/bank.sqlite"))
    parser.add_argument("--output", type=Path, default=MODEL)
    parser.add_argument("--through-id", type=int, default=None)
    args = parser.parse_args()
    with closing(
        sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        cutoff = (
            args.through_id or db.execute("select max(id) from events").fetchone()[0]
        )
        events = db.execute(
            """select started,ended,json_extract(document,'$.route'),status
                    from events where id<=? order by ended,id""",
            (cutoff,),
        ).fetchall()
    sessions = []
    for row in events:
        if not sessions or row[0] - sessions[-1][-1][1] > 70:
            sessions.append([])
        sessions[-1].append(row)
    split = int(len(sessions) * 0.7)
    if not 0 < split < len(sessions):
        raise ValueError("Need multiple separated sessions")
    folds = [[], []]
    for index, session in enumerate(sessions):
        history = PressureWindow()
        points, targets = [], []
        for started, ended, route, status in session:
            count = history.observe(ended, route, status)
            kind = channel(route, status)
            if kind and len(history.latest[kind]) >= 3:
                targets.append(started)
            points.append((ended, int(count >= 2)))
        targets.sort()
        for ended, group in points:
            if ended + 60 > events[-1][1]:
                continue
            # A target request must start strictly after the forecast origin.
            future = bisect_right(targets, ended)
            label = int(future < len(targets) and targets[future] <= ended + 60)
            folds[int(index >= split)].append((group, label))
    train, validation = folds
    scores, support = [], []
    for group in (0, 1):
        labels = [y for g, y in train if group == g]
        if not labels:
            raise ValueError("Both feature groups require observed training requests")
        scores.append((1 + sum(labels)) / (2 + len(labels)))
        support.append(len(labels))
    y = [label for _, label in validation]
    pred = [scores[group] for group, _ in validation]
    report = {
        "through_id": cutoff,
        "train_sessions": split,
        "validation_sessions": len(sessions) - split,
        "train_requests": len(train),
        "training_group_support": support,
        "validation_requests": len(y),
        "validation_positive": sum(y),
        "roc_auc": roc_auc_score(y, pred),
        "average_precision": average_precision_score(y, pred),
        "brier": brier_score_loss(y, pred),
    }
    result = json.dumps({"scores": scores, "report": report}, indent=2)
    args.output.write_text(result + "\n")
    print(result)


if __name__ == "__main__":
    main()
