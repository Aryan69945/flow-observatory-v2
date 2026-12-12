# Juniper Bank and Flow Observatory

Open http://127.0.0.1:8011 for the bank. Open http://127.0.0.1:5173 and choose **Banking API** for the analyst view. Keep the bank, analyst API and Vite bound to loopback. These are single-machine demo services with locally trusted analyst access.

## Network forecast on the banking port

The **Live website activity** graph shows a descriptive index. In the last ten clock seconds, count each kind of rejection separately (login 401, registration-preview 422 and statement-preview 429). Subtract one from the largest count and divide by the larger of ten or the number of API requests. The display floor is 0.01. Idle samples require a responsive bank health endpoint and a caught-up event reader. The health probe is excluded from the request log. The monitor status API exposes the separately trained one-minute forecast in the `pressure` field. Demo commands are in **Five-Bank-Scenarios.txt**.

For website risk, the predicted outcome is a future request starting within 60 seconds that belongs to a cluster of three or more same-kind rejections within ten seconds. The two observed rejection types are login 401s and statement-preview 429s. The input distinguishes isolated activity from two or more recent same-kind rejections. Outcome frequencies with Laplace smoothing give the two scores. Only completed HTTP responses enter the feature. Traffic volume alone and a single typo both receive the lower score. A quota rejection can arise during ordinary use, and an observed sign-in failure does not establish intent.

The fit used 2,637 requests from 35 earlier activity sessions. On 639 later eligible requests spanning the chronological validation segment, ROC-AUC was 0.783 and average precision was 0.510 (78 positives). The logs include repeated scripted sessions, and validation measures the local recorded outcome. To reproduce against the original rows, run `.\.venv\Scripts\python -m banking.train_request_pressure --through-id 3304 --output data/banking/pressure-comparison.json`.

### Live denied-read experiment

Read the denied-read forecasts in the terminal output. Each command creates a fresh synthetic holder on the local bank. Run the commands separately from the project folder. Ordinary browsing uses successful balance and ledger reads. The warning and recovery cases introduce three rejected self-transfer validations (HTTP 422), interleaved with successful reads. Ten seconds after the final forecast, the warning case attempts one other demo account read, which the bank denies with HTTP 403. The recovery case reads its own account. Both controls verify the entire forecast minute against the bank log.

| Purpose | Command |
| --- | --- |
| Ordinary browsing | `.\bank-traffic.cmd early-warning-control` |
| Advance warning of a denied read | `.\bank-traffic.cmd early-warning` |
| Same payment mistakes with a normal ending | `.\bank-traffic.cmd early-warning-recovery` |

The model estimates the frequency of a first denied account read in the next 60 seconds. At each eligible successful operation it counts transfer validation errors (HTTP 422) among the last eight completed account operations within one minute. It learns three scores for zero, one, or at least two errors. Each fitting holder contributes equally within each group, with one positive and one negative pseudo-observation for smoothing. The model receives no session assignment, account ID or future response as an input. The association between repeated payment mistakes and a later denial comes from the scripted workflows. It requires independent testing before use with other banking traffic.

The fitted cohort had 766 holder events from 64 accounts and 396 eligible forecast times. The chronological validation cohort had 374 events from 32 new accounts and 196 forecast times, of which 70 were followed by a denied read within one minute. Each set of 32 sessions included 17 ordinary browsing sessions, four with one payment mistake, two recoveries after repeated mistakes, eight denials after repeated mistakes and one denial without a preceding mistake. The selected mix explains the relatively high starting score. The three learned scores are 0.288, 0.522 and 0.773.

| Model on the same 32 validation holders | ROC-AUC | Average precision | Brier score (lower is better) |
| --- | ---: | ---: | ---: |
| Varied-session model | 0.673 | 0.548 | 0.194 |
| Previous logistic regression | 0.550 | 0.357 | 0.560 |
| Constant training prevalence | 0.500 | 0.357 | 0.235 |

In three subsequent live trials on the main bank, Edge displayed 0.288 throughout ordinary browsing. In the warning trial it displayed 0.288, 0.522, then 0.773 before the first HTTP 403. The last forecast preceded the request's server-recorded start by 10.11 seconds. The matched recovery trial followed the same score sequence and ended with HTTP 200. Neither control had a denied read during the full 60-second follow-up. These were three separate fresh holders, and all three trials used the frozen scores.

To reproduce collection, run `.\.venv\Scripts\python -m banking.collect_denial_sessions data/banking/new-denial-cohort` with a new directory name. The collector starts an isolated instance of the real bank on loopback port 18011. It records real request times and outcomes, including exceptions to the scripted association, and waits through the forecast horizon for both cohorts. Fit an independent copy with `.\.venv\Scripts\python -m banking.train_varied_denial data/banking/new-denial-cohort --output data/banking/comparison.json`. The deployed scores and validation report are in `banking/denial_model_varied.json`. For a prospective browser check with screenshots and timestamped results, start the application and run `.\.venv\Scripts\python -m banking.check_denial_graph`.

### Earlier logistic-regression experiment (archived)

In the earlier test, a held-out holder made eight successful balance and ledger reads. Ten seconds later the bank either approved an own-account read or denied an other-account read.

| Prospective run | Score after first five reads | Score after eight reads | Subsequent outcome |
| --- | ---: | ---: | --- |
| Denied read | 0.216 | 0.964 | HTTP 403 after 10.17 s |
| Normal control | 0.214 | 0.966 | HTTP 200 after 10.05 s, zero denials in 60 s |

Both scores were verified on the live React chart in Edge before the final request. The model sees the same kinds of successful requests in both runs. Small timing differences affect the score. The control shows how readily a normal session can raise a false alarm. A score of 0.964 does not establish a 96.4% chance of an attack.

The target is the first denied account read by the scored holder starting within the next 60 seconds. A logistic regression uses up to eight completed operations from the last minute. Its four inputs are log-transformed request count and elapsed span, plus the fractions of balance and ledger reads. Account ID groups the history. The model receives no account ID, scenario flag, future request, or target label as an input. The dashboard shows the latest eligible holder's score, identifies that holder, and expires forecasts after 60 seconds.

The training script reads the local SQLite event log. It reserves permanent demo holders, groups simulator accounts by session, removes repeated route/status sequences, requires follow-up coverage, and separates earlier and later accounts with a 60-second purge at the split. Only 16 eligible fitting points from 11 accounts remained, including nine positive points. Later validation had 109 points from six other accounts, with 49 positives. Multiple points within a session are correlated. Validation ROC-AUC was 0.561 and average precision was 0.619 (positive prevalence 0.450). Brier score was 0.539 versus 0.260 for a constant forecast based on training prevalence, where lower is better. Training traffic included many short scripted bursts. More independent sessions with varied pacing and realistic positive and negative outcomes are needed to establish forecasting reliability.

To reproduce the earlier training against the same source log and write a comparison artifact, run `.\.venv\Scripts\python -m banking.train_denial --output data/banking/denial-retrained.json`. Its archived coefficients and validation counts are in `banking/denial_model.json`.

### Network model

Open **Banking API** for the website risk graph. The monitor captures loopback TCP traffic on port 8011. After ten complete minutes it produces a network outlook in the monitor status API. The bank monitor status endpoint exposes capture counters, flow classifications and the five forecast horizons.

The state-transition model has 3,322 parameters. Its ten input rows contain completed flow count, directional packet counts, directional transport-payload bytes and mean flow duration in microseconds. Live capture counts witnessed bidirectional TCP connections that end with FIN. It assigns their measurements when the meter can finalize them. Historical CICFlowMeter exports include other protocols and can split equal-IP loopback flows differently. Historical flag-column serialization also differs from live flag measurement. The transition model uses the six specified measurements and excludes the disputed flag columns. The separate current-flow classifier retains its original nine-feature contract and its documented limitations.

The one-layer LSTM learns both the next normalized traffic vector and a four-way state distribution. States represent normal traffic, DoS, password guessing, or other attack activity. For minutes containing several labelled families, the training target prioritizes DoS, then password guessing, then other attacks. Raw input contains traffic measurements only. During each five-step rollout the model feeds its predicted traffic vector into the same recurrent transition. The displayed score sums the three attack-state outputs. A per-horizon grouped Shapley calculation evaluates all sixteen combinations of the four input groups relative to the training-average log-state. ATT&CK annotations describe possible techniques associated with predicted families. Network traffic alone cannot establish a banking user's intent or a specific compromise.

The training protocol uses CICIDS2017 Monday–Wednesday for fitting, Thursday for each model's F1 alert threshold, and Friday for final evaluation. Each test example has ten past and five future minutes contained within its day. The +5-minute target covers activity in that individual minute. Among 469 Friday windows the world model produced 72 true alerts, 83 false alerts and 140 missed attack-positive minutes. It warned for 3 of 9 eligible onsets where the origin and all intervening minutes were attack-free. Its F1 was 0.392 versus 0.411 for logistic regression. This is a previously used project benchmark. Reliability on live banking attacks has not been established.

Setup builds the network checkpoint when the prepared historical parquet files are available. To reproduce explicitly, run python -m banking.train_network from the project root. Outputs are saved to data/banking/network-world. Start the project with Run-Banking.cmd. Run python -m banking.check_network against the running services for a wall-clock integration check. It sends ordinary localhost HTTP calls and verifies the five forecast scores and their explanations through the dashboard WebSocket.

The live chart shows the network model's minute +1 score from the most recent complete capture window. Forecasts expire after 60 seconds. During warm-up the chart shows capture progress. HTTP outcomes appear in the separate request history. The model uses traffic features only.

## Demonstrate

1. Sign in to the bank as juniper-alice. The local file data/banking/demo-logins.json contains her password and Bob's recipient ID. Submit a transfer in cents. Use a different browser window for Bob. To administer accounts, sign in as admin with the generated password from data/banking/admin-password.txt. These files and the JWT signing key stay in the local ignored data folder.
2. Refresh an account or make transfers. The monitor can score the account after three supported holder operations in the ten-minute lookback. Anonymous traffic and admin operations appear without banking-model predictions. IP alone cannot identify two localhost clients.
3. For Postman visit http://127.0.0.1:8011/docs. POST /v1/login with JSON name and password. Copy the returned token into Postman's Bearer Token field. GET /v1/accounts/{your ID}, GET /v1/ledger or POST /v1/transfers with recipient (account ID), cents (integer), and request_id (unique string, at least eight characters). Reuse the same ID when retrying the same payment.
4. Run the external client from the project root. The six accounts it creates use the real bank API. Three follow a bounded scenario involving denied cross-account reads. Normal accounts can also make mistakes. Use --pattern single or intermittent for alternative scenarios. Increase --concurrency up to 8 to exercise the monitor under load.

~~~powershell
.\.venv\Scripts\python -m banking.simulator --users 6 --flagged 3 --steps 30 --concurrency 3 --pause 1
~~~

## Start and reproduce

Run Run-Banking.cmd from Explorer to start or reuse the services. The existing start.py entry point still serves the original project. On a fresh compatible machine follow SETUP.md for the base environment and Node dependencies, then run the commands below. Setup verifies the pinned model download and trains the small heads when absent. Normal operation uses the cached model offline. Demo account creation is optional on a new installation.

~~~powershell
.\.venv\Scripts\python -m pip install -r requirements-banking.txt
.\.venv\Scripts\python -m banking.setup
.\Run-Banking.cmd
# In a second terminal once the bank is listening
.\.venv\Scripts\python -m banking.demo_accounts
~~~

## Architecture and evidence

- banking/app.py and bank.html implement JWT sign-in, password hashing, role and ownership checks, fixed-point balances, idempotent transfers, and the ledger. The two balance updates and ledger entry share one serialized SQLite transaction.
- Bank middleware reads each supported API request as a whole (16 KiB body limit). It records the route template, method, media and bearer indicators, query count, known JSON field names, body size, amount band and self/other account relationship. It excludes passwords, tokens, literal query values and free-form payload text. This is a schema-aware banking monitor. Arbitrary content inspection, oversized uploads and arbitrary unknown-route classification are outside its coverage.
- banking/monitor.py independently reads redacted event rows from SQLite. The bank can run while monitoring is off. The analyst service on port 8012 streams recent events to React via WebSocket. On a monitor restart, historical scores are labelled reconstructed. An observed subsequent request is marked late if its arrival preceded forecast issuance. Dashboard actors are accounts active in the last hour; the anonymous bucket combines unauthenticated local clients. The UI retains 32 recent rows per actor.
- banking/model.py freezes Google's Apache-2.0 BERT-Tiny encoder (4,385,920 loaded parameters). Its tokenizer accepts overflow chunks. The anomaly distance is standardized embedding distance from mean normal training traffic. A 32-unit LSTM adds 6,214 parameters and consumes up to 32 requests over the preceding ten minutes. Five direct heads estimate the successive future minute windows and one head estimates the next request. This implements direct multi-horizon forecasting in place of the report's proposed recursive state rollout. A structured logistic head was selected for minute +5. Fresh event timestamps are used at runtime. Warm-up histories can be shorter than ten minutes.
- The next-request explanation measures the change from zeroing a measured feature across the history. This is a sensitivity check. The demo's denied account reads do not establish a particular MITRE ATT&CK stage. Current anomaly distance is unitless. Forecast scores are uncalibrated.
- banking/dataset.py exercises the actual FastAPI app through its test client and aligns redacted records with independently held simulator intent labels. Training, validation and final test use separate databases, actor populations and seeds (48/24/28 holders, 40 actions each). Within sessions, input ends at forecast issue. Incomplete future-minute labels are censored. Offline timing is a deterministic simulated schedule (18–52 s per action). These minute-horizon results have no validation on natural banking traffic.
- banking/train.py selects each head by validation average precision, then selects its alert threshold by validation F1. The frozen comparison includes a structured logistic baseline, logistic with encoder distance, LSTM with encoder distance, and previous-denial indicator. The LSTM and structured baseline also differ in architecture, so the comparison cannot establish the independent benefit of text pretraining. data/banking/evaluation.json contains all horizons, thresholds and confusion matrices. The separate banking training pipeline reads no CICIDS2017 labels or checkpoints.
- banking/check_load.py measures wall-clock delivery, request latency and actual results under real localhost HTTP load. data/banking/load-check.json records each run. The stress fixture checks action counts, forecast arrival order, single violations and intermittent violations. It creates fresh local demo accounts.
- Tests: python -m pytest -q, python -m banking.check_ui (active services, sample activity and demo accounts required), python -m banking.check_load, python check_integration.py, and npm run build. The UI check performs one one-cent demonstration transfer from Alice to Bob.

## Interpretation

On the frozen synthetic test, the next-request LSTM had average precision 0.7264, versus 0.6152 for structured logistic regression. At its validation threshold it detected 64/79 positive next requests, with 35 false alerts among 957 normal requests. It warned before 0/12 first violations. Sudden violations in these scripts have no designed advance signal. Later violations in a cluster are easier to anticipate. The minute +5 head produced 22 true positives and 130 false alerts. The thresholds describe this simulator population. No inference of real customer intent or operational fraud accuracy follows from these figures.

The first load trial processed all 288 actions. At zero pause the monitor issued 0/78 eligible forecasts before the next request arrived; both paced trials issued 78/78 in time. Asynchronous inference avoids delaying banking operations for a model decision, but it cannot guarantee pre-arrival predictions during bursts. The next experiments should compare structured-only against encoder-assisted LSTMs at equal capacity and validate on independently timed workloads with genuine, observable precursors.

## Scenario replay in Banking API

Choose **Scenario replay** to open the four CICIDS2017 clips served by Juniper Bank under GET /bank-scenarios/{scenario}. Play advances one recorded minute every 1.2 seconds. Pause, step or scrub to inspect the flow totals, transport payload bytes, packet rates, protocol mix, ground-truth percentages and five model outputs. First labelled attack jumps to the first attack-positive minute in a clip.

The flow records were reconstructed by the dataset exporter. The clips use the project's processed completion-minute convention, include all concurrent benign flows and preserve quiet minutes. Each forecast uses the saved model with nine prior rows and the displayed row. Scenario selection uses the historical attack schedule, so these clips illustrate behavior and supply no independent accuracy estimate. For the web clip, XSS begins at 10:17 and SQL injection appears at 10:42–10:44 in processed dataset time. FTP/SSH port counts summarize observed TCP flows; application authentication logs would be required to count password attempts. Regenerate the four bundled aggregate recordings from the local historical dataset and checkpoint with python -m banking.build_scenarios.

## External live requests

Open Banking API. In a PowerShell window in the project directory, issue one of these commands. Each sends requests to the bank on 127.0.0.1:8011. The terminal shows the request number, method and route.

~~~powershell
.\bank-traffic.cmd normal
.\bank-traffic.cmd busy-normal
.\bank-traffic.cmd account-denied
.\bank-traffic.cmd brute-force
.\bank-traffic.cmd ddos
.\bank-traffic.cmd web
~~~

Normal and busy-normal sign in as juniper-alice and read her own account and ledger. Account-denied signs in as Alice and requests Bob’s demo account. The bank rejects those reads with 403. These three commands generate eligible account-model inputs. Brute-force, ddos and web are unauthenticated and appear in the request history. Brute-force repeats the same deliberately invalid credential for one random synthetic identity. The ddos command reads a statement-preview route with a real quota of three successful previews per ten seconds. It takes only a few ordinary requests to observe HTTP 429. Web submits valid and invalid reference formats for validation. The tests use one local client. DDoS and exploit-labelled flows are available through Scenario replay.

Alternatively, in Postman send POST /v1/demo/check-reference with JSON {"reference":"INV-101"}, POST /v1/login with a synthetic username in name and one fixed invalid password (eight or more characters), or GET /v1/demo/statement-preview. Use http://127.0.0.1:8011 as the base URL. These direct calls are observed without a special scenario header.

The separate HTTP rejection statistic available from the monitor API uses a Poisson continuation baseline. If lambda is the number of login 401s plus HTTP 429s observed in the last sixty seconds, the chance of at least three such rejections in the next sixty seconds under a stationary Poisson model is 1 − exp(−lambda)(1 + lambda + lambda²/2). A window with observed traffic and zero such responses gets zero under this plug-in estimate; an empty window shows no estimate. This is a persistence assumption, not an empirically calibrated attack probability. For isolated comparisons leave sixty seconds between runs. After the ten-minute capture warm-up the separate CICIDS2017 network LSTM updates its five-point outlook from flow measurements.
