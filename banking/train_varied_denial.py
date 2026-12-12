"""Fit a one-minute denied-read forecast from prospectively collected demo sessions."""

import argparse
import json
import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from banking.denial_features import (
    MODEL_PATH,
    VARIED_PATH,
    forecast_score,
    payment_error_group,
)


def fold_examples(db, fold, previous_end):
    output = []
    event_count = 0
    for uid in fold["accounts"]:
        session = [
            dict(row)
            for row in db.execute(
                """select started,ended,status,json_extract(document,'$.route') route
               from events where actor=? order by ended,id""",
                (f"account-{uid}",),
            )
        ]
        if (
            not session
            or session[0]["started"] <= previous_end
            or session[-1]["ended"] + 60 > fold["through"]
            or sum(r["route"] == "/v1/login" for r in session) != 1
        ):
            raise ValueError("Session boundary or follow-up coverage invalid")
        event_count += len(session)
        onset = next(
            (
                row["started"]
                for row in session
                if row["route"] == "/v1/accounts/{uid}" and row["status"] == 403
            ),
            math.inf,
        )
        last = -1
        for tick in range(
            math.ceil(session[0]["ended"]), math.ceil(session[-1]["ended"]) + 1
        ):
            if tick >= onset or tick + 60 > fold["through"]:
                break
            past = [r for r in session if r["ended"] <= tick]
            if len(past) == last or not past:
                continue
            last = len(past)
            if past[-1]["status"] != 200 or past[-1]["route"] == "/v1/login":
                continue
            group = payment_error_group(past, tick)
            if group is not None:
                output.append((uid, tick, past, group, int(tick < onset <= tick + 60)))
    return output, event_count


def metrics(y, scores):
    return {
        "roc_auc": float(roc_auc_score(y, scores)),
        "average_precision": float(average_precision_score(y, scores)),
        "brier": float(brier_score_loss(y, scores)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, default=VARIED_PATH)
    args = parser.parse_args()
    folds = json.loads((args.directory / "cohorts.json").read_text())
    if set(folds["train"]["accounts"]) & set(folds["validation"]["accounts"]):
        raise ValueError("A holder appears in both cohorts")
    with closing(
        sqlite3.connect(
            (args.directory / "bank.sqlite").resolve().as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        db.row_factory = sqlite3.Row
        train, nt = fold_examples(db, folds["train"], 0)
        val, nv = fold_examples(db, folds["validation"], folds["train"]["through"])
    scores = []
    counts = []
    for group in range(3):
        by_holder = defaultdict(list)
        for uid, _, _, observed, label in train:
            if observed == group:
                by_holder[uid].append(label)
        if not by_holder:
            raise ValueError(f"No training holders for error group {group}")
        # A burst of near-identical forecasts by one holder carries one vote per group.
        scores.append(
            (1 + sum(float(np.mean(v)) for v in by_holder.values()))
            / (2 + len(by_holder))
        )
        counts.append(len(by_holder))
    earlier = json.loads(MODEL_PATH.read_text())
    y = [row[-1] for row in val]
    average = float(np.mean([row[-1] for row in train]))
    report = {
        "train_holders": len(folds["train"]["accounts"]),
        "validation_holders": len(folds["validation"]["accounts"]),
        "train_events": nt,
        "validation_events": nv,
        "train_points": len(train),
        "validation_points": len(val),
        "train_positive": sum(row[-1] for row in train),
        "validation_positive": sum(y),
        "fitting_holders_by_group": counts,
        "varied": metrics(y, [scores[row[3]] for row in val]),
        "previous": metrics(
            y, [forecast_score(earlier, row[2], row[1]) for row in val]
        ),
        "constant": metrics(y, [average] * len(y)),
    }
    model = {"kind": "payment-error-frequency-v2", "scores": scores, "report": report}
    print(json.dumps(model, indent=2))
    args.output.write_text(json.dumps(model, indent=2) + "\n")


if __name__ == "__main__":
    main()
