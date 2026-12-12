# Flow Observatory v3 — project guide and handoff

**Start here if you have never seen the project.** Flow Observatory is a college mini project about detecting and forecasting suspicious activity. It has two demonstrations. In one, you upload a network recording, replay it minute by minute and see what machine-learning models infer. In the other, you use a working local banking website and watch its dashboard react to actual API requests. The two demonstrations use different data, different clocks and different definitions of risk.

This guide covers the v3 application published on the main branch of [flow-observatory-v2](https://github.com/Aryan69945/flow-observatory-v2). The original [v2 tag](https://github.com/Aryan69945/flow-observatory-v2/tree/v2) preserves the earlier application. A fresh checkout needs the local setup and artifacts described in section 9.

## 1. What a visitor sees

| Dashboard page | What you can do |
|---|---|
| Overview | Read the introduction to recorded traffic and the live demo bank. This is the opening page. |
| Upload dataset | Submit a compatible CSV or Parquet file. The app inspects its structure and recognizes standard project columns automatically. |
| Datasets | Reopen a stored dataset, preview its rows, check eligibility and run or inspect saved analyses. |
| Custom Data Simulation | Select an uploaded recording and its completed analysis. Play, pause, resume, reset or change playback speed from 1× to 8×. Each step shows a recorded minute with completed flows, flagged flows and any available saved risk. |
| Banking API | Open Juniper Bank, see the monitor connection and queue, view one live website activity graph, and read the latest 20 requests by time, method/route and actor. |

Earlier screenshots and documents use names such as *Live simulation*, *Attack forecasting*, *CICIDS2017 benchmark*, *Live capture* and *Scenario replay*. The v3 sidebar has the five entries above. Some earlier services, models, test programs and React components are still in the repository. The active entry point is `src.jsx`, which renders `UploadWorkspace.jsx`.

## 2. Three numbers people often confuse

| Output | Question it answers | How to read it |
|---|---|---|
| Detected flows in a replay minute | How many completed connections did the flow classifier label as an attack class? | A count of model decisions. A flow can be missed or assigned the wrong family. Ground truth is optional on an upload. |
| Attack risk in Custom Data Simulation | Given ten completed minutes, how much support does the saved model give to attack activity in the fifth future minute? | An uncalibrated Random Forest score displayed as a percentage. The card says **+1 minute**. The model contract and stored target are **+5 minutes**. |
| Current activity risk index in Banking API | How concentrated were repeated sign-in, registration-preview or quota rejections in the last ten seconds? | A rule-based observation between 0.01 and 1.00. A high value describes requests the bank has already processed. It does not establish an attacker's intent or provide a calibrated one-minute forecast. |

**Example of the clock difference.** If the replay input ends at 16:14, it uses the ten minute-end records from 16:05 through 16:14. The saved forest target is the individual minute ending at 16:19. The v3 replay display advances its label to 16:15. Changing that label never retrained the model. A score of 0.80 on that card cannot be used as evidence of an 80% attack probability at 16:15. Separately, a bank index of 0.80 means the recent HTTP outcomes met the activity formula below. Replaying a high-scoring CSV supplies no observations to the live bank graph.

## 3. System architecture

| Process | Default address | Main responsibilities |
|---|---|---|
| React/Vite dashboard | `http://127.0.0.1:5173` | Navigation, file transfer, analysis polling, recorded playback, Recharts activity chart and live request table. Vite proxies API and monitor traffic. |
| Main FastAPI service | `http://127.0.0.1:8000` | Owns the upload library, model eligibility, analysis jobs, stored results and historical replay services. API documentation at `/docs`. |
| Juniper Bank | `http://127.0.0.1:8011` | Serves the separate bank website and the REST endpoints that the UI, terminal and Postman call. Executes banking operations and records redacted events. |
| Banking monitor | `http://127.0.0.1:8012` | Reads completed bank events, tracks telemetry health, computes activity, runs available model experiments and streams snapshots to the dashboard. |

**Recorded path:** file → local upload storage → schema inspection and column mapping → model analysis worker → saved result tables → replay. Upload replay reads paginated results from HTTP endpoints. A separate historical benchmark replay service uses WebSockets.

**Bank path:** browser, Postman or terminal → bank REST endpoint → actual response and event row in SQLite → monitor reads new rows → rolling activity calculation → WebSocket → graph and request history. No upload is needed for this path.

**Packet-capture path:** on supported Windows systems, Npcap and Scapy can separately observe IPv4 loopback TCP connections on bank port 8011. The flow meter measures duration, directional packets and payload bytes, and can pass eligible completed flows to the saved detector. The visible banking graph gets its values from the HTTP event path. Captured packets and HTTP requests have different units. One persistent TCP connection can carry multiple requests.

The stack includes Python 3.12, FastAPI, Uvicorn, Pydantic, SQLAlchemy, SQLite, PyJWT, NumPy, Pandas, DuckDB, PyArrow, scikit-learn, XGBoost, PyTorch, Transformers and Scapy. The frontend uses React, Vite, Tailwind CSS, Recharts, Lucide React, Axios and browser WebSockets. Model training can use CUDA where supported. The core tabular models run on CPU.

## 4. Historical data and preparation

The study uses the University of New Brunswick's **CICIDS2017** labelled flow exports for July 3–7, 2017. A flow is one summarized network exchange with measurements in both directions. A packet is an individual network transmission. A minute can contain thousands of completed flows. A bank API event is a separate application-level record. [Official dataset description](https://www.unb.ca/cic/datasets/ids-2017.html)

The original installation used the supplied `GeneratedLabelledFlows.zip` and matching MD5 file. The archive is 283,876,488 bytes and its recorded SHA-256 is `7bdbef286f8893f31c6db12105fa097fa5c2dcc6733179037a08129d150ea27a`. The preparation pipeline keeps the originals, checks the companion checksum and member CRCs, and records source paths, sizes and SHA-256 digests in `data/manifest.json`.

1. Decode the eight CSV members with Latin-1, trim header whitespace and normalize inconsistent web-attack label separators.
2. Audit empty, nonfinite and malformed values. Fingerprint whole raw rows across files to identify duplicates. Require a parseable timestamp, a usable label and valid selected flow measurements for the historical study. Thursday morning alone had 288,602 unparseable timestamp entries including empty records.
3. Interpret the original local daytime capture clock using day-first dates and an afternoon correction. Estimate when a flow's totals became available using its start, duration and source timestamp precision. Add one second for second-resolution stamps or 60 seconds for minute-resolution stamps, then round up to a minute boundary.
4. Sort by the reconstructed observation clock, aggregate flows by completed minute, restart at day boundaries and build ten-minute histories. The historical audit found no empty interior minute in the five reconstructed days. User uploads have different gap handling described in section 6.
5. Split by day before fitting, scaling or selecting thresholds. Hindsight labels are used for historical training and evaluation. Forecast inputs exclude labels, future rows, identifiers, attack schedules and current detector decisions.

| Date | Role | Attack-positive / eligible forecast targets | Recorded attack families |
|---|---|---:|---|
| Mon, July 3 | Train | 0 / 473 | Benign day |
| Tue, July 4 | Train | 127 / 473 | FTP-Patator and SSH-Patator |
| Wed, July 5 | Train | 87 / 495 | Multiple DoS variants and 11 Heartbleed flows |
| Thu, July 6 | Validation and threshold selection | 96 / 472 | Infiltration and web attacks labelled Brute Force, SQL Injection and XSS |
| Fri, July 7 | Held-out historical evaluation | 212 / 469 | Bot, DDoS and PortScan |

The Friday attack label names are absent from both earlier splits. Wednesday has related DoS behavior. Overlapping windows from a single attack episode are correlated. The experiment therefore gives much less evidence about new attacks than the raw number of flows might suggest. Friday's results are already known to the project. Future model selection needs separate validation data.

## 5. Models, evaluation and what failed

### Current-flow classification

A multiclass Random Forest takes nine values from each completed flow, in this order. These names also identify the usual upload columns.

    Flow Duration                   Total Fwd Packets
    Total Backward Packets          Total Length of Fwd Packets
    Total Length of Bwd Packets     SYN Flag Count
    ACK Flag Count                  Destination Port
    Protocol

Duration is in microseconds. Packet counts and payload-byte totals are directional. The project contract treats the flag fields as first-packet indicators. Historical exporter parity is a documented limitation. The detector uses 70 trees, maximum depth 18, a fixed seed and up to 25,000 fitting flows per training class. The predicted class with the largest vote wins. Any predicted attack class counts as a binary detection.

| Binary flow metric | Thursday | Friday |
|---|---:|---:|
| Accuracy | 99.27% | 70.70% |
| Attack precision | 12.57% | 97.50% |
| Attack recall | 8.66% | 29.43% |
| Attack F1 | 0.103 | 0.452 |
| Exact category accuracy, including BENIGN | 99.23% | 58.60% |

Friday had **85,033 true positives, 2,176 false positives, 203,890 false negatives and 412,094 true negatives**. The model called 158,226 of 158,930 PortScan flows BENIGN and all 1,966 Bot flows BENIGN. It called 84,100 DDoS flows “DoS Hulk”, a known training class. That last example counts as successful binary detection and incorrect family identification. Full per-class support, matrices, error pairs and feature quantiles are in `diagnostics/flow_errors/`.

### Future-minute forecasting

Each history has **10 rows × 8 signals**. The signals are flow count, forward packets, return packets, forward bytes, return bytes, SYN flags, ACK flags and mean flow duration. Counts are summed per minute. Duration is averaged. The target is whether at least one attack-labelled completed flow appears in the single minute ending five minutes after the last input.

Inputs use `log1p` and training-only standardization. Logistic regression, Random Forest and XGBoost flatten the time window. The LSTM reads it in sequence with 24 hidden units and one output. The forecasting forest has 100 trees and minimum leaf size 4. XGBoost has 80 trees of depth 3. A Thursday F1 sweep examined thresholds 0.05 to 0.95 in increments of 0.05. The selected original learned forecaster is the Random Forest at **0.10**. That cutoff is a validation decision threshold, independent of whether the UI shows a score as a percent.

| Method | Thu F1 | Fri precision | Fri recall | Fri F1 | Fri average precision | Fri ROC-AUC | Fri TN / FP / FN / TP |
|---|---:|---:|---:|---:|---:|---:|---|
| Logistic regression | .300 | .471 | .420 | .444 | .510 | .523 | 157 / 100 / 123 / 89 |
| Random Forest | .397 | .437 | .344 | .385 | .519 | .516 | 163 / 94 / 139 / 73 |
| XGBoost | .327 | .513 | .274 | .357 | .522 | .524 | 202 / 55 / 154 / 58 |
| LSTM | .218 | .627 | .222 | .328 | .558 | .578 | 229 / 28 / 165 / 47 |
| Balanced logistic challenger | .391 | .457 | .679 | .546 | .520 | .515 | 86 / 171 / 68 / 144 |
| Compact MLP challenger | .348 | .525 | .439 | .478 | .553 | .546 | 173 / 84 / 119 / 93 |
| Majority baseline | .000 | .000 | .000 | .000 | .452 | .500 | 257 / 0 / 212 / 0 |
| Detector persistence baseline | .402 | .468 | .618 | .533 | .462 | .519 | 108 / 149 / 81 / 131 |

**Plain-language result.** Of 212 Friday attack-positive target minutes, the forecasting forest flagged 73 and missed 139. It also flagged 94 benign minutes. Its hits included 49/162 Bot, 15/21 DDoS and 9/29 PortScan target minutes. Persistence carries the current detector decision forward and beat every learned method on Thursday F1. Frequent ongoing attack minutes make predicting continued activity easier than predicting the first minute. The evidence supports presenting a working prediction pipeline with weak generalization. It cannot establish dependable advance warnings.

Feature importance in the original forecast report measures the change in Thursday F1 after shuffling a signal's entire history. Correlated features can share importance. Separate experiments tried directional packet/byte ratios, bytes per packet, shorter-term changes and class balancing. The ratio flow detector improved Friday average precision from .672 to .705 while leaving binary F1 at .452. These are experiments, and the original checkpoints were preserved. ATT&CK mappings such as T1110 for password guessing and T1499 for service exhaustion are possible interpretations of predicted categories. They are not independent evidence of an attack.

## 6. How to use your own recording

1. Open **Upload dataset**, select a CSV or Parquet, then open its inspection page. The limit is 64 MiB and 2,000,000 records per file. Matching project headers supply the default feature mapping. You can use an unlabelled file without a “safe/attack” column.
2. Select **Classify flows**, **Forecast risk** or **Run both**, depending on eligibility. Classification requires the nine per-flow features. A file with one row per completed minute and all eight aggregate signals can support forecasting alone. Per-flow records can support both if they also carry usable time information.
3. Let the analysis finish, then open **Custom Data Simulation** and select the dataset and saved analysis. Each playback step advances an observed minute. A ten-minute warm-up is expected. A saved classification analysis alone cannot supply forecasts.
4. Interpret the recorded totals and predictions separately. A nonzero detected-flow count is the classifier's opinion. A target marked “observed” means the file has continuous valid time coverage through the target. Accuracy requires independent ground truth aligned to that exact target.

Uploads are sorted by session and completed UTC minute. A missing bin, duplicate aggregate minute, invalid minute or session boundary breaks the ten-minute history. An unlocatable row can make the file ineligible for forecasting. A missing port can make an individual flow unclassifiable while other fields still support aggregation. Duplicate raw upload rows are counted and retained because identical records may describe distinct flows. Automatic mapping assumes the exporter really uses the project's units, directional definitions and timestamp convention.

The library uses `data/uploads/library.sqlite3`. Per-dataset directories contain original bytes and a normalized Parquet table. Per-analysis directories store the frozen configuration and requested result tables. Computation uses a worker subprocess, DuckDB sorting, batched inference and staged publication. A restart marks interrupted analyses failed. The upload regression check reproduced the original 469 Friday forecasts from shuffled, unlabelled minute data within absolute tolerance 1e-12. Five extra tail forecasts lacked observed future targets and were excluded from evaluation.

## 7. Juniper Bank and the live activity graph

This is a functional local banking application with two roles. An administrator manages demo accounts. Holders sign in, read their balance and ledger and make transfers through the UI or API. JWT authenticates requests. SQLAlchemy persists accounts, transfers and events in SQLite. Transfers use integer cents, validate the recipient and available funds, and use a request ID so a retry with the same payment does not debit the account twice.

Examples of business routes are `POST /v1/login`, `GET /v1/accounts/{uid}`, `GET /v1/ledger` and `POST /v1/transfers`. Separate local demo endpoints validate a signup preview or serve a quota-limited statement preview. The latter is a read-only example of a bank service with a small request allowance.

Middleware observes completed `/v1/` operations. An event can include start/end time, route template, method, actor or anonymous bucket, response status, body size, recognized field names, coarse amount category, ownership relation and whether authentication was supplied. Request field names can appear as features. Raw passwords, bearer-token values and full banking request bodies are not the monitor's model input. The graph uses a narrow subset of this telemetry.

**Exact calculation in v3.** Once sampled, let N be the number of observed bank requests completed in the last ten clock seconds. Count three outcomes separately within that same window. Let M be the largest of those three counts.

| Count | Endpoint and outcome |
|---|---|
| Failed sign-ins | `/v1/login` returned 401 |
| Statement quota rejections | `/v1/demo/statement-preview` returned 429 |
| Invalid signup previews | `/v1/demo/signup-preview` returned 422 |

    current_activity_index = max(0.01, (M - 1) / max(10, N))

For 20 successful requests, M is zero and the index stays at 0.01. One failed sign-in also stays at 0.01. If 19 of 20 requests in the same ten seconds are quota rejections, the index is 18/20 = **0.90**. A mixture of rejection kinds uses the largest same-kind count. The 0.01 idle floor is a display convention. These numerical examples illustrate the formula.

The dashboard plots up to five minutes of samples from the current view. Scores expire after three seconds. A disconnect, stale observation, unhealthy bank or processing backlog can leave a gap. A healthy idle bank shows the floor. The monitor polls bank health separately so heartbeats do not create fake banking activity. HTTP status codes are omitted from the visible request table and scenario terminal output, but the activity formula explicitly uses them. A high chart value after rejected requests is a demonstration of reaction to observed outcomes.

### Demonstrate from Windows or VS Code

Open the project folder in VS Code. Open a **PowerShell** terminal in that folder. On the prepared machine run:

~~~powershell
.\Run-Banking.cmd
~~~

Open `http://127.0.0.1:5173`, choose **Banking API**, and keep the dashboard visible. Open `http://127.0.0.1:8011` to use the bank itself. In a second terminal in the project folder, run one scenario at a time. Leave about 11 seconds after each burst for the ten-second window to clear.

| PowerShell command | Actual activity | Expected index behavior with healthy isolated telemetry |
|---|---|---|
| `.\bank-traffic.cmd normal` | Six signed-in account/ledger reads | Stays at the floor on successful reads |
| `.\bank-traffic.cmd busy-normal` | 48 sequential signed-in reads | Stays low even though request volume increases |
| `.\bank-traffic.cmd sign-in-typo` | One mistyped sign-in followed by a successful retry | Stays low |
| `.\bank-traffic.cmd ddos` | 55 paced local statement previews exercise a small demo quota | Rises while 429 responses cluster |
| `.\bank-traffic.cmd brute-force` | 55 rejected sign-ins reuse a single invalid fixture for one nonexistent identity | Rises while 401 responses cluster |
| `.\bank-traffic.cmd failed-signup` | 55 invalid registration form previews | Rises while 422 responses cluster. No accounts are created. |

The two attack-named commands demonstrate quota pressure and repeated sign-in rejection on the demo bank. They neither demonstrate a distributed outage nor recover a password. Timing and other traffic affect the exact peak. The CLI prints each request's sequence number, method and route. The recent-request table shows actual received operations and actors. An unauthenticated local actor is not a reliable identity for an individual physical device.

## 8. Other experiments retained in the project

These explain references to “+1 minute”, account scores and packet counts in older project notes. Each had its own input, target and evaluation.

| Experiment | Inputs and target | Measured result and limitation |
|---|---|---|
| REST account anomaly and forecasting | A frozen Google BERT-Tiny encoder with 4,385,920 loaded parameters embeds a redacted request. A normal-training reference supplies anomaly distance. A 32-unit LSTM with 6,214 additional parameters uses up to 32 requests from ten minutes of history. Heads estimate the next request and five individual future minutes. | Synthetic splits used separate databases, random seeds and 48/24/28 train/validation/test holders, 40 actions each. Next-request AP .7264, 64/79 positives detected, 35 false alerts among 957 normal requests, **0/12 first violations warned in advance**. Offline timing was simulated. |
| Repeated-rejection forecast | Completed bank requests predict whether a request in the next 60 seconds belongs to a burst of login or quota rejections. | 2,637 earlier training decisions and 639 later validation decisions, 78 validation positives. ROC-AUC .783 and AP .510. Repeated scripted sessions limit independence. This model has a different horizon and target from the visible index. |
| Denied-account-read forecast | Recent holder history, including transfer validation failures, estimates a denied account read in the next minute. | Earlier exploratory model fit 16 eligible points and had validation ROC-AUC .561. A later cohort used 64 training holders/396 forecast times and 32 validation holders/196 times. ROC-AUC .673, AP .548, Brier .194. In live trials the score rose to .773 before one denial and also rose to .773 in a matched session that recovered successfully. |
| Bank-port network state-transition model | Compact 3,322-parameter CICIDS2017 model takes ten minutes of flow counts, directional packets, directional bytes and mean duration. It generates distinct +1 through +5 minute outlooks and supports grouped feature explanations. | On 469 Friday windows, the +5 output had 72 true alerts, 83 false alerts, 140 misses, F1 .392 versus .411 for its logistic comparator. It warned before 3 of 9 eligible onsets. Transfer to live banking traffic is unvalidated. |

**Historical/live parity investigation.** A controlled capture fed the same 44 IP packets into the deployed live meter and an archived CICFlowMeter V2 reference. The reference emitted seven records and the live meter four. Four records matched by endpoint and start time. Three were eligible for live scoring and all three were labelled BENIGN. Their input vectors differed from the historical reference. A likely serialized flag-column discrepancy and different handling of connections whose endpoints share an IP explain important differences. This comparison diagnoses measurement compatibility. It provides no estimate of live attack detection accuracy. See `diagnostics/feature_parity/REPORT.md`.

## 9. Reproducing and diagnosing the project

**Prepared laptop.** Use the existing virtual environment and `Run-Banking.cmd` for the full demo. The launcher runs banking setup, reuses services responding on the expected ports, starts missing processes and stops the children it launched on Ctrl+C. The shorter `.\.venv\Scripts\python.exe start.py` launches the network backend and dashboard. A dashboard started that way can load while the banking monitor is offline.

**Fresh Windows x64 checkout.** The release targets Python 3.12 and Node.js 24 with npm 11. From the repository root:

~~~powershell
py -3.12 -m venv .venv
$projectPython = '.\.venv\Scripts\python.exe'
& $projectPython -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
& $projectPython -m pip install -r requirements-banking.txt
npm ci
& $projectPython -m pip check
.\Run-Banking.cmd
~~~

The banking requirements include the base requirements. The documented NVIDIA alternative uses the PyTorch `cu128` index for compatible drivers and hardware. The original laptop has an RTX 4060. First-time bank setup needs access to the pinned compact encoder and time to generate the isolated fixtures and model heads. The bank initializes its local database and generates credentials locally. For the optional Alice/Bob demo holders, run `.\.venv\Scripts\python.exe -m banking.demo_accounts` after the bank starts. A clone will have its own accounts.

**Historical reproduction.** Obtain the matching labelled archive and checksum. With both in Downloads or a directory supplied to `prepare.py`, the study sequence is `prepare.py`, `train.py`, `audit_clock.py`, then `validate.py`, using the project Python. Reproduce in a separate checkout when preserving the original deployment. Upload and live inference verify the deployed model hashes against `model_contract.json`. Exact reproduction of that deployment requires matching trusted files in `data/models/`, including the flow detector, forecast models, scaler and report. A newly trained file can have a different digest. The source release excludes raw datasets, banking databases, credentials and generated model binaries.

**Checks available to the next maintainer**

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
node --test websiteRisk.test.js
npm run build
~~~

The full Python suite has tests that depend on prepared data or artifacts. With the relevant services running, `check_upload_ui.py` exercises the browser upload path and `check_integration.py` exercises service integration. `check_live.py` is for the separate localhost capture demo and needs its capture prerequisites. The project includes targeted tests for bank operations, forecast timestamps, upload contracts and live flow behavior. The numerical findings above come from saved evaluations. Preparing this handoff did not rerun training or produce new benchmark or live measurements.

| Symptom | Where to look first |
|---|---|
| Upload succeeds but no simulation data appears | Open the selected dataset, check model eligibility, run the appropriate analysis and wait for completion. Confirm timestamps and ten consecutive completed minute bins. |
| Upload model fails integrity checks on a fresh clone | Compare the model directory with the trusted hashes in the contract. The repository ships the contract separately from the generated weights. |
| Live graph stays at .010 during many successful reads | This is expected. Successful volume alone supplies no same-kind rejection burst to the activity formula. |
| Requests appear but the graph has a gap | Check bank health at port 8011 `/health` and monitor status at port 8012 `/bank-monitor/status`. Look for a disconnect, stale samples or a queue. |
| HTTP requests appear but there are no packet measurements | These are independent paths. Inspect Windows Npcap loopback availability, capture permissions, port 8011 and eligible completed TCP flows. The network temporal path also needs ten complete minute bins. |
| PyTorch import fails on Windows with WinError 126 | Verify the selected virtual environment and matching Microsoft Visual C++ runtime and PyTorch build as described in the setup material. Fix the import before investigating model predictions. |

## 10. File map for the next conversation

| Files or directories | What to look for |
|---|---|
| `src.jsx`, `UploadWorkspace.jsx`, `UploadPlayback.jsx`, `style.css` | Active dashboard, sidebar, upload actions, replay controls, display label and styling |
| `Banking.jsx`, `SiteRisk.jsx`, `websiteRisk.js` | Banking WebSocket connection and retry, latest-request table, clock and missing samples, graph and displayed index |
| `backend.py`, `upload_api.py`, `upload_limits.py`, `upload_engine.py`, `upload_worker.py` | HTTP routes, upload bounds, per-dataset library, workers, contracts and inference |
| `prepare.py`, `forecast.py`, `train.py`, `replay.py` | Historical ingestion, feature order, sequence offsets, frozen training setup and model loading |
| `audit_clock.py`, `validate.py`, `upload_experiment.py` | Leakage and timing audit, validation-only selection, baselines and feature experiments |
| `banking/app.py`, `banking/bank.html`, `banking/launch.py`, `banking/setup.py` | Banking service, UI, local startup and model provisioning |
| `banking/monitor.py`, `banking/activity.py`, `banking/send_requests.py` | Monitor pipeline, exact current activity formula and bounded terminal demo scenarios |
| `banking/model.py`, `banking/dataset.py`, `banking/network_world.py`, `banking/request_pressure.py`, `banking/denial_features.py` | Distinct historical bank experiments, training fixtures, targets and feature definitions |
| `live_capture.py`, `live_flows.py`, `banking/network_capture.py` | Packet observation, connection reconstruction, feature extraction and bank-port capture |
| `model_contract.json`, `model_manifest.json`, `data/models/` | Deployment digest inventory, feature order, window, true horizon, cutoff and trusted local numerical artifacts |
| `data/manifest.json`, `data/audit.json`, `data/flows.parquet`, `data/minutes.parquet`, `data/validation/` | Local acquisition evidence, cleaning audit, prepared records, validation outputs and original snapshots |
| `diagnostics/flow_errors/`, `diagnostics/feature_parity/` | Confusion matrices, support, distributions, historical/live comparison evidence |
| `SETUP.md`, `METHODOLOGY.md`, `MODEL_VALIDATION.md`, `UPLOAD_PLATFORM.md`, `BANKING_DEMO.md`, `Five-Bank-Scenarios.txt` | Detailed setup, scientific reports, upload specifications and scenario commands. Older screenshots and menu descriptions can differ from v3. |

Useful service endpoints include `GET /api/health` on 8000, `/api/datasets` for upload and library access, and per-dataset `/preview`, `/compatibility` and `/analyses` routes. A completed analysis has paginated `/flows`, `/forecasts`, `/analytics` and `/replay/minutes` results as applicable. The monitor exposes `/bank-monitor/status`, `/bank-monitor/evaluation` and WebSocket `/bank-monitor/ws`. The bank has its own `/health` and `/docs`.

## 11. What to say in a presentation and what could improve

**A short introduction you can use:** “We built one dashboard with two demonstrations. First, we replay recorded network flows. One model classifies connections that have finished, and another uses the last ten minutes to forecast a future traffic state. We tested that forecast chronologically and found that it misses many attack minutes on a different day. Second, we run a real local banking API and show how its activity changes when requests repeatedly encounter authentication, form or quota controls. That graph lets us observe the bank responding live.”

The most useful next step for the upload page is to align its label and stored target. An authentic +1 forecast requires a separately trained and validated +1 target, its own threshold and identified artifacts. For the banking page, a genuine early-warning demonstration would require a separate, clearly named future outcome, issue times preceding the outcome, unseen sessions, matched benign recoveries and comparison with a simple persistence baseline. The current activity index already answers the distinct question of what happened recently.

For scientific follow-up, collect more independent capture days or bank sessions, evaluate first onsets separately from ongoing attacks, measure false alarms during busy benign operation, check calibration on a new population and resolve exporter feature mismatches before deployment. Preserve the historical split and original checkpoints. The project has no demonstrated operational accuracy for predicting fraud, identifying malicious individuals or confirming attacks on arbitrary live networks.

## 12. Using this file with another ChatGPT conversation

Upload this Markdown file, then ask: **“Using this v3 handoff, explain the project to a new teammate. Walk through one uploaded recording and one live bank request, say where each displayed number comes from, then help me with my next question.”** For a code change, attach the relevant source files from section 10 or share the public repository link. This document carries the project context. Credentials, customer records, request logs and private model binaries are unnecessary for that introduction.
