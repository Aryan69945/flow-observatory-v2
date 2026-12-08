# CICIDS2017 forecasting and replay

## Reproduce

Run from the project directory using the existing virtual environment. Place the supplied ZIP and MD5 side by side. The optional argument to prepare.py is their directory (default Downloads).

```powershell
.\.venv\Scripts\python.exe prepare.py
.\.venv\Scripts\python.exe train.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe start.py
```

The frontend is served at http://127.0.0.1:5173. Model Insights uses the full metrics report at /api/results. Live Simulation starts a fresh Friday session per WebSocket connection. One batch represents one recorded minute. Stop closes that replay. Replay sends aggregated flow counts and model classifications without exposing packet payloads.

## Acquisition and quality

The user supplied the timestamped GeneratedLabelledFlows archive described by UNB. prepare.py checks the companion MD5, preserves both originals, verifies ZIP CRCs during extraction and records archive and member sizes and SHA-256 digests in data/manifest.json. The member paths in the manifest retain the original directory spelling. The extracted files use the CSV basenames.

CSV text is decoded with Latin-1. Headers are trimmed. data/audit.json counts raw labels and common empty, NaN and infinite values by column before filtering. Duplicate detection uses a 64-bit fingerprint of every parsed field, including identifiers and timestamps, across chunks and files. Counts apply to parsed records. A fingerprint collision is possible. The duplicated forward-header-length field and all raw rate fields are excluded. Web attack label separators are normalized. Flow duration, directional packet and byte counts, SYN/ACK counts, destination port and protocol are required finite nonnegative values. Unparseable time, blank labels and invalid selected features are rejected. No rate imputation is necessary. The retained label counts in the training report expose class imbalance.

## Observation clock and targets

Times use the local capture clock with day-first parsing. Within the documented daytime sessions, hours 1–7 are interpreted as afternoon. Flow totals become observable only when a flow finishes. Add the reported duration in microseconds and a timestamp precision allowance (60 seconds for minute resolution and one second for second resolution), then round up to the next minute boundary. This conservative convention can shift activity later than the underlying attack. The task forecasts attack-labeled **completed flows**, not the onset of a compromise. Exact packet ordering inside a minute cannot be recovered from this archive.

Group available flows into minute bins. Empty interior bins have zero observations and counts. Windows restart each day. Ten completed bins supply counts, directional packet and byte totals, SYN/ACK totals and average duration. The target is whether the single bin five minutes beyond the last input contains any labeled attack. Neither identifiers, labels, current detector decisions, attack schedules nor future bins are forecast inputs. Day boundaries partition both windows and targets. Monday through Wednesday train, Thursday selects the model and threshold, and Friday measures generalization to later traffic.

## Models and interpretation

All four forecasters use the same inputs, target and chronological splits. Train-only standardization follows log1p. Logistic regression, random forest and XGBoost flatten the ten-bin history. The LSTM reads it in order. Model checkpoints and scaler live in data/models. Thursday attack F1 selects a threshold on a 0.05 grid for each model and then selects the deployed model. Scores are uncalibrated. Model Insights reports precision, recall, F1, ROC-AUC and confusion counts. The JSON report retains both classes and validation and test results. Feature importance measures the validation F1 drop after permuting an entire signal history across windows with a seeded shuffle. Correlated signals and the single validation day limit interpretation.

A separate random forest classifies each newly available flow. The training set caps each training category at 25,000 flows. Every retained Friday flow enters detector evaluation. A non-benign classification creates a detection. The level displayed in replay uses the forecast threshold. Friday contains attack categories unseen during training, so a detector can flag unusual traffic while assigning an incorrect category. ATT&CK links provide category-level hypotheses for predicted FTP/SSH password guessing (T1110) and named service-exhaustion DoS classes (T1499). They do not independently establish adversary behavior.

Dataset citation: I. Sharafaldin, A. H. Lashkari and A. A. Ghorbani, “Toward Generating a New Intrusion Detection Dataset and Intrusion Traffic Characterization,” ICISSP 2018. [UNB dataset](https://www.unb.ca/cic/datasets/ids-2017.html). [MITRE T1110](https://attack.mitre.org/techniques/T1110/). [MITRE T1499](https://attack.mitre.org/techniques/T1499/).


## Experimental localhost flow classification

This mode measures IPv4 TCP packets exchanged with the dedicated loopback HTTP service. A connection key is the loopback address pair, client and service ports, and TCP protocol. The initiating client SYN defines forward direction; distinct ports distinguish endpoints sharing an IP address. Live rows use the nine detector columns in prepare.FEATURES order: elapsed capture microseconds, forward and backward packet counts, forward and backward TCP payload bytes, first-packet SYN and ACK indicators, destination port and protocol. Payload size uses IP total length minus measured IPv4 and TCP header lengths. No missing feature is imputed. The saved random forest consumes unscaled features and supplies its original class names and highest predict_proba score.

CICIDS2017’s historical extractor counted SYN/ACK flags only on the first packet and ended primary TCP flows at the first FIN or the 120-second boundary. The live meter includes the first FIN, treats a 120-second timeout as unclassified, and excludes teardown appendices from classification. It requires a witnessed client SYN and server SYN-ACK. RST, partial, malformed or interrupted flows can remain unclassified. Counts include legitimate retransmissions; adjacent exact duplicate packet bytes with identical capture timestamps are counted separately and excluded from the flow. Only metadata and a temporary packet digest are retained. Timing and segmentation can differ on Windows loopback. Equivalent measurements and an exact column-order check allow experimental inference; predictive validity on localhost has not been established. IAT statistics are outside this detector schema. [CICIDS2017 extractor analysis](https://intrusion-detection.distrinet-research.be/WTMC2021/extended_doc.html).

The generator runs single, repeated, fresh-connection or mixed HTTP patterns with at most ten requests, half-second spacing and a 20-second deadline. The live chart counts observed packets per wall-clock second. Its measurements cover one test port. That limited observation cannot supply the trained forecaster’s whole-network minute history, so live forecasting is unavailable. No recorded scores are displayed in Live Capture.

## Uploaded inference

[Upload contracts and inference methodology](UPLOAD_PLATFORM.md) covers the two versioned profiles, source-row preservation, timestamp availability, session boundaries, validation, coverage and independent label-free inference. An upload can yield additional predictions at the recording tail. Retrospective benchmark comparisons include only observed targets.
