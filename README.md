# Flow Observatory v3

Read the [project guide and handoff](Flow-Observatory-v3-Handoff.md) for the architecture, walkthroughs and evaluation results. The [v2 tag](https://github.com/Aryan69945/flow-observatory-v2/tree/v2) preserves the previous version.

Flow Observatory opens with an introduction to recorded network traffic and live banking activity. Use **Custom Data Simulation** to replay a compatible CSV or Parquet analysis, or **Banking API** to observe requests to the local Juniper Bank.

| View | What it shows |
| --- | --- |
| Custom Data Simulation | Completed and classified flows per minute with scores from the saved analysis. The +1 minute label is a replay display setting. The saved forecast targets five minutes ahead. |
| Banking API | A live activity index computed from recent repeated sign-in, registration-preview or quota rejections, with the latest requests listed by time, route and actor. Healthy idle periods show 0.01. |

The live index describes observed API activity. The trained forecasts are separate experiments. See the [demo commands](Five-Bank-Scenarios.txt) and [banking model guide](BANKING_DEMO.md).

## Run locally

The project targets Windows x64 with Python 3.12 and Node.js 24. Install development dependencies from the repository root in PowerShell. The CPU installation works without a GPU. See [environment setup](SETUP.md) for the CUDA variant and Npcap prerequisites.

~~~powershell
py -3.12 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
& $python -m pip install -r requirements-banking.txt
npm ci
~~~

**Banking demonstration.** Run the banking launcher. On first use it fetches and verifies the pinned compact encoder, generates isolated training fixtures and builds the banking model heads. Allow time for this step. Open the bank on port 8011 and choose *Banking API* in the dashboard on port 5173. In a second terminal create the optional Alice and Bob demo accounts.

~~~powershell
.\Run-Banking.cmd
# Second terminal, after the bank starts
.\.venv\Scripts\python.exe -m banking.demo_accounts
~~~

The bank generates its admin password and JWT signing key locally. The [banking guide](BANKING_DEMO.md) covers local credential locations, safe demo transactions, Postman and the simulator. The analyst API uses port 8012. Only run these services on a trusted local computer.

**Network demonstration.** Obtain the CICIDS2017 labelled flow archive and its matching checksum from the [UNB dataset source](https://www.unb.ca/cic/datasets/ids-2017.html). Follow [SETUP.md](SETUP.md) to prepare the data and reproduce experiments. Historical replay needs the processed dataset. Deployed upload and live inference additionally verify the original trained artifacts against model_contract.json. To reproduce that exact deployment, restore the matching artifacts from the project owner's trusted local copy into data/models. A newly trained artifact can differ in hash. The checkout includes manifests; generated weights, captures, uploads and databases remain local.

## Architecture

- **Frontend** — React, Vite and Recharts. The dashboard receives replay and banking updates over WebSockets.
- **Network backend** — FastAPI, DuckDB, Pandas, scikit-learn, XGBoost, PyTorch and Scapy. The main entry point is backend.py. Data preparation, training and chronological validation live in prepare.py, train.py and validate.py.
- **Banking service** — banking/app.py serves the bank UI and APIs with JWT authentication, SQLAlchemy and SQLite. banking/monitor.py independently reads redacted telemetry. banking/model.py contains the encoder and forecasting heads.
- **Validation** — The network benchmark preserves its chronological splits. The banking experiment uses separate simulator runs and accounts for training, validation and testing. The analyst shows uncalibrated scores. On the reported banking test, the next-request classifier detected 64 of 79 positives and warned before 0 of 12 first violations. The current dashboard uses the ten-second activity index described above.

## Checks and further reading

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
npm run build
~~~

Some tests and integration probes require the prepared data, original model artifacts or running services. For the banking-only isolated API test, run pytest test_banking.py. See [model validation](MODEL_VALIDATION.md), [methodology](METHODOLOGY.md), [banking evaluation](diagnostics/banking/evaluation.json), [upload workspace](UPLOAD_PLATFORM.md), [live lab](LIVE_LAB.md) and [project handover](PROJECT_HANDOVER.md). References in diagnostic reports to packet-level evidence or generated datasets refer to local experiment files.
