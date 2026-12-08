# Five-minute attack forecast validation

**Decision.** Keep the original random forest as the demonstration’s learned forecaster. Detector persistence beat every learned method on Thursday attack F1 (0.402 versus 0.397 for the forest). The evidence does not establish a reliable five-minute early warning capability. The Friday result was previously public within this project. It is a retrospective benchmark, not a fresh blind replication.

## Comparable results

Each row uses the same 472 Thursday and 469 Friday forecast origins. Precision through confusion counts below refer to Friday. Average precision (AP) summarizes the precision–recall curve with a step integral. No-skill AP on Friday is 0.452. Scores are uncalibrated.

| Method | Threshold | Thu F1 | Precision | Recall | F1 | AP | ROC-AUC | TN / FP / FN / TP |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Logistic regression | 0.05 | 0.300 | 0.471 | 0.420 | 0.444 | 0.510 | 0.523 | 157 / 100 / 123 / 89 |
| Random forest | 0.10 | 0.397 | 0.437 | 0.344 | 0.385 | 0.519 | 0.516 | 163 / 94 / 139 / 73 |
| XGBoost | 0.05 | 0.327 | 0.513 | 0.274 | 0.357 | 0.522 | 0.524 | 202 / 55 / 154 / 58 |
| LSTM | 0.05 | 0.218 | 0.627 | 0.222 | 0.328 | 0.558 | 0.578 | 229 / 28 / 165 / 47 |
| Balanced logistic | 0.05 | 0.391 | 0.457 | 0.679 | 0.546 | 0.520 | 0.515 | 86 / 171 / 68 / 144 |
| Compact MLP | 0.05 | 0.348 | 0.525 | 0.439 | 0.478 | 0.553 | 0.546 | 173 / 84 / 119 / 93 |
| Majority | 0.50 | 0.000 | 0.000 | 0.000 | 0.000 | 0.452 | 0.500 | 257 / 0 / 212 / 0 |
| Detector persistence | 0.50 | 0.402 | 0.468 | 0.618 | 0.533 | 0.462 | 0.519 | 108 / 149 / 81 / 131 |

The original four checkpoints reproduced every original Friday confusion matrix. The balanced logistic challenger flagged 144 attack minutes with 171 false alarms. Promoting it on that basis would select on Friday. The persistence baseline uses the frozen training-day flow detector at the forecast origin, then carries its binary decision forward. It has access to per-flow inputs beyond the eight aggregate signals. It is an operational comparator. Majority uses the training-window majority. Neither baseline consumes the true attack state at the origin.

## Attack-category coverage

Counts below are deduplicated, valid flows. Eligible target counts apply after the daily warm-up and horizon trimming.

| Day | Positive / eligible target minutes | Flows by recorded category |
|---|---:|---|
| 2017-07-03 | 0 / 473 | BENIGN 529,869 |
| 2017-07-04 | 127 / 473 | BENIGN 432,053, FTP-Patator 7,938, SSH-Patator 5,897 |
| 2017-07-05 | 87 / 495 | BENIGN 439,994, DoS GoldenEye 10,293, DoS Hulk 231,072, DoS Slowhttptest 5,499, DoS slowloris 5,796, Heartbleed 11 |
| 2017-07-06 | 96 / 472 | BENIGN 456,594, Infiltration 36, Web Attack - Brute Force 1,507, Web Attack - Sql Injection 21, Web Attack - XSS 652 |
| 2017-07-07 | 212 / 469 | BENIGN 414,270, Bot 1,966, DDoS 128,027, PortScan 158,930 |

All three Friday label names are absent from both earlier splits. Wednesday includes related denial-of-service activity, but only one capture day for those classes. Neither 2.8 million flows nor overlapping minute windows represent independent attack episodes. One Thursday and one Friday cannot estimate day-to-day uncertainty.

| Method | Bot hits / 162 | DDoS hits / 21 | PortScan hits / 29 |
|---|---:|---:|---:|
| Logistic regression | 64 | 14 | 11 |
| Random forest | 49 | 15 | 9 |
| XGBoost | 38 | 13 | 7 |
| LSTM | 29 | 15 | 3 |
| Balanced logistic | 103 | 15 | 26 |
| Compact MLP | 67 | 15 | 11 |
| Majority | 0 | 0 | 0 |
| Detector persistence | 94 | 19 | 18 |

These are conditional recalls for a binary forecast. It never predicts a future category. Class-specific false positives cannot be assigned to a category from its binary output. Continuing attack activity counts toward the metric, so these results do not measure advance warning of attack onset.

## Clock, features and leakage checks

A prediction at minute t uses ten completed bins ending at t and scores the single minute ending at t+5. Neither the intervening four bins nor labels enter the inputs. Raw totals are released after estimated flow completion plus a precision allowance, rounded upward. This assumes the timestamp denotes flow start and the recorded duration is trustworthy. Sensor export delays are unknown. Raw rows are frequently out of order on Monday through Wednesday. Reconstructing the observation clock precedes sorting. The Thursday morning CSV has 288,602 unparseable timestamp entries, including empty records. Raw row counts therefore overstate usable flows.

All five reconstructed day indexes were unique, strictly minute-spaced and had zero empty interior bins. Each day independently loses its first nine potential origins and last five origins. Nighttime gaps are excluded. The audit rebuilt all eight signals and target counts directly from the cleaned flows, checked equality with the stored minute features, verified target offset for every window, and checked that the saved scaler means match training history alone. No future-input leakage was found under the documented clock assumptions. Global duplicate checking uses full raw-row fingerprints including timestamps and annotations. Labels therefore participate in offline dataset cleaning, although they are excluded from inference. Fingerprint collisions and ambiguous minute precision remain limitations.

## Selection and improvement experiment

Original model parameters stayed frozen. The two challengers use a compact history representation: latest level, last-three-minute mean, ten-minute mean, and recent-minus-previous-seven-minute mean for each log-transformed signal. This tests different temporal scales without changing test origins. Balanced logistic weights counter the minority training target. A single 12-unit hidden layer with L2 regularization tests nonlinear interactions with limited training windows. Scaling and both fits use Monday–Wednesday only. These bundled variants do not isolate the causal contribution of each change.

For each learned method, maximize Thursday attack F1 on thresholds 0.05 through 0.95 in increments of 0.05. Ties take the lowest threshold. The forest’s Thursday F1 was 0.382 at 0.05, 0.397 at 0.10 and 0.381 at 0.15. At 0.50 it was zero. The same validation day selects both method and cutoff, which can make validation optimistic. Thresholds, sweeps and the learned winner are written to selection.json before Friday scoring. The original model and detector files remain unchanged.

## Reproduce and demonstrate

From the project root run the virtual environment’s Python with `audit_clock.py`, then `validate.py`, then `-m pytest -q`. Start both services with `start.py`. On a fresh machine first follow SETUP.md and generate the acquisition and training checkpoints. Data and models are local artifacts. The raw archive is identified in data/manifest.json. Original artifacts are snapshotted under data/validation/original. Machine-readable results and raw clock diagnostics are under data/validation. Open Model Insights to switch evaluation days and inspect the category breakdown. Use Live Simulation to present Friday recorded traffic and the uncalibrated five-minute forest score.


## Upload transformation and fixed feature experiment

All 469 Friday origins with observed targets reproduced the saved forest predictions within absolute tolerance 1e-12 from shuffled, label-free minute Parquet input. Five additional tail forecasts are explicitly marked unobserved. These five do not contribute to any reported Friday metric.

The detector challenger adds smoothed log directional byte and packet ratios and payload bytes per packet. The temporal challenger uses a class-balanced logistic model, historical levels and means, short-term change, within-window standard deviation, and six directional, per-flow and flag ratios. Models fit Monday through Wednesday. Thursday selected the temporal threshold. The detector uses its multiclass maximum-score decision collapsed to benign versus attack. Its ranking metrics use total attack probability. Average precision summarizes the PR curve. Confusion counts below are TN, FP, FN, TP.

| Model | Inputs | Thursday F1 | Friday precision | Recall | F1 | AP | ROC-AUC | Friday confusion counts |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Original flow detector | 9 | .103 | .975 | .294 | .452 | .672 | .711 | 412094, 2176, 203890, 85033 |
| Ratio flow detector | 12 | .101 | .975 | .294 | .452 | .705 | .740 | 412104, 2166, 204000, 84923 |
| Original five-minute forest | 80 | .397 | .437 | .344 | .385 | .519 | .516 | 163, 94, 139, 73 |
| Ratio and trend logistic forecast | 60 | .384 | .472 | .684 | .559 | .512 | .553 | 95, 162, 67, 145 |

Neither candidate exceeded its baseline on Thursday F1. The deployed models stay frozen. Friday had already been examined during earlier work, limiting its value as a fresh external test. The higher Friday recall of the temporal challenger came with 162 false positives. Run upload_experiment.py to reproduce the separate experiment. [Full validation and test metrics](upload_experiment_results.json).

A replay regression exposed occasional ROC-AUC drift among tied scores with parallel tree accumulation. The deployed forecasting forest now uses a single prediction thread to sum trees in fixed order. Inference on individual origins and a single batch both reproduced the archived ROC-AUC of 0.515885397547904. This changes the runtime prediction thread count and preserves the saved trees, threshold and evaluation files.
