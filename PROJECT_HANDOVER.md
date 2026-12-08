# AI-Based Network Attack Forecasting from Network Traffic Data

## Current application entry point

The app opens on Upload dataset. Datasets lists the persistent local library. Classification, forecasting and insights appear within the selected dataset. The earlier Overview, Live Simulation and model evidence sections are under CICIDS2017 benchmark. Live capture also has its own direct entry. [Upload platform architecture and API](UPLOAD_PLATFORM.md) describes the storage layout, components, processing contracts, limits and candidate datasets. [Feature experiment results](upload_experiment_results.json) contains the additional fixed comparison. The original models and validation reports are preserved. A local pre-transformation recovery snapshot is under .tools/pre-upload-20261203-183823.

## Run the demonstration

From the project root on the prepared Windows machine, run `.\.venv\Scripts\python.exe start.py`. Open http://127.0.0.1:5173. The launcher starts FastAPI on 8000 and Vite on 5173. Ctrl+C stops the pair. For a clean installation on another Windows x64 computer, follow SETUP.md for Python 3.12, Node 24, pinned dependencies, the CUDA or CPU PyTorch wheel, and the supplied archive. To keep the measured experiment identical, copy the verified data and checkpoint directories along with the source. Recreate training artifacts only in a separate reproduction workspace.

1. **Overview** shows five daily flow counts and the measured Friday forecasting result.
2. **Live Simulation** replays Friday’s completed flows, one recording minute per batch. Select 8× for a faster demonstration. Start, pause, resume or reset. Reset clears the session and returns to the beginning. A transient connection failure retries from the next unconsumed batch three times with backoff. Manual resume remains available. Navigation preserves replay progress within the page; refreshing starts a new session.
3. **Traffic Analysis** shows recorded class counts after preprocessing. These labels describe the recording.
4. **Attack Forecasting** plots model score by issue time. The target is the minute ending five minutes later. The first nine minutes build history. The final five targets fall beyond the capture. Both periods have explicit status and no score.
5. **Model Insights** compares Thursday and Friday metrics, shows Friday category coverage and validation permutation importance, and presents the separate flow classifier’s category results.

## Reading one batch

The flow classifier assigns a category to each newly completed flow. The detection count sums current non-benign classifications, including possible false positives. The independent forecast model reads ten completed minute bins and estimates future attack activity. Its output is an uncalibrated score; “Elevated” applies the learned model’s Thursday-selected threshold of 0.10.

The recorded annotation uses the current and preceding minute’s ground truth **after inference**. A new positive interval is a positive minute immediately after a negative minute. Continuing activity means two adjacent positive minutes. A gap between completed flows can split a single real attack into multiple intervals. This annotation cannot establish compromise onset. The forecast target includes new and ongoing activity. ATT&CK links describe hypotheses tied to detector categories.

## Architecture and data flow

| Layer | Implementation and interface |
|---|---|
| Acquisition and preparation | prepare.py verifies the companion MD5 and archive-member CRCs, saves SHA-256 hashes and preserved originals, and writes columnar flow files with Pandas, PyArrow and DuckDB. |
| Feature and training pipeline | forecast.py defines minute signals, chronological sequences and LSTM. train.py trains the models and saves their weights, scaler and evaluation in data/models. |
| Audit and comparison | audit_clock.py reconstructs aggregates and checks clocks. validate.py compares frozen models, challengers and baselines. data/validation contains the comparison and original snapshot. |
| Service | backend.py configures FastAPI, CORS, settings, upload inspection, SQLite health query and Uvicorn. replay.py supplies GET /api/results and WebSocket /api/replay. The replay reads Parquet and executes model inference. SQLite supports the health check. |
| Client | React, Vite, Axios, native WebSocket, Recharts, Lucide and Tailwind/CSS. src.jsx renders the five views. useReplay.js manages the session cursor. ValidationPanel.jsx displays saved comparison metrics. |
| Operations | start.py starts both local servers. requirements.txt and package-lock.json pin dependencies. .env.example documents settings. The service is designed for a local demonstration. |

## Dataset and observation clock

CICIDS2017 contains five weekdays of labeled flows from the July 2017 UNB capture. The timestamped GeneratedLabelledFlows archive supplies eight CSVs. The pipeline retained 2,830,425 of 3,119,345 parsed records after duplicate and validity checks. data/manifest.json records integrity details. data/audit.json counts duplicates, invalid records, and missing or infinite fields. Original downloads remain in data/original.

The pipeline normalizes labels, uses day-first timestamps and interprets ambiguous afternoon hours using the documented daytime sessions. It estimates availability by adding flow duration and a timestamp-precision allowance before rounding up to the minute. The forecaster sees completed flow counts, forward and backward packet totals, directional byte totals, SYN and ACK counts, and mean duration. Each day has its own minute grid. Windows stay within a single day. Labels, identifiers and attack schedules are excluded from forecast inputs.

## Models and training

Monday through Wednesday supply training examples. Thursday selects forecast thresholds and the learned model by attack F1. Friday supplies 469 eligible target minutes. Log-transformed inputs are standardized using training history. Logistic regression, a 100-tree random forest and an 80-tree depth-three XGBoost model use flattened histories. The PyTorch LSTM reads the ten bins sequentially with 24 hidden units and a linear binary head, trained for 30 epochs. The separate 70-tree flow classifier uses nine completed-flow measurements and caps training samples per category at 25,000. The RTX 4060 supported LSTM training. Saved checkpoints support CPU replay.

Additional validation compared balanced logistic regression and a compact neural network using multiscale temporal summaries, training-majority prediction and detector persistence. The latter carries a current detector flag forward five minutes. See MODEL_VALIDATION.md for all eight methods, thresholds, class support, confusion counts and category coverage.

## Results and presentation limits

The kept forest predicted 73 of 212 attack-positive Friday minutes. It missed 139, issued 94 false alarms and correctly cleared 163. Precision was 0.437, recall 0.344, F1 0.385, average precision 0.519 and ROC-AUC 0.516. Detector persistence attained F1 0.533 with 149 false alarms. Bot, DDoS and PortScan were absent as named categories from both training and validation. Present this as a working comparison of forecasting methods under a difficult temporal shift. Reliable early warning has not been demonstrated.

One capture week, overlapping windows, unknown export delay and coarse timestamps constrain interpretation. The number of flows overstates the number of independent attack events. Friday scores were already known before the retrospective validation exercise. Future work could reserve previously unseen sessions, specify an independently validated onset target, compare performance by incident and warning lead time, and assess calibration on separate data before operational use.

## Verification and artifacts

Run `.\.venv\Scripts\python.exe -m pytest -q` for environment, sequence and replay smoke tests. Build the frontend with `npm run build` or the local npm command in SETUP.md. With both services running, execute `.\.venv\Scripts\python.exe check_integration.py`. It checks HTTP handling, invalid cursor rejection, every Friday batch, chronological continuity after reconnects, annotation boundaries, warm-up, completion, reset, and parity with the saved forest confusion matrix and ROC-AUC. The build output is dist/. The launcher uses Vite’s development server and proxy for the local demonstration.

Keep data/flows.parquet, data/minutes.parquet, data/models and data/validation together. Model files use trusted local Python serialization. The data directory is ignored by Git; a source checkout alone lacks replay artifacts. METHODOLOGY.md documents the original transformations and MODEL_VALIDATION.md documents the follow-up experiment. No training step is necessary to run the prepared demonstration.

## Windows 11 live localhost demonstration

The separate Live Capture page uses Npcap, Scapy and the saved flow detector. The local HTTP generator binds only to 127.0.0.1:18765. The capture socket uses only Npcap's loopback device and a kernel filter requiring IPv4 TCP, both loopback addresses and the demo port. Parsed packet headers feed a bidirectional flow meter, then validated numeric rows feed detector.pkl. GET /api/live/status and WebSocket /api/live/ws expose counters and recent decisions. The single backend process owns the capture session. Browsers can reconnect to the same session. Capture continues across view changes until stopped or the backend exits.

### Demonstration script

1. Start the prepared application as described above. Open Live Capture and check the interface and status.
2. Select Start capture. If the driver is unavailable, follow SETUP.md. Wait for Capturing.
3. Choose Mixed connections and select Generate traffic. The service opens its listener only for the bounded test. The generator makes ten ordinary local HTTP requests with connection reuse and fresh connections.
4. Compare the successful request count with packet, completed-flow and classified-flow counts. Several requests may share a connection. Inspect class, model score, ports and local timestamp for recent flows. A model attack prediction on this benign workload is a possible false positive.
5. Try Single request or Repeated requests. Stop traffic cancels the generator. Stop capture also stops generation and marks outstanding partial flows unclassified. Starting a new capture resets capture counters.
6. Open Live Simulation to demonstrate historical Friday replay separately. Attack Forecasting displays only replay forecasts.

### Validation and operating limits

The driver-independent tests cover directional features, timeout, malformed and incomplete flows, duplicate observations, real saved-model inference on constructed packets, bounded real HTTP, the missing-driver WebSocket state, singleton start and repeated stop. The localhost integration probe made ten successful real HTTP requests on the development machine. After installation of signed Npcap 1.90, the mixed HTTP check captured 89 loopback packets and completed seven flows. The saved detector classified all seven as BENIGN. There were zero attack predictions and zero unclassified flows. Run check_live.py after driver installation to obtain actual capture results. check_integration.py verifies Friday replay independently.

New files are live_capture.py (service and API), live_flows.py (feature extraction), LiveCapture.jsx (dashboard), test_live_capture.py (automated tests) and check_live.py (local end-to-end probe). backend.py registers and shuts down the service. src.jsx adds navigation. SETUP.md and METHODOLOGY.md document driver installation and compatibility.


## Upload release verification

The full suite passed 21 tests, including a 100,001-row CSV, interrupted intake cleanup, independent model contracts, invalid fields, shuffled and gapped histories, session boundaries, timestamp rounding, batch consistency, dataset isolation, restart recovery and deletion. The Vite production build succeeded with a bundle size advisory. An isolated Edge session exercised file selection, field confirmation, both models, result tables, reopening and navigation. A real two-server restart preserved the stored Friday upload analysis and its five unobserved tail forecasts. Historical replay verified 483 batches, 469 evaluable forecasts, two resumes, reset and the archived metrics. Physical Npcap loopback capture completed 10 controlled HTTP requests, observed 89 packets and classified 7 completed flows. The probe consumed live WebSocket updates. SHA-256 comparisons found zero differences between the original model and validation directories and their recovery snapshots.
