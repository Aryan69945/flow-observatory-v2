"""Train/evaluate a compact onset forecast from the local bank's recorded HTTP events."""

import argparse
import json
import math
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from banking.denial_features import MODEL_PATH, features


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database", type=Path, default=Path("data/banking/bank.sqlite")
    )
    parser.add_argument("--output", type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("""select actor, started, ended, json_extract(document,'$.route'), status
                             from events where actor like 'account-%' and actor != 'account-1'
                             order by ended,id""").fetchall()
        # Reserve permanent demo holders, including the account used in the prospective check.
        reserved = {
            f"account-{r[0]}"
            for r in db.execute(
                "select id from accounts where name not like 'member-%'"
            )
        }
    rows = [r for r in rows if r[0] not in reserved]
    if not rows:
        raise SystemExit("No simulator holder traffic was found in the bank event log.")
    split = rows[0][2] + 30 * 60
    observed_until = min(time.time(), rows[-1][2])
    sessions = defaultdict(list)
    for actor, started, ended, route, status in rows:
        active = sessions[actor]
        if not active or route == "/v1/login" or ended - active[-1][-1]["ended"] > 60:
            active.append([])
        active[-1].append(
            {"started": started, "ended": ended, "route": route, "status": status}
        )
    cohorts = [[], []]
    owners = [set(), set()]
    seen = set()
    for actor, groups in sorted(
        sessions.items(), key=lambda item: item[1][0][0]["ended"]
    ):
        for session in groups:
            first, last = session[0]["ended"], session[-1]["ended"]
            fold = int(first >= split)
            signature = tuple((r["route"], r["status"]) for r in session)
            if (
                signature in seen
                or (fold and actor in owners[0])
                or (not fold and last + 60 >= split)
            ):
                continue
            seen.add(signature)
            # Each separate synthetic holder has a single session. Only train on
            # sessions with an observable 60s follow-up and no later login ambiguity.
            if len(groups) != 1 or last + 60 > observed_until:
                continue
            denial = next(
                (
                    r["started"]
                    for r in session
                    if r["route"] == "/v1/accounts/{uid}" and r["status"] == 403
                ),
                math.inf,
            )
            # Fixed one-second decision clock, sampled only when fresh evidence arrives.
            last_index = -1
            for tick in range(math.ceil(first), math.ceil(last) + 1):
                if tick >= denial:
                    break
                past = [r for r in session if r["ended"] <= tick]
                if not past or len(past) == last_index:
                    continue
                last_index = len(past)
                x = features(past, tick)
                if x is not None:
                    cohorts[fold].append((x, int(tick < denial <= tick + 60)))
                    owners[fold].add(actor)

    def unpack(rows):
        if len({r[1] for r in rows}) != 2:
            raise SystemExit(
                "Both outcome classes are required in each independent cohort."
            )
        return np.array([r[0] for r in rows]), np.array([r[1] for r in rows])

    x, y = unpack(cohorts[0])
    v, labels = unpack(cohorts[1])
    scaler = StandardScaler().fit(x)
    clf = LogisticRegression(C=1.0, max_iter=1000).fit(scaler.transform(x), y)
    scores = clf.predict_proba(scaler.transform(v))[:, 1]
    report = {
        "train_actors": len(owners[0]),
        "validation_actors": len(owners[1]),
        "train_points": len(y),
        "train_positive": int(y.sum()),
        "validation_points": len(labels),
        "validation_positive": int(labels.sum()),
        "validation_ap": float(average_precision_score(labels, scores)),
        "validation_auc": float(roc_auc_score(labels, scores)),
        "validation_brier": float(brier_score_loss(labels, scores)),
        "prevalence_ap": float(labels.mean()),
        "constant_brier": float(np.mean((labels - y.mean()) ** 2)),
        "split_epoch": split,
        "latest_included_log_time": observed_until,
    }
    model = {
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "weights": clf.coef_[0].tolist(),
        "intercept": float(clf.intercept_[0]),
        "report": report,
    }
    args.output.write_text(json.dumps(model, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
