# Juniper Bank and Flow Observatory

Open http://127.0.0.1:8011 for the bank. Open http://127.0.0.1:5173 and choose **Banking API** for the analyst view. Keep the bank, analyst API and Vite bound to loopback. These are single-machine demo services with locally trusted analyst access.

## Network forecast on the banking port

Open **Banking API → Live bank** for the website risk graph. The monitor captures loopback TCP traffic on port 8011. After ten complete minutes it produces a network outlook and the +1 minute network score becomes eligible for the graph. The bank monitor status endpoint exposes capture counters, flow classifications and the five forecast horizons.

The state-transition model has 3,322 parameters. Its ten input rows contain completed flow count, directional packet counts, directional transport-payload bytes and mean flow duration in microseconds. Live capture counts witnessed bidirectional TCP connections that end with FIN. It assigns their measurements when the meter can finalize them. Historical CICFlowMeter exports include other protocols and can split equal-IP loopback flows differently. Historical flag-column serialization also differs from live flag measurement. The transition model uses the six specified measurements and excludes the disputed flag columns. The separate current-flow classifier retains its original nine-feature contract and its documented limitations.

The one-layer LSTM learns both the next normalized traffic vector and a four-way state distribution. States represent normal traffic, DoS, password guessing, or other attack activity. For minutes containing several labelled families, the training target prioritizes DoS, then password guessing, then other attacks. Raw input contains traffic measurements only. During each five-step rollout the model feeds its predicted traffic vector into the same recurrent transition. The displayed score sums the three attack-state outputs. A per-horizon grouped Shapley calculation evaluates all sixteen combinations of the four input groups relative to the training-average log-state. ATT&CK annotations describe possible techniques associated with predicted families. Network traffic alone cannot establish a banking user's intent or a specific compromise.

The training protocol uses CICIDS2017 Monday–Wednesday for fitting, Thursday for each model's F1 alert threshold, and Friday for final evaluation. Each test example has ten past and five future minutes contained within its day. The +5-minute target covers activity in that individual minute. Among 469 Friday windows the world model produced 72 true alerts, 83 false alerts and 140 missed attack-positive minutes. It warned for 3 of 9 eligible onsets where the origin and all intervening minutes were attack-free. Its F1 was 0.392 versus 0.411 for logistic regression. This is a previously used project benchmark. Reliability on live banking attacks has not been established.

Setup builds the network checkpoint when the prepared historical parquet files are available. To reproduce explicitly, run python -m banking.train_network from the project root. Outputs are saved to data/banking/network-world. Start the project with Run-Banking.cmd. Run python -m banking.check_network against the running services for a wall-clock integration check. It sends ordinary localhost HTTP calls and verifies the five forecast scores and their explanations through the dashboard WebSocket.

The live view opens with one risk chart. The website risk index plots the maximum available signal. It considers the latest next-request score for each account active and scored in the past five minutes, the current one-minute network forecast, and two HTTP signals measured over the last minute. One HTTP signal pools login 401s and quota 429s. The other counts validation 422s. Each uses the Poisson continuation estimate for three or more such responses in the next minute. Rejections can have ordinary causes. The maximum is an uncalibrated monitoring index, and missing inputs are skipped. When all inputs are missing the chart shows a gap. The percentage below the graph uses the login and quota rejection forecast. An empty HTTP window displays a dash. A denied account read can affect an account score even when its TCP traffic looks ordinary.

## Demonstrate

1. Sign in to the bank as juniper-alice. The local file data/banking/demo-logins.json contains her password and Bob's recipient ID. Submit a transfer in cents. Use a different browser window for Bob. To administer accounts, sign in as admin with the generated password from data/banking/admin-password.txt. These files and the JWT signing key stay in the local ignored data folder.
2. Refresh an account or make transfers. After three supported holder operations in the ten-minute lookback, the next-request score can drive the website risk graph. Anonymous traffic and admin operations appear without banking-model predictions. IP alone cannot identify two localhost clients.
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

Open Banking API → Live bank. In a PowerShell window in the project directory, issue one of these commands. Each opens real TCP connections to the bank on 127.0.0.1:8011 and prints the actual HTTP responses.

~~~powershell
.\bank-traffic.cmd normal
.\bank-traffic.cmd busy-normal
.\bank-traffic.cmd account-denied
.\bank-traffic.cmd failed-login
.\bank-traffic.cmd capacity
.\bank-traffic.cmd web
~~~

Normal and busy-normal sign in as juniper-alice and read her own account and ledger. Account-denied signs in as Alice and requests Bob’s demo account. The bank rejects those reads with 403. These three commands generate eligible account-model inputs. Failed-login, capacity and web are unauthenticated and can affect the website risk graph. Failed-login repeats the same deliberately invalid credential for one random synthetic identity. Capacity reads a statement-preview route with a real quota of three successful previews per ten seconds. It takes only a few ordinary requests to observe HTTP 429. Web submits valid and invalid reference formats for validation. The tests use one local client. DDoS and exploit-labelled flows are available through Scenario replay.

Alternatively, in Postman send POST /v1/demo/check-reference with JSON {"reference":"INV-101"}, POST /v1/login with a synthetic username in name and one fixed invalid password (eight or more characters), or GET /v1/demo/statement-preview. Use http://127.0.0.1:8011 as the base URL. These direct calls are observed without a special scenario header.

The +1-minute estimate below the risk graph uses a Poisson continuation baseline. If lambda is the number of login 401s plus HTTP 429s observed in the last sixty seconds, the chance of at least three such rejections in the next sixty seconds under a stationary Poisson model is 1 − exp(−lambda)(1 + lambda + lambda²/2). A window with observed traffic and zero such responses gets zero under this plug-in estimate; an empty window shows no estimate. This is a persistence assumption, not an empirically calibrated attack probability. For isolated comparisons leave sixty seconds between runs. After the ten-minute capture warm-up the separate CICIDS2017 network LSTM updates its five-point outlook from flow measurements.
