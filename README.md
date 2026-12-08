# Flow Observatory v2

Start with the [project overview](Flow-Observatory-Overview.txt) and the [live banking scenario commands](Banking-Scenario-Commands.txt).

Flow Observatory is a local security analytics dashboard with two demonstration sources. The network workspace classifies completed CICIDS2017 flows and forecasts attack-positive traffic five minutes ahead. The banking workspace monitors a standalone website, tracks account activity, and forecasts risk for the next REST request.

## What you can demonstrate

| Workspace | Input | Output |
| --- | --- | --- |
| Network replay and file analysis | CICIDS2017 labelled flow exports, uploaded compatible flows | Chronological replay, flow classification, forecasts and model evaluation |
| Juniper Bank | Browser, Postman or bounded local simulator requests | JWT login, admin and holder roles, transaction ledger, per-account forecasts and a live website-risk chart |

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
- **Validation** — The network benchmark preserves its chronological splits. The banking experiment uses separate simulator runs and accounts for training, validation and testing. The analyst shows uncalibrated scores. On the reported banking test, the next-request classifier detected 64 of 79 positives and warned before 0 of 12 first violations. The graph shows the strongest current website risk signal. The percentage below it estimates repeated login or quota rejections in the next minute.

## Checks and further reading

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
npm run build
~~~

Some tests and integration probes require the prepared data, original model artifacts or running services. For the banking-only isolated API test, run pytest test_banking.py. See [model validation](MODEL_VALIDATION.md), [methodology](METHODOLOGY.md), [banking evaluation](diagnostics/banking/evaluation.json), [upload workspace](UPLOAD_PLATFORM.md), [live lab](LIVE_LAB.md) and [project handover](PROJECT_HANDOVER.md). References in diagnostic reports to packet-level evidence or generated datasets refer to local experiment files.
